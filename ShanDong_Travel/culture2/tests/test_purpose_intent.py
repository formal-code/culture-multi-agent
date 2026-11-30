"""Offline checks for separating creation purpose from content themes."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from culture.extract import article_matches_targets, find_links
from culture.intent import finalize_intent
from culture.model import analyze_request, review_asset
from culture.types import Article, Media, Plan


class PurposeIntentTests(unittest.TestCase):
    def test_misclassified_purpose_is_removed_from_targets_and_themes(self):
        for raw in ('聊城东昌湖', '聊城东昌湖文旅宣传视频'):
            for key in ('targets', 'themes'):
                response = dict(city='聊城', districts=[], targets=['东昌湖'], themes=[], exclude_terms=[])
                response[key].append('文旅宣传')
                client = Mock()
                client.complete.return_value = json.dumps(response, ensure_ascii=False)
                plan = analyze_request(client, raw)
                self.assertEqual(plan['targets'], ['东昌湖'])
                self.assertEqual(plan['themes'], [])
                self.assertEqual(plan['theme_keywords'], [])
                self.assertEqual(plan['purpose'], '文旅宣传')
                self.assertEqual(finalize_intent(plan), plan)

    def test_place_only_sunset_is_discovered_without_tourism_keywords(self):
        plan = Plan('聊城东昌湖文旅宣传', targets=['东昌湖'], themes=['文旅宣传'])
        site = dict(id='fixture', name='离线网站', url='https://example.org/',
                    hosts=['example.org'], search_enabled=False)
        title = '东昌湖晚霞映碧波'
        links = find_links('<a href="/20261130/sunset.html">'+title+'</a>',
                           site['url'], site, plan, page_kind='home')
        self.assertEqual([row.title for row in links], [title])
        self.assertTrue(article_matches_targets(Article('u', title, '霞光映水。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '光岳楼晚霞', '古楼映霞。', []), plan))

    def test_explicit_content_theme_and_exclusions_remain(self):
        plan = finalize_intent(Plan('聊城非遗，用于文旅宣传，不要剪纸',
                   themes=['非遗', '文旅宣传'], exclude_terms=['剪纸']))
        self.assertEqual(plan['themes'], ['非遗'])
        self.assertIn('传统技艺', plan['theme_keywords'])
        self.assertTrue(article_matches_targets(Article('u', '手工艺', '传统技艺展演。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '湖上晚霞', '霞光映水。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '非遗剪纸', '传统技艺。', []), plan))

    def test_unqualified_place_and_media_queries_are_preserved(self):
        site = dict(id='fixture', name='离线网站', url='https://example.org/',
                    hosts=['example.org'], search_enabled=True)
        form = '<form method="get" action="/search.html"><input name="keyword"></form>'
        for media_type, expected in (('all', '视频'), ('image', '图片')):
            links = find_links(form, site['url'], site,
                Plan('聊城东昌府区文旅宣传', districts=['东昌府区'],
                     themes=['文旅宣传'], media_type=media_type), page_kind='search_entry')
            queries = [parse_qs(urlsplit(row.url).query)['keyword'][0] for row in links]
            self.assertIn('东昌府区', queries)
            self.assertIn('东昌府区 '+expected, queries)

    def test_both_review_types_receive_purpose_separately(self):
        for media_type in ('image', 'video'):
            for themes, expected in ((['文旅宣传'], []), (['文旅宣传', '自然风光'], ['自然风光'])):
                client = Mock()
                client.complete.return_value = json.dumps(dict(description='文章介绍东昌湖晚霞。',
                    decision='keep', reason='地点明确，适合宣传', requirement_status='match',
                    requirement_evidence='东昌湖晚霞', uncertainties=[], is_museum_display=False))
                result = review_asset(client, media_type, Path('unused'),
                    Article('u', '东昌湖晚霞', '落日映水。', []), Media('media', media_type, '东昌湖晚霞'),
                    dict(raw_request='聊城东昌湖自然风光文旅宣传', targets=['东昌湖'], themes=themes))
                context = json.loads(client.complete.call_args.args[1])
                self.assertEqual(context['plan']['themes'], expected)
                self.assertEqual(context['plan']['purpose'], '文旅宣传')
                self.assertIn('仅themes中的明确主题需要匹配', client.complete.call_args.args[0])
                self.assertEqual(result['decision'], 'keep')


if __name__ == '__main__':
    unittest.main()
