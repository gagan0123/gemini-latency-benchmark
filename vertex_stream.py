"""
Core Vertex AI streaming helper — stdlib only (no pip deps).

Defines a single streaming generateContent call against Vertex AI and measures
TTFB precisely as: time from request-send to the first received *content* token
(an SSE chunk carrying answer text, not a thought/usage-only chunk).

Connection handling: a persistent keep-alive HTTPS connection is reused across
the warmup + measured requests for one endpoint. This isolates server-side
first-token latency plus one response network RTT — matching a warm chatbot
backend with a pooled client — instead of paying a fresh TLS handshake on every
call. The warmup request therefore also warms the TLS connection + model routing.
"""

import http.client
import json
import ssl
import time


# Maps a normalized thinking "level" to the wire parameter for a given model.
# Returns a dict to merge into generationConfig.thinkingConfig, or None to omit
# thinkingConfig entirely (let the model use its own default).
def thinking_config_for(generation, level):
    """generation: '3x' or '2.5'. level: minimal|low|medium|high (or 'default')."""
    if level == "default":
        return None
    if generation == "3x":
        # Gemini 3.x uses a categorical thinking_level enum.
        return {"thinkingLevel": level}
    # Gemini 2.5 uses an integer thinkingBudget (token budget).
    budget_map = {"minimal": 0, "low": 512, "medium": 4096, "high": 24576}
    return {"thinkingBudget": budget_map[level]}


def host_for(location):
    if location == "global":
        return "aiplatform.googleapis.com"
    return f"{location}-aiplatform.googleapis.com"


def build_body(prompt, system, max_output_tokens, temperature, thinking_cfg):
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
            # candidateCount default 1; topP left at model default for comparability
        },
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if thinking_cfg is not None:
        body["generationConfig"]["thinkingConfig"] = thinking_cfg
    return body


class Endpoint:
    """A reusable keep-alive connection to one (location, project) host."""

    def __init__(self, location, project, token, timeout=120):
        self.location = location
        self.project = project
        self.token = token
        self.timeout = timeout
        self.host = host_for(location)
        self._ctx = ssl.create_default_context()
        self.conn = None

    def _connect(self):
        self.conn = http.client.HTTPSConnection(
            self.host, timeout=self.timeout, context=self._ctx
        )

    def _ensure(self):
        if self.conn is None:
            self._connect()

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def stream_once(self, model, body):
        """
        Perform one streaming call. Returns a dict with:
          ok (bool), ttfb_ms (float|None), status (int|None),
          error (str|None), first_text (str|None), total_ms (float),
          thought_first (bool)  -- whether a thought-only chunk preceded content.
        TTFB = t(first content chunk) - t(just before send).
        """
        self._ensure()
        path = (
            f"/v1/projects/{self.project}/locations/{self.location}"
            f"/publishers/google/models/{model}:streamGenerateContent?alt=sse"
        )
        payload = json.dumps(body)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.project,
            "Accept": "text/event-stream",
        }

        result = {
            "ok": False,
            "ttfb_ms": None,
            "status": None,
            "error": None,
            "first_text": None,
            "total_ms": None,
            "thought_first": False,
            "thoughts_tokens": None,
            "output_tokens": None,
            "prompt_tokens": None,
            "finish_reason": None,
        }

        t0 = time.perf_counter()
        try:
            self.conn.request("POST", path, body=payload, headers=headers)
            resp = self.conn.getresponse()
        except Exception as e:
            # Connection died (often keep-alive timeout) -> reconnect & retry once.
            self.close()
            self._connect()
            t0 = time.perf_counter()
            try:
                self.conn.request("POST", path, body=payload, headers=headers)
                resp = self.conn.getresponse()
            except Exception as e2:
                result["error"] = f"conn:{type(e2).__name__}:{e2}"
                self.close()
                return result

        result["status"] = resp.status
        if resp.status != 200:
            # Read error body fully so the connection can be reused, then report.
            try:
                err_body = resp.read().decode("utf-8", "replace")
            except Exception:
                err_body = ""
                self.close()
            # Trim to a compact signal.
            msg = err_body.strip().replace("\n", " ")
            if len(msg) > 400:
                msg = msg[:400] + "..."
            result["error"] = msg or f"HTTP {resp.status}"
            # A non-200 may leave the connection in an odd state; be safe.
            self.close()
            return result

        # Stream SSE lines; find the first chunk carrying non-thought text, then
        # keep reading to the end to capture usageMetadata (proves thinking
        # engaged) and to leave the keep-alive connection reusable.
        got_content = False
        saw_thought = False
        usage = None
        buf = b""
        try:
            while True:
                chunk = resp.read(1)  # byte-at-a-time keeps TTFB timing tight
                if not chunk:
                    break
                buf += chunk
                if chunk != b"\n":
                    continue
                line = buf.decode("utf-8", "replace").strip()
                buf = b""
                if not line or not line.startswith("data:"):
                    continue
                data = line[len("data:"):].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if "usageMetadata" in obj:
                    usage = obj["usageMetadata"]
                for c in obj.get("candidates") or []:
                    if c.get("finishReason"):
                        result["finish_reason"] = c["finishReason"]
                if not got_content:
                    text, is_thought = _extract_text(obj)
                    if text:
                        if is_thought:
                            saw_thought = True
                            continue  # thought summary, not user-visible content
                        # First user-visible content token.
                        result["ttfb_ms"] = (time.perf_counter() - t0) * 1000.0
                        result["first_text"] = text[:80]
                        result["thought_first"] = saw_thought
                        got_content = True
            if usage:
                result["thoughts_tokens"] = usage.get("thoughtsTokenCount")
                result["output_tokens"] = usage.get("candidatesTokenCount")
                result["prompt_tokens"] = usage.get("promptTokenCount")
        except Exception as e:
            result["error"] = f"stream:{type(e).__name__}:{e}"
            self.close()
            return result

        result["total_ms"] = (time.perf_counter() - t0) * 1000.0
        result["ok"] = got_content
        if not got_content and result["error"] is None:
            result["error"] = "no-content-token (empty/blocked response)"
        return result


    def generate_once(self, model, body):
        """Non-streaming generateContent. Returns the FULL answer text plus
        finishReason/usage — used by the quality eval (which needs the whole
        answer, not just TTFB). Reuses the keep-alive connection."""
        self._ensure()
        path = (
            f"/v1/projects/{self.project}/locations/{self.location}"
            f"/publishers/google/models/{model}:generateContent"
        )
        payload = json.dumps(body)
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.project,
        }
        res = {"ok": False, "text": None, "status": None, "error": None,
               "finish_reason": None, "thoughts_tokens": None,
               "output_tokens": None, "prompt_tokens": None}
        try:
            self.conn.request("POST", path, body=payload, headers=headers)
            resp = self.conn.getresponse()
        except Exception:
            self.close(); self._connect()
            try:
                self.conn.request("POST", path, body=payload, headers=headers)
                resp = self.conn.getresponse()
            except Exception as e2:
                res["error"] = f"conn:{type(e2).__name__}:{e2}"; self.close(); return res
        res["status"] = resp.status
        raw = resp.read()
        if resp.status != 200:
            msg = raw.decode("utf-8", "replace").strip().replace("\n", " ")
            res["error"] = (msg[:400] + "...") if len(msg) > 400 else (msg or f"HTTP {resp.status}")
            self.close(); return res
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except Exception as e:
            res["error"] = f"parse:{e}"; return res
        cands = obj.get("candidates") or []
        if not cands:
            res["error"] = "blocked-or-empty:" + json.dumps(obj.get("promptFeedback", {}))[:200]
            return res
        c = cands[0]
        res["finish_reason"] = c.get("finishReason")
        parts = (c.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought"))
        res["text"] = text
        u = obj.get("usageMetadata") or {}
        res["thoughts_tokens"] = u.get("thoughtsTokenCount")
        res["output_tokens"] = u.get("candidatesTokenCount")
        res["prompt_tokens"] = u.get("promptTokenCount")
        res["ok"] = bool(text)
        if not text:
            res["error"] = res["error"] or f"no-text (finish={res['finish_reason']})"
        return res


def _extract_text(obj):
    """Return (text, is_thought) for the first text part in a streamed chunk."""
    cands = obj.get("candidates") or []
    for c in cands:
        content = c.get("content") or {}
        for part in content.get("parts") or []:
            t = part.get("text")
            if t:
                return t, bool(part.get("thought", False))
    return None, False
