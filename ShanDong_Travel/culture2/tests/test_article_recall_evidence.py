"""Recall audited local stories without weakening venue or caption evidence."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

import config
from culture.extract import find_links, extract_article, article_matches_targets, city_evidence
from culture.location import district_evidence, district_landmarks
from culture.model import review_asset
from culture.ranking import worth_opening, article_score
from culture.types import Article, Media


class ArticleRecallEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'raw_request': '青岛市南区', 'city': '青岛', 'districts': ['市南区'],
                     'targets': [], 'themes': [], 'media_type': 'all'}

    def test_logged_badaguan_and_zhanqiao_headlines_enter_body_verification(self):
        for title in ['“含金量”100%！这，就是青岛的八大关！',
                      '回来了！“先头部队”已抵达栈桥，预计周末人又要爆满！']:
            with self.subTest(title=title):
                self.assertTrue(worth_opening(title, self.plan)[0])
                evidence = district_evidence(title, '', '', self.plan)
                self.assertEqual(evidence['status'], 'confirmed')
                self.assertTrue(evidence['mapping_source'])
        self.assertGreater(article_score('青岛八大关秋色', self.plan)[0],
                           article_score('市南以数智赋能文旅治理', self.plan)[0])

    def test_opening_venue_rejects_incidental_district_in_extended_reading(self):
        body = ('4月23日，首届青岛海岸书香节在青岛市崂山区市民文化中心正式启动。'
                '延伸阅读：市南区有声数字图书馆。')
        evidence = district_evidence('首届青岛海岸书香节启动', body, '', self.plan)
        self.assertEqual(evidence['status'], 'mismatch')
        self.assertEqual(evidence['evidence_type'], 'opening_venue')
        self.assertFalse(article_matches_targets(Article('u', '首届青岛海岸书香节启动', body, []), self.plan))

    def test_district_short_name_is_not_pingdu_south_village(self):
        evidence = district_evidence('青岛平度市南村镇：春日好时光', '', '', self.plan)
        self.assertEqual(evidence['status'], 'mismatch')

    def test_mapping_is_district_scoped_and_never_invents_user_targets(self):
        self.assertTrue(district_landmarks(self.plan))
        self.assertEqual(district_landmarks(dict(self.plan, districts=['市北区'])), [])
        self.assertEqual(self.plan['targets'], [])
        self.assertFalse(article_matches_targets(Article('u', '八大关', '八大关海岸景观。', []),
                                                dict(self.plan, themes=['美食'])))
        a = Article('u', '八大关海岸风光', '八大关的城市风光。', [])
        self.assertEqual(city_evidence(a, self.plan)['status'], 'confirmed')

    def test_itinerary_next_heading_is_not_caption(self):
        html = ('<h1>青岛市南区旅游攻略</h1><div class="article-content">'
                '<p>市南区八大关秋季街景介绍。</p><p><img src="/ginkgo.jpg"></p>'
                '<p align="center"><strong>小麦岛：环岛草坪上的橘子海日落</strong></p>'
                '<p>打卡点位：小麦岛公园 地址：崂山区麦岛路</p>'
                '<p><img src="/sea.jpg"></p><p align="center">海岸日落实景</p></div>')
        a = extract_article(html, 'https://example.org/202611/story.htm')
        self.assertEqual(a.media[0].caption, '')
        self.assertNotIn('小麦岛', a.media[0].nearby_context)
        self.assertEqual(a.media[1].caption, '海岸日落实景')

    def test_verified_landmark_queries_keep_request_and_total_search_limits(self):
        site = next(s for s in config.QINGDAO_SITES if s['id']=='dazhong')
        html = '<form action="https://so.dzwww.com/df/" method="get">'
        html += '<input name="query"><input type="hidden" name="site" value="qingdao"></form>'
        links = find_links(html, site['url'], site, self.plan, page_kind='home')
        queries = [c.search_query for c in links if c.kind=='search']
        self.assertTrue(any('银鱼巷' in q or '八大关' in q for q in queries))
        self.assertTrue(all('市南' in q for q in queries))
        self.assertLessEqual(len(queries),config.MAX_SEARCH_QUERIES)
        self.assertEqual(self.plan['targets'], [])

    def test_review_gets_mapping_evidence_without_overriding_model(self):
        client = Mock()
        client.complete.return_value = json.dumps({'decision':'review','description':'来源介绍八大关。',
            'reason':'fixture','requirement_status':'uncertain','uncertainties':[], 'is_museum_display':False})
        result = review_asset(client,'image',Path('unused'),
                              Article('u','八大关秋色','八大关街景风光。',[]), Media('x','image'), self.plan)
        sent=json.loads(client.complete.call_args.args[1])
        self.assertEqual(sent['article_district_evidence']['status'],'confirmed')
        self.assertEqual(result['decision'],'review')


if __name__ == '__main__':
    unittest.main()
