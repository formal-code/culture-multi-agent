"""Mixed trial reserves review attempts, not approvals; no real network/models."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
import main
from culture.collector import _collect_plan
from culture.ranking import worth_opening
from culture.types import Budget, CollectionError, Plan
from culture.web import Response


class MixedTrialAllocationTests(unittest.TestCase):
    def run_fixture(self, *, first='image', missing_other=False,
                    fail_download=False, first_decision='keep', invalid_response=False,
                    media_type='all', limits=True):
        site = {'id': 'fixture', 'name': '青岛离线来源', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        kinds = [first] if missing_other else [first, 'video' if first == 'image' else 'image']
        pages = {}
        home = ''
        for kind in kinds:
            title = '青岛崂山云海风光' + ('图集' if kind == 'image' else '视频')
            home += f'<a href="/{kind}.html">{title}</a>'
            body = f'<h1>{title}</h1><div class="article-content">'
            body += '<p>青岛崂山的云海自然风光。</p>'
            for index in range(3):
                body += (f'<img src="/{kind}{index}.jpg" alt="崂山云海">' if kind == 'image'
                         else f'<video src="/{kind}{index}.mp4"></video>')
            pages[site['url'] + kind + '.html'] = body + '</div>'
        pages[site['url']] = home
        budget = Budget(max_pages=10, max_candidates=8, max_calls=3, calls=1,
                        max_download_bytes=1024)
        web, model = Mock(), Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        downloads, reviews = [], []
        def download(url, destination, kind, referer):
            downloads.append(kind)
            if fail_download and len(downloads) == 1:
                raise CollectionError('fixture HTTP 404')
            Path(destination).write_bytes(b'offline fixture')
            return Response(url, b'', 'image/jpeg' if kind == 'image' else 'video/mp4', None)
        web.download.side_effect = download
        def complete(system, content, *, image_path=None):
            budget.take('calls')
            reviews.append('image' if image_path is not None else 'video')
            if invalid_response and len(reviews) == 1:
                return 'not valid JSON'
            return json.dumps({'description': '据来源可知，这是崂山云海风光。',
                'decision': first_decision if len(reviews) == 1 else 'keep',
                'reason': 'fixture', 'requirement_status': 'match',
                'requirement_evidence': '青岛崂山的云海自然风光。',
                'uncertainties': [], 'is_museum_display': False})
        model.complete.side_effect = complete
        plan = {'raw_request': '青岛崂山风光的图片和视频', 'city': '青岛',
                'targets': ['崂山'], 'themes': ['风光'], 'media_type': media_type}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            city = root / 'formal'
            city.mkdir()
            (city / 'research.json').write_bytes(b'previous city delivery')
            with patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), \
                    patch.object(config, 'output_dir_for_city', return_value=city), \
                    patch('culture.collector._check_media'):
                report = _collect_plan(plan, budget, model, web, lambda _: None,
                    output_dir=root / 'isolated_trial',
                    review_limits={'image': 1, 'video': 1} if limits else None)
            self.assertEqual((city / 'research.json').read_bytes(), b'previous city delivery')
            out = root / 'isolated_trial'
            asset_files = list((out / 'assets').glob('*')) if (out / 'assets').exists() else []
            self.assertEqual(len(asset_files), report['approved_counts']['total'])
        return report, downloads, reviews

    def test_image_first_cannot_consume_video_review_reservation(self):
        report, downloads, reviews = self.run_fixture()
        self.assertEqual(reviews, ['image', 'video'])
        self.assertEqual(downloads, ['image', 'video'])
        self.assertEqual(report['model_calls'], 3)
        self.assertEqual(report['approved_counts'], {'total': 2, 'image': 1, 'video': 1})
        self.assertEqual(report['review_allocation']['calls'], {'image': 1, 'video': 1})
        self.assertEqual(report['review_allocation']['skipped_before_download']['image'], 2)

    def test_video_first_also_reserves_image_review(self):
        report, downloads, reviews = self.run_fixture(first='video')
        self.assertEqual(reviews, ['video', 'image'])
        self.assertEqual(downloads, reviews)
        self.assertEqual(report['approved_counts']['total'], 2)

    def test_absent_video_does_not_transfer_its_call_to_images(self):
        report, downloads, reviews = self.run_fixture(missing_other=True)
        self.assertEqual(reviews, ['image'])
        self.assertEqual(downloads, reviews)
        self.assertEqual(report['model_calls'], 2)
        self.assertEqual(report['approved_counts']['video'], 0)
        self.assertEqual(report['review_allocation']['calls']['video'], 0)

    def test_download_failure_does_not_use_reserved_review_attempt(self):
        report, downloads, reviews = self.run_fixture(fail_download=True)
        self.assertEqual(downloads, ['image', 'image', 'video'])
        self.assertEqual(reviews, ['image', 'video'])
        self.assertEqual(report['model_calls'], 3)

    def test_reject_or_uncertain_uses_attempt_without_guaranteeing_approval(self):
        for decision in ('reject', 'review'):
            with self.subTest(decision=decision):
                report, _, reviews = self.run_fixture(first_decision=decision)
                self.assertEqual(reviews, ['image', 'video'])
                self.assertEqual(report['approved_counts'], {'total': 1, 'image': 0, 'video': 1})

    def test_invalid_model_reply_still_uses_reserved_attempt(self):
        report, _, reviews = self.run_fixture(invalid_response=True)
        self.assertEqual(reviews, ['image', 'video'])
        self.assertEqual(report['model_calls'], 3)
        self.assertEqual(report['review_allocation']['calls'], {'image': 1, 'video': 1})

    def test_single_type_trial_retains_shared_call_budget(self):
        report, downloads, reviews = self.run_fixture(media_type='image')
        self.assertEqual(reviews, ['image', 'image'])
        self.assertEqual(downloads, reviews)
        self.assertEqual(report['review_allocation']['limits'], {})

    def test_regular_mixed_collection_reserves_both_types(self):
        report, _, reviews = self.run_fixture(limits=False)
        self.assertEqual(reviews, ['image', 'video'])
        self.assertEqual(report['review_allocation']['limits'], {})
        self.assertEqual(report['review_allocation']['discovery_reservation'], {'image': 1, 'video': 1})

    def test_scenery_ticket_and_workstation_titles_do_not_spend_review_calls(self):
        plan = Plan('青岛崂山风光的图片和视频', city='青岛', targets=['崂山'], themes=['风光'])
        for title in ('崂山风景名胜区门票价格', '崂山风景区太清索道暂停运行公告',
                      '逐梦山海 “工”享美学 2026年崂山区职工工位精彩展示'):
            with self.subTest(title=title):
                self.assertFalse(worth_opening(title, plan)[0])
        self.assertTrue(worth_opening('崂山的秋瀑有多迷人？来了你就懂了', plan)[0])
        self.assertTrue(worth_opening('青岛崂山：云海奇观 宛如仙境', plan)[0])
        # A user actually requesting ticket information keeps the old behavior.
        tickets = Plan('青岛崂山门票', city='青岛', targets=['崂山'], themes=['门票'])
        self.assertTrue(worth_opening('崂山门票价格', tickets)[0])

    def test_cli_enables_allocation_only_for_trial(self):
        report = {'status': '采集完成', 'reason': 'fixture', 'plan': {'city': '青岛'},
                  'approved_counts': {'total': 0, 'image': 0, 'video': 0},
                  'candidates_attempted': 0, 'model_calls': 1,
                  'limits': {'candidates': 8, 'model_calls': 3}}
        with patch('main.collect', return_value=report) as collect, \
                patch('builtins.input', return_value='青岛崂山风光图片和视频'), patch('builtins.print'):
            main.main(['--trial'])
        self.assertEqual(collect.call_args.kwargs['review_limits'], {'image': 1, 'video': 1})
        self.assertEqual(collect.call_args.kwargs['budget'].max_calls, 3)


if __name__ == '__main__':
    unittest.main()
