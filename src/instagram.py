"""Post the day's card + English caption to the Instagram account linked to the SH Bappy Facebook Page.

Uses the same Page token (FB_PAGE_TOKEN) once it also carries instagram_basic and
instagram_content_publish. Instagram only accepts an image by public URL, so the card is
first uploaded to the Page as an unpublished photo and Facebook's own image URL is used.
The Instagram account id is found from the Page automatically (or set IG_USER_ID).
"""
import os
import time

import requests

from facebook import GRAPH

CAPTION_MAX = 2200
TAGS_MAX = 30


def _get(path, **params):
    params["access_token"] = os.environ["FB_PAGE_TOKEN"].strip()
    r = requests.get(f"{GRAPH}/{path}", params=params, timeout=60)
    d = r.json()
    if r.status_code >= 400 or "error" in d:
        raise RuntimeError(f"Instagram/Graph error {r.status_code}: {str(d)[:400]}")
    return d


def _post(path, files=None, **data):
    data["access_token"] = os.environ["FB_PAGE_TOKEN"].strip()
    r = requests.post(f"{GRAPH}/{path}", data=data, files=files, timeout=120)
    d = r.json()
    if r.status_code >= 400 or "error" in d:
        raise RuntimeError(f"Instagram/Graph error {r.status_code}: {str(d)[:400]}")
    return d


def account_id():
    """The linked Instagram professional account, or None if the Page has none yet."""
    if os.getenv("IG_USER_ID", "").strip():
        return os.environ["IG_USER_ID"].strip()
    page = os.environ["FB_PAGE_ID"].strip()
    d = _get(page, fields="instagram_business_account")
    return (d.get("instagram_business_account") or {}).get("id")


def _public_url(image_path):
    page = os.environ["FB_PAGE_ID"].strip()
    with open(image_path, "rb") as fh:
        photo = _post(f"{page}/photos", files={"source": fh}, published="false")
    imgs = _get(photo["id"], fields="images").get("images") or []
    if not imgs:
        raise RuntimeError("Facebook gave no image URL for the card")
    return max(imgs, key=lambda i: i.get("width", 0))["source"]


def clean_caption(text):
    words, tags, out = text.split(" "), 0, []
    for w in words:
        if w.startswith("#"):
            tags += 1
            if tags > TAGS_MAX:
                continue
        out.append(w)
    return " ".join(out)[:CAPTION_MAX]


def publish(image_path, caption):
    ig = account_id()
    if not ig:
        return None  # no Instagram account linked to the Page yet - nothing to do
    if not image_path:
        raise RuntimeError("Instagram needs an image, and today's card was not made")
    url = _public_url(image_path)
    container = _post(f"{ig}/media", image_url=url, caption=clean_caption(caption))["id"]
    for _ in range(20):  # wait until Instagram has fetched the image
        status = _get(container, fields="status_code").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the image ({status})")
        time.sleep(5)
    return _post(f"{ig}/media_publish", creation_id=container)["id"]
