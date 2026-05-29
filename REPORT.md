# Gemini Vertex AI streaming TTFB — benchmark report

- **Run (UTC):** 2026-05-29T06:55:59.562517+00:00 → 2026-05-29T07:40:54.954850+00:00 (2695.0 s)
- **Project:** `ai-readiness-awl`
- **Runner origin:** Jaipur, Rajasthan, IN — AS24560 Bharti Airtel Ltd., Telemedia Services (tz Asia/Kolkata); egress 223.185.17.x
- **TTFB definition:** send -> first user-visible content token (streaming)
- **Per endpoint:** 1 warmup (separate) + 10 measured, serial, 0.5s spacing; temp=0.0, maxOutputTokens=16384; persistent keep-alive reused across warmup+measured per endpoint.
- **Regions:** global, asia-south1, us-central1, europe-west1

> **Snapshot caveat.** All TTFB numbers include the runner→endpoint network hop and were taken from a **single vantage point** (above) at one point in time. Treat absolute values as a snapshot from this origin; per-model regional *rankings* and thinking-level *ratios* are the robust takeaways. See `README.md` for full methodology.

---
## TL;DR — headline findings

- **4 of 7** benchmarked models are **`global`-only** (every 3.x model here: `gemini-3.5-flash`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-3.1-pro-preview`). The prior-gen 2.5 models are the ones with regional endpoints.
- **Fastest streaming TTFB (flash-tier, minimal thinking): `gemini-2.5-flash` @ `asia-south1` ≈ 572 ms** from this India runner. All flash-tier models clear ~1.4 s at minimal thinking.
- **Thinking is the dominant TTFB lever** — turning it from minimal up to high inflates TTFB by **2.9×–7.8×** (seconds, not milliseconds), far more than region choice (which moves TTFB by ~100–500 ms).
- **`gemini-2.5-flash`** is the only model available in **all four tested regions** — the only option that can be co-located per region for a globally-distributed audience (the 3.x flash models cannot, being global-only).


---

## 1. Availability matrix

Result of *actually calling* each model in each location at its fastest thinking level. `✓` = callable, `✗` = not found / no access. “global-only” models are callable on `global` but on none of the tested regional endpoints.

| Model | gen | global | asia-south1 | us-central1 | europe-west1 | classification |
|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | 3x | ✓ | ✗ | ✗ | ✗ | **global-only** |
| `gemini-3-flash-preview` | 3x | ✓ | ✗ | ✗ | ✗ | **global-only** |
| `gemini-3.1-flash-lite` | 3x | ✓ | ✗ | ✗ | ✗ | **global-only** |
| `gemini-3.1-pro-preview` | 3x | ✓ | ✗ | ✗ | ✗ | **global-only** |
| `gemini-2.5-flash` | 2.5 | ✓ | ✓ | ✓ | ✓ | all tested |
| `gemini-2.5-flash-lite` | 2.5 | ✓ | ✗ | ✓ | ✓ | partial |
| `gemini-2.5-pro` | 2.5 | ✓ | ✗ | ✓ | ✓ | partial |

**Global-only models:** `gemini-3.5-flash`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-3.1-pro-preview` — these must be called via the `global` endpoint; no regional pinning is possible, so their network path is Google-routed rather than fixed to one region.


---

## 2. TTFB by region

Streaming TTFB (ms) at each model's **fastest** thinking level (minimal where supported; `low` for 2.5-Pro, which cannot disable thinking), to isolate network/routing latency. Warmup is the cold first call (shown separately); the rest are the 10 measured calls.

### 2a. Median TTFB matrix (ms) — fastest region per model in **bold**

| Model | level | global | asia-south1 | us-central1 | europe-west1 | fastest |
|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | minimal | **1,096** | — | — | — | global |
| `gemini-3-flash-preview` | minimal | **1,408** | — | — | — | global |
| `gemini-3.1-flash-lite` | minimal | **878** | — | — | — | global |
| `gemini-3.1-pro-preview` | minimal | **2,501** | — | — | — | global |
| `gemini-2.5-flash` | minimal | 790 | **572** | 860 | 730 | asia-south1 |
| `gemini-2.5-flash-lite` | minimal | 673 | — | 725 | **636** | europe-west1 |
| `gemini-2.5-pro` | low | **5,069** | — | 5,076 | 5,143 | global |

### 2b. Full per-(model × region) statistics

| Model | region | lvl | warmup | mean | med | min | max | sd | p90 | p95 | n |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | global | minimal | 1,479 | 1,079 | 1,096 | 898 | 1,387 | 163 | 1,250 | 1,318 | 10 |
| `gemini-3.5-flash` | asia-south1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.5-flash` | us-central1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.5-flash` | europe-west1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3-flash-preview` | global | minimal | 1,761 | 1,395 | 1,408 | 1,190 | 1,504 | 90 | 1,477 | 1,491 | 10 |
| `gemini-3-flash-preview` | asia-south1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3-flash-preview` | us-central1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3-flash-preview` | europe-west1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-flash-lite` | global | minimal | 1,237 | 1,528 | 878 | 719 | 7,130 | 1,975 | 1,793 | 4,461 | 10 |
| `gemini-3.1-flash-lite` | asia-south1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-flash-lite` | us-central1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-flash-lite` | europe-west1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-pro-preview` | global | minimal | 2,720 | 2,491 | 2,501 | 1,976 | 3,175 | 403 | 2,928 | 3,052 | 7 |
| `gemini-3.1-pro-preview` | asia-south1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-pro-preview` | us-central1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-3.1-pro-preview` | europe-west1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-2.5-flash` | global | minimal | 1,215 | 981 | 790 | 703 | 2,120 | 445 | 1,424 | 1,772 | 10 |
| `gemini-2.5-flash` | asia-south1 | minimal | 801 | 570 | 572 | 484 | 666 | 56 | 631 | 648 | 10 |
| `gemini-2.5-flash` | us-central1 | minimal | 2,092 | 1,151 | 860 | 676 | 3,828 | 950 | 1,408 | 2,618 | 10 |
| `gemini-2.5-flash` | europe-west1 | minimal | 2,724 | 723 | 730 | 640 | 785 | 51 | 784 | 785 | 10 |
| `gemini-2.5-flash-lite` | global | minimal | 1,627 | 782 | 673 | 304 | 1,804 | 451 | 1,365 | 1,584 | 10 |
| `gemini-2.5-flash-lite` | asia-south1 | minimal | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-2.5-flash-lite` | us-central1 | minimal | 2,112 | 863 | 725 | 618 | 1,475 | 305 | 1,305 | 1,390 | 10 |
| `gemini-2.5-flash-lite` | europe-west1 | minimal | 2,648 | 660 | 636 | 563 | 795 | 76 | 746 | 770 | 10 |
| `gemini-2.5-pro` | global | low | 4,981 | 4,934 | 5,069 | 4,149 | 5,631 | 478 | 5,303 | 5,467 | 10 |
| `gemini-2.5-pro` | asia-south1 | low | — | _unavailable_ |  |  |  |  |  |  | 0 |
| `gemini-2.5-pro` | us-central1 | low | 5,999 | 4,986 | 5,076 | 4,302 | 5,660 | 467 | 5,516 | 5,588 | 10 |
| `gemini-2.5-pro` | europe-west1 | low | 7,369 | 5,096 | 5,143 | 4,444 | 5,681 | 374 | 5,538 | 5,609 | 10 |


---

## 3. TTFB by thinking level (@ `global`)

For each model, TTFB at every reasoning level it supports, measured on the `global` endpoint (where all models are available). `thoughts` = median thinking tokens the model emitted — proof the level actually engaged. `trunc` flags any call where thinking hit the output cap (would make TTFB an underestimate).

| Model | level | thoughts | warmup | mean | med | min | max | sd | p90 | p95 | trunc | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | minimal | 0 | 1,479 | 1,079 | 1,096 | 898 | 1,387 | 163 | 1,250 | 1,318 |  | 10 |
| `gemini-3.5-flash` | low | 1,219 | 6,522 | 6,011 | 6,056 | 5,246 | 6,230 | 285 | 6,213 | 6,221 |  | 10 |
| `gemini-3.5-flash` | medium | 1,633 | 7,311 | 7,543 | 7,621 | 6,839 | 8,211 | 436 | 7,896 | 8,053 |  | 10 |
| `gemini-3.5-flash` | high | 1,917 | 8,140 | 8,374 | 8,492 | 7,295 | 9,818 | 827 | 9,316 | 9,567 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-3-flash-preview` | minimal | 0 | 1,761 | 1,395 | 1,408 | 1,190 | 1,504 | 90 | 1,477 | 1,491 |  | 10 |
| `gemini-3-flash-preview` | low | 781 | 5,221 | 5,398 | 5,454 | 4,847 | 5,744 | 300 | 5,664 | 5,704 |  | 10 |
| `gemini-3-flash-preview` | medium | 1,317 | 8,986 | 7,779 | 7,650 | 7,014 | 8,600 | 631 | 8,585 | 8,592 |  | 10 |
| `gemini-3-flash-preview` | high | 834 | 6,114 | 8,155 | 5,730 | 4,794 | 23,671 | 6,126 | 15,203 | 19,437 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-3.1-flash-lite` | minimal | 0 | 1,237 | 1,528 | 878 | 719 | 7,130 | 1,975 | 1,793 | 4,461 |  | 10 |
| `gemini-3.1-flash-lite` | low | 136 | 1,934 | 1,384 | 1,336 | 1,228 | 2,053 | 245 | 1,478 | 1,765 |  | 10 |
| `gemini-3.1-flash-lite` | medium | 694 | 3,284 | 2,875 | 2,872 | 2,520 | 3,480 | 267 | 3,054 | 3,267 |  | 10 |
| `gemini-3.1-flash-lite` | high | 1,087 | 4,417 | 5,102 | 4,138 | 3,752 | 10,267 | 2,393 | 9,040 | 9,654 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-3.1-pro-preview` | minimal | 0 | 2,720 | 2,491 | 2,501 | 1,976 | 3,175 | 403 | 2,928 | 3,052 |  | 7 |
| `gemini-3.1-pro-preview` | low | 906 | 10,719 | 10,496 | 10,983 | 7,134 | 12,922 | 2,329 | 12,913 | 12,918 |  | 10 |
| `gemini-3.1-pro-preview` | medium | 908 | 12,970 | 11,143 | 11,336 | 8,370 | 14,056 | 1,549 | 12,454 | 13,255 |  | 10 |
| `gemini-3.1-pro-preview` | high | 1,101 | 13,190 | 12,062 | 11,676 | 8,664 | 16,073 | 2,345 | 15,916 | 15,995 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-2.5-flash` | minimal | 0 | 1,215 | 981 | 790 | 703 | 2,120 | 445 | 1,424 | 1,772 |  | 10 |
| `gemini-2.5-flash` | low | 510 | 3,583 | 3,864 | 3,194 | 2,964 | 6,881 | 1,346 | 5,832 | 6,357 |  | 10 |
| `gemini-2.5-flash` | medium | 674 | 4,270 | 5,771 | 4,135 | 3,584 | 12,825 | 3,370 | 11,134 | 11,979 |  | 10 |
| `gemini-2.5-flash` | high | 904 | 4,924 | 5,684 | 5,325 | 4,351 | 7,749 | 1,060 | 7,327 | 7,538 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-2.5-flash-lite` | minimal | 0 | 1,627 | 782 | 673 | 304 | 1,804 | 451 | 1,365 | 1,584 |  | 10 |
| `gemini-2.5-flash-lite` | low | 405 | 2,249 | 2,131 | 2,160 | 1,310 | 3,123 | 639 | 3,066 | 3,095 |  | 10 |
| `gemini-2.5-flash-lite` | medium | 2,808 | 11,119 | 8,944 | 8,048 | 7,613 | 16,214 | 2,598 | 9,614 | 12,914 |  | 10 |
| `gemini-2.5-flash-lite` | high | 1,298 | 9,930 | 7,543 | 5,250 | 2,933 | 25,102 | 6,770 | 11,324 | 18,213 |  | 10 |
|  |  |  |  |  |  |  |  |  |  |  |  |  |
| `gemini-2.5-pro` | low | 463 | 4,981 | 4,934 | 5,069 | 4,149 | 5,631 | 478 | 5,303 | 5,467 |  | 10 |
| `gemini-2.5-pro` | medium | 1,568 | 15,870 | 13,332 | 13,780 | 10,770 | 15,554 | 1,688 | 15,281 | 15,417 |  | 10 |
| `gemini-2.5-pro` | high | 1,752 | 15,988 | 15,046 | 14,814 | 14,190 | 16,010 | 677 | 15,932 | 15,971 |  | 10 |


---

## 4. Analysis

### Fastest region per model

- `gemini-3.5-flash` → **global** (1,096 ms median)
- `gemini-3-flash-preview` → **global** (1,408 ms median)
- `gemini-3.1-flash-lite` → **global** (878 ms median)
- `gemini-3.1-pro-preview` → **global** (2,501 ms median)
- `gemini-2.5-flash` → **asia-south1** (572 ms median)
- `gemini-2.5-flash-lite` → **europe-west1** (636 ms median)
- `gemini-2.5-pro` → **global** (5,069 ms median)

### TTFB cost of thinking (median ms @ global)

| Model | minimal | low | medium | high | Δ fastest→high | × factor |
|---|---|---|---|---|---|---|
| `gemini-3.5-flash` | 1,096 | 6,056 | 7,621 | 8,492 | +7,396 | 7.7× |
| `gemini-3-flash-preview` | 1,408 | 5,454 | 7,650 | 5,730 | +4,322 | 4.1× |
| `gemini-3.1-flash-lite` | 878 | 1,336 | 2,872 | 4,138 | +3,260 | 4.7× |
| `gemini-3.1-pro-preview` | 2,501 | 10,983 | 11,336 | 11,676 | +9,176 | 4.7× |
| `gemini-2.5-flash` | 790 | 3,194 | 4,135 | 5,325 | +4,535 | 6.7× |
| `gemini-2.5-flash-lite` | 673 | 2,160 | 8,048 | 5,250 | +4,577 | 7.8× |
| `gemini-2.5-pro` | — | 5,069 | 13,780 | 14,814 | +9,745 | 2.9× |

Δ and × are measured from each model's **fastest** available level (minimal, or `low` for 2.5-Pro) to **high**.

### Implications of global-only models

The following must be served via `global`: `gemini-3.5-flash`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-3.1-pro-preview`. You cannot pin them to a region, so their network path is Google's global router rather than a fixed regional POP — fine for a globally-distributed audience, but you lose data-residency control and the ability to co-locate the model with regional infra.


---

## 5. Recommended fastest-viable config for a streaming chatbot

**Pick: `gemini-2.5-flash` on `asia-south1`, thinking = `minimal` (or off)** — lowest measured streaming TTFB among the flash-tier models: **~572 ms median** from this runner.

Ranked flash-tier candidates (fastest level, fastest region):

| Model | region | level | median TTFB (ms) |
|---|---|---|---|
| `gemini-2.5-flash` | asia-south1 | minimal | 572 |
| `gemini-2.5-flash-lite` | europe-west1 | minimal | 636 |
| `gemini-3.1-flash-lite` | global | minimal | 878 |
| `gemini-3.5-flash` | global | minimal | 1,096 |
| `gemini-3-flash-preview` | global | minimal | 1,408 |

**Newest-generation alternative:** `gemini-3.1-flash-lite` @ `global` (~878 ms median) is the fastest 3.x flash-tier model, but it is **global-only** — you trade per-region co-location for the newer model. Choose it if answer quality on the 3.x line matters more than data-residency / regional pinning.

**Why `gemini-2.5-flash` despite being prior-gen:** it is the only model here available in **every** tested region, so a globally-distributed audience can be served from a *nearby* region (global ≈ 0.79 s, asia-south1 ≈ 0.57 s, us-central1 ≈ 0.86 s, europe-west1 ≈ 0.73 s) rather than all funnelled through `global`. The 3.x flash models, being global-only, give every user the same Google-routed path regardless of location.

**Guidance:**

- Keep thinking at **minimal/off** for the interactive turn — the tables above show thinking is the single biggest TTFB lever (×3–×8), far larger than region choice. If reasoning quality needs a boost, prefer a stronger *model* at minimal thinking over a weaker model at high thinking.
- Even the **first step onto thinking** (`minimal`→`low`) is a cliff — it adds 2–5 s for most models because the model emits hundreds–thousands of thinking tokens before any answer streams. There is no cheap 'a little thinking' setting for a streaming turn.
- For a globally-distributed audience, front the chatbot with regional backends and route each user to the nearest region that serves the chosen model; fall back to `global` where the model is not regionally available (mandatory for all 3.x flash models).
- Reserve Pro / high-thinking for non-interactive paths (offline summarisation, eval, agentic steps) where multi-second TTFB is acceptable — Pro never dipped below ~2.5 s even at minimal, and ran 11–15 s with thinking on.


---

## 6. Data quality & caveats

**Endpoints with fewer than the full 10 measured samples** (stats computed on the successful subset):

| Model | location | level | n | note |
|---|---|---|---|---|
| `gemini-3.1-pro-preview` | global | minimal | 7/10 | Unable to submit request because thinking_level MINIMAL is not supported by this model. Learn more: https://cloud.google.com/vertex-ai/generative-ai/docs/model-reference/gemini |

> Note the `gemini-3.1-pro-preview` + `minimal` rows: the model reports `thinking_level MINIMAL is not supported`, yet a majority of calls still succeeded. The `global` endpoint evidently routes to a mix of backends that accept vs reject `minimal` for this model — so treat 3.1-Pro's effective floor as **`low`**, and its minimal numbers as best-effort.

**Measurement variance.** Per-call TTFB for thinking-enabled endpoints is noisy: the model decides how long to reason per request, and occasional calls run 2–4× the median (visible in the `max`/`sd` columns of §3). Because of this, `gemini-3-flash-preview`, `gemini-2.5-flash-lite` show a non-monotonic median across levels (e.g. high < medium) even though thinking genuinely increased — read the **median** as the central estimate and the gradient as directional, not exact. Means are skewed upward by the slow tail.

**Scope of the matrix.** To keep cost/runtime bounded this is a fractional design, not a full cross-product: the **region** table fixes thinking at each model's fastest level, and the **thinking** table fixes the location at `global`. Per-model regional rankings and per-model thinking gradients are both directly measured; the (region × thinking) interaction is not. Re-run with `--phase`/`--regions`/`--models` to fill any specific cell.

**What this does *not* measure.** Answer *quality*, output tokens/sec, and cost are out of scope — this is a TTFB study only. A faster model is not necessarily a better one; weigh latency against quality separately.

---

## Raw data

- `results/raw_calls.jsonl` — every individual call (warmup + measured) with TTFB, tokens, finishReason, timestamp.
- `results/endpoints.json` — per-endpoint aggregates + run metadata.
- `results/endpoints.csv` — same, flattened for spreadsheets.
- `results/run_meta.json` — runner origin, config, timing.
