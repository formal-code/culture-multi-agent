"""Structured creation requirements shared by the page and agent handoffs."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re

from platform_config import PLATFORM_SPECS


PURPOSES = ("景区介绍", "文化科普", "旅行分享", "游览攻略")
AUDIENCES = ("大众游客", "年轻游客", "亲子家庭", "文化爱好者", "中老年游客")
STYLES = ("自然亲切", "轻松活泼", "文化讲解", "诗意抒情")
CONTENT_FOCUS = ("自然风光", "历史文化", "建筑特色", "民俗非遗", "美食", "游览信息")
STYLE_GUIDANCE = {
    "自然亲切": "语言自然易懂，表达亲切，减少空泛宣传。",
    "轻松活泼": "表达轻快、有趣，使用简洁口语，不夸大事实。",
    "文化讲解": "讲解清楚，文化信息须有来源，生僻词作简短解释。",
    "诗意抒情": "语言有画面感，适度抒情，不编造历史故事或画面。",
}


class RequestValidationError(ValueError):
    """A requirement error that can be shown before any external call."""


_DURATION_TEXT = re.compile(
    r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+|半)"
    r"\s*(?:个\s*)?(?:半\s*)?"
    r"(?:小时|钟头|分钟|分(?=半|[0-9零〇一二两三四五六七八九十]|\s*(?:$|[，。；,;]))|"
    r"秒钟|秒|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?![a-z])"
    r"|[一二三四1234]?刻钟|\d{1,2}[:：]\d{2}", re.IGNORECASE,
)


@dataclass(frozen=True)
class CreationRequest:
    province: str = "山东省"
    city: str = "聊城市"
    spot: str = "聊城东昌湖"
    duration_seconds: int = 30
    purpose: str = "景区介绍"
    audience: str = "大众游客"
    style: str = "自然亲切"
    content_focus: tuple[str, ...] = ("自然风光",)
    emphasis: str = ""
    highlights: str = ""
    exclusions: str = ""
    notes: str = ""

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise RequestValidationError("创作需求格式不正确，请重新填写。")
        values = dict(value)
        if "content_focus" in values:
            if not isinstance(values["content_focus"], (list, tuple)):
                raise RequestValidationError("内容重点请选择列表中的选项。")
            values["content_focus"] = tuple(values["content_focus"])
        for key, item in values.items():
            if isinstance(item, str):
                values[key] = item.strip()
        try:
            request = cls(**values)
        except TypeError as exc:
            raise RequestValidationError("创作需求字段不正确，请重新填写。") from exc
        request.validate()
        return request

    def validate(self):
        if self.province != "山东省" or self.city != "聊城市":
            raise RequestValidationError("当前支持山东省聊城市，请选择已支持的地区。")
        if not isinstance(self.spot, str) or not self.spot.strip():
            raise RequestValidationError("请填写目标景区或文化对象。")
        if len(self.spot) > 80:
            raise RequestValidationError("目标景区或文化对象请控制在80字以内。")
        if type(self.duration_seconds) is not int or not 15 <= self.duration_seconds <= 180:
            raise RequestValidationError("视频总时长请输入15至180之间的整数秒。")
        for field, options, label in (
            (self.purpose, PURPOSES, "创作目的"),
            (self.audience, AUDIENCES, "主要受众"),
            (self.style, STYLES, "视频风格"),
        ):
            if field not in options:
                raise RequestValidationError(f"{label}请选择列表中的选项。")
        if (
            not isinstance(self.content_focus, tuple)
            or len(self.content_focus) > 3
            or any(item not in CONTENT_FOCUS for item in self.content_focus)
            or len(set(self.content_focus)) != len(self.content_focus)
        ):
            raise RequestValidationError("内容重点最多选择3项，且不能重复。")
        for label, value, limit in (
            ("本次重点", self.emphasis, 80),
            ("希望突出", self.highlights, 150),
            ("避免出现", self.exclusions, 150),
            ("其他说明", self.notes, 150),
        ):
            if not isinstance(value, str) or len(value) > limit:
                raise RequestValidationError(f"{label}请控制在{limit}字以内。")
            if _DURATION_TEXT.search(value):
                raise RequestValidationError(
                    f"“{label}”中包含时间写法。视频时长请仅在“视频总时长”设置；"
                    "其他时间信息请暂时移除此处，避免与成片时长混淆。"
                )
        if len(self.to_prompt()) > 1600:
            raise RequestValidationError("补充要求过长，请精简后再开始创作。")

    def to_dict(self):
        result = asdict(self)
        result["content_focus"] = list(self.content_focus)
        return result

    def to_prompt(self):
        lines = [
            f"创作地点：{self.province}，{self.city}。",
            f"目标景区或文化对象：{self.spot}。",
            f"视频总时长：严格{self.duration_seconds}秒，分镜合计必须一致。",
            f"创作目的：{self.purpose}。",
            f"主要受众：{self.audience}。",
            f"表达风格：{self.style}。{STYLE_GUIDANCE.get(self.style, '')}",
        ]
        if self.content_focus:
            lines.append("内容重点：" + "、".join(self.content_focus) + "。")
        for label, value in (("本次重点", self.emphasis), ("希望突出", self.highlights),
                             ("避免出现", self.exclusions), ("其他说明", self.notes)):
            if value:
                lines.append(f"{label}：{value}")
        lines.append("仅使用实际素材与有来源的信息，不编造地点、历史或服务信息。")
        return "\n".join(lines)

    def to_evaluation_brief(self):
        # C uses a strict schema, so keep presentation-specific fields in the goal.
        return {
            "spot_name": self.spot,
            "city": self.city,
            "province": self.province,
            "target_audience": self.audience,
            "communication_goal": self.to_prompt(),
            "target_platforms": list(PLATFORM_SPECS),
            "target_duration_sec": self.duration_seconds,
        }


def validate_script_duration(script, expected, *, label="脚本"):
    if not isinstance(script, dict):
        raise RequestValidationError(f"{label}缺少有效脚本。")
    segments = script.get("segments")
    if (
        type(script.get("total_duration")) is not int
        or script["total_duration"] != expected
        or not isinstance(segments, list)
        or not segments
        or any(not isinstance(s, dict) or type(s.get("duration")) is not int
               or s["duration"] <= 0 for s in segments)
        or sum(s["duration"] for s in segments) != expected
    ):
        raise RequestValidationError(
            f"{label}不符合本次{expected}秒的要求，已停止后续执行，请重新生成。"
        )
