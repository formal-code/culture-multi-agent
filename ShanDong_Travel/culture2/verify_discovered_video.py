"""Verify one previously auto-discovered video; never publish city delivery."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import uuid4

import config
from culture.collector import _asset_id, _check_media, _extension
from culture.extract import article_matches_targets, city_evidence, extract_article
from culture.model import ModelClient, review_asset
from culture.types import Budget, CollectionError
from culture.web import WebClient

DEFAULT_REPORT = config.ROOT / 'validation_reports' / 'qingdaonews_body_fix_20261128_204535_5c5d85.json'


def verify(report_path=DEFAULT_REPORT, *, review=False, progress=print,
           web_factory=WebClient, model_factory=ModelClient, output_root=None):
    """Reuse the recorded plan and address, then recheck the source article."""
    previous = json.loads(Path(report_path).read_text(encoding='utf-8'))
    plan = previous['plan']
    records = previous.get('verification', {}).get('media_addresses', [])
    recorded = next((row for row in records if row.get('media_type') == 'video'), None)
    if not recorded:
        raise ValueError('报告没有记录自动发现的视频地址；请先完成发现验证')
    site = next((s for s in config.sites_for_city(plan['city'])
                 if urlsplit(recorded['article_url']).hostname in s['hosts']), None)
    if site is None:
        raise ValueError('来源文章不在该城市已配置的网站内')
    budget = Budget(max_pages=1, max_candidates=1, max_calls=int(review),
                    max_requests=15, max_seconds=180, max_download_bytes=100 * 1024 ** 2)
    root = Path(output_root) if output_root is not None else config.ROOT / 'data' / '_video_checks'
    directory = root / (datetime.now().strftime('%Y%m%d_%H%M%S_') + uuid4().hex[:6])
    directory.mkdir(parents=True, exist_ok=False)
    result = {
        'check_type': 'single_previously_discovered_video', 'plan': plan,
        'discovery_report': str(Path(report_path).resolve()),
        'article_url': recorded['article_url'], 'media_url': recorded['url'],
        'status': 'pending', 'download_verified': False, 'playback_verified': False,
        'visuals_unverified': True, 'review_requested': review, 'review_performed': False,
        'formal_delivery_written': False, 'license_status': 'unknown',
    }
    progress('单个已发现视频验证：只读1篇文章、最多15次请求、3分钟、100 MiB；结果独立保存。')
    progress('最多1次视频文字审核，可能计费；不会重新解析需求。' if review else
             '下载验证模式：模型调用0次；文件仅为调试样本，不代表审核通过或取得授权。')
    web, model, downloaded = None, None, None
    partial = directory / 'video.part'
    try:
        web = web_factory(budget)
        budget.take('pages')
        final_url, html = web.html(recorded['article_url'], hosts=set(site['hosts']))
        article = extract_article(html, final_url)
        if not article.is_article:
            raise CollectionError('来源文章正文仍未识别，未下载')
        result['article_title'] = article.title
        # Preserve the exact bounded source fields supplied to review so local
        # validation errors can be diagnosed without another billed request.
        result['review_source'] = {'article_title': article.title,
                                   'article_text': article.text[:9000]}
        result['city_match'] = city_evidence(article, plan)
        if result['city_match']['status'] != 'confirmed' or not article_matches_targets(article, plan):
            raise CollectionError('来源文章不再满足城市或需求匹配，未下载')
        media = next((m for m in article.media
                      if m.media_type == 'video' and m.url == recorded['url']), None)
        if media is None:
            raise CollectionError('当前文章不再提供报告中记录的同一视频地址；未猜测或替换地址')
        result['review_source']['media_caption'] = media.caption
        if urlsplit(media.url).path.lower().endswith('.m3u8'):
            raise CollectionError('本入口不下载HLS播放清单')
        budget.take('candidates')
        response = web.download(media.url, partial, 'video', article.url)
        downloaded = directory / (_asset_id(media.url) + _extension(media, response))
        partial.replace(downloaded)
        try:
            _check_media(downloaded, 'video', response.content_type)
            with downloaded.open('rb') as handle:
                header = handle.read(64)
            if not (header[4:8] == b'ftyp' or header.startswith(bytes.fromhex('1a45dfa3'))):
                raise CollectionError('下载文件缺少可识别的MP4/MOV/WebM文件头')
        except Exception:
            downloaded.unlink(missing_ok=True)
            downloaded = None
            raise
        result.update(status='downloaded_unreviewed', download_verified=True,
                      file=downloaded.name, file_size=downloaded.stat().st_size,
                      content_type=response.content_type, resolved_media_url=response.url)
        progress('下载及文件头检查通过；尚未验证完整播放，也未审核视频画面。')
        if review:
            model = model_factory(budget)
            decision = review_asset(model, 'video', downloaded, article, media, plan)
            result.update(review_performed=True, review=decision,
                          status='review_' + decision['decision'])
            if decision['decision'] != 'keep' or decision.get('requirement_status') != 'match':
                downloaded.unlink(missing_ok=True)
                result['file'] = None
                result['status'] = 'not_approved'
                progress('文字审核未通过，已删除样本文件；原因：' +
                         str(decision.get('reason') or '未达到需求匹配标准'))
            else:
                progress('视频来源文字审核通过；实际视频画面仍未核实，正式交付未改动。')
    except KeyboardInterrupt:
        result.update(status='interrupted', error='用户停止验证')
    except (CollectionError, ValueError, OSError) as exc:
        result.update(status='failed', error=str(exc))
        progress('验证停止：' + str(exc))
    finally:
        partial.unlink(missing_ok=True)
        if model is not None:
            model.close()
        if web is not None:
            web.close()
        result.update(model_calls=budget.calls, network_requests=budget.requests,
                      download_bytes=budget.download_bytes, pages=budget.pages)
        (directory / 'verification_report.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        progress('验证报告：' + str(directory / 'verification_report.json'))
    return result, directory


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')
    parser = argparse.ArgumentParser(description='独立验证一个已自动发现的视频，不覆盖交付')
    parser.add_argument('--report', type=Path, default=DEFAULT_REPORT)
    parser.add_argument('--review', action='store_true', help='显式启用最多1次付费来源文字审核')
    args = parser.parse_args(argv)
    try:
        result, _ = verify(args.report, review=args.review)
    except (ValueError, OSError, KeyError) as exc:
        print('无法启动验证：' + str(exc))
        return 1
    return 0 if result['status'] in {'downloaded_unreviewed', 'review_keep'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
