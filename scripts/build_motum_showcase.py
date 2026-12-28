#!/usr/bin/env python3
"""Rebuild the Motum showcase banners from the Motum repository assets.

Usage:
    python3 scripts/build_motum_showcase.py                 # builds EN banner
    python3 scripts/build_motum_showcase.py --lang pt-BR    # builds PT-BR banner
    python3 scripts/build_motum_showcase.py --all           # builds both banners
    python3 scripts/build_motum_showcase.py --out /tmp/banner.webp

Requirements: Python 3, Pillow (`pip install pillow`) and the Noto Sans
fonts. If Noto Sans is missing, the script falls back to DejaVu Sans /
Liberation Sans and finally to `fc-match`; if no usable font is found it exits
with a hint to install Noto Sans (e.g. `sudo dnf install google-noto-sans-fonts`).

The script downloads the Motum logo (`docs/assets/motum_logo.webp`) and the two
dark-mode screenshots (`docs/screenshots/en/...` or `docs/screenshots/pt/...`)
from EuFellipeLima/motum-app-android, so updating the Motum repo and re-running
this script is enough to refresh the banners. The banner copy for each language
lives in `VARIANTS` below.

Output: 1600x780 WebP (quality 92) at `assets/motum-showcase.webp` (en) or
`assets/motum-showcase.pt-BR.webp` (pt-BR) by default.
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
MOTUM_RAW = "https://raw.githubusercontent.com/EuFellipeLima/motum-app-android/main/docs"
LOGO_URL = f"{MOTUM_RAW}/assets/motum_logo.webp"

VARIANTS = {
    "en": {
        "out": REPO_ROOT / "assets" / "motum-showcase.webp",
        "sources": {
            "brands": f"{MOTUM_RAW}/screenshots/en/motum_brands_dark_en.webp",
            "specs": f"{MOTUM_RAW}/screenshots/en/motum_specs_header_dark_en.webp",
        },
        "eyebrow": "FEATURED PROJECT",
        "line1": "Offline-first car specs,",
        "line2": "source-verified.",
        "subtitle": "Mechanical genealogy for vehicles, engines & platforms.",
    },
    "pt-BR": {
        "out": REPO_ROOT / "assets" / "motum-showcase.pt-BR.webp",
        "sources": {
            "brands": f"{MOTUM_RAW}/screenshots/pt/motum_brands_dark_pt.webp",
            "specs": f"{MOTUM_RAW}/screenshots/pt/motum_specs_header_dark_pt.webp",
        },
        "eyebrow": "PROJETO EM DESTAQUE",
        "line1": "Fichas técnicas offline,",
        "line2": "verificadas por fonte.",
        "subtitle": "Genealogia mecânica de veículos, motores e plataformas.",
    },
}

W, H = 1600, 780
R = 48

# Motum palette (sampled from the app icon and dark screenshots)
BG_TOP = (26, 16, 17)
BG_BOT = (10, 7, 8)
CORAL = (255, 77, 77)
CORAL_SOFT = (255, 132, 124)
WHITE = (255, 247, 246)
TEXT = (214, 198, 198)
PILL_BG = (39, 25, 27)
PILL_BORDER = (74, 47, 50)
PILL_TEXT = (243, 215, 212)
FRAME_BG = (28, 18, 20)
FRAME_BORDER = (66, 46, 49)

FONT_DIRS = [
    Path("/usr/share/fonts/google-noto"),
    Path("/usr/share/fonts/truetype/noto"),
    Path("/usr/share/fonts/noto"),
    Path("/usr/share/fonts/truetype/noto-extra"),
    Path.home() / ".local/share/fonts",
    Path("/usr/local/share/fonts"),
]
FALLBACK_FONT_FILES = {
    "ExtraBold": ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "Bold": ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "SemiBold": ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "Medium": ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
    "Regular": ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
}


def font_file(style: str) -> Path:
    for directory in FONT_DIRS:
        if not directory.is_dir():
            continue
        for name in (f"NotoSans-{style}.ttf", f"NotoSans{style}.ttf"):
            candidate = directory / name
            if candidate.is_file():
                return candidate
    for directory in FONT_DIRS:
        if not directory.is_dir():
            continue
        for name in FALLBACK_FONT_FILES[style]:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    fc_match = shutil.which("fc-match")
    if fc_match:
        result = subprocess.run(
            [fc_match, "-f", "%{file}", f"Noto Sans:style={style}"],
            capture_output=True,
            text=True,
            check=False,
        )
        candidate = Path(result.stdout.strip())
        if result.stdout.strip() and candidate.is_file():
            return candidate
    raise SystemExit(
        f"Font not found for style {style!r}. Install Noto Sans "
        "(e.g. `sudo dnf install google-noto-sans-fonts`) and try again."
    )


def fetch(url: str) -> Image.Image:
    request = urllib.request.Request(url, headers={"User-Agent": "motum-banner-builder"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return Image.open(io.BytesIO(response.read())).convert("RGBA")


def radial_glow(size, color, alpha, radius_factor=1.0):
    gw, gh = size
    layer = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    cx, cy = gw / 2, gh / 2
    rx, ry = gw / 2 * radius_factor, gh / 2 * radius_factor
    draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=color + (alpha,))
    return layer.filter(ImageFilter.GaussianBlur(gw / 7))


def tracked(draw, xy, text, fnt, fill, spacing=3.0):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill)
        x += draw.textlength(ch, font=fnt) + spacing
    return x


def build_banner(logo: Image.Image, brands: Image.Image, specs: Image.Image, copy: dict):
    font = lambda style, size: ImageFont.truetype(str(font_file(style)), size)

    bg = Image.new("RGB", (W, H))
    px = bg.load()
    for y in range(H):
        t = y / (H - 1)
        color = tuple(round(BG_TOP[i] * (1 - t) + BG_BOT[i] * t) for i in range(3))
        for x in range(W):
            v = 1 - 0.10 * abs(x / (W - 1) - 0.42)
            px[x, y] = tuple(round(ch * v) for ch in color)
    bg = bg.convert("RGBA")

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow.alpha_composite(radial_glow((980, 800), CORAL, 46), (720, -10))
    glow.alpha_composite(radial_glow((700, 520), (255, 120, 110), 24), (-190, -190))
    bg.alpha_composite(glow)

    texture = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(texture)
    for yy in range(40, H, 34):
        for xx in range(40, 800, 34):
            td.ellipse((xx, yy, xx + 2, yy + 2), fill=(255, 255, 255, 10))
    bg.alpha_composite(texture)

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), radius=R, fill=255)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(bg, (0, 0), mask)
    d = ImageDraw.Draw(out)
    d.rounded_rectangle((1, 1, W - 2, H - 2), radius=R, outline=(58, 41, 44, 255), width=2)

    # ---------- left column ----------
    lx = 96
    logo = logo.resize((112, 112), Image.LANCZOS)
    lg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lg).rounded_rectangle(
        (lx - 4, 84, lx + 116, 204), radius=28, fill=CORAL + (70,)
    )
    out.alpha_composite(lg.filter(ImageFilter.GaussianBlur(26)))
    out.alpha_composite(logo, (lx, 88))
    d = ImageDraw.Draw(out)

    tracked(d, (lx + 140, 88), copy["eyebrow"], font("Bold", 21), CORAL_SOFT, 3.4)
    d.text((lx + 136, 112), "Motum", font=font("ExtraBold", 90), fill=WHITE)
    d.text((lx, 250), copy["line1"], font=font("Bold", 50), fill=WHITE)
    d.text((lx, 312), copy["line2"], font=font("Bold", 50), fill=CORAL_SOFT)
    d.text(
        (lx, 398),
        copy["subtitle"],
        font=font("Regular", 25),
        fill=TEXT,
    )

    pills = ["Kotlin", "Jetpack Compose", "Material 3", "Room", "Retrofit"]
    pf = font("SemiBold", 20)
    x, y = lx, 464
    pill_h, pad_x, gap_x, gap_y = 44, 16, 10, 12
    for pill in pills:
        width = round(d.textlength(pill, font=pf) + pad_x * 2)
        if x + width > lx + 728:
            x = lx
            y += pill_h + gap_y
        d.rounded_rectangle(
            (x, y, x + width, y + pill_h),
            radius=pill_h // 2,
            fill=PILL_BG,
            outline=PILL_BORDER,
            width=2,
        )
        d.text((x + pad_x, y + (pill_h - 20) // 2 - 3), pill, font=pf, fill=PILL_TEXT)
        x += width + gap_x

    d.line((lx, 566, lx + 620, 566), fill=(62, 43, 46), width=2)
    links_y = 596
    link_font = font("SemiBold", 23)
    d.text((lx, links_y), "motum-app-android", font=link_font, fill=CORAL_SOFT)
    x = lx + d.textlength("motum-app-android", font=link_font)
    for label in ["motum-db", "motum-media"]:
        d.text((x + 16, links_y), "·", font=font("Bold", 23), fill=(120, 92, 94))
        x += 16 + d.textlength("·", font=link_font) + 16
        d.text((x, links_y), label, font=link_font, fill=CORAL_SOFT)
        x += d.textlength(label, font=link_font)

    # ---------- phone screenshots ----------
    pad, frame_w, frame_h = 14, 328, 641
    screen_w, screen_h = frame_w - pad * 2, frame_h - pad * 2
    gap = 34
    start_x = 842
    frame_y = (H - frame_h) // 2
    for i, shot in enumerate([brands, specs]):
        fx = start_x + i * (frame_w + gap)
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            (fx, frame_y + 18, fx + frame_w, frame_y + frame_h + 26),
            radius=50,
            fill=(0, 0, 0, 170),
        )
        out.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(30)))
        d = ImageDraw.Draw(out)
        d.rounded_rectangle(
            (fx, frame_y, fx + frame_w, frame_y + frame_h),
            radius=48,
            fill=FRAME_BG,
            outline=FRAME_BORDER,
            width=2,
        )
        screen = shot.convert("RGB").resize((screen_w, screen_h), Image.LANCZOS)
        screen_mask = Image.new("L", (screen_w, screen_h), 0)
        ImageDraw.Draw(screen_mask).rounded_rectangle(
            (0, 0, screen_w - 1, screen_h - 1), radius=35, fill=255
        )
        out.paste(screen, (fx + pad, frame_y + pad), screen_mask)
        d = ImageDraw.Draw(out)
        d.rounded_rectangle(
            (fx + pad, frame_y + pad, fx + pad + screen_w - 1, frame_y + pad + screen_h - 1),
            radius=35,
            outline=(255, 255, 255, 22),
            width=1,
        )

    final = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    final.paste(out, (0, 0), mask)
    return final


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lang",
        choices=sorted(VARIANTS),
        default="en",
        help="banner language variant (default: en)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="rebuild all language variants",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output path (only with a single --lang)",
    )
    args = parser.parse_args()

    if args.all and args.out is not None:
        parser.error("--out cannot be combined with --all")

    targets = list(VARIANTS) if args.all else [args.lang]
    logo = fetch(LOGO_URL)
    for lang in targets:
        variant = VARIANTS[lang]
        brands = fetch(variant["sources"]["brands"])
        specs = fetch(variant["sources"]["specs"])
        banner = build_banner(logo, brands, specs, variant)
        out_path = args.out if args.out is not None else variant["out"]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        banner.save(out_path, "WEBP", quality=92, method=6)
        print(f"Saved [{lang}] {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
