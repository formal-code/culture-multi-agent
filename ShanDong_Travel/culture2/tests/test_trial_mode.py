"""Trial uses the production pipeline and model parsing with bounded costs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
import main
from culture.web import Response


class TrialModeTests(unittest.TestCase):
    def test_trial_parses_natural_language_limits_calls_and_preserves_city_delivery(self):
        site = {'id': 'fixture', 'name': '离线青岛媒体', 'url': 'https://example.org/',
                'hosts': ['example.org'], 'search_enabled': False}
        request = '青岛崂山风光视频'
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'],
                'districts': [], 'search_keywords': ['云海'], 'media_type': 'video'}
        html = '<title>青岛崂山云海风光</title><div class="article-content">'
        html += '<p>青岛崂山风景区的云海景观。</p>'
        html += ''.join(f'<video src="/clip{i}.mp4"></video>' for i in range(4)) + '</div>'
        budgets = []
        model, web = Mock(), Mock()
        def model_factory(budget):
            budgets.append(budget)
            def complete(system, content, **kwargs):
                budget.take('calls')
                if budget.calls == 1:
                    self.assertEqual(json.loads(content)['request'], request)
                    return json.dumps(plan)
                return json.dumps({'description': '据文章介绍，这是崂山云海风光视频。',
                    'decision': 'keep', 'reason': '原文符合需求', 'requirement_status': 'match',
                    'requirement_evidence': '青岛崂山风景区的云海景观。', 'uncertainties': []})
            model.complete.side_effect = complete
            return model
        web.html.side_effect = lambda url, **kwargs: (url, html if url.endswith('cloud.htm') else
            '<a href="/20261128/cloud.htm">青岛崂山云海风光</a>')
        def download(url, dest, kind, referer):
            content = b'offline fixture video bytes'
            budgets[0].take_download_bytes(len(content))
            Path(dest).write_bytes(content)
            return Response(url, b'', 'video/mp4', None)
        web.download.side_effect = download
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            city = root / 'data' / '青岛'
            city.mkdir(parents=True)
            (city / 'research.json').write_bytes(b'original city package')
            with patch.object(config, 'ROOT', root), \
                    patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}), \
                    patch('culture.collector.ModelClient', side_effect=model_factory), \
                    patch('culture.collector.WebClient', return_value=web), \
                    patch('builtins.input', return_value=request), patch('builtins.print'):
                main.main(['--trial'])
            reports = list((root / 'data' / '_trial_runs').glob('*/collection_report.json'))
            self.assertEqual(len(reports), 1)
            report = json.loads(reports[0].read_text(encoding='utf-8'))
            self.assertEqual(report['model_calls'], 3)
            self.assertEqual(report['approved_counts']['video'], 2)
            self.assertEqual(report['status'], '预算停止')
            self.assertEqual(web.download.call_count, 2)
            self.assertEqual(model.complete.call_count, 3)
            self.assertEqual((city / 'research.json').read_bytes(), b'original city package')
            self.assertEqual(len(list((reports[0].parent / 'assets').glob('*.mp4'))), 2)
            research = json.loads((reports[0].parent / 'research.json').read_text(encoding='utf-8'))
            self.assertEqual(research['request'], request)
            self.assertEqual(research['city'], '青岛')

    def test_regular_cli_uses_lower_explicitly_displayed_default_budget(self):
        report = {'status': '采集完成', 'reason': 'fixture', 'plan': {'city': '聊城'},
                  'approved_counts': {'total': 0, 'image': 0, 'video': 0},
                  'candidates_attempted': 0, 'model_calls': 1,
                  'limits': {'candidates': 500, 'model_calls': 501}}
        with patch('main.collect', return_value=report) as collect, \
                patch('builtins.input', return_value='聊城'), patch('builtins.print'):
            main.main([])
        self.assertEqual(collect.call_args.args, ('聊城',))
        self.assertEqual(collect.call_args.kwargs['budget'].max_calls, 50)
        self.assertIsNone(collect.call_args.kwargs['output_dir'])

    def test_custom_budget_and_isolated_output_reach_collection(self):
        report = {'status': '采集完成', 'reason': 'fixture', 'plan': {'city': '青岛'},
                  'approved_counts': {'total': 0, 'image': 0, 'video': 0},
                  'candidates_attempted': 0, 'model_calls': 1,
                  'limits': {'candidates': 500, 'model_calls': 6}}
        with patch('main.collect', return_value=report) as collect, patch('builtins.input', return_value='青岛风光视频'), patch('builtins.print'):
            main.main(['--max-model-calls', '6', '--output-dir', 'data/_bounded_runs/test'])
        self.assertEqual(collect.call_args.kwargs['budget'].max_calls, 6)
        self.assertEqual(collect.call_args.kwargs['output_dir'], Path('data/_bounded_runs/test'))

    def test_invalid_limits_fail_before_prompt_or_model(self):
        for args in [['--max-model-calls', '1'], ['--max-model-calls', '502'],
                     ['--trial', '--max-model-calls', '6']]:
            with self.subTest(args=args), patch('main.collect') as collect, patch('builtins.input') as user_input, patch('sys.stderr'):
                with self.assertRaises(SystemExit):
                    main.main(args)
                collect.assert_not_called()
                user_input.assert_not_called()


if __name__ == '__main__':
    unittest.main()
