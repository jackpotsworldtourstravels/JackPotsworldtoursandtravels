# -*- coding: utf-8 -*-
"""Vendor destination photographs from Wikimedia Commons into frontend/assets/destinations/.

    python scripts/fetch_destination_images.py            # fetch everything missing
    python scripts/fetch_destination_images.py --force    # re-download and re-encode all
    python scripts/fetch_destination_images.py goa delhi  # just these slugs

THE SIBLING OF fetch_hotel_images.py, AND IT BORROWS THAT SCRIPT'S CORE rather
than restating it: ``fetch_metadata``, ``licence_ok`` and ``download`` are
imported, so the licence rules the hotel photos are held to are literally the
same code, not a copy that can drift away from them. What is local here is the
curated file list, the output directory and the two emitters.

WHY A CURATED LIST AND NOT A SEARCH. The same reason the hotel script gives:
an automated "first search hit" for "Goa" returns maps, coats of arms, government
buildings and a scan of a 1961 newspaper. Each title below was chosen from a
Commons search by hand — landscape, high resolution, recognisably the place, and
free enough to ship.

Only Public Domain / CC0 / CC BY / CC BY-SA are accepted; NC and ND are refused
because they are not free for a commercial booking portal. A slug whose licence
does not pass is REPORTED AND SKIPPED, never silently substituted — the card
falls back to its tint, which is a worse-looking card and an honest one.

Nothing hotlinks. The portal only ever loads files out of assets/destinations/,
so a blocked or rate-limited upload.wikimedia.org cannot turn the homepage into a
row of broken images.

Requires Pillow: `pip install Pillow`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

# The licence gate, the Commons client and the downloader, shared with the hotel
# script. Importing is safe: that module does its work under a __main__ guard.
from fetch_hotel_images import (  # noqa: E402
    download,
    fetch_metadata,
    licence_ok,
    strip_html,
)

OUT_DIR = os.path.join(ROOT, "frontend", "assets", "destinations")
JS_OUT = os.path.join(ROOT, "frontend", "assets", "js", "destination-images.js")
CREDITS = os.path.join(OUT_DIR, "CREDITS.md")

#: 4:3 at three widths, matching the hotel art so the two shelves crop alike.
#: 960 covers a full-bleed mobile card on a 2x screen; 480 the desktop column;
#: 1600 the homepage's featured editorial cards on a 2x screen. <slug>.webp
#: stays the 960w file, so every existing reader of the manifest is unchanged.
WIDTHS = (960, 480, 1600)
#: What Commons is asked to render: the largest width, so every variant is a
#: downsample.
FETCH_WIDTH = max(WIDTHS)
ASPECT = (4, 3)
WEBP_QUALITY = 80

#: destination slug -> Commons "File:..." title.
#:
#: THE SLUG IS THE ONE IN customer_destinations. That is the whole join: the
#: database stores the slug in image_key, this script writes <slug>.webp, and the
#: browser derives the path. No name appears in frontend JavaScript, and adding a
#: destination is a row plus an entry here — not a code change.
PHOTOS = {
    # Replaced on request: the old Palolem panoramio shot was a beached boat
    # under a white sky, which read as a grey card wherever Goa appeared -
    # the homepage shelf, the destination hero and the package cards. This is
    # the same beach at golden hour, with the palms, the huts and the curve of
    # the bay, which is what the page is selling.
    "goa":        "File:Palolem Beach (5580920479).jpg",
    # 2026-09 AUDIT. Every title below was re-compared against 15-20 Commons
    # candidates for its place (landmark, light, crop, resolution). Five kept
    # their photograph and only gained the 1600w variant; ten were replaced -
    # a flat daytime or grey-sky shot, a frame seen through a balcony railing,
    # a minor pavilion standing in for Wat Arun, a stage rig in front of India
    # Gate - by the strongest image of the same place.
    "hyderabad":  "File:Charminar night view in Hyderabad 31.jpg",
    "mumbai":     "File:Gateway of India in the evening, Mumbai, India.jpg",
    "delhi":      "File:20191205 Grobowiec Humajuna w Delhi 1055 6794.jpg",
    "bengaluru":  "File:Vidhana Soudha LE.jpg",
    "kashmir":    "File:Dal Lake Hazratbal Srinagar.jpg",
    "jaipur":     "File:Hawa Mahal - Jaipur - Rajasthan - 001.jpg",
    "kolkata":    "File:Victoria Memorial situated in Kolkata.jpg",
    "vijayawada": "File:View of Temple at Praksam Barage with Night Lights.jpg",
    "tirupati":   "File:Tirumala 090615.jpg",
    "dubai":      "File:Downtown, Dubai (36714617205).jpg",
    "bali":       "File:Tanah-Lot Bali Indonesia Pura-Tanah-Lot-01.jpg",
    # Never a hotel or resort as a place's picture (Anantara Kihavah was here).
    "maldives":   "File:Beach Scene - Male - Maldives - 01 (14064527178).jpg",
    # Never a hotel as a city's picture (Marina Bay Sands was here).
    "singapore":  "File:Merlion (I).jpg",
    "thailand":   "File:Wat Arun Sunset.jpg",
    # 2026-12 VISA SERVICE. Country slugs used by the Visa destination cards
    # (visa-data.js `image`). One recognisable landmark per country, chosen by
    # hand from Commons candidates and approved by the owner.
    "malaysia":   "File:Petronas twin towers at night.jpg",
    "sri-lanka":  "File:Sigiriya Rock Fortress View from Pidurangala Rock.jpg",
    "uk":         "File:Tower Bridge at Dawn.jpg",
    "france":     "File:Eiffel Tower and Pont Alexandre III at night.jpg",
    "usa":        "File:Statue of Liberty, NY.jpg",
    "australia":  "File:Sydney Opera House and Harbour Bridge, southeast view 20230224 1.jpg",
}

#: Where the 4:3 crop sits horizontally, 0 = hard left, 1 = hard right. Only for
#: photographs whose landmark is off-centre; everything else crops centred.
FOCUS_X = {
    "hyderabad": 0.18,   # Charminar stands in the left third of the frame
}


def log(msg: str) -> None:
    print(msg, flush=True)


def to_webp(raw: bytes, slug: str) -> list[tuple[str, int]]:
    """Centre-crop to 4:3 and write one WebP per width.

    The vertical bias is the hotel script's, for the same reason: trimming a tall
    photograph evenly cuts the top off a skyline, so the crop keeps more of the
    upper third where the landmark usually is.
    """
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    target = ASPECT[0] / ASPECT[1]
    w, h = img.size
    if w / h > target:
        new_w = round(h * target)
        left = round((w - new_w) * FOCUS_X.get(slug, 0.5))
        img = img.crop((left, 0, left + new_w, h))
    else:
        new_h = round(w / target)
        top = round((h - new_h) * 0.35)
        img = img.crop((0, top, w, top + new_h))

    written = []
    for width in WIDTHS:
        height = round(width / target)
        resized = img.resize((width, height), Image.LANCZOS)
        name = f"{slug}.webp" if width == WIDTHS[0] else f"{slug}-{width}.webp"
        path = os.path.join(OUT_DIR, name)
        resized.save(path, "WEBP", quality=WEBP_QUALITY, method=6)
        written.append((name, os.path.getsize(path)))
    return written


def _stamp(slug: str) -> str:
    """Eight hex of the 960w file's MD5 — the cache key for that picture."""
    path = os.path.join(OUT_DIR, f"{slug}.webp")
    try:
        with open(path, "rb") as fh:
            return hashlib.md5(fh.read()).hexdigest()[:8]
    except OSError:
        # No file means no stamp, and the manifest should not claim one. The
        # entry stays truthy so presence still reads correctly.
        return "1"


def write_js(records: dict) -> None:
    """The manifest the browser reads. Data only, and presence is the contract.

    Mirrors hotel-images.js: a slug listed here has both widths on disk, so the
    frontend derives ``assets/destinations/<slug>.webp`` without a second lookup
    and without an existence check per card.
    """
    # A CONTENT STAMP, NOT JUST `true`. The path a browser fetches is derived
    # from the slug, so replacing a photograph changes the bytes at a URL that
    # never changes - and every browser that has been to the site keeps the
    # old picture until its copy expires. (That is exactly what happened when
    # Goa's photograph was replaced: the file on the server was new, every
    # visitor's screen was not.)
    #
    # The value is the first 8 hex of the file's MD5. Clients append it as a
    # `?v=`, so new bytes mean a new URL and the swap is immediate. It is also
    # still TRUTHY, which is the whole contract older readers of this manifest
    # rely on - nothing that only asks "is this slug present" has to change.
    files = {slug: _stamp(slug) for slug in sorted(records)}
    credits = {
        slug: {"artist": rec["artist"], "licence": rec["licence"],
               "source": rec["descr_url"]}
        for slug, rec in sorted(records.items())
    }
    lines = [
        "'use strict';",
        "/* GENERATED by scripts/fetch_destination_images.py — do not edit by hand.",
        "   Run `python scripts/fetch_destination_images.py` to add or replace one.",
        "",
        "   Every slug listed here exists in frontend/assets/destinations/ as",
        "   <slug>.webp (960w), <slug>-480.webp and <slug>-1600.webp. Licence and attribution",
        "   for each are in frontend/assets/destinations/CREDITS.md.",
        "",
        "   THE SLUG IS THE DATABASE'S image_key. The API sends the key, this file",
        "   says whether art for it shipped, and the path is derived from the two.",
        "   No destination name appears in either — see home-destinations.js. */",
        "",
        "const DESTINATION_IMAGE_DIR = 'assets/destinations/';",
        "",
        "/* image_key -> a short content stamp of that file (truthy, like the",
        "   `true` it replaced). Presence still means 'this slug has artwork';",
        "   the value is what the client appends as ?v= so that REPLACING a",
        "   photograph reaches browsers that already cached the old one. */",
        "const DESTINATION_IMAGE_FILES = " + json.dumps(files, indent=2, sort_keys=True) + ";",
        "",
        "/* Photographer credit per slug, for the attribution surface. */",
        "const DESTINATION_IMAGE_CREDITS = " + json.dumps(credits, indent=2, sort_keys=True) + ";",
        "",
    ]
    with open(JS_OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    log(f"  wrote {os.path.relpath(JS_OUT, ROOT)}")


def write_credits(records: dict) -> None:
    """Regenerated from live Commons metadata, never hand-maintained.

    A stale attribution file is the one failure mode here that actually matters
    legally, and hand-maintenance is how it goes stale silently.
    """
    out = [
        "# Destination photograph credits",
        "",
        "Generated by `scripts/fetch_destination_images.py` from Wikimedia Commons",
        "metadata. Do not edit by hand — re-run the script instead.",
        "",
        "Every file here is Public Domain, CC0, CC BY or CC BY-SA. Nothing under a",
        "NonCommercial or NoDerivatives licence is accepted.",
        "",
        "| Destination | Photographer | Licence | Source |",
        "| --- | --- | --- | --- |",
    ]
    for slug, rec in sorted(records.items()):
        artist = (rec["artist"] or "Unknown").replace("|", "/")
        out.append(
            f"| `{slug}` | {artist} | {rec['licence']} | [{rec['title']}]({rec['descr_url']}) |"
        )
    out.append("")
    with open(CREDITS, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out))
    log(f"  wrote {os.path.relpath(CREDITS, ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slugs", nargs="*", help="only these (default: all missing)")
    ap.add_argument("--force", action="store_true", help="re-download everything")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    wanted = args.slugs or sorted(PHOTOS)
    unknown = [s for s in wanted if s not in PHOTOS]
    if unknown:
        log(f"unknown slug(s): {', '.join(unknown)}")
        return 2

    records: dict[str, dict] = {}
    skipped: list[str] = []

    for slug in wanted:
        title = PHOTOS[slug]
        primary = os.path.join(OUT_DIR, f"{slug}.webp")
        if os.path.exists(primary) and os.path.exists(os.path.join(OUT_DIR, f"{slug}-1600.webp")) and not args.force:
            log(f"{slug}: present, skipping download")
        log(f"{slug}: {title}")
        try:
            meta = fetch_metadata(title, FETCH_WIDTH)
        except Exception as exc:                      # noqa: BLE001 — reported, not raised
            log(f"  ! metadata failed: {exc}")
            skipped.append(slug)
            continue

        if not licence_ok(meta["licence"]):
            log(f"  ! licence refused: {meta['licence'] or '(none reported)'}")
            skipped.append(slug)
            continue

        if not os.path.exists(os.path.join(OUT_DIR, f"{slug}-1600.webp")) or args.force:
            try:
                raw = download(meta["thumb_url"])
                for name, size in to_webp(raw, slug):
                    log(f"  {name}  {size // 1024} KB")
            except Exception as exc:                  # noqa: BLE001
                log(f"  ! download/encode failed: {exc}")
                skipped.append(slug)
                continue
            time.sleep(0.4)                           # be polite to Commons

        records[slug] = meta
        log(f"  ok  {meta['licence']}  {strip_html(meta['artist'])[:60]}")

    if records:
        write_js(records)
        write_credits(records)

    log("")
    log(f"done: {len(records)} with art, {len(skipped)} skipped")
    if skipped:
        log(f"skipped: {', '.join(skipped)} — these keep the tinted fallback")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
