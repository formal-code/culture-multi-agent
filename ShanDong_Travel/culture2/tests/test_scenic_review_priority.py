"""Use limited review calls for source-backed scenery before event publicity."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from culture.collector import _collect_plan
from culture.ranking import scenic_review_priority
from culture.types import Article, Budget, Media
from culture.web import Response


class ScenicReviewPriorityTests(unittest.TestCase):
    def test_source_caption_can_promote_scenery_inside_event_article(self):
        plan = {'city': '青岛', 'themes': ['风景']}
        article = Article('u', '市南时装周开幕', '背景是海景。', [])
        poster = Media('poster.jpg', 'image', '活动宣传海报')
        scenic = Media('coast.jpg', 'image', '市南海岸日出风光')
        self.assertLess(scenic_review_priority(poster, article, plan), 0)
        self.assertGreater(scenic_review_priority(scenic, article, plan), 0)
        self.assertEqual(scenic_review_priority(poster, article, dict(plan, themes=['时装周'])), 0)

    def run_collection(self, decision='keep', themes=None):
        site = {'id': 'fixture', 'name': '青岛离线来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        plan = {'city': '青岛', 'districts': ['市南区'], 'themes': ['风景'],
                'media_type': 'all', 'raw_request': '青岛市南区的风景'}
        if themes is not None:
            plan['themes'] = themes
            plan['raw_request'] = '青岛市南区'
        pages = {site['url']: '<a href="/event.htm">市南海景启动仪式</a>'
                             '<a href="/gallery.htm">市南风景图集</a>',
                 site['url'] + 'event.htm': '<h1>市南海景启动仪式</h1><div class="article-content">'
                    '<p>青岛市南区海岸日出风光。</p>'
                    '<img src="/event.jpg" alt="启动仪式合影"></div>',
                 site['url'] + 'gallery.htm': '<h1>市南风景图集</h1><div class="article-content">'
                    '<p>青岛市南区海岸日出风光。</p>'
                    '<img src="/poster.jpg" alt="活动宣传海报">'
                    '<img src="/group.jpg" alt="启动仪式合影">'
                    '<img src="/coast.jpg" alt="市南海岸日出风光"></div>'}
        budget = Budget(max_pages=10, max_calls=3, calls=1)
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        downloads = []
        def download(url, destination, kind, referer):
            downloads.append(url)
            Path(destination).write_bytes(b'offline mock')
            return Response(url, b'', 'image/jpeg', None)
        web.download.side_effect = download
        def complete(system, content, **kwargs):
            budget.take('calls')
            return json.dumps({'decision': decision, 'description': '海岸日出风光。',
                'reason': 'fixture', 'requirement_status': 'match',
                'requirement_evidence': '青岛市南区海岸日出风光。',
                'uncertainties': [], 'is_museum_display': False})
        model.complete.side_effect = complete
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), patch('culture.collector._check_media'):
            report = _collect_plan(plan, budget, model, web, lambda _: None, output_dir=Path(tmp))
        return report, downloads

    def test_gallery_remainder_can_precede_early_low_quality_candidates(self):
        report, downloads = self.run_collection()
        self.assertTrue(downloads[0].endswith('/coast.jpg'))
        self.assertLessEqual(report['model_calls'], 3)

    def test_priority_never_changes_model_rejection_to_approval(self):
        report, downloads = self.run_collection(decision='reject')
        self.assertTrue(downloads[0].endswith('/coast.jpg'))
        self.assertEqual(report['approved_counts']['total'], 0)

    def test_no_theme_uses_same_tourism_review_priority(self):
        report, downloads = self.run_collection(themes=[])
        self.assertTrue(downloads[0].endswith('/coast.jpg'))
        self.assertEqual(report['plan']['themes'], [])
        self.assertEqual(report['plan']['content_policy']['scope'], 'default_tourism')


if __name__ == '__main__':
    unittest.main()
