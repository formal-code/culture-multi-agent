"""Free regressions for paid-review ordering, commercial filtering and Ctrl+C."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.extract import article_matches_targets, find_links
from culture.ranking import worth_opening
from culture.types import Article, Budget
from culture.web import Response


class MixedEfficiencyTests(unittest.TestCase):
    def fixture(self, *, interrupt=False, page_limit=10):
        site = {'id': 'fixture', 'name': '青岛离线来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        pages = {site['url']: '<a href="/gallery.html">青岛崂山云海风光图集</a>'
                             '<a href="/video.html">青岛崂山云海视频</a>',
                 site['url'] + 'gallery.html': '<h1>青岛崂山云海风光图集</h1><div class="article-content">'
                    '<p>青岛崂山的云海自然风光。</p>' + ''.join(f'<img src="/{n}.jpg" alt="崂山云海">' for n in range(6)) + '</div>',
                 site['url'] + 'video.html': '<h1>青岛崂山云海视频</h1><div class="article-content">'
                    '<p>青岛崂山的云海自然风光。</p><video src="/clip.mp4"></video></div>'}
        plan = {'raw_request': '青岛崂山自然风光的图片和视频',
                'city': '青岛', 'targets': ['崂山'], 'themes': ['自然风光'], 'media_type': 'all'}
        budget = Budget(max_pages=page_limit, max_calls=10, calls=1, max_candidates=20)
        model, web = Mock(), Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        reviews = []
        def download(url, destination, kind, referer):
            Path(destination).write_bytes(b'offline mock')
            return Response(url, b'', 'image/jpeg' if kind == 'image' else 'video/mp4', None)
        web.download.side_effect = download
        def complete(system, content, *, image_path=None):
            budget.take('calls')
            reviews.append('image' if image_path else 'video')
            if interrupt and len(reviews) == 2:
                raise KeyboardInterrupt()
            return json.dumps({'description': '崂山云海。', 'decision': 'keep', 'reason': 'fixture',
                'requirement_status': 'match', 'requirement_evidence': '青岛崂山的云海自然风光。',
                'uncertainties': [], 'is_museum_display': False})
        model.complete.side_effect = complete
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), patch('culture.collector._check_media'):
            out = Path(tmp) / 'isolated'
            report = _collect_plan(plan, budget, model, web, lambda _: None, output_dir=out)
            saved = json.loads((out / 'collection_report.json').read_text(encoding='utf-8'))
            assets = list((out / 'assets').glob('*'))
            self.assertEqual(len(assets), report['approved_counts']['total'])
            self.assertEqual(saved['model_calls'], budget.calls)
        return report, reviews

    def test_later_video_review_precedes_remainder_of_large_gallery(self):
        report, reviews = self.fixture()
        self.assertEqual(reviews[:3], ['image', 'image', 'video'])
        self.assertEqual(reviews.count('image'), 6)
        self.assertEqual(report['approved_counts'], {'total': 7, 'image': 6, 'video': 1})
        self.assertEqual(report['processing_schedule']['image_candidates_deferred_remaining'], 0)

    def test_deferred_images_are_not_dropped_when_page_budget_finishes(self):
        report, reviews = self.fixture(page_limit=3)
        self.assertEqual(report['status'], '预算停止')
        self.assertEqual(reviews.count('image'), 6)
        self.assertEqual(reviews.count('video'), 1)

    def test_keyboard_interrupt_saves_completed_assets_and_counts(self):
        report, reviews = self.fixture(interrupt=True)
        self.assertEqual(report['status'], '用户停止')
        self.assertEqual(report['approved_counts']['image'], 1)
        self.assertEqual(report['review_allocation']['calls']['image'], 2)
        self.assertIn('已保存', report['reason'])

    def test_explicit_property_promotions_rejected_before_review(self):
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['自然风光']}
        for title, body in [
            ('千万级置业崂山前海，绕不开的必选项', '崂山云海海景。'),
            ('崂山张村河片区再迎低密宅地 起拍总价10.26亿元', '周边山景。'),
            ('崂山前海一线实景兑现，让山海生活无需等待', '某地产推出住宅楼盘，海景风光。')]:
            with self.subTest(title=title):
                self.assertFalse(article_matches_targets(Article('u', title, body, []), plan))
        self.assertFalse(worth_opening('千万级置业崂山前海，绕不开的必选项', plan)[0])
        self.assertTrue(article_matches_targets(Article('u', '崂山云海', '崂山群峰间云海翻涌。', []), plan))
        property_plan = dict(plan, themes=['住宅'])
        self.assertTrue(worth_opening('崂山住宅楼盘信息', property_plan)[0])

    def test_mixed_request_uses_video_specific_publisher_search(self):
        site = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        html = '<form action="https://so.dzwww.com/df/" method="get" onsubmit="document.charset=&quot;utf-8&quot;;">'
        html += '<input type="hidden" name="site" value="qingdao"><input name="query"></form>'
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['自然风光'], 'media_type': 'all'}
        links = find_links(html, site['url'], site, plan, page_kind='home')
        self.assertTrue(any(c.kind == 'search' and '视频' in c.search_query for c in links))


if __name__ == '__main__':
    unittest.main()
