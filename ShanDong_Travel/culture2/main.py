"""PyCharm 直接运行入口。"""
import argparse
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import config
from culture.collector import collect
from culture.types import Budget, CollectionError, ModelUnavailable


def main(argv=None):
    parser = argparse.ArgumentParser(description="自然语言文旅素材采集")
    parser.add_argument("--trial", action="store_true",
                        help="最多3次模型请求，独立保存结果，不覆盖城市交付")
    parser.add_argument("--max-model-calls", type=int,
                        help="正式模式模型请求上限，含需求解析；默认50次，最多使用配置上限")
    parser.add_argument("--output-dir", type=Path,
                        help="可选独立结果目录，避免更新城市正式素材")
    args = parser.parse_args(argv)
    if args.max_model_calls is not None and not 2 <= args.max_model_calls <= config.MAX_MODEL_CALLS:
        parser.error(f"--max-model-calls 必须在2至{config.MAX_MODEL_CALLS}之间")
    if args.trial and args.max_model_calls is not None:
        parser.error("--trial 固定最多3次模型请求，不能同时指定 --max-model-calls")
    print("山东文旅素材采集器（聊城、青岛）")
    print("本次会调用百炼模型，可能产生费用；遇到接口权限、额度或服务错误会停止。")
    trial_directory = None
    if args.trial:
        trial_directory = args.output_dir or config.ROOT / "data" / "_trial_runs" / (
            datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid4().hex[:6])
        print("小额试跑：最多3次模型请求（含1次需求解析）、60页、8份候选、10分钟、100 MiB。")
        print("使用原有城市来源及审核流程，不保证找到素材；结果独立保存，不覆盖城市交付。")
        print("混合需求为图片、视频各预留1次审核；不增加总调用次数，不保证两类都通过。")
    else:
        call_limit = args.max_model_calls if args.max_model_calls is not None else min(50, config.MAX_MODEL_CALLS)
        print(f"本轮模型请求上限：{call_limit}次（含1次需求解析），到限自动保存并停止；次数不等于金额上限。")
        print("输出：" + (str(args.output_dir) if args.output_dir else "对应城市正式目录，有合格结果时更新该城市素材"))
    try:
        request = input("请输入素材需求（需写明聊城或青岛；区县和主题可选）：\n").strip()
        if args.trial:
            budget = Budget(max_pages=60, max_candidates=8, max_calls=3,
                            max_requests=160, max_seconds=600, max_download_bytes=100 * 1024 ** 2)
            report = collect(request, budget=budget, output_dir=trial_directory,
                             review_limits={"image": 1, "video": 1})
        else:
            budget = Budget(max_pages=config.MAX_PAGES, max_candidates=config.MAX_CANDIDATES,
                            max_calls=call_limit, max_requests=config.MAX_REQUESTS,
                            max_seconds=config.MAX_SECONDS, max_download_bytes=config.MAX_DOWNLOAD_BYTES)
            report = collect(request, budget=budget, output_dir=args.output_dir)
        counts = report["approved_counts"]
        print(f"\n本轮结果：{report['status']}；通过 {counts['total']} 份（图片 {counts['image']}，视频 {counts['video']}）")
        print(f"候选尝试：{report['candidates_attempted']}/{report['limits']['candidates']}；不设最低数量")
        if report.get("reason"):
            print("结束原因：" + report["reason"])
        print("模型请求：" + str(report["model_calls"]) + "/" + str(report["limits"]["model_calls"])
              + "（不代表实际token数量或账单）")
        for kind, label in (("image", "图片"), ("video", "视频")):
            row = report.get("media_summary", {}).get(kind)
            if row and report["plan"].get("media_type", "all") in {"all", kind}:
                print(f"{label}：前置匹配地址{row['unique_addresses_found']}个；下载尝试{row['download_attempts']}次；审核请求{row['review_calls']}次；通过{row['approved']}份")
                if row["zero_result_reason"]:
                    print(f"  {label}未交付原因：" + row["zero_result_reason"])
        print("输出目录：" + report.get("output_dir", "data/" + report["plan"]["city"]))
        print("优先查看 research.json、fact.json、sources.json 和 collection_report.json")
    except (CollectionError, ModelUnavailable, ValueError) as exc:
        print("\n运行停止：" + str(exc))
        if args.trial:
            print("正式城市交付未改动；已完成采集的试跑结果见：" + str(trial_directory))
        else:
            print("模型中断前已通过的素材会保存；本轮没有合格素材时保留上轮共享素材。")
    except KeyboardInterrupt:
        print("\n已由用户停止。")


if __name__ == "__main__":
    main()
