import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from build_deals_feed import (
    compute_stacked_price,
    update_price_history,
    validate_feed,
)


class BuildDealsFeedTest(unittest.TestCase):
    def setUp(self):
        self.tasheel_code = {
            "id": "code-tasheel-20",
            "code": "TASHEEL",
            "titleAr": "خصم إضافي 20% ببطاقات تسهيل وبسيطة",
            "descriptionAr": "خصم 20% إضافي حتى 175 ريال على الطلبات من 100 ريال فأكثر.",
            "discountPercent": 20,
            "maxDiscountSar": 175.0,
            "minSpendSar": 100.0,
            "bankOrTag": "بطاقات تسهيل / بسيطة",
            "expiresLabelAr": "لفترة محدودة",
            "isExclusive": True,
            "isCheckoutCode": True,
            "applyUrl": "https://www.amazon.sa/gp/goldbox",
        }
        self.prime_perk = {
            "id": "code-prime-free",
            "code": "PRIME",
            "titleAr": "مزايا برايم",
            "descriptionAr": "شحن مجاني",
            "discountPercent": 10,
            "maxDiscountSar": 100.0,
            "minSpendSar": 50.0,
            "bankOrTag": "برايم",
            "expiresLabelAr": "مستمر",
            "isExclusive": False,
            "isCheckoutCode": False,
            "applyUrl": "https://www.amazon.sa/-/en/prime",
        }

    def test_compute_stacked_price_applies_percentage_when_above_min_spend(self):
        code, final_price = compute_stacked_price(119.0, [self.tasheel_code])
        self.assertEqual(code, "TASHEEL")
        self.assertEqual(final_price, 95.2)

    def test_compute_stacked_price_returns_none_below_min_spend(self):
        code, final_price = compute_stacked_price(60.0, [self.tasheel_code])
        self.assertIsNone(code)
        self.assertIsNone(final_price)

    def test_compute_stacked_price_ignores_non_checkout_perks(self):
        code, final_price = compute_stacked_price(79.0, [self.tasheel_code, self.prime_perk])
        self.assertIsNone(code)
        self.assertIsNone(final_price)

    def test_compute_stacked_price_respects_max_discount_cap(self):
        code, final_price = compute_stacked_price(2000.0, [self.tasheel_code])
        self.assertEqual(code, "TASHEEL")
        self.assertEqual(final_price, 1825.0)

    def test_update_price_history_tracks_lowest_and_historical_low(self):
        history = {
            "B0F4884LN3": {
                "lowestSar": 135.0,
                "highestSar": 249.0,
                "lastSar": 149.0,
                "seenCount": 3,
                "lastSeenAt": "2026-12-29T00:00:00+03:00",
            }
        }
        deals = [{"asin": "B0F4884LN3", "priceSar": 119.0}]
        updated, flags = update_price_history(history, deals, "2026-12-30T09:00:00+03:00")
        self.assertEqual(updated["B0F4884LN3"]["lowestSar"], 119.0)
        self.assertEqual(updated["B0F4884LN3"]["lastSar"], 119.0)
        self.assertEqual(updated["B0F4884LN3"]["seenCount"], 4)
        self.assertTrue(flags["B0F4884LN3"])

    def test_validate_feed_rejects_duplicate_promo_ids_and_accepts_valid_v1_feed(self):
        good_feed = {
            "schemaVersion": 1,
            "updatedAt": "2026-12-30T09:00:00+03:00",
            "updatedAtArabic": "اليوم 9:00 صباحاً",
            "nextUpdateHours": 3,
            "aiRadar": {
                "headline": "أقوى الفرص الآن",
                "summary": "تخفيضات حقيقية على إلكترونيات مختارة",
                "topHighlightAsins": ["B0F4884LN3"],
                "bestCode": "TASHEEL",
            },
            "promoCodes": [self.tasheel_code],
            "deals": [
                {
                    "asin": "B0F4884LN3",
                    "titleAr": "سماعة Soundcore Q20i من Anker",
                    "titleOriginal": "soundcore by Anker Q20i",
                    "brand": "Anker / Soundcore",
                    "category": "audio",
                    "categoryAr": "صوتيات",
                    "tier": "strong",
                    "priceSar": 119.0,
                    "originalPriceSar": 249.0,
                    "discountPercent": 52,
                    "rating": 4.6,
                    "ratingCount": 85437,
                    "imageUrl": "https://m.media-amazon.com/images/I/51test.jpg",
                    "amazonUrl": "https://www.amazon.sa/dp/B0F4884LN3",
                    "dealBadgeAr": "عرض لفترة محدودة",
                    "aiScore": 96,
                    "aiTierLabelAr": "لقطة نادرة 🔥",
                    "aiVerdictAr": "خصم حقيقي ممتاز",
                    "isVerifiedRealDiscount": True,
                    "applicableCode": "TASHEEL",
                    "estimatedPriceAfterCodeSar": 95.2,
                    "tags": ["سماعة", "انكر"],
                }
            ],
        }
        self.assertEqual(validate_feed(good_feed), [])

        dup_promo_feed = dict(good_feed)
        dup_promo_feed["promoCodes"] = [self.tasheel_code, dict(self.tasheel_code)]
        errors = validate_feed(dup_promo_feed)
        self.assertTrue(any("Duplicate promoCode" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
