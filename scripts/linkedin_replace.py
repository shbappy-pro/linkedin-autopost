"""One-off: re-post a portfolio project on LinkedIn with its cover, then delete the old text-only post.
Usage: python scripts/linkedin_replace.py <n> <old_post_urn>"""
import json, os, pathlib, sys, urllib.parse
import requests
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import main  # noqa: E402
from linkedin import publish, person_urn, _rest  # noqa: E402

n, old = int(sys.argv[1]), sys.argv[2]
plan = requests.get(main.PORTFOLIO_PLAN, timeout=20).json()
it = next(i for i in plan["items"] if i["n"] == n)
cover = requests.get(main.PORTFOLIO_PLAN.rsplit("/", 1)[0] + f"/covers/{n:02d}.jpg", timeout=40)
cover.raise_for_status()
path = ROOT / "data" / "cards" / f"pf-{n:02d}.jpg"
path.parent.mkdir(exist_ok=True); path.write_bytes(cover.content)
token = os.environ["LINKEDIN_ACCESS_TOKEN"]
author = os.getenv("LINKEDIN_PERSON_URN") or person_urn(token)
new_id, had_image = publish(token, author, main._portfolio_text(it), os.getenv("LINKEDIN_VERSION") or None,
                            image_path=path, alt_text=it["title"])
print("new post:", new_id, "image:", had_image)
if not had_image:
    sys.exit("Image did not attach; old post kept.")
r = _rest("DELETE", "/rest/posts/" + urllib.parse.quote(old, safe=""), token, os.getenv("LINKEDIN_VERSION") or None)
print("old post deleted:", getattr(r, "status_code", "?"), getattr(r, "text", "")[:200])
hist = json.loads((ROOT / "data" / "history.json").read_text("utf-8"))
for h in hist:
    if h.get("id") == old:
        h["id"], h["image"] = new_id, True
(ROOT / "data" / "history.json").write_text(json.dumps(hist, ensure_ascii=False, indent=2), "utf-8")
