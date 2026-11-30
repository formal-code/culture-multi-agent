"""有预算的官网文章探索、素材下载和模型审核。"""
import hashlib
import json
import mimetypes
import os
import re
import shutil
import time
from datetime import datetime, timezone
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from bs4 import BeautifulSoup

import config
<<<<<<< HEAD
from culture.extract import extract_article, find_links, official_page_url, article_matches_targets, pagination_branch
from culture.intent import finalize_intent
from culture.facts import populate_fact_links
from culture.model import ModelClient, analyze_request, review_asset
from culture.ranking import SiteQueue, article_score, page_key
from culture.types import Article, Budget, BudgetExceeded, Candidate, CollectionError, Media, ModelUnavailable
from culture.web import WebClient
=======
from culture.extract import (article_matches_targets, city_evidence, extract_article, extract_video_player_media,
                             find_links, official_page_url, pagination_branch, search_endpoint_url)
from culture.intent import finalize_intent
from culture.facts import populate_fact_links
from culture.model import ModelClient, analyze_request, review_asset
from culture.ranking import SiteQueue, article_score, page_key, scenic_commercial_reason, scenic_review_priority
from culture.types import Article, Budget, BudgetExceeded, Candidate, CollectionError, Media, ModelUnavailable
from culture.web import WebClient
from culture.location import district_evidence
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e


def _json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _asset_id(url):
    return "asset_" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _extension(media, response):
    ext = Path(urlsplit(response.url).path).suffix.lower()
    if ext in ({".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov", ".m3u8"}):
        return ext
    mime = response.content_type.split(";", 1)[0].strip()
    ext = mimetypes.guess_extension(mime) if mime else None
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".gif"} if media.media_type == "image" else {".mp4", ".webm", ".mov", ".m3u8"}
    return ext if ext in allowed else (".jpg" if media.media_type == "image" else ".mp4")


def _check_media(path, media_type, content_type=""):
    if not path.is_file() or not path.stat().st_size:
        raise CollectionError("下载文件为空")
    if media_type == "image":
        try:
            from PIL import Image
            with Image.open(path) as image:
                image.verify()
                if image.width < 160 or image.height < 100:
                    raise CollectionError("图片过小，可能是图标或占位图")
        except ImportError:
            pass
        except CollectionError:
            raise
        except Exception as exc:
            raise CollectionError("下载结果不是可读取图片") from exc
    else:
        mime = content_type.split(";", 1)[0].strip().lower()
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"} or (
                mime.startswith("text/") or mime in {"application/json", "application/xhtml+xml"}):
            raise CollectionError("下载结果不是视频文件")


def _article_from_browser(page, site, plan, depth):
    # Browser response HTML is consumed as a static snapshot by the same safe parser.
    html = page.content()
    return find_links(html, page.url, site, plan, depth)


def _collection_counts(approved, budget):
    videos = sum(item["media_type"] == "video" for item in approved)
    return {"minimum_counts_enabled": False,
            "approved_counts": {"total": len(approved), "image": len(approved) - videos, "video": videos},
            "download_bytes": budget.download_bytes,
            "limits": {"pages": budget.max_pages, "candidates": budget.max_candidates,
                       "model_calls": budget.max_calls, "requests": budget.max_requests,
                       "seconds": budget.max_seconds, "download_bytes": budget.max_download_bytes}}


def _collection_progress(approved):
    videos = sum(item["media_type"] == "video" for item in approved)
    return f"通过 {len(approved)} 份（图片 {len(approved) - videos}，视频 {videos}）"


<<<<<<< HEAD
def collect(raw_request, *, progress=print):
    budget = Budget(max_pages=config.MAX_PAGES, max_candidates=config.MAX_CANDIDATES,
=======
def collect(raw_request, *, progress=print, budget=None, output_dir=None, review_limits=None):
    budget = budget if budget is not None else Budget(max_pages=config.MAX_PAGES, max_candidates=config.MAX_CANDIDATES,
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                    max_calls=config.MAX_MODEL_CALLS, max_requests=config.MAX_REQUESTS,
                    max_seconds=config.MAX_SECONDS, max_download_bytes=config.MAX_DOWNLOAD_BYTES)
    model = ModelClient(budget)
    web = WebClient(budget, progress=progress)
    try:
        plan = analyze_request(model, raw_request)
<<<<<<< HEAD
        progress("需求解析：聊城；对象 " + ("、".join(plan["targets"]) or "（未指定具体对象）"))
        if plan.get("themes"):
            progress("需求主题：" + "、".join(plan["themes"]))
            progress("主题检索词：" + "、".join(plan.get("theme_keywords", [])))
        progress(f"范围：{len(config.OFFICIAL_SITES)} 个站点；不设总素材、图片或视频的最低数量，不因已通过数量提前停止。")
        progress(f"额度：候选最多 {budget.max_candidates} 项（含下载失败及审核未通过）；网页 {budget.max_pages} 页；模型 {budget.max_calls} 次（含需求解析），可能计费；{budget.max_seconds // 60} 分钟；媒体下载总量 {budget.max_download_bytes / 1024**3:g} GiB")
        return _collect_plan(plan, budget, model, web, progress)
=======
        progress("需求解析：" + plan["city"] + "；对象 " + ("、".join(plan["targets"]) or "（未指定具体对象）"))
        if plan.get("districts"):
            progress("地域范围：" + "、".join(plan["districts"]))
        if plan.get("themes"):
            progress("需求主题：" + "、".join(plan["themes"]))
        else:
            progress("内容范围：默认文旅宣传素材（自然及城市景观、古建街巷、非遗民俗、地方美食等），不要求补写风景关键词。")
        if plan.get("discovery_keywords"):
            progress("模型检索词（用于发现）：" + "、".join(plan["discovery_keywords"]))
        if plan.get("search_terms"):
            progress("站内搜索组合词：" + "、".join(plan["search_terms"][:config.MAX_SEARCH_QUERIES]))
        if plan.get("theme_keywords"):
            progress("主题匹配词：" + "、".join(plan["theme_keywords"]))
        if review_limits and plan["media_type"] == "all":
            progress("混合试跑：图片和视频各最多1次审核；用完一种后继续找另一种，不转移未用额度，不保证通过数量。")
        progress(f"范围：{len(config.sites_for_city(plan['city']))} 个站点；不设总素材、图片或视频的最低数量，不因已通过数量提前停止。")
        progress(f"额度：候选最多 {budget.max_candidates} 项（含下载失败及审核未通过）；网页 {budget.max_pages} 页；模型 {budget.max_calls} 次（含需求解析），可能计费；{budget.max_seconds // 60} 分钟；媒体下载总量 {budget.max_download_bytes / 1024**3:g} GiB")
        if output_dir is None and review_limits is None:
            return _collect_plan(plan, budget, model, web, progress)
        return _collect_plan(plan, budget, model, web, progress, output_dir=output_dir,
                             review_limits=review_limits)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    finally:
        model.close()
        web.close()


<<<<<<< HEAD
def _collect_plan(plan, budget, model, web, progress):
    plan = finalize_intent(plan)
    sites = config.OFFICIAL_SITES
=======
def _collect_plan(plan, budget, model, web, progress, *, output_dir=None, review_limits=None,
                  discovery_only=False, max_pages_per_site=None):
    plan = finalize_intent(plan)
    if discovery_only and output_dir is None:
        raise ValueError("发现检查必须指定独立报告目录，不能写入城市交付")
    if max_pages_per_site is not None and (type(max_pages_per_site) is not int or max_pages_per_site < 1):
        raise ValueError("每站检查页数必须是正整数")
    # Explicit hard limits remain the trial policy. Regular mixed collection
    # reserves review capacity while discovering pages, then releases it.
    limits_by_type = dict(review_limits or {}) if plan["media_type"] == "all" else {}
    if any(kind not in {"image", "video"} or type(limit) is not int or limit < 0
           for kind, limit in limits_by_type.items()):
        raise ValueError("图片/视频审核次数限制必须是非负整数")
    calls_by_type = {"image": 0, "video": 0}
    available_reviews = max(0, budget.max_calls - budget.calls)
    review_reservation = ({"image": available_reviews // 2,
                           "video": available_reviews - available_reviews // 2}
                          if plan["media_type"] == "all" and not limits_by_type and not discovery_only else {})
    reservation_active = bool(review_reservation)
    reservation_draining = False
    deferred_review_batches = []
    deferred_review_urls = set()
    found_media = {"image": set(), "video": set()}
    downloaded_by_type = {"image": 0, "video": 0}
    download_attempts_by_type = {"image": 0, "video": 0}
    candidate_inventory = {}
    candidate_sources = {}
    if review_reservation:
        progress(f"混合审核预留：图片{review_reservation['image']}次、视频{review_reservation['video']}次；发现结束后先处理两类预留内的待审候选，再释放确实用不上的次数；不增加总请求上限。")
    skipped_by_type = {"image": 0, "video": 0}
    skipped_media = set()
    sites = config.sites_for_city(plan["city"])
    output_dir = Path(output_dir) if output_dir is not None else config.output_dir_for_city(plan["city"])
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    site_by_id = {s["id"]: s for s in sites}
    queue = SiteQueue(site_by_id, batch=config.SITE_BATCH)
    failures = []
    visited = []
    approved = []
    attempted = set()
    articles_read = 0
    video_candidates = 0
    parent_articles = {}
    known_article_links = set()
    known_video_column_links = set()
    empty_pages_by_branch = {}
    paused_branches = set()
<<<<<<< HEAD
=======
    site_pages_attempted = {site["id"]: 0 for site in sites}
    deferred_by_site_limit = []
    deferred_paused_pages = []
    discovery_articles = []
    deferred_image_batches = []
    funnel_stages = (
        "search_pages_opened", "article_titles_rejected", "article_links_discovered",
        "article_pages_opened", "article_bodies_recognized",
        "articles_with_confirmed_location", "articles_matching_request", "media_found",
        "media_downloaded", "assets_reviewed", "review_keep", "review_uncertain",
        "review_reject", "assets_delivered",
    )
    funnel_counts = dict.fromkeys(funnel_stages, 0)
    site_funnel_counts = {site_id: dict.fromkeys(funnel_stages, 0) for site_id in site_by_id}
    query_funnel_counts = {}
    article_query_origins = {}

    def track_funnel(site_id, stage_name, amount=1):
        funnel_counts[stage_name] += amount
        site_funnel_counts[site_id][stage_name] += amount

    def track_query(site_id, query, stage_name, amount=1):
        key = site_id + "::" + query
        row = query_funnel_counts.setdefault(key, {
            "site_id": site_id,
            "site": site_by_id[site_id]["name"],
            "query": query,
            "counts": dict.fromkeys(funnel_stages, 0),
        })
        row["counts"][stage_name] += amount

    def track_article_stage(site_id, article_url, stage_name, amount=1):
        track_funnel(site_id, stage_name, amount)
        origin = article_query_origins.get(page_key(article_url))
        if origin:
            track_query(origin[0], origin[1], stage_name, amount)

    def funnel_snapshot():
        return {
            "overall": dict(funnel_counts),
            "by_site": {
                site_id: {"name": site_by_id[site_id]["name"], **counts}
                for site_id, counts in site_funnel_counts.items()
            },
            "by_query": query_funnel_counts,
        }

    def discovery_progress():
        addresses = {m["url"] for row in discovery_articles for m in row["videos"]}
        matched = {m["url"] for row in discovery_articles if row["passes_pre_model_filter"]
                   for m in row["videos"]}
        return f"已发现{len(addresses)}个去重视频地址，{len(matched)}个前置匹配；未执行下载或模型审核"

    def save_result(report):
        report["candidate_inventory"] = list(candidate_inventory.values())
        report["candidate_sources"] = candidate_sources
        report["pending_pages"] = [asdict(c) for c in queue.pending_candidates()]
        report["candidate_inventory_note"] = "仅记录本轮已提取且通过文章前置筛选的真实地址及来源；pending_review不是通过或拒绝。记录不自动续跑，不重新审核已处理项，后续调用仍须遵守显式预算。"
        report["article_filter_summary"] = {
            "district_uncertain": sum(row.get("district_match", {}).get("status") == "uncertain" for row in visited),
            "district_mismatch": sum(row.get("district_match", {}).get("status") == "mismatch" for row in visited),
            "verified_landmark_matches": sum(row.get("district_match", {}).get("evidence_type", "").startswith("verified_landmark_") for row in visited),
            "pending_article_pages": sum(c.kind == "article" for c in queue.pending_candidates()),
            "current_queue_exhausted": not bool(len(queue)),
            "complete_site_search_verified": False,
        }
        report["review_allocation"]["discovery_reservation"] = dict(review_reservation)
        report["review_allocation"]["reservation_released"] = bool(review_reservation) and not reservation_active
        report["media_summary"] = {}
        for kind in ("image", "video"):
            count = sum(item["media_type"] == kind for item in approved)
            reason = ("" if count else
                      "本轮已浏览且通过前置筛选的文章未提取到该类地址；不代表网站没有" if not found_media[kind] else
                      "发现了地址，但未成功下载文件" if download_attempts_by_type[kind] and not downloaded_by_type[kind] else
                      "发现了地址，但未完成模型审核" if not calls_by_type[kind] else
                      "已审核的候选均未通过；其余候选是否存在以浏览范围为准")
            report["media_summary"][kind] = {
                "unique_addresses_found": len(found_media[kind]),
                "download_attempts": download_attempts_by_type[kind],
                "files_downloaded": downloaded_by_type[kind],
                "review_calls": calls_by_type[kind], "approved": count,
                "pending_review": sum(row["media_type"] == kind and row["status"] == "pending_review"
                                      for row in candidate_inventory.values()),
                "zero_result_reason": reason}
        report["processing_schedule"] = {
            "review_reservation_deferred_remaining": sum(
                m.url not in attempted and m.url not in skipped_media
                for items, *_ in deferred_review_batches for m in items),
            "mixed_image_batch": config.MIXED_IMAGE_REVIEW_BATCH if plan["media_type"] == "all" and not limits_by_type else None,
            "image_candidates_deferred_remaining": sum(
                sum(m.url not in attempted and m.url not in skipped_media for m in items)
                for items, *_ in deferred_image_batches),
            "pending_pages": len(queue),
        }
        if not discovery_only:
            _publish(approved, plan, report, stage, progress, output_dir=output_dir, sites=sites)
            return
        # Record the complete bounded queue without fetching the recorded URLs.
        pending = [asdict(c) for c in queue.pending_candidates()]
        deferred = [asdict(c) for c in deferred_by_site_limit]
        paused = [asdict(c) for c in deferred_paused_pages]
        addresses = {}
        matched_addresses = set()
        for article_row in discovery_articles:
            for media_row in article_row["videos"]:
                address = media_row["url"]
                item = addresses.setdefault(address, {"url": address, "article_urls": [],
                    "site_ids": [], "hls": media_row["hls"], "matched_article_urls": []})
                for key, value in (("article_urls", article_row["article_url"]),
                                   ("site_ids", article_row["site_id"])):
                    if value not in item[key]:
                        item[key].append(value)
                if article_row["passes_pre_model_filter"]:
                    matched_addresses.add(address)
                    if article_row["article_url"] not in item["matched_article_urls"]:
                        item["matched_article_urls"].append(article_row["article_url"])
        per_site = []
        for site in sites:
            sid = site["id"]
            rows = [r for r in discovery_articles if r["site_id"] == sid]
            videos = {m["url"] for r in rows for m in r["videos"]}
            matches = {m["url"] for r in rows if r["passes_pre_model_filter"] for m in r["videos"]}
            pending_rows = [r for r in pending + deferred + paused if r["site_id"] == sid]
            per_site.append({"site_id": sid, "name": site["name"],
                "pages_attempted": site_pages_attempted[sid],
                "articles_examined": len(rows), "video_addresses_before_filter": len(videos),
                "video_addresses_matching_request": len(matches),
                "matching_articles_without_video": sum(r["passes_pre_model_filter"] and not r["videos"] for r in rows),
                "player_references": sum(len(r["player_urls"]) for r in rows),
                "pending_pages": len(pending_rows),
                "pending_paused_pages": sum(r["kind"] == "pagination" and r["branch"] in paused_branches for r in pending_rows),
                "pending_video_route_pages": sum(bool(r.get("video_route")) for r in pending_rows),
                "search_pages_opened": site_funnel_counts[sid]["search_pages_opened"],
                "page_limit_reached": max_pages_per_site is not None and site_pages_attempted[sid] >= max_pages_per_site})
        report["status"] = "发现检查停止" if report["status"] == "预算停止" else "发现检查完成"
        if pending or deferred or paused:
            report["reason"] = report["reason"].replace("当前发现的相关文章/栏目队列已探索完毕",
                "本轮可处理队列结束，仍有受每站上限或暂停规则限制的候选")
        # Zero delivery counters are retained for compatibility, not review results.
        report["reason"] = report["reason"].rsplit("；通过 ", 1)[0] + "；" + discovery_progress()
        for site_row in per_site:
            sid = site_row["site_id"]
            site_row["article_pages_opened"] = site_funnel_counts[sid]["article_pages_opened"]
            site_row["article_titles_rejected"] = site_funnel_counts[sid]["article_titles_rejected"]
            site_row["body_recognition_failures"] = sum(
                row.get("reason") == "未识别到独立文章正文"
                and urlsplit(row.get("url", "")).hostname in site_by_id[sid]["hosts"]
                for row in failures)
        report["check_type"] = "production_video_discovery_coverage"
        coverage_gaps = []
        if not funnel_counts["search_pages_opened"]:
            coverage_gaps.append("本轮站内关键词搜索执行0次；本次依靠栏目链接和标题筛选，不能当作已完成站内搜索")
        for site_row in per_site:
            if site_row["page_limit_reached"] and site_row["pending_pages"]:
                coverage_gaps.append(f"{site_row['name']}达到每站页数上限，尚有{site_row['pending_pages']}个页面未浏览，其中视频路线{site_row['pending_video_route_pages']}个")
        for site_row in report["site_diagnostics"]:
            if site_row["status"] == "unavailable":
                coverage_gaps.append(site_row["name"] + "访问受阻，本轮未形成有效发现覆盖")
        report["discovery"] = {"articles": discovery_articles, "video_addresses": list(addresses.values()),
            "unique_video_addresses_before_filter": len(addresses),
            "unique_video_addresses_matching_request": len(matched_addresses),
            "by_site": per_site, "pending_candidates": pending, "deferred_by_site_limit": deferred,
            "deferred_paused_pages": paused,
            "paused_branches": sorted(paused_branches), "max_pages_per_site": max_pages_per_site,
            "model_calls": budget.calls, "download_bytes": budget.download_bytes,
            "media_requests": 0, "download_verified": False, "model_review_verified": False,
            "download_status": "not_run", "model_review_status": "not_run",
            "coverage_gaps": coverage_gaps, "complete_site_search_verified": False,
            "formal_delivery_written": False}
        output_dir.mkdir(parents=True, exist_ok=True)
        report["output_dir"] = str(output_dir.resolve())
        _json(output_dir / "source_check.json", report)
        lines = ["视频发现覆盖检查（不是下载、审核或交付验证）",
                 "复用已保存的大模型解析结果；模型调用0次，媒体请求0次，媒体下载0字节。",
                 f"浏览 {budget.pages} 页，请求 {budget.requests} 次；解析到 {len(addresses)} 个去重视频地址，其中 {len(matched_addresses)} 个通过前置需求筛选。"]
        for row in per_site:
            lines.append(f"{row['name']}：尝试{row['pages_attempted']}页；正文{row['articles_examined']}篇；视频地址{row['video_addresses_before_filter']}个；前置匹配{row['video_addresses_matching_request']}个；待浏览{row['pending_pages']}页。")
        lines.append(f"前置匹配的视频候选：{len(matched_addresses)}个去重地址（尚未下载或模型审核，不是审核失败）。")
        shown = set()
        for row in discovery_articles:
            if not row["passes_pre_model_filter"]:
                continue
            new_urls = {m["url"] for m in row["videos"]} - shown
            if new_urls:
                shown.update(new_urls)
                lines.append(f"- {row['title']}（{len(new_urls)}个新视频地址）；来源：{row['article_url']}")
        lines.append("结束原因：" + report["reason"])
        if coverage_gaps:
            lines.append("搜索覆盖缺口：")
            lines.extend("- " + gap for gap in coverage_gaps)
        lines.append("仍有待浏览页面或暂停分页时，不能视为已查完整个网站。")
        (output_dir / "source_check.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        progress("\n".join(lines))

    def process_media(media_items, article, location, site, article_page_url):
        for media in media_items:
            if budget.candidates >= budget.max_candidates:
                break
            if media.url in attempted or media.url in skipped_media:
                continue
            if media.url.lower().split("?", 1)[0].endswith(".m3u8"):
                failures.append({"url": media.url, "article_url": article.url,
                                "reason": "HLS 播放清单不是可直接交付的视频文件"})
                skipped_media.add(media.url)
                candidate_inventory[media.url]["status"] = "unsupported_stream"
                continue
            if reservation_active and not reservation_draining and scenic_review_priority(media, article, plan) < 0:
                if media.url not in deferred_review_urls:
                    deferred_review_urls.add(media.url)
                    deferred_review_batches.append(([media], article, location, site, article_page_url))
                    progress("  [景观优先] 活动/宣传关联候选暂存，先寻找景观证据更明确的素材，不作审核结论")
                continue
            # Do not download another file when no review calls remain.
            if budget.calls >= budget.max_calls:
                raise BudgetExceeded(f"达到calls总额度 {budget.max_calls}；已在下一份素材下载前停止")
            type_limit = limits_by_type.get(media.media_type)
            if type_limit is not None and calls_by_type[media.media_type] >= type_limit:
                skipped_media.add(media.url)
                skipped_by_type[media.media_type] += 1
                candidate_inventory[media.url]["status"] = "type_limit_skipped"
                progress("  [审核额度预留] 本类审核次数已用完，下载前跳过，继续寻找另一类素材")
                continue
            if reservation_active and calls_by_type[media.media_type] >= review_reservation[media.media_type]:
                if media.url not in deferred_review_urls:
                    deferred_review_urls.add(media.url)
                    deferred_review_batches.append(([media], article, location, site, article_page_url))
                    progress("  [混合审核预留] 本类达到发现阶段预留次数，下载前暂存，继续寻找另一类素材")
                continue
            attempted.add(media.url)
            candidate_inventory[media.url]["status"] = "download_started"
            budget.take("candidates")
            download_attempts_by_type[media.media_type] += 1
            aid = _asset_id(media.url)
            temp = download_root / (aid + ".part")
            try:
                media_label = "视频" if media.media_type == "video" else "图片"
                progress(f"[素材下载] 正在下载{media_label} {aid}；单份下载时限 {config.DOWNLOAD_TIMEOUT} 秒")
                response = web.download(media.url, temp, media.media_type, article.url)
                suffix = _extension(media, response)
                final_file = download_root / (aid + suffix)
                temp.replace(final_file)
                progress(f"[文件校验] {media_label}已下载，正在进行基础文件检查")
                _check_media(final_file, media.media_type, response.content_type)
                downloaded_by_type[media.media_type] += 1
                track_article_stage(site["id"], article_page_url, "media_downloaded")
                progress(f"[素材筛选] {media.media_type} {aid}；正在等待模型审核，读取超时 {config.MODEL_TIMEOUT} 秒")
                calls_before = budget.calls
                candidate_inventory[media.url]["status"] = "review_started"
                try:
                    review = review_asset(model, media.media_type, final_file, article, media, plan)
                finally:
                    # Include outbound failed/invalid model responses, but
                    # not downloads that failed before review was attempted.
                    calls_by_type[media.media_type] += max(0, budget.calls - calls_before)
                track_article_stage(site["id"], article_page_url, "assets_reviewed")
                decision_stage = {
                    "keep": "review_keep", "review": "review_uncertain", "reject": "review_reject",
                }[review["decision"]]
                track_article_stage(site["id"], article_page_url, decision_stage)
                progress("  [" + review["decision"] + "] " + review["description"])
                record = {"id": aid, "media_type": media.media_type, "download": final_file,
                          "url": media.url, "article": article, "media": media, "review": review,
                          "city_match": location}
                requirement_ok = (not plan.get("targets") or review.get("requirement_status") == "match")
                if review["decision"] == "keep" and requirement_ok and review.get("requirement_status") != "mismatch":
                    candidate_inventory[media.url].update(status="approved", decision="keep")
                    approved.append(record)
                    track_article_stage(site["id"], article_page_url, "assets_delivered")
                else:
                    if review["decision"] in {"review", "keep"}:
                        review["decision"] = "review"
                        progress("  [待核实不保留] " + review.get("reason", "未通过本次审核"))
                    failures.append({"id": aid, "url": media.url, "article_url": article.url,
                        "title": article.title, "decision": review["decision"],
                        "reason": review.get("reason", "未达到本轮需求匹配标准")})
                    final_file.unlink(missing_ok=True)
                    candidate_inventory[media.url].update(status="reviewed_not_approved",
                        decision=review["decision"], reason=review.get("reason", ""))
            except ModelUnavailable:
                candidate_inventory[media.url]["status"] = "review_interrupted"
                raise
            except BudgetExceeded:
                raise
            except CollectionError as exc:
                candidate_inventory[media.url].update(status="processing_failed", reason=str(exc))
                temp.unlink(missing_ok=True)
                failures.append({"id": aid, "url": media.url, "article_url": article.url, "reason": str(exc)})
                progress("  [候选未交付] " + str(exc))
            except Exception as exc:
                temp.unlink(missing_ok=True)
                error = f"素材处理失败：{type(exc).__name__}: {exc}"
                candidate_inventory[media.url].update(status="processing_failed", reason=error)
                failures.append({"id": aid, "url": media.url, "article_url": article.url,
                                 "reason": error})
                progress("  [候选未交付] " + error)
        progress(f"  {_collection_progress(approved)}；候选 {budget.candidates}/{budget.max_candidates}；已打开 {budget.pages} 页；模型 {budget.calls} 次")

>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    # 首页不提取首页缩略图，只用于发现站内文章和栏目。
    for site in sites:
        queue.add(Candidate(site["url"], site["name"] + "首页", site["id"], "home", 1000, 0, "官网入口"))
        for entry in site.get("entry_urls", []):
            url = official_page_url(site["url"], entry, site)
            if url:
<<<<<<< HEAD
                queue.add(Candidate(url, site["name"] + "文旅/视频栏目入口", site["id"],
                                    "column", 4, 1, "配置中已知的官网栏目入口"))
    work_root = config.OUTPUT_DIR / "work"
=======
                entry_type = site.get("entry_media_types", {}).get(entry)
                entry_score = 120 if entry_type == "video" and plan["media_type"] in {"video", "all"} else 4
                queue.add(Candidate(url, site["name"] + "文旅/视频栏目入口", site["id"],
                                    "column", entry_score, 1, "配置中已知的官网栏目入口",
                                    video_route=url if entry_type == "video" and plan["media_type"] in {"video", "all"} else ""))
        for page in site.get("media_page_urls", []):
            if plan["media_type"] == "video":
                continue  # These configured entries are verified seasonal image pages.
            url = official_page_url(site["url"], page["url"], site)
            if url:
                queue.add(Candidate(url, page["title"], site["id"], "article", 20, 1,
                                    "配置中已核实的官方景观图片页"))
    work_root = output_dir / "work"
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    if work_root.is_symlink():
        raise CollectionError("work 是符号链接，停止写入")
    if work_root.exists():
        shutil.rmtree(work_root)
    stage = work_root / ("current_" + uuid4().hex[:8])
    download_root = stage / "downloads"
    download_root.mkdir(parents=True)
    run_started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    page_limit = min(max(1, config.INITIAL_PAGES), budget.max_pages)

    try:
        while True:
            budget.check()
            if budget.candidates >= budget.max_candidates:
                raise BudgetExceeded(f"达到候选素材总额度 {budget.max_candidates}")
            if budget.pages >= budget.max_pages:
                break
            candidate = queue.pop()
            if candidate is None:
                break
            if candidate.kind == "pagination" and candidate.branch in paused_branches:
                if discovery_only:
                    deferred_paused_pages.append(candidate)
                continue
            if (max_pages_per_site is not None
                    and site_pages_attempted[candidate.site_id] >= max_pages_per_site):
                deferred_by_site_limit.append(candidate)
                continue
            if budget.pages >= page_limit:
                page_limit = min(budget.max_pages, page_limit + max(1, config.INITIAL_PAGES))
                progress(f"[自动扩展] {discovery_progress() if discovery_only else _collection_progress(approved)}，继续浏览相关文章、栏目和真实分页；累计最多 {page_limit} 页")
            site = site_by_id[candidate.site_id]
            progress(f"[浏览 {budget.pages + 1}/{budget.max_pages}] {site['name']}：{candidate.title[:70]}")
            try:
                budget.take("pages")
<<<<<<< HEAD
                final_url, html = web.html(candidate.url, hosts=set(site["hosts"]))
                links = find_links(html, final_url, site, plan, candidate.depth, page_kind=candidate.kind)
=======
                site_pages_attempted[site["id"]] += 1
                hosts = set(site["hosts"])
                uses_search_endpoint = (candidate.kind in {"search", "pagination"}
                                        and bool(search_endpoint_url(candidate.url, candidate.url, site)))
                if uses_search_endpoint:
                    hosts.add(urlsplit(candidate.url).hostname)
                final_url, html = web.html(candidate.url, hosts=hosts)
                if uses_search_endpoint and urlsplit(final_url).hostname not in site["hosts"]:
                    if not search_endpoint_url(final_url, final_url, site):
                        raise CollectionError("搜索跳转离开已核实的入口或站点范围，停止读取结果")
                is_embedded_player = candidate.kind == "embedded_player"
                link_diagnostics = {}
                links = ([] if is_embedded_player else
                         find_links(html, final_url, site, plan, candidate.depth,
                                     page_kind=candidate.kind, diagnostics=link_diagnostics,
                                      video_route=candidate.video_route, search_query=candidate.search_query))
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                new_article_links = {page_key(link.url) for link in links
                                     if link.kind == "article"} - known_article_links
                known_article_links.update(new_article_links)
                track_funnel(site["id"], "article_titles_rejected",
                             link_diagnostics.get("irrelevant_articles", 0))
                track_funnel(site["id"], "article_links_discovered", len(new_article_links))
                if candidate.kind == "search" or (candidate.kind == "pagination" and candidate.search_query):
                    query = candidate.search_query or candidate.title.removeprefix("站内搜索：").strip()
                    track_funnel(site["id"], "search_pages_opened")
                    track_query(site["id"], query, "search_pages_opened")
                    track_query(site["id"], query, "article_titles_rejected",
                                link_diagnostics.get("irrelevant_articles", 0))
                    for link in links:
                        key = page_key(link.url)
                        if link.kind == "article" and key in new_article_links:
                            article_query_origins[key] = (site["id"], query)
                            track_query(site["id"], query, "article_links_discovered")
                if candidate.kind == "article":
                    track_article_stage(site["id"], final_url, "article_pages_opened")
                if candidate.kind in {"column", "search", "pagination"}:
<<<<<<< HEAD
                    branch = candidate.branch or pagination_branch(final_url)
                    empty_pages_by_branch[branch] = (0 if new_article_links else
=======
                    branch = candidate.branch or pagination_branch(final_url, site)
                    # A video page full of new articles is not empty just because
                    # its headlines omit this request's location/theme words.
                    raw_video_links = set(link_diagnostics.get("video_column_article_urls", []))
                    new_video_links = raw_video_links - known_video_column_links
                    known_video_column_links.update(raw_video_links)
                    page_has_new_articles = bool(new_video_links) if candidate.video_route else bool(new_article_links)
                    empty_pages_by_branch[branch] = (0 if page_has_new_articles else
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                                                     empty_pages_by_branch.get(branch, 0) + 1)
                    if empty_pages_by_branch[branch] >= config.MAX_EMPTY_PAGINATION_PAGES:
                        paused_branches.add(branch)
                        progress(f"  [停止该栏翻页] 连续 {empty_pages_by_branch[branch]} 页未发现新的相关文章，继续探索其他入口")
                        failures.append({"url": final_url, "reason": "该栏目连续多页没有新的相关文章，停止翻页"})
                for link in links:
<<<<<<< HEAD
=======
                    if link.kind == "embedded_player":
                        continue
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                    if link.kind != "pagination" or link.branch not in paused_branches:
                        queue.add(link)
                visited.append({"url": final_url, "title": candidate.title, "site": site["name"],
                                "site_id": site["id"],
                                "status": "read", "kind": candidate.kind, "discovered_links": len(links),
                                "new_article_links": len(new_article_links),
<<<<<<< HEAD
                                "pagination_links": sum(link.kind == "pagination" for link in links)})
                if candidate.kind != "article":
=======
                                "pagination_links": sum(link.kind == "pagination" for link in links),
                                "link_diagnostics": link_diagnostics})
                if candidate.kind not in {"article", "embedded_player"}:
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                    progress(f"  发现 {len(links)} 个相关文章/栏目/搜索/翻页入口（含 {visited[-1]['pagination_links']} 个翻页链接）；按相关度择优")
                    continue

                if is_embedded_player:
                    article = parent_articles.get(page_key(candidate.parent_url))
                    if article is None:
                        failures.append({"url": final_url, "title": candidate.title,
                                         "reason": "播放器页缺少已验证的关联文章"})
                        continue
                    media_from_player = extract_video_player_media(html, final_url)
                    visited[-1]["parent_article_url"] = article.url
                    if not media_from_player:
                        failures.append({"url": final_url, "article_url": article.url,
                                         "reason": "同站播放器页未公开明确的可下载视频地址"})
                        progress("  [播放器未交付] 页面未提供明确的视频文件直链")
                        continue
                else:
                    article = extract_article(html, final_url)
                    if not article.is_article:
                        failures.append({"url": final_url, "title": candidate.title, "reason": "未识别到独立文章正文"})
                        progress("  [页面跳过] 未识别到独立文章正文")
                        continue
                    articles_read += 1
                    track_article_stage(site["id"], article.url, "article_bodies_recognized")
                article_page_url = article.url
                location = city_evidence(article, plan)
                visited[-1]["city_match"] = location
                district = district_evidence(article.title, article.text,
                    " ".join(m.caption for m in article.media), plan)
                visited[-1]["district_match"] = district
                extracted_media = media_from_player if is_embedded_player else article.media
                visited[-1]["media_before_request_filter"] = {
                    kind: sum(m.media_type == kind for m in extracted_media)
                    for kind in ("image", "video")}
                if discovery_only:
                    source_media = media_from_player if is_embedded_player else article.media
                    request_matches = article_matches_targets(article, plan)
                    discovery_articles.append({"site_id": site["id"], "article_url": article.url,
                        "page_url": final_url, "title": article.title, "body_selector": article.body_selector,
                        "article_text_excerpt": article.text[:1200], "city_match": location,
                        "request_matches": request_matches,
                        "passes_pre_model_filter": location["status"] == "confirmed" and request_matches
                            and district["status"] not in {"mismatch", "uncertain"},
                        "videos": [{"url": m.url, "caption": m.caption, "locator": m.locator,
                                    "hls": urlsplit(m.url).path.lower().endswith(".m3u8")}
                                   for m in source_media if m.media_type == "video"],
                        "player_urls": list(article.video_embed_urls)})
                if location["status"] != "confirmed":
                    label = "与需求城市不符" if location["status"] == "mismatch" else "缺少可确认的城市/地点依据"
                    failures.append({"url": final_url, "title": article.title, "reason": label,
                                     "city_match": location})
                    progress("  [城市归属过滤] " + label + "，不下载素材")
                    continue
                track_article_stage(site["id"], article_page_url, "articles_with_confirmed_location")
                if district["status"] in {"mismatch", "uncertain"}:
                    label = "来源明确属于其他区县" if district["status"] == "mismatch" else "来源缺少所选区县的明确依据"
                    failures.append({"url": final_url, "title": article.title,
                                     "reason": label, "district_match": district})
                    progress("  [区县前置过滤] " + label + "，不下载、不调用模型")
                    continue
                score, reason = article_score(article.title or candidate.title, plan)
                visited[-1]["relevance_score"] = score
                visited[-1]["relevance_reason"] = reason
<<<<<<< HEAD
=======
                commercial = scenic_commercial_reason(article.title, plan, article.text)
                if commercial:
                    failures.append({"url": final_url, "title": article.title, "reason": commercial})
                    progress("  [免费前置过滤] " + commercial)
                    continue
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                if not article_matches_targets(article, plan):
                    failures.append({"url": final_url, "title": article.title, "reason": "正文与图注不匹配指定对象或主题，跳过下载和模型审核"})
                    progress("  [需求过滤] 正文与图注不匹配指定对象或主题，跳过素材下载及模型审核")
                    continue
                track_article_stage(site["id"], article_page_url, "articles_matching_request")
                # Headline score orders discovery; verified independent body,
                # location and theme evidence qualify an already-open article.
                if not is_embedded_player:
                    parent_articles[page_key(article.url)] = article
                    for link in links:
                        if link.kind == "embedded_player":
                            queue.add(link)
                    if plan["media_type"] in {"video", "all"}:
                        for embed_url in article.video_embed_urls:
                            if urlsplit(embed_url).hostname not in site["hosts"]:
                                safe = urlsplit(embed_url)._replace(query="", fragment="").geturl()
                                failures.append({"url": safe, "article_url": article.url,
                                                 "title": article.title,
                                                 "reason": "外站播放器仅记录引用，不访问或下载"})
                source_media = media_from_player if is_embedded_player else article.media
                media_items = [m for m in source_media
                               if plan["media_type"] == "all" or m.media_type == plan["media_type"]]
                track_article_stage(site["id"], article_page_url, "media_found", len(media_items))
                for media in media_items:
                    found_media[media.media_type].add(media.url)
                    if not discovery_only:
                        candidate_sources.setdefault(article.url, {"url": article.url, "title": article.title,
                            "text": article.text, "published_at": article.published_at,
                            "body_selector": article.body_selector, "site_id": site["id"],
                            "city_match": location, "district_match": district})
                        candidate_inventory.setdefault(media.url, {
                            **asdict(media), "article_url": article.url, "site_id": site["id"],
                            "status": "pending_review", "review_priority": scenic_review_priority(media, article, plan)})
                video_candidates += sum(m.media_type == "video" for m in media_items)
<<<<<<< HEAD
                media_items.sort(key=lambda media: media.media_type != "video")
                for media in media_items:
                    if budget.candidates >= budget.max_candidates:
                        break
                    if media.url.lower().split("?", 1)[0].endswith(".m3u8"):
                        failures.append({"url": media.url, "article_url": article.url,
                                        "reason": "HLS 播放清单不是可直接交付的视频文件"})
                        continue
                    if media.url in attempted:
                        continue
                    attempted.add(media.url)
                    budget.take("candidates")
                    aid = _asset_id(media.url)
                    temp = download_root / (aid + ".part")
                    try:
                        response = web.download(media.url, temp, media.media_type, article.url)
                        suffix = _extension(media, response)
                        final_file = download_root / (aid + suffix)
                        temp.replace(final_file)
                        _check_media(final_file, media.media_type)
                        progress(f"[素材筛选] {media.media_type} {aid}")
                        review = review_asset(model, media.media_type, final_file, article, media, plan)
                        progress("  [" + review["decision"] + "] " + review["description"])
                        record = {"id": aid, "media_type": media.media_type, "download": final_file,
                                  "url": media.url, "article": article, "media": media, "review": review}
                        requirement_ok = (not plan.get("targets") or review.get("requirement_status") == "match")
                        if review["decision"] == "keep" and requirement_ok and review.get("requirement_status") != "mismatch":
                            approved.append(record)
                        else:
                            if review["decision"] in {"review", "keep"}:
                                review["decision"] = "review"
                                progress("  [待核实不保留] " + review.get("reason", "未通过本次审核"))
                            failures.append({"id": aid, "url": media.url, "article_url": article.url,
                                "title": article.title, "decision": review["decision"],
                                "reason": review.get("reason", "未达到本轮需求匹配标准")})
                            final_file.unlink(missing_ok=True)
                    except ModelUnavailable:
                        raise
                    except BudgetExceeded:
                        raise
                    except CollectionError as exc:
                        temp.unlink(missing_ok=True)
                        failures.append({"id": aid, "url": media.url, "article_url": article.url, "reason": str(exc)})
                        progress("  [候选未交付] " + str(exc))
                    except Exception as exc:
                        temp.unlink(missing_ok=True)
                        error = f"素材处理失败：{type(exc).__name__}: {exc}"
                        failures.append({"id": aid, "url": media.url, "article_url": article.url,
                                         "reason": error})
                        progress("  [候选未交付] " + error)
                progress(f"  {_collection_progress(approved)}；候选 {budget.candidates}/{budget.max_candidates}；已打开 {budget.pages} 页；模型 {budget.calls} 次")
=======
                if discovery_only:
                    progress(f"  [只发现不下载] 本文提取{sum(m.media_type == 'video' for m in media_items)}个视频地址；未验证可下载、画面或审核结果")
                    continue
                media_items.sort(key=lambda media: (media.media_type != "video",
                                                     -scenic_review_priority(media, article, plan)))
                if plan["media_type"] == "all" and not limits_by_type:
                    videos = [m for m in media_items if m.media_type == "video"]
                    images = [m for m in media_items if m.media_type == "image"]
                    batch = max(0, config.MIXED_IMAGE_REVIEW_BATCH)
                    if len(images) > batch:
                        deferred_image_batches.append((images[batch:], article, location, site, article_page_url))
                        progress(f"  [分散图片审核] 本文先处理最多{batch}张图片，其余{len(images) - batch}张留待页面发现后处理，不作拒绝")
                    process_media(videos + images[:batch], article, location, site, article_page_url)
                else:
                    process_media(media_items, article, location, site, article_page_url)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
            except ModelUnavailable:
                raise
            except BudgetExceeded:
                raise
            except CollectionError as exc:
                failures.append({"url": candidate.url, "title": candidate.title, "reason": str(exc)})
                progress("  [页面跳过] " + str(exc))
            except Exception as exc:
                failures.append({"url": candidate.url, "title": candidate.title,
                                 "reason": f"页面处理失败：{type(exc).__name__}: {exc}"})

        if deferred_review_batches or deferred_image_batches:
            progress("[处理预留候选] 页面发现阶段结束，先保障图片和视频各自预留内的审核机会，再共享剩余次数")
            pending_media = []
            for items, article, location, site, article_page_url in deferred_review_batches + deferred_image_batches:
                for index, media in enumerate(items):
                    pending_media.append((media, article, location, site, article_page_url, index))
            pending_media.sort(key=lambda row: (
                -scenic_review_priority(row[0], row[1], plan), row[0].media_type != "video", row[5]))
            if review_reservation:
                reservation_draining = True
                for media, article, location, site, article_page_url, _ in pending_media:
                    if calls_by_type[media.media_type] >= review_reservation[media.media_type]:
                        continue
                    budget.check()
                    if budget.candidates >= budget.max_candidates:
                        raise BudgetExceeded(f"达到候选素材总额度 {budget.max_candidates}")
                    process_media([media], article, location, site, article_page_url)
            reservation_active = False
            reservation_draining = False
            progress("[释放混合审核预留] 两类预留内的可处理候选已遍历，未用次数回到共享额度；总上限不变")
            for media, article, location, site, article_page_url, _ in pending_media:
                budget.check()
                if budget.candidates >= budget.max_candidates:
                    raise BudgetExceeded(f"达到候选素材总额度 {budget.max_candidates}")
                process_media([media], article, location, site, article_page_url)
        reservation_active = False
        if budget.pages >= budget.max_pages:
            raise BudgetExceeded(f"达到网页总额度 {budget.max_pages}")

        if plan["media_type"] in {"video", "all"} and articles_read and not video_candidates:
            failures.append({"reason": "本轮成功解析的文章中未提取到视频地址；不代表网站没有视频"})
        status = "采集完成"
        reason = "当前发现的相关文章/栏目队列已探索完毕；" + _collection_progress(approved)
        if failures:
            from collections import Counter
            counts = Counter(row["reason"] for row in failures)
            progress("[失败汇总] " + "；".join(f"{key}（{count} 项）" for key, count in counts.most_common(3)))
        report = {"status": status, "reason": reason, "plan": plan, "pages_read": budget.pages,
                  "review_allocation": {"limits": limits_by_type, "calls": dict(calls_by_type),
                                        "skipped_before_download": dict(skipped_by_type)},
                  "candidates_attempted": budget.candidates, "model_calls": budget.calls,
                  "requests": budget.requests, "elapsed_seconds": round(time.monotonic() - budget.started, 1),
                  "started_at": run_started, "visited_pages": visited, "failures": failures,
                  "selected_asset_ids": [x["id"] for x in approved],
                  "city_match_counts": _city_match_counts(visited),
                  "site_diagnostics": _site_diagnostics(sites, visited, failures),
                  "funnel_counts": funnel_snapshot()}
        report.update(_collection_counts(approved, budget))
<<<<<<< HEAD
        _publish(approved, plan, report, stage, progress)
=======
        save_result(report)
        return report
    except KeyboardInterrupt:
        report = {"status": "用户停止", "reason": "用户中止；已保存此前审核通过的素材；" + _collection_progress(approved),
                  "plan": plan, "pages_read": budget.pages,
                  "review_allocation": {"limits": limits_by_type, "calls": dict(calls_by_type),
                                        "skipped_before_download": dict(skipped_by_type)},
                  "candidates_attempted": budget.candidates, "model_calls": budget.calls,
                  "requests": budget.requests, "elapsed_seconds": round(time.monotonic() - budget.started, 1),
                  "started_at": run_started, "visited_pages": visited, "failures": failures,
                  "selected_asset_ids": [x["id"] for x in approved],
                  "city_match_counts": _city_match_counts(visited),
                  "site_diagnostics": _site_diagnostics(sites, visited, failures),
                  "funnel_counts": funnel_snapshot()}
        report.update(_collection_counts(approved, budget))
        save_result(report)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        return report
    except ModelUnavailable as exc:
        report = {"status": "模型停止", "reason": str(exc), "plan": plan, "pages_read": budget.pages,
                  "review_allocation": {"limits": limits_by_type, "calls": dict(calls_by_type),
                                        "skipped_before_download": dict(skipped_by_type)},
                  "candidates_attempted": budget.candidates, "model_calls": budget.calls,
                  "requests": budget.requests, "failures": failures, "visited_pages": visited,
                  "started_at": run_started,
                  "elapsed_seconds": round(time.monotonic() - budget.started, 1),
                  "selected_asset_ids": [x["id"] for x in approved],
                  "city_match_counts": _city_match_counts(visited),
                  "site_diagnostics": _site_diagnostics(sites, visited, failures),
                  "funnel_counts": funnel_snapshot()}
        report.update(_collection_counts(approved, budget))
        report["reason"] += "；" + _collection_progress(approved)
        # No further model work: publish only records already reviewed in this run.
<<<<<<< HEAD
        _publish(approved, plan, report, stage, progress)
=======
        save_result(report)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        raise
    except BudgetExceeded as exc:
        failures.append({"reason": str(exc)})
        report = {"status": "预算停止", "reason": str(exc), "plan": plan, "pages_read": budget.pages,
                  "review_allocation": {"limits": limits_by_type, "calls": dict(calls_by_type),
                                        "skipped_before_download": dict(skipped_by_type)},
                  "candidates_attempted": budget.candidates, "model_calls": budget.calls,
                  "requests": budget.requests, "elapsed_seconds": round(time.monotonic() - budget.started, 1),
                  "started_at": run_started, "visited_pages": visited, "failures": failures,
                  "selected_asset_ids": [x["id"] for x in approved],
                  "city_match_counts": _city_match_counts(visited),
                  "site_diagnostics": _site_diagnostics(sites, visited, failures),
                  "funnel_counts": funnel_snapshot()}
        report.update(_collection_counts(approved, budget))
        report["reason"] += "；" + _collection_progress(approved)
<<<<<<< HEAD
        _publish(approved, plan, report, stage, progress)
=======
        save_result(report)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        return report
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)


def _city_match_counts(visited):
    counts = {"confirmed": 0, "mismatch": 0, "uncertain": 0}
    for page in visited:
        location = page.get("city_match")
        if location and location.get("status") in counts:
            counts[location["status"]] += 1
    return counts


def _site_diagnostics(sites, visited, failures):
    result = []
    for site in sites:
        hostnames = set(site["hosts"])
        pages = [page for page in visited if page.get("site_id") == site["id"]]
        errors = [failure for failure in failures
                  if urlsplit(failure.get("url", "")).hostname in hostnames
                  and any(marker in failure.get("reason", "") for marker in
                          ("读取失败/超时", "站点访问规则", "返回 HTTP", "跳转次数过多",
                           "拒绝从 HTTPS 降级", "域名解析失败"))]
        result.append({
            "site_id": site["id"], "name": site["name"], "url": site["url"],
            "status": ("partial" if errors else "reachable") if pages
                      else "unavailable" if errors else "not_checked",
            "pages_read": len(pages), "page_failures": len(errors),
            "error_samples": [{
                "url": urlsplit(row.get("url", ""))._replace(query="", fragment="").geturl(),
                "reason": row["reason"],
            } for row in errors[:3]],
        })
    return result


def remove_legacy_review(output_dir):
    """Remove only the retired sibling review folder; never touch shared approved assets."""
    root = Path(output_dir).resolve()
    target = root / "review"
    if target.is_symlink() or target.is_junction():
        raise CollectionError("旧 review 是目录链接，未自动删除")
    if target.exists():
        if not target.is_dir() or target.resolve().parent != root:
            raise CollectionError("旧 review 路径异常，未自动删除")
        shutil.rmtree(target)


<<<<<<< HEAD
def _publish(approved, plan, report, stage, progress):
    out = config.OUTPUT_DIR
=======
def _publish(approved, plan, report, stage, progress, *, output_dir=None, sites=None):
    city = plan.get("city", config.CITY)
    out = Path(output_dir or config.output_dir_for_city(city))
    report["output_dir"] = str(out.resolve())
    sites = list(sites if sites is not None else config.sites_for_city(city))
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    out.mkdir(parents=True, exist_ok=True)
    remove_legacy_review(out)
    if not approved:
        # Preserve the last usable package when this run found nothing to replace it with.
        _json(out / "collection_report.json", report)
        progress("未找到合格素材；上次 assets 和素材清单保持不变，失败原因已写入 collection_report.json")
        return
    assets_stage = stage / "assets"
    assets_stage.mkdir(exist_ok=True)
    source_rows, research_rows = {}, []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for item in approved:
        aid, article, review = item["id"], item["article"], item["review"]
        dest = assets_stage / item["download"].name
        shutil.copy2(item["download"], dest)
        source_id = "source_" + hashlib.sha256(article.url.encode()).hexdigest()[:12]
        source_rows[source_id] = {"id": source_id, "type": "official_article", "title": article.title,
            "publisher": next((s["name"] for s in config.OFFICIAL_SITES if urlsplit(article.url).hostname in s["hosts"]), "官网"),
            "url": article.url, "published_at": article.published_at, "accessed_at": now,
            "evidence": item["media"].caption or item["media"].nearby_context or article.text[:1200] or article.title,
            "article_text": article.text,
<<<<<<< HEAD
            "media_locator": item["media"].locator}
=======
            "city_match": item.get("city_match", city_evidence(article, plan)),
            "district_match": district_evidence(article.title, article.text, item["media"].caption, plan),
            "media_locator": item["media"].locator,
            "media_nearby_text": item["media"].nearby_context}
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        if item["media"].media_type == "video":
            desc = review["description"]
            basis = "source_article_text_video_not_visually_verified"
            uncertainties = list(dict.fromkeys([*review.get("uncertainties", []), "未核实实际视频画面、声音和剪辑内容"]))
        else:
            desc = review["description"]
            basis = "direct_image_model_review"
            uncertainties = review.get("uncertainties", [])
            if review.get("requirement_status") != "match":
                uncertainties = list(dict.fromkeys([*uncertainties, "图片与指定地点/对象未能由来源确认"]))
        relative = "assets/" + dest.name
        research_rows.append({"id": aid, "media_type": item["media"].media_type, "file_path": relative,
            "title": article.title, "description": desc, "description_basis": basis,
            "source_url": article.url, "source_ids": [source_id], "fact_refs": [],
<<<<<<< HEAD
=======
            "city_match": item.get("city_match", city_evidence(article, plan)),
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
            "media_caption": item["media"].caption,
            "media_nearby_text": item["media"].nearby_context,
            "request_match": {"status": review.get("requirement_status", "uncertain"),
                              "evidence": review.get("requirement_evidence", "")},
            "license_status": "unknown", "license": "待确认；未检查授权范围",
            "keywords": review.get("tags", []), "uncertainties": uncertainties})
    fact_rows = populate_fact_links(research_rows, list(source_rows.values()), plan)
    package = {
        "research.json": {"schema_version": "1.0", "city": plan["city"], "request": plan["raw_request"],
                          "assets": research_rows},
        "fact.json": {"schema_version": "1.0", "city": plan["city"], "facts": fact_rows},
        "sources.json": {"schema_version": "1.0", "city": plan["city"], "sources": list(source_rows.values())},
        "collection_report.json": report,
    }
    readme = (plan["city"] + "文旅素材交付\n\n"
        "assets/：本轮模型筛选通过并下载的素材。\n"
        "仅保留通过审核的素材；待核实和不通过的文件不保留，原因记录在 collection_report.json。\n"
        "research.json：素材、文件位置、一句话概括、需求匹配和核实状态。\n"
        "fact.json：从来源正文、标题或图注摘录的相关陈述，evidence_type标明位置；status 为 source_text_unverified 表示尚未独立核实。\n"
        "sources.json：文章出处与素材关联信息。\n"
        "collection_report.json：需求、访问额度、搜索记录、失败原因、通过数量及停止原因。\n\n"
        "图片描述来自视觉模型；视频描述仅根据文章文字，实际视频画面未核实。" )
    new_assets = out / ".assets_new"
    old_assets = out / ".assets_previous"
    for path in (new_assets, old_assets):
        if path.is_symlink():
            raise CollectionError("交付目录是符号链接，已停止发布")
        if path.exists():
            shutil.rmtree(path)
    assets_stage.rename(new_assets)
    moved_old = False
    published = False
    try:
        target = out / "assets"
        if target.exists():
            target.rename(old_assets)
            moved_old = True
        new_assets.rename(target)
        published = True
        for name, value in package.items():
            temp = out / ("." + name + ".new")
            _json(temp, value)
            temp.replace(out / name)
        (out / "README.md.new").write_text(readme, encoding="utf-8")
        (out / "README.md.new").replace(out / "README.md")
    except Exception:
        if published and (out / "assets").exists():
            shutil.rmtree(out / "assets")
        if moved_old and old_assets.exists():
            old_assets.rename(out / "assets")
        raise
    finally:
        if old_assets.exists():
            shutil.rmtree(old_assets)
    progress(f"本轮 {report['status']}：交付 {len(approved)} 项；共享目录已覆盖：{out}")

