"""Discovery vocabulary may open leads but never proves target relevance."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import config
from culture.collector import _collect_plan
from culture.extract import article_matches_targets, find_links
from culture.ranking import article_score, worth_opening
from culture.types import Article, Budget, Plan

SITE = dict(id='fixture', name='离线官网', url='https://example.org/',
            hosts=['example.org'], search_enabled=False)


class DiscoveryHintTests(unittest.TestCase):
    def test_optional_hints_open_city_lead_but_do_not_prove_target(self):
        plan = Plan('聊城东昌湖', targets=['东昌湖'])
        title = '聊城古城文化影像'
        self.assertTrue(worth_opening(title, plan)[0])
        self.assertGreater(article_score('东昌湖晚霞映碧波', plan)[0], article_score(title, plan)[0])
        self.assertFalse(article_matches_targets(Article('u', title, '其他古街介绍。', []), plan))
        self.assertTrue(article_matches_targets(Article('u', title, '包括东昌湖日落。', []), plan))
        self.assertTrue(article_matches_targets(Article('u', '东昌湖晚霞映碧波', '霞光映水。', []), plan))

    def test_noise_and_exclusions_still_filter_discovery(self):
        plan = Plan('聊城东昌湖，不要施工', targets=['东昌湖'], exclude_terms=['施工'])
        self.assertFalse(worth_opening('聊城文化会议工作部署', plan)[0])
        self.assertFalse(worth_opening('东昌湖景区施工', plan)[0])

    def test_explicit_theme_still_filters_article_content(self):
        plan = Plan('聊城非遗', themes=['非遗'])
        self.assertFalse(article_matches_targets(Article('u', '聊城风光', '湖上晚霞。', []), plan))
        self.assertTrue(article_matches_targets(Article('u', '聊城传统技艺', '手艺人展演。', []), plan))

    def test_named_target_gets_real_form_queries_for_media(self):
        html = '<form method="get" action="/search.html"><input name="keyword"></form>'
        for media_type, expected, absent in (('all', '视频', '图片'), ('image', '图片', '视频')):
            links = find_links(html, SITE['url'], dict(SITE, search_enabled=True),
                Plan('聊城东昌湖', targets=['东昌湖'], media_type=media_type), page_kind='search_entry')
            queries = [parse_qs(urlsplit(row.url).query)['keyword'][0] for row in links]
            self.assertIn('东昌湖', queries)
            self.assertIn('聊城 东昌湖', queries)
            self.assertIn('东昌湖 '+expected, queries)
            self.assertNotIn('东昌湖 '+absent, queries)
            self.assertLessEqual(len(queries), config.MAX_SEARCH_QUERIES)

    def test_matched_article_without_media_and_exhausted_queue_are_reported(self):
        url = SITE['url']+'20261130/lake.html'
        pages = {SITE['url']: '<a href="/20261130/lake.html">东昌湖晚霞</a>',
                 url: '<h1>东昌湖晚霞</h1><article><p>'+
                      '东昌湖霞光映水，游船缓行。游客在湖畔步行，岸边的树木倒映水中。'+
                      '傍晚的湖面泛起微光，远处的游船慢慢驶向码头，游客沿湖欣赏落日。'+
                      '</p></article>'}
        web, model, messages = Mock(), Mock(), []
        web.html.side_effect = lambda address, **kwargs: (address, pages[address])
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(config, 'OFFICIAL_SITES', [SITE]), \
                patch.object(config, 'OUTPUT_DIR', Path(temporary)/'delivery'):
            report = _collect_plan(dict(raw_request='聊城东昌湖', city='聊城', targets=['东昌湖'],
                themes=[], media_type='all'), Budget(max_pages=10), model, web, messages.append)
        self.assertEqual(report['pages_read'], 2)
        self.assertEqual(report['candidates_attempted'], 0)
        self.assertEqual(report['visited_pages'][1]['extracted_media'], dict(image=0, video=0))
        self.assertTrue(any('当前待浏览队列已耗尽' in message for message in messages))
        self.assertTrue(any('需求匹配，但未提取到' in message for message in messages))
        web.download.assert_not_called()
        model.complete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
