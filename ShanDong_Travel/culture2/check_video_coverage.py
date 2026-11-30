"""Inspect video discovery coverage without model calls or media downloads."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import uuid4

import config
from culture.collector import _collect_plan
from culture.types import Budget, CollectionError
from culture.web import WebClient


class NoModel:
    def complete(self, *args, **kwargs):
        raise AssertionError('Coverage check must never call a model')


class NoMediaWeb(WebClient):
    def download(self, *args, **kwargs):
        raise AssertionError('Coverage check must never download media')

    def html(self, url, *, hosts=None):
        if urlsplit(url).path.lower().endswith(('.mp4', '.webm', '.mov', '.m3u8',
                                               '.jpg', '.jpeg', '.png', '.mp3')):
            raise CollectionError('发现检查不请求媒体文件地址')
        return super().html(url, hosts=hosts)


def latest_plan_report():
    """Choose a saved model plan, not a newly invented fixed intent."""
    candidates = list((config.ROOT / 'data' / '_trial_runs').glob('*/collection_report.json'))
    candidates.extend(config.ROOT / 'data' / city / 'collection_report.json'
                      for city in config.SUPPORTED_CITIES)
    candidates = sorted((p for p in candidates if p.is_file()),
                        key=lambda p: p.stat().st_mtime, reverse=True)
    for path in candidates:
        try:
            value = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        plan = value.get('plan')
        if isinstance(plan, dict) and plan.get('city') in config.SUPPORTED_CITIES:
            return path
    raise ValueError('未找到已有大模型需求解析报告；请用--report指定已有采集报告')


def delivery_inventory():
    result = {}
    for city in config.SUPPORTED_CITIES:
        root = config.ROOT / 'data' / city
        if not root.exists():
            continue
        for path in root.rglob('*'):
            if path.is_file() and 'work' not in path.relative_to(root).parts:
                with path.open('rb') as handle:
                    result[str(path.relative_to(config.ROOT))] = hashlib.file_digest(handle, 'sha256').hexdigest()
    return result


def run_coverage(report_path=None, *, max_pages=180, per_site=30, max_requests=400,
                 max_seconds=600, progress=print, web_factory=NoMediaWeb):
    if not (1 <= max_pages <= 280 and 1 <= per_site <= 100
            and 1 <= max_requests <= 1000 and 1 <= max_seconds <= 900):
        raise ValueError('页数/每站页数/请求/秒数必须分别在1–280、1–100、1–1000、1–900内')
    source = Path(report_path) if report_path is not None else latest_plan_report()
    value = json.loads(source.read_text(encoding='utf-8-sig'))
    if not isinstance(value.get('plan'), dict):
        raise ValueError('报告缺少大模型已解析的plan字段')
    plan = dict(value['plan'])
    if plan.get('city') not in config.SUPPORTED_CITIES:
        raise ValueError('报告城市不在当前支持范围')
    # Original target/theme remain unchanged. Only restrict the diagnostic to
    # videos; do not turn discovery terms into new entities or user requests.
    plan['media_type'] = 'video'
    budget = Budget(max_pages=max_pages, max_candidates=500, max_calls=0,
                    max_requests=max_requests, max_seconds=max_seconds, max_download_bytes=0)
    directory = config.ROOT / 'validation_reports' / (
        datetime.now().strftime('video_coverage_%Y%m%d_%H%M%S_') + uuid4().hex[:6])
    directory.mkdir(parents=True, exist_ok=False)
    progress('视频覆盖检查：复用已保存的大模型解析；本轮不调用模型，不下载/审核素材。')
    progress('需求：' + str(plan.get('raw_request', '')) + '；本入口只统计视频发现。')
    progress(f'预算：全站最多{max_pages}页、每站{per_site}页、{max_requests}次请求、{max_seconds}秒。')
    progress('仅探索真实链接和分页；前置匹配不等于模型审核通过，未发现不代表网站没有视频。')
    before = delivery_inventory()
    web = web_factory(budget)
    try:
        report = _collect_plan(plan, budget, NoModel(), web, progress, output_dir=directory,
                               discovery_only=True, max_pages_per_site=per_site)
    finally:
        web.close()
    after = delivery_inventory()
    report['verification'] = {
        'plan_report': str(source.resolve()), 'model_calls': budget.calls,
        'media_download_bytes': budget.download_bytes, 'formal_delivery_hashes_unchanged': before == after,
        'formal_delivery_files_checked': len(before), 'manual_article_seeded': False,
        'video_download_or_review_verified': False,
    }
    (directory / 'source_check.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    with (directory / 'source_check.txt').open('a', encoding='utf-8') as handle:
        handle.write('正式交付校验：' + ('一致' if before == after else '发生变化，请核查') + '\n')
    progress('正式交付文件校验：' + ('一致' if before == after else '发生变化，请核查'))
    progress('检查报告：' + str(directory / 'source_check.txt'))
    return report, directory


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')
    parser = argparse.ArgumentParser(description='视频发现覆盖检查：不调用模型、不下载媒体')
    parser.add_argument('--report', type=Path, help='复用此采集报告中的模型解析，默认最近一次有效报告')
    parser.add_argument('--pages', type=int, default=180)
    parser.add_argument('--per-site', type=int, default=30)
    parser.add_argument('--requests', type=int, default=400)
    parser.add_argument('--seconds', type=int, default=600)
    args = parser.parse_args(argv)
    try:
        run_coverage(args.report, max_pages=args.pages, per_site=args.per_site,
                     max_requests=args.requests, max_seconds=args.seconds)
    except (CollectionError, OSError, ValueError, KeyError) as exc:
        print('检查未完成：' + str(exc))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
