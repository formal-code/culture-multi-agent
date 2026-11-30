"""Purpose never becomes a literal subject gate; offline regression cases."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from culture.extract import article_matches_targets, find_links
from culture.intent import finalize_intent
from culture.model import analyze_request, review_asset
from culture.ranking import worth_opening
from culture.types import Article, Media, Plan


class PurposeIntentTests(unittest.TestCase):
    def test_model_putting_purpose_in_subject_is_repaired(self):
        for raw in ('聊城东昌湖', '聊城东昌湖文旅宣传视频'):
            for key in ('targets', 'themes'):
                with self.subTest(raw=raw, key=key):
                    response = dict(city='聊城', districts=[], targets=['东昌湖'],
                                    themes=[], exclude_terms=[])
                    response[key].append('文旅宣传')
                    client = Mock()
                    client.complete.return_value = json.dumps(response, ensure_ascii=False)
                    plan = analyze_request(client, raw)
                    self.assertEqual(plan['targets'], ['东昌湖'])
                    self.assertEqual(plan['themes'], [])
                    self.assertEqual(plan['theme_keywords'], [])
                    self.assertEqual(plan['purpose'], '文旅宣传')
                    self.assertIn('文旅', plan['discovery_keywords'])
                    self.assertEqual(finalize_intent(plan), plan)

    def test_unthemed_evening_scene_is_discovered_and_passes_article_gate(self):
        plan = Plan('聊城东昌湖文旅宣传', city='聊城', targets=['东昌湖'], themes=['文旅宣传'])
        site = dict(id='fixture', name='离线网站', url='https://example.org/',
                    hosts=['example.org'], search_enabled=False)
        title = '东昌湖晚霞映碧波'
        links = find_links('<a href="/20261130/evening.html">'+title+'</a>',
                           site['url'], site, plan, page_kind='home')
        self.assertEqual([row.title for row in links], [title])
        self.assertTrue(article_matches_targets(Article('u', title, '霞光映水，游船缓行。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '光岳楼晚霞', '古楼映霞。', []), plan))

    def test_generic_purpose_no_longer_filters_district_sunset_by_topic_words(self):
        plan = Plan('青岛市南区文旅宣传', city='青岛', districts=['市南区'], themes=['文旅宣传'])
        self.assertTrue(article_matches_targets(Article('u', '市南区晚霞', '霞光映水。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '即墨区晚霞', '霞光映水。', []), plan))

    def test_explicit_theme_and_exclusions_remain_content_constraints(self):
        plan = finalize_intent(Plan('青岛市南区非遗，用于文旅宣传，不要剪纸', city='青岛',
                     districts=['市南区'], themes=['非遗', '文旅宣传'], exclude_terms=['剪纸']))
        self.assertEqual(plan['themes'], ['非遗'])
        self.assertIn('传统技艺', plan['theme_keywords'])
        self.assertTrue(article_matches_targets(Article('u', '市南区手工艺', '传统技艺展演。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '市南区晚霞', '霞光映水。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '市南区非遗剪纸', '传统技艺。', []), plan))
        self.assertFalse(worth_opening('东昌湖视频会议',
                         Plan('聊城东昌湖文旅宣传', targets=['东昌湖'], themes=['文旅宣传']))[0])

    def test_search_keeps_unqualified_location_and_media_queries(self):
        site = dict(id='fixture', name='离线网站', url='https://example.org/',
                    hosts=['example.org'], search_enabled=True)
        form = '<form method="get" action="/search.html"><input name="keyword"></form>'
        links = find_links(form, site['url'], site,
            Plan('青岛市南区文旅宣传', city='青岛', districts=['市南区'], themes=['文旅宣传']),
            page_kind='search_entry')
        queries = [parse_qs(urlsplit(row.url).query)['keyword'][0] for row in links]
        self.assertIn('市南区', queries)
        self.assertIn('市南区 视频', queries)
        self.assertIn('市南区 航拍', queries)

    def test_review_receives_purpose_separately_and_retains_explicit_theme(self):
        for themes, expected in ((['文旅宣传'], []), (['文旅宣传', '自然风光'], ['自然风光'])):
            with self.subTest(themes=themes):
                client = Mock()
                client.complete.return_value = json.dumps(dict(description='文章介绍东昌湖晚霞。',
                    decision='keep', reason='地点明确，适合宣传', requirement_status='match',
                    requirement_evidence='东昌湖晚霞', uncertainties=[]))
                result = review_asset(client, 'video', Path('unused.mp4'),
                    Article('u', '东昌湖晚霞', '落日映水，船行湖上。', []),
                    Media('u.mp4', 'video', '东昌湖晚霞'),
                    dict(raw_request='聊城东昌湖自然风光文旅宣传', city='聊城', targets=['东昌湖'], themes=themes))
                context = json.loads(client.complete.call_args.args[1])
                self.assertEqual(context['plan']['themes'], expected)
                self.assertEqual(context['plan']['purpose'], '文旅宣传')
                self.assertTrue(result['visuals_unverified'])
                self.assertIn('仅themes中的明确主题需要匹配', client.complete.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
