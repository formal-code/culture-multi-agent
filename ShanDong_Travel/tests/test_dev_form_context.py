"""The new test form must accurately describe, and never rewrite, its fixture."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import app_config
from dev_form_context import load_dev_form_context
from workflow import WorkflowState


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'dev_fixtures/shandong_001'


class DevFormTests(unittest.TestCase):
    def setUp(self):
        for item in (patch.object(app_config, 'DEV_MODE', True),
                     patch.object(app_config, 'DEV_STAGE', 'video'),
                     patch.object(app_config, 'DEV_PLATFORM', 'douyin'),
                     patch.object(app_config, 'DEV_FIXTURE_DIR', FIXTURE)):
            item.start()
            self.addCleanup(item.stop)
        self.app = AppTest.from_file(str(ROOT / 'streamlit_app.py'), default_timeout=20)

    def assert_five_cards(self):
        texts = '\n'.join(str(item.value) for item in self.app.markdown)
        for title in ('创作地点', '视频规格', '表达方式与受众', '补充要求', '确认本次需求'):
            self.assertIn(title, texts)
        self.assertFalse(self.app.exception)

    def test_c_d_and_video_use_fixture_duration_and_exact_prompt(self):
        manifest = FIXTURE / 'manifest.json'
        before = hashlib.sha256(manifest.read_bytes()).hexdigest()
        expected = json.loads(manifest.read_text(encoding='utf-8-sig'))['prompt']
        for stage in ('planning', 'evaluation', 'adaptation', 'video'):
            with self.subTest(stage=stage), patch.object(app_config, 'DEV_STAGE', stage):
                context = load_dev_form_context()
                self.assertEqual(context.prompt, expected)
                self.assertEqual(context.durations, (60,))
                self.assertNotEqual(context.topic, '聊城东昌湖')
                self.assertNotEqual(context.city, '聊城市')
        self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), before)

    def test_new_form_displays_all_cards_with_locked_fields_for_c_d_video(self):
        for stage in ('planning', 'evaluation', 'adaptation', 'video'):
            with self.subTest(stage=stage), patch.object(app_config, 'DEV_STAGE', stage):
                app = AppTest.from_file(str(ROOT / 'streamlit_app.py'), default_timeout=20).run()
                self.assertFalse(app.exception)
                self.assertTrue(app.selectbox)
                self.assertTrue(all(item.disabled for item in app.selectbox))
                self.assertTrue(all(item.disabled for item in app.text_input))
                self.assertEqual(app.number_input[0].value, 60)
                self.assertEqual(app.button(key='creation_submit').label, '开始本次测试')

    def test_each_click_creates_new_empty_state_and_keeps_exact_fixture_prompt(self):
        context = load_dev_form_context()
        old = WorkflowState(prompt=context.prompt)
        old.stages = {name: ('complete', 'old result') for name in old.stages}
        old.videos = {'douyin': {'path': str(ROOT / 'missing-old-test-video.mp4')}}
        self.app.session_state['_dev_page_context'] = context.identity
        self.app.session_state['workflow'] = old
        received = []

        def run(state, on_event):
            self.assertFalse(state.videos)
            self.assertFalse(state.video_reviews)
            self.assertIsNone(state.adaptations)
            self.assertTrue(all(value[0] == 'pending' for value in state.stages.values()))
            self.assertEqual(state.prompt, context.prompt)
            received.append(state.job_id)

        with patch('workflow.run_content_workflow', side_effect=run):
            self.app.run()
            self.app.button(key='creation_submit').click().run()
            self.app.button(key='creation_submit').click().run()
        self.assertEqual(len(set(received + [old.job_id])), 3)
        self.assert_five_cards()

    def test_changing_fixture_identity_clears_old_results_before_submission(self):
        context = load_dev_form_context()
        with patch('dev_form_context.load_dev_form_context', return_value=context) as read:
            self.app.run()
            self.app.session_state['workflow'] = WorkflowState(prompt='old fixture task')
            read.return_value = replace(context, identity='another-fixture-identity', topic='另一个测试主题')
            self.app.run()
        with self.assertRaises(KeyError):
            _ = self.app.session_state['workflow']
        self.assert_five_cards()

    def test_missing_fixture_shows_new_form_but_disables_start(self):
        with patch.object(app_config, 'DEV_FIXTURE_DIR', None), \
             patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.assertTrue(self.app.button(key='creation_submit').disabled)
            self.assertTrue(any('TRAVEL_FIXTURE_DIR' in error.value for error in self.app.error))
            run.assert_not_called()
        self.assert_five_cards()

    def test_invalid_platform_is_reported_before_any_generation(self):
        with patch.object(app_config, 'DEV_PLATFORM', 'unknown'), \
             patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.assertTrue(self.app.button(key='creation_submit').disabled)
            self.assertTrue(any('TRAVEL_DEV_PLATFORM' in error.value for error in self.app.error))
            run.assert_not_called()
        self.assert_five_cards()

    def test_research_test_can_edit_location_without_any_fixture(self):
        with patch.object(app_config, 'DEV_STAGE', 'research'), \
             patch.object(app_config, 'DEV_FIXTURE_DIR', None), \
             patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.assertFalse(self.app.text_input(key='req_spot').disabled)
            self.assertTrue(self.app.radio(key='req_duration_preset').disabled)
            self.app.text_input(key='req_spot').set_value('聊城光岳楼').run()
            self.app.button(key='creation_submit').click().run()
            self.assertIn('聊城光岳楼', run.call_args.args[0].prompt)
        self.assert_five_cards()

    def test_switching_back_to_production_restores_editable_new_form(self):
        self.app.run()
        self.app.session_state['workflow'] = WorkflowState(prompt='old test result')
        with patch.object(app_config, 'DEV_MODE', False):
            self.app.run()
            self.assertFalse(self.app.text_input(key='req_spot').disabled)
            self.assertEqual(self.app.radio(key='req_duration_preset').value, '30秒')
            self.assertEqual(self.app.button(key='creation_submit').label, '开始创作')
            with self.assertRaises(KeyError):
                _ = self.app.session_state['workflow']
        self.assert_five_cards()


if __name__ == '__main__':
    unittest.main()
