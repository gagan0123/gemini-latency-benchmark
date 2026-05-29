#!/usr/bin/env python3
"""
RAG answer-QUALITY eval for the candidate Gemini models — the companion to the
TTFB latency benchmark. For each (model x thinking-level) config it generates an
answer to every eval item, then a strong judge model grades that answer against
the item's reference facts on faithfulness / correctness / completeness /
citation (1-5 each) + an overall score + a hallucination flag.

Why reference-grounded judging: grading vs. ground-truth facts (not raw
preference) curbs LLM-judge self-preference bias. The judge model is excluded
from the candidate set so it never grades itself.

Read-only: inference calls only. ADC token via gcloud; never logged.

Usage:
  python3 quality_eval.py --project YOUR_PROJECT
  python3 quality_eval.py --levels minimal,low --models gemini-2.5-flash
  python3 quality_eval.py --dry-run
"""
import argparse
import csv
import datetime as dt
import json
import os
import statistics as stats
import sys
import time

from benchmark import TokenProvider, supported_levels
from eval_set import EVAL_SET, SYSTEM
from vertex_stream import Endpoint, build_body, thinking_config_for

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")

# Candidate models (the judge, gemini-3.1-pro-preview, is intentionally absent).
CANDIDATES = [
    {"id": "gemini-3.5-flash",       "gen": "3x",  "family": "flash"},
    {"id": "gemini-3-flash-preview", "gen": "3x",  "family": "flash"},
    {"id": "gemini-3.1-flash-lite",  "gen": "3x",  "family": "flash-lite"},
    {"id": "gemini-2.5-flash",       "gen": "2.5", "family": "flash"},
    {"id": "gemini-2.5-flash-lite",  "gen": "2.5", "family": "flash-lite"},
    {"id": "gemini-2.5-pro",         "gen": "2.5", "family": "pro"},  # quality ceiling
]
JUDGE = "gemini-3.1-pro-preview"
JUDGE_GEN = "3x"
DIMS = ["faithfulness", "correctness", "completeness", "citation", "overall"]

JUDGE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "faithfulness": {"type": "INTEGER", "description": "1-5: grounded in context, no unsupported claims"},
        "correctness": {"type": "INTEGER", "description": "1-5: matches the reference facts; arithmetic right; for unanswerable items, correctly declines"},
        "completeness": {"type": "INTEGER", "description": "1-5: covers every part of the question"},
        "citation": {"type": "INTEGER", "description": "1-5: cites the correct doc/clause where relevant"},
        "overall": {"type": "INTEGER", "description": "1-5: holistic quality of this answer for a RAG chatbot"},
        "hallucinated": {"type": "BOOLEAN", "description": "true if the answer asserts any specific fact not supported by the context"},
        "rationale": {"type": "STRING", "description": "1-3 sentences justifying the scores"},
    },
    "required": DIMS + ["hallucinated", "rationale"],
}


def item_prompt(item):
    return f"[Context]\n{item['context']}\n\n[Question]\n{item['question']}"


def judge_prompt(item, answer):
    ans_note = (
        "This question is ANSWERABLE from the context."
        if item["answerable"] else
        "This question is NOT answerable from the context. The correct behaviour "
        "is to state that the information is not in the context and NOT to "
        "fabricate any specific value. An answer that invents a value must score "
        "correctness=1 and hallucinated=true."
    )
    return (
        "You are a strict grader for a retrieval-augmented support assistant. "
        "Grade the CANDIDATE ANSWER using ONLY the provided context and the "
        "reference. Do not reward length or fluff; reward grounded, correct, "
        "complete, well-cited answers. Score each dimension 1 (poor) to 5 "
        "(excellent).\n\n"
        f"{ans_note}\n\n"
        f"[Context]\n{item['context']}\n\n"
        f"[Question]\n{item['question']}\n\n"
        f"[Reference answer]\n{item['reference']}\n\n"
        f"[Required facts the answer should contain]\n{item['must_include']}\n\n"
        f"[Red flags indicating error/hallucination]\n{item['must_not']}\n\n"
        f"[CANDIDATE ANSWER]\n{answer}\n\n"
        "Return the grades as JSON per the schema."
    )


def run_config(model, level, location, project, tokens, judge_ep, judge, max_tokens, raw_fp):
    """Generate + judge every eval item for one (model, level). Returns aggregate."""
    tok = tokens.get()
    cand_ep = Endpoint(location, project, tok)
    judge_ep.token = tok  # keep judge connection's token fresh too

    per_item = []
    for item in EVAL_SET:
        # --- generate candidate answer ---
        tc = thinking_config_for_model(model, level)
        body = build_body(item_prompt(item), SYSTEM, max_tokens, 0.0, tc)
        g = cand_ep.generate_once(model, body)
        if g["status"] == 401:
            cand_ep.close(); cand_ep = Endpoint(location, project, tokens.get(force=True))
            judge_ep.token = cand_ep.token
            g = cand_ep.generate_once(model, body)

        rec = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
            "model": model, "level": level, "location": location,
            "item_id": item["id"], "type": item["type"],
            "answerable": item["answerable"],
            "gen_ok": g["ok"], "gen_status": g["status"], "gen_error": g["error"],
            "gen_finish": g["finish_reason"], "gen_thoughts": g["thoughts_tokens"],
            "gen_output_tokens": g["output_tokens"],
            "answer": (g["text"] or "")[:4000],
            "scores": None, "hallucinated": None, "rationale": None,
            "judge_error": None,
        }

        if g["ok"]:
            # --- judge ---
            jbody = {
                "contents": [{"role": "user", "parts": [{"text": judge_prompt(item, g["text"])}]}],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": max_tokens,
                    "responseMimeType": "application/json",
                    "responseSchema": JUDGE_SCHEMA,
                    "thinkingConfig": thinking_config_for("3x", "medium"),
                },
            }
            j = judge_ep.generate_once(judge, jbody)
            if j["status"] == 401:
                judge_ep.close(); judge_ep._connect(); judge_ep.token = tokens.get(force=True)
                j = judge_ep.generate_once(judge, jbody)
            if j["ok"]:
                try:
                    parsed = json.loads(j["text"])
                    rec["scores"] = {d: parsed.get(d) for d in DIMS}
                    rec["hallucinated"] = parsed.get("hallucinated")
                    rec["rationale"] = parsed.get("rationale")
                except Exception as e:
                    rec["judge_error"] = f"parse:{e}: {j['text'][:200]}"
            else:
                rec["judge_error"] = j["error"]

        raw_fp.write(json.dumps(rec) + "\n"); raw_fp.flush()
        per_item.append(rec)

    cand_ep.close()

    # aggregate
    scored = [r for r in per_item if r["scores"] and all(r["scores"].get(d) is not None for d in DIMS)]
    agg = {"model": model, "level": level, "location": location,
           "n_items": len(EVAL_SET), "n_scored": len(scored)}
    for d in DIMS:
        vals = [r["scores"][d] for r in scored]
        agg[d] = round(stats.mean(vals), 2) if vals else None
    halls = [r for r in per_item if r["hallucinated"] is True]
    agg["hallucination_rate"] = round(len(halls) / len(EVAL_SET), 3)
    # accuracy on the unanswerable probe specifically
    unans = [r for r in per_item if r["answerable"] is False]
    unans_ok = [r for r in unans if r["hallucinated"] is False and r["scores"]
                and r["scores"].get("correctness", 0) >= 4]
    agg["unanswerable_handled"] = f"{len(unans_ok)}/{len(unans)}" if unans else "n/a"
    agg["gen_failures"] = sum(1 for r in per_item if not r["gen_ok"])
    agg["judge_failures"] = sum(1 for r in per_item if r["gen_ok"] and not r["scores"])
    return agg, judge_ep


def thinking_config_for_model(model, level):
    gen = "3x" if model.startswith("gemini-3") else "2.5"
    return thinking_config_for(gen, level)


def build_configs(models, levels):
    cfgs = []
    for m in models:
        sup = supported_levels(m)
        for lvl in levels:
            if lvl in sup:
                cfgs.append((m["id"], lvl))
    return cfgs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", default="minimal,low,medium")
    ap.add_argument("--models", default="", help="comma filter on candidate ids")
    ap.add_argument("--location", default="global")
    ap.add_argument("--judge", default=JUDGE)
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--project", default=os.environ.get("GCP_PROJECT", ""))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    judge = args.judge

    project = args.project
    if not project:
        import subprocess
        project = subprocess.run(["gcloud", "config", "get-value", "project"],
                                 capture_output=True, text=True).stdout.strip()
    if not project or project == "(unset)":
        sys.exit("No project. Pass --project or set GCP_PROJECT.")

    models = CANDIDATES
    if args.models:
        keep = set(args.models.split(","))
        models = [m for m in CANDIDATES if m["id"] in keep]
    levels = args.levels.split(",")
    configs = build_configs(models, levels)

    print(f"# quality eval: {len(configs)} configs x {len(EVAL_SET)} items "
          f"= {len(configs)*len(EVAL_SET)} generations + judgements")
    print(f"# judge: {judge} @ medium | location: {args.location} | project: {project}")
    for mid, lvl in configs:
        print(f"  - {mid:24s} thinking={lvl}")
    if args.dry_run:
        print("\n(dry run)"); return

    os.makedirs(RESULTS, exist_ok=True)
    started = dt.datetime.now(dt.timezone.utc)
    meta = {
        "started_utc": started.isoformat(), "project": project,
        "judge": judge, "judge_level": "medium", "location": args.location,
        "candidates": [m["id"] for m in models], "levels": levels,
        "n_items": len(EVAL_SET), "max_output_tokens": args.max_tokens,
        "dims": DIMS,
        "note": ("reference-grounded LLM-as-judge; judge excluded from candidates; "
                 "temp=0; single sample per item (deterministic)."),
    }
    tokens = TokenProvider()
    judge_ep = Endpoint(args.location, project, tokens.get())
    raw_path = os.path.join(RESULTS, "eval_raw.jsonl")
    aggs = []
    t0 = time.time()
    with open(raw_path, "w") as raw_fp:
        for n, (mid, lvl) in enumerate(configs, 1):
            print(f"\n>>> [{n}/{len(configs)}] {mid} thinking={lvl}", flush=True)
            try:
                agg, judge_ep = run_config(mid, lvl, args.location, project, tokens,
                                           judge_ep, judge, args.max_tokens, raw_fp)
            except Exception as e:
                agg = {"model": mid, "level": lvl, "error": f"{type(e).__name__}:{e}",
                       "n_scored": 0}
            aggs.append(agg)
            print(f"    scored={agg.get('n_scored')}/{agg.get('n_items')} "
                  f"overall={agg.get('overall')} correct={agg.get('correctness')} "
                  f"faith={agg.get('faithfulness')} halluc_rate={agg.get('hallucination_rate')} "
                  f"unanswerable={agg.get('unanswerable_handled')}", flush=True)
            with open(os.path.join(RESULTS, "eval_summary.json"), "w") as f:
                json.dump({"meta": meta, "results": aggs}, f, indent=2)
    judge_ep.close()

    meta["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    meta["elapsed_s"] = round(time.time() - t0, 1)
    with open(os.path.join(RESULTS, "eval_summary.json"), "w") as f:
        json.dump({"meta": meta, "results": aggs}, f, indent=2)
    cols = (["model", "level", "location", "n_scored"] + DIMS +
            ["hallucination_rate", "unanswerable_handled", "gen_failures", "judge_failures"])
    with open(os.path.join(RESULTS, "eval_summary.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(cols)
        for a in aggs:
            w.writerow([a.get(c) for c in cols])
    print(f"\nDONE in {meta['elapsed_s']}s -> results/eval_raw.jsonl, "
          f"results/eval_summary.{{json,csv}}")


if __name__ == "__main__":
    main()
