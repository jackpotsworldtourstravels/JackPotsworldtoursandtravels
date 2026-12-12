# -*- coding: utf-8 -*-
"""Capture each mockup page to a crisp full-page PNG (1440 wide, 2x)."""
import os, glob, sys
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(ROOT, sys.argv[1] if len(sys.argv) > 1 else "pages")
IMAGES = os.path.join(ROOT, sys.argv[2] if len(sys.argv) > 2 else "images")
os.makedirs(IMAGES, exist_ok=True)

files = sorted(glob.glob(os.path.join(PAGES, "*.html")))
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", args=["--force-color-profile=srgb"])
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
    for f in files:
        page.goto("file:///" + f.replace("\\", "/"))
        page.wait_for_timeout(600)  # let Montserrat + layout settle
        out = os.path.join(IMAGES, os.path.splitext(os.path.basename(f))[0] + ".png")
        page.screenshot(path=out, full_page=True)
        print("shot", os.path.basename(out))
    browser.close()
print("done")
