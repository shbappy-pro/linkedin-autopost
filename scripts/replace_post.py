"""One-off fixes on the SH Bappy Page: re-post a card post with a re-rendered card (same captions), then delete the old
posts. Also deletes extra old Facebook posts given in DELETE_FB."""
import json
import os
import pathlib
import sys

import requests
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import facebook  # noqa: E402
import instagram  # noqa: E402
from card import Card  # noqa: E402

G = facebook.GRAPH
TOK = os.environ["FB_PAGE_TOKEN"].strip()

FIREFLY_CARD = {"layout": "list", "label": "AI TOOLS", "headline": "Firefly Checklist for On-Brand E-Commerce Assets",
                "points": [{"title": "Brand palette in prompt", "detail": "Add hex codes, texture words"},
                           {"title": "Reference mockup attached", "detail": "Keeps composition anchored"},
                           {"title": "Exact output size set", "detail": "Avoid extra resizing"},
                           {"title": "Save in approved folder", "detail": "Version control for AI assets"}]}
OLD_FB, OLD_IG = "110364247944190_1483011820691237", "18001968336053289"
DELETE_FB = ["110364247944190_1483875740604845"]  # City Dogs text-only post


def get(path, **p):
    p["access_token"] = TOK
    return requests.get(f"{G}/{path}", params=p, timeout=60).json()


def delete(path):
    r = requests.delete(f"{G}/{path}", params={"access_token": TOK}, timeout=60)
    return r.status_code, r.text[:200]


def main():
    fb_msg = get(OLD_FB, fields="message").get("message")
    ig_cap = get(OLD_IG, fields="caption").get("caption")
    print("old FB caption found:", bool(fb_msg), "| old IG caption found:", bool(ig_cap))
    if not fb_msg:
        raise SystemExit("Could not read the old Facebook caption - stopping without changes.")
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text("utf-8"))
    out = ROOT / "data" / "cards" / "firefly-fixed.png"
    Card(cfg).render(FIREFLY_CARD, out)
    print("new FB post:", facebook.publish_photo(str(out), fb_msg))
    print("old FB deleted:", delete(OLD_FB))
    if ig_cap:
        try:
            print("new IG post:", instagram.publish(str(out), ig_cap))
            print("old IG deleted:", delete(OLD_IG))
        except Exception as e:  # noqa: BLE001
            print("IG step failed:", e)
    for pid in DELETE_FB:
        print("deleted", pid, delete(pid))


if __name__ == "__main__":
    main()
