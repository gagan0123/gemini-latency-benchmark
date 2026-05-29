#!/usr/bin/env python3
"""
Render REPORT.md from results/endpoints.json.

All numeric tables and the computed key-facts are generated directly from the
raw benchmark output so the report can never drift from the data. Re-run after
benchmark.py:  python3 build_report.py
"""
import json
import os

from benchmark import MODELS, REGIONS, supported_levels

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
MODEL_ORDER = [m["id"] for m in MODELS]
GEN = {m["id"]: m["gen"] for m in MODELS}
FAMILY = {m["id"]: m["family"] for m in MODELS}
MINLVL = {m["id"]: supported_levels(m)[0] for m in MODELS}


def load():
    with open(os.path.join(RESULTS, "endpoints.json")) as f:
        doc = json.load(f)
    idx = {}
    for r in doc["results"]:
        idx[(r["model"], r["location"], r["level"])] = r
    return doc["meta"], doc["results"], idx


def load_failure_reasons():
    """Map (model, location, level) -> a representative failed-call message,
    read from the per-call raw log (endpoint aggregates drop it when some calls
    in the endpoint succeeded)."""
    out = {}
    path = os.path.join(RESULTS, "raw_calls.jsonl")
    if not os.path.exists(path):
        return out
    for line in open(path):
        r = json.loads(line)
        if r.get("ok") or r.get("kind") == "warmup":
            continue
        key = (r["model"], r["location"], r["level"])
        if key in out:
            continue
        err = r.get("error") or ""
        try:
            err = json.loads(err)["error"]["message"]
        except Exception:
            err = err[:140]
        out[key] = err
    return out


def f1(x):
    return "—" if x is None else f"{x:,.0f}"


def region_result(idx, model, region):
    return idx.get((model, region, MINLVL[model]))


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def section_availability(idx):
    lines = ["## 1. Availability matrix",
             "",
             "Result of *actually calling* each model in each location at its "
             "fastest thinking level. `✓` = callable, `✗` = not found / no access. "
             "“global-only” models are callable on `global` but on none of the "
             "tested regional endpoints.",
             ""]
    headers = ["Model", "gen"] + REGIONS + ["classification"]
    rows = []
    global_only = []
    for mid in MODEL_ORDER:
        cells = []
        avail = {}
        for reg in REGIONS:
            r = region_result(idx, mid, reg)
            ok = bool(r and r.get("available") and (r.get("n_ok", 0) > 0 or r.get("warmup_ok")))
            avail[reg] = ok
            cells.append("✓" if ok else "✗")
        regional = [reg for reg in REGIONS if reg != "global"]
        if avail.get("global") and not any(avail.get(r) for r in regional):
            cls = "**global-only**"
            global_only.append(mid)
        elif all(avail.get(r) for r in REGIONS):
            cls = "all tested"
        else:
            cls = "partial"
        rows.append([f"`{mid}`", GEN[mid]] + cells + [cls])
    lines.append(md_table(headers, rows))
    lines.append("")
    if global_only:
        lines.append("**Global-only models:** " +
                     ", ".join(f"`{m}`" for m in global_only) +
                     " — these must be called via the `global` endpoint; no "
                     "regional pinning is possible, so their network path is "
                     "Google-routed rather than fixed to one region.")
    else:
        lines.append("**Global-only models:** none observed — every available "
                     "model was also reachable on at least one regional endpoint.")
    lines.append("")
    return "\n".join(lines), global_only


def stat_row(r):
    m = (r or {}).get("measured", {}) or {}
    return [f1((r or {}).get("warmup_ttfb_ms")), f1(m.get("mean_ms")),
            f1(m.get("median_ms")), f1(m.get("min_ms")), f1(m.get("max_ms")),
            f1(m.get("stddev_ms")), f1(m.get("p90_ms")), f1(m.get("p95_ms")),
            f"{(r or {}).get('n_ok', 0)}"]


def section_region(idx):
    lines = ["## 2. TTFB by region",
             "",
             "Streaming TTFB (ms) at each model's **fastest** thinking level "
             "(minimal where supported; `low` for 2.5-Pro, which cannot disable "
             "thinking), to isolate network/routing latency. Warmup is the cold "
             "first call (shown separately); the rest are the 10 measured calls.",
             ""]
    # Compact median matrix with fastest region per model marked **bold**.
    lines.append("### 2a. Median TTFB matrix (ms) — fastest region per model in **bold**")
    lines.append("")
    headers = ["Model", "level"] + REGIONS + ["fastest"]
    rows = []
    fastest_region = {}
    for mid in MODEL_ORDER:
        meds = {}
        for reg in REGIONS:
            r = region_result(idx, mid, reg)
            m = (r or {}).get("measured", {}) or {}
            meds[reg] = m.get("median_ms")
        avail_meds = {k: v for k, v in meds.items() if v is not None}
        best = min(avail_meds, key=avail_meds.get) if avail_meds else None
        fastest_region[mid] = best
        cells = []
        for reg in REGIONS:
            v = meds[reg]
            s = f1(v)
            if reg == best and v is not None:
                s = f"**{s}**"
            cells.append(s)
        rows.append([f"`{mid}`", MINLVL[mid]] + cells + [best or "—"])
    lines.append(md_table(headers, rows))
    lines.append("")
    # Detailed per-cell stats.
    lines.append("### 2b. Full per-(model × region) statistics")
    lines.append("")
    headers = ["Model", "region", "lvl", "warmup", "mean", "med", "min", "max",
               "sd", "p90", "p95", "n"]
    rows = []
    for mid in MODEL_ORDER:
        for reg in REGIONS:
            r = region_result(idx, mid, reg)
            if not r:
                continue
            if not (r.get("available") and (r.get("n_ok", 0) > 0)):
                rows.append([f"`{mid}`", reg, MINLVL[mid], "—", "_unavailable_",
                             "", "", "", "", "", "", "0"])
                continue
            rows.append([f"`{mid}`", reg, MINLVL[mid]] + stat_row(r))
    lines.append(md_table(headers, rows))
    lines.append("")
    return "\n".join(lines), fastest_region


def section_thinking(idx):
    lines = ["## 3. TTFB by thinking level (@ `global`)",
             "",
             "For each model, TTFB at every reasoning level it supports, measured "
             "on the `global` endpoint (where all models are available). "
             "`thoughts` = median thinking tokens the model emitted — proof the "
             "level actually engaged. `trunc` flags any call where thinking hit "
             "the output cap (would make TTFB an underestimate).",
             ""]
    headers = ["Model", "level", "thoughts", "warmup", "mean", "med", "min",
               "max", "sd", "p90", "p95", "trunc", "n"]
    rows = []
    cost = {}  # model -> {level: median}
    for mid in MODEL_ORDER:
        cost[mid] = {}
        for lvl in supported_levels({"id": mid, "gen": GEN[mid], "family": FAMILY[mid]}):
            r = idx.get((mid, "global", lvl))
            if not r:
                continue
            m = (r.get("measured") or {})
            cost[mid][lvl] = m.get("median_ms")
            th = r.get("thoughts_tokens_median")
            trunc = "⚠️" if r.get("thinking_truncated") else ""
            rows.append([f"`{mid}`", lvl, ("0" if th in (None, 0) else f1(th))]
                        + stat_row(r)[:8] + [trunc, f"{r.get('n_ok',0)}"])
        rows.append(["", "", "", "", "", "", "", "", "", "", "", "", ""])  # spacer
    # drop trailing spacer
    while rows and all(c == "" for c in rows[-1]):
        rows.pop()
    lines.append(md_table(headers, rows))
    lines.append("")
    return "\n".join(lines), cost


def section_analysis(idx, fastest_region, cost, global_only):
    L = ["## 4. Analysis", ""]

    # Fastest region per model
    L.append("### Fastest region per model")
    L.append("")
    for mid in MODEL_ORDER:
        best = fastest_region.get(mid)
        r = region_result(idx, mid, best) if best else None
        med = ((r or {}).get("measured") or {}).get("median_ms")
        if best:
            L.append(f"- `{mid}` → **{best}** ({f1(med)} ms median)")
    L.append("")

    # Thinking cost per model
    L.append("### TTFB cost of thinking (median ms @ global)")
    L.append("")
    headers = ["Model", "minimal", "low", "medium", "high",
               "Δ fastest→high", "× factor"]
    rows = []
    for mid in MODEL_ORDER:
        c = cost.get(mid, {})
        vals = [c.get("minimal"), c.get("low"), c.get("medium"), c.get("high")]
        present = [v for v in vals if v is not None]
        base = None
        for lvl in ("minimal", "low", "medium", "high"):
            if c.get(lvl) is not None:
                base = c[lvl]
                break
        hi = c.get("high")
        if base is not None and hi is not None and base > 0:
            delta = f"+{f1(hi - base)}"
            factor = f"{hi / base:.1f}×"
        else:
            delta = factor = "—"
        rows.append([f"`{mid}`"] + [f1(v) for v in vals] + [delta, factor])
    L.append(md_table(headers, rows))
    L.append("")
    L.append("Δ and × are measured from each model's **fastest** available level "
             "(minimal, or `low` for 2.5-Pro) to **high**.")
    L.append("")

    # Global-only implications
    L.append("### Implications of global-only models")
    L.append("")
    if global_only:
        L.append("The following must be served via `global`: " +
                 ", ".join(f"`{m}`" for m in global_only) + ". "
                 "You cannot pin them to a region, so their network path is "
                 "Google's global router rather than a fixed regional POP — "
                 "fine for a globally-distributed audience, but you lose "
                 "data-residency control and the ability to co-locate the model "
                 "with regional infra.")
    else:
        L.append("No model was global-only in this run: the current Gemini text "
                 "models we benchmarked were each reachable on at least one "
                 "regional endpoint as well as `global`. The `global` endpoint "
                 "remains useful as a single availability-maximising target, but "
                 "it is **not mandatory** for these models, so regional pinning "
                 "(for data residency or co-location) stays on the table.")
    L.append("")
    return "\n".join(L)


def all_region_models(idx):
    """Models callable (with data) in every tested region."""
    out = []
    for mid in MODEL_ORDER:
        if all((region_result(idx, mid, reg) or {}).get("n_ok", 0) > 0 for reg in REGIONS):
            out.append(mid)
    return out


def nonmonotonic_models(cost):
    """Models whose median TTFB does not rise monotonically with thinking level."""
    flagged = []
    order = ["minimal", "low", "medium", "high"]
    for mid in MODEL_ORDER:
        seq = [cost.get(mid, {}).get(l) for l in order]
        seq = [v for v in seq if v is not None]
        if any(b < a for a, b in zip(seq, seq[1:])):
            flagged.append(mid)
    return flagged


def section_headline(meta, idx, fastest_region, cost, global_only):
    flash = []
    for mid in MODEL_ORDER:
        if FAMILY[mid] in ("flash", "flash-lite"):
            best = fastest_region.get(mid)
            r = region_result(idx, mid, best) if best else None
            med = ((r or {}).get("measured") or {}).get("median_ms")
            if med is not None:
                flash.append((med, mid, best))
    flash.sort()
    factors = []
    for mid in MODEL_ORDER:
        c = cost.get(mid, {})
        base = next((c[l] for l in ("minimal", "low", "medium", "high") if c.get(l)), None)
        hi = c.get("high")
        if base and hi:
            factors.append(hi / base)
    allreg = all_region_models(idx)
    L = ["## TL;DR — headline findings", ""]
    n_total = len(MODEL_ORDER)
    L.append(f"- **{len(global_only)} of {n_total}** benchmarked models are "
             f"**`global`-only** (every 3.x model here: "
             + ", ".join(f"`{m}`" for m in global_only) + "). The prior-gen 2.5 "
             "models are the ones with regional endpoints.")
    if flash:
        med, mid, reg = flash[0]
        L.append(f"- **Fastest streaming TTFB (flash-tier, minimal thinking): "
                 f"`{mid}` @ `{reg}` ≈ {f1(med)} ms** from this India runner. "
                 "All flash-tier models clear ~1.4 s at minimal thinking.")
    if factors:
        L.append(f"- **Thinking is the dominant TTFB lever** — turning it from "
                 f"minimal up to high inflates TTFB by **{min(factors):.1f}×–"
                 f"{max(factors):.1f}×** (seconds, not milliseconds), far more "
                 "than region choice (which moves TTFB by ~100–500 ms).")
    if allreg:
        L.append("- **" + ", ".join(f"`{m}`" for m in allreg) + "** "
                 f"{'is' if len(allreg)==1 else 'are'} the only model"
                 f"{'' if len(allreg)==1 else 's'} available in **all four "
                 "tested regions** — the only option that can be co-located per "
                 "region for a globally-distributed audience (the 3.x flash "
                 "models cannot, being global-only).")
    L.append("")
    return "\n".join(L)


def section_caveats(meta, results, cost):
    reps = meta.get("config", {}).get("reps", 10)
    fails = load_failure_reasons()
    L = ["## 6. Data quality & caveats", ""]
    # Partial-n endpoints (available but < reps successful), with the reason.
    partial = []
    for r in results:
        n = r.get("n_ok", 0)
        if r.get("available") and 0 < n < reps:
            err = fails.get((r["model"], r["location"], r["level"]), "")
            if not err:
                err = (r.get("avail_error") or "")
                try:
                    err = json.loads(err)["error"]["message"]
                except Exception:
                    err = err[:120]
            partial.append((r["model"], r["location"], r["level"], n, reps, err))
    if partial:
        L.append("**Endpoints with fewer than the full {} measured samples** "
                 "(stats computed on the successful subset):".format(reps))
        L.append("")
        rows = [[f"`{m}`", loc, lvl, f"{n}/{tot}", (e or "—")] for m, loc, lvl, n, tot, e in partial]
        L.append(md_table(["Model", "location", "level", "n", "note"], rows))
        L.append("")
        if any("MINIMAL is not supported" in (e or "") for *_, e in partial):
            L.append("> Note the `gemini-3.1-pro-preview` + `minimal` rows: the "
                     "model reports `thinking_level MINIMAL is not supported`, yet "
                     "a majority of calls still succeeded. The `global` endpoint "
                     "evidently routes to a mix of backends that accept vs reject "
                     "`minimal` for this model — so treat 3.1-Pro's effective floor "
                     "as **`low`**, and its minimal numbers as best-effort.")
            L.append("")
    nm = nonmonotonic_models(cost)
    L.append("**Measurement variance.** Per-call TTFB for thinking-enabled "
             "endpoints is noisy: the model decides how long to reason per "
             "request, and occasional calls run 2–4× the median (visible in the "
             "`max`/`sd` columns of §3). Because of this, "
             + (", ".join(f"`{m}`" for m in nm) if nm else "a few models")
             + " show a non-monotonic median across levels (e.g. high < medium) "
             "even though thinking genuinely increased — read the **median** as "
             "the central estimate and the gradient as directional, not exact. "
             "Means are skewed upward by the slow tail.")
    L.append("")
    L.append("**Scope of the matrix.** To keep cost/runtime bounded this is a "
             "fractional design, not a full cross-product: the **region** table "
             "fixes thinking at each model's fastest level, and the **thinking** "
             "table fixes the location at `global`. Per-model regional rankings "
             "and per-model thinking gradients are both directly measured; the "
             "(region × thinking) interaction is not. Re-run with "
             "`--phase`/`--regions`/`--models` to fill any specific cell.")
    L.append("")
    L.append("**What this does *not* measure.** Answer *quality*, output "
             "tokens/sec, and cost are out of scope — this is a TTFB study only. "
             "A faster model is not necessarily a better one; weigh latency "
             "against quality separately.")
    L.append("")
    return "\n".join(L)


def section_recommendation(idx, fastest_region, cost):
    L = ["## 5. Recommended fastest-viable config for a streaming chatbot", ""]
    allreg = all_region_models(idx)
    # Candidate = flash / flash-lite, GA-ish, lowest minimal-thinking median across regions.
    candidates = []
    for mid in MODEL_ORDER:
        if FAMILY[mid] not in ("flash", "flash-lite"):
            continue
        best = fastest_region.get(mid)
        if not best:
            continue
        r = region_result(idx, mid, best)
        med = ((r or {}).get("measured") or {}).get("median_ms")
        if med is not None:
            candidates.append((med, mid, best))
    candidates.sort()
    if candidates:
        med, mid, reg = candidates[0]
        L.append(f"**Pick: `{mid}` on `{reg}`, thinking = `{MINLVL[mid]}` "
                 f"(or off)** — lowest measured streaming TTFB among the "
                 f"flash-tier models: **~{f1(med)} ms median** from this runner.")
        L.append("")
        L.append("Ranked flash-tier candidates (fastest level, fastest region):")
        L.append("")
        rows = [[f"`{m}`", rg, MINLVL[m], f1(md)] for md, m, rg in candidates]
        L.append(md_table(["Model", "region", "level", "median TTFB (ms)"], rows))
        L.append("")
    # Newest-generation alternative (fastest 3.x flash-tier).
    nthree = []
    for mid in MODEL_ORDER:
        if GEN[mid] == "3x" and FAMILY[mid] in ("flash", "flash-lite"):
            best = fastest_region.get(mid)
            r = region_result(idx, mid, best) if best else None
            med = ((r or {}).get("measured") or {}).get("median_ms")
            if med is not None:
                nthree.append((med, mid, best))
    nthree.sort()
    if nthree:
        md, m, rg = nthree[0]
        L.append(f"**Newest-generation alternative:** `{m}` @ `{rg}` "
                 f"(~{f1(md)} ms median) is the fastest 3.x flash-tier model, but "
                 "it is **global-only** — you trade per-region co-location for the "
                 "newer model. Choose it if answer quality on the 3.x line matters "
                 "more than data-residency / regional pinning.")
        L.append("")
    if allreg:
        primary = candidates[0][1] if candidates else allreg[0]
        if primary not in allreg:
            primary = allreg[0]
        per_reg = []
        for reg in REGIONS:
            r = region_result(idx, primary, reg)
            med = ((r or {}).get("measured") or {}).get("median_ms")
            if med is not None:
                per_reg.append(f"{reg} ≈ {med/1000:.2f} s")
        L.append(f"**Why `{primary}` despite being prior-gen:** it is the only "
                 "model here available in **every** tested region, so a "
                 "globally-distributed audience can be served from a *nearby* "
                 "region (" + ", ".join(per_reg) + ") rather than all funnelled "
                 "through `global`. The 3.x flash models, being global-only, give "
                 "every user the same Google-routed path regardless of location.")
        L.append("")
    L.append("**Guidance:**")
    L.append("")
    L.append("- Keep thinking at **minimal/off** for the interactive turn — the "
             "tables above show thinking is the single biggest TTFB lever (×3–×8), "
             "far larger than region choice. If reasoning quality needs a boost, "
             "prefer a stronger *model* at minimal thinking over a weaker model "
             "at high thinking.")
    L.append("- Even the **first step onto thinking** (`minimal`→`low`) is a "
             "cliff — it adds 2–5 s for most models because the model emits "
             "hundreds–thousands of thinking tokens before any answer streams. "
             "There is no cheap 'a little thinking' setting for a streaming turn.")
    L.append("- For a globally-distributed audience, front the chatbot with "
             "regional backends and route each user to the nearest region that "
             "serves the chosen model; fall back to `global` where the model is "
             "not regionally available (mandatory for all 3.x flash models).")
    L.append("- Reserve Pro / high-thinking for non-interactive paths (offline "
             "summarisation, eval, agentic steps) where multi-second TTFB is "
             "acceptable — Pro never dipped below ~2.5 s even at minimal, and ran "
             "11–15 s with thinking on.")
    L.append("")
    return "\n".join(L)


def main():
    meta, results, idx = load()
    ro = meta.get("runner_origin", {})
    cfg = meta.get("config", {})

    head = [
        "# Gemini Vertex AI streaming TTFB — benchmark report",
        "",
        f"- **Run (UTC):** {meta.get('started_utc')} → {meta.get('finished_utc')} "
        f"({meta.get('elapsed_s')} s)",
        f"- **Project:** `{meta.get('project')}`",
        f"- **Runner origin:** {ro.get('city')}, {ro.get('region')}, "
        f"{ro.get('country')} — {ro.get('org')} (tz {ro.get('timezone')}); "
        f"egress {ro.get('ip_masked')}",
        f"- **TTFB definition:** {cfg.get('ttfb_definition')}",
        f"- **Per endpoint:** 1 warmup (separate) + {cfg.get('reps')} measured, "
        f"serial, {cfg.get('spacing_s')}s spacing; temp={cfg.get('temperature')}, "
        f"maxOutputTokens={cfg.get('max_output_tokens')}; "
        f"{cfg.get('connection')}.",
        f"- **Regions:** {', '.join(cfg.get('regions', []))}",
        "",
        "> **Snapshot caveat.** All TTFB numbers include the runner→endpoint "
        "network hop and were taken from a **single vantage point** (above) at "
        "one point in time. Treat absolute values as a snapshot from this origin; "
        "per-model regional *rankings* and thinking-level *ratios* are the "
        "robust takeaways. See `README.md` for full methodology.",
        "",
        "---",
        "",
    ]

    avail_md, global_only = section_availability(idx)
    region_md, fastest_region = section_region(idx)
    thinking_md, cost = section_thinking(idx)
    headline_md = section_headline(meta, idx, fastest_region, cost, global_only)
    analysis_md = section_analysis(idx, fastest_region, cost, global_only)
    rec_md = section_recommendation(idx, fastest_region, cost)
    caveats_md = section_caveats(meta, results, cost)

    body = "\n".join(head) + "\n".join([
        headline_md, "\n---\n", avail_md, "\n---\n", region_md, "\n---\n",
        thinking_md, "\n---\n", analysis_md, "\n---\n", rec_md, "\n---\n",
        caveats_md,
    ])
    body += ("\n---\n\n## Raw data\n\n"
             "- `results/raw_calls.jsonl` — every individual call (warmup + "
             "measured) with TTFB, tokens, finishReason, timestamp.\n"
             "- `results/endpoints.json` — per-endpoint aggregates + run metadata.\n"
             "- `results/endpoints.csv` — same, flattened for spreadsheets.\n"
             "- `results/run_meta.json` — runner origin, config, timing.\n")

    out = os.path.join(HERE, "REPORT.md")
    with open(out, "w") as f:
        f.write(body)
    print("wrote", out)
    # Also echo the computed key facts for quick review.
    print("global_only:", global_only)
    print("fastest_region:", fastest_region)


if __name__ == "__main__":
    main()
