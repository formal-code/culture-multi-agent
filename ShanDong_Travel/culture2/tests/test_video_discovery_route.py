"""Column -> real pagination -> article -> explicit video URL, entirely offline."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.extract import (article_matches_targets, extract_article, find_links,
                             is_article_url, pagination_branch)
from culture.ranking import worth_opening
from culture.types import Budget, BudgetExceeded


class VideoDiscoveryRouteTests(unittest.TestCase):
    def setUp(self):
        self.site = dict(next(s for s in config.sites_for_city('青岛')
                              if s['id'] == 'qingdaonews'), search_enabled=False)
        self.column = self.site['entry_urls'][0]
        self.second = self.column.replace('.htm', '_2.htm')
        self.article = 'https://news.qingdaonews.com/zonghe/2023-12/22/content_23523272.htm'
        self.plan = {'raw_request': '青岛崂山风光视频', 'city': '青岛',
                     'targets': ['崂山'], 'themes': ['风光'], 'districts': [],
                     'exclude_terms': [], 'media_type': 'video'}

    def test_numbered_nodes_are_columns_and_separate_branches(self):
        for url in (self.column, self.second,
                    'https://news.qingdaonews.com/zonghe/node_93374.htm'):
            self.assertFalse(is_article_url(url))
        self.assertTrue(is_article_url(self.article))
        self.assertEqual(pagination_branch(self.column), pagination_branch(self.second))
        self.assertNotEqual(pagination_branch(self.column),
                            pagination_branch(self.column.replace('146133', '999999')))

    def test_only_real_same_column_pagination_is_followed(self):
        html = '<center><span>1</span><a href="node_146133_2.htm">2</a>'
        html += '<a href="node_999999_2.htm">2</a></center>'
        links = find_links(html, self.column, self.site, self.plan, page_kind='column')
        self.assertEqual([(c.kind, c.url) for c in links], [('pagination', self.second)])

    def test_local_scenic_headline_can_reach_body_target_verification(self):
        title = '航拍青岛：雪后崂顶美如画'
        self.assertTrue(worth_opening(title, self.plan)[0])
        self.assertFalse(worth_opening('青岛山景项目工作会议', self.plan)[0])
        html = f'<title>{title}</title><div id="endText">'
        html += '<p>雪后的青岛崂山呈现出群峰披雪的景色。</p>'
        html += '<video src="https://v.qingdaonews.com/media/fixture.mp4"></video></div>'
        article = extract_article(html, self.article)
        self.assertTrue(article_matches_targets(article, self.plan))
        article.text = '青岛其他山峰的雪景。'
        self.assertFalse(article_matches_targets(article, self.plan))

    def test_video_column_and_pagination_reach_media_before_any_download_or_model(self):
        # An explicit address below is a synthetic offline fixture, not a
        # claim that this is the site's current video address or column content.
        pages = {
            self.site['url']: '<a href="/content/2026-11/17/content_123.htm">崂山风景资讯</a>',
            self.column: '<center><a href="node_146133_2.htm">2</a></center>',
            self.second: f'<a href="{self.article}">航拍青岛：雪后崂顶美如画</a>',
            self.article: '<title>航拍青岛：雪后崂顶美如画</title><div id="endText">'
                          '<p>雪后的青岛崂山呈现出群峰披雪的景色。</p>'
                          '<video src="https://v.qingdaonews.com/media/fixture.mp4"></video></div>',
        }
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages.get(url, '<h1>无媒体</h1>'))
        # Stop at the download boundary; no media data is written or fetched.
        web.download.side_effect = BudgetExceeded('offline stop before downloading')
        model.complete.side_effect = AssertionError('must not call model')
        budget = Budget(max_pages=12, max_calls=0, max_download_bytes=0)
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [self.site]}), \
                patch.object(config, 'output_dir_for_city', return_value=Path(temp) / 'isolated'):
            report = _collect_plan(self.plan, budget, model, web, lambda _: None)
        opened = [call.args[0] for call in web.html.call_args_list]
        self.assertEqual(opened[:2], [self.site['url'], self.column])
        self.assertIn(self.second, opened)
        self.assertIn(self.article, opened)
        self.assertEqual(report['funnel_counts']['overall']['media_found'], 1)
        self.assertEqual(report['model_calls'], 0)
        self.assertEqual(report['download_bytes'], 0)
        self.assertEqual(report['approved_counts']['video'], 0)
        model.complete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
