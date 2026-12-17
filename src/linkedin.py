"""Publishes posts (text, or text + image) through LinkedIn's official API."""
import datetime as dt
import pathlib
import re

import requests

API = "https://api.linkedin.com"
RESERVED = re.compile(r"[\\|{}@\[\]()<>#*_~]")
HASHTAG = re.compile(r"(?<![\w#])#(\w+)")
_working_version = None


class TokenExpired(Exception):
    pass


def to_little_text(text):
    """Escape LinkedIn 'little text' markup, but keep #hashtags clickable."""
    out, pos = [], 0
    for m in HASHTAG.finditer(text):
        out.append(RESERVED.sub(lambda c: "\\" + c.group(0), text[pos:m.start()]))
        out.append("{hashtag|\\#|" + m.group(1) + "}")
        pos = m.end()
    out.append(RESERVED.sub(lambda c: "\\" + c.group(0), text[pos:]))
    return "".join(out)


def _versions(start=None):
    """API versions to try, newest first (LinkedIn retires old ones after ~1 year)."""
    if _working_version:
        yield _working_version
    if start:
        yield start
    d = dt.date.today().replace(day=1)
    for _ in range(14):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        yield d.strftime("%Y%m")


def _rest(method, path, token, version=None, **kw):
    """Call a versioned /rest endpoint, stepping back through versions on 426."""
    global _working_version
    last = None
    for v in dict.fromkeys(_versions(version)):
        r = requests.request(method, f"{API}{path}", headers={
            "Authorization": f"Bearer {token}",
            "LinkedIn-Version": v,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }, timeout=60, **kw)
        if r.status_code == 401:
            raise TokenExpired("LinkedIn token expired or revoked")
        if r.status_code == 426 or "NONEXISTENT_VERSION" in r.text.upper():
            last = r
            continue
        if r.status_code < 300:
            _working_version = v
        return r
    return last


def person_urn(token):
    r = requests.get(f"{API}/v2/userinfo", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    if r.status_code == 401:
        raise TokenExpired("LinkedIn token expired or revoked")
    r.raise_for_status()
    return "urn:li:person:" + r.json()["sub"]


def upload_image(token, author_urn, path, version=None):
    """Upload a PNG/JPG and return its urn:li:image:... id."""
    r = _rest("POST", "/rest/images?action=initializeUpload", token, version,
              json={"initializeUploadRequest": {"owner": author_urn}})
    if r is None or r.status_code >= 300:
        raise RuntimeError(f"image init failed: {getattr(r, 'status_code', '?')} {getattr(r, 'text', '')[:300]}")
    val = r.json()["value"]
    up = requests.put(val["uploadUrl"], data=pathlib.Path(path).read_bytes(),
                      headers={"Authorization": f"Bearer {token}"}, timeout=120)
    if up.status_code >= 300:
        raise RuntimeError(f"image upload failed: {up.status_code} {up.text[:300]}")
    return val["image"]


def publish(token, author_urn, text, version=None, image_path=None, alt_text=""):
    """Post `text` (with an image if given). Returns (post_urn, had_image)."""
    body = {
        "author": author_urn,
        "commentary": to_little_text(text),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    had_image = False
    if image_path:
        try:
            img = upload_image(token, author_urn, image_path, version)
            body["content"] = {"media": {"id": img, "altText": alt_text[:4000]}}
            had_image = True
        except TokenExpired:
            raise
        except (RuntimeError, requests.RequestException, KeyError) as e:
            print(f"::warning::Image upload failed, posting text only. ({e})")

    r = _rest("POST", "/rest/posts", token, version, json=body)
    if r is not None and r.status_code in (200, 201):
        return r.headers.get("x-restli-id", "created"), had_image
    first = f"HTTP {getattr(r, 'status_code', '?')}: {getattr(r, 'text', '')[:300]}"

    # Fallback: legacy UGC endpoint (text only, plain text)
    r = requests.post(
        f"{API}/v2/ugcPosts",
        headers={"Authorization": f"Bearer {token}", "X-Restli-Protocol-Version": "2.0.0"},
        json={
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {"com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": text}, "shareMediaCategory": "NONE"}},
            "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
        },
        timeout=30,
    )
    if r.status_code in (200, 201):
        return (r.headers.get("x-restli-id") or r.json().get("id", "created")), False
    if r.status_code == 401:
        raise TokenExpired("LinkedIn token expired or revoked")
    raise RuntimeError(f"LinkedIn rejected the post. rest/posts -> {first}; ugcPosts -> HTTP {r.status_code}: {r.text[:300]}")
