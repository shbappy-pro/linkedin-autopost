"""Draws the daily image card (1080x1350, LinkedIn portrait) from the AI's card text.

Three layouts: "list" (numbered tips), "myth" (myth vs reality), "quote" (one big
statement). Text sizes shrink automatically until everything fits.
"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
M = 96                      # outer margin
FOOTER_TOP = H - 170        # content must end above this
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


class Card:
    def __init__(self, cfg):
        c = cfg.get("image_card", {})
        self.c = c
        self.bg, self.panel = _rgb(c.get("background", "#0E1016")), _rgb(c.get("panel", "#1A1D26"))
        self.fg, self.muted = _rgb(c.get("text", "#F2F2EE")), _rgb(c.get("muted", "#969CAA"))
        self.acc = _rgb(c.get("accent", "#FF7A3D"))
        self.f_head = str(ROOT / c.get("font_heading", "assets/fonts/Poppins-Bold.ttf"))
        self.f_body = str(ROOT / c.get("font_body", "assets/fonts/Inter-Regular.otf"))
        self.f_bold = str(ROOT / c.get("font_body_bold", "assets/fonts/Inter-SemiBold.otf"))

    # ------------------------------------------------------------ helpers
    def font(self, path, size):
        return ImageFont.truetype(path, size)

    def wrap(self, d, text, font, maxw):
        lines, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if d.textlength(t, font=font) <= maxw or not cur:
                cur = t
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def block(self, d, text, path, size, maxw, lead=1.22):
        f = self.font(path, size)
        lines = self.wrap(d, text, f, maxw)
        return f, lines, int(size * lead) * len(lines)

    def draw_lines(self, d, x, y, lines, font, size, fill, lead=1.22):
        for ln in lines:
            d.text((x, y), ln, font=font, fill=fill)
            y += int(size * lead)
        return y

    # ------------------------------------------------------------ layout pieces
    def header(self, d, card, scale):
        y = 104
        if card.get("label"):
            d.text((M, y), card["label"], font=self.font(self.f_bold, 28), fill=self.acc)
            y += 62
        size = int((66 if card["layout"] != "quote" else 58) * scale)
        f, lines, h = self.block(d, card["headline"], self.f_head, size, W - 2 * M, 1.18)
        y = self.draw_lines(d, M, y, lines, f, size, self.fg, 1.18)
        d.rectangle([M, y + 22, M + 90, y + 30], fill=self.acc)
        return y + 74

    def footer(self, img, d):
        c = self.c
        d.line([M, H - 150, W - M, H - 150], fill=tuple(min(255, v + 26) for v in self.panel), width=2)
        x = M
        logo = ROOT / c.get("logo", "assets/logo.png")
        avatar = ROOT / c.get("avatar", "assets/avatar.png")
        if c.get("avatar") and avatar.exists():
            av = Image.open(avatar).convert("RGBA").resize((72, 72), Image.LANCZOS)
            d.ellipse([M - 3, H - 125, M + 75, H - 47], fill=self.acc)  # accent ring
            img.paste(av, (M, H - 122), av)
            x = M + 98
        elif logo.exists():
            lg = Image.open(logo).convert("RGBA")
            lg.thumbnail((200, 64))
            img.paste(lg, (M, H - 118 + (64 - lg.height) // 2), lg)
            x = M + lg.width + 24
        else:
            d.ellipse([M, H - 118, M + 64, H - 54], fill=self.acc)
            d.text((M + 32, H - 86), c.get("initials", "")[:3], font=self.font(self.f_head, 24),
                   fill=self.bg, anchor="mm")
            x = M + 88
        d.text((x, H - 118), c.get("footer_name", ""), font=self.font(self.f_bold, 34), fill=self.fg)
        d.text((x, H - 74), c.get("footer_role", ""), font=self.font(self.f_body, 26), fill=self.muted)
        if c.get("footer_cta"):
            d.text((W - M, H - 100), c["footer_cta"], font=self.font(self.f_bold, 28), fill=self.acc, anchor="ra")

    def body_list(self, d, card, y, scale, dry):
        num_f = self.font(self.f_head, int(40 * scale))
        ts, ds = int(38 * scale), int(30 * scale)
        tx = M + int(130 * scale)
        maxw = W - M - 36 - tx
        for i, p in enumerate(card["points"], 1):
            tf, tl, th = self.block(d, p["title"], self.f_bold, ts, maxw)
            df, dl, dh = self.block(d, p["detail"], self.f_body, ds, maxw) if p["detail"] else (None, [], 0)
            ph = 30 + th + (8 + dh if dh else 0) + 30
            if not dry:
                d.rounded_rectangle([M, y, W - M, y + ph], radius=22, fill=self.panel)
                d.text((M + 36, y + 28), f"{i:02d}", font=num_f, fill=self.acc)
                yy = self.draw_lines(d, tx, y + 30, tl, tf, ts, self.fg)
                if dl:
                    self.draw_lines(d, tx, yy + 8, dl, df, ds, self.muted)
            y += ph + int(24 * scale)
        return y

    def body_myth(self, d, card, y, scale, dry):
        ts, ds, tag = int(34 * scale), int(36 * scale), self.font(self.f_bold, int(24 * scale))
        maxw = W - 2 * M - 72
        for p in card["points"]:
            tf, tl, th = self.block(d, p["title"], self.f_body, ts, maxw)
            df, dl, dh = self.block(d, p["detail"] or "—", self.f_bold, ds, maxw)
            ph = 28 + 34 + th + 26 + 34 + dh + 30
            if not dry:
                d.rounded_rectangle([M, y, W - M, y + ph], radius=22, fill=self.panel)
                x = M + 36
                d.text((x, y + 28), "MYTH", font=tag, fill=self.muted)
                yy = self.draw_lines(d, x, y + 62, tl, tf, ts, self.muted)
                for k, ln in enumerate(tl):  # strike-through the myth
                    ly = y + 62 + k * int(ts * 1.22) + int(ts * 0.62)
                    d.line([x, ly, x + d.textlength(ln, font=tf), ly], fill=self.muted, width=2)
                d.text((x, yy + 26), "REALITY", font=tag, fill=self.acc)
                self.draw_lines(d, x, yy + 60, dl, df, ds, self.fg)
            y += ph + int(24 * scale)
        return y

    def body_quote(self, d, card, y, scale, dry):
        p = card["points"][0]
        qs, ds = int(52 * scale), int(32 * scale)
        if not dry:
            d.text((M - 6, y - 30), "\u201C", font=self.font(self.f_head, int(160 * scale)), fill=self.acc)
        y += int(90 * scale)
        f, lines, h = self.block(d, p["title"], self.f_bold, qs, W - 2 * M, 1.25)
        if not dry:
            self.draw_lines(d, M, y, lines, f, qs, self.fg, 1.25)
        y += h + 30
        if p["detail"]:
            f2, l2, h2 = self.block(d, p["detail"], self.f_body, ds, W - 2 * M)
            if not dry:
                self.draw_lines(d, M, y, l2, f2, ds, self.muted)
            y += h2
        return y

    # ------------------------------------------------------------ public
    def _clean(self, text):
        """Swap characters the card fonts can't draw (non-breaking hyphens, odd spaces, emoji) so no empty boxes show."""
        if not isinstance(text, str):
            return text
        if not hasattr(self, "_cmap"):
            from fontTools.ttLib import TTFont
            self._cmap = set()
            for f in (self.f_head, self.f_body, self.f_bold):
                try:
                    self._cmap |= set(TTFont(f).getBestCmap())
                except Exception:  # noqa: BLE001
                    pass
        swap = {"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2212": "-", "\u00a0": " ", "\u202f": " ",
                "\u2009": " ", "\u200b": "", "\u2060": "", "\ufe0f": "", "\u200d": ""}
        out = "".join(swap.get(ch, ch) for ch in text)
        if self._cmap:
            out = "".join(ch for ch in out if ch in "\n " or ord(ch) in self._cmap)
        return out

    def render(self, card, out_path):
        card = {k: (self._clean(v) if isinstance(v, str) else
                    [self._clean(x) if isinstance(x, str) else
                     ({kk: self._clean(vv) for kk, vv in x.items()} if isinstance(x, dict) else x) for x in v]
                    if isinstance(v, list) else v) for k, v in card.items()}
        body = {"list": self.body_list, "myth": self.body_myth, "quote": self.body_quote}[card["layout"]]
        scale = 1.0
        while True:  # shrink everything until the content fits above the footer
            probe = ImageDraw.Draw(Image.new("RGB", (W, H)))
            y = self.header(probe, card, scale)
            end = body(probe, card, y, scale, dry=True)
            if end <= FOOTER_TOP or scale <= 0.6:
                break
            scale -= 0.04
        img = Image.new("RGB", (W, H), self.bg)
        d = ImageDraw.Draw(img)
        y = self.header(d, card, scale)
        if card["layout"] == "quote":  # centre the quote vertically in the free space
            used = body(d, card, y, scale, dry=True) - y
            y += max(0, (FOOTER_TOP - y - used) // 2)
        body(d, card, y, scale, dry=False)
        self.footer(img, d)
        out_path = pathlib.Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, "PNG")
        return out_path
