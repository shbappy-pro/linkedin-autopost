"""Cross-post the day's LinkedIn post to the SH Bappy Facebook Page, in Bangla.

Same card image (1080x1350 already fits the Facebook feed), caption translated to
natural Bangla by the same free AI providers. Needs two repo secrets:
FB_PAGE_ID and FB_PAGE_TOKEN (a never-expiring Page token with pages_manage_posts).
"""
import json
import os
import re

import requests

from llm import LLMError, _gemini_models, complete

GRAPH = "https://graph.facebook.com/" + (os.getenv("FB_API_VERSION") or "v25.0")

PROMPT = """Translate this LinkedIn post into natural, fluent Bangla (Bengali script) for a Facebook Page.
Rules:
- Write it the way a Bangladeshi designer would actually say it, not word-for-word.
- Keep design/tool terms people use in English as they are (Figma, UI/UX, typography, motion, brand, client...).
- Keep the same line breaks, numbering and the closing question.
- Keep the hashtags exactly as they are, in English, on the last line.
- Use standard Bangladeshi চলিত ভাষা, always address the reader as "আপনি" (দিন, রাখুন — never দেন/করো).
- Every sentence must make sense to a Bangla reader; rephrase instead of translating literally.
- No extra intro or notes.
Reply as JSON only: {{"post": "<the Bangla post>"}}

POST:
{post}
"""


def enabled():
    return bool(os.getenv("FB_PAGE_ID", "").strip() and os.getenv("FB_PAGE_TOKEN", "").strip())


def _gemini_translate(prompt, key):
    """Gemini with thinking off and a long timeout: translation needs no reasoning, and the
    'thinking' default is what made the flash models time out. Lite models are tried too."""
    models = _gemini_models(key)
    lite = [m for m in models if "lite" in m]
    order = list(dict.fromkeys(models[:3] + lite[:2]))
    last = None
    for model in order:
        for thinking in (True, False):
            cfg = {"temperature": 0.4, "responseMimeType": "application/json"}
            if thinking:
                cfg["thinkingConfig"] = {"thinkingBudget": 0}
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  params={"key": key}, timeout=150,
                                  json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
            except requests.RequestException as e:
                last = f"{model}: {e.__class__.__name__}"
                break
            if r.status_code == 400 and thinking:
                continue  # this model does not accept the thinking setting - ask again without it
            if r.ok:
                try:
                    return r.json()["candidates"][0]["content"]["parts"][0]["text"], f"gemini/{model}"
                except (KeyError, IndexError):
                    last = f"{model}: empty"
                    break
            last = f"{model}: HTTP {r.status_code}"
            break
        print(f"::warning::Gemini translation {last}")
    raise LLMError(last or "no Gemini model")


def _ask(prompt):
    """Gemini first: it writes far better Bangla than the small free models. Others only as backup."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key:
        try:
            return _gemini_translate(prompt, key)
        except (LLMError, requests.RequestException) as e:
            print(f"::warning::Gemini translation failed, trying other providers: {str(e)[:200]}")
    return complete(prompt)


def to_bangla(post, attempts=3):
    """Translate with the free AI providers; retries with a firmer instruction if the reply is not Bangla."""
    prompt, last = PROMPT.format(post=post), ""
    for _ in range(attempts):
        text, provider = _ask(prompt)
        m = re.search(r"\{.*\}", text, re.S)
        try:
            bn = json.loads(m.group(0), strict=False)["post"].strip() if m else text.strip()
        except (ValueError, KeyError):
            bn = text.strip()
        bangla = len(re.findall(r"[\u0980-\u09FF]", bn))
        letters = len(re.findall(r"[A-Za-z\u0980-\u09FF]", bn)) or 1
        if bangla / letters > 0.4:
            return bn, provider
        last = bn[:200]
        print(f"::warning::translation attempt was not Bangla ({provider}): {last!r}")
        prompt = (PROMPT.format(post=post) + "\nYour last answer was NOT in Bangla. The whole post MUST be written "
                  "in Bengali script (বাংলা). Only design/tool words and hashtags may stay in English.")
    raise ValueError("translation came back without Bangla text: " + last)


def publish_photo(image_path, caption):
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip()
    if image_path:
        with open(image_path, "rb") as fh:
            r = requests.post(f"{GRAPH}/{page}/photos", timeout=120, files={"source": fh},
                              data={"caption": caption, "published": "true", "access_token": token})
    else:
        r = requests.post(f"{GRAPH}/{page}/feed", timeout=60, data={"message": caption, "access_token": token})
    if r.status_code >= 400:
        raise RuntimeError(f"Facebook API error {r.status_code}: {r.text[:400]}")
    d = r.json()
    return d.get("post_id") or d.get("id")


def check():
    """Prints which Page the token belongs to and when it expires. Never prints the token."""
    import datetime as dt
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip()
    info = requests.get(f"{GRAPH}/{page}", params={"fields": "name,followers_count", "access_token": token},
                        timeout=30).json()
    dbg = requests.get(f"{GRAPH}/debug_token", params={"input_token": token, "access_token": token},
                       timeout=30).json().get("data", {})
    exp = dbg.get("expires_at") or 0
    print("Page:", info.get("name"), "| followers:", info.get("followers_count"), "| error:", info.get("error"))
    print("Type:", dbg.get("type"), "| valid:", dbg.get("is_valid"), "| scopes:", ",".join(dbg.get("scopes", [])))
    print("Expires:", "never" if not exp else dt.datetime.utcfromtimestamp(exp).date())
    try:
        ig = requests.get(f"{GRAPH}/{page}", params={"fields": "instagram_business_account{username}",
                                                      "access_token": token}, timeout=30).json()
        print("Instagram:", (ig.get("instagram_business_account") or {}).get("username") or "not linked", ig.get("error", ""))
    except Exception as e:  # noqa: BLE001
        print("Instagram check failed:", e)
    ok = dbg.get("is_valid") and dbg.get("type") == "PAGE" and "pages_manage_posts" in dbg.get("scopes", [])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(check())
