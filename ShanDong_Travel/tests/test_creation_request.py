"""Offline regressions for structured input, agent handoff and page interactions."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import app_config
from creation_request import CreationRequest, RequestValidationError, validate_script_duration
from platform_config import PLATFORM_SPECS
from team_interfaces import ResearchPackage
from workflow import WorkflowState, run_content_workflow


ROOT = Path(__file__).resolve().parents[1]


def sample_script(seconds=30):
    durations = [seconds // 3, seconds // 3, seconds - 2 * (seconds // 3)]
    return {"title": "湖景介绍", "total_duration": seconds, "segments": [
        {"no": i + 1, "duration": duration, "vo": "湖面与岸边建筑相映。",
         "subtitle": "湖景", "visual": "湖面", "asset": "assets/lake.jpg", "asset_type": "image", "fact_ids": []}
        for i, duration in enumerate(durations)
    ]}


def sample_candidates(seconds=30):
    return {"topic": "聊城东昌湖", "candidates": [
        {"candidate_id": "candidate_1", "script": sample_script(seconds)}
    ]}


class RequestTests(unittest.TestCase):
    def test_defaults_and_json_round_trip(self):
        request = CreationRequest.from_dict({})
        self.assertEqual(request.duration_seconds, 30)
        self.assertEqual(request, CreationRequest.from_dict(json.loads(json.dumps(request.to_dict()))))

    def test_invalid_duration_and_unsupported_region(self):
        for values in ({"duration_seconds": 0}, {"duration_seconds": 181},
                       {"duration_seconds": 30.5}, {"duration_seconds": True},
                       {"city": "青岛市"}, {"province": "浙江省"}):
            with self.subTest(values=values), self.assertRaises(RequestValidationError):
                CreationRequest.from_dict(values)

    def test_empty_spot_and_invalid_choices(self):
        for values in ({"spot": "  "}, {"style": "不存在的风格"},
                       {"content_focus": ["自然风光"] * 2},
                       {"content_focus": ["自然风光", "历史文化", "建筑特色", "美食"]}):
            with self.subTest(values=values), self.assertRaises(RequestValidationError):
                CreationRequest.from_dict(values)

    def test_time_in_supplements_cannot_override_numeric_duration(self):
        for text in ("做成两分钟", "一个半小时", "一刻钟", "01:30", "1分三十", "30秒以内"):
            with self.subTest(text=text), self.assertRaises(RequestValidationError):
                CreationRequest.from_dict({"notes": text})
        CreationRequest.from_dict({"notes": "语言十分亲切，减少生僻词"})

    def test_duration_checker_rejects_internally_consistent_wrong_length(self):
        with self.assertRaises(RequestValidationError):
            validate_script_duration(sample_script(60), 30)
        validate_script_duration(sample_script(30), 30)

    def test_evaluation_brief_matches_strict_c_schema(self):
        from evaluation_agent.schemas import Brief
        request = CreationRequest.from_dict({"audience": "亲子家庭", "style": "文化讲解"})
        brief = Brief.model_validate(request.to_evaluation_brief())
        self.assertEqual(brief.target_audience, "亲子家庭")
        self.assertEqual(brief.target_duration_sec, 30)
        self.assertIn("文化讲解", brief.communication_goal)

    def test_planner_prompt_formats_30_and_180_seconds(self):
        path = ROOT / 'liaoyun/planner/planner.py'
        spec = importlib.util.spec_from_file_location('offline_planner_prompt', path)
        planner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(planner)
        facts = {"facts": [], "assets": [], "cultural_elements": []}
        for seconds in (30, 90, 180):
            brief = {"audience": {"value": "亲子家庭"}, "goal": {"value": "景区介绍"},
                     "target_duration": {"value": seconds}}
            prompt = planner.build_prompt('湖景', '介绍湖面', facts, '介绍东昌湖', brief)
            self.assertIn(f"目标总时长为{seconds}秒", prompt)


class WorkflowRequestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='structured_request_')
        self.root = Path(self.temp.name)
        self.request = CreationRequest.from_dict({"audience": "亲子家庭", "style": "文化讲解"})
        self.state = WorkflowState(prompt=self.request.to_prompt(), creation_request=self.request.to_dict())
        self.research = {"schema_version": "1.0", "reference_videos": [], "media_assets": []}

    def tearDown(self):
        self.temp.cleanup()

    def test_request_survives_a_b_c_d_and_is_saved(self):
        candidates = sample_candidates()
        model_prompts = []

        def d_model(prompt):
            model_prompts.append(json.loads(prompt[prompt.index('{'):]))
            return {"platforms": {p: {"title": "湖景", "body": "湖景介绍", "hashtags": [],
                    "segments": deepcopy(candidates['candidates'][0]['script']['segments'])}
                    for p in PLATFORM_SPECS}}

        with patch.object(app_config, 'DEV_MODE', False), \
             patch.object(app_config, 'PIPELINE_MODE', 'agents'), \
             patch.object(app_config, 'GENERATED_DIR', self.root), \
             patch('team_interfaces.collect_research', return_value=ResearchPackage(self.research, self.root)) as a, \
             patch('team_interfaces.plan_scripts', return_value=deepcopy(candidates)) as b, \
             patch('team_interfaces.evaluate_scripts', return_value=deepcopy(candidates)) as c:
            run_content_workflow(self.state, lambda *event: None, model_call=d_model)
        self.assertEqual(a.call_args.args[0], self.request.to_prompt())
        self.assertEqual(b.call_args.args[1]['_creation_request']['audience'], '亲子家庭')
        self.assertEqual(c.call_args.args[0], self.request.to_prompt())
        self.assertEqual(c.call_args.args[2]['brief']['target_audience'], '亲子家庭')
        self.assertEqual(model_prompts[0]['brief']['target_audience'], '亲子家庭')
        self.assertIn('文化讲解', model_prompts[0]['brief']['communication_goal'])
        self.assertEqual(set(self.state.adaptations['platforms']), set(PLATFORM_SPECS))
        saved = json.loads((self.root / self.state.job_id / 'creation_request.json').read_text(encoding='utf-8'))
        self.assertEqual(saved, self.request.to_dict())

    def test_invalid_request_stops_before_collecting(self):
        self.state.creation_request['duration_seconds'] = 0
        with patch.object(app_config, 'DEV_MODE', False), \
             patch('team_interfaces.collect_research') as collect:
            with self.assertRaises(RequestValidationError):
                run_content_workflow(self.state, lambda *event: None)
            collect.assert_not_called()

    def test_wrong_b_duration_stops_before_c(self):
        with patch.object(app_config, 'DEV_MODE', False), \
             patch.object(app_config, 'PIPELINE_MODE', 'agents'), \
             patch.object(app_config, 'GENERATED_DIR', self.root), \
             patch('team_interfaces.collect_research', return_value=ResearchPackage(self.research, self.root)), \
             patch('team_interfaces.plan_scripts', return_value=sample_candidates(60)), \
             patch('team_interfaces.evaluate_scripts') as c:
            with self.assertRaises(RequestValidationError):
                run_content_workflow(self.state, lambda *event: None)
            c.assert_not_called()

    def test_b_worker_uses_numeric_request_without_text_parser(self):
        import team_ab_worker as worker
        delivery = self.root / 'delivery'
        delivery.mkdir()
        (delivery / 'research_for_d.json').write_text(json.dumps({
            'media_assets': [{'file_path': 'assets/lake.jpg'}]}), encoding='utf-8')
        (delivery / 'fact.json').write_text('{"facts": []}', encoding='utf-8')
        facts = {'facts': [{'id': 'F1', 'text': '湖面'}], 'assets': [{'file': 'lake.jpg'}]}
        captured = []

        def gen_one(angle, facts, prompt, brief, assets):
            captured.append(brief)
            return sample_script(), []

        interface = SimpleNamespace(build=lambda directory: (facts, None))
        planner = SimpleNamespace(ACTIVE=1, pick_angles=lambda *args: [('湖景', '介绍湖面')],
                                  asset_index=lambda facts: {}, gen_one=gen_one)
        payload = {'prompt': self.request.to_prompt(), 'creation_request': self.request.to_dict(),
                   'delivery': str(delivery), 'planning': str(self.root / 'planning')}
        with patch.dict('os.environ', {'LLM_API_KEY': 'offline-test'}), \
             patch.object(worker, 'load_module', side_effect=[interface, planner]), \
             patch.object(worker, 'extract_target_duration', side_effect=AssertionError('text parser used')):
            worker.run_b(payload)
        self.assertEqual(captured[0]['target_duration']['value'], 30)
        self.assertEqual(captured[0]['audience']['value'], '亲子家庭')

    def test_bridge_passes_request_to_b_and_fills_c_brief(self):
        from team_ab_bridge import assemble_candidates, plan_with_b
        delivery = self.root / 'a_delivery'
        (delivery / 'assets').mkdir(parents=True)
        (delivery / 'assets/lake.jpg').write_bytes(b'offline-test-asset')
        research = {
            **self.research,
            'city': '聊城',
            'media_assets': [{'id': 'asset_1', 'file_path': 'assets/lake.jpg', 'media_type': 'image'}],
            '_creation_request': self.request.to_dict(),
            '_team_handoff': {'prompt': self.request.to_prompt(), 'delivery_dir': str(delivery),
                              'planning_dir': str(self.root / 'b_planning')},
        }
        facts = {'facts': [], 'assets': [{'file': 'lake.jpg', 'facts': [], 'hint': '湖面'}]}
        raw = sample_candidates()
        raw['brief'] = {}
        with patch('team_ab_bridge._source_records', return_value=([], [])):
            converted = assemble_candidates(raw, facts, research, self.request.to_prompt(), delivery)
        self.assertEqual(converted['brief']['target_audience'], '亲子家庭')
        self.assertEqual(converted['brief']['target_duration_sec'], 30)
        with patch.dict('os.environ', {'LLM_API_KEY': 'offline-test'}), \
             patch('team_ab_bridge.run_worker', return_value={'raw_path': 'raw', 'facts_path': 'facts'}) as run, \
             patch('team_ab_bridge.read_json', side_effect=[raw, facts]), \
             patch('team_ab_bridge.assemble_candidates', return_value=converted), \
             patch('team_ab_bridge.write_json'):
            plan_with_b(self.request.to_prompt(), research)
        self.assertEqual(run.call_args.args[1]['creation_request'], self.request.to_dict())

    def test_video_duration_mismatch_stops_before_tts(self):
        from video_generator import generate_platform_video
        content = sample_script(60)
        content['aspect_ratio'] = '16:9'
        with patch('tts_agent.generate_narrated_video') as tts:
            with self.assertRaises(RequestValidationError):
                generate_platform_video({}, {'platforms': {'bilibili': content}}, 'bilibili',
                    assets_base_dir=self.root, output_path=self.root / 'out.mp4', target_duration_seconds=30)
            tts.assert_not_called()


class CreationFormUITests(unittest.TestCase):
    def setUp(self):
        self.configs = [patch.object(app_config, 'DEV_MODE', False),
                        patch.object(app_config, 'PIPELINE_MODE', 'agents')]
        for item in self.configs:
            item.start()
            self.addCleanup(item.stop)
        self.app = AppTest.from_file(str(ROOT / 'streamlit_app.py'), default_timeout=20)

    def test_defaults_custom_duration_and_audience_reach_workflow(self):
        with patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.assertFalse(self.app.exception)
            self.assertEqual(self.app.radio(key='req_duration_preset').value, '30秒')
            self.app.radio(key='req_duration_preset').set_value('自定义').run()
            self.app.number_input(key='req_duration_custom').set_value(90)
            self.app.selectbox(key='req_audience').set_value('亲子家庭')
            self.app.selectbox(key='req_style').set_value('文化讲解')
            self.app.button(key='creation_submit').click().run()
            self.assertFalse(self.app.exception)
            state = run.call_args.args[0]
            self.assertEqual(state.creation_request['duration_seconds'], 90)
            self.assertEqual(state.creation_request['audience'], '亲子家庭')
            self.assertEqual(state.creation_request['style'], '文化讲解')

    def test_invalid_form_keeps_previous_task_and_never_calls_workflow(self):
        old = WorkflowState(prompt='previous completed task')
        old.videos = {}
        self.app.session_state['workflow'] = old
        with patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.app.text_area(key='req_notes').set_value('做成两分钟').run()
            self.app.button(key='creation_submit').click().run()
            run.assert_not_called()
            self.assertEqual(self.app.session_state['workflow'].job_id, old.job_id)
            self.assertTrue(any('视频时长' in error.value for error in self.app.error))
            self.assertFalse(self.app.exception)

    def test_clearing_spot_blocks_submission(self):
        with patch('workflow.run_content_workflow') as run:
            self.app.run()
            self.app.text_input(key='req_spot').set_value('').run()
            self.app.button(key='creation_submit').click().run()
            run.assert_not_called()
            self.assertTrue(any('景区' in error.value for error in self.app.error))

    def test_editing_form_does_not_change_saved_task(self):
        request = CreationRequest.from_dict({})
        old = WorkflowState(prompt=request.to_prompt(), creation_request=request.to_dict())
        self.app.session_state['workflow'] = old
        self.app.run()
        self.app.radio(key='req_duration_preset').set_value('60秒').run()
        self.assertEqual(self.app.session_state['workflow'].creation_request['duration_seconds'], 30)
        self.assertFalse(self.app.exception)

    def test_dev_fixture_input_keeps_exact_original_text(self):
        fixture = ROOT / 'dev_fixtures/shandong_001'
        prompt = json.loads((fixture / 'manifest.json').read_text(encoding='utf-8-sig'))['prompt']
        with patch.object(app_config, 'DEV_MODE', True), patch.object(app_config, 'DEV_STAGE', 'video'), \
             patch.object(app_config, 'DEV_FIXTURE_DIR', fixture), patch.object(app_config, 'DEV_PLATFORM', 'douyin'), \
             patch('workflow.run_content_workflow') as run:
            self.app.run()
            original = next(area for area in self.app.text_area if area.label == '档案原始创作要求')
            self.assertEqual(original.value, prompt)
            self.assertTrue(original.disabled)
            duration = next(item for item in self.app.number_input if item.label == '视频总时长（秒）')
            self.assertEqual(duration.value, 60)
            self.assertTrue(duration.disabled)
            self.app.button(key='creation_submit').click().run()
            self.assertEqual(run.call_args.args[0].prompt, prompt)
            self.assertIsNone(run.call_args.args[0].creation_request)
            self.assertFalse(self.app.exception)


if __name__ == '__main__':
    unittest.main()
