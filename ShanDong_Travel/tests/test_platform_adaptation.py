"""Offline tests for the C-to-platform handoff and bounded model transport."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import integrated_agent as adapter
import team_ab_bridge as bridge
from team_ab_worker import run_d
import workflow


def fixtures():
    research = {'schema_version': '1.0', 'reference_videos': []}
    segment = dict(no=1, duration=30, vo='东昌湖晚霞。', subtitle='湖畔晚霞', visual='湖面',
                   asset='assets/lake.mp4', asset_type='video', fact_ids=['F01'])
    script = dict(title='东昌湖', total_duration=30, segments=[segment])
    evaluated = dict(topic='东昌湖', candidates=[dict(candidate_id='cand_1', script=script)])
    reply = {'platforms': {key: dict(title='湖畔', body='湖畔晚霞', hashtags=['东昌湖'],
                         segments=[dict(segment)]) for key in adapter.PLATFORM_SPECS}}
    return research, evaluated, reply


class AdaptationTests(unittest.TestCase):
    def fake_sdk(self, chunks):
        module = ModuleType('openai')
        module.OpenAI = Mock()
        client = module.OpenAI.return_value
        stream = Mock()
        stream.__iter__ = Mock(return_value=iter(chunks))
        client.chat.completions.create.return_value = stream
        return module, client, stream

    def test_stream_has_explicit_timeout_no_retries_and_safe_progress(self):
        chunks = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(
            content=None, reasoning_content='private reasoning never displayed'))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='{}'))])]
        sdk, client, stream = self.fake_sdk(chunks)
        updates = []
        with patch.dict('os.environ', {'DASHSCOPE_API_KEY':'offline-test-placeholder'}), \
                patch.dict(sys.modules, {'openai': sdk}):
            result = adapter.create_dashscope_model_call(on_progress=updates.append)('offline request')
        self.assertEqual(result, '{}')
        self.assertEqual(sdk.OpenAI.call_args.kwargs['timeout'], 60.0)
        self.assertEqual(sdk.OpenAI.call_args.kwargs['max_retries'], 0)
        self.assertTrue(client.chat.completions.create.call_args.kwargs['stream'])
        self.assertNotIn('private reasoning', ' '.join(updates))
        stream.close.assert_called_once()
        client.close.assert_called_once()

    def test_timeout_propagates_once_and_closes_client(self):
        sdk, client, _ = self.fake_sdk([])
        APITimeoutError = type('APITimeoutError', (Exception,), {})
        client.chat.completions.create.side_effect = APITimeoutError('offline timeout')
        with patch.dict('os.environ', {'DASHSCOPE_API_KEY':'offline-test-placeholder'}), \
                patch.dict(sys.modules, {'openai':sdk}):
            with self.assertRaisesRegex(TimeoutError, '未自动重试'):
                adapter.create_dashscope_model_call()('offline')
        client.chat.completions.create.assert_called_once()
        client.close.assert_called_once()

    def test_empty_stream_is_not_success(self):
        sdk, client, stream = self.fake_sdk([])
        with patch.dict('os.environ', {'DASHSCOPE_API_KEY':'offline-test-placeholder'}), \
                patch.dict(sys.modules, {'openai':sdk}):
            with self.assertRaisesRegex(ValueError, '没有返回正文'):
                adapter.create_dashscope_model_call()('offline')
        stream.close.assert_called_once()

    def test_adaptation_preserves_duration_and_source_asset_references(self):
        research, evaluated, reply = fixtures()
        updates = []
        result = adapter.generate_adaptations(research, evaluated, lambda _:reply, on_progress=updates.append)
        self.assertEqual(len(result['platforms']), 3)
        for content in result['platforms'].values():
            self.assertEqual(content['total_duration'],30)
            self.assertEqual(content['segments'][0]['asset'], 'assets/lake.mp4')
            self.assertEqual(content['segments'][0]['fact_ids'],['F01'])
        self.assertEqual(len(updates), 4)

    def test_bridge_uses_four_minute_worker_limit_and_current_task_files(self):
        research, evaluated, reply = fixtures()
        def worker(stage, payload, **kwargs):
            self.assertEqual(stage,'d')
            self.assertEqual(kwargs['timeout'],240)
            body = bridge.read_json(payload['input_path'])
            self.assertEqual(body['evaluated'], evaluated)
            bridge.write_json(payload['output_path'],reply)
            return {'output_path':payload['output_path']}
        with tempfile.TemporaryDirectory() as temporary, patch.object(bridge,'run_worker',side_effect=worker):
            self.assertEqual(bridge.adapt_platforms(research,evaluated,temporary),reply)

    def test_worker_d_saves_only_current_adaptation(self):
        research,evaluated,reply = fixtures()
        with tempfile.TemporaryDirectory() as temporary:
            request = Path(temporary)/'input.json'
            output = Path(temporary)/'output.json'
            bridge.write_json(request,dict(research=research,evaluated=evaluated))
            with patch.object(adapter,'create_dashscope_model_call',return_value=lambda _:reply):
                result=run_d(dict(input_path=str(request),output_path=str(output)))
            self.assertEqual(result['output_path'],str(output))
            self.assertEqual(len(bridge.read_json(output)['platforms']),3)

    def test_failed_adaptation_keeps_c_selection_in_workflow_state(self):
        research,evaluated,_=fixtures()
        state=workflow.WorkflowState(prompt='聊城东昌湖')
        events=[]
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(workflow.config,'PIPELINE_MODE','agents'), \
                patch.object(workflow.config,'GENERATED_DIR',Path(temporary)), \
                patch.object(workflow.team,'collect_research',return_value=workflow.team.ResearchPackage(research,Path(temporary))), \
                patch.object(workflow.team,'plan_scripts',return_value={'candidates':evaluated['candidates']}), \
                patch.object(workflow.team,'evaluate_scripts',return_value=evaluated), \
                patch.object(bridge,'adapt_platforms',side_effect=TimeoutError('offline adaptation timeout')):
            with self.assertRaisesRegex(TimeoutError,'offline adaptation timeout'):
                workflow.run_content_workflow(state,lambda *event:events.append(event))
        self.assertEqual(state.evaluated,evaluated)
        self.assertEqual(state.stages['evaluation'][0],'complete')
        self.assertEqual(state.stages['adaptation'][0],'error')
        self.assertIsNone(state.adaptations)

    def test_real_worker_d_stall_is_terminated_by_parent_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'team_ab_worker.py').write_text('import json,sys,time\njson.load(sys.stdin)\ntime.sleep(20)\n',encoding='utf-8')
            with patch.object(bridge,'ROOT',root):
                with self.assertRaisesRegex(TimeoutError,'平台适配'):
                    bridge.run_worker('d',{},timeout=0.5)


if __name__=='__main__':
    unittest.main()
