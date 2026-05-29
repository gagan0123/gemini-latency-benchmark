# Gemini RAG answer-quality eval — report

- **Run (UTC):** 2026-05-29T09:25:01.205876+00:00 → 2026-05-29T09:43:29.163820+00:00 (1107.1 s)
- **Project:** `ai-readiness-awl`
- **Judge:** `gemini-3.1-pro-preview` @ medium thinking, reference-grounded rubric, structured JSON scores (1–5 per dimension).
- **Candidates:** `gemini-3.5-flash`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.5-pro` × thinking levels ['minimal', 'low', 'medium'] (17 configs).
- **Eval set:** 8 reference-grounded RAG items (see `eval_set.py`); temp=0, single deterministic sample per item.

> Companion to the TTFB latency report (`REPORT.md`). Quality is graded by a single LLM judge against ground-truth reference facts — directional, not absolute truth. See **Caveats**.

---

## TL;DR

- **Top quality overall:** `gemini-3.5-flash` @ minimal (overall 5.00/5).
- **Best at minimal thinking** (the fast interactive config): `gemini-3.5-flash` — overall 5.00/5 at ~1,096 ms TTFB. This is the latency-vs-quality sweet spot.
- **16/17** configs had a **0% hallucination rate** on the probe set; the rest invented facts on the unanswerable question and/or contradicted the context.
- **Thinking bought ~no quality on this workload** for 5/6 models — quality is already saturated at minimal, so the +2–13 s TTFB cost of thinking (see §3–4) is wasted on the interactive turn. Only `gemini-2.5-flash-lite` improved with thinking (it's the weakest at minimal).

---

## 1. Eval set

Each item is graded against reference facts; `answerable=No` items are hallucination probes (correct behaviour is to decline).

| id | type | answerable |
|---|---|---|
| `calc-billing-sla` | multi-step calculation | Yes |
| `lookup-retention` | factual lookup | Yes |
| `synthesis-400day` | cross-chunk synthesis | Yes |
| `unanswerable-enterprise-price` | unanswerable (hallucination probe) | **No** |
| `reasoning-sla-cap` | conditional reasoning (apply cap) | Yes |
| `compare-retention` | comparison | Yes |
| `distractor-rollover` | distractor resistance | Yes |
| `citation-replication-latency` | citation accuracy | Yes |

---

## 2. Quality leaderboard (mean scores, 1–5)

Sorted by overall. `halluc` = fraction of items with a fabricated/unsupported claim; `unans` = unanswerable probe handled correctly.

| model | lvl | faith | correct | complete | cite | overall | halluc | unans | n |
|---|---|---|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | minimal | 5.00 | 5.00 | 5.00 | 5.00 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-3.5-flash` | low | 5.00 | 5.00 | 5.00 | 5.00 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-3.5-flash` | medium | 5.00 | 5.00 | 4.88 | 5.00 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-3-flash-preview` | minimal | 5.00 | 5.00 | 5.00 | 5.00 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash` | minimal | 5.00 | 5.00 | 5.00 | 4.88 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-pro` | medium | 5.00 | 5.00 | 5.00 | 5.00 | **5.00** | 0.00 | 1/1 | 8/8 |
| `gemini-3-flash-preview` | low | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-3-flash-preview` | medium | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-3.1-flash-lite` | minimal | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-3.1-flash-lite` | medium | 5.00 | 4.88 | 4.75 | 4.88 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash` | low | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash` | medium | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash-lite` | low | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash-lite` | medium | 5.00 | 5.00 | 4.88 | 4.88 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-pro` | low | 5.00 | 5.00 | 4.88 | 5.00 | **4.88** | 0.00 | 1/1 | 8/8 |
| `gemini-3.1-flash-lite` | low | 4.88 | 4.75 | 4.88 | 4.88 | **4.62** | 0.00 | 1/1 | 8/8 |
| `gemini-2.5-flash-lite` | minimal | 4.75 | 4.62 | 4.62 | 5.00 | **4.50** | 0.12 | 1/1 | 8/8 |

---

## 3. Latency × quality tradeoff

Joins each config's **quality overall** (this report) to its **streaming TTFB median @ `global`** at the same thinking level (from `REPORT.md`). This is the decision table: what does extra TTFB actually buy?

| model | level | TTFB ms @global | quality overall | correctness | halluc |
|---|---|---|---|---|---|
| `gemini-2.5-flash` | minimal | 790 | **5.00** | 5.00 | 0.00 |
| `gemini-3.5-flash` | minimal | 1,096 | **5.00** | 5.00 | 0.00 |
| `gemini-3-flash-preview` | minimal | 1,408 | **5.00** | 5.00 | 0.00 |
| `gemini-3.5-flash` | low | 6,056 | **5.00** | 5.00 | 0.00 |
| `gemini-3.5-flash` | medium | 7,621 | **5.00** | 5.00 | 0.00 |
| `gemini-2.5-pro` | medium | 13,780 | **5.00** | 5.00 | 0.00 |
| `gemini-3.1-flash-lite` | minimal | 878 | **4.88** | 5.00 | 0.00 |
| `gemini-2.5-flash-lite` | low | 2,160 | **4.88** | 5.00 | 0.00 |
| `gemini-3.1-flash-lite` | medium | 2,872 | **4.88** | 4.88 | 0.00 |
| `gemini-2.5-flash` | low | 3,194 | **4.88** | 5.00 | 0.00 |
| `gemini-2.5-flash` | medium | 4,135 | **4.88** | 5.00 | 0.00 |
| `gemini-2.5-pro` | low | 5,069 | **4.88** | 5.00 | 0.00 |
| `gemini-3-flash-preview` | low | 5,454 | **4.88** | 5.00 | 0.00 |
| `gemini-3-flash-preview` | medium | 7,650 | **4.88** | 5.00 | 0.00 |
| `gemini-2.5-flash-lite` | medium | 8,048 | **4.88** | 5.00 | 0.00 |
| `gemini-3.1-flash-lite` | low | 1,336 | **4.62** | 4.75 | 0.00 |
| `gemini-2.5-flash-lite` | minimal | 673 | **4.50** | 4.62 | 0.12 |

---

## 4. Does thinking buy quality? (per-model lift vs TTFB cost)

For each model, the change in overall quality and TTFB going up the thinking levels. A flat quality column means thinking adds latency without accuracy on this workload.

| model | quality (overall by level) | TTFB by level |
|---|---|---|
| `gemini-3.5-flash` | minimal:5.00 → low:5.00 → medium:5.00 | minimal:1,096ms → low:6,056ms → medium:7,621ms |
| `gemini-3-flash-preview` | minimal:5.00 → low:4.88 → medium:4.88 | minimal:1,408ms → low:5,454ms → medium:7,650ms |
| `gemini-3.1-flash-lite` | minimal:4.88 → low:4.62 → medium:4.88 | minimal:878ms → low:1,336ms → medium:2,872ms |
| `gemini-2.5-flash` | minimal:5.00 → low:4.88 → medium:4.88 | minimal:790ms → low:3,194ms → medium:4,135ms |
| `gemini-2.5-flash-lite` | minimal:4.50 → low:4.88 → medium:4.88 | minimal:673ms → low:2,160ms → medium:8,048ms |
| `gemini-2.5-pro` | low:4.88 → medium:5.00 | low:5,069ms → medium:13,780ms |

---

## 5. Combined recommendation (latency + quality)

For the interactive streaming turn, **`gemini-2.5-flash` at minimal thinking** is the strongest latency-viable pick: overall 5.00/5 quality at ~790 ms TTFB with a 0% hallucination rate on the probe set. Use a higher thinking level or a Pro model only on paths where the quality column above actually rises enough to justify the multi-second TTFB cost shown in §3–4.

---

## 6. Caveats

- **Single LLM judge.** Scores come from one model (`gemini-3.1-pro-preview`); a different judge may grade differently. Reference-grounded rubrics reduce — but do not eliminate — judge self-preference bias; the judge shares the 3.x lineage with several candidates, so read small overall gaps (<~0.3) as ties.
- **Small eval set.** 8 items, one deterministic sample each — enough to rank and to catch clear failure modes (bad arithmetic, hallucination on the unanswerable probe), not to certify production accuracy. Expand `eval_set.py` for a hardening pass.
- **Domain is synthetic** (a fictional SaaS product) to keep references unambiguous; swap in real retrieved chunks + reference answers from your corpus for a representative read.
- **Quality only.** Cost/throughput are not scored here; combine with `REPORT.md` (latency) and pricing for the full picture.
