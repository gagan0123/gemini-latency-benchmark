# Gemini Vertex AI streaming TTFB benchmark

Measures **time-to-first-token (TTFB)** for current Gemini text-generation models
on **Vertex AI**, across **regions** and **thinking levels**, to choose a
generation model for a latency-sensitive, streaming RAG chatbot.

TTFB is the metric that matters for a streaming chatbot: how long a user waits
before *any* answer text appears. Total time and tokens/sec are secondary.

## What it measures

- **Availability matrix** — which models are callable in which Vertex locations,
  including the `global` endpoint (some newest models are `global`-only).
- **TTFB by region** — streaming TTFB for each available (model × location), at
  each model's fastest thinking level (isolates network/routing latency).
- **TTFB by thinking level** — for each model, TTFB at every reasoning level it
  supports (`minimal/low/medium/high` for 3.x; `thinkingBudget` for 2.5).

### TTFB definition

Time from **request send** to the **first received user-visible content token**
over a streaming (`:streamGenerateContent?alt=sse`) call. Thinking summaries are
*not* streamed by default, so when reasoning is enabled the first content token
only arrives *after* the model finishes thinking — i.e. TTFB already captures the
full "user waits through thinking" delay. We verify this by recording
`thoughtsTokenCount` per call (it rises with the thinking level).

## Methodology (held constant for comparability)

- **Per endpoint** (one model × location × thinking level): 1 **warmup** call
  (logged separately — it's cold and also warms the TLS connection + model
  routing), then **10 measured** calls. Report mean, median, min, max, stddev,
  p90, p95.
- **One request at a time**, no concurrency (concurrency distorts latency), with
  ~0.5 s spacing between calls.
- **Identical prompt** for every call: a realistic RAG question with retrieved
  context (see `prompt_fixture.py`) so higher thinking levels actually engage.
- **Identical generation params**: `temperature=0`, `maxOutputTokens=16384`.
  > The large output cap is deliberate and load-bearing: `maxOutputTokens` caps
  > **thinking + output combined** for these models. A small cap (e.g. 128)
  > truncates thinking (`finishReason=MAX_TOKENS`) and makes "high" look as fast
  > as "minimal" — silently invalidating the thinking comparison. We give
  > headroom and flag any residual truncation in the results.
- **Persistent keep-alive connection** reused across an endpoint's warmup +
  measured calls, matching a warm chatbot backend with a pooled client (instead
  of paying a fresh TLS handshake every call). The warmup primes it.
- Errors (model-not-found / permission) are **captured as the availability
  signal**, never crash the run.

### Network origin (important caveat)

TTFB includes the network hop from the runner to the endpoint. This run executes
from a **single vantage point** (recorded in `results/run_meta.json`). Numbers
are a **point-in-time snapshot**; absolute TTFB to far regions includes that
network RTT. Per-model regional *ranking* is still valid. For true
region-to-region numbers you'd run the same script from a GCP VM in each region.

## Files

| File | Purpose |
|------|---------|
| `vertex_stream.py`  | Core stdlib-only streaming + non-streaming calls; precise TTFB timing |
| `prompt_fixture.py` | The single fixed RAG prompt used for every latency call |
| `benchmark.py`      | The TTFB latency runner (deliverable script) |
| `probe.py`          | One-off discovery of SSE structure + thinking params |
| `build_report.py`   | Renders `REPORT.md` (latency) from the raw results |
| `eval_set.py`       | Reference-grounded RAG items for the quality eval |
| `quality_eval.py`   | Answer-quality runner (LLM-as-judge, deliverable script) |
| `build_quality_report.py` | Renders `QUALITY_REPORT.md` + the latency×quality join |
| `results/`          | latency: `raw_calls.jsonl`, `endpoints.{json,csv}`, `run_meta.json`; quality: `eval_raw.jsonl`, `eval_summary.{json,csv}` |

## Quality eval (companion to the latency benchmark)

A faster model is not necessarily a better one, so `quality_eval.py` scores RAG
answer **quality** for the candidate models, to weigh against TTFB:

- For each (model × thinking-level) config it generates an answer to every item
  in `eval_set.py`, then a strong **judge** model (`gemini-3.1-pro-preview`,
  excluded from candidates so it never grades itself) scores the answer **against
  reference facts** on faithfulness / correctness / completeness / citation +
  an overall score + a hallucination flag (structured JSON, temp=0).
- The eval set includes a **hallucination probe** — an item whose answer is *not*
  in the context; the correct behaviour is to decline, not fabricate. This is the
  sharpest RAG quality differentiator.
- Reference-grounded grading (vs. raw preference) curbs LLM-judge self-preference
  bias; remaining caveats (single judge, small set) are stated in the report.

```bash
python3 quality_eval.py --project YOUR_PROJECT          # full run (~30-40 min)
python3 build_quality_report.py                         # -> QUALITY_REPORT.md
python3 quality_eval.py --levels minimal --models gemini-2.5-flash   # filters
```

`QUALITY_REPORT.md` joins the quality scores to the TTFB medians from `REPORT.md`
to produce the **latency × quality tradeoff** table — the actual decision artifact.

## Running it

Requires **Application Default Credentials** for a project with Vertex AI
enabled (read-only here — only inference calls are made):

```bash
gcloud auth application-default login          # if not already
python3 benchmark.py --project YOUR_PROJECT    # full run (~1h, ~$1-3)
python3 build_report.py                        # regenerate REPORT.md tables
```

Useful flags:

```bash
python3 benchmark.py --dry-run                       # print the job plan only
python3 benchmark.py --phase region                  # only the region sweep
python3 benchmark.py --phase thinking                # only the thinking sweep
python3 benchmark.py --models gemini-3.5-flash       # filter models
python3 benchmark.py --regions global,asia-south1    # filter regions
python3 benchmark.py --reps 5 --spacing 0.3          # cheaper/faster
```

No third-party Python packages are required (stdlib + `gcloud` CLI only).
