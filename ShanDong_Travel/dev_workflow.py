"""开发阶段执行器：复用固定上游输入，只真实执行指定阶段。"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from platform_config import PLATFORM_SPECS
import app_config as config
import team_interfaces as team
from integrated_agent import (
    _assemble_output,
    _validate_inputs,
    create_dashscope_model_call,
    generate_adaptations,
)
from script_adapter import normalize_selected_script


STAGES = {
    "evaluation": "C 测评",
    "adaptation": "D 平台适配",
    "video": "视频制作",
}

REQUIRED = {
    "evaluation": ("research", "candidates"),
    "adaptation": ("research", "selected"),
    "video": ("research", "adaptations"),
}

PLATFORMS = set(PLATFORM_SPECS)


def read_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON 顶层必须为对象：{Path(path).name}")
    return data


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def local_file(root, relative):
    """只允许档案目录内真实存在的相对文件路径。"""
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError("档案文件路径不能为空")

    relative_path = Path(relative.replace("\\", "/"))

    if relative_path.is_absolute() or relative_path.drive or ":" in relative:
        raise ValueError(f"档案路径必须是相对路径：{relative}")

    root = Path(root).resolve()
    target = (root / relative_path).resolve()

    if not target.is_relative_to(root):
        raise ValueError(f"文件路径越出任务档案：{relative}")
    if not target.is_file() or target.stat().st_size == 0:
        raise ValueError(f"档案文件不存在或为空：{relative}")

    return target


def checked_file(root, relative, manifest):
    path = local_file(root, relative)
    expected = manifest.get("checksums", {}).get(relative)

    if not expected:
        raise ValueError(f"档案未登记文件摘要：{relative}")
    if sha256(path) != expected:
        raise ValueError(f"档案文件已变化，请重新确认并登记：{relative}")

    return path


def validate_assets(research, root, manifest):
    if research.get("schema_version") != "1.0":
        raise ValueError("research.schema_version 必须为 1.0")
    if not isinstance(research.get("reference_videos"), list):
        raise ValueError("research 缺少 reference_videos 数组")

    rows = research.get("media_assets")
    if not isinstance(rows, list) or not rows:
        raise ValueError("research 缺少非空 media_assets 数组")

    assets = {}

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("素材条目必须为对象")

        relative = row.get("file_path")
        checked_file(root, relative, manifest)

        if relative in assets:
            raise ValueError(f"素材路径重复：{relative}")
        if row.get("media_type") not in {"image", "video"}:
            raise ValueError(f"素材类型不支持：{relative}")

        assets[relative] = row

    return assets


def validate_segments(script, assets):
    if not isinstance(script, dict):
        raise ValueError("脚本必须为对象")

    segments = script.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("脚本缺少非空 segments")

    total = script.get("total_duration")
    if type(total) is not int or total <= 0:
        raise ValueError("脚本总时长必须为正整数")

    summed = 0
    numbers = set()

    for segment in segments:
        if not isinstance(segment, dict):
            raise ValueError("分镜必须为对象")

        no = segment.get("no")
        duration = segment.get("duration")

        if type(no) is not int or no in numbers:
            raise ValueError("分镜编号无效或重复")
        if type(duration) is not int or duration <= 0:
            raise ValueError("分镜时长必须为正整数")

        numbers.add(no)
        summed += duration

        for key in ("vo", "subtitle", "visual"):
            if not isinstance(segment.get(key), str):
                raise ValueError(f"分镜缺少有效文本：{key}")

        relative = segment.get("asset")
        if relative not in assets:
            raise ValueError(f"脚本引用档案清单外的素材：{relative}")

        if segment.get("asset_type") != assets[relative]["media_type"]:
            raise ValueError(f"脚本素材类型不一致：{relative}")

    if summed != total:
        raise ValueError("分镜时长合计与脚本总时长不一致")


def load_fixture(prompt, stage):
    root = config.DEV_FIXTURE_DIR
    if root is None or not root.is_dir():
        raise ValueError("请配置有效的 TRAVEL_FIXTURE_DIR")

    manifest = read_json(root / "manifest.json")

    if manifest.get("schema_version") != "dev-fixture-1":
        raise ValueError("任务档案版本不支持")
    if not isinstance(manifest.get("task_id"), str) or not manifest["task_id"]:
        raise ValueError("任务档案缺少 task_id")
    if manifest.get("prompt", "").strip() != prompt.strip():
        raise ValueError("页面创作要求与固定任务档案不一致")

    data = {}
    records = manifest.get("artifacts", {})

    for name in REQUIRED[stage]:
        record = records.get(name)
        if not isinstance(record, dict):
            raise ValueError(f"任务档案缺少产物登记：{name}")
        if record.get("task_id") != manifest["task_id"]:
            raise ValueError(f"产物任务编号不一致：{name}")

        path = checked_file(root, record.get("path"), manifest)
        data[name] = read_json(path)

    assets = validate_assets(data["research"], root, manifest)

    if stage == "evaluation":
        from evaluation_agent.input_adapter import parse_planner

        candidates = data["candidates"]
        parse_planner(candidates)

        if candidates.get("topic") != manifest.get("topic"):
            raise ValueError("候选脚本主题与任务档案不一致")

        rows = candidates.get("candidates")
        if not isinstance(rows, list) or not rows:
            raise ValueError("候选脚本缺少非空 candidates")

        for row in rows:
            validate_segments(row.get("script"), assets)

    elif stage == "adaptation":
        selected = normalize_selected_script(data["selected"])
        if selected.get("topic") != manifest.get("topic"):
            raise ValueError("选中脚本主题与任务档案不一致")

        _validate_inputs(data["research"], selected)
        validate_segments(selected["candidates"][0]["script"], assets)
        data["selected"] = selected

    else:
        adaptations = data["adaptations"]

        if adaptations.get("topic") != manifest.get("topic"):
            raise ValueError("平台适配主题与任务档案不一致")
        if not adaptations.get("source_candidate_id"):
            raise ValueError("平台适配结果缺少源候选编号")

        platforms = adaptations.get("platforms")
        if not isinstance(platforms, dict) or set(platforms) != PLATFORMS:
            raise ValueError(
                "平台适配必须包含全部配置平台："
                + "、".join(PLATFORM_SPECS)
            )
        for platform, content in platforms.items():
            validate_segments(content, assets)
            expected_ratio = PLATFORM_SPECS[platform]["aspect_ratio"]
            if content.get("aspect_ratio") != expected_ratio:
                raise ValueError(f"{platform} 的画幅不符合项目约定")

    return root, manifest, data


def run_dev_workflow(state, on_event, model_call=None):
    stage = config.DEV_STAGE

    if stage in {"research", "planning"}:
        from dev_ab_workflow import run_ab_workflow
        return run_ab_workflow(state, on_event)

    if stage not in STAGES:
        raise ValueError(
            "TRAVEL_DEV_STAGE 只能为 evaluation、adaptation 或 video"
        )

    output = config.DEV_OUTPUT_DIR / state.job_id

    def emit(name, status, message):
        state.stages[name] = (status, message)
        on_event(name, status, message)

    try:
        emit(stage, "running", "正在校验固定任务档案……")
        root, manifest, data = load_fixture(state.prompt, stage)

        # 新任务独立保存，绝不覆盖固定档案。
        output.mkdir(parents=True, exist_ok=False)

        state.research = deepcopy(data["research"])
        state.assets_base_dir = root

        for name in state.stages:
            if name != stage:
                emit(name, "skipped", "开发测试：本阶段未执行")

        emit(stage, "running", f"正在真实运行 {STAGES[stage]}……")

        if stage == "evaluation":
            state.candidates = deepcopy(data["candidates"])

            # C 桥接层会把输入写到 assets_base_dir。
            # 建立本轮素材镜像，避免它修改固定档案。
            import shutil

            runtime = output / "source"
            runtime.mkdir()

            for asset in state.research["media_assets"]:
                relative = asset["file_path"]
                source = local_file(root, relative)
                target = runtime / Path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

            state.assets_base_dir = runtime

            result = team.evaluate_scripts(
                state.prompt,
                state.research,
                state.candidates,
                assets_base_dir=runtime,
                on_research=lambda directory: setattr(
                    state, "research_directory", directory
                ),
            )

            state.evaluated = normalize_selected_script(result)
            _validate_inputs(state.research, state.evaluated)

            write_json(output / "selected_script.json", state.evaluated)

        elif stage == "adaptation":
            state.evaluated = deepcopy(data["selected"])

            call = model_call or create_dashscope_model_call()
            state.adaptations = generate_adaptations(
                state.research, state.evaluated, call
            )

            write_json(
                output / "platform_adaptations.json",
                state.adaptations,
            )

        else:
            from video_generator import generate_platform_video

            platform = config.DEV_PLATFORM
            if platform not in PLATFORMS:
                raise ValueError("TRAVEL_DEV_PLATFORM 不支持")

            state.adaptations = deepcopy(data["adaptations"])

            path, _, notices = generate_platform_video(
                state.research,
                state.adaptations,
                platform,
                assets_base_dir=root,
                output_path=output / f"{platform}.mp4",
                on_progress=lambda value, message: emit(
                    "video", "running", f"{value:.0%}：{message}"
                ),
            )

            report = read_json(path.with_suffix(".render.json"))

            state.videos[platform] = {
                "path": str(path),
                "substituted": bool(notices),
                "duration_seconds": report["duration_seconds"],
                "audio": report.get("audio", "silent"),
                "review_pending": False,
            }

        write_json(
            output / "run.json",
            {
                "job_id": state.job_id,
                "fixture_task_id": manifest["task_id"],
                "fixture_directory": str(root),
                "stage": stage,
                "status": "complete",
                "research_directory": state.research_directory,
            },
        )

        emit(stage, "complete", f"{STAGES[stage]} 测试完成，已停止后续流程")
        return state

    except Exception:
        emit(stage, "error", "开发测试失败，请检查错误信息与任务档案")
        raise