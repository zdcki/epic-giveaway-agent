import unittest
from datetime import datetime, timedelta, timezone

from epic_agent import find_daily_game

NOW = datetime(2026, 12, 23, 16, 10, tzinfo=timezone.utc)


def make_element(title, start, end, offer_type="BASE_GAME", discount=0, slug="test-game"):
    return {
        "title": title,
        "description": "Test description",
        "offerType": offer_type,
        "offerMappings": [{"pageSlug": slug}],
        "promotions": {
            "promotionalOffers": [
                {
                    "promotionalOffers": [
                        {
                            "startDate": start.isoformat(),
                            "endDate": end.isoformat(),
                            "discountSetting": {"discountPercentage": discount},
                        }
                    ]
                }
            ]
        },
    }


class FindDailyGameTests(unittest.TestCase):
    def test_picks_active_24_hour_base_game(self):
        start = NOW - timedelta(hours=2)
        end = start + timedelta(hours=24)
        result = find_daily_game([make_element("Mystery Game", start, end)], NOW)
        self.assertIsNotNone(result)
        self.assertEqual(result.title, "Mystery Game")
        self.assertEqual(result.url, "https://store.epicgames.com/ru/p/test-game")

    def test_ignores_weekly_promotions(self):
        start = NOW - timedelta(days=2)
        end = start + timedelta(days=7)
        result = find_daily_game([make_element("Weekly Game", start, end)], NOW)
        self.assertIsNone(result)

    def test_ignores_addons(self):
        start = NOW - timedelta(hours=1)
        end = start + timedelta(hours=24)
        element = make_element("DLC", start, end, offer_type="ADD_ON")
        self.assertIsNone(find_daily_game([element], NOW))

    def test_ignores_expired_or_not_started_offers(self):
        expired_start = NOW - timedelta(days=2)
        expired = make_element("Expired", expired_start, expired_start + timedelta(hours=24))
        future_start = NOW + timedelta(hours=1)
        future = make_element("Future", future_start, future_start + timedelta(hours=24))
        self.assertIsNone(find_daily_game([expired, future], NOW))

    def test_ignores_nonzero_discount(self):
        start = NOW - timedelta(hours=1)
        end = start + timedelta(hours=24)
        element = make_element("Not Free", start, end, discount=20)
        self.assertIsNone(find_daily_game([element], NOW))


if __name__ == "__main__":
    unittest.main()
