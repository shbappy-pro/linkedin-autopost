"""Builds vertical 1000x1500 Pinterest pins from a Behance project's images, plus SEO text for each pin.

Run on GitHub Actions (Behance is reachable there):  python pinterest/make_pins.py out/
Writes out/<project>/<n>.jpg and out/manifest.json (title, description, alt text, board, link)."""
import io
import json
import os
import re
import sys

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(os.path.dirname(HERE), "assets", "fonts")
W, H = 1000, 1500
INK, PAPER = (17, 17, 20), (250, 248, 244)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def F(name, size):
    return ImageFont.truetype(os.path.join(FONTS, name), size)


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def behance_images(url):
    html = requests.get(url, headers=UA, timeout=60).text
    found = re.findall(r'https://mir-s3-cdn-cf\.behance\.net/project_modules/[^"\'\s\\]+?\.(?:jpg|jpeg|png|gif|webp)', html)
    best = {}
    order = ["max_3840", "fs", "max_1200", "1400", "1400_opt_1", "disp"]
    for u in found:
        key = u.rsplit("/", 1)[-1]
        size = u.split("/project_modules/")[1].split("/")[0]
        rank = order.index(size) if size in order else 99
        if key not in best or rank < best[key][0]:
            best[key] = (rank, u)
    seen, out = set(), []
    for u in found:  # keep page order
        key = u.rsplit("/", 1)[-1]
        if key in seen:
            continue
        seen.add(key)
        out.append(best[key][1])
    print(f"  {len(out)} images on the page")
    return out


def load(u):
    r = requests.get(u, headers=UA, timeout=90)
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def _wrap(d, text, font, width):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return [l for l in lines if l]


def pin(img, title, sub, accent, style, size=None):
    W, H = size or (globals()["W"], globals()["H"])
    accent = hexrgb(accent)
    tint = tuple(int(PAPER[i] * 0.9 + accent[i] * 0.1) for i in range(3))
    c = Image.new("RGB", (W, H), tint)
    d = ImageDraw.Draw(c)
    tf = F("Poppins-Bold.ttf", 68)
    lines = _wrap(d, title, tf, W - 140)
    while len(lines) > 3:
        tf = F("Poppins-Bold.ttf", tf.size - 6)
        lines = _wrap(d, title, tf, W - 140)
    head_h = 110 + len(lines) * int(tf.size * 1.18) + 70
    box_w, box_h = W - 120, H - head_h - 150
    if img.height / img.width >= box_h / box_w:  # tall page: show its top, like a scroll
        shot = img.resize((box_w, int(img.height * box_w / img.width)), Image.LANCZOS).crop((0, 0, box_w, box_h))
    else:  # wide slide: show all of it, never cut the design
        shot = ImageOps.contain(img, (box_w, box_h), Image.LANCZOS)
    # header
    d.rectangle((0, 0, W, head_h), fill=INK)
    d.rounded_rectangle((70, 60, 70 + 16, 60 + len(lines) * int(tf.size * 1.18) - 10), radius=8, fill=accent)
    y = 52
    for line in lines:
        d.text((110, y), line, font=tf, fill=(255, 255, 255))
        y += int(tf.size * 1.18)
    d.text((110, y + 14), sub, font=F("Inter-Medium.otf", 30), fill=(200, 200, 205))
    # screenshot card with shadow
    sx, sy = 60 + (box_w - shot.width) // 2, head_h + 40 + (box_h - shot.height) // 2
    mask = Image.new("L", shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *shot.size), radius=26, fill=255)
    sh = Image.new("RGBA", (shot.width + 80, shot.height + 80), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((40, 50, 40 + shot.width, 50 + shot.height), radius=26, fill=(0, 0, 0, 70))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    c.paste(sh, (sx - 40, sy - 40), sh)
    c.paste(shot, (sx, sy), mask)
    # footer brand
    fy = H - 92
    d.text((70, fy), "SH Bappy", font=F("Poppins-Bold.ttf", 34), fill=INK)
    d.text((70 + d.textlength("SH Bappy", font=F("Poppins-Bold.ttf", 34)) + 16, fy + 8),
           "UI/UX · Brand · Motion Designer", font=F("Inter-Medium.otf", 26), fill=(110, 110, 118))
    d.rounded_rectangle((W - 290, fy - 6, W - 60, fy + 50), radius=28, fill=accent)
    d.text((W - 175, fy + 22), "View case study", font=F("Inter-SemiBold.otf", 24), fill=INK, anchor="mm")
    return c


def main(out):
    os.makedirs(out, exist_ok=True)
    projects = json.load(open(os.path.join(HERE, "projects.json"), encoding="utf-8"))
    only = os.environ.get("ONLY", "").strip()
    manifest = []
    for p in projects:
        if only and p["id"] != only:
            continue
        print("Project:", p["id"])
        urls = p.get("images") or behance_images(p["behance"])
        imgs = []
        for u in urls[:40]:
            try:
                im = load(u)
                if im.width >= 900:
                    imgs.append(im)
            except Exception as e:  # noqa: BLE001
                print("   skip", u[-40:], e)
        if not imgs:
            print("   no usable images")
            continue
        # spread the pins over the case study: first (hero) image, then evenly through the rest
        n = len(p["pins"])
        picks = [0] + [round(i * (len(imgs) - 1) / max(1, n - 1)) for i in range(1, n)]
        picks = [spec.get("img", k) for spec, k in zip(p["pins"], picks)]
        pdir = os.path.join(out, p["id"])
        os.makedirs(pdir, exist_ok=True)
        sheet = Image.new("RGB", (5 * 260, ((len(imgs) + 4) // 5) * 300), "white")
        sd = ImageDraw.Draw(sheet)
        for k, im in enumerate(imgs):
            t = ImageOps.contain(im, (250, 260))
            sheet.paste(t, ((k % 5) * 260 + 5, (k // 5) * 300 + 30))
            sd.text(((k % 5) * 260 + 8, (k // 5) * 300 + 4), f"#{k}  {im.width}x{im.height}", fill="black",
                    font=F("Inter-SemiBold.otf", 20))
        sheet.save(os.path.join(pdir, "_sources.jpg"), quality=80)
        for i, (spec, k) in enumerate(zip(p["pins"], picks)):
            img = pin(imgs[min(k, len(imgs) - 1)], spec["title"], spec["sub"], p["accent"],
                      "top" if i == 0 else "section")
            path = os.path.join(pdir, f"{i + 1}.jpg")
            img.save(path, quality=90, optimize=True)
            board = spec.get("board") or p["board"]
            manifest.append({
                "project": p["id"], "file": f"{p['id']}/{i + 1}.jpg", "board": board, "link": p["behance"],
                "title": f"{spec['title']} | {p['client']}"[:100],
                "description": p["description"][:480],
                "alt": f"{spec['title']} by SH Bappy: {spec['sub']}, {p['kind']} screens"[:490],
            })
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    print(len(manifest), "pins made")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "out")
