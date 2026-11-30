"""Compatibility checks across previously conflicting collector versions."""
import ast
import json
from pathlib import Path
import re
import unittest
from unittest.mock import Mock

from culture.extract import article_matches_targets, normalize_plan
from culture.intent import finalize_intent
from culture.model import analyze_request
from culture.types import Article


class MergeCompatibilityTests(unittest.TestCase):
    def test_all_collector_sources_parse_and_have_no_conflict_markers(self):
        root = Path(__file__).resolve().parents[1]
        paths = [*root.glob('*.py'), *(root/'culture').rglob('*.py')]
        for path in paths:
            with self.subTest(path=str(path.relative_to(root))):
                text = path.read_text(encoding='utf-8-sig')
                self.assertIsNone(re.search(r'^(?:<{7} |={7}$|>{7} )', text, re.M))
                ast.parse(text, filename=str(path))

    def test_purpose_removed_but_location_and_real_theme_survive_normalization(self):
        for targets, themes in ((['东昌湖', '文旅宣传'], []),
                                (['东昌湖'], ['文旅宣传']),
                                (['东昌湖'], ['自然风光', '文旅宣传'])):
            client = Mock()
            client.complete.return_value = json.dumps(dict(city='聊城', targets=targets,
                themes=themes, search_keywords=['东昌湖', '晚霞'], media_type='all'))
            plan = analyze_request(client, '聊城东昌湖自然风光文旅宣传')
            self.assertEqual(plan['targets'], ['东昌湖'])
            self.assertNotIn('文旅宣传', plan['themes'])
            self.assertEqual(plan['themes'], [t for t in themes if t != '文旅宣传'])
            self.assertEqual(plan['purpose'], '文旅宣传')
            normalized = normalize_plan(normalize_plan(plan))
            self.assertEqual(normalized.search_keywords, ['东昌湖', '晚霞'])
            self.assertEqual(normalized.themes, plan['themes'])

    def test_model_discovery_terms_do_not_become_unrequested_content_requirements(self):
        plan = finalize_intent(dict(raw_request='聊城东昌湖', city='聊城', targets=['东昌湖'],
            themes=[], search_keywords=['晚霞', '日落'], media_type='all'))
        self.assertEqual(plan['themes'], [])
        self.assertEqual(plan['theme_keywords'], [])
        self.assertIn('晚霞', plan['discovery_keywords'])
        self.assertTrue(article_matches_targets(Article('u', '东昌湖晚霞映碧波', '霞光映水。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '光岳楼晚霞', '古楼映霞。', []), plan))

    def test_explicit_theme_and_district_checks_work_together(self):
        plan = dict(raw_request='青岛市南区非遗文旅宣传', city='青岛', districts=['市南区'],
                    targets=[], themes=['文旅宣传', '非遗'], media_type='all')
        self.assertTrue(article_matches_targets(Article('u', '市南非遗', '青岛市南区非遗传统技艺。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '市北非遗', '青岛市北区非遗传统技艺。', []), plan))
        self.assertFalse(article_matches_targets(Article('u', '市南风光', '青岛市南区日落海景。', []), plan))


if __name__ == '__main__':
    unittest.main()
