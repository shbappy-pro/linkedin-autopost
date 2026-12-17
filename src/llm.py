"""Free AI providers with automatic fallback.

Order: Groq -> Gemini -> OpenRouter (free models). Any provider without an API
key is skipped. Model names change often on free tiers, so if a model is not set
(or stops working) the code asks the provider which models exist right now and
picks a suitable one by itself.
"""
import os
import re
import time

import requests

TIMEOUT = 90


class LLMError(Exception):
    pass


# ---------------------------------------------------------------- Gemini
def _gemini_models(key):
    r = requests.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"key": key, "pageSize": 200},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    names = []
    for m in r.json().get("models", []):
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        name = m["name"].split("/", 1)[-1]
        low = name.lower()
        if "flash" not in low or any(x in low for x in ("image", "tts", "audio", "live", "embedding", "thinking")):
            continue
        names.append(name)

    # Prefer stable "flash" over "flash-lite"/previews, newest version first.
    def score(n):
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", n)[:1]] or [0]
        return (
            "preview" not in n and "exp" not in n,
            "lite" not in n,
            nums[0],
        )

    return sorted(names, key=score, reverse=True)


def _gemini(prompt, key):
    preferred = os.getenv("GEMINI_MODEL", "").strip()
    candidates = ([preferred] if preferred else []) + _gemini_models(key)[:4]
    last = None
    for model in dict.fromkeys(candidates):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.95, "responseMimeType": "application/json"},
                },
                timeout=60,
            )
        except requests.RequestException as e:  # slow/overloaded model -> try the next one
            last = f"{model}: {e.__class__.__name__}"
            print(f"::warning::gemini model {model} timed out, trying next model")
            continue
        if r.ok:
            try:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"], f"gemini/{model}"
            except (KeyError, IndexError):
                last = f"{model}: empty response"
                continue
        last = f"{model}: HTTP {r.status_code} {r.text[:200]}"
    raise LLMError(last or "no Gemini model available")


# ---------------------------------------------------------------- OpenAI-compatible (Groq, OpenRouter)
def _chat(base, key, model, prompt, extra_headers=None):
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    headers.update(extra_headers or {})
    r = requests.post(
        f"{base}/chat/completions",
        headers=headers,
        json={
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.95,
        },
        timeout=TIMEOUT,
    )
    if not r.ok:
        raise LLMError(f"{model}: HTTP {r.status_code} {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def _groq(prompt, key):
    base = "https://api.groq.com/openai/v1"
    preferred = os.getenv("GROQ_MODEL", "").strip()
    models = []
    try:
        r = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT)
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
        skip = ("whisper", "tts", "guard", "embed", "vision", "audio", "prompt")
        ids = [i for i in ids if not any(s in i.lower() for s in skip)]
        # bigger instruct models write better posts
        big = [i for i in ids if re.search(r"(70b|120b|gpt-oss|qwen|llama-4|kimi)", i.lower())]
        models = big + [i for i in ids if i not in big]
    except requests.RequestException:
        pass
    last = None
    for model in dict.fromkeys(([preferred] if preferred else []) + models[:4]):
        try:
            return _chat(base, key, model, prompt), f"groq/{model}"
        except (LLMError, requests.RequestException, KeyError) as e:
            last = str(e)
    raise LLMError(last or "no Groq model available")


def _openrouter(prompt, key):
    base = "https://openrouter.ai/api/v1"
    preferred = os.getenv("OPENROUTER_MODEL", "").strip()
    models = []
    try:
        r = requests.get(f"{base}/models", timeout=TIMEOUT)
        r.raise_for_status()
        for m in r.json().get("data", []):
            p = m.get("pricing", {})
            if m["id"].endswith(":free") or (str(p.get("prompt")) == "0" and str(p.get("completion")) == "0"):
                models.append((m.get("context_length") or 0, m["id"]))
        models = [mid for _, mid in sorted(models, reverse=True)]
    except requests.RequestException:
        pass
    last = None
    for model in dict.fromkeys(([preferred] if preferred else []) + models[:5]):
        try:
            return _chat(base, key, model, prompt, {"X-Title": "linkedin-autopost"}), f"openrouter/{model}"
        except (LLMError, requests.RequestException, KeyError) as e:
            last = str(e)
    raise LLMError(last or "no free OpenRouter model available")


PROVIDERS = [  # Groq first: fastest and most reliable on the free tier
    ("GROQ_API_KEY", _groq),
    ("GEMINI_API_KEY", _gemini),
    ("OPENROUTER_API_KEY", _openrouter),
]


def complete(prompt):
    """Return (text, provider_label). Tries every configured provider in order."""
    errors = []
    for env, fn in PROVIDERS:
        key = os.getenv(env, "").strip()
        if not key:
            continue
        for attempt in range(2):
            try:
                return fn(prompt, key)
            except (LLMError, requests.RequestException) as e:
                name = env[:-8].lower()
                errors.append(f"{name}: {e}")
                print(f"::warning::{name} failed (try {attempt + 1}/2): {str(e)[:300]}")
                if attempt == 0:
                    time.sleep(5)
    raise LLMError("All AI providers failed or none configured:\n  " + "\n  ".join(errors))
