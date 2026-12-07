"""确认固定输入后，登记任务档案及全部文件摘要。"""

import argparse
import hashlib
import json
from pathlib import Path


ARTIFACTS = {
    "research": "research.json",
    "candidates": "candidate_scripts.json",
    "selected": "selected_script.json",
    "adaptations": "platform_adaptations.json",
}


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--prompt", required=True)
    args = parser.parse_args()

    root = args.directory.resolve()
    if not root.is_dir():
        raise ValueError("任务档案目录不存在")

    artifacts = {}

    for name, filename in ARTIFACTS.items():
        path = root / filename
        if path.is_file():
            artifacts[name] = {
                "path": filename,
                "task_id": args.task_id,
            }

    if "research" not in artifacts:
        raise ValueError("请先准备 research.json")

    checksums = {}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue

        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            raise ValueError(f"文件引用越出档案：{path}")

        relative = path.relative_to(root).as_posix()
        if relative == "manifest.json":
            continue

        checksums[relative] = digest(path)

    manifest = {
        "schema_version": "dev-fixture-1",
        "task_id": args.task_id,
        "topic": args.topic,
        "prompt": args.prompt,
        "artifacts": artifacts,
        "checksums": checksums,
    }

    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"已登记任务档案：{root}")


if __name__ == "__main__":
    main()