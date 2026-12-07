import ast
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
BASE = Path('C:/Users/lenovo/Documents/Codex/2026-11-21/gei-wo')
PROJECT = Path('F:/山东文旅agent/短视频一键适配/ShanDong_Travel')
STAGED = PROJECT
sys.path.insert(0, str(PROJECT))
from streamlit.testing.v1 import AppTest
from workflow import WorkflowState
from platform_config import PLATFORM_SPECS

spec=importlib.util.spec_from_file_location('existing_video_ui_checks', PROJECT/'tests/test_video_review_ui.py')
existing=importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)
Helper=existing.VideoReviewUITests


class FrontendChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Helper.setUpClass()
        cls.helper=Helper()

    @classmethod
    def tearDownClass(cls):
        Helper.tearDownClass()

    def app(self, state=None):
        app=AppTest.from_file(str(STAGED/'streamlit_app.py'), default_timeout=20)
        if state is not None:
            app.session_state['workflow']=state
        return app

    def state(self):
        state=self.helper.make_state()
        prototype=copy.deepcopy(state.adaptations['platforms']['douyin'])
        state.adaptations['platforms']={p:copy.deepcopy(prototype) for p in PLATFORM_SPECS}
        return state

    def test_existing_action_and_analysis_code_preserved(self):
        before=ast.parse((Path(__file__).parent/'streamlit_app.py').read_text(encoding='utf-8'))
        after=ast.parse((STAGED/'streamlit_app.py').read_text(encoding='utf-8'))
        for name in ['show_segments','show_review_evidence','show_video_analysis','execute_video_review']:
            a=next(n for n in before.body if isinstance(n,ast.FunctionDef) and n.name==name)
            b=next(n for n in after.body if isinstance(n,ast.FunctionDef) and n.name==name)
            self.assertEqual(ast.dump(a, include_attributes=False),ast.dump(b, include_attributes=False),name)
        def action_code(tree):
            names={'run_content_workflow','generate_platform_video','run_video_review','execute_video_review'}
            return sorted(ast.dump(n,include_attributes=False) for n in ast.walk(tree)
                          if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in names)
        self.assertEqual(action_code(before),action_code(after))
        def assignments(tree):
            return sorted(ast.dump(n,include_attributes=False) for n in ast.walk(tree)
                          if isinstance(n,(ast.Assign,ast.AugAssign)) and
                          any(isinstance(v,ast.Attribute) and isinstance(v.value,ast.Name) and v.value.id=='state'
                              for v in ast.walk(n.targets[0] if isinstance(n,ast.Assign) else n.target)))
        self.assertEqual(assignments(before),assignments(after))

    def test_initial_page_does_not_call_agents(self):
        with patch('workflow.run_content_workflow') as content,patch('video_generator.generate_platform_video') as video,patch('workflow.run_video_review') as review:
            app=self.app().run()
            self.assertFalse(app.exception, str(app.exception))
            self.assertEqual([t.label for t in app.tabs], [s['name'] for s in PLATFORM_SPECS.values()])
            self.assertTrue(app.sidebar.markdown)
            content.assert_not_called();video.assert_not_called();review.assert_not_called()
            app.run()
            content.assert_not_called();video.assert_not_called();review.assert_not_called()

    def test_submit_only_on_form_action_and_reuses_original_signature(self):
        def fake(state,callback):
            state.stages['adaptation']=('complete','测试完成')
            callback('adaptation','complete','测试完成')
            return state
        with patch('workflow.run_content_workflow',side_effect=fake) as content:
            app=self.app().run()
            submit=next(b for b in app.button if b.label=='开始创作')
            submit.click().run()
            content.assert_not_called()
            app.text_area[0].set_value('只检查页面，不调用模型')
            next(b for b in app.button if b.label=='开始创作').click().run()
            self.assertFalse(app.exception,str(app.exception))
            content.assert_called_once()
            self.assertEqual(content.call_args.args[0].prompt,'只检查页面，不调用模型')
            app.run()
            content.assert_called_once()

    def test_auto_review_downloads_and_persistence(self):
        state=self.state()
        with patch('app_config.DEV_MODE',False),patch('video_generator.generate_platform_video',side_effect=self.helper.generate) as video,patch('workflow.run_video_review',side_effect=self.helper.review) as review,patch('app_config.GENERATED_DIR',self.helper.root/'generated'),patch('app_config.VIDEO_REVIEW_AUTO',True):
            app=self.app(state).run()
            app.button(key=f'video_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception,str(app.exception))
            video.assert_called_once();review.assert_called_once()
            text=[str(m.value) for m in app.markdown]
            self.assertEqual(text.count('模拟页面测试：总体判断已展示'),2)
            self.assertEqual(len(app.get('download_button')),5)
            self.assertTrue(app.get('video'))
            app.run()
            video.assert_called_once();review.assert_called_once()

    def test_analysis_failure_keeps_video_and_manual_retry(self):
        state=self.state()
        def fail(current, platform, progress):
            current.video_reviews[platform]={'status':'failed','video_path':current.videos[platform]['path'],'error':'模拟分析失败'}
            raise ValueError('offline failure')
        with patch('app_config.DEV_MODE',False),patch('video_generator.generate_platform_video',side_effect=self.helper.generate),patch('workflow.run_video_review',side_effect=fail) as review,patch('app_config.GENERATED_DIR',self.helper.root/'generated'),patch('app_config.VIDEO_REVIEW_AUTO',True):
            app=self.app(state).run()
            app.button(key=f'video_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception,str(app.exception))
            self.assertTrue(app.get('video'))
            review.assert_called_once()
            review.side_effect=self.helper.review
            app.button(key=f'review_evaluation_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception,str(app.exception))
            self.assertEqual(review.call_count,2)
            self.assertEqual([str(m.value) for m in app.markdown].count('模拟页面测试：总体判断已展示'),2)

    def test_development_stage_button_rules_unchanged(self):
        for stage in ('research','planning','evaluation','adaptation','video'):
            with self.subTest(stage=stage),patch('app_config.DEV_MODE',True),patch('app_config.DEV_STAGE',stage),patch('video_generator.generate_platform_video') as video:
                state=self.state()
                state.stages={s:('complete' if s==stage else 'skipped','测试状态') for s in state.stages}
                app=self.app(state).run()
                self.assertFalse(app.exception,str(app.exception))
                self.assertEqual(app.button(key=f'video_{state.job_id}_douyin').disabled,stage!='video')
                video.assert_not_called()


if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(FrontendChecks)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
