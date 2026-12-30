#!/usr/bin/env python3
"""Schema-v1 feed validator, coupon-stacking calculator, and rolling price-history updater for Orood Hasria."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_TOP_KEYS = (
    "schemaVersion",
    "updatedAt",
    "updatedAtArabic",
    "nextUpdateHours",
    "aiRadar",
    "promoCodes",
    "deals",
)

REQUIRED_DEAL_KEYS = (
    "asin",
    "titleAr",
    "titleOriginal",
    "brand",
    "category",
    "categoryAr",
    "tier",
    "priceSar",
    "originalPriceSar",
    "discountPercent",
    "rating",
    "ratingCount",
    "imageUrl",
    "amazonUrl",
    "dealBadgeAr",
    "aiScore",
    "aiTierLabelAr",
    "aiVerdictAr",
    "isVerifiedRealDiscount",
    "tags",
)

VALID_TIERS = {"strong", "regular"}


def compute_stacked_price(
    price_sar: float, promo_codes: list[dict[str, Any]]
) -> tuple[str | None, float | None]:
    """Return the best applicable (code, estimated_final_price_sar) for a given SAR price."""
    best_code: str | None = None
    best_final: float | None = None

    for promo in promo_codes:
        if promo.get("isCheckoutCode", True) is False:
            continue
        min_spend = float(promo.get("minSpendSar") or 0.0)
        discount_pct = float(promo.get("discountPercent") or 0.0)
        max_disc = float(promo.get("maxDiscountSar") or 0.0)
        code = promo.get("code")
        if not code or discount_pct <= 0 or price_sar < min_spend:
            continue

        raw_discount = price_sar * (discount_pct / 100.0)
        effective_discount = min(raw_discount, max_disc) if max_disc > 0 else raw_discount
        final_price = round(max(0.0, price_sar - effective_discount), 2)

        if best_final is None or final_price < best_final:
            best_final = final_price
            best_code = str(code)

    return best_code, best_final


def update_price_history(
    history: dict[str, dict[str, Any]],
    deals: list[dict[str, Any]],
    now_iso: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, bool]]:
    """Merge current deal prices into rolling history and return (updated_history, is_historical_low_map)."""
    updated = {k: dict(v) for k, v in history.items()}
    low_flags: dict[str, bool] = {}

    for deal in deals:
        asin = deal.get("asin")
        price = deal.get("priceSar")
        if not asin or price is None:
            continue
        price_f = float(price)
        prev = updated.get(asin)
        if prev is None:
            updated[asin] = {
                "lowestSar": price_f,
                "highestSar": float(deal.get("originalPriceSar") or price_f),
                "lastSar": price_f,
                "seenCount": 1,
                "lastSeenAt": now_iso,
            }
            low_flags[asin] = False
        else:
            prev_lowest = float(prev.get("lowestSar", price_f))
            is_new_low = price_f <= prev_lowest
            updated[asin] = {
                "lowestSar": min(prev_lowest, price_f),
                "highestSar": max(float(prev.get("highestSar", price_f)), price_f),
                "lastSar": price_f,
                "seenCount": int(prev.get("seenCount", 0)) + 1,
                "lastSeenAt": now_iso,
            }
            low_flags[asin] = is_new_low

    return updated, low_flags


def validate_feed(feed: dict[str, Any]) -> list[str]:
    """Validate a schema-v1 deals.json payload and return a list of validation error strings."""
    errors: list[str] = []
    for key in REQUIRED_TOP_KEYS:
        if key not in feed:
            errors.append(f"Missing top-level key: {key}")

    if feed.get("schemaVersion") != 1:
        errors.append(f"Invalid schemaVersion: {feed.get('schemaVersion')}")

    radar = feed.get("aiRadar")
    if isinstance(radar, dict):
        for rk in ("headline", "summary", "topHighlightAsins", "bestCode"):
            if rk not in radar:
                errors.append(f"Missing aiRadar key: {rk}")
    else:
        errors.append("aiRadar must be an object")

    promo_codes = feed.get("promoCodes")
    if isinstance(promo_codes, list):
        seen_promo_ids: set[str] = set()
        for idx, promo in enumerate(promo_codes):
            pid = promo.get("id", "") if isinstance(promo, dict) else ""
            if pid and pid in seen_promo_ids:
                errors.append(f"Duplicate promoCode id: {pid}")
            seen_promo_ids.add(pid)
    else:
        errors.append("promoCodes must be a list")

    deals = feed.get("deals")
    if not isinstance(deals, list) or not deals:
        errors.append("deals must be a non-empty list")
    else:
        seen_asins: set[str] = set()
        for idx, deal in enumerate(deals):
            if not isinstance(deal, dict):
                errors.append(f"deals[{idx}] must be an object")
                continue
            for dk in REQUIRED_DEAL_KEYS:
                if dk not in deal:
                    errors.append(f"deals[{idx}] missing key: {dk}")
            asin = deal.get("asin", "")
            if asin in seen_asins:
                errors.append(f"Duplicate ASIN: {asin}")
            seen_asins.add(asin)
            if deal.get("tier") not in VALID_TIERS:
                errors.append(f"deals[{idx}] invalid tier: {deal.get('tier')}")
            score = deal.get("aiScore")
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not (0 <= score <= 100):
                errors.append(f"deals[{idx}] invalid aiScore: {score}")

    return errors


def enrich_and_validate(
    feed: dict[str, Any], history_path: Path | None = None
) -> dict[str, Any]:
    """Attach stacked promo codes to deals, update rolling history if given, and validate."""
    promo_codes = feed.get("promoCodes", [])
    for deal in feed.get("deals", []):
        code, est_price = compute_stacked_price(float(deal["priceSar"]), promo_codes)
        deal["applicableCode"] = code
        deal["estimatedPriceAfterCodeSar"] = est_price

    if history_path is not None:
        existing = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {}
        updated_history, low_flags = update_price_history(
            existing, feed.get("deals", []), feed.get("updatedAt", "")
        )
        history_path.parent.mkdir(parents=True, exist_ok=True)
        history_path.write_text(
            json.dumps(updated_history, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        for deal in feed.get("deals", []):
            deal["isHistoricalLow"] = bool(low_flags.get(deal["asin"], False))

    errors = validate_feed(feed)
    if errors:
        raise ValueError("Feed validation failed:\n- " + "\n- ".join(errors))
    return feed


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: build_deals_feed.py <deals.json> [price_history.json]", file=sys.stderr)
        sys.exit(2)
    deals_file = Path(sys.argv[1])
    hist_file = Path(sys.argv[2]) if len(sys.argv) >= 3 else None
    payload = json.loads(deals_file.read_text(encoding="utf-8"))
    enriched = enrich_and_validate(payload, hist_file)
    deals_file.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: validated {len(enriched['deals'])} deals and {len(enriched['promoCodes'])} promo codes.")
