"""New Year 2027 post for SH Bappy.
  schedule_fb : schedule the Facebook Page photo for 00:00 Bangladesh time (Facebook publishes it)
  post_now    : post to LinkedIn + Instagram (run by the cron job at midnight)"""
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import instagram  # noqa: E402
import linkedin  # noqa: E402

AT = 1798740000  # 2027-01-01 00:00 Asia/Dhaka (2026-12-31 18:00 UTC)
IMG = "data/newyear/shbappy_ny2027.jpg"
CAP = json.load(open("data/newyear/captions.json", encoding="utf-8"))
mode = sys.argv[1]

if mode == "schedule_fb":
    page, token = os.environ["FB_PAGE_ID"].strip(), os.environ["FB_PAGE_TOKEN"].strip()
    with open(IMG, "rb") as fh:
        r = requests.post(f"https://graph.facebook.com/v25.0/{page}/photos", timeout=120, files={"source": fh},
                          data={"caption": CAP["bn"], "published": "false", "scheduled_publish_time": AT,
                                "unpublished_content_type": "SCHEDULED", "access_token": token})
    print("facebook scheduled:", r.status_code, r.text[:300])
    r.raise_for_status()
elif mode == "post_now":
    wait = AT - time.time()
    if wait > 0:
        print(f"waiting {wait/60:.1f} min until midnight")
        time.sleep(wait)
    ok = True
    try:
        tok = os.environ["LINKEDIN_ACCESS_TOKEN"].strip()
        urn = os.environ.get("LINKEDIN_PERSON_URN", "").strip() or linkedin.person_urn(tok)
        print("linkedin:", linkedin.publish(tok, urn, CAP["en"], os.getenv("LINKEDIN_VERSION") or None, IMG,
                                            "Happy New Year 2027 graphic by SH Bappy: a selected number 7 on a dark artboard"))
    except Exception as e:  # noqa: BLE001
        ok = False
        print("linkedin FAILED:", e)
    try:
        print("instagram:", instagram.publish(IMG, CAP["en"]))
    except Exception as e:  # noqa: BLE001
        ok = False
        print("instagram FAILED:", e)
    sys.exit(0 if ok else 1)
