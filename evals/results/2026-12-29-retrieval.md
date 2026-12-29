# Retrieval eval, 2026-12-29

24 hand-labelled questions, 43 passages, top 4. Embeddings: Azure text-embedding-3-small. Latency is one search call, embedding request included.

| Mode | hit@4 | MRR@4 | p50 ms | p95 ms | hit@4 exact | hit@4 mixed | hit@4 paraphrase |
|------|-------|-------|--------|--------|-------------|-------------|------------------|
| keyword | 83% | 0.61 | 631 | 712 | 100% (5) | 90% (10) | 67% (9) |
| semantic | 79% | 0.65 | 1386 | 1557 | 60% (5) | 90% (10) | 78% (9) |
| hybrid | 83% | 0.78 | 1793 | 1921 | 80% (5) | 90% (10) | 78% (9) |

Rank of the first answer passage (- = not in the top 4):

| Case | Kind | keyword | semantic | hybrid |
|------|------|---------|----------|--------|
| ser_vol | exact | 1 | 2 | 1 |
| pbi_code | exact | 3 | - | - |
| orat | exact | 3 | 1 | 1 |
| opensky | exact | 2 | 1 | 1 |
| asv_table | exact | 1 | - | 1 |
| cagr | mixed | 1 | 1 | 1 |
| urgency_weight | mixed | 3 | 1 | 2 |
| need_now | mixed | - | - | - |
| unmet_demand | mixed | 1 | 3 | 1 |
| anchorage | mixed | 1 | 1 | 1 |
| visitor_limit | mixed | 1 | 1 | 1 |
| min_triggers | mixed | 2 | 1 | 1 |
| model_choice | mixed | 4 | 4 | 3 |
| out_of_scope | mixed | 1 | 1 | 1 |
| left_out | mixed | 1 | 1 | 1 |
| lead_time | paraphrase | - | - | - |
| heuristics | paraphrase | - | - | - |
| bad_refresh | paraphrase | 1 | 2 | 1 |
| trust_verdict | paraphrase | 1 | 2 | 1 |
| who_validates | paraphrase | - | 1 | 1 |
| jailbreak | paraphrase | 1 | 2 | 1 |
| revenue_link | paraphrase | 2 | 1 | 1 |
| no_advice | paraphrase | 2 | 1 | 1 |
| bigger_layouts | paraphrase | 2 | 1 | 1 |
