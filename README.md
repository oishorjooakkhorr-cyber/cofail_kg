# CoFail-KG

CoFail-KG is a research project studying co-failure of independent local LLM agents answering multi-hop biomedical questions over a knowledge graph (PrimeKG, with questions from BioHopR). See `docs/` for the frozen protocol, decision rules, pipeline runbook, and progress log.

## Start here

This repository accompanies the paper *Do Independent LLM Agents Fail Together on a Biomedical
Knowledge Graph? A Pre-Registered Study of Correlated Failures in Multi-Hop KG Reasoning*.

| What | Where |
|---|---|
| Frozen protocol: hypotheses, metrics, null models and every scientific rule | `docs/frozen_pilot_protocol.md` |
| Decision gates and their thresholds | `docs/decision_rules.md` |
| Every later decision, dated, with the data seen at that point | `docs/decision_log.md` |
| Hashes of frozen inputs: PrimeKG fingerprint, BioHopR revision, question manifests, model digests, prompt, tool schemas | `configs/frozen_hashes.yaml` |
| Code, stage scripts and tests | `src/cofail_kg/`, `scripts/`, `tests/` |
| Final tables | `results/reports/final/` |
| Figures (`results/reports/figures/` is superseded) | `results/reports/figures_v2/` |
| Exploratory analyses, labelled as exploratory | `results/exploratory/` |
| Raw agent traces, one record per episode | `results/runs/` |

**Pre-registration record.** The protocol was version-controlled in this repository rather than
deposited in an external registry. The commit history is the dated record: it shows when each
protocol version was frozen and when each gate result and later decision was committed.
`docs/decision_log.md` cites the relevant commits.

**Use of AI coding assistants.** AI coding assistants wrote code to the researchers'
specifications. In the history, commits with author `Claude` or `Codex`, or with a
`Co-Authored-By: Claude …` trailer (Claude Code, Anthropic), were made by them; other commits may
also contain code they wrote. `CLAUDE.md` holds the rules the
assistant had to follow (among them: it made no scientific decisions, and it could not change a
metric, threshold, prompt or sample because results looked unfavorable), and
`docs/pipeline_runbook.md` holds the stage-by-stage instructions it was given. The researchers made
all scientific decisions.

The sections below are the working notes kept while the pipeline was built.

## Research output backups

Windows developers can upload research outputs after `git push` and download them
after `git pull`. See the [setup and shared-folder onboarding guide](docs/google_drive_backup.md#other-developers-using-the-same-backup-folder).
Each developer authenticates with their own Google account; credentials are never committed.
The scripts target the existing [CoFail-KG-Backups folder](https://drive.google.com/drive/folders/1lA-lOinAY1Z8m9fpvQD2QQyxgonMGxbk)
by its fixed Drive ID. Ask the owner for Editor access before enabling transfers.

## Reproduce

### Python

- Tested on **Python 3.14.7** (Windows 11).
- S4 also verified on **Python 3.13.7** (Windows).
- Supported: **Python >= 3.12** (`requires-python` in `pyproject.toml`). The pinned dependencies in
  `requirements.lock` need 3.12 or newer, and networkx 3.7 does not install on Python 3.14.1
  specifically.

### Setup

From the repository root:

```bash
python -m venv venv
# Windows (PowerShell):  venv\Scripts\Activate.ps1
# Linux / macOS:         source venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e .
```

`requirements.lock` holds the exact versions the tests were run with. `requirements.txt` lists
the same packages without versions; use it only if you deliberately want newer versions.

### Run the tests

```bash
python -m pytest -q
```

The saver publishes a complete, flushed temporary file using Windows rename, which
refuses an existing destination. Other platforms retain hard-link publication to
avoid POSIX rename's overwrite behavior. Existing results are never replaced.

In the restricted Windows sandbox, use a fresh workspace temporary directory if
pytest's default temporary location is blocked:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest_cache/sandbox-run-001
```

Use a new `--basetemp` directory for each run; pytest clears an existing one.
Do not skip persistence tests. Check the actual output directory before inference;
the S14 launcher performs this preflight automatically.

- One test checks the real BioHopR file and skips until it has been downloaded (next section).
- S4 unit tests use tiny synthetic graphs and do not require the full PrimeKG download.

S14's single-example launcher is `scripts/14_run_episode.py`; it requires a new
`--run-id` and an explicit `--think true` or `--think false`. It requires access to
local Ollama serving the installed qwen3:4b. It checks frozen inputs and persistence
before generation, uses the first screening query and protocol screening settings,
and saves every episode outcome without overwriting. See `docs/S14_implementation.md`
for the reviewed run and remaining P1 approval; do not repeat or tune experimental
runs without the researcher's decision.

The authorized template diagnostic uses `configs/qwen3_s14.Modelfile` under the
separate tag `cofail-qwen3:4b-templatefix`, selected with `--diagnostic-model`.
Its one real repeat succeeded after a re-prompt, but local `qwen3:4b` actually
contains Thinking-2507 weights: `think=false` does not reliably suppress reasoning.
See `docs/S14_template_repair.md` for evidence and the remaining limitation.

### Get the data

Downloaded data is not in git (`data/raw/` and `data/cache/` are gitignored).

**BioHopR** (needs internet access to the Hugging Face Hub):

```bash
python scripts/02_download_biohopr.py
```

This downloads `BioHopR.json` and the dataset card from `knowlab-research/BioHopR` at the pinned
revision `08f06692c3900347e7405ba55ff6a6d330f55ddb` into `data/raw/biohopr/`. It checks every file
against the Hub's SHA256, writes `data/raw/biohopr/metadata.json`, and refuses to overwrite files
that differ. The pinned revision is also recorded in `configs/frozen_hashes.yaml`.

**PrimeKG (S4)**: place `kg.csv` and `nodes.csv` from the downloaded
PrimeKG archive into `data/raw/primekg/`. The current inputs are from Harvard Dataverse,
DOI `10.7910/DVN/IXA7BM`; the existing release record names v2.1. Keep release details in
`data/cache/primekg_release.json` separately from machine-written cache metadata.

```bash
python scripts/04_prepare_primekg.py
python scripts/inspect_kg.py node "Troglitazone"
python scripts/inspect_kg.py relations 14813
python scripts/inspect_kg.py neighbors 14813 --relation drug_effect
```

Preparation hashes every raw input, verifies endpoint metadata, and creates node/edge Parquet
tables plus deterministic metadata. Reruns verify the existing cache and refuse changed inputs.
The inspection CLI returns complete JSON and writes load timing to stderr. Name lookup trims
surrounding whitespace and collapses internal whitespace, following the researcher's S4 decision.

S4 is complete: its protocol fields are finalized and `kg_fingerprint` is recorded in
`configs/frozen_hashes.yaml`. Use `--freeze` when reproducing to check the prepared metadata
against that write-once fingerprint; differing values are rejected. See
`docs/S4_implementation.md` for results and limitations. Troglitazone has 17 direct
side-effect neighbours; the corrected release check explains 202 as a two-hop answer set.
The A/B/C answer-construction decision remains pending before S5.

### Regenerate results

Stages are named S0, S1, … as in `docs/pipeline_runbook.md`; `docs/progress.md` shows which are
complete. Scripts are numbered by stage and run from the repository root.

| Stage | Command | Output |
|---|---|---|
| S2 | `python scripts/02_download_biohopr.py` | `data/raw/biohopr/` (not in git) |
| S2 | `python scripts/02_inspect_biohopr.py` | `results/diagnostics/biohopr/inspection_20.md`, `hop1_in_question.csv` |
| S3 | `python scripts/03_biohopr_diagnostics.py` | `results/diagnostics/biohopr/` |
| S4 | `python scripts/04_prepare_primekg.py` | PrimeKG cache and metadata under `data/cache/` (not in git) |

The S2 inspection outputs are committed. After running the script, `git diff` should be empty.

## Contribute / extend

- **Code** lives in the `cofail_kg` package under `src/cofail_kg/` (`data/`, `kg/`, `agents/`,
  `evaluation/`, `analysis/`, `utils/`). Stage entry-point scripts go in `scripts/`, named with
  the stage number.
- **Configs** go in `configs/`. `configs/frozen_hashes.yaml` is written by code only, once per
  entry; never edit it by hand.
- **Tests**: every new module needs tests in `tests/`. Unit tests use tiny synthetic fixtures,
  not the full datasets.
- **Rules**: scientific rules come from `docs/frozen_pilot_protocol.md` and gates from
  `docs/decision_rules.md`; code cites protocol section numbers. `CLAUDE.md` lists the working
  rules for this repository (reproducibility, checkpointing, data handling).

## Data credits

- **BioHopR** — multi-hop biomedical question benchmark (Kim, Abdulle and Wu, Findings of ACL
  2025), Hugging Face dataset `knowlab-research/BioHopR`. Its dataset card at the pinned revision
  `08f06692c3900347e7405ba55ff6a6d330f55ddb` declares the **MIT** license. This repository
  redistributes BioHopR question text and answer lists, under that license, in
  `data/agent_inputs/`, `data/processed/`, `results/runs/` and `results/diagnostics/biohopr/`. The
  license text is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The full dataset file
  (`BioHopR.json`) is not in git; download it with `scripts/02_download_biohopr.py`.
- **PrimeKG** — the biomedical knowledge graph that BioHopR is built from and that the agents
  query (Chandak, Huang and Zitnik, Scientific Data 2023). Source: Harvard Dataverse, DOI
  `10.7910/DVN/IXA7BM`, version 2.1, released under **CC0 1.0** (checked on the Dataverse record on
  2026-12-01). This repository contains PrimeKG node identifiers, names and small derived tables;
  the graph files (`kg.csv`, `nodes.csv`) and the prepared cache are not in git. PrimeKG combines
  20 public resources; see the PrimeKG project for the terms of each source.

## License

The code and documents in this repository are released under the [MIT License](LICENSE).
Third-party data keep their own licenses: BioHopR content is under the MIT License and PrimeKG
under CC0 1.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
