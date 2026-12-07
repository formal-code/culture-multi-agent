"""Dimension repairs must request one Finding while preserving grounding checks."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from evaluation_agent.video_review.models import DIMENSIONS
from evaluation_agent.video_review.pipeline import review_video, validate_dimension


class RepairPromptTests(unittest.TestCase):
    def test_repair_is_flat_and_contains_validation_feedback(self):
        finding = {'conclusion': '画面呈现湖面。', 'evidence_ids': ['V001'],
                   'nature': '成片观察', 'uncertainty': ''}
        bad = {**finding, 'nature': '来源记载'}
        evidence = {'V001': {'kind': 'video_observation', 'start_seconds': 0, 'end_seconds': 1,
                             'scenes': []}}
        calls = []

        class Client:
            def ask(self, stage, instruction, schema, **kwargs):
                calls.append((stage, instruction))
                if stage == '成片分析报告':
                    return {'overall': '测试', 'dimensions': {
                        key: dict(bad if key == 'platform_topic' else finding) for key in DIMENSIONS
                    }, 'strengths': [], 'limitations': []}
                self_value = schema.model_validate(finding)
                kwargs['check'](self_value)
                return self_value.model_dump()

        with tempfile.TemporaryDirectory() as temp:
            understanding = {'video': {'sha256': 'offline'}, 'status': 'complete', 'limitations': [],
                             'coverage': {'expected_chunks': 1, 'visual_chunks_read': 1}}
            task = {'topic': '测试', 'brief': {}, 'user_request': '测试'}
            with patch('evaluation_agent.video_review.pipeline.understand_video',
                       return_value=(Path(temp), understanding)), \
                 patch('evaluation_agent.video_review.pipeline.build_evidence', return_value=(task, evidence, [])):
                _, result = review_video('unused.mp4', temp, SimpleNamespace(model='offline'), client=Client())
        self.assertEqual(result['status'], 'complete')
        repairs = [(stage, prompt) for stage, prompt in calls if stage.startswith('单维修正')]
        self.assertEqual(len(repairs), 1)
        prompt = repairs[0][1]
        self.assertIn('不要套维度名称或dimensions外壳', prompt)
        self.assertIn('来源记载必须引用正文或上游摘录', prompt)
        self.assertNotIn('六维键必须为', prompt)
        with self.assertRaises(ValueError):
            validate_dimension('platform_topic', bad, evidence)


if __name__ == '__main__':
    unittest.main()
