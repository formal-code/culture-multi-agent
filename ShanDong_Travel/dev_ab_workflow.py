"""Add A/B-only development stages without changing the agents or C/D runner.

Copy next to dev_workflow.py. This module does nothing until run_ab_workflow
is called. Every run writes to a new dev_outputs/<job_id> directory.
"""

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil

import app_config as config
import team_interfaces as team
from dev_workflow import (
    checked_file,
    local_file,
    read_json,
    sha256,
    validate_assets,
    validate_segments,
    write_json,
)
from team_ab_bridge import normalize_research, run_worker


LABELS = {"research": "A 资料搜集", "planning": "B 脚本策划"}


def _validate_raw_facts(value):
    """Accept A-shaped source statements, never turn C facts into A facts."""
    if not isinstance(value, dict) or not isinstance(value.get("facts"), list):
        raise ValueError("A 的事实文件必须包含 facts 数组")
    seen = set()
    for row in value["facts"]:
        if not isinstance(row, dict):
            raise ValueError("A 的事实条目必须是对象")
        fid = row.get("id")
        if not isinstance(fid, str) or not fid or fid in seen:
            raise ValueError("A 的事实 id 缺失或重复")
        if not isinstance(row.get("text"), str) or not row["text"].strip():
            raise ValueError("需要 A 的 id/text 事实结构；不能直接使用 C 的 fact_id/content")
        if not isinstance(row.get("asset_ids", []), list):
            raise ValueError("A 的事实 asset_ids 必须是数组")
        seen.add(fid)
    return value


def _manifest_record(root, manifest, name):
    record = manifest.get("artifacts", {}).get(name)
    if not isinstance(record, dict):
        raise ValueError("档案缺少产物登记：" + name)
    if record.get("task_id") != manifest["task_id"]:
        raise ValueError("产物任务编号不一致：" + name)
    return read_json(checked_file(root, record.get("path"), manifest))


def _load_b_fixture(prompt):
    if config.DEV_FIXTURE_DIR is None:
        raise ValueError("单测 B 请设置 TRAVEL_FIXTURE_DIR")
    root = Path(config.DEV_FIXTURE_DIR).resolve()
    if not root.is_dir():
        raise ValueError("固定资料目录不存在")
    manifest = read_json(root / "manifest.json")
    if manifest.get("schema_version") != "dev-fixture-1":
        raise ValueError("任务档案版本不支持")
    if not isinstance(manifest.get("task_id"), str) or not manifest["task_id"]:
        raise ValueError("档案缺少 task_id")
    if manifest.get("prompt", "").strip() != prompt.strip():
        raise ValueError("页面要求与固定档案的 prompt 不一致")

    research = _manifest_record(root, manifest, "research")
    validate_assets(research, root, manifest)

    if "a_facts" in manifest.get("artifacts", {}):
        facts = _manifest_record(root, manifest, "a_facts")
    else:
        # Existing C/D fixture: reuse its A-shaped facts if present. An empty
        # list explicitly means source statements are absent. B's existing
        # adapter can still derive descriptive entries from asset descriptions.
        facts = {
            "schema_version": "1.0",
            "city": research.get("city", ""),
            "facts": deepcopy(research.get("facts", [])),
        }
    _validate_raw_facts(facts)

    ids = {row["id"] for row in facts["facts"]}
    asset_ids = {row.get("id") for row in research["media_assets"]}
    for row in facts["facts"]:
        if set(row.get("asset_ids", [])) - asset_ids:
            raise ValueError("A 的事实引用了档案外的素材编号")
    for asset in research["media_assets"]:
        if set(asset.get("fact_refs", [])) - ids:
            raise ValueError("素材引用了缺失的 A 事实编号，请补齐 a_facts")
    if not any(
        isinstance(row.get("description"), str) and row["description"].strip()
        for row in research["media_assets"]
    ):
        raise ValueError("素材缺少文字描述，无法让 B 根据现有素材策划")
    return root, manifest, research, facts


def _publish_a_fixture(delivery, research, facts, report, prompt, task_id):
    # Keep A's original research.json, fact.json and sources.json unchanged.
    archived = deepcopy(research)
    archived.pop("_team_handoff", None)
    write_json(delivery / "research_for_d.json", archived)
    (delivery / "prompt.txt").write_text(prompt, encoding="utf-8")
    plan = report.get("plan") or {}
    subjects = plan.get("targets") or plan.get("themes") or []
    topic = str(archived.get("city") or "A采集资料")
    if subjects:
        topic += "·" + "、".join(str(value) for value in subjects)
    paths = {
        "research": "research_for_d.json",
        "a_facts": "fact.json",
        "a_sources": "sources.json",
        "a_report": "collection_report.json",
    }
    checksums = {relative: sha256(local_file(delivery, relative))
                 for relative in paths.values()}
    checksums["prompt.txt"] = sha256(delivery / "prompt.txt")
    for asset in archived["media_assets"]:
        relative = asset["file_path"]
        checksums[relative] = sha256(local_file(delivery, relative))
    manifest = {
        "schema_version": "dev-fixture-1",
        "task_id": task_id,
        "topic": topic[:200],
        "prompt": prompt,
        "fixture_kind": "real_a_output_for_b_development",
        "artifacts": {name: {"path": relative, "task_id": task_id}
                      for name, relative in paths.items()},
        "checksums": checksums,
        "asset_count": len(archived["media_assets"]),
    }
    write_json(delivery / "manifest.json", manifest)
    return manifest


def run_ab_workflow(state, on_event):
    stage = config.DEV_STAGE
    if stage not in LABELS:
        raise ValueError("A/B 测试阶段只能为 research 或 planning")
    output = Path(config.DEV_OUTPUT_DIR) / state.job_id
    details = {"job_id": state.job_id, "stage": stage, "status": "running"}

    def emit(name, status, message):
        state.stages[name] = (status, message)
        on_event(name, status, message)

    try:
        for name in state.stages:
            if name != stage:
                emit(name, "skipped", "开发测试：本阶段未执行")
        if not state.prompt.strip():
            raise ValueError("创作要求不能为空")

        if stage == "research":
            if len(state.prompt) > 1600:
                raise ValueError("A 的创作要求不能超过1600个字符")
            if not os.getenv("DATA_OPENAI_API_KEY", "").strip():
                raise ValueError("请配置 A 使用的 DATA_OPENAI_API_KEY")
            output.mkdir(parents=True, exist_ok=False)
            delivery = output / "a_delivery"
            emit(stage, "running", "正在真实搜集资料与素材……")
            # The normal collect_with_a preflight also asks for B's key.
            # Call the same isolated A worker without that unrelated check.
            run_worker(
                "a", {"prompt": state.prompt, "delivery": str(delivery.resolve())},
                timeout=100 * 60,
                on_progress=lambda message: emit(stage, "running", message),
            )
            report = read_json(delivery / "collection_report.json")
            if report.get("approved_counts", {}).get("total", 0) < 1:
                raise ValueError("A 本轮没有合格素材，未使用任何旧数据")
            research = normalize_research(read_json(delivery / "research.json"), delivery)
            facts = _validate_raw_facts(read_json(delivery / "fact.json"))
            research["facts"] = deepcopy(facts["facts"])
            research["sources"] = read_json(delivery / "sources.json").get("sources", [])
            manifest = _publish_a_fixture(
                delivery, research, facts, report, state.prompt, state.job_id
            )
            validate_assets(research, delivery, manifest)
            state.research = research
            state.assets_base_dir = delivery.resolve()
            details["output_fixture_directory"] = str(delivery.resolve())
            message = f"A 完成：{len(research['media_assets'])} 份可用素材；已停止后续流程"

        else:
            emit(stage, "running", "正在校验固定 A 资料……")
            root, manifest, research, facts = _load_b_fixture(state.prompt)
            if not os.getenv("LLM_API_KEY", "").strip():
                raise ValueError("请配置 B 使用的 LLM_API_KEY")
            output.mkdir(parents=True, exist_ok=False)
            delivery = output / "source" / "a_delivery"
            delivery.mkdir(parents=True)
            for asset in research["media_assets"]:
                relative = asset["file_path"]
                target = delivery / Path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(local_file(root, relative), target)
            # Saved absolute paths are never reused. B receives this run's
            # delivery and fresh planning directories, even on a repeated test.
            research = deepcopy(research)
            plan = deepcopy((research.get("_team_handoff") or {}).get("plan") or {})
            if not plan and "a_report" in manifest.get("artifacts", {}):
                plan = _manifest_record(root, manifest, "a_report").get("plan") or {}
            research["_team_handoff"] = {
                "delivery_dir": str(delivery.resolve()),
                "planning_dir": str((output / "b_planning").resolve()),
                "prompt": state.prompt,
                "plan": plan,
            }
            write_json(delivery / "research_for_d.json", research)
            write_json(delivery / "fact.json", facts)
            state.research = research
            state.assets_base_dir = delivery.resolve()
            emit(stage, "running", "正在真实生成并自查候选脚本……")
            state.candidates = team.plan_scripts(
                state.prompt, research,
                on_progress=lambda message: emit(stage, "running", message),
            )
            from evaluation_agent.input_adapter import parse_planner
            parse_planner(state.candidates)  # Offline schema check only.
            for candidate in state.candidates["candidates"]:
                validate_segments(candidate["script"], {
                    row["file_path"]: row for row in research["media_assets"]
                })
            write_json(output / "candidate_scripts.json", state.candidates)
            details["fixture_task_id"] = manifest["task_id"]
            details["fixture_directory"] = str(root)
            details["source_fact_count"] = len(facts["facts"])
            details["source_facts_absent"] = not bool(facts["facts"])
            message = f"B 完成：{len(state.candidates['candidates'])} 个候选；未调用 C/D"

        details["status"] = "complete"
        write_json(output / "run.json", details)
        emit(stage, "complete", message)
        return state
    except Exception as exc:
        # Keep useful outputs if an external API or later validation fails.
        # Do not put exception text (which could contain credentials) in run.json.
        if output.is_dir():
            details.update(status="failed", error_type=type(exc).__name__)
            write_json(output / "run.json", details)
        emit(stage, "error", "A/B 测试未完成，请检查终端错误；已有结果已保留")
        raise
