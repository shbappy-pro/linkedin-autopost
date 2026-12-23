"""Daily runner: pick/generate today's post, publish it, keep history."""
import datetime as dt
import json
import os
import pathlib
import sys

import yaml

import facebook
import instagram
from card import Card
from generate import generate
from linkedin import TokenExpired, person_urn, publish
from llm import LLMError

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
QUEUE = ROOT / "queue"
HISTORY = DATA / "history.json"
EVERGREEN = DATA / "evergreen.yaml"
ALERT = ROOT / "alert.md"  # the workflow turns this into a GitHub issue


def load_history():
    return json.loads(HISTORY.read_text("utf-8")) if HISTORY.exists() else []


def alert(title, body):
    ALERT.write_text(f"{title}\n\n{body}\n", "utf-8")
    print(f"::warning::{title}")


def check_token_expiry():
    exp = os.getenv("LINKEDIN_TOKEN_EXPIRES", "").strip()
    if not exp:
        return
    try:
        days = (dt.date.fromisoformat(exp) - dt.date.today()).days
    except ValueError:
        return
    if days <= 7:
        alert(
            f"LinkedIn token expires in {max(days, 0)} days — renew it",
            "Run `python scripts/get_linkedin_token.py` on your computer (takes 1 minute). "
            "It updates the GitHub secrets automatically if the GitHub CLI is installed.",
        )


def from_queue():
    """Your own hand-written posts in queue/*.txt are published first, oldest name first."""
    files = sorted(p for p in QUEUE.glob("*.txt") if p.read_text("utf-8").strip())
    if not files:
        return None
    f = files[0]
    text = f.read_text("utf-8").strip()
    first = text.splitlines()[0][:80]
    item = {"topic": first, "post": text, "pillar": "queue", "format": "manual",
            "provider": "queue", "_file": f, "alt_text": first}
    # an image with the same name (01-post.txt + 01-post.png) is posted with it
    for ext in (".png", ".jpg", ".jpeg"):
        img = f.with_suffix(ext)
        if img.exists():
            item["image"] = img
            break
    return item


PORTFOLIO_PLAN = os.getenv("PORTFOLIO_PLAN_URL", "").strip() or \
    f"https://raw.githubusercontent.com/{os.getenv('GITHUB_REPOSITORY_OWNER', 'shbappy-pro')}/brand-hub/main/docs/portfolio/plan.json"


def _portfolio_text(it):
    """The plan's LinkedIn copy, with the Behance link where it said 'in the comments'."""
    import re
    text, url = it["copy"]["linkedin"].strip(), it["links"]["behance"]
    new, n = re.subn(r"[^.!?]*\bin the comments\.", f" Full case study: {url}", text)
    if not n:
        new = re.sub(r"(\s#)", f"\n\nFull case study: {url}\\1", text, count=1) if "#" in text else f"{text}\n\nFull case study: {url}"
    return re.sub(r"  +", " ", new).strip()


def from_portfolio(history):
    """A portfolio project you marked published in Brand Hub goes out before anything else.
    Reads the public plan.json of the brand-hub app; posts each project once (tracked by topic)."""
    import re
    import requests
    if os.getenv("PORTFOLIO_OFF"):
        return None
    try:
        plan = requests.get(PORTFOLIO_PLAN, timeout=20).json()
    except Exception as e:  # noqa: BLE001  never block the day's post because of this
        print(f"::warning::Portfolio plan not readable: {e}")
        return None
    done = {h.get("topic", "").split(" ")[0] for h in history if h.get("pillar") == "portfolio"}
    ready = [it for it in plan.get("items", []) if it.get("status") == "published" and (it.get("links") or {}).get("behance")
             and (it.get("copy") or {}).get("linkedin") and f"pf-{it['n']:02d}" not in done
             and (it.get("social") or {}).get("linkedin") not in ("skip", "posted")]
    if not ready:
        return None
    it = sorted(ready, key=lambda x: (x.get("published", ""), x["n"]))[0]
    title = it["title"]
    item = {"topic": f"pf-{it['n']:02d} {title}", "post": _portfolio_text(it), "pillar": "portfolio", "format": "case-study",
            "provider": "brand-hub", "alt_text": title, "keyword": title.split("·")[1].strip() if "·" in title else title}
    cover_url = PORTFOLIO_PLAN.rsplit("/", 1)[0] + f"/covers/{it['n']:02d}.jpg"  # docs/portfolio/covers/NN.jpg in brand-hub
    try:
        img = requests.get(cover_url, timeout=40)
        if img.ok and len(img.content) > 5000:
            path = DATA / "cards" / f"pf-{it['n']:02d}.jpg"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(img.content)
            item["image"] = path
            return item
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Portfolio cover not readable: {e}")
    try:  # else a showcase card from the project's own Behance images (pinterest/projects.json)
        import json as _json
        import io as _io
        sys.path.insert(0, str(ROOT))
        from pinterest import make_pins
        from PIL import Image as _Image
        projects = _json.loads((ROOT / "pinterest" / "projects.json").read_text("utf-8"))
        proj = next((p for p in projects if p.get("behance", "").split("?")[0].rstrip("/") ==
                     it["links"]["behance"].split("?")[0].rstrip("/")), None)
        if proj and proj.get("images"):
            spec = proj["pins"][0]
            raw = requests.get(proj["images"][spec.get("img", 0)], timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            shot = _Image.open(_io.BytesIO(raw.content)).convert("RGB")
            card_img = make_pins.pin(shot, spec["title"], spec["sub"], proj["accent"], "top", size=(1080, 1350))
            path = DATA / "cards" / f"pf-{it['n']:02d}.jpg"
            path.parent.mkdir(exist_ok=True)
            card_img.save(path, quality=92)
            item["image"] = path
            return item
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Showcase card from project images failed: {e}")
    try:  # else the Behance share image, so the post shows the work
        page = requests.get(it["links"]["behance"], timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; BrandHub/1.0)"}).text
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page) or re.search(r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"', page)
        if m:
            img = requests.get(m.group(1).replace("&amp;", "&"), timeout=40)
            if img.ok and img.headers.get("content-type", "").startswith("image/") and len(img.content) > 5000:
                path = DATA / "cards" / f"pf-{it['n']:02d}.jpg"
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(img.content)
                item["image"] = path
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Behance cover not downloaded, posting text only: {e}")
    return item


def from_evergreen(history):
    """Backup posts used only if every AI provider is down."""
    if not EVERGREEN.exists():
        return None
    used = {h["topic"] for h in history}
    for item in yaml.safe_load(EVERGREEN.read_text("utf-8")) or []:
        if item["topic"] not in used:
            return {"topic": item["topic"], "post": item["post"].strip(), "pillar": "evergreen",
                    "format": "evergreen", "provider": "evergreen"}
    return None


def cross_post_facebook(item):
    """Same post, in Bangla, to the SH Bappy Facebook Page. Never stops the LinkedIn run."""
    if not facebook.enabled():
        return None
    try:
        bn, prov = facebook.to_bangla(item["post"])
        fb_id = facebook.publish_photo(item.get("image"), bn)
        print(f"Facebook (SH Bappy) published: {fb_id}  [Bangla via {prov}]")
        return fb_id
    except Exception as e:  # noqa: BLE001
        alert("Facebook cross-post failed today",
              f"The LinkedIn post went out, but posting it to the SH Bappy Facebook Page failed:\n\n```\n{e}\n```\n"
              "If it says the token is invalid, make a new Page token and update the FB_PAGE_TOKEN secret.")
        return None


def cross_post_instagram(item):
    """Same card + the original English caption to the Instagram account linked to the SH Bappy Page."""
    if not facebook.enabled():
        return None
    try:
        ig_id = instagram.publish(item.get("image"), item["post"])
        if ig_id:
            print(f"Instagram published: {ig_id}")
        else:
            print("Instagram: no account linked to the Facebook Page yet - skipped")
        return ig_id
    except Exception as e:  # noqa: BLE001
        alert("Instagram cross-post failed today",
              f"The LinkedIn post went out, but posting it to Instagram failed:\n\n```\n{e}\n```\n"
              "If it mentions permissions, the Page token needs instagram_basic and instagram_content_publish.")
        return None


def _li_slots(cfg, slots, now_bd):
    sch = cfg.get("schedule") or {}
    li = list(sch.get("linkedin_slots") or range(1, len(slots) + 1))
    if now_bd.strftime("%a") in (sch.get("linkedin_extra_days") or []) and sch.get("linkedin_extra_slot"):
        li.append(int(sch["linkedin_extra_slot"]))
    return li


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text("utf-8"))
    history = load_history()
    dry = os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")
    now_bd = dt.datetime.now(dt.timezone(dt.timedelta(hours=6)))
    today = now_bd.date().isoformat()
    slots = (cfg.get("schedule") or {}).get("slots_bd") or ["09:20"]
    due = sum(1 for t in slots if now_bd.strftime("%H:%M") >= t)
    done = sum(1 for h in history if h["date"] == today)

    if not dry and done >= due and not os.getenv("FORCE"):
        print(f"Nothing due: {done} of {len(slots)} posts made today, next slot not reached yet — skipping.")
        return 0
    last = max((h.get("time", "") for h in history if h["date"] == today), default="")
    if not dry and last and not os.getenv("FORCE"):
        gap = (now_bd - dt.datetime.fromisoformat(last)).total_seconds() / 3600
        if gap < 3:  # a late run must not stack two posts close together
            print(f"Last post was {gap:.1f} h ago — waiting for the next run so posts stay spread out.")
            return 0

    check_token_expiry()

    item = from_portfolio(history) if (done + 1) in _li_slots(cfg, slots, now_bd) else None
    item = item or from_queue()
    if not item:
        try:
            item = generate(cfg, history)
        except LLMError as e:
            print(f"AI unavailable: {e}")
            item = from_evergreen(history)
            if not item:
                alert("Daily LinkedIn post skipped — no AI provider worked",
                      f"Every free AI provider failed today.\n\n```\n{e}\n```\n"
                      "Check the API keys in repo Settings → Secrets, or add another provider key.")
                return 1

    if item.get("card") and cfg.get("image_card", {}).get("enabled", True):
        try:
            name = "last_draft_card.png" if dry else f"cards/{today}-{done + 1}.png"
            item["image"] = Card(cfg).render(item["card"], DATA / name)
        except Exception as e:  # never lose the day's post because of the image
            print(f"::warning::Card image failed, posting text only. ({e})")

    print(f"\n[{item['provider']}] pillar: {item['pillar']} | keyword: {item.get('keyword', '-')}")
    print(f"TOPIC: {item['topic']}\nIMAGE: {item.get('image', 'none')}\nALT: {item.get('alt_text', '')}\n" + "-" * 60)
    print(item["post"])
    print("-" * 60, f"\n{len(item['post'])} characters")

    if dry:
        (DATA / "last_draft.txt").write_text(item["post"], "utf-8")
        if facebook.enabled() or os.getenv("FB_PREVIEW"):
            try:
                bn, prov = facebook.to_bangla(item["post"])
                (DATA / "last_draft_bn.txt").write_text(bn, "utf-8")
                print(f"\nFACEBOOK (SH Bappy, Bangla via {prov}):\n" + "-" * 60 + f"\n{bn}\n" + "-" * 60)
            except Exception as e:  # noqa: BLE001
                print(f"::warning::Bangla translation failed: {e}")
        print("\nDRY_RUN — nothing was posted. The card image is saved as data/last_draft_card.png "
              "(download it from this run's 'draft' artifact).")
        return 0

    slot_no = done + 1
    sch = cfg.get("schedule") or {}
    li_slots = list(sch.get("linkedin_slots") or range(1, len(slots) + 1))
    if now_bd.strftime("%a") in (sch.get("linkedin_extra_days") or []) and sch.get("linkedin_extra_slot"):
        li_slots.append(int(sch["linkedin_extra_slot"]))  # an occasional second LinkedIn post
    post_id, had_image = None, bool(item.get("image"))
    if slot_no in li_slots or os.getenv("FORCE"):
        token = os.environ["LINKEDIN_ACCESS_TOKEN"].strip()
        try:
            author = os.getenv("LINKEDIN_PERSON_URN", "").strip() or person_urn(token)
            post_id, had_image = publish(token, author, item["post"], os.getenv("LINKEDIN_VERSION") or None,
                                         image_path=item.get("image"), alt_text=item.get("alt_text", ""))
        except TokenExpired:
            alert("LinkedIn token expired — posting stopped",
                  "Run `python scripts/get_linkedin_token.py` on your computer to reconnect (1 minute).")
            return 1
    else:
        print(f"Slot {slot_no}: LinkedIn skipped (LinkedIn only gets slots {li_slots}); Facebook + Instagram only.")

    if post_id:
        print(f"Published: {post_id}")
    fb_id = cross_post_facebook(item)
    ig_id = cross_post_instagram(item)
    if "_file" in item:
        done = DATA / "posted_queue"
        done.mkdir(exist_ok=True)
        item["_file"].rename(done / item["_file"].name)
        if item.get("image") and pathlib.Path(item["image"]).parent == QUEUE:
            pathlib.Path(item["image"]).rename(done / pathlib.Path(item["image"]).name)

    history.append({
        "date": today, "time": now_bd.isoformat(timespec="minutes"), "topic": item["topic"], "pillar": item["pillar"], "format": item["format"],
        "provider": item["provider"], "hook": item["post"][:300], "id": post_id, "slot": slot_no,
        "keyword": item.get("keyword", ""), "image": had_image, "facebook_id": fb_id, "instagram_id": ig_id,
    })
    HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False), "utf-8")
    posts = DATA / "posts"
    posts.mkdir(exist_ok=True)
    (posts / f"{today}.md").write_text(f"# {item['topic']}\n\n{item['post']}\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
