"""Offline regressions for resumed video discovery and scenery filtering."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.extract import article_matches_targets, find_links, pagination_branch
from culture.intent import finalize_intent
from culture.ranking import SiteQueue, article_score, worth_opening
from culture.types import Article, Budget, Candidate, Media


class SceneryEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'],
                     'search_keywords': ['崂山', '风光', '山景', '山峦', '山色']}

    def test_report_false_positives_are_not_scenery(self):
        cases = [
            ('崂山非遗民俗展演精彩纷呈', '以“非遗贺新春 山海谱新篇”为主题的展演。'),
            ('崂山区格间笑脸收集计划', '展现社会治理的“最美风景”。'),
            ('崂山悦动金家岭 逸趣山海间', '在风景如画的浮山森林公园举办城市定向赛，促进团队协作。'),
            ('共赴山海浪漫之约', '崂山区举行中秋主题活动，非遗展示，露营赏月，共赴山海之约。'),
            ('崂山风景名胜区', '门票价格和收费标准通知。'),
            ('崂山矿泉水', '泉水产品获得行业奖项。'),
            ('崂山心理服务', '工作人员叫王雪，介绍雪亮工程。'),
        ]
        for title, body in cases:
            with self.subTest(title=title):
                self.assertFalse(article_matches_targets(Article('u', title, body, []), self.plan))

    def test_real_scenes_and_concise_titles_survive(self):
        cases = [
            ('青岛崂山云海奇观', '云海翻涌，宛如仙境。'),
            ('崂山的秋瀑有多迷人', '秋瀑飞流直下。'),
            ('航拍青岛：雪后崂顶美如画', '雪后的青岛崂山群峰披雪。'),
            ('崂山的海', ''),
            ('青岛崂山山水风光', '山间风光秀丽。'),
            ('青岛崂山秋景', '层林尽染。'),
        ]
        for title, body in cases:
            with self.subTest(title=title):
                self.assertTrue(article_matches_targets(Article('u', title, body, []), self.plan))

    def test_event_with_independent_scene_caption_is_allowed(self):
        media = Media('u.jpg', 'image', '崂山山峰间云海翻涌。')
        article = Article('u', '崂山登山活动', '活动在森林公园举行。', [media])
        self.assertTrue(article_matches_targets(article, self.plan))

    def test_multiple_themes_keep_or_semantics(self):
        plan = dict(self.plan, themes=['风光', '非遗'])
        article = Article('u', '崂山非遗展演', '山海谱新篇，传承传统技艺。', [])
        self.assertTrue(article_matches_targets(article, plan))
        self.assertTrue(worth_opening(article.title, plan)[0])
        self.assertIn('剪纸', finalize_intent(plan)['theme_keywords'])

    def test_city_only_non_scenic_and_named_target_constraints(self):
        article = Article('u', '崂山民俗', '传统技艺展示。', [])
        self.assertTrue(article_matches_targets(article, {'city': '青岛'}))
        self.assertTrue(article_matches_targets(article, dict(self.plan, themes=['非遗'])))
        self.assertFalse(article_matches_targets(article, dict(self.plan, targets=['光岳楼'], themes=['非遗'])))

    def test_scenic_slogans_do_not_inflate_ranking(self):
        title = '青岛崂山心理服务展现最美风景'
        self.assertFalse(worth_opening(title, self.plan)[0])
        self.assertGreater(article_score('青岛崂山云海奇观', self.plan)[0], article_score(title, self.plan)[0])


class BoundedVideoPriorityTests(unittest.TestCase):
    def setUp(self):
        self.site = dict(next(s for s in config.QINGDAO_SITES if s['id'] == 'laoshan_scenic'), media_page_urls=[])
        self.column = self.site['entry_urls'][1]
        self.second = self.column.replace('.html', '-p-2.html')
        self.article = 'https://qdlaoshan.cn/Video-info-nid-123.html'
        self.plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'], 'media_type': 'video'}

    def test_configured_column_is_explicitly_video(self):
        self.assertEqual(self.site['entry_media_types'][self.column], 'video')

    def test_video_family_columns_inherit_priority_without_video_title(self):
        urls = ['https://qdlaoshan.cn/Video-index-s1-1-s2-2.html',
                'https://qdlaoshan.cn/Video-index-s1-1-s2-4.html']
        html = ''.join('<a href="' + url + '">' + title + '</a>'
                       for url, title in zip(urls, ['媒体看崂山', '崂山传奇']))
        html += '<a href="/Index-gouwu.html">购在崂山</a>'
        for media_type in ['video', 'all']:
            with self.subTest(media_type=media_type):
                links = find_links(html, self.column, self.site,
                                   dict(self.plan, media_type=media_type), page_kind='column')
                self.assertEqual({c.url for c in links if c.video_route}, set(urls))
        links = find_links(html, self.column, self.site, dict(self.plan, media_type='image'),
                           page_kind='column')
        self.assertFalse(any(c.video_route for c in links))

    def test_sibling_video_columns_are_reached_before_product_queue_consumes_budget(self):
        siblings = ['https://qdlaoshan.cn/Video-index-s1-1-s2-2.html',
                    'https://qdlaoshan.cn/Video-index-s1-1-s2-4.html']
        general = ''.join(f'<a href="/Jing-info-jid-{n}.html">崂山特产{n}</a>' for n in range(30))
        pages = {self.site['url']: general,
                 self.column: general + ''.join('<a href="' + u + '">崂山传奇</a>' for u in siblings)}
        site = dict(self.site, media_page_urls=[{'url': 'https://qdlaoshan.cn/Jing-season-s1-1.html',
                                               'title': '四季崂山春季图片'}])
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]})):
            web, model = Mock(), Mock()
            web.html.side_effect = lambda url, **kw: (url, pages.get(url, '<p>无内容</p>'))
            report = _collect_plan(self.plan, Budget(max_pages=12, max_calls=0), model, web,
                lambda _: None, output_dir=Path(tmp), discovery_only=True, max_pages_per_site=8)
            opened = [c.args[0] for c in web.html.call_args_list]
            self.assertTrue(set(siblings).issubset(opened))
            deferred = report['discovery']['deferred_by_site_limit'] + report['discovery']['pending_candidates']
            self.assertNotIn(site['media_page_urls'][0]['url'], opened + [c['url'] for c in deferred])
            web.download.assert_not_called()
            model.complete.assert_not_called()

    def test_real_root_level_pagination_keeps_column_branch(self):
        html = '<a href="' + self.second + '">2</a>'
        html += '<a href="/Video-index-s1-1-s2-2-p-2.html">2</a>'
        links = find_links(html, self.column, self.site, self.plan, page_kind='column')
        self.assertEqual([c.url for c in links], [self.second])
        self.assertEqual(links[0].kind, 'pagination')
        self.assertEqual(links[0].video_route, self.column)
        self.assertEqual(pagination_branch(self.column), pagination_branch(self.second))
        self.assertNotEqual(pagination_branch(self.column), pagination_branch(self.column.replace('s2-5', 's2-2')))

    def test_priority_does_not_spread_to_navigation_or_related_articles(self):
        html = '<nav><a href="/News-info-nid-1.html">崂山云海导航</a></nav>'
        html += '<div class="related"><a href="/News-info-nid-2.html">崂山风光推荐</a></div>'
        html += '<a href="' + self.article + '">崂山云海</a>'
        links = find_links(html, self.column, self.site, self.plan, page_kind='column')
        self.assertEqual([c.url for c in links if c.video_route], [self.article])
        links = find_links(html, self.article, self.site, self.plan, page_kind='article', video_route=self.column)
        self.assertFalse(any(c.video_route for c in links))

    def test_image_only_does_not_inherit_video_priority(self):
        html = '<a href="' + self.article + '">崂山云海</a>'
        links = find_links(html, self.column, self.site, dict(self.plan, media_type='image'),
                           page_kind='column', video_route=self.column)
        self.assertFalse(any(c.video_route for c in links))

    def test_queue_priority_is_bounded_and_rotation_is_preserved(self):
        q = SiteQueue(['a', 'b'], batch=5)
        for n in range(7):
            q.add(Candidate(f'https://a.example/v{n}', f'v{n}', 'a', score=1, video_route='v'))
        q.add(Candidate('https://a.example/ordinary', 'ordinary', 'a', score=200))
        q.add(Candidate('https://b.example/b', 'b', 'b', score=1))
        rows = [q.pop() for _ in range(6)]
        self.assertTrue(all(c.video_route for c in rows[:3]))
        self.assertEqual(rows[3].title, 'ordinary')
        self.assertEqual(rows[5].site_id, 'b')

    def test_duplicate_preserves_route_and_ordinary_queue_stays_score_based(self):
        q = SiteQueue(['a'])
        q.add(Candidate('https://a.example/x', 'seed', 'a', score=4, video_route='v'))
        q.add(Candidate('https://a.example/x', 'nav', 'a', score=200))
        self.assertEqual(q.pop().title, 'seed')
        q = SiteQueue(['a'])
        q.add(Candidate('https://a.example/x', 'low', 'a', score=4))
        q.add(Candidate('https://a.example/y', 'high', 'a', score=200))
        self.assertEqual(q.pop().title, 'high')

    def test_bounded_production_route_reaches_video_and_rotates_other_site(self):
        other = {'id': 'other', 'name': 'other', 'url': 'https://other.example/',
                 'hosts': ['other.example'], 'search_enabled': False}
        general = ''.join(f'<a href="/News-info-nid-{n}.html">崂山山水风光{n}</a>' for n in range(12))
        pages = {self.site['url']: general,
                 self.column: general + '<a href="' + self.second + '">下一页</a>',
                 self.second: '<a href="' + self.article + '">崂山云海</a>',
                 self.article: '<h1>崂山云海</h1><div class="m-txt"><p>青岛崂山云海翻涌。</p>'
                               '<video src="/fixture.mp4"></video></div>'}
        for media_type in ['video', 'all']:
            with (self.subTest(media_type=media_type), tempfile.TemporaryDirectory() as tmp,
                  patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [self.site, other]})):
                web, model = Mock(), Mock()
                web.html.side_effect = lambda url, **kw: (url, pages.get(url, '<p>无内容</p>'))
                web.download.side_effect = AssertionError('no downloads')
                model.complete.side_effect = AssertionError('no model')
                report = _collect_plan(dict(self.plan, media_type=media_type),
                    Budget(max_pages=30, max_calls=0), model, web, lambda _: None,
                    output_dir=Path(tmp), discovery_only=True, max_pages_per_site=8)
                opened = [c.args[0] for c in web.html.call_args_list]
                self.assertEqual(opened[:2], [self.site['url'], self.column])
                self.assertIn(self.second, opened)
                self.assertIn(self.article, opened)
                self.assertLessEqual(opened.index(other['url']), 5)
                self.assertEqual(report['discovery']['unique_video_addresses_matching_request'], 1)
                web.download.assert_not_called()
                model.complete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
