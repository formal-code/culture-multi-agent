"""Keep generation, download, analysis and retry interactions after the form change."""
import copy
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from platform_config import PLATFORM_SPECS
import test_video_review_ui as existing_video_tests


class StructuredFormVideoUITests(existing_video_tests.VideoReviewUITests):
    def make_state(self):
        state = super().make_state()
        template = next(iter(state.adaptations['platforms'].values()))
        state.adaptations['platforms'] = {
            p: {**copy.deepcopy(template), 'aspect_ratio': spec['aspect_ratio']}
            for p, spec in PLATFORM_SPECS.items()
        }
        return state

    def test_generation_automatically_shows_report_below_video_and_in_summary(self):
        state = self.make_state()
        app = AppTest.from_file(str(existing_video_tests.ROOT / 'streamlit_app.py'), default_timeout=20)
        app.session_state['workflow'] = state
        with patch('video_generator.generate_platform_video', side_effect=self.generate), \
             patch('workflow.run_video_review', side_effect=self.review) as review, \
             patch('app_config.DEV_MODE', False), \
             patch('app_config.GENERATED_DIR', self.root / 'generated'), \
             patch('app_config.VIDEO_REVIEW_AUTO', True):
            app.run()
            app.button(key=f'video_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception)
            review.assert_called_once()
            texts = [str(item.value) for item in app.markdown]
            self.assertEqual(texts.count('模拟页面测试：总体判断已展示'), 2)
            self.assertTrue(app.get('video'))
            self.assertEqual(len(app.get('download_button')), 5)
            self.assertEqual(len(app.tabs), len(PLATFORM_SPECS))
            app.run()
            review.assert_called_once()

    def test_analysis_failure_keeps_video_and_manual_retry_updates_both_views(self):
        state = self.make_state()
        app = AppTest.from_file(str(existing_video_tests.ROOT / 'streamlit_app.py'), default_timeout=20)
        app.session_state['workflow'] = state

        def fail(current, platform, progress):
            current.video_reviews[platform] = {'status': 'failed', 'video_path': current.videos[platform]['path'],
                                               'error': '模拟页面测试：暂时无法分析'}
            raise ValueError('simulated service failure')

        with patch('video_generator.generate_platform_video', side_effect=self.generate), \
             patch('workflow.run_video_review', side_effect=fail) as review, \
             patch('app_config.DEV_MODE', False), \
             patch('app_config.GENERATED_DIR', self.root / 'generated'), \
             patch('app_config.VIDEO_REVIEW_AUTO', True):
            app.run()
            app.button(key=f'video_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.get('video'))
            self.assertEqual(len(app.get('download_button')), 1)
            app.run()
            review.assert_called_once()
            review.side_effect = self.review
            app.button(key=f'review_evaluation_{state.job_id}_douyin').click().run()
            self.assertFalse(app.exception)
            self.assertEqual(review.call_count, 2)
            texts = [str(item.value) for item in app.markdown]
            self.assertEqual(texts.count('模拟页面测试：总体判断已展示'), 2)
