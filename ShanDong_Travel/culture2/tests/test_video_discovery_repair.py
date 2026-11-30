"""Body-qualified video discovery must survive creative titles and pagination."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import config
from culture.collector import _collect_plan
from culture.extract import find_links
from culture.intent import matches_theme_context
from culture.types import Budget, CollectionError


class VideoDiscoveryRepairTests(unittest.TestCase):
    def run_body_fixture(self, discovery_only=True):
        site = {'id': 'fixture', 'name': '青岛来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': True}
        plan = {'city': '青岛', 'districts': ['市南区'], 'themes': ['风景'],
                'media_type': 'video', 'targets': []}
        pages = {site['url']: '<a href="/search?keyword=x">站内搜索</a>',
                 site['url'] + 'search?keyword=x': '<a href="/202611/t1.htm">市南风光</a>',
                 site['url'] + '202611/t1.htm': '<h1>你好，这里是市南</h1><div class="article-content">'
                    '<p>青岛市南区海岸日出风光，碧海与城市风貌相映。</p>'
                    '<video src="/clip.mp4"></video></div>'}
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        web.download.side_effect = CollectionError('offline fixture stops before review')
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}):
            report = _collect_plan(plan, Budget(max_pages=10, max_calls=0 if discovery_only else 1), model, web,
                                   lambda _: None, output_dir=Path(tmp), discovery_only=discovery_only)
        return report, web, model

    def test_body_evidence_qualifies_negative_scoring_title(self):
        report, web, model = self.run_body_fixture()
        self.assertEqual(report['discovery']['unique_video_addresses_matching_request'], 1)
        web.download.assert_not_called()
        model.complete.assert_not_called()

    def test_regular_collection_reaches_video_after_body_verification(self):
        report, web, model = self.run_body_fixture(discovery_only=False)
        self.assertEqual(report['media_summary']['video']['unique_addresses_found'], 1)
        web.download.assert_called_once()
        model.complete.assert_not_called()

    def test_new_unrelated_video_stories_do_not_end_pagination(self):
        site = {'id': 'fixture', 'name': '青岛来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False,
                'entry_urls': ['https://example.org/video/'],
                'entry_media_types': {'https://example.org/video/': 'video'}}
        pages = {site['url']: '', site['url'] + 'video/':
                 '<a href="/202611/t1.htm">青岛崂山云海</a><a href="page2.htm" rel="next">下一页</a>'}
        for n in range(2, 5):
            pages[site['url'] + f'video/page{n}.htm'] = (
                f'<a href="/202611/t{n}.htm">青岛崂山云海{n}</a>'
                + (f'<a href="page{n+1}.htm" rel="next">下一页</a>' if n < 4 else ''))
        pages[site['url'] + 'video/page4.htm'] += '<a href="/202611/final.htm">市南海景视频</a>'
        pages[site['url'] + '202611/final.htm'] = (
            '<h1>市南海景视频</h1><div class="article-content">'
            '<p>青岛市南区日出海景风光。</p><video src="/video.mp4"></video></div>')
        web, model = Mock(), Mock()
        opened = []
        def fetch(url, **kwargs):
            opened.append(url)
            return url, pages[url]
        web.html.side_effect = fetch
        plan = {'city': '青岛', 'districts': ['市南区'], 'themes': ['风景'], 'media_type': 'video'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}):
            report = _collect_plan(plan, Budget(max_pages=12, max_calls=0), model, web,
                                   lambda _: None, output_dir=Path(tmp), discovery_only=True)
        self.assertIn(site['url'] + '202611/final.htm', opened)
        self.assertEqual(report['discovery']['unique_video_addresses_matching_request'], 1)

    def test_real_video_route_allows_creative_scenic_title_for_body_check(self):
        site = {'id': 'fixture', 'url': 'https://example.org/', 'hosts': ['example.org'],
                'search_enabled': False}
        html = '<a href="/202611/t1.htm">青岛：航拍老城区 每一帧都美成画</a>'
        plan = {'city': '青岛', 'themes': ['风景'], 'media_type': 'video'}
        self.assertFalse(find_links(html, site['url'], site, plan, page_kind='home'))
        links = find_links(html, site['url']+'video/', site, plan,
                           page_kind='column', video_route=site['url']+'video/')
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].video_route)
        self.assertTrue(matches_theme_context('老街、老楼构成青岛独特的城市风貌。', plan))
        self.assertFalse(matches_theme_context('召开老城建设工作会议。', plan))

    def test_district_query_includes_broader_video_variant(self):
        site = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        html = '<form action="https://so.dzwww.com/df/" method="get">'
        html += '<input name="query"><input type="hidden" name="site" value="qingdao"></form>'
        plan = {'city': '青岛', 'districts': ['市南区'], 'themes': ['风景'], 'media_type': 'all'}
        queries = [c.search_query for c in find_links(html, site['url'], site, plan, page_kind='home')]
        self.assertIn('市南 视频', queries)
        self.assertTrue(any('风景' in q for q in queries))
        self.assertLessEqual(len(queries), config.MAX_SEARCH_QUERIES)


if __name__ == '__main__':
    unittest.main()
