"""Databricks Foundation Model API via the OpenAI-compatible client, with retries and JSON repair."""
import json
import os
import random
import re
import threading
import time

_client = None
_lock = threading.Lock()


def client():
    global _client
    with _lock:
        if _client is None:
            from databricks.sdk import WorkspaceClient
            _client = WorkspaceClient().serving_endpoints.get_open_ai_client()
    return _client


def swarm_model():
    return os.environ.get("SWARM_MODEL") or "databricks-meta-llama-3-3-70b-instruct"


def orch_model():
    return os.environ.get("ORCH_MODEL") or swarm_model()


def swarm_pool():
    """Persona calls are spread over several endpoints: each has its own workspace QPS limit."""
    extra = [m.strip() for m in os.environ.get("SWARM_POOL", "").split(",") if m.strip()]
    pool = [swarm_model()] + [m for m in extra if m != swarm_model()]
    return pool


PER_MODEL_CONCURRENCY = int(os.environ.get("PER_MODEL_CONCURRENCY", "6"))
_sems = {}


def _sem(model):
    with _lock:
        if model not in _sems:
            _sems[model] = threading.BoundedSemaphore(PER_MODEL_CONCURRENCY)
        return _sems[model]


def _status(e):
    return getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)


def chat(model, system, user, temperature=0.7, max_tokens=350, timeout=20):
    delays = [0.5, 1, 2, 4, 6, 8]
    for attempt in range(len(delays) + 1):
        try:
            with _sem(model):
                resp = client().with_options(timeout=timeout, max_retries=0).chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    temperature=temperature, max_tokens=max_tokens)
            content = resp.choices[0].message.content
            if isinstance(content, list):  # some reasoning models return content blocks
                content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
            return content or ""
        except Exception as e:  # noqa: BLE001
            code = _status(e)
            retryable = code is None or code == 429 or code >= 500
            if attempt >= len(delays) or not retryable:
                raise
            if code == 429:
                time.sleep(delays[attempt] + random.uniform(0, 1.5))
            else:
                time.sleep(delays[attempt])
                timeout = min(timeout * 1.5, 60)


def parse_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        blob = m.group(0)
        blob = re.sub(r"//[^\n\"]*\n", "\n", blob)        # strip // comments
        blob = re.sub(r",\s*([}\]])", r"\1", blob)          # trailing commas
        return json.loads(blob)
    raise ValueError(f"no JSON object in: {text[:200]!r}")


def call_json(model, system, user, temperature=0.7, max_tokens=350):
    """Returns (parsed_dict, raw_text). Retries once on unparseable output."""
    last = None
    for _ in range(2):
        raw = chat(model, system, user, temperature, max_tokens)
        try:
            return parse_json(raw), raw
        except Exception as e:  # noqa: BLE001
            last = e
    raise last
