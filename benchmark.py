#!/usr/bin/env python3
"""
Gemini Vertex AI streaming TTFB benchmark.

Measures time-to-first-(content)-token over streaming generateContent calls,
across (model x location x thinking-level), to choose a generation model for a
latency-sensitive streaming RAG chatbot.

Design (see REPORT.md for rationale):
  * TTFB = time from request send to first received user-visible content token.
  * Per endpoint: 1 warmup call (logged separately; also warms TLS + routing),
    then N measured calls, one at a time, with brief spacing (no concurrency).
  * Two tables share one deduped job set:
      - Region table : every model x every region, at a fixed thinking level.
      - Thinking table: every model x every supported thinking level @ global.
  * Availability/permission errors are captured as the availability signal.
  * Read-only: inference calls only. Token via ADC; never logged.

Usage:
  python3 benchmark.py [--reps N] [--spacing S] [--max-tokens T]
                       [--region-level L] [--phase all|region|thinking]
                       [--models a,b] [--regions x,y] [--dry-run]
ADC token is obtained via `gcloud auth application-default print-access-token`.
Project resolved from --project / env GCP_PROJECT / gcloud config.
"""
import argparse
import csv
import datetime as dt
import json
import os
import statistics as stats
import subprocess
import sys
import time
import urllib.request

from prompt_fixture import PROMPT, SYSTEM
from vertex_stream import Endpoint, build_body, thinking_config_for

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")

# --- Model registry: current Gemini text-generation models (discovered live) ---
MODELS = [
    {"id": "gemini-3.5-flash",        "gen": "3x",  "family": "flash"},
    {"id": "gemini-3-flash-preview",  "gen": "3x",  "family": "flash"},
    {"id": "gemini-3.1-flash-lite",   "gen": "3x",  "family": "flash-lite"},
    {"id": "gemini-3.1-pro-preview",  "gen": "3x",  "family": "pro"},
    {"id": "gemini-2.5-flash",        "gen": "2.5", "family": "flash"},
    {"id": "gemini-2.5-flash-lite",   "gen": "2.5", "family": "flash-lite"},
    {"id": "gemini-2.5-pro",          "gen": "2.5", "family": "pro"},
]

# global + an Asia (Mumbai, nearest the India runner), a US, and an EU region.
REGIONS = ["global", "asia-south1", "us-central1", "europe-west1"]

# Thinking levels each model accepts (empirically probed). 2.5 Pro can't disable
# thinking (budget 0 rejected), so it has no 'minimal'.
ALL_LEVELS = ["minimal", "low", "medium", "high"]


def supported_levels(model):
    if model["gen"] == "3x":
        return ALL_LEVELS
    if model["family"] == "pro":  # 2.5 Pro: no budget-0
        return ["low", "medium", "high"]
    return ALL_LEVELS  # 2.5 flash / flash-lite


# --------------------------- token provider --------------------------------
class TokenProvider:
    """Caches an ADC access token, refreshing when stale or forced. Never logs it."""

    def __init__(self, max_age_s=1500):
        self._tok = None
        self._ts = 0.0
        self.max_age = max_age_s

    def get(self, force=False):
        age = time.time() - self._ts
        if force or self._tok is None or age > self.max_age:
            out = subprocess.run(
                ["gcloud", "auth", "application-default", "print-access-token"],
                capture_output=True, text=True, timeout=60,
            )
            if out.returncode != 0:
                raise RuntimeError("failed to obtain ADC token: " + out.stderr.strip())
            self._tok = out.stdout.strip()
            self._ts = time.time()
        return self._tok


# --------------------------- stats helpers ---------------------------------
def percentile(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(ttfbs):
    if not ttfbs:
        return {}
    d = {
        "n": len(ttfbs),
        "mean_ms": round(stats.mean(ttfbs), 1),
        "median_ms": round(stats.median(ttfbs), 1),
        "min_ms": round(min(ttfbs), 1),
        "max_ms": round(max(ttfbs), 1),
        "stddev_ms": round(stats.stdev(ttfbs), 1) if len(ttfbs) > 1 else 0.0,
        "p90_ms": round(percentile(ttfbs, 90), 1),
        "p95_ms": round(percentile(ttfbs, 95), 1),
    }
    return d


# --------------------------- runner metadata -------------------------------
def runner_origin():
    try:
        req = urllib.request.Request("https://ipinfo.io/json",
                                     headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=8) as r:
            info = json.loads(r.read().decode())
        ip = info.get("ip", "")
        # Mask last octet to avoid storing a precise address.
        if ip.count(".") == 3:
            ip = ip.rsplit(".", 1)[0] + ".x"
        return {
            "ip_masked": ip,
            "city": info.get("city"),
            "region": info.get("region"),
            "country": info.get("country"),
            "org": info.get("org"),
            "loc": info.get("loc"),
            "timezone": info.get("timezone"),
        }
    except Exception as e:
        return {"error": f"origin lookup failed: {e}"}


# --------------------------- core run --------------------------------------
AVAIL_ERR_MARKERS = ("not found", "not_found", "404", "permission", "PERMISSION",
                     "not supported", "not available", "FAILED_PRECONDITION",
                     "is not allowed", "does not exist")


def is_unavailable(res):
    if res["status"] in (403, 404):
        return True
    err = (res.get("error") or "")
    return any(m in err for m in AVAIL_ERR_MARKERS)


def run_endpoint(job, tokens, project, reps, spacing, max_tokens, temperature, raw_fp):
    """Run warmup + measured calls for one (model, location, level). Returns agg."""
    model, gen, family = job["model"], job["gen"], job["family"]
    loc, level = job["location"], job["level"]
    tc = thinking_config_for(gen, level)
    body = build_body(PROMPT, SYSTEM, max_tokens, temperature, tc)

    token = tokens.get()
    ep = Endpoint(loc, project, token)

    def do_call(kind, idx):
        nonlocal ep
        r = ep.stream_once(model, body)
        if r["status"] == 401:  # token expired mid-run -> refresh + reconnect + retry
            ep.close()
            ep = Endpoint(loc, project, tokens.get(force=True))
            r = ep.stream_once(model, body)
        rec = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
            "model": model, "gen": gen, "family": family,
            "location": loc, "level": level, "kind": kind, "idx": idx,
            **r,
        }
        raw_fp.write(json.dumps(rec) + "\n")
        raw_fp.flush()
        return r

    # Warmup (logged separately).
    warm = do_call("warmup", 0)
    agg = {
        "model": model, "gen": gen, "family": family,
        "location": loc, "level": level,
        "thinking_cfg": tc,
        "available": True,
        "avail_error": None,
        "warmup_ttfb_ms": round(warm["ttfb_ms"], 1) if warm["ttfb_ms"] else None,
        "warmup_ok": warm["ok"],
    }

    if not warm["ok"]:
        # one confirm retry before declaring unavailable
        time.sleep(spacing)
        confirm = do_call("confirm", 0)
        if not confirm["ok"]:
            agg["available"] = False if (is_unavailable(warm) or is_unavailable(confirm)) else True
            agg["avail_error"] = warm["error"] or confirm["error"]
            agg["measured"] = {}
            agg["n_ok"] = 0
            agg["n_fail"] = 2
            ep.close()
            return agg

    # Measured calls.
    ttfbs, totals, thoughts, outs = [], [], [], []
    n_ok = n_fail = n_truncated = 0
    last_err = None
    for i in range(1, reps + 1):
        time.sleep(spacing)
        r = do_call("measured", i)
        if r["ok"] and r["ttfb_ms"] is not None:
            n_ok += 1
            ttfbs.append(r["ttfb_ms"])
            if r["total_ms"]:
                totals.append(r["total_ms"])
            if r["thoughts_tokens"] is not None:
                thoughts.append(r["thoughts_tokens"])
            if r["output_tokens"] is not None:
                outs.append(r["output_tokens"])
            if r.get("finish_reason") == "MAX_TOKENS":
                n_truncated += 1
        else:
            n_fail += 1
            last_err = r["error"]

    ep.close()
    agg["measured"] = summarize(ttfbs)
    agg["total_ms_median"] = round(stats.median(totals), 1) if totals else None
    agg["thoughts_tokens_median"] = round(stats.median(thoughts), 1) if thoughts else None
    agg["output_tokens_median"] = round(stats.median(outs), 1) if outs else None
    agg["n_ok"] = n_ok
    agg["n_fail"] = n_fail
    # If thinking hit the output cap, the thinking-level TTFB is an UNDERestimate.
    agg["thinking_truncated"] = n_truncated > 0
    agg["n_truncated"] = n_truncated
    if n_ok == 0 and last_err:
        agg["available"] = not is_unavailable({"status": None, "error": last_err})
        agg["avail_error"] = last_err
    return agg


def build_jobs(models, regions, region_level, phase):
    """Deduped set of (model, location, level) jobs feeding both tables.

    region_level == 'min' (default): the region table uses each model's FASTEST
    supported thinking level (minimal where allowed; 'low' for 2.5-Pro which
    cannot disable thinking) so regional/network differences are not drowned by
    multi-second thinking time. Per-model regional ranking is unaffected because
    thinking time is ~constant across regions for a given (model, level).
    """
    want = {}  # (model_id, loc, level) -> job dict

    def add(m, loc, lvl):
        key = (m["id"], loc, lvl)
        if key not in want:
            want[key] = {"model": m["id"], "gen": m["gen"], "family": m["family"],
                         "location": loc, "level": lvl}

    for m in models:
        if phase in ("all", "region"):
            lvl = supported_levels(m)[0] if region_level == "min" else region_level
            for loc in regions:
                add(m, loc, lvl)
        if phase in ("all", "thinking"):
            for lvl in supported_levels(m):
                add(m, "global", lvl)
    return list(want.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--spacing", type=float, default=0.5)
    # NOTE: maxOutputTokens caps thinking+output COMBINED for these models. A
    # small cap truncates thinking (finishReason=MAX_TOKENS) and silently
    # invalidates the thinking-level comparison, so we give generous headroom.
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--region-level", default="min",
                    help="'min' = each model's fastest supported level (isolates "
                         "network); or a fixed level name held constant")
    ap.add_argument("--phase", choices=["all", "region", "thinking"], default="all")
    ap.add_argument("--models", default="", help="comma filter on model ids")
    ap.add_argument("--regions", default="", help="comma filter on regions")
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT", ""))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    project = args.project
    if not project:
        out = subprocess.run(["gcloud", "config", "get-value", "project"],
                             capture_output=True, text=True)
        project = out.stdout.strip()
    if not project or project == "(unset)":
        sys.exit("No project. Pass --project or set GCP_PROJECT / gcloud config.")

    models = MODELS
    if args.models:
        keep = set(args.models.split(","))
        models = [m for m in MODELS if m["id"] in keep]
    regions = REGIONS
    if args.regions:
        regions = args.regions.split(",")

    jobs = build_jobs(models, regions, args.region_level, args.phase)

    os.makedirs(RESULTS, exist_ok=True)
    started = dt.datetime.now(dt.timezone.utc)
    meta = {
        "started_utc": started.isoformat(),
        "project": project,
        "runner_origin": runner_origin(),
        "config": {
            "reps": args.reps, "spacing_s": args.spacing,
            "max_output_tokens": args.max_tokens, "temperature": args.temperature,
            "region_level": args.region_level, "phase": args.phase,
            "regions": regions, "models": [m["id"] for m in models],
            "ttfb_definition": "send -> first user-visible content token (streaming)",
            "connection": "persistent keep-alive reused across warmup+measured per endpoint",
        },
        "prompt_chars": len(PROMPT),
        "n_endpoints": len(jobs),
    }
    print(f"# endpoints to run: {len(jobs)}  (project={project})")
    print(f"# runner origin: {meta['runner_origin'].get('city')}, "
          f"{meta['runner_origin'].get('country')} ({meta['runner_origin'].get('org')})")
    for j in jobs:
        print(f"  - {j['model']:28s} {j['location']:13s} thinking={j['level']}")
    if args.dry_run:
        print("\n(dry run, not executing)")
        return

    tokens = TokenProvider()
    raw_path = os.path.join(RESULTS, "raw_calls.jsonl")
    agg_results = []
    t_start = time.time()
    with open(raw_path, "w") as raw_fp:
        for n, job in enumerate(jobs, 1):
            label = f"[{n}/{len(jobs)}] {job['model']} @ {job['location']} thinking={job['level']}"
            print(f"\n>>> {label}", flush=True)
            try:
                agg = run_endpoint(job, tokens, project, args.reps, args.spacing,
                                   args.max_tokens, args.temperature, raw_fp)
            except Exception as e:
                agg = {**job, "available": None, "avail_error": f"runner-exc:{e}",
                       "measured": {}, "n_ok": 0, "n_fail": args.reps}
            agg_results.append(agg)
            if agg.get("available") and agg.get("measured"):
                m = agg["measured"]
                print(f"    available  warmup={agg['warmup_ttfb_ms']}ms  "
                      f"mean={m.get('mean_ms')}ms median={m.get('median_ms')}ms "
                      f"min={m.get('min_ms')} max={m.get('max_ms')} sd={m.get('stddev_ms')} "
                      f"thoughts_med={agg.get('thoughts_tokens_median')}  ({agg['n_ok']}/{args.reps} ok)",
                      flush=True)
            else:
                print(f"    UNAVAILABLE/err: {agg.get('avail_error')}", flush=True)
            # incremental aggregate dump
            with open(os.path.join(RESULTS, "endpoints.json"), "w") as f:
                json.dump({"meta": meta, "results": agg_results}, f, indent=2)

    meta["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    meta["elapsed_s"] = round(time.time() - t_start, 1)
    with open(os.path.join(RESULTS, "endpoints.json"), "w") as f:
        json.dump({"meta": meta, "results": agg_results}, f, indent=2)

    # CSV (flattened) for easy re-slicing.
    csv_path = os.path.join(RESULTS, "endpoints.csv")
    cols = ["model", "gen", "family", "location", "level", "available",
            "warmup_ttfb_ms", "n_ok", "n_fail",
            "mean_ms", "median_ms", "min_ms", "max_ms", "stddev_ms", "p90_ms", "p95_ms",
            "total_ms_median", "thoughts_tokens_median", "output_tokens_median",
            "thinking_truncated", "avail_error"]
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for a in agg_results:
            m = a.get("measured", {}) or {}
            w.writerow([
                a.get("model"), a.get("gen"), a.get("family"), a.get("location"),
                a.get("level"), a.get("available"), a.get("warmup_ttfb_ms"),
                a.get("n_ok"), a.get("n_fail"),
                m.get("mean_ms"), m.get("median_ms"), m.get("min_ms"), m.get("max_ms"),
                m.get("stddev_ms"), m.get("p90_ms"), m.get("p95_ms"),
                a.get("total_ms_median"), a.get("thoughts_tokens_median"),
                a.get("output_tokens_median"), a.get("thinking_truncated"),
                (a.get("avail_error") or "")[:200],
            ])
    with open(os.path.join(RESULTS, "run_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)

    print(f"\nDONE in {meta['elapsed_s']}s. Wrote:")
    print(f"  {raw_path}")
    print(f"  {os.path.join(RESULTS, 'endpoints.json')}")
    print(f"  {csv_path}")
    print(f"  {os.path.join(RESULTS, 'run_meta.json')}")


if __name__ == "__main__":
    main()
