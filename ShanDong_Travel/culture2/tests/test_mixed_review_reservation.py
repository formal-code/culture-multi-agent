"""Review opportunities survive early galleries without real network or fees."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.extract import find_links
from culture.types import Budget, CollectionError
from culture.web import Response


class MixedReviewReservationTests(unittest.TestCase):
    def run_collection(self, *, has_video=True, video_decision='keep', failed_video=False,
                       max_calls=5, max_pages=20, media_type='all'):
        site = {'id': 'fixture', 'name': '青岛离线来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        pages = {}
        links = []
        for n in range(5):
            url = site['url'] + str(n) + '.html'
            links.append(f'<a href="{url}">青岛市南区海景风光图集{n}</a>')
            pages[url] = ('<h1>青岛市南区海景风光图集</h1><div class="article-content">'
                          '<p>青岛市南区海岸日出风光。</p>'
                          f'<img src="/scene{n}.jpg" alt="市南海景"></div>')
        if has_video:
            url = site['url'] + 'last.html'
            # No video title shortcut: the actual player is found after galleries.
            links.append(f'<a href="{url}">青岛市南区海景风光</a>')
            pages[url] = ('<h1>青岛市南区海景风光</h1><div class="article-content">'
                          '<p>青岛市南区海岸日出风光。</p><video src="/late.mp4"></video></div>')
        pages[site['url']] = ''.join(links)
        budget = Budget(max_pages=max_pages, max_calls=max_calls, calls=1)
        model, web = Mock(), Mock()
        opened, downloads, reviews = [], [], []
        def html(url, **kwargs):
            opened.append(url)
            return url, pages[url]
        web.html.side_effect = html
        def download(url, destination, kind, referer):
            downloads.append(kind)
            if kind == 'video' and failed_video:
                raise CollectionError('fixture HTTP 404')
            Path(destination).write_bytes(b'offline fixture')
            return Response(url, b'', 'image/jpeg' if kind == 'image' else 'video/mp4', None)
        web.download.side_effect = download
        def complete(system, content, *, image_path=None):
            budget.take('calls')
            kind = 'image' if image_path else 'video'
            reviews.append(kind)
            return json.dumps({'description': '市南海岸日出风光。',
                'decision': video_decision if kind == 'video' else 'keep',
                'reason': 'fixture', 'requirement_status': 'match',
                'requirement_evidence': '青岛市南区海岸日出风光。',
                'uncertainties': [], 'is_museum_display': False})
        model.complete.side_effect = complete
        plan = {'raw_request': '青岛市南区的风景', 'city': '青岛', 'districts': ['市南区'],
                'themes': ['风景'], 'media_type': media_type}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), patch('culture.collector._check_media'):
            out = Path(tmp) / 'isolated'
            report = _collect_plan(plan, budget, model, web, lambda _: None, output_dir=out)
            saved = json.loads((out / 'collection_report.json').read_text(encoding='utf-8'))
            self.assertEqual(saved['model_calls'], len(reviews) + 1)
            self.assertLessEqual(saved['model_calls'], max_calls)
            self.assertEqual(saved['media_summary'], report['media_summary'])
        return report, opened, downloads, reviews

    def test_five_galleries_cannot_exhaust_calls_before_later_video(self):
        report, opened, _, reviews = self.run_collection()
        self.assertIn('video', reviews)
        self.assertEqual(reviews[:3], ['image', 'image', 'video'])
        self.assertEqual(report['approved_counts']['video'], 1)
        self.assertEqual(report['media_summary']['video']['unique_addresses_found'], 1)
        self.assertEqual(len(opened), 7)

    def test_absent_video_releases_unused_calls_after_discovery(self):
        report, opened, _, reviews = self.run_collection(has_video=False)
        self.assertEqual(reviews, ['image'] * 4)
        self.assertEqual(len(opened), 6)
        self.assertTrue(report['review_allocation']['reservation_released'])
        self.assertIn('未提取', report['media_summary']['video']['zero_result_reason'])

    def test_page_cap_releases_reservation_without_exceeding_cap(self):
        report, opened, _, reviews = self.run_collection(has_video=False, max_pages=5)
        self.assertEqual(len(opened), 5)
        self.assertEqual(len(reviews), 4)
        self.assertEqual(report['status'], '预算停止')

    def test_rejected_video_does_not_become_approved(self):
        report, _, _, reviews = self.run_collection(video_decision='reject')
        self.assertIn('video', reviews)
        self.assertEqual(report['approved_counts']['video'], 0)
        self.assertIn('均未通过', report['media_summary']['video']['zero_result_reason'])

    def test_video_download_failure_does_not_consume_review_calls(self):
        report, _, downloads, reviews = self.run_collection(failed_video=True)
        self.assertIn('video', downloads)
        self.assertNotIn('video', reviews)
        self.assertEqual(report['review_allocation']['calls']['image'], 4)
        self.assertIn('未成功下载', report['media_summary']['video']['zero_result_reason'])

    def test_smallest_mixed_budget_reserves_last_call_for_video(self):
        report, _, _, reviews = self.run_collection(max_calls=2)
        self.assertEqual(reviews, ['video'])
        self.assertEqual(report['model_calls'], 2)

    def test_image_only_demand_retains_its_full_review_budget(self):
        report, _, _, reviews = self.run_collection(media_type='image')
        self.assertEqual(reviews, ['image'] * 4)
        self.assertEqual(report['review_allocation']['discovery_reservation'], {})

    def test_video_queries_cover_city_only_and_generic_get_forms(self):
        dazhong = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        generic = {'id': 'fixture', 'name': '聊城来源', 'url': 'https://example.org/',
                   'hosts': ['example.org'], 'search_enabled': True}
        forms = [(dazhong, '<form action="https://so.dzwww.com/df/" method="get">'
                   '<input type="hidden" name="site" value="qingdao"><input name="query"></form>',
                   {'city': '青岛', 'media_type': 'all'}),
                 (generic, '<form action="/search" method="get"><input name="q"></form>',
                   {'city': '聊城', 'districts': ['东昌府区'], 'themes': ['风景'], 'media_type': 'all'})]
        for site, html, plan in forms:
            with self.subTest(city=plan['city']):
                queries = [c.search_query for c in find_links(html, site['url'], site, plan,
                           page_kind='home') if c.kind == 'search']
                self.assertTrue(any('视频' in q for q in queries))
                self.assertTrue(any('视频' not in q for q in queries))


if __name__ == '__main__':
    unittest.main()
