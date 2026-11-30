"""Reject invented search endpoints; all fixtures run without network/models."""
import unittest
from urllib.parse import parse_qs, urlsplit

from culture.extract import find_links
from culture.types import Plan


class SearchFormEndpointTests(unittest.TestCase):
    site = {"id": "fixture", "url": "https://example.org/",
            "hosts": ["example.org"], "search_enabled": True}

    def links(self, html, url, kind):
        plan = Plan("青岛崂山风光视频", city="青岛", targets=["崂山"],
                    themes=["风光"], media_type="video")
        return [c for c in find_links(html, url, self.site, plan, page_kind=kind)
                if c.kind == "search"]

    def test_missing_action_on_article_does_not_invent_search(self):
        self.assertEqual(self.links('<form><input name="q"></form>',
                         'https://example.org/content/2026-11/17/content_1.htm', 'article'), [])

    def test_missing_action_on_home_does_not_invent_search(self):
        self.assertEqual(self.links('<form><input name="searchWord"></form>',
                                   self.site['url'], 'home'), [])

    def test_javascript_submission_requires_separate_site_adapter(self):
        self.assertEqual(self.links(
            '<form action="/" onsubmit="return doSearch();"><input name="q"></form>',
            self.site['url'], 'home'), [])

    def test_real_get_search_action_and_hidden_fields_are_preserved(self):
        links = self.links('<form action="/search" method="get">'
                           '<input name="keyword"><input type="hidden" name="site" value="news">'
                           '</form>', self.site['url'], 'home')
        self.assertTrue(links)
        for c in links:
            self.assertEqual(urlsplit(c.url).path, '/search')
            self.assertEqual(parse_qs(urlsplit(c.url).query)['site'], ['news'])

    def test_missing_action_on_actual_search_entry_uses_current_endpoint(self):
        self.assertTrue(self.links('<form><input name="q"></form>',
                                   'https://example.org/search', 'search_entry'))


if __name__ == '__main__':
    unittest.main()
