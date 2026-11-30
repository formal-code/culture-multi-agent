"""Offline checks for the expanded collection scope and run limits."""
from urllib.parse import urlsplit
import unittest

import config
from culture.types import Budget


class CollectionConfigTests(unittest.TestCase):
    def test_city_sources_and_delivery_are_separate(self):
        sites = config.sites_for_city("青岛")
        self.assertEqual(len(sites), 6)
        self.assertEqual({site["id"] for site in sites},
                         {"laoshan_scenic", "dazhong", "gov", "tourism", "qingdaonews",
                          "natural_resources"})
        self.assertEqual(config.output_dir_for_city("青岛"), config.ROOT / "data" / "青岛")
        self.assertEqual(config.output_dir_for_city("聊城"), config.OUTPUT_DIR)
        tourism = next(site for site in sites if site["id"] == "tourism")
        self.assertIn("http://whlyj.qingdao.gov.cn/wlzx/index.shtml", tourism["entry_urls"])
        scenic = next(site for site in sites if site["id"] == "laoshan_scenic")
        self.assertIn("https://qdlaoshan.cn/News-index-s1-2.html", scenic["entry_urls"])
        self.assertEqual(len(scenic["media_page_urls"]), 4)
        self.assertIn("qdlaoshan.cn", scenic["hosts"])
        gov = next(site for site in sites if site["id"] == "gov")
        self.assertEqual(urlsplit(gov["url"]).scheme, "https")
        with self.assertRaises(ValueError):
            config.sites_for_city("济南")

    def test_seven_unique_sites_include_all_four_requested_sources(self):
        sites = config.OFFICIAL_SITES
        self.assertEqual(len(sites), 7)
        self.assertEqual(len({site["id"] for site in sites}), 7)
        self.assertTrue({
            "http://www.dongchangfu.gov.cn/",
            "https://liaocheng.dzwww.com/",
            "http://zrghj.liaocheng.gov.cn/",
            "https://yunhebowuguan.cn/",
        }.issubset({site["url"] for site in sites}))
        for site in sites:
            with self.subTest(site=site["id"]):
                self.assertIn(urlsplit(site["url"]).hostname, site["hosts"])

    def test_expanded_budgets_and_five_page_site_rotation(self):
        budget = Budget()
        self.assertEqual(config.MAX_CANDIDATES, 500)
        self.assertEqual(config.MAX_PAGES, 280)
        self.assertEqual(config.MAX_MODEL_CALLS, 501)
        self.assertEqual(config.MAX_REQUESTS, 1800)
        self.assertEqual(config.MAX_SECONDS, 90 * 60)
        self.assertEqual(config.MAX_DOWNLOAD_BYTES, 15 * 1024 ** 3)
        self.assertEqual(config.SITE_BATCH, 5)
        for field, name in (("max_candidates", "MAX_CANDIDATES"), ("max_pages", "MAX_PAGES"),
                            ("max_calls", "MAX_MODEL_CALLS"), ("max_requests", "MAX_REQUESTS"),
                            ("max_seconds", "MAX_SECONDS"), ("max_download_bytes", "MAX_DOWNLOAD_BYTES")):
            self.assertEqual(getattr(budget, field), getattr(config, name))


if __name__ == "__main__":
    unittest.main()
