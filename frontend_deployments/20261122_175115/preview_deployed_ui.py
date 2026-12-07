import copy
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

BASE = Path('C:/Users/lenovo/Documents/Codex/2026-11-21/gei-wo')
PROJECT = Path('F:/山东文旅agent/短视频一键适配/ShanDong_Travel')
sys.path.insert(0, str(PROJECT))
import streamlit as st
from workflow import WorkflowState
from platform_config import PLATFORM_SPECS

if st.query_params.get('preview') == 'content' and 'workflow' not in st.session_state:
    fixture = BASE / 'outputs/shandong_travel_dev_fixture'
    state = WorkflowState(prompt='界面预览，不执行模型或视频生成')
    state.research = json.loads((fixture/'research.json').read_text(encoding='utf-8'))
    state.evaluated = json.loads((fixture/'selected_script.json').read_text(encoding='utf-8'))
    state.evaluated['candidates'] = [state.evaluated['candidate']]
    state.adaptations = json.loads((fixture/'platform_adaptations.json').read_text(encoding='utf-8'))
    for key, spec in PLATFORM_SPECS.items():
        if key not in state.adaptations['platforms']:
            state.adaptations['platforms'][key] = copy.deepcopy(state.adaptations['platforms']['douyin'])
            state.adaptations['platforms'][key]['aspect_ratio'] = spec['aspect_ratio']
    state.assets_base_dir = fixture
    for stage in state.stages:
        state.stages[stage] = ('pending','请选择一个平台生成视频') if stage=='video' else ('complete','已就绪')
    st.session_state['workflow'] = state

def blocked(*args, **kwargs):
    raise RuntimeError('界面预览禁止调用真实服务')

with patch('workflow.run_content_workflow', side_effect=blocked), patch('workflow.run_video_review', side_effect=blocked), patch('video_generator.generate_platform_video', side_effect=blocked):
    runpy.run_path(str(PROJECT/'streamlit_app.py'), run_name='__main__')
