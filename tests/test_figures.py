"""Tests for scripts/50_figures.py: extraction on tiny synthetic tables, determinism, write-once, full build."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("figures", ROOT / "scripts/50_figures.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

AGENTS = ["A1", "A2", "A3", "A4"]


def status_rows():
    rows = [{"Split": "All", "Agent": a, "Episodes": "10", "SUCCESS": str(10 - i), "PARSE_FAIL": str(i),
             "ERROR": "0", "TIMEOUT": "0"} for i, a in enumerate(AGENTS)]
    rows.append({"Split": "All", "Agent": "All agents", "Episodes": "40", "SUCCESS": "34", "PARSE_FAIL": "6",
                 "ERROR": "0", "TIMEOUT": "0"})
    rows.append({"Split": "construction = UNION", "Agent": "A1", "Episodes": "5", "SUCCESS": "5",
                 "PARSE_FAIL": "0", "ERROR": "0", "TIMEOUT": "0"})
    return rows


def tables(**extra):
    return M.Tables({"table02a_episode_status": status_rows(), **extra})


def test_metric_label():
    assert M.metric_label("CF3^Q") == r"$\mathrm{CF3}^{Q}$"
    assert M.metric_label("CF3^{Q,H1}") == r"$\mathrm{CF3}^{Q,H1}$"
    assert M.metric_label("CF4^Q grounded") == r"$\mathrm{CF4}^{Q}$ grounded"
    assert M.metric_label("CF3^BH") == r"$\mathrm{CF3}^{BH}$"
    assert M.metric_label("PCF_REL3") == "PCF_REL3"


def test_wilson_matches_the_logged_pw_values():
    lo, hi = M.wilson(8, 500)       # PW json: sample_wilson_95 for CF3^Q
    assert lo == pytest.approx(0.008129252991443795) and hi == pytest.approx(0.03125110869088177)
    assert M.wilson(0, 500)[0] == pytest.approx(0.0, abs=1e-12)
    with pytest.raises(ValueError):
        M.wilson(0, 0)


def test_agent_order_drops_the_all_agents_row_and_other_splits():
    t = tables()
    assert M.agent_order(t) == AGENTS
    d = M.x05(t)
    assert d["agents"] == AGENTS and d["PARSE_FAIL"] == [0, 1, 2, 3]
    assert M.agent_colours(AGENTS) == dict(zip(AGENTS, M.AGENT_SLOTS))
    with pytest.raises(ValueError):
        M.agent_colours(AGENTS + ["A5"])


def test_one_requires_exactly_one_row():
    rows = [{"View": "All queries", "x": "1"}, {"View": "All queries", "x": "2"}]
    with pytest.raises(ValueError, match="found 2"):
        M.one(rows, View="All queries")
    assert M.one(rows, View="All queries", x="2")["x"] == "2"


def test_sample_flow_counts():
    rel = [{"Relation type": "a", "BioHopR rows": "10", "Gate D1": "PASS", "Queries validated": "10"},
           {"Relation type": "b", "BioHopR rows": "4", "Gate D1": "FAIL", "Queries validated": ""}]
    inc = [{"Item": k, "Queries": v} for k, v in (
        ("INCONSISTENT", "1"), ("LEAKY_QUESTION", "2"), ("SATURATED", "0"),
        ("Excluded (any of the above; counts above may overlap)", "3"), ("Primary population", "7"),
        ("Sampled: pilot", "2"), ("Sampled: expansion", "3"))]
    total = {"Relation type": "Total", "BioHopR rows": "14", "Gate D1": "1 PASS / 1 FAIL", "Queries validated": "10"}
    d = M.x01(M.Tables({"table01a_relation_types": rel + [total], "table01g_inclusion": inc}))
    assert d["relation_types"] == 2          # the Total row is not a relation type
    assert (d["biohopr_rows"], d["relation_types_pass"], d["rows_in_failed_types"], d["validated"]) == (14, 1, 4, 10)
    assert (d["excluded"], d["primary"], d["pilot"] + d["expansion"]) == (3, 7, 5)


def test_cofailure_rows_keep_the_fixed_metric_order_and_add_wilson():
    rows = [{"Metric": m, "All: queries flagged": str(i % 3), "All: queries": "50"}
            for i, m in enumerate(reversed(M.COFAIL_ORDER))]
    d = M.x08(M.Tables({"table03a_cofailure_totals": rows}))
    assert [r["metric"] for r in d["rows"]] == M.COFAIL_ORDER
    r0 = d["rows"][0]
    assert r0["share"] == r0["flagged"] / 50 and r0["wilson95"] == list(M.wilson(r0["flagged"], 50))


def test_chance_rows_use_the_all_queries_view_only():
    row = {"Null": "N1", "Version": "≥ 3 agents", "Observed total": "8", "Null mean": "7.6", "Null median": "8",
           "Null p95": "8", "p": "0.64", "Observed above p95": "False"}
    rows = [{"View": "All queries", **row}, {"View": "Without SOURCE_NAME_OVERLAP", **row, "Observed total": "7"}]
    d = M.x09(M.Tables({"table03d_chance_baselines": rows}))
    assert len(d["rows"]) == 1 and d["rows"][0]["observed"] == 8 and d["rows"][0]["above_p95"] is False


def test_pairwise_cells_keep_na():
    rows = [{"View": "All queries", "Agent i": "A1", "Agent j": "A2", "Intersecting": "0", "Both non-empty": "0",
             "Agreement": "NA"},
            {"View": "All queries", "Agent i": "A1", "Agent j": "A3", "Intersecting": "3", "Both non-empty": "5",
             "Agreement": "0.600000"}]
    d = M.x10(tables(table03c_pairwise_agreement=rows))
    assert [c["agreement"] for c in d["cells"]] == [None, 0.6]


def test_flagged_query_holders():
    rows = [{"Query": "Q1", "Relation type": "r", "Mechanism": "SHORTCUT", "u name": "X", "r": "drug_protein",
             "Step": "1", "CF3^{Q,H1}": "0", "SOURCE_NAME_OVERLAP": "False", "Holder agents": "A2;A3;A4"}]
    d = M.x13(tables(table04d_flagged_query_mechanisms=rows))
    assert d["rows"][0]["holders"] == ["A2", "A3", "A4"] and d["rows"][0]["h1"] == 0


def test_intervention_join_and_excluded_holders():
    hold = [{"Case": "Q1", "Holder": h, "Before: VALID_RELATION answers": "1", "Before: OTHER_WRONG answers": "2",
             "After: status": st, "After: category": cat, "repeat_v1: status": "SUCCESS",
             "repeat_v1: category": "OTHER_WRONG"}
            for h, st, cat in (("A1", "SUCCESS", "VALID_RELATION"), ("A2", "PARSE_FAIL", ""))]
    rec = [{"Case": "Q1", "Holders": "A1;A2", "Recovered after": "1", "Holders with SUCCESS after": "1",
            "Recovered, repeat_v1 reference": "0", "Holders with SUCCESS, repeat_v1": "2"}]
    ba = [{"Case": "Q1", "Mechanism": "WRONG_TURN_HOP2", "Metric": m, "Before": b, "After treatment": a}
          for m, b, a in (("CF3^Q", "1", "0"), ("CF4^Q", "0", "0"))]
    d = M.x14(M.Tables({"table05c_displacement_per_holder": hold, "table05b_recovery_no_answer": rec,
                        "table05a_cofailure_before_after": ba}))
    assert d["holders"][1]["after"] is None and d["holders"][1]["after_status"] == "PARSE_FAIL"
    assert d["cases"][0]["cf3"] == [1, 0] and d["cases"][0]["holders"] == 2


def test_pw_rows():
    m = {k: {"population_N": 100, "sample_n": 10, "sample_y": 1, "sample_rate": 0.1, "sample_wilson_95": [0, 0.4],
             "weighted_rate": 0.2, "weighted_median": 0.25, "weighted_interval_95": [0.1, 0.5]}
         for k in ("CF3^Q", "CF3^{Q,H1}", "CF4^Q")}
    t = M.Tables({}, {"metrics": m})
    d = M.x21(t)
    assert [r["metric"] for r in d["rows"]] == ["CF3^Q", "CF3^{Q,H1}", "CF4^Q"] and d["population"] == 100
    assert "pw" in t.used
    with pytest.raises(KeyError):
        M.x21(M.Tables({}))


def test_rendering_is_byte_identical():
    M.style()
    d = M.x05(tables())
    a, b = M.render(M.d05(d)), M.render(M.d05(d))
    assert a["png"] == b["png"] and a["pdf"] == b["pdf"]
    assert a["png"][:8] == b"\x89PNG\r\n\x1a\n" and a["pdf"][:5] == b"%PDF-"


def test_write_once_bytes(tmp_path):
    p = tmp_path / "f.png"
    M.write_once_bytes(p, b"abc")
    M.write_once_bytes(p, b"abc")          # same content: no error
    with pytest.raises(FileExistsError):
        M.write_once_bytes(p, b"abd")
    assert p.read_bytes() == b"abc"


FINAL = ROOT / "results/reports/final"
PW = ROOT / "results/exploratory/pw_corrected/pw.json"


@pytest.mark.skipif(not (FINAL / "table03a_cofailure_totals.csv").exists() or not PW.exists(),
                    reason="S38 tables or PW output not present")
def test_full_build_on_the_s38_tables(tmp_path):
    t = M.Tables.load(FINAL, PW)
    data, images = M.build(t)
    assert set(images) == {f[0] for f in M.FIGURES} and len(images) == 21
    cf = {r["metric"]: r for r in data["fig08_cofailure_rates"]["rows"]}
    assert (cf["CF3^Q"]["flagged"], cf["CF3^{Q,H1}"]["flagged"], cf["CF4^Q"]["flagged"]) == (8, 6, 2)
    flow = data["fig01_sample_flow"]
    assert (flow["biohopr_rows"], flow["relation_types"], flow["relation_types_pass"]) == (7633, 12, 9)
    assert (flow["rows_in_failed_types"], flow["validated"], flow["primary"]) == (256, 7377, 7176)
    assert sum(r["sample"] for r in data["fig04_sample_composition"]["rows"]) == 500
    assert json.loads(json.dumps(data)) == data          # every plotted number is serialisable
    assert t.used <= set(t.tables) | {"pw"}
