"""启动：python -m streamlit run streamlit_app.py。团队接口在 team_interfaces.py。"""
from __future__ import annotations
from html import escape
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from queue import Empty, Queue
from uuid import uuid4
import streamlit as st
import app_config as config
from team_interfaces import IntegrationPending
from video_generator import generate_platform_video
from tts_agent import TTSError, tts_enabled
from workflow import STAGES, WorkflowState, run_content_workflow, run_video_review
from platform_config import PLATFORM_SPECS
from creation_form import render_creation_form
from creation_request import RequestValidationError
from dev_form_context import load_dev_form_context, unavailable_dev_context

NAMES = {
    platform: spec["name"]
    for platform, spec in PLATFORM_SPECS.items()
}
STAGE_NAMES = dict(zip(STAGES, ['资料搜集', '脚本策划', '测评筛选', '多平台适配', '视频制作']))
LOGGER = logging.getLogger(__name__)
st.set_page_config(page_title='山东文旅内容工作台', page_icon='📍', layout='wide')
UI_DIR = Path(__file__).resolve().parent / 'ui_assets'
st.html(UI_DIR / 'theme.css')


def section_heading(number, title, description):
    st.markdown(
        f'<div class="ui-section-heading"><span class="ui-section-number">{escape(number)}</span>'
        f'<div><h2>{escape(title)}</h2><p>{escape(description)}</p></div></div>',
        unsafe_allow_html=True,
    )


def sidebar_status(state):
    stages = state.stages if state else {}
    running = [name for name, value in stages.items() if value[0] == 'running']
    failed = [name for name, value in stages.items() if value[0] == 'error']
    waiting = [name for name, value in stages.items() if value[0] == 'waiting']
    done = sum(value[0] == 'complete' for value in stages.values())
    total = sum(value[0] != 'skipped' for value in stages.values()) if stages else len(STAGES)
    total = max(total, 1)
    if running:
        label = '正在' + STAGE_NAMES[running[0]]
        note = stages[running[0]][1]
    elif failed:
        label = STAGE_NAMES[failed[0]] + '未完成'
        note = '已有结果保留，可查看页面提示。'
    elif waiting:
        label = STAGE_NAMES[waiting[0]] + '等待处理'
        note = stages[waiting[0]][1]
    elif not state:
        label, note = '等待开始创作', '填写需求，开启本次创作。'
    elif config.DEV_MODE and done:
        label, note = '指定阶段测试完成', '其余阶段未自动执行。'
    elif state.adaptations:
        label = '平台版本已就绪'
        note = '已生成视频，可继续查看或制作其他平台。' if state.videos else '下一步 · 选择平台制作视频'
    else:
        label, note = '任务结果已保留', '在右侧查看已完成内容。'
    return (
        '<div class="ui-task-card"><div class="ui-task-kicker">任务运行状态</div>'
        f'<strong><span class="ui-status-dot"></span>{escape(label)}</strong>'
        f'<p>{escape(note)}</p><div class="ui-mini-track"><span style="width:{min(done / total, 1) * 100:.1f}%"></span></div>'
        f'<small>本次已完成 {done} / {total} 个执行阶段</small></div>'
    )


def render_sidebar():
    sections = [
        ('create', '01', '创作需求', '填写你的创作想法'),
        ('progress', '02', '任务进度', '查看各阶段执行情况'),
        ('script', '03', '资料与脚本', '浏览资料和分镜'),
        ('platforms', '04', '多平台内容', '文案适配与视频制作'),
        ('analysis', '05', '成片分析', '查看分析与依据'),
    ]
    with st.sidebar:
        st.markdown(
            '<div class="ui-brand"><span class="ui-brand-mark">山</span><div><b>山东文旅</b>'
            '<small>CONTENT STUDIO</small></div></div>'
            '<div class="ui-workspace"><small>工作空间</small><strong>文旅内容创作</strong></div>'
            '<div class="ui-nav-caption">本页导航<span>随页面滚动，同步定位</span></div>',
            unsafe_allow_html=True,
        )
        links = ''.join(
            f'<a class="ui-nav-link" href="#section-{key}" data-ui-section="{key}">'
            f'<span class="ui-nav-number">{number}</span><span class="ui-nav-copy"><strong>{title}</strong>'
            f'<small>{description}</small></span><span class="ui-nav-arrow">›</span></a>'
            for key, number, title, description in sections
        )
        st.markdown(f'<nav class="ui-navigation" aria-label="本页分区导航">{links}</nav>', unsafe_allow_html=True)
        task_slot = st.empty()
        task_slot.markdown(sidebar_status(st.session_state.get('workflow')), unsafe_allow_html=True)
        mode = '开发测试模式' if config.DEV_MODE else ('本地联调模式' if config.PIPELINE_MODE == 'local' else '正式模式')
        st.markdown(
            f'<div class="ui-sidebar-footer"><span class="ui-status-dot"></span>{escape(mode)}'
            '<small>SHANDONG · CREATIVE WORKSPACE</small></div>',
            unsafe_allow_html=True,
        )
    return task_slot


def render_hero():
    import base64
    banner = base64.b64encode((UI_DIR / 'banner.jpg').read_bytes()).decode('ascii')
    st.markdown(
        '<div class="ui-topbar"><strong>创作工作台</strong><span>山东文旅内容工作台</span>'
        '<small>从创作想法，到多平台内容</small></div>'
        '<div class="ui-hero">'
        f'<img class="ui-hero-image" src="data:image/jpeg;base64,{banner}" alt="文旅水岸影像" />'
        '<div class="ui-hero-content"><div class="ui-eyebrow">SHANDONG · CULTURE &amp; CREATIVITY</div>'
        '<h1>把一份好内容，讲给不同的平台。</h1><p>从创作要求开始，制作适合不同平台的文旅内容。</p>'
        '<span>真实素材 · 清晰叙事 · 多平台表达</span></div></div>',
        unsafe_allow_html=True,
    )


def show_segments(segments):
    for index, segment in enumerate(segments):
        with st.expander(f"分镜 {segment.get('no', index + 1)} · {segment.get('duration', 0)} 秒", expanded=index == 0):
            for label, key in [('旁白', 'vo'), ('字幕', 'subtitle'), ('画面', 'visual')]:
                st.markdown(f'**{label}**')
                st.write(segment.get(key, ''))
    # 不展示路径、素材 ID、fact_ids 等内部字段。


def show_review_evidence(evidence):
    """Render observations as readable text, with their approximate times."""
    if 'start_seconds' in evidence:
        st.caption(f"约 {evidence['start_seconds']:g}—{evidence['end_seconds']:g} 秒")
    for scene in evidence.get('scenes', []):
        st.write(f"约 {scene['start']:g}—{scene['end']:g} 秒：{scene['description']}")
        if scene.get('on_screen_text'):
            st.caption('画面文字：' + ' / '.join(scene['on_screen_text']))
    detail = evidence.get('text') or evidence.get('title')
    if isinstance(detail, str) and detail:
        st.write(detail)
    if evidence.get('sound_description'):
        st.write(evidence['sound_description'])
    for note in evidence.get('uncertainty', []):
        st.caption('识别限制：' + note)
    url = evidence.get('url')
    if isinstance(url, str) and url.startswith(('https://', 'http://')):
        st.link_button('查看来源', url)


def show_video_analysis(state, platform, *, location):
    """Render the full report only in the dedicated analysis section."""
    from evaluation_agent.video_review.models import DIMENSIONS
    video = state.videos[platform]
    review = state.video_reviews.get(platform, {})
    if review.get('video_path') != video['path']:
        review = {}
    result = review.get('result')
    st.markdown('### 成片分析')
    if result and result.get('status') == 'complete':
        st.success('视频理解和分析报告已完成')
    else:
        button = '重试分析' if review else '分析此成片'
        if st.button(button, key=f'review_{location}_{state.job_id}_{platform}'):
            execute_video_review(state, platform)
            st.rerun()
    if not result:
        st.info(review.get('error') or '尚未完成分析；视频可直接播放和下载。')
        return

    coverage = result.get('coverage', {})
    st.caption(f"画面片段 {coverage.get('visual_chunks_read', 0)}/{coverage.get('expected_chunks', 0)}；"
               f"音频片段 {coverage.get('audio_chunks_read', 0)}/{coverage.get('audio_chunks_expected', 0)}。"
               '片段读取成功不代表识别完全准确。')
    if result.get('api_error'):
        st.warning(result['api_error']['message'])
    if result['status'] != 'complete':
        missing = [label for key, label in DIMENSIONS.items() if key not in result.get('dimensions', {})]
        st.warning(
            f'分析完成 {len(result.get("dimensions", {}))}/{len(DIMENSIONS)} 项'
            + ('；未完成：' + '、'.join(missing) if missing else '；部分画面或音频读取尚未完成')
            + '。已成功的结果保留，视频可以正常播放和下载。'
        )
        failures = [note for note in result.get('limitations', [])
                    if '未完成：' in note or '调用上限' in note or '输出校验' in note]
        if failures:
            for note in failures:
                if 'ValueError' in note or 'ValidationError' in note:
                    st.caption('未完成原因：' + note.replace('ValueError', '模型输出未通过格式或依据校验')
                               .replace('ValidationError', '模型输出格式不符合要求'))
                else:
                    st.caption('未完成原因：' + note)
    if result.get('overall'):
        st.markdown('**总体判断**')
        st.write(result['overall'])
    for key, finding in result.get('dimensions', {}).items():
        st.markdown('**' + DIMENSIONS.get(key, key) + '**')
        st.write(finding['conclusion'])
        st.caption('判断性质：' + finding['nature'])
        if finding.get('uncertainty'):
            st.caption('不确定性：' + finding['uncertainty'])
        with st.expander('查看依据 · ' + DIMENSIONS.get(key, key)):
            for evidence_id in finding['evidence_ids']:
                show_review_evidence(result['evidence'][evidence_id])
    for title, key in [('主要优势', 'strengths'), ('限制与未完成项', 'limitations')]:
        if result.get(key):
            with st.expander(title):
                for item in result[key]:
                    st.write('• ' + item)
    with st.expander('画面与声音识别记录'):
        for evidence in result['evidence'].values():
            if evidence['kind'] in {'video_observation', 'audio_observation'}:
                show_review_evidence(evidence)
    directory = Path(review['directory'])
    for filename, label, mime in [('analysis_report.md', '下载文字报告', 'text/markdown'),
                                  ('analysis_report.json', '下载结构化报告', 'application/json')]:
        path = directory / filename
        if path.is_file():
            st.download_button(label, path.read_bytes(), file_name=f'{platform}_{filename}', mime=mime,
                               key=f'{location}_{filename}_{state.job_id}_{platform}')


def show_evaluation(state):
    st.caption('成片观察、分析依据与报告下载')
    st.caption('各平台成片的分析、依据与报告统一展示在这里。播放量与爆款概率预测尚未启用。')
    if not state or not state.videos:
        st.info('请先生成某个平台的视频，完成后将在这里展示对应成片的分析。')
        return
    for platform in state.videos:
        with st.container(border=True):
            st.markdown('### ' + NAMES[platform] + '成片')
            video = state.videos[platform]
            if video.pop('review_pending', False):
                execute_video_review(state, platform)
            show_video_analysis(state, platform, location='evaluation')


def execute_video_review(state, platform):
    """Wait with visible progress; worker callbacks never invoke Streamlit."""
    messages = Queue()
    started = time.monotonic()
    with st.status('正在理解成片，已生成的视频仍然保留……', expanded=True) as status:
        detail = st.empty()
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(run_video_review, state, platform, messages.put)
                latest = '准备画面与原始音轨'
                while not future.done():
                    try:
                        while True:
                            latest = messages.get_nowait()
                    except Empty:
                        pass
                    detail.write(f'{latest} · 已等待 {int(time.monotonic() - started)} 秒')
                    wait([future], timeout=1)
                result = future.result()
            if result['status'] == 'complete':
                status.update(label='成片理解与分析报告已生成；识别结果仍有模型局限', state='complete')
            else:
                message = result.get('api_error', {}).get('message') or '分析未全部完成，成功部分已保存，可在本区查看未完成项并重试。'
                detail.warning(message)
                status.update(label='分析部分完成或未完成；视频仍可下载', state='error')
        except Exception:
            LOGGER.exception('成片分析未完成，任务=%s，平台=%s', state.job_id, platform)
            detail.warning(state.video_reviews.get(platform, {}).get('error', '分析未完成，原视频仍然保留。'))
            status.update(label='分析未完成，原视频仍然保留', state='error')


def show_platform(platform, state):
    name = NAMES[platform]
    if not state or not state.adaptations:
        st.info(f'完成平台适配后，这里将展示{name}文案与分镜。')
        st.button(f'生成{name}视频', disabled=True, key=f'pending_{platform}')
        return
    data = state.adaptations['platforms'][platform]
    copy_column, video_column = st.columns([1.65, 1], gap='large')
    with copy_column:
        with st.container(border=True, key=f'ui_copy_{platform}'):
            st.markdown(f'<div class="ui-card-kicker">{escape(name)}版本 · 发布文案与分镜</div>', unsafe_allow_html=True)
            st.subheader(data['title'])
            st.write(data['body'])
            st.write('　'.join(data['hashtags']))
            st.caption(f"画幅 {data['aspect_ratio']} · 脚本参考时长 {data['total_duration']} 秒")
            st.caption('将自动生成配音并对齐画面与字幕。' if tts_enabled() else '静音字幕视频')
            show_segments(data['segments'])
    with video_column:
        with st.container(border=True, key=f'ui_video_{platform}'):
            st.markdown('<div class="ui-card-title">视频预览与制作</div>', unsafe_allow_html=True)
            preview_slot = st.empty()
            if not state.videos.get(platform) or not Path(state.videos[platform]['path']).is_file():
                preview_slot.markdown(
                    '<div class="ui-video-empty"><div class="ui-play-symbol">▷</div><strong>成片将在这里展示</strong>'
                    '<p>制作完成后，可直接预览和下载。</p></div>', unsafe_allow_html=True,
                )
            slot = st.empty()

            allow_generate = (
                    not config.DEV_MODE
                    or config.DEV_STAGE == "video"
            )

            if st.button(
                    f'生成{name}视频',
                    type='primary',
                    key=f'video_{state.job_id}_{platform}',
                    disabled=not allow_generate,
            ):
                state.stages['video'] = ('running', f'正在制作{name}视频……')
                render_stages(state)
                meter = slot.progress(0.0, text='正在检查后台素材……')
                try:
                    output = config.GENERATED_DIR / state.job_id / f'{platform}_{uuid4().hex[:8]}.mp4'
                    path, _ids, notices = generate_platform_video(
                        state.research, state.adaptations, platform,
                        assets_base_dir=state.assets_base_dir, output_path=output,
                        target_duration_seconds=(state.creation_request or {}).get('duration_seconds'),
                        on_progress=lambda value, text: meter.progress(value, text=text))
                    report=json.loads(path.with_suffix('.render.json').read_text(encoding='utf-8'))
                    state.videos[platform] = {'path': str(path), 'substituted': bool(notices),
                        'duration_seconds':report['duration_seconds'],'audio':report.get('audio','silent')}
                    state.video_reviews.pop(platform, None)
                    state.videos[platform]['review_pending'] = config.VIDEO_REVIEW_AUTO
                    for notice in notices:
                        LOGGER.info('素材替代：%s', notice)
                    state.stages['video'] = ('complete', f'{name}视频已完成，可继续制作其他平台')
                    meter.empty()
                    st.success(f'{name}视频已生成')
                except TTSError as exc:
                    LOGGER.warning('配音未完成，任务=%s，平台=%s：%s',state.job_id,platform,exc)
                    meter.empty()
                    state.stages['video'] = ('error', f'{name}配音或合成未完成，可重试')
                    st.error(str(exc))
                except RequestValidationError as exc:
                    meter.empty()
                    state.stages['video'] = ('error', f'{name}脚本时长不符合本次要求')
                    st.error(str(exc))
                except Exception:
                    LOGGER.exception('视频制作失败，任务=%s，平台=%s', state.job_id, platform)
                    meter.empty()
                    state.stages['video'] = ('error', f'{name}视频暂未生成，可重试')
                    st.error('视频暂时无法生成。请维护者检查后台素材与依赖后重试；脚本和其他平台已完成的视频仍然保留。')
                render_stages(state)
            video = state.videos.get(platform)
            if video and Path(video['path']).is_file():
                video_bytes = Path(video['path']).read_bytes()
                preview_slot.video(video_bytes, format='video/mp4')
                seconds=video.get('duration_seconds')
                if seconds is not None:
                    mode='含中文配音' if video.get('audio')=='tts' else '静音字幕视频'
                    st.caption(f'成片实际时长 {seconds:g} 秒 · {mode}')
                if video['substituted']:
                    st.caption('部分分镜已使用相似或重复画面替代。')
                st.download_button(f'下载{name}视频', data=video_bytes, file_name=f'{platform}.mp4',
                    mime='video/mp4', key=f'download_{state.job_id}_{platform}')
                st.markdown('<a href="#section-analysis">查看成片分析与报告 ↓</a>', unsafe_allow_html=True)

fixture_context = None
if config.DEV_MODE:
    if config.DEV_STAGE != 'research':
        try:
            fixture_context = load_dev_form_context()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            fixture_context = unavailable_dev_context(exc)
    context_identity = fixture_context.identity if fixture_context else 'research'
    if st.session_state.get('_dev_page_context') != context_identity:
        st.session_state.pop('workflow', None)
    st.session_state['_dev_page_context'] = context_identity
elif st.session_state.pop('_dev_page_context', None) is not None:
    st.session_state.pop('workflow', None)

sidebar_task_slot = render_sidebar()
render_hero()

with st.container(key='ui_section_create'):
    st.markdown('<div id="section-create" class="ui-anchor"></div>', unsafe_allow_html=True)
    section_heading('01', '创作需求', '选择地点与视频规格，再补充你的表达偏好。')
    if not config.DEV_MODE and config.PIPELINE_MODE == "local":
        if config.USE_REAL_C_IN_LOCAL:
            st.warning(
                "联调模式：资料与候选脚本使用后台预置数据；"
                "测评与平台适配会真实执行。"
                "本次输入会作为测评要求，不会重新搜集资料或策划候选脚本。"
            )
        else:
            st.warning(
                "本地联调模式：使用后台预置资料与脚本，"
                "不会根据本次输入重新搜集或策划。"
            )
    if config.DEV_MODE:
        stage_names = {
            "research": "A 资料搜集",
            "planning": "B 脚本策划",
            "evaluation": "C 测评",
            "adaptation": "D 平台适配",
            "video": "视频制作",
        }

        st.warning(
            "开发测试模式：仅真实运行 "
            + stage_names.get(config.DEV_STAGE, config.DEV_STAGE)
            + ("。填写采集对象后开始测试。" if config.DEV_STAGE == 'research'
               else "。下方已自动读取固定档案，不执行其他阶段。")
        )
    creation_request = None
    submitted, creation_request = render_creation_form(
        fixture=fixture_context,
        research_only=config.DEV_MODE and config.DEV_STAGE == 'research',
    )
    prompt = (fixture_context.prompt if fixture_context is not None
              else creation_request.to_prompt() if creation_request else '')
with st.container(key='ui_section_progress'):
    st.markdown('<div id="section-progress" class="ui-anchor"></div>', unsafe_allow_html=True)
    section_heading('02', '任务进度', '每个阶段的真实执行状态，都会在这里更新。')
    columns = st.columns(5)
    slots = {stage: col.empty() for stage, col in zip(STAGES, columns)}
    progress_slot = st.empty()


def render_stages(state):
    symbols = {'pending': '○', 'running': '●', 'complete': '✓', 'waiting': '◷', 'skipped': '—', 'error': '!'}
    for stage in STAGES:
        status, message = state.stages[stage] if state else ('pending', '等待开始')
        slots[stage].markdown(
            f'<div class="stage stage-{status}"><div class="stage-label">{symbols[status]} {STAGE_NAMES[stage]}</div>'
            f'<div class="stage-detail">{escape(message)}</div></div>', unsafe_allow_html=True)
    done = sum(status == 'complete' for status, _ in state.stages.values()) if state else 0
    display_total = max(1, sum(status != 'skipped' for status, _ in state.stages.values())) if state else len(STAGES)
    progress_slot.progress(min(done / display_total, 1.0), text=f'本次已完成 {done} / {display_total} 个执行阶段')
    sidebar_task_slot.markdown(sidebar_status(state), unsafe_allow_html=True)


state = st.session_state.get('workflow')
render_stages(state)
if submitted:
    if not prompt.strip():
        if config.DEV_MODE:
            st.warning('请先检查并补全上方表单，再开始测试。')
    else:
        state = WorkflowState(
            prompt=prompt.strip(),
            creation_request=creation_request.to_dict() if creation_request else None,
        )
        st.session_state['workflow'] = state
        render_stages(state)
        try:
            # 【前端连接后台】实际团队调用在 workflow.py，A/B/C 接口在 team_interfaces.py。
            run_content_workflow(state, lambda *_event: render_stages(state))

            if config.DEV_MODE:
                st.success("指定阶段测试完成，后续阶段未自动执行。")
            else:
                st.success(
                    f"脚本与 {len(PLATFORM_SPECS)} 个平台版本已就绪，请选择平台制作视频。"
                )
        except IntegrationPending as exc:
            st.info(str(exc))
        except RequestValidationError as exc:
            st.error(str(exc))
        except Exception:
            LOGGER.exception('内容工作流失败，任务=%s', state.job_id)
            st.error('当前创作步骤暂未完成，请稍后重试或联系维护者。已完成的结果会保留。')

with st.container(key='ui_section_script'):
    st.markdown('<div id="section-script" class="ui-anchor"></div>', unsafe_allow_html=True)
    section_heading('03', '资料与脚本', '查看本次资料与脚本，展开分镜了解旁白、字幕和画面。')
    st.subheader('筛选后的脚本')
    if state and state.evaluated:
        script = state.evaluated['candidates'][0]['script']
        st.markdown('#### ' + script['title'])
        if script.get('hook'):
            st.write('开场钩子：' + script['hook'])
        st.caption(f"总时长 {script['total_duration']} 秒 · {len(script['segments'])} 个分镜")
        show_segments(script['segments'])
    elif config.DEV_MODE and config.DEV_STAGE == "planning" and state and state.candidates:
        st.info("以下是 B 生成的候选脚本；本次没有调用 C 筛选。")
        for candidate in state.candidates.get("candidates", []):
            st.markdown(f"#### {candidate.get('candidate_id')} · {candidate.get('angle', '')}")
            script = candidate.get("script", {})
            st.markdown("**" + script.get("title", "未命名脚本") + "**")
            show_segments(script.get("segments", []))
    else:
        st.info('脚本筛选完成后，标题、开场钩子和分镜会显示在这里。')
    if state and state.research:
        with st.expander('参考资料'):
            references = state.research.get('reference_videos', [])
            if not references:
                st.caption('暂无参考视频记录')
            for item in references:
                st.write(item.get('title', '参考资料'))
                st.caption(item.get('topic', ''))
                url = item.get('url', '')
                if isinstance(url, str) and url.startswith(('https://', 'http://')):
                    st.link_button('查看来源', url)

with st.container(key='ui_section_platforms'):
    st.markdown('<div id="section-platforms" class="ui-anchor"></div>', unsafe_allow_html=True)
    section_heading('04', '多平台内容', '同一份脚本，不同的平台表达。选择版本，查看文案与视频。')
    tabs = st.tabs(list(NAMES.values()))
    for tab, platform in zip(tabs, NAMES):
        with tab:
            show_platform(platform, state)

with st.container(key='ui_section_analysis'):
    st.markdown('<div id="section-analysis" class="ui-anchor"></div>', unsafe_allow_html=True)
    section_heading('05', '成片分析', '查看已有成片的分析结果、判断依据和可下载报告。')
    show_evaluation(state)

# Static, developer-owned navigation script. It never sends events to Python.
st.html(
    '<script>' + (UI_DIR / 'navigation.js').read_text(encoding='utf-8') + '</script>',
    unsafe_allow_javascript=True,
)
