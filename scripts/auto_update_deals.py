#!/usr/bin/env python3
"""Autonomous 3-hour Amazon.sa deals refresher for Orood Hasria (GitHub Actions / CLI)."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from build_deals_feed import enrich_and_validate

RIYADH_TZ = timezone(timedelta(hours=3))
ROOT = Path(__file__).resolve().parent.parent
DEALS_PATH = ROOT / "deals.json"
PINNED_CODES_PATH = ROOT / "pinned_codes.json"
HISTORY_PATH = ROOT / "price_history.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    ),
    "Accept-Language": "ar-SA,ar;q=0.9,en;q=0.8",
}

KNOWN_BRANDS = {
    "anker", "soundcore", "asus", "samsung", "apple", "sony", "jbl", "bose",
    "lg", "gigabyte", "ring", "eufy", "nike", "adidas", "crocs", "sennheiser",
    "govee", "garmin", "philips", "braun", "dyson", "tefal", "kenwood", "qv",
    "ugreen", "baseus", "xiaomi", "huawei", "logitech", "razer", "hp", "lenovo",
}


def format_riyadh_arabic(dt: datetime) -> str:
    hour12 = dt.hour % 12 or 12
    period = "صباحاً" if dt.hour < 12 else "مساءً"
    return f"اليوم {hour12}:{dt.minute:02d} {period}"


def refresh_existing_prices_from_amazon_search(deals: list[dict[str, Any]]) -> int:
    """Politely check live Amazon.sa search prices for tracked ASINs without overwriting on failure."""
    updated_count = 0
    for deal in deals[:10]:
        asin = deal.get("asin", "")
        if not asin:
            continue
        url = f"https://www.amazon.sa/s?k={urllib.parse.quote(asin)}"
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status != 200:
                    continue
                html = resp.read(250_000).decode("utf-8", errors="ignore")
            if "validatecaptcha" in html.lower() or "أدخل الأحرف" in html:
                continue
            idx = html.find(f'data-asin="{asin}"')
            if idx == -1:
                continue
            chunk = html[idx : idx + 6000]
            pm = re.search(r'class="a-offscreen"[^>]*>\s*(?:SAR|ر\.س|ريال)?\s*([0-9,]+(?:\.[0-9]{1,2})?)', chunk)
            if not pm:
                continue
            live_price = float(pm.group(1).replace(",", ""))
            if 5.0 <= live_price < 100_000.0 and live_price != float(deal["priceSar"]):
                deal["priceSar"] = round(live_price, 2)
                orig = float(deal.get("originalPriceSar") or 0.0)
                if orig > live_price:
                    deal["discountPercent"] = int(round(((orig - live_price) / orig) * 100))
                updated_count += 1
        except Exception:
            continue
    return updated_count


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    now = datetime.now(RIYADH_TZ)
    feed = json.loads(DEALS_PATH.read_text(encoding="utf-8"))
    if PINNED_CODES_PATH.exists():
        feed["promoCodes"] = json.loads(PINNED_CODES_PATH.read_text(encoding="utf-8"))

    changed = refresh_existing_prices_from_amazon_search(feed.get("deals", []))
    feed["updatedAt"] = now.isoformat(timespec="seconds")
    feed["updatedAtArabic"] = format_riyadh_arabic(now)

    hist_target = None if dry_run else HISTORY_PATH
    enriched = enrich_and_validate(feed, hist_target)

    if not dry_run:
        DEALS_PATH.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"Auto-update complete (dry_run={dry_run}): {len(enriched['deals'])} deals validated, "
        f"{changed} live price updates, updatedAt={enriched['updatedAt']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
