"""Model response -> normalized plan -> discovery -> article relevance, offline."""
import json
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from culture.extract import article_matches_targets, find_links, normalize_plan
from culture.intent import finalize_intent
from culture.model import analyze_request
from culture.types import Article, Plan


class KeywordFlowTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.complete.return_value = json.dumps({
            "city": "青岛", "themes": ["海边风景"], "search_keywords": [
                "青岛海边", "青岛海滨", "青岛海景", "青岛海岸", "青岛海湾", "海滨风光"],
            "targets": [], "districts": [], "exclude_terms": [], "media_type": "all"})
        self.plan = analyze_request(self.client, "青岛的海边风景")
        self.site = {"id": "test", "url": "https://example.org/", "hosts": ["example.org"]}

    def test_repeated_normalization_keeps_all_model_terms(self):
        plan = self.plan
        for _ in range(3):
            plan = normalize_plan(plan)
        self.assertEqual(plan.search_keywords, self.plan["search_keywords"])
        self.assertIn("海景", plan.theme_keywords)
        self.assertEqual(plan.districts, [])
        self.assertEqual(plan.themes, ["海边风景"])

    def test_model_terms_reach_article_discovery_and_search_form(self):
        html = ("<a href='/20261127/sea.html'>海景如画，海岸风光醉游人</a>"
                "<a href='/20261127/food.html'>美食节开幕</a>"
                "<form action='/search.html'><input name='keyword'></form>")
        links = find_links(html, self.site["url"], self.site, self.plan, page_kind="home")
        articles = [link for link in links if link.kind == "article"]
        self.assertEqual([link.title for link in articles], ["海景如画，海岸风光醉游人"])
        queries = [parse_qs(urlsplit(link.url).query)["keyword"][0]
                   for link in links if link.kind == "search"]
        self.assertIn("青岛 海景", queries)
        self.assertFalse(any("青岛 青岛" in query for query in queries))
        self.assertTrue(article_matches_targets(Article("u", "海景如画", "海湾风光。", []), self.plan))
        self.assertFalse(article_matches_targets(Article("u", "美食节", "餐饮活动。", []), self.plan))
        self.client.complete.assert_called_once()

    def test_targets_and_exclusions_remain_constraints(self):
        plan = dict(self.plan, targets=["栈桥"], exclude_terms=["施工"])
        self.assertFalse(article_matches_targets(Article("u", "海景如画", "海湾风光。", []), plan))
        self.assertFalse(article_matches_targets(Article("u", "栈桥海景", "施工中。", []), plan))
        self.assertTrue(article_matches_targets(Article("u", "栈桥海景", "海湾风光。", []), plan))

    def test_site_search_combines_named_target_with_explicit_theme(self):
        site = dict(self.site, search_enabled=True)
        html = '<form method="get" action="/search"><input name="keyword"></form>'
        plan = Plan("青岛崂山风光", city="青岛", targets=["崂山"], themes=["风光"])
        links = find_links(html, self.site["url"], site, plan, page_kind="search_entry")
        queries = [parse_qs(urlsplit(link.url).query)["keyword"][0] for link in links]
        search_terms = finalize_intent(plan)["search_terms"]
        self.assertIn("青岛 崂山 风光", queries)
        self.assertTrue(all(query != "崂山" for query in queries))
        self.assertTrue(all("崂山" in query
                            and any(term in query for term in search_terms)
                            for query in queries))
        self.assertFalse(any(term in query for query in queries
                             for term in ("湖畔", "河畔", "荷塘", "湿地")))

    def test_city_only_request_does_not_invent_filters(self):
        plan = normalize_plan(Plan("青岛", city="青岛"))
        self.assertEqual(plan.theme_keywords, [])
        self.assertEqual(plan.districts, [])
        self.assertEqual(plan.targets, [])


if __name__ == "__main__":
    unittest.main()
