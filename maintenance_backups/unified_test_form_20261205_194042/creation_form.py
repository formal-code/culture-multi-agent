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


def render_creation_form():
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
                              index=1, horizontal=True, key="req_duration_preset")
            if preset == "自定义":
                seconds = st.number_input("自定义时长（秒）", min_value=15, max_value=180,
                                          value=30, step=1, key="req_duration_custom")
            else:
                seconds = int(preset.removesuffix("秒"))
            st.markdown(
                f'<div class="ui-duration-target">当前目标：<strong>{seconds} 秒</strong>'
                '<span>成片按目标时长校验</span></div>', unsafe_allow_html=True,
            )
            st.caption("支持15至180秒。自定义仅填写整数秒。")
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
                purpose = st.selectbox("创作目的", PURPOSES, key="req_purpose")
            with audience_col:
                audience = st.selectbox("主要受众", AUDIENCES, key="req_audience")
            style = st.selectbox("视频风格", STYLES, key="req_style")
            st.caption("影响文案与叙述，具体画面以实际素材为准。")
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
            submitted = st.button("开始创作", type="primary", use_container_width=True,
                                  key="creation_submit")
    return submitted, request
