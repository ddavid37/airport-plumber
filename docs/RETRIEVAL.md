# Hybrid search and its eval

How `search_methodology` finds method passages, and how well each way of searching works, measured.

## Three ways to search

| Mode | How | Good at | Weak at |
|------|-----|---------|---------|
| **Keyword** | Postgres full-text search: the question's words, stemmed, stop words dropped, matched with OR against a `tsvector` column; ranked by `ts_rank_cd` | Exact terms: `SER_VOL`, `AC 150/5060-5`, `PBI` | Other words for the same idea |
| **Semantic** | The question is embedded (Azure `text-embedding-3-small`, 768 numbers) and compared with each passage by cosine similarity (pgvector) | Same meaning in other words | Rare codes and acronyms |
| **Hybrid** (default) | Both lists (top 20 each), merged by Reciprocal Rank Fusion | Both | Pays for the embedding call |

```mermaid
flowchart LR
  Q[Question] --> E[Embed<br/>Azure]
  Q --> KW[Keyword list<br/>tsvector + GIN]
  E --> SEM[Semantic list<br/>pgvector]
  KW --> F[RRF: sum of 1/(60 + rank)]
  SEM --> F
  F --> TOP[Top 4 passages<br/>title, URL, found_by]
```

**Reciprocal Rank Fusion (RRF).** Each passage scores `1 / (60 + rank)` in each list it appears in, and the scores are added. It uses ranks, not raw scores, because a keyword score and a cosine similarity are on different scales. A passage near the top of both lists beats one at the top of only one. The constant 60 is from the paper: Cormack, Clarke and Buettcher, "Reciprocal Rank Fusion outperforms Condorcet and individual rank learning methods", SIGIR 2009, https://doi.org/10.1145/1571941.1572114.

**Traceability.** Every result keeps its source, title, URL and section, plus `found_by` (`keyword`, `semantic` or both), so an answer can show where each passage came from and why it was picked.

**Storage.** `doc_chunks.tsv` is a generated column (`to_tsvector('english', section || ' ' || text)`) with a GIN index, so Postgres keeps it in step with the text; no code writes it. Both candidate lists come back in one SQL query.

## The eval

`python -m evals.retrieval` (code: [`evals/retrieval.py`](../evals/retrieval.py), cases: [`evals/retrieval_cases.json`](../evals/retrieval_cases.json)).

- **Cases:** 24 questions, hand-labelled by reading the 43 loaded passages (DESIGN.md, DATA.md and the IATA demand-trigger PDF). Each lists the passage(s) that answer it, by source and a phrase in the text. The eval stops if a label matches no loaded passage, so a typo can't pass as a miss.
- **Kinds:** *exact* (5) uses the document's own term; *paraphrase* (9) uses other words; *mixed* (10) some of each.
- **Metrics** over the top 4 passages the agent sees: **hit@4**, the share of questions with an answer passage in the top 4; **MRR@4**, the mean of 1/rank of the first answer passage (1.0 = always first; 0 if none in the top 4); **latency** p50 and p95 of one search call, embedding request included.
- **Limits:** one person labelled the cases, and 24 questions is a small set: one question is about 4 points of hit@4. Read the numbers as a comparison between modes on the same cases, not as a general accuracy.

## Results (2026-12-29)

Run from a laptop in Israel against Supabase in us-west-2. Full table per case: [`evals/results/2026-12-29-retrieval.md`](../evals/results/2026-12-29-retrieval.md).

| Mode | hit@4 | MRR@4 | p50 ms | p95 ms | hit@4 exact | hit@4 mixed | hit@4 paraphrase |
|------|-------|-------|--------|--------|-------------|-------------|------------------|
| keyword | 83% | 0.61 | 631 | 712 | 100% (5) | 90% (10) | 67% (9) |
| semantic | 79% | 0.65 | 1386 | 1557 | 60% (5) | 90% (10) | 78% (9) |
| **hybrid** | **83%** | **0.78** | 1793 | 1921 | 80% (5) | 90% (10) | 78% (9) |

**What it shows:**

- **Hybrid ranks the right passage highest.** MRR 0.78 vs 0.65 (semantic) and 0.61 (keyword): in 18 of 24 cases its first passage is an answer, against 13 for semantic and 11 for keyword.
- **Each method covers the other's gap.** Keyword finds every exact term (5 of 5); semantic misses `PBI` and `AC 150/5060-5`. Semantic finds paraphrases keyword can't, such as "Who should check the capacity study?" (the passage says "independent 3rd party").
- **Hybrid is not perfect.** It lost `pbi_code` (keyword had it at rank 3, semantic not at all, and fusion pushed it out of the top 4). Three questions fail in every mode: `need_now` (the answer passage is mostly LaTeX formulas), `lead_time` and `heuristics` (worded far from the text). These are left in the set on purpose.
- **Latency is mostly network.** A bare `SELECT 1` from the same laptop takes 639 ms (p50), so the keyword query itself is almost free; semantic adds the Azure embedding call. The first hybrid version ran the two lists as two queries (p50 2,585 ms); fetching both in one query brought it to 1,793 ms with the same ranks.

## Run it

```bash
.venv/bin/python -m evals.retrieval
```

Needs `DATABASE_URL` and the embedding settings in `.env`, and the passages loaded (`python -m backend.rag`). It makes 49 embedding calls (well under a cent with `text-embedding-3-small`).
