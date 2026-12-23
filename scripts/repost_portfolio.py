"""One-off: re-post a portfolio project to the SH Bappy Facebook Page and Instagram with a showcase image.
Usage (on Actions): python scripts/repost_portfolio.py <project-id>"""
import io
import json
import pathlib
import sys

import requests
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
import facebook  # noqa: E402
import instagram  # noqa: E402
from pinterest import make_pins  # noqa: E402

CAPTIONS = {
 "city-dogs": {
  "fb": ("ডগ হার্নেস কেনার অভিজ্ঞতাকে কীভাবে আরও বেশি মজার করে তোলা যায় বলুন তো? 🐶\n\n"
         "নরওয়ের একটি পেটস শপ \"City Dogs\"-এর জন্য আমি ডিজাইন করেছি একটি ক্যান্ডি-পিংক স্টোরফ্রন্ট। "
         "এতে ডেস্কটপ এবং মোবাইল মিলিয়ে ৩০টিরও বেশি স্ক্রিন রয়েছে—যার মধ্যে আছে কালেকশনস, প্রোডাক্ট পেজ, কার্ট, অ্যাকাউন্ট এবং ব্লগ।\n\n"
         "সম্পূর্ণ কেস স্টাডি দেখতে ঘুরে আসুন:\nhttps://www.behance.net/gallery/260347315/City-Dogs-E-commerce-Website-UIUX-Case-Study\n\n"
         "#uidesign #ecommercedesign #webdesign #shopifydesign #uiux #SHBappy"),
  "ig": ("How do you make buying a dog harness feel fun? 🐶\n\nFor City Dogs, a Norwegian pet store, I designed a candy-pink "
         "storefront with 30+ desktop and mobile screens: collections, product pages, cart, account and blog.\n\n"
         "Full case study on Behance (link in bio).\n\n"
         "#uidesign #uxdesign #webdesign #ecommercedesign #shopifydesign #uiux #figma #casestudy #productdesign "
         "#designinspiration #petstore #dogaccessories"),
 }
}


def main(pid):
    proj = next(p for p in json.loads((ROOT / "pinterest" / "projects.json").read_text("utf-8")) if p["id"] == pid)
    spec = proj["pins"][0]
    raw = requests.get(proj["images"][spec.get("img", 0)], timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    shot = Image.open(io.BytesIO(raw.content)).convert("RGB")
    out = ROOT / "data" / "cards" / f"repost-{pid}.jpg"
    out.parent.mkdir(exist_ok=True)
    make_pins.pin(shot, spec["title"], spec["sub"], proj["accent"], "top", size=(1080, 1350)).save(out, quality=92)
    fb = facebook.publish_photo(str(out), CAPTIONS[pid]["fb"])
    print("Facebook:", fb)
    try:
        ig = instagram.publish(str(out), CAPTIONS[pid]["ig"])
        print("Instagram:", ig)
    except Exception as e:  # noqa: BLE001
        print("Instagram failed:", e)


if __name__ == "__main__":
    main(sys.argv[1])
