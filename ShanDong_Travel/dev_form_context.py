"""Read-only view of the exact upstream fixture used by a single-stage test."""
from dataclasses import dataclass
import hashlib
import json

import app_config as config
from dev_workflow import load_fixture, read_json
from platform_config import PLATFORM_SPECS


STAGE_LABELS = {
    "research": "A 资料搜集", "planning": "B 脚本策划", "evaluation": "C 测评",
    "adaptation": "D 平台适配", "video": "视频制作",
}


@dataclass(frozen=True)
class DevFormContext:
    stage: str
    identity: str
    prompt: str = ""
    topic: str = "测试档案未就绪"
    province: str = "档案未注明省份"
    city: str = "档案未注明城市"
    audience: str = "档案未单独记录，沿用原始要求"
    style: str = "档案未单独记录，沿用原始要求"
    durations: tuple[int, ...] = ()
    platform: str = ""
    error: str = ""

    @property
    def stage_label(self):
        return STAGE_LABELS.get(self.stage, self.stage)

    @property
    def duration_label(self):
        return "、".join(str(value) for value in self.durations) + " 秒" if self.durations else "档案未记录"


def load_dev_form_context():
    stage = config.DEV_STAGE
    if stage not in {"planning", "evaluation", "adaptation", "video"}:
        raise ValueError("测试阶段请选择 research、planning、evaluation、adaptation 或 video")
    root = config.DEV_FIXTURE_DIR
    if root is None or not root.is_dir():
        raise ValueError("请配置有效的 TRAVEL_FIXTURE_DIR 后重启测试服务。")
    manifest = read_json(root / "manifest.json")
    prompt = manifest.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("测试档案缺少非空的原始创作要求。")

    brief = {}
    if stage == "planning":
        from dev_ab_workflow import _load_b_fixture
        from team_ab_worker import extract_target_duration
        _, manifest, research, _ = _load_b_fixture(prompt)
        # The B-only runner still uses the fixture's exact original request.
        durations = (extract_target_duration(prompt)[0],)
    else:
        _, manifest, data = load_fixture(prompt, stage)
        research = data["research"]
        if stage == "evaluation":
            brief = data["candidates"].get("brief") or {}
            durations = tuple(sorted({row["script"]["total_duration"]
                                      for row in data["candidates"]["candidates"]}))
        elif stage == "adaptation":
            brief = data["selected"].get("brief") or {}
            durations = (data["selected"]["candidates"][0]["script"]["total_duration"],)
        else:
            if config.DEV_PLATFORM not in PLATFORM_SPECS:
                raise ValueError("TRAVEL_DEV_PLATFORM 不支持，请选择项目已配置的平台。")
            durations = (data["adaptations"]["platforms"][config.DEV_PLATFORM]["total_duration"],)
    identity = hashlib.sha256(json.dumps({
        "root": str(root.resolve()), "manifest": manifest, "stage": stage,
        "platform": config.DEV_PLATFORM if stage == "video" else "", "durations": durations,
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return DevFormContext(
        stage=stage, identity=identity, prompt=prompt,
        topic=manifest.get("topic") or brief.get("spot_name") or "固定档案测试",
        province=brief.get("province") or research.get("province") or "档案未注明省份",
        city=brief.get("city") or research.get("city") or "档案未注明城市",
        audience=brief.get("target_audience") or "档案未单独记录，沿用原始要求",
        durations=durations, platform=config.DEV_PLATFORM if stage == "video" else "",
    )


def unavailable_dev_context(error):
    identity = hashlib.sha256(
        f"{config.DEV_STAGE}|{config.DEV_FIXTURE_DIR}|{config.DEV_PLATFORM}|{error}".encode("utf-8")
    ).hexdigest()
    return DevFormContext(stage=config.DEV_STAGE, identity=identity, error=str(error))
