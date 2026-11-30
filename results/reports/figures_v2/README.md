# Thesis figures

Produced by `scripts/50_figures.py` at commit `977b9806fdc2f90385e9956608b4c6c53f41abcd` (tracked files clean: True). Drawn only from the S38 final tables (`results/reports/final/`) and the corrected PW output. Every plotted number is in `figure_data.json`; input hashes are in `provenance.json`. Nothing here is a new result or a gate input; the only number computed here is the Wilson 95% interval drawn in figure 08.

Correction (2026-11-15): supersedes `results/reports/figures/` (commit `09b04c4`), whose figure 01 counted the `Total` row of Table 1a as a relation type (15,266 rows / 13 types / 7,889 failing-type rows instead of 7,633 / 12 / 256). No other figure changed.

| Figure | Section | Content | Source |
|---|---|---|---|
| [fig01_sample_flow](fig01_sample_flow.png) ([PDF](fig01_sample_flow.pdf)) | Method | Question selection flow | Table 1 |
| [fig02_pipeline](fig02_pipeline.png) ([PDF](fig02_pipeline.pdf)) | Method | Pipeline of one episode | protocol §9–§21 (diagram) |
| [fig03_task_schematic](fig03_task_schematic.png) ([PDF](fig03_task_schematic.pdf)) | Method | Correct route, failure routes and CF3 (illustration) | protocol §16 (illustration, no data) |
| [fig04_sample_composition](fig04_sample_composition.png) ([PDF](fig04_sample_composition.pdf)) | Data | Questions per relation type: population vs sample | Table 1 |
| [fig05_episode_status](fig05_episode_status.png) ([PDF](fig05_episode_status.pdf)) | Results (of record) | Episode status per agent | Table 2 |
| [fig06_answer_quality](fig06_answer_quality.png) ([PDF](fig06_answer_quality.pdf)) | Results (of record) | Label A and ratio metrics per agent | Table 2 |
| [fig07_hop1_status](fig07_hop1_status.png) ([PDF](fig07_hop1_status.pdf)) | Results (of record) | Hop-1 status per agent | Table 2 |
| [fig08_cofailure_rates](fig08_cofailure_rates.png) ([PDF](fig08_cofailure_rates.pdf)) | Results (of record) | Co-failure shares with Wilson intervals | Table 3 |
| [fig09_chance_baselines](fig09_chance_baselines.png) ([PDF](fig09_chance_baselines.pdf)) | Results (of record) | Observed co-failure vs chance | Table 3 |
| [fig10_pairwise_agreement](fig10_pairwise_agreement.png) ([PDF](fig10_pairwise_agreement.pdf)) | Results (of record) | Pairwise error agreement | Table 3 |
| [fig11_cofailure_by_relation_type](fig11_cofailure_by_relation_type.png) ([PDF](fig11_cofailure_by_relation_type.pdf)) | Results (of record) | Co-failure by relation type | Table 3 |
| [fig12_reason_codes](fig12_reason_codes.png) ([PDF](fig12_reason_codes.pdf)) | Results (of record) | Reason codes per agent | Table 4 |
| [fig13_flagged_queries](fig13_flagged_queries.png) ([PDF](fig13_flagged_queries.pdf)) | Results (of record) | The 8 flagged questions: holders and mechanism | Table 4 |
| [fig14_intervention_cases](fig14_intervention_cases.png) ([PDF](fig14_intervention_cases.pdf)) | Results (DESCRIPTIVE, treatment-only) | Graph surgery: 5 illustrative cases | Table 5 |
| [fig15_b1_uptake](fig15_b1_uptake.png) ([PDF](fig15_b1_uptake.pdf)) | Exploratory | B1 off-label funnel and uptake | Table 6 |
| [fig16_b2_strict_vs_lenient](fig16_b2_strict_vs_lenient.png) ([PDF](fig16_b2_strict_vs_lenient.pdf)) | Exploratory | B2 strict vs lenient key | Table 7 |
| [fig17_b5_treat_concentration](fig17_b5_treat_concentration.png) ([PDF](fig17_b5_treat_concentration.pdf)) | Exploratory | B5 treat-final concentration | Table 8 |
| [fig18_b6_benchmark_vs_graph](fig18_b6_benchmark_vs_graph.png) ([PDF](fig18_b6_benchmark_vs_graph.pdf)) | Exploratory | B6 benchmark vs graph, hand-check | Table 9 |
| [fig19_rp_repeat_run](fig19_rp_repeat_run.png) ([PDF](fig19_rp_repeat_run.pdf)) | Exploratory | RP repeat run | Table 10 |
| [fig20_ic_independence](fig20_ic_independence.png) ([PDF](fig20_ic_independence.pdf)) | Exploratory | IC independence check | Table 12 |
| [fig21_pw_weighted_rate](fig21_pw_weighted_rate.png) ([PDF](fig21_pw_weighted_rate.pdf)) | Exploratory | PW population-weighted rate | pw_corrected/pw.json |
