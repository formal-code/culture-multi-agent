"""Creation form only; agent execution remains in the existing workflow."""
from html import escape

import streamlit as st

from creation_request import (
    AUDIENCES, CONTENT_FOCUS, PURPOSES, STYLES,
    CreationRequest, RequestValidationError,
)
from platform_config import PLATFORM_SPECS


def _heading(number, title, description):
    st.markdown(
        f'<div class="ui-request-heading"><span>{number}</span><strong>{title}</strong></div>'
        f'<p class="ui-request-description">{description}</p>', unsafe_allow_html=True,
    )


def render_creation_form(*, fixture=None, research_only=False):
    if fixture is not None:
        return _render_fixture_form(fixture)
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True, key="ui_req_location"):
            _heading("01", "创作地点", "选择本次视频介绍的地区和景区。")
            province_col, city_col = st.columns(2)
            with province_col:
                province = st.selectbox("目标省份", ("山东省",), key="req_province")
            with city_col:
                city = st.selectbox("目标城市", ("聊城市",), key="req_city")
            st.caption("当前支持山东省聊城市，其他地区将逐步开放。")
            spot = st.text_input("目标景区 / 文化对象 *", value="聊城东昌湖",
                                 max_chars=80, key="req_spot",
                                 placeholder="例如：东昌湖、光岳楼、运河文化")
            emphasis = st.text_input("本次重点 · 选填", max_chars=80, key="req_emphasis",
                                     placeholder="例如：湖景、古城建筑、运河文化")
    with right:
        with st.container(border=True, key="ui_req_spec"):
            _heading("02", "视频规格", "用明确的数字设置时长，避免理解偏差。")
            preset = st.radio("视频总时长", ("15秒", "30秒", "60秒", "90秒", "自定义"),
                              index=1, horizontal=True, key="req_duration_preset", disabled=research_only)
            if preset == "自定义":
                seconds = st.number_input("自定义时长（秒）", min_value=15, max_value=180,
                                          value=30, step=1, key="req_duration_custom", disabled=research_only)
            else:
                seconds = int(preset.removesuffix("秒"))
            st.markdown(
                f'<div class="ui-duration-target">当前目标：<strong>{seconds} 秒</strong>'
                '<span>成片按目标时长校验</span></div>', unsafe_allow_html=True,
            )
            st.caption("本次只搜集资料，不生成视频；时长暂不生效。" if research_only
                       else "支持15至180秒。自定义仅填写整数秒。")
            st.markdown("**适配平台**")
            tags = "".join(f'<span>{escape(spec["name"])}</span>' for spec in PLATFORM_SPECS.values())
            st.markdown(f'<div class="ui-platform-tags">{tags}</div>', unsafe_allow_html=True)
            st.caption("先完成五平台文案适配，再选择平台制作视频；画幅按平台自动确定。")
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True, key="ui_req_expression"):
            _heading("03", "表达方式与受众", "让内容更贴近你希望打动的人。")
            purpose_col, audience_col = st.columns(2)
            with purpose_col:
                purpose = st.selectbox("创作目的", PURPOSES, key="req_purpose", disabled=research_only)
            with audience_col:
                audience = st.selectbox("主要受众", AUDIENCES, key="req_audience", disabled=research_only)
            style = st.selectbox("视频风格", STYLES, key="req_style", disabled=research_only)
            st.caption("本次只搜集资料，不执行脚本策划和风格适配。" if research_only
                       else "影响文案与叙述，具体画面以实际素材为准。")
            focus = st.multiselect("内容重点 · 最多3项", CONTENT_FOCUS,
                                   default=["自然风光"], max_selections=3, key="req_focus")
    with right:
        with st.container(border=True, key="ui_req_additional"):
            _heading("04", "补充要求", "选填。没有特殊要求，可以直接跳过。")
            highlights = st.text_input("希望突出", max_chars=150, key="req_highlights",
                                       placeholder="例如：重点介绍湖景与古城建筑的关系")
            exclusions = st.text_input("避免出现", max_chars=150, key="req_exclusions",
                                       placeholder="例如：不写门票价格，不使用夸张宣传词")
            notes = st.text_area("其他说明", max_chars=150, height=90, key="req_notes",
                                 placeholder="例如：语言通俗，减少生僻词")
            st.caption("视频时长请只在“视频规格”设置，补充要求中不再填写时间。")

    request = None
    error = None
    try:
        request = CreationRequest.from_dict({
            "province": province, "city": city, "spot": spot,
            "duration_seconds": seconds, "purpose": purpose, "audience": audience,
            "style": style, "content_focus": focus, "emphasis": emphasis,
            "highlights": highlights, "exclusions": exclusions, "notes": notes,
        })
    except RequestValidationError as exc:
        error = str(exc)

    with st.container(border=True, key="ui_req_confirmation"):
        _heading("05", "确认本次需求", "以下内容将作为本次创作的统一要求。")
        if request:
            items = (
                ("创作地点", f"{request.province} · {request.city} · {request.spot}"),
                ("视频时长", f"{request.duration_seconds} 秒"),
                ("受众 / 风格", f"{request.audience} · {request.style}"),
            )
            summary = "".join(
                f'<div><small>{label}</small><strong>{escape(value)}</strong></div>'
                for label, value in items
            )
            st.markdown(f'<div class="ui-request-summary">{summary}</div>', unsafe_allow_html=True)
            st.caption("创作目的：" + request.purpose + "；内容重点："
                       + ("、".join(request.content_focus) or "按实际素材确定"))
            if any((request.emphasis, request.highlights, request.exclusions, request.notes)):
                with st.expander("查看本次补充要求"):
                    for label, value in (("本次重点", request.emphasis), ("希望突出", request.highlights),
                                         ("避免出现", request.exclusions), ("其他说明", request.notes)):
                        if value:
                            st.write(f"{label}：{value}")
        else:
            st.error(error)
        note_col, button_col = st.columns([2, 1])
        with note_col:
            st.caption("默认值可直接使用。修改表单不会改变上一任务已生成的结果。")
        with button_col:
            submitted = st.button("开始本次测试" if research_only else "开始创作", type="primary", use_container_width=True,
                                  key="creation_submit")
    return submitted, request


def _render_fixture_form(fixture):
    """Same five cards, with values from the validated fixture, never production defaults."""
    key = "dev_" + fixture.identity[:16]

    def fixed_select(label, value, name):
        return st.selectbox(label, [value], disabled=True, key=f"{key}_{name}")

    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True, key="ui_req_location"):
            _heading("01", "创作地点", "本次复用固定档案中的资料与主题。")
            province_col, city_col = st.columns(2)
            with province_col:
                fixed_select("目标省份", fixture.province, "province")
            with city_col:
                fixed_select("目标城市", fixture.city, "city")
            st.caption("未记录的地点不作推定；混合素材不视为来自同一景区。")
            st.text_input("目标景区 / 文化对象 *", value=fixture.topic, disabled=True, key=f"{key}_spot")
            st.text_input("本次重点 · 选填", value="沿用档案原始要求", disabled=True, key=f"{key}_emphasis")
    with right:
        with st.container(border=True, key="ui_req_spec"):
            _heading("02", "视频规格", "显示本阶段实际使用的时长，不重新生成上游脚本。")
            if len(fixture.durations) == 1:
                st.number_input("视频总时长（秒）", value=fixture.durations[0],
                                disabled=True, key=f"{key}_duration")
            else:
                st.text_input("视频总时长", value=fixture.duration_label, disabled=True, key=f"{key}_duration")
            st.markdown(
                '<div class="ui-duration-target">档案时长：<strong>'
                + escape(fixture.duration_label) + '</strong><span>固定输入 · 不可编辑</span></div>',
                unsafe_allow_html=True,
            )
            if fixture.stage == "video":
                fixed_select("本次测试平台", PLATFORM_SPECS[fixture.platform]["name"] if fixture.platform else "未配置",
                             "platform")
                st.caption("只制作该平台的视频。要改变时长，请先准备对应时长的适配档案。")
            elif fixture.stage == "adaptation":
                st.markdown("**适配平台**")
                tags = "".join(f'<span>{escape(spec["name"])}</span>' for spec in PLATFORM_SPECS.values())
                st.markdown(f'<div class="ui-platform-tags">{tags}</div>', unsafe_allow_html=True)
                st.caption("只运行D适配；沿用选中脚本的分镜时长，不生成成片。")
            else:
                st.caption("本次不生成成片，其他阶段不自动执行。")
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True, key="ui_req_expression"):
            _heading("03", "表达方式与受众", "保持固定档案原有要求，避免测试输入发生变化。")
            fixed_select("创作目的", "固定档案阶段测试", "purpose")
            fixed_select("主要受众", fixture.audience, "audience")
            fixed_select("视频风格", fixture.style, "style")
            st.text_input("内容重点", value="沿用档案原始要求", disabled=True, key=f"{key}_focus")
    with right:
        with st.container(border=True, key="ui_req_additional"):
            _heading("04", "补充要求", "原始要求自动读取，与后台档案校验保持一致。")
            st.text_area("档案原始创作要求", value=fixture.prompt, height=180,
                         disabled=True, key=f"{key}_prompt")
            st.caption("此处仅展示档案内容。修改测试需求需准备新的档案，不会覆盖原档案。")
    with st.container(border=True, key="ui_req_confirmation"):
        _heading("05", "确认本次需求", "开始一次独立测试，页面只显示本轮进度与结果。")
        if fixture.error:
            st.error("测试档案未就绪：" + fixture.error)
        else:
            items = (("测试主题", fixture.topic), ("档案时长", fixture.duration_label),
                     ("本次阶段", fixture.stage_label))
            summary = "".join(
                f'<div><small>{label}</small><strong>{escape(value)}</strong></div>' for label, value in items
            )
            st.markdown(f'<div class="ui-request-summary">{summary}</div>', unsafe_allow_html=True)
        note_col, button_col = st.columns([2, 1])
        with note_col:
            st.caption("开始测试会重置页面进度与结果；以前保存在磁盘上的文件仍然保留。")
        with button_col:
            submitted = st.button("开始本次测试", type="primary", use_container_width=True,
                                  key="creation_submit", disabled=bool(fixture.error))
    return submitted, None
