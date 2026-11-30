"""Tourism is the application purpose, not a required user search word."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import config
from culture.extract import article_matches_targets, find_links
from culture.intent import finalize_intent
from culture.model import analyze_request, review_asset
from culture.ranking import scenic_review_priority, scenic_commercial_reason
from culture.types import Article, Media


class DefaultTourismPolicyTests(unittest.TestCase):
    def setUp(self):
        self.plan = finalize_intent({'raw_request': '青岛市南区', 'city': '青岛',
            'districts': ['市南区'], 'targets': [], 'themes': [], 'media_type': 'all'})

    def test_parse_city_district_or_landmark_does_not_require_scenery(self):
        for raw, city, districts, targets in [
                ('青岛', '青岛', [], []),
                ('青岛市南区', '青岛', ['市南区'], []),
                ('聊城光岳楼', '聊城', [], ['光岳楼'])]:
            with self.subTest(raw=raw):
                model = Mock()
                model.complete.return_value = json.dumps({'city': city, 'districts': districts,
                    'targets': targets, 'themes': [], 'search_keywords': []})
                plan = analyze_request(model, raw)
                self.assertEqual(plan['themes'], [])
                self.assertEqual(plan['media_type'], 'all')
                self.assertEqual(plan['content_policy']['purpose'], 'tourism_promotion')
                self.assertEqual(plan['content_policy']['scope'], 'default_tourism')
                self.assertEqual(finalize_intent(plan)['content_policy'], plan['content_policy'])

    def test_default_accepts_broad_tourism_topics_but_not_ordinary_news(self):
        for title, text in [('市南老城', '青岛市南区街巷风貌和古建。'),
                            ('市南非遗', '青岛市南区剪纸传统技艺。'),
                            ('市南美食', '青岛市南区地方小吃与老字号美食。'),
                            ('市南民俗', '青岛市南区民俗节庆龙舟表演。')]:
            with self.subTest(title=title):
                self.assertTrue(article_matches_targets(Article('u', title, text, []), self.plan))
        for title, text in [('市南工作会议', '青岛市南区工作会议，地点在古建旁。'),
                            ('市南招聘公告', '青岛市南区旅游企业招聘。'),
                            ('市南交通新闻', '青岛市南区道路交通管理。')]:
            with self.subTest(title=title):
                self.assertFalse(article_matches_targets(Article('u', title, text, []), self.plan))

    def test_explicit_theme_still_narrows_default_scope_and_location(self):
        plan = dict(self.plan, themes=['美食'])
        self.assertFalse(article_matches_targets(Article('u', '市南老城', '市南区街巷风光。', []), plan))
        self.assertTrue(article_matches_targets(Article('u', '市南小吃', '市南区特色小吃。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '市北小吃', '市北区特色小吃。', []), plan))

    def test_default_search_and_priority_include_food_without_scenery_word(self):
        site = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        html = '<form action="https://so.dzwww.com/df/" method="get">'
        html += '<input name="query"><input type="hidden" name="site" value="qingdao"></form>'
        searches = find_links(html, site['url'], site, self.plan, page_kind='home')
        self.assertTrue(any('视频' in s.search_query for s in searches))
        self.assertTrue(all('市南' in s.search_query for s in searches))
        media = Media('food.jpg', 'image', '市南老字号地方美食')
        food = Article('u', '市南地方美食', '地方美食。', [])
        event = Article('u', '市南启动仪式', '本地活动。', [])
        self.assertGreater(scenic_review_priority(media, food, self.plan),
                           scenic_review_priority(Media('group.jpg', 'image', '合影'), event, self.plan))
        self.assertTrue(scenic_commercial_reason('市南楼盘置业广告', self.plan))

    def test_both_review_types_receive_default_policy_without_changing_rejection(self):
        article = Article('u', '青岛市南区古建街景', '市南区古建街景。', [])
        for kind in ['image', 'video']:
            with self.subTest(kind=kind):
                model = Mock()
                model.complete.return_value = json.dumps({'decision': 'reject',
                    'description': '来源介绍古建街景。', 'reason': 'fixture rejection',
                    'requirement_status': 'mismatch', 'requirement_evidence': '市南区古建街景。',
                    'uncertainties': [], 'is_museum_display': False})
                result = review_asset(model, kind, Path('unused'), article, Media('u', kind), self.plan)
                prompt, payload = model.complete.call_args.args
                data = json.loads(payload)
                self.assertEqual(data['content_policy']['purpose'], 'tourism_promotion')
                self.assertEqual(data['content_policy']['scope'], 'default_tourism')
                self.assertEqual(data['plan']['themes'], [])
                self.assertIn('默认', prompt)
                self.assertEqual(result['decision'], 'reject')


if __name__ == '__main__':
    unittest.main()
