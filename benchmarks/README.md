# `git-cortex` Reproducible Benchmark Suite

Reproducible evaluation harness comparing `git-cortex` against local retrieval baselines (`SQLite FTS5 BM25`, `Naive Git-Notes`) and optional competitor engines (`MemPalace` when installed) across:

1. **`W1`–`W6` Core Arena (`--suite w1_w6`):**
   - `W1a` Zero-keyword paraphrase retrieval
   - `W1b` Needle-in-haystack retrieval
   - `W1c` Preference update & stale suppression (`superseded_by`)
   - `W2a` Relative temporal offset resolution (`question_date` + `"four weeks ago"`, `"last month"`, `"yesterday"`)
   - `W2b` Point-in-time bitemporal KG (`entities` + `triples`, `query_entity(..., as_of=...)`)
   - `W3a` Bilingual UK/EN zero-overlap (`in_anchors` & `general_oob`)
   - `W3b` 2-hop associative tunnel walk (`A -> B -> C`)
   - `W4a`/`W4b` Code symbol lookup, code-blob `HEAD` staleness check, Gate-0 PII blocking, and Pearl `do(X)` harm blocking
   - `W5` 8-worker concurrent contention
   - `W6` 1,000-drawer sequential `remember` latency, query latency, disk footprint, and peak `VmHWM` RSS
2. **LongMemEval (`--suite longmemeval [--longmemeval-json path]`):**
   - Evaluates session/turn **Retrieval Recall (`R@1`, `R@5`, `R@10`, `NDCG@10`, `MRR`)** cleanly separated from End-to-End QA. Runs built-in deterministic mini-LongMemEval fixtures offline when `--longmemeval-json` is omitted, or the full 500-question `longmemeval_s_cleaned.json` dataset when supplied.
3. **LoCoMo (`--suite locomo [--locomo-json path]`):**
   - Evaluates multi-session retrieval recall (`R@1`, `R@5`, `R@10`) and optional extractive/token-F1 QA baseline (`end_to_end_qa`) cleanly separated under the **Epistemic Metric Firewall**.

## Epistemic Metric Firewall (Retrieval Recall vs. End-to-End QA Accuracy)

This harness **never** compares retrieval recall (`R@5` / `R@10`) side-by-side against end-to-end LLM-judge QA accuracy ($J$ / `F1` / `EM`) in the same column:

- **`retrieval_recall`:** Did the top-$K$ retrieved sessions/drawers contain the ground-truth evidence? (`R@1`, `R@5`, `R@10`, `NDCG@10`, `MRR`)
- **`end_to_end_qa`:** Did a downstream reader/LLM synthesize the exact answer? (`llm_judge_accuracy`, `token_f1`, `exact_match`; explicitly marked `null` / `not_run_offline` when no reader LLM is configured)

## Quick Usage

```bash
# Run offline W1..W6 + built-in LongMemEval/LoCoMo smoke suite (Markdown/JSON/QUIPU)
python benchmarks/run_competitor_benchmarks.py --suite all --format markdown
python benchmarks/run_competitor_benchmarks.py --suite all --format json --out /tmp/gc_bench.json

# Run full external datasets offline after downloading
python benchmarks/run_competitor_benchmarks.py --suite longmemeval \
  --longmemeval-json /path/to/longmemeval_s_cleaned.json --limit 500 --format json

python benchmarks/run_competitor_benchmarks.py --suite locomo \
  --locomo-json /path/to/locomo10.json --granularity session --format json
```
