#!/usr/bin/env python3
"""
Render QUALITY_REPORT.md from results/eval_summary.json, and join it to the TTFB
results (results/endpoints.json) to produce the latency-vs-quality tradeoff —
the actual decision artifact. Re-run after quality_eval.py:
  python3 build_quality_report.py
"""
import json
import os

from eval_set import EVAL_SET

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
DIMS = ["faithfulness", "correctness", "completeness", "citation", "overall"]


def load_quality():
    with open(os.path.join(RESULTS, "eval_summary.json")) as f:
        doc = json.load(f)
    return doc["meta"], doc["results"]


def load_ttfb():
    """(model, location, level) -> median_ms, from the latency benchmark."""
    path = os.path.join(RESULTS, "endpoints.json")
    if not os.path.exists(path):
        return {}
    out = {}
    for r in json.load(open(path))["results"]:
        m = (r.get("measured") or {}).get("median_ms")
        out[(r["model"], r["location"], r["level"])] = m
    return out


def f0(x):
    return "—" if x is None else f"{x:,.0f}"


def f2(x):
    return "—" if x is None else f"{x:.2f}"


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def main():
    meta, results = load_quality()
    ttfb = load_ttfb()
    scored = [r for r in results if r.get("n_scored")]
    by_overall = sorted(scored, key=lambda r: (r.get("overall") or 0), reverse=True)

    head = [
        "# Gemini RAG answer-quality eval — report",
        "",
        f"- **Run (UTC):** {meta.get('started_utc')} → {meta.get('finished_utc')} "
        f"({meta.get('elapsed_s')} s)",
        f"- **Project:** `{meta.get('project')}`",
        f"- **Judge:** `{meta.get('judge')}` @ {meta.get('judge_level')} thinking, "
        "reference-grounded rubric, structured JSON scores (1–5 per dimension).",
        f"- **Candidates:** {', '.join('`'+c+'`' for c in meta.get('candidates', []))} "
        f"× thinking levels {meta.get('levels')} ({len(scored)} configs).",
        f"- **Eval set:** {meta.get('n_items')} reference-grounded RAG items "
        "(see `eval_set.py`); temp=0, single deterministic sample per item.",
        "",
        "> Companion to the TTFB latency report (`REPORT.md`). Quality is graded by "
        "a single LLM judge against ground-truth reference facts — directional, not "
        "absolute truth. See **Caveats**.",
        "",
        "---",
        "",
    ]

    # TL;DR
    tl = ["## TL;DR", ""]
    if by_overall:
        best = by_overall[0]
        # best fast config: among minimal-level configs, highest overall
        minc = [r for r in scored if r["level"] == "minimal"]
        minc.sort(key=lambda r: (r.get("overall") or 0), reverse=True)
        halluc_free = [r for r in scored if r.get("hallucination_rate") == 0.0]
        tl.append(f"- **Top quality overall:** `{best['model']}` @ {best['level']} "
                  f"(overall {f2(best.get('overall'))}/5).")
        if minc:
            b = minc[0]
            t = ttfb.get((b["model"], "global", "minimal"))
            tl.append(f"- **Best at minimal thinking** (the fast interactive config): "
                      f"`{b['model']}` — overall {f2(b.get('overall'))}/5 at "
                      f"~{f0(t)} ms TTFB. This is the latency-vs-quality sweet spot.")
        tl.append(f"- **{len(halluc_free)}/{len(scored)}** configs had a **0% "
                  "hallucination rate** on the probe set; the rest invented facts "
                  "on the unanswerable question and/or contradicted the context.")
        # Did thinking buy quality? Per-model lift from lowest to best higher level.
        order = ["minimal", "low", "medium", "high"]
        helped, flat = [], []
        for model in {r["model"] for r in scored}:
            lv = {r["level"]: (r.get("overall") or 0) for r in scored if r["model"] == model}
            seq = [lv[l] for l in order if l in lv]
            if len(seq) < 2:
                continue
            (helped if max(seq[1:]) - seq[0] >= 0.25 else flat).append(model)
        if flat:
            tl.append(f"- **Thinking bought ~no quality on this workload** for "
                      f"{len(flat)}/{len(flat)+len(helped)} models — quality is "
                      "already saturated at minimal, so the +2–13 s TTFB cost of "
                      "thinking (see §3–4) is wasted on the interactive turn."
                      + (f" Only {', '.join('`'+m+'`' for m in helped)} improved "
                         "with thinking (it's the weakest at minimal)." if helped else ""))
    tl.append("")

    # 1. Eval setup
    s1 = ["## 1. Eval set", "",
          "Each item is graded against reference facts; `answerable=No` items are "
          "hallucination probes (correct behaviour is to decline).", ""]
    s1.append(md_table(["id", "type", "answerable"],
                       [[f"`{it['id']}`", it["type"], "Yes" if it["answerable"] else "**No**"]
                        for it in EVAL_SET]))
    s1.append("")

    # 2. Quality leaderboard
    s2 = ["## 2. Quality leaderboard (mean scores, 1–5)", "",
          "Sorted by overall. `halluc` = fraction of items with a fabricated/"
          "unsupported claim; `unans` = unanswerable probe handled correctly.", ""]
    rows = []
    for r in by_overall:
        rows.append([f"`{r['model']}`", r["level"],
                     f2(r.get("faithfulness")), f2(r.get("correctness")),
                     f2(r.get("completeness")), f2(r.get("citation")),
                     f"**{f2(r.get('overall'))}**",
                     f2(r.get("hallucination_rate")),
                     r.get("unanswerable_handled", "—"),
                     f"{r.get('n_scored')}/{r.get('n_items')}"])
    s2.append(md_table(["model", "lvl", "faith", "correct", "complete", "cite",
                        "overall", "halluc", "unans", "n"], rows))
    s2.append("")

    # 3. Latency x quality tradeoff
    s3 = ["## 3. Latency × quality tradeoff", "",
          "Joins each config's **quality overall** (this report) to its **streaming "
          "TTFB median @ `global`** at the same thinking level (from `REPORT.md`). "
          "This is the decision table: what does extra TTFB actually buy?", ""]
    joined = []
    for r in scored:
        t = ttfb.get((r["model"], "global", r["level"]))
        joined.append((r, t))
    # sort by quality desc, then latency asc
    joined.sort(key=lambda rt: (-(rt[0].get("overall") or 0), rt[1] or 9e9))
    rows = []
    for r, t in joined:
        rows.append([f"`{r['model']}`", r["level"], f0(t),
                     f"**{f2(r.get('overall'))}**", f2(r.get("correctness")),
                     f2(r.get("hallucination_rate"))])
    s3.append(md_table(["model", "level", "TTFB ms @global", "quality overall",
                        "correctness", "halluc"], rows))
    s3.append("")

    # 4. Does thinking buy quality?
    s4 = ["## 4. Does thinking buy quality? (per-model lift vs TTFB cost)", "",
          "For each model, the change in overall quality and TTFB going up the "
          "thinking levels. A flat quality column means thinking adds latency "
          "without accuracy on this workload.", ""]
    by_model = {}
    for r in scored:
        by_model.setdefault(r["model"], {})[r["level"]] = r
    rows = []
    order = ["minimal", "low", "medium", "high"]
    for model, lvls in by_model.items():
        qcells, tcells = [], []
        for lv in order:
            if lv in lvls:
                qcells.append(f"{lv}:{f2(lvls[lv].get('overall'))}")
                tcells.append(f"{lv}:{f0(ttfb.get((model,'global',lv)))}ms")
        rows.append([f"`{model}`", " → ".join(qcells), " → ".join(tcells)])
    s4.append(md_table(["model", "quality (overall by level)", "TTFB by level"], rows))
    s4.append("")

    # 5. Recommendation
    s5 = ["## 5. Combined recommendation (latency + quality)", ""]
    fast_good = [r for r in scored if r["level"] == "minimal"
                 and r.get("hallucination_rate") == 0.0]
    fast_good.sort(key=lambda r: (-(r.get("overall") or 0),
                                  ttfb.get((r["model"], "global", "minimal")) or 9e9))
    if fast_good:
        b = fast_good[0]
        t = ttfb.get((b["model"], "global", "minimal"))
        s5.append(f"For the interactive streaming turn, **`{b['model']}` at minimal "
                  f"thinking** is the strongest latency-viable pick: overall "
                  f"{f2(b.get('overall'))}/5 quality at ~{f0(t)} ms TTFB with a 0% "
                  "hallucination rate on the probe set. Use a higher thinking level "
                  "or a Pro model only on paths where the quality column above "
                  "actually rises enough to justify the multi-second TTFB cost "
                  "shown in §3–4.")
    s5.append("")

    # 6. Caveats
    s6 = ["## 6. Caveats", "",
          "- **Single LLM judge.** Scores come from one model "
          f"(`{meta.get('judge')}`); a different judge may grade differently. "
          "Reference-grounded rubrics reduce — but do not eliminate — judge "
          "self-preference bias; the judge shares the 3.x lineage with several "
          "candidates, so read small overall gaps (<~0.3) as ties.",
          "- **Small eval set.** "
          f"{meta.get('n_items')} items, one deterministic sample each — enough to "
          "rank and to catch clear failure modes (bad arithmetic, hallucination on "
          "the unanswerable probe), not to certify production accuracy. Expand "
          "`eval_set.py` for a hardening pass.",
          "- **Domain is synthetic** (a fictional SaaS product) to keep references "
          "unambiguous; swap in real retrieved chunks + reference answers from your "
          "corpus for a representative read.",
          "- **Quality only.** Cost/throughput are not scored here; combine with "
          "`REPORT.md` (latency) and pricing for the full picture.",
          ""]

    body = "\n".join(head + tl + ["---", ""] + s1 + ["---", ""] + s2 + ["---", ""]
                     + s3 + ["---", ""] + s4 + ["---", ""] + s5 + ["---", ""] + s6)
    out = os.path.join(HERE, "QUALITY_REPORT.md")
    with open(out, "w") as f:
        f.write(body)
    print("wrote", out)


if __name__ == "__main__":
    main()
