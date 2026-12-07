"""A/B独立进程入口。由team_ab_bridge调用，不要在Streamlit页面直接导入运行。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from platform_config import PLATFORM_SPECS
from team_ab_bridge import EVENT_PREFIX, ROOT, read_json, safe_message, write_json
from decimal import Decimal
from creation_request import CreationRequest

def emit(kind, **kwargs):
    print(EVENT_PREFIX+json.dumps({"kind": kind, **kwargs}, ensure_ascii=False), flush=True)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_a(payload):
    a_root = ROOT / "culture2"
    if not (a_root / "culture/collector.py").is_file():
        raise ValueError("请将culture2目录放在主项目根目录中")
    # 独立进程里优先加载A自己的config.py，不与app_config或C的配置混用。
    sys.path.insert(0, str(a_root))
    import config as a_config
    from culture.collector import collect
    delivery = Path(payload["delivery"]).resolve()
    delivery.mkdir(parents=True, exist_ok=False)
    a_config.OUTPUT_DIR = delivery
    def progress(message):
        message = safe_message(message)
        print(message, flush=True)
        match = re.search(r"通过\s*(\d+)\s*份", message)
        if match:
            emit("progress", message=f"正在搜集并审核素材，当前通过 {match[1]} 份")
    # 保留A原有模型失败语义；模型停止时不偷偷继续付费调用其他Agent。
    report = collect(payload["prompt"], progress=progress)
    if report.get("approved_counts", {}).get("total", 0) < 1:
        raise ValueError("A本轮未找到合格素材，没有使用包内历史资料")
    for name in ("research.json", "fact.json", "sources.json", "collection_report.json"):
        if not (delivery / name).is_file():
            raise ValueError("A本次交付缺少：" + name)
    return {"delivery": str(delivery), "status": report.get("status")}


def chinese_integer(text):
    digits = {
        "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2,
        "三": 3, "四": 4, "五": 5, "六": 6,
        "七": 7, "八": 8, "九": 9,
    }

    if all(char in digits for char in text):
        return int("".join(str(digits[char]) for char in text))

    total = section = number = 0

    for char in text:
        if char in digits:
            number = digits[char]
        elif char == "万":
            total += (section + number) * 10000
            section = number = 0
        else:
            unit = {"十": 10, "百": 100, "千": 1000}[char]
            section += (number or 1) * unit
            number = 0

    return total + section + number


def extract_target_duration(prompt):
    text = prompt.strip().lower()

    pattern = re.compile(
        r"(?P<number>[-负]?(?:"
        r"\d+(?:\.\d+)?|"
        r"[零〇一二两三四五六七八九十百千万]+|半"
        r"))"
        r"\s*"
        r"(?P<unit>"
        r"小时|钟头|hours?|hrs?|h|"
        r"分钟|分|minutes?|mins?|m|"
        r"秒钟|秒|seconds?|secs?|s"
        r")"
        r"(?![a-z])"
        r"(?P<half>半)?"
    )

    matches = list(pattern.finditer(text))

    if not matches:
        return 60, "系统默认"

    # 连写的“1分30秒”是一项时长。
    # “30秒或60秒”等多个目标不擅自选择。
    for previous, current in zip(matches, matches[1:]):
        gap = text[previous.end():current.start()].strip()
        if gap not in ("", "又"):
            raise ValueError(
                "发现多处时长，请只写一个目标，例如1分30秒"
            )

    hour_units = {"小时", "钟头", "hour", "hours", "hr", "hrs", "h"}
    minute_units = {"分钟", "分", "minute", "minutes", "min", "mins", "m"}

    total = Decimal(0)

    for match in matches:
        number = match["number"]

        if number.startswith(("-", "负")):
            raise ValueError("视频时长必须大于0秒")

        if number == "半":
            value = Decimal("0.5")
        elif re.fullmatch(r"\d+(?:\.\d+)?", number):
            value = Decimal(number)
        else:
            value = Decimal(chinese_integer(number))

        # 支持“一分半”“一个半”之外的“1小时半”等写法。
        if match["half"]:
            if number == "半":
                raise ValueError("时长写法不明确，请改用整数秒")
            value += Decimal("0.5")

        unit = match["unit"]

        if unit in hour_units:
            factor = 3600
        elif unit in minute_units:
            factor = 60
        else:
            factor = 1

        total += value * factor

    if total <= 0 or total != total.to_integral_value():
        raise ValueError("视频时长必须是正整数秒")

    return int(total), "user"

def run_b(payload):
    request_data = payload.get('creation_request')
    request = CreationRequest.from_dict(request_data) if request_data is not None else None
    if not os.getenv("LLM_API_KEY", "").strip():
        raise ValueError("缺少LLM_API_KEY，禁止使用mock代替本次策划")
    planner_root = ROOT / "liaoyun/planner"
    if not (planner_root / "planner.py").is_file():
        raise ValueError("请将liaoyun目录放在主项目根目录中")
    interface = load_module("team_facts_from_a", planner_root / "facts_from_a.py")
    planner = load_module("team_planner", planner_root / "planner.py")
    delivery = Path(payload["delivery"]).resolve()
    planning = Path(payload["planning"]).resolve()
    planning.mkdir(parents=True, exist_ok=False)
    data_dir = planning / "data"
    data_dir.mkdir()
    # 只给B本次视频模块可消费的清单，保留A原始research.json。
    normalized = read_json(delivery / "research_for_d.json")
    adapter_input = deepcopy(normalized)
    adapter_input["assets"] = deepcopy(normalized["media_assets"])
    write_json(data_dir / "research.json", adapter_input)
    write_json(data_dir / "fact.json", read_json(delivery / "fact.json"))
    facts, _ = interface.build(data_dir)
    usable_names = {Path(row["file_path"]).name for row in normalized["media_assets"]}
    facts["assets"] = [row for row in facts["assets"] if row["file"] in usable_names]
    if not facts["facts"] or not facts["assets"]:
        raise ValueError("本次素材没有足够的可用描述供B策划")
    facts_path = data_dir / "facts.json"
    write_json(facts_path, facts)
    write_json(data_dir / "asset_manifest.json", {"assets": sorted(usable_names)})
    # B的所有可写路径指向独立任务目录，不覆盖liaoyun/planner/data中的样例。
    planner.DATA = str(data_dir)
    planner.OUT = str(planning / "output")
    planner.MANIFEST = str(data_dir / "asset_manifest.json")
    planner.ASSETS_DIR = str(delivery / "assets")
    # 原包brief含固定“年轻家庭/民俗”演示要求，这里必须改成本次输入。
    # Structured requests are authoritative; legacy fixture tests keep their parser.
    if request:
        target_duration, duration_source = request.duration_seconds, 'user'
    else:
        target_duration, duration_source = extract_target_duration(payload["prompt"])
    brief = {
        "audience": {"value": request.audience if request else "",
                     "source": "user" if request else "未提供，按本次需求判断"},
        "goal": {"value": payload["prompt"], "source": "user"},
        "platforms": {"value": list(PLATFORM_SPECS),"source": "项目默认",},
        "target_duration": {
            "value": target_duration,
            "source": duration_source,
        },
    }
    if request:
        brief['style'] = {'value': request.style, 'source': 'user'}
        brief['purpose'] = {'value': request.purpose, 'source': 'user'}
    emit("progress", message="已接收A本次素材，正在生成候选创作角度")
    try:
        angles = planner.pick_angles(facts, payload["prompt"], planner.ACTIVE)
    except Exception as exc:
        # 不在鉴权失败后继续套用降级角度产生更多调用；保留错误供维护者处理。
        raise RuntimeError("B生成角度失败：" + safe_message(exc)) from exc
    emit("progress", message=f"正在并行生成并自查 {len(angles)} 个候选脚本")
    asset_map = planner.asset_index(facts)
    with ThreadPoolExecutor(max_workers=len(angles)) as executor:
        outputs = list(executor.map(
            lambda angle: planner.gen_one(angle, facts, payload["prompt"], brief, asset_map),
            angles,
        ))
    raw = {"topic": facts.get("topic") or "聊城", "brief": brief,
           "candidates": [], "self_check": {}}
    for index, (angle, (script, issues)) in enumerate(zip(angles, outputs)):
        if not isinstance(script, dict):
            raise ValueError("B未返回脚本对象")
        segments = script.get("segments", [])
        if (
                script.get("total_duration") != target_duration
                or sum(s.get("duration", 0) for s in segments) != target_duration
        ):
            raise ValueError(
                f"B生成的脚本不满足{target_duration}秒要求，请重新生成"
            )
        if issues:
            script["needs_review"] = True
        identifier = f"cand_{index+1}"
        raw["candidates"].append({"candidate_id": identifier, "angle": angle[0], "script": script})
        raw["self_check"][identifier] = issues or "通过"
    raw_path = planning / "planner_raw.json"
    write_json(raw_path, raw)
    return {"raw_path": str(raw_path), "facts_path": str(facts_path)}


def main():
    try:
        payload = json.loads(sys.stdin.read())
        stage = sys.argv[1]
        result = run_a(payload) if stage == "a" else run_b(payload) if stage == "b" else None
        if result is None:
            raise ValueError("无效Agent阶段")
        emit("result", result=result)
        return 0
    except Exception as exc:
        emit("error", message=safe_message(f"{type(exc).__name__}: {exc}"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
