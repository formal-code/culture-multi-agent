"""Deferred videos keep review capacity after discovery, with no paid calls."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.extract import extract_article
from culture.ranking import scenic_review_priority
from culture.types import Article, Budget, Media, CollectionError
from culture.web import Response


class ReservedMediaDrainTests(unittest.TestCase):
    def run_fixture(self, fail_deferred=False):
        site = {'id': 'fixture', 'name': '青岛离线来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        pages, home = {}, []
        for n in range(8):
            title = '青岛市南区日出海景风光图集' + str(n)
            url = site['url'] + f'202611/gallery{n}.htm'
            home.append(f'<a href="{url}">{title}</a>')
            pages[url] = (f'<h1>{title}</h1><div class="article-content">'
                '<p>青岛市南区海岸日出风光。</p>'
                f'<img src="/image{n}.jpg" alt="市南海岸日出风光"></div>')
        for n in range(4):
            title = '青岛市南区海景风光' if n == 0 else f'青岛市南区海景健身展示{n}'
            url = site['url'] + f'202611/video{n}.htm'
            home.append(f'<a href="{url}">{title}</a>')
            pages[url] = (f'<h1>{title}</h1><div class="article-content">'
                f'<p>青岛市南区海岸日出风光。</p><video src="/video{n}.mp4"></video></div>')
        pages[site['url']] = ''.join(home)
        plan = {'raw_request': '青岛市南区', 'city': '青岛', 'districts': ['市南区'],
                'themes': [], 'targets': [], 'media_type': 'all'}
        budget = Budget(max_pages=30, max_calls=11, calls=1)
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kw: (url, pages[url])
        reviews = []
        def download(url, destination, kind, referer):
            if fail_deferred and kind == 'video' and not url.endswith('video0.mp4'):
                raise CollectionError('offline HTTP 404')
            Path(destination).write_bytes(b'offline fixture')
            return Response(url, b'', 'image/jpeg' if kind == 'image' else 'video/mp4', None)
        web.download.side_effect = download
        def complete(system, payload, *, image_path=None):
            budget.take('calls')
            reviews.append('image' if image_path else 'video')
            return json.dumps({'decision': 'keep', 'description': '来源介绍市南海岸风光。',
                'reason': 'fixture only', 'requirement_status': 'match',
                'requirement_evidence': '青岛市南区海岸日出风光。',
                'uncertainties': [], 'is_museum_display': False})
        model.complete.side_effect = complete
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), patch('culture.collector._check_media'):
            report = _collect_plan(plan, budget, model, web, lambda _: None, output_dir=Path(tmp))
            saved = json.loads((Path(tmp)/'collection_report.json').read_text(encoding='utf-8'))
            self.assertEqual(saved['candidate_inventory'], report['candidate_inventory'])
        return report, reviews

    def test_all_four_videos_reviewed_before_unused_reservation_transfers(self):
        report, reviews = self.run_fixture()
        self.assertEqual(reviews.count('video'), 4)
        self.assertEqual(reviews.count('image'), 6)
        self.assertEqual(report['model_calls'], 11)
        self.assertEqual(report['media_summary']['image']['pending_review'], 2)
        self.assertEqual(report['media_summary']['video']['pending_review'], 0)
        self.assertEqual(len(report['candidate_inventory']), 12)
        self.assertTrue(all(row['article_url'] in report['candidate_sources']
                            for row in report['candidate_inventory']))

    def test_failed_downloads_release_unused_reviews_without_retries(self):
        report, reviews = self.run_fixture(fail_deferred=True)
        self.assertEqual(reviews.count('video'), 1)
        self.assertEqual(reviews.count('image'), 8)
        rows = [r for r in report['candidate_inventory'] if r['media_type'] == 'video']
        self.assertEqual(sum(r['status'] == 'processing_failed' for r in rows), 3)
        self.assertEqual(report['media_summary']['video']['download_attempts'], 4)

    def test_adjacent_styled_caption_does_not_copy_ordinary_paragraph(self):
        html = ('<h1>市南风光</h1><div class="article-content"><p>青岛市南区海景介绍。</p>'
                '<p><img src="/scene.jpg" alt="image.png"></p><p align="center">市南海岸日出风光</p>'
                '<p><img src="/other.jpg"></p><p>这是正文背景，不是图注。</p></div>')
        a = extract_article(html, 'https://example.org/202611/story.htm')
        self.assertEqual(a.media[0].caption, '市南海岸日出风光')
        self.assertEqual(a.media[1].caption, '')

    def test_tourism_event_labels_do_not_outscore_real_scene_caption(self):
        plan = {'city': '青岛', 'themes': []}
        event = Article('u', '非遗文旅活动举办', '城市活动介绍。', [])
        group = Media('g.jpg', 'image', '非遗活动合影')
        scene = Media('s.jpg', 'image', '市南海岸日出风光')
        self.assertLess(scenic_review_priority(group, event, plan), 0)
        self.assertGreater(scenic_review_priority(scene, event, plan),
                           scenic_review_priority(group, event, plan))


if __name__ == '__main__':
    unittest.main()
