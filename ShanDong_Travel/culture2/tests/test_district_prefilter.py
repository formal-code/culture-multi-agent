"""District constraints prevent unrelated paid media review, fully offline."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import config
from culture.collector import _collect_plan
from culture.extract import article_matches_targets, find_links
from culture.location import district_evidence
from culture.ranking import worth_opening
from culture.types import Article, Budget


class DistrictPrefilterTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'raw_request': '青岛市南区的风景', 'city': '青岛',
                     'districts': ['市南区'], 'targets': [], 'themes': ['风景'],
                     'search_keywords': ['风景', '风光', '景色', '景观'], 'media_type': 'all'}

    def test_clear_other_district_headlines_are_rejected_before_reading(self):
        for title in ['青岛崂山云海奇观', '青岛平度市旧店镇冰瀑', '青岛即墨区雪景']:
            with self.subTest(title=title):
                self.assertFalse(worth_opening(title, self.plan)[0])
        self.assertTrue(worth_opening('青岛市南区海景风光', self.plan)[0])

    def test_article_requires_requested_district_not_only_qingdao(self):
        for title, body in [('青岛日出', '海边日出风光。'),
                            ('青岛崂山云海', '市南区游客到崂山看云海。'),
                            ('青岛平度冰瀑', '市南区媒体报道这里的冰瀑。')]:
            with self.subTest(title=title):
                self.assertFalse(article_matches_targets(Article('u', title, body, []), self.plan))
        self.assertTrue(article_matches_targets(Article('u', '青岛日出', '青岛市南区海岸的日出风光。', []), self.plan))
        self.assertTrue(article_matches_targets(Article('u', '市南海景', '海景风光。', []), self.plan))

    def test_no_district_city_only_and_named_target_behavior_unchanged(self):
        plan = dict(self.plan, districts=[])
        self.assertTrue(article_matches_targets(Article('u', '崂山云海', '云海翻涌。', []), plan))
        self.assertEqual(district_evidence('崂山云海', '', '', plan)['status'], 'not_requested')

    def test_mixed_district_query_has_video_words_and_model_keywords(self):
        site = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        html = '<form action="https://so.dzwww.com/df/" method="get" onsubmit="document.charset=&quot;utf-8&quot;;">'
        html += '<input type="hidden" name="site" value="qingdao"><input name="query"></form>'
        links = find_links(html, site['url'], site, self.plan, page_kind='home')
        queries = [parse_qs(urlsplit(c.url).query)['query'][0] for c in links if c.kind == 'search']
        self.assertTrue(any('视频' in q for q in queries))
        self.assertTrue(all('市南' in q for q in queries))
        self.assertIn('市南 视频', queries)
        self.assertFalse(any('瀑布' in q or '云海' in q for q in queries))

    def test_unrelated_video_never_downloaded_or_sent_to_model(self):
        site = {'id': 'fixture', 'name': '青岛来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        pages = {site['url']: '<a href="/neutral.htm">青岛海景风光</a>',
                 site['url'] + 'neutral.htm': '<h1>青岛海景风光</h1><div class="article-content">'
                   '<p>青岛崂山群峰间云海翻涌，海景秀丽。</p><video src="/clip.mp4"></video></div>'}
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kw: (url, pages[url])
        web.download.side_effect = AssertionError('must not download')
        model.complete.side_effect = AssertionError('must not call model')
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}):
            report = _collect_plan(self.plan, Budget(max_pages=8), model, web, lambda _: None,
                                   output_dir=Path(tmp))
        self.assertEqual(report['model_calls'], 0)
        self.assertTrue(any('区县' in f['reason'] for f in report['failures']))
        web.download.assert_not_called()
        model.complete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
