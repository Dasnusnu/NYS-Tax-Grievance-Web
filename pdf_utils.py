#!/usr/bin/env python3
"""Convert HTML reports to PDF using headless Chrome."""

import subprocess
import sys
from pathlib import Path


CHROME_BINS = [
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def _chrome_bin() -> str:
    import shutil
    for bin in CHROME_BINS:
        if shutil.which(bin):
            return bin
    raise RuntimeError("No Chrome/Chromium binary found. Install google-chrome-stable.")


def html_to_pdf(html_path: Path, pdf_path: Path) -> None:
    chrome = _chrome_bin()
    cmd = [
        chrome,
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=5000",
        f"--print-to-pdf={pdf_path}",
        f"file://{html_path.resolve()}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"Chrome PDF failed:\n{result.stderr}")
