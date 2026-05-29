"""
Discovery probe (run once, informs the benchmark config):
  1. Confirm SSE first-content extraction works.
  2. Discover which thinking parameters each model generation accepts, by sending
     one call per candidate level and recording ok/status/error.

Token is read from env GCP_TOKEN (never logged). Project from env GCP_PROJECT.
Usage: GCP_TOKEN=$(...) GCP_PROJECT=... python3 probe.py
"""
import json
import os
import sys

from prompt_fixture import PROMPT, SYSTEM
from vertex_stream import Endpoint, build_body, thinking_config_for

TOKEN = os.environ["GCP_TOKEN"]
PROJECT = os.environ["GCP_PROJECT"]

# (model, generation, location, candidate-levels)
PROBES = [
    ("gemini-2.5-flash", "2.5", "us-central1", ["minimal", "low", "medium", "high"]),
    ("gemini-2.5-pro", "2.5", "us-central1", ["minimal", "low", "high"]),
    ("gemini-3.5-flash", "3x", "global", ["minimal", "low", "medium", "high"]),
    ("gemini-3.1-flash-lite", "3x", "global", ["minimal", "low", "medium", "high"]),
    ("gemini-3.1-pro-preview", "3x", "global", ["low", "high"]),
]


def main():
    for model, gen, loc, levels in PROBES:
        print(f"\n===== {model}  ({gen})  @ {loc} =====")
        ep = Endpoint(loc, PROJECT, TOKEN)
        for lvl in levels:
            tc = thinking_config_for(gen, lvl)
            body = build_body(PROMPT, SYSTEM, max_output_tokens=128,
                              temperature=0.0, thinking_cfg=tc)
            r = ep.stream_once(model, body)
            tag = f"thinking={lvl:8s} cfg={json.dumps(tc)}"
            if r["ok"]:
                print(f"  OK   {tag}  ttfb={r['ttfb_ms']:.0f}ms thought_first={r['thought_first']} "
                      f"first={r['first_text']!r}")
            else:
                print(f"  FAIL {tag}  status={r['status']} err={r['error']}")
        ep.close()


if __name__ == "__main__":
    main()
