#!/usr/bin/env python3
"""Assemble the static site artifact from site/ plus public config."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

if DIST.exists():
    shutil.rmtree(DIST)
shutil.copytree(ROOT / "site", DIST)
(DIST / "config").mkdir(parents=True, exist_ok=True)
shutil.copy2(ROOT / "config" / "watchlists.json", DIST / "config" / "watchlists.json")
print(f"Built {DIST}")
