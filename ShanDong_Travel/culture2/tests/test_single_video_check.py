"""Single-video checks never publish a city package or call models by default."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from culture.types import CollectionError
from culture.web import Response
from verify_discovered_video import verify


class SingleVideoCheckTests(unittest.TestCase):
    def run_check(self, *, review=False, decision='keep', missing_media=False,
                  download_error=False, invalid_file=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report_path = root / 'discovery.json'
            article_url = 'https://www.qingdaonews.com/content/2025-03/13/content_23647646.htm'
            media_url = 'https://v.qingdaonews.com/vod/fixture.mp4'
            report_path.write_text(json.dumps({
                'plan': {'raw_request': '青岛崂山风光视频', 'city': '青岛',
                         'targets': ['崂山'], 'themes': ['风光'], 'media_type': 'video'},
                'verification': {'media_addresses': [dict(article_url=article_url,
                                                          url=media_url, media_type='video')]},
            }), encoding='utf-8')
            content = '<title>青岛崂山云海景观</title><div class="m-ct">'
            content += '<p>青岛崂山风景名胜区的自然风光与云海景观，展示山峰间云雾流动的景色。</p>'
            if not missing_media:
                content += f'<video src="{media_url}"></video>'
            content += '</div>'
            web, model = Mock(), Mock()
            web.html.return_value = (article_url, content)
            def download(url, dest, kind, referer):
                if download_error:
                    raise CollectionError('媒体文件返回 HTTP 404')
                Path(dest).write_bytes(b'not video' if invalid_file else
                                       bytes.fromhex('0000001866747970') + b'isom' + b'fixture bytes')
                return Response(url, b'', 'video/mp4', None)
            web.download.side_effect = download
            budgets = []
            def model_factory(budget):
                budgets.append(budget)
                def complete(*args, **kwargs):
                    budget.take('calls')
                    return json.dumps({'description': '据文章介绍，这是崂山云海风光视频。',
                        'decision': decision, 'reason': 'fixture', 'tags': [],
                        'requirement_status': 'match', 'requirement_evidence': '崂山云海景观',
                        'uncertainties': []})
                model.complete.side_effect = complete
                return model
            factory = Mock(side_effect=model_factory)
            sentinel = root / 'formal_delivery_sentinel'
            sentinel.write_bytes(b'existing city delivery')
            result, directory = verify(report_path, review=review, progress=lambda _: None,
                                       web_factory=lambda _: web, model_factory=factory,
                                       output_root=root / 'checks')
            self.assertTrue((directory / 'verification_report.json').is_file())
            self.assertEqual(sentinel.read_bytes(), b'existing city delivery')
            self.assertFalse(result['formal_delivery_written'])
            files = [p.name for p in directory.iterdir()]
            return result, files, web, model, factory

    def test_default_download_never_constructs_a_model(self):
        result, files, web, model, factory = self.run_check()
        self.assertEqual(result['status'], 'downloaded_unreviewed')
        self.assertTrue(result['download_verified'])
        self.assertFalse(result['playback_verified'])
        self.assertEqual(result['model_calls'], 0)
        self.assertIn('崂山', result['review_source']['article_text'])
        self.assertEqual(result['review_source']['media_caption'], '')
        self.assertEqual(sum(f.endswith('.mp4') for f in files), 1)
        factory.assert_not_called()
        model.complete.assert_not_called()
        web.download.assert_called_once()

    def test_explicit_review_calls_model_once_and_keeps_unverified_label(self):
        result, files, _, model, factory = self.run_check(review=True)
        self.assertEqual(result['status'], 'review_keep')
        self.assertEqual(result['model_calls'], 1)
        self.assertTrue(result['visuals_unverified'])
        model.complete.assert_called_once()
        factory.assert_called_once()

    def test_rejected_and_uncertain_review_files_are_removed(self):
        for decision in ('reject', 'review'):
            with self.subTest(decision=decision):
                result, files, *_ = self.run_check(review=True, decision=decision)
                self.assertEqual(result['status'], 'not_approved')
                self.assertFalse(any(f.endswith('.mp4') for f in files))

    def test_missing_recorded_address_stops_without_download_or_model(self):
        result, _, web, _, factory = self.run_check(missing_media=True)
        self.assertEqual(result['status'], 'failed')
        web.download.assert_not_called()
        factory.assert_not_called()

    def test_download_failure_does_not_retry_or_review(self):
        result, files, web, _, factory = self.run_check(download_error=True, review=True)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['model_calls'], 0)
        web.download.assert_called_once()
        factory.assert_not_called()
        self.assertEqual(files, ['verification_report.json'])

    def test_invalid_file_is_removed_before_model_review(self):
        result, files, _, _, factory = self.run_check(invalid_file=True, review=True)
        self.assertEqual(result['status'], 'failed')
        self.assertFalse(result['download_verified'])
        factory.assert_not_called()
        self.assertEqual(files, ['verification_report.json'])


if __name__ == '__main__':
    unittest.main()
