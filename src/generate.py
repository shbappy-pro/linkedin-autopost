"""Turns config + post history into a brand-new LinkedIn post."""
import datetime as dt
import difflib
import json
import random
import re

from llm import LLMError, complete

PROMPT = """You are ghost-writing a LinkedIn post for this person, in their own first-person voice.

ABOUT THE AUTHOR
Name: {name}
Role: {role}
Experience: {experience}
Background: {background}
Audience: {audience}

TODAY'S BRIEF
Content pillar: {pillar}
Post format: {fmt}
Language: {language}
Tone: {tone}

STEP 1 — Invent ONE fresh, specific idea inside the pillar. It must be clearly
different from every topic the author already posted (list below). Prefer a
narrow, concrete angle over a broad one ("why 300ms easing feels cheap on
product reels" beats "motion design tips").

STEP 2 — Write the post caption, optimised for LinkedIn search (SEO).
Rules:
- {min_len}-{max_len} characters. Plain text only: no markdown, no ** or __, no headings.
- First line is a scroll-stopping hook under 120 characters. Then a blank line.
- SEO: from this keyword list pick the ONE that best fits your idea: {keywords}.
  Work it into the first 150 characters (before LinkedIn's "...see more") in a
  grammatical, natural way — adapt the wording as needed, e.g. "graphic designer
  Bangladesh" -> "graphic designers in Bangladesh". Use it ONCE. It must read like a
  human wrote it, never like an inserted keyword.
- Short lines and short paragraphs. Emojis: at most 2, or none.
- Give real, usable insight from a working designer. Never invent statistics,
  client names or quotes.
- HONESTY (most important): never invent the author's experiences, projects or results.
  No "I applied this to two ad sets and saw a lift", no "our CTR went up", no "a client told me",
  no "last week I redesigned...". You do not know what the author did. Instead share the idea as a
  method, an observation or an opinion ("Here is how I approach...", "What I check first...",
  "A pattern I keep noticing..."). Do not claim anything is "proven".
- Sound like a person, not a template. Avoid: "Before:/After:" blocks, "What changed?",
  numbered emoji (1️⃣ 2️⃣), "moved the needle", "game-changer", "here's the thing", "let that sink in",
  "turn a passive scroll into", "in today's fast-paced", "unlock", "elevate", "leverage", "delve".
- Hashtags must match the topic of this post (no #MotionDesign on a post that is not about motion).
- Every design claim must be true and practical for a working designer. No made-up rules or ratios
  presented as standards (e.g. "80/20 contrast"). Specific numbers (durations, sizes) only as your
  own starting point ("I usually start around 300 ms"), never as a measured result.
- {question_rule}
- Last line: {min_tags}-{max_tags} hashtags. Mix 1-2 broad ones (e.g. #GraphicDesign)
  with 2-3 specific ones that match the topic. CamelCase, no spaces.
- Never write about: {avoid}.

STEP 3 — Content for a square-ish image card that goes with the post.
- "label": the topic area in 1-3 words, e.g. "MOTION DESIGN".
- "layout": "list" for tips/steps/checklists, "myth" for myth-vs-reality, "quote" for one strong statement.
- "headline": max 8 words, punchy, can repeat the hook idea.
- "points": for list: 3-4 items {{"title": max 5 words, "detail": max 8 words}};
  for myth: 2-3 items {{"title": the myth, max 7 words, "detail": the reality, max 9 words}};
  for quote: 1 item {{"title": the statement, max 18 words, "detail": max 8 words}}.
- "alt_text": one sentence describing the image for screen readers, including the keyword.

{news_block}
ALREADY POSTED (do not repeat or closely rephrase any of these):
{history}

Reply with ONLY a JSON object, no code fences:
{{"topic": "<the idea in under 12 words>", "keyword": "<the keyword you used>",
  "post": "<the full caption>",
  "card": {{"label": "...", "layout": "list|myth|quote", "headline": "...",
            "points": [{{"title": "...", "detail": "..."}}]}},
  "alt_text": "..."}}
"""


def _parse(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in AI reply")
    data = json.loads(m.group(0))
    data["topic"], data["post"] = data["topic"].strip(), data["post"].strip()
    return data


def _valid_card(card):
    """Return a cleaned card dict, or None if unusable (post then goes text-only)."""
    if not isinstance(card, dict):
        return None
    layout = card.get("layout", "list")
    layout = layout if layout in ("list", "myth", "quote") else "list"
    pts = [p for p in card.get("points", []) if isinstance(p, dict) and str(p.get("title", "")).strip()]
    limit = {"list": 4, "myth": 3, "quote": 1}[layout]
    pts = [{"title": str(p["title"]).strip(), "detail": str(p.get("detail", "")).strip()} for p in pts[:limit]]
    head = str(card.get("headline", "")).strip()
    if not head or not pts or (layout != "quote" and len(pts) < 2):
        return None
    return {"label": str(card.get("label", "")).strip().upper()[:28], "layout": layout,
            "headline": head, "points": pts}


def _clean(post):
    post = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), post)
    post = re.sub(r"^#{1,6}\s+", "", post, flags=re.M)  # markdown headings
    post = re.sub(r"\n{3,}", "\n\n", post)
    return post.strip()


FAKE = re.compile(
    r"\b(I|we) (applied|tested|tried|ran|used|implemented|rolled out|launched|redesigned)\b[^.\n]{0,80}\b(saw|got|led to|resulted|"
    r"increase|increased|lift|boost|doubled|tripled|jump)|\b(saw|noticed|got|achieved) (a|an)? ?(noticeable|significant|huge|big|\d+ ?%)"
    r"[^.\n]{0,30}(lift|increase|boost|jump|growth|improvement)|\bour (ctr|conversion|sales|engagement|roas)\b|"
    r"\b(a|my|one) client (told|said|asked|came)|\bI(?:'ve| have) (seen|watched|helped) (many |a lot of |several |some )?(teams|clients|brands|agencies|companies)|\bproving that\b|\b(last|this) (week|month) I\b", re.I)
SLOP = re.compile(r"\b(Before|After):|What changed\?|1\ufe0f?\u20e3|moved the needle|game[- ]changer|here'?s the thing|"
                  r"let that sink in|passive scroll|fast-paced|\bunlock\b|\belevate\b|\bleverage\b|\bdelve\b", re.I)
TAG = re.compile(r"(?<![\w#])#\w+")
TAG_MAP = {
    "motion": ["#MotionDesign", "#AfterEffects"], "brand": ["#Branding", "#BrandIdentity"],
    "logo": ["#LogoDesign", "#Branding"], "ui": ["#UIUX", "#UXDesign"], "ux": ["#UIUX", "#UXDesign"],
    "typograph": ["#Typography"], "social": ["#SocialMediaDesign"], "commerce": ["#Ecommerce"],
    "shopify": ["#Shopify", "#Ecommerce"], "freelanc": ["#Freelancing"], "ai": ["#AIDesign"],
    "figma": ["#Figma", "#UIDesign"], "bangladesh": ["#Bangladesh"],
}


def ensure_hashtags(post, keyword, topic, need):
    """Guarantee at least `need` hashtags on the last line."""
    have = TAG.findall(post)
    if len(have) >= need:
        return post
    text = f"{keyword} {topic}".lower()
    tags = [t for k, v in TAG_MAP.items() if k in text for t in v]
    tags += ["#GraphicDesign", "#DesignTips", "#CreativeDesign"]
    add = [t for t in dict.fromkeys(tags) if t.lower() not in {h.lower() for h in have}]
    return post.rstrip() + "\n\n" + " ".join(have + add[: need - len(have) + 1])


def similarity(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def too_similar(topic, post, history, limit):
    for h in history:
        if similarity(topic, h["topic"]) > limit:
            return h["topic"]
        if similarity(post[:300], h.get("hook", "")[:300]) > limit:
            return h["topic"]
    return None


def pick_today(cfg, history, today=None):
    today = today or dt.date.today()
    n = today.toordinal()
    pillars, formats = cfg["pillars"], cfg["formats"]
    # rotate, but skip the pillar used yesterday
    pillar = pillars[n % len(pillars)]
    if history and history[-1].get("pillar") == pillar:
        pillar = pillars[(n + 1) % len(pillars)]
    fmt = formats[(n * 3) % len(formats)]
    return pillar, fmt


def build_prompt(cfg, pillar, fmt, history):
    a = cfg["author"]
    recent = [h["topic"] for h in history[-120:]]
    min_len, max_len = cfg["length_chars"]
    min_tags, max_tags = cfg["hashtags"]
    return PROMPT.format(
        name=a["name"], role=a["role"], experience=a["experience"],
        background=" ".join(a["background"].split()), audience=a["audience"],
        pillar=pillar, fmt=fmt, language=cfg["language"], tone=cfg["tone"],
        min_len=min_len, max_len=max_len, min_tags=min_tags, max_tags=max_tags,
        question_rule=("Close with one genuine question that invites experienced replies."
                       if cfg.get("end_with_question", True) else "Close with a clear takeaway."),
        avoid="; ".join(cfg.get("avoid", [])),
        keywords=", ".join(f'"{k}"' for k in cfg.get("seo", {}).get("keywords", [])) or '"(choose a natural search phrase)"',
        history="\n".join(f"- {t}" for t in recent) or "- (nothing yet)",
        news_block=news_block(pillar),
    )


_NEWS = None


def news_block(pillar):
    """For the AI-news pillar: real headlines to build on, with strict rules. Empty for other pillars."""
    global _NEWS
    if "AI news" not in pillar:
        return ""
    if _NEWS is None:
        try:
            from ainews import headlines
            _NEWS = headlines()
        except Exception as e:  # noqa: BLE001
            print("  ai news unavailable:", e)
            _NEWS = []
    if not _NEWS:
        return ""
    lines = "\n".join(f"- [{n['source']}, {n['when']}] {n['title']} — {n['summary']}" for n in _NEWS)
    return ("TODAY'S REAL AI NEWS (pick ONE item that matters to designers and build the post on it):\n" + lines +
            "\nRules for news posts: state only what the headline/summary says, and name the source in the post "
            "(e.g. \"According to TechCrunch...\"). Do not add numbers, quotes, dates or features that are not in "
            "the summary. Then give the author's own practical take: what it changes for designers, what to try, "
            "what to be careful about. If the news is uncertain, say so.\n")


def generate(cfg, history, attempts=4):
    """Return dict(topic, post, pillar, format, provider). Raises LLMError if AI is unavailable."""
    pillar, fmt = pick_today(cfg, history)
    if "AI news" in pillar and not news_block(pillar):  # no headlines today: fall back to the AI-tools pillar
        pillar = next((p for p in cfg["pillars"] if "AI tools" in p), pillar)
    min_len, max_len = cfg["length_chars"]
    limit = cfg.get("max_similarity", 0.6)
    problems = []
    for i in range(attempts):
        prompt = build_prompt(cfg, pillar, fmt, history)
        if problems:
            prompt += "\nYour previous attempt was rejected: " + problems[-1] + " Fix that."
        text, provider = complete(prompt)
        try:
            data = _parse(text)
            topic, post = data["topic"], data["post"]
        except (ValueError, KeyError, AttributeError, json.JSONDecodeError) as e:
            problems.append(f"reply was not valid JSON ({e}).")
            continue
        post = _clean(post)
        if not (min_len * 0.7 <= len(post) <= max_len * 1.3):
            problems.append(f"post was {len(post)} characters, must be {min_len}-{max_len}.")
            continue
        min_tags = cfg["hashtags"][0]
        if len(TAG.findall(post)) < min_tags:
            if i < attempts - 1 and not any("hashtag" in p for p in problems):
                problems.append(f"the post had no hashtags; end with {min_tags}-{cfg['hashtags'][1]} hashtags on the last line.")
                continue
            post = ensure_hashtags(post, str(data.get("keyword", "")), topic, min_tags)
        kw = str(data.get("keyword", "")).strip().lower()
        head = post[:250].lower()
        words = [w[:5] for w in re.findall(r"[a-z0-9/]+", kw) if len(w) > 2]
        if words and not all(w in head for w in words) and i < attempts - 1:
            problems.append(f'the keyword "{kw}" was not in the first 150 characters.')
            continue
        fake = FAKE.search(post)
        if fake and i < attempts - 1:
            problems.append(f'it invented the author\'s own results or experience ("{fake.group(0)}"). '
                            "Share the idea as a method or observation, with no claimed results.")
            continue
        slop = SLOP.search(post)
        if slop and i < attempts - 1:
            problems.append(f'it used a template/AI phrase ("{slop.group(0)}"). Write it like a person.')
            continue
        if "after effects" in post.lower() and post.lower().count("after effects") > 1 and i < attempts - 1:
            problems.append("After Effects was a main topic; mention it at most once, in passing, or not at all.")
            continue
        clash = too_similar(topic, post, history, limit)
        if clash:
            problems.append(f'topic was too close to an old post: "{clash}". Pick a different angle.')
            if i >= 1:  # also change the pillar to escape a rut
                pillar = random.choice([p for p in cfg["pillars"] if p != pillar])
            continue
        return {"topic": topic, "post": post, "pillar": pillar, "format": fmt, "provider": provider,
                "keyword": str(data.get("keyword", "")).strip(),
                "card": _valid_card(data.get("card")),
                "alt_text": str(data.get("alt_text", "")).strip()[:300] or topic}
    raise LLMError("Could not get a usable post: " + " | ".join(problems))
