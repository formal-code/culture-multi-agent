"""发现真实链接并定位正文；不推测下载地址，不把推荐图当作文章插图。"""
import re
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit, parse_qsl

from bs4 import BeautifulSoup

import config
<<<<<<< HEAD
from config import TOURISM_TERMS
from culture.ranking import canonical_url, worth_opening, content_title
from culture.types import Article, Candidate, Media, Plan
from culture.intent import finalize_intent
=======
from culture.location import district_evidence, district_landmarks
from config import TOURISM_TERMS, NEWS_NOISE
from culture.ranking import canonical_url, worth_opening, content_title, scenic_commercial_reason
from culture.types import Article, Candidate, Media, Plan
from culture.intent import (finalize_intent, matches_theme_context, matches_seaside_context,
                            tourism_editorial_scope, tourism_body_evidence)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e

BODY_SELECTORS = (
    ".wenzhang", ".article-body", ".TRS_Editor", "#zoom", "#zoomcon", "#endText", ".endText",
    "#articleContent", "#article-content",
    ".article-content", ".article_content", ".article-cont", ".news_content",
    ".news-content", ".news-con", ".detail-content", ".content-article", ".content_main",
    ".m-txt", ".m-pic-3",
    "[itemprop=articleBody]", "article", "main", ".content", "#content",
)
NOISE_SELECTORS = (
    "nav,header,footer,aside,.nav,.footer,.header,.related,.recommend,"
    ".related-news,.recommend-list,.share,.copyright,.breadcrumb,.advertisement,"
    ".bdsharebuttonbox,.pagination,script,style,noscript"
)
SKIP_SUFFIX = re.compile(r"\.(?:jpg|jpeg|png|webp|gif|svg|pdf|docx?|xlsx?|zip|css|js|mp4|m3u8|mp3)(?:$|\?)", re.I)
ARTICLE_PATH = re.compile(r"(?:doc_[^/]+|/\d{6,8}/[^/]+|\.(?:s?html?))$", re.I)
SEARCH_FIELDS = {"q", "query", "keyword", "keywords", "searchword", "searchtext", "wd", "key"}
<<<<<<< HEAD
=======
DIAGNOSTIC_SAMPLE_LIMIT = 5
VIDEO_PLAYER_HINT = re.compile(
    r"视频|播放器|player|video|txp|bilibili|youku|iqiyi|v\.qq\.com", re.I
)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e


def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _content_heading(soup):
    for heading in soup.select("h1, h2"):
        classes = " ".join(heading.get("class", [])).lower()
        if heading.find_parent(["header", "nav"]) or re.search(r"logo|nav|header", classes):
            continue
        title = clean(heading.get_text(" "))
        if 2 <= len(title) <= 220:
            return title
    return ""


def real_url(base, value):
    if not isinstance(value, str):
        return ""
    value = value.strip().replace("\\/", "/").replace("&amp;", "&")
    if not value or value.startswith(("#", "data:", "javascript:", "blob:", "mailto:", "tel:")):
        return ""
    url = urljoin(base, value)
    p = urlsplit(url)
    if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password:
        return ""
    return canonical_url(url)


def normalize_plan(plan):
    # Request analysis currently returns a JSON-shaped dict for report serialization.
    # Normalize it at this boundary because the discovery helpers use Plan attributes.
    plan = finalize_intent(plan)
    return Plan(raw_request=plan.get("raw_request", ""), city=plan.get("city", "聊城"),
                districts=plan.get("districts", []), targets=plan.get("targets", []),
                themes=plan.get("themes", []), exclude_terms=plan.get("exclude_terms", []),
<<<<<<< HEAD
                media_type=plan.get("media_type", "all"))
=======
                media_type=plan.get("media_type", "all"),
                search_keywords=plan.get("search_keywords", []))
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e


def pagination_branch(url, site=None):
    """Keep each column/search chain's unproductive pagination count separate."""
    p = urlsplit(url)
    node = re.fullmatch(r"(.*/node_\d+)(?:_\d+)?\.(s?html?)", p.path, re.I)
    indexed = re.fullmatch(r"(.*/(?:Video|News)-index(?:-s\d+-\d+)*)(?:-p-\d+)?\.html", p.path, re.I)
    path = p.path if p.path.endswith("/") else p.path.rsplit("/", 1)[0] + "/"
<<<<<<< HEAD
    if "search" in p.path.lower():
        path = p.path
=======
    if node:
        path = node.group(1) + "." + node.group(2)
    elif indexed:
        path = indexed.group(1) + ".html"
    if "search" in p.path.lower():
        path = p.path
    page_fields = {"page", "p", "pageno", "pagenum", "pageindex", "offset"}
    if (site and site.get("id") == "tourism" and p.hostname == "whlyj.qingdao.gov.cn"
            and p.path == "/wlzx/index.shtml"):
        page_fields.add("i")
    for endpoint in (site or {}).get("search_endpoints", []):
        configured = urlsplit(endpoint["url"])
        if (p.scheme, p.netloc, p.path) == (configured.scheme, configured.netloc, configured.path):
            page_fields.update(endpoint.get("page_fields", []))
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    query = [(key, value) for key, value in parse_qsl(p.query, keep_blank_values=True)
             if key.lower() not in {"page", "p", "pageno", "pagenum", "pageindex", "offset"}]
    return urlunsplit(("", p.netloc, path, urlencode(sorted(query)), ""))


def official_page_url(base, value, site):
    url = real_url(base, value)
    if not url or urlsplit(url).hostname not in site["hosts"]:
        return ""
    # Canonicalize newly found pages to the configured website scheme before first use.
    # This never retries denied URLs via an alternate scheme or changes media URLs.
    if site.get("prefer_https"):
        p = urlsplit(url)
        url = urlunsplit(("https", p.netloc, p.path, p.query, ""))
    return url


def is_article_url(url):
    path = urlsplit(url).path
    filename = path.rsplit("/", 1)[-1]
    is_listing = re.search(r"(?:^|[-_])(?:index|list|search|channel)(?:[-_]|\.|$)",
                           filename, re.I)
    is_listing = is_listing or re.fullmatch(r"node_\d+(?:_\d+)?\.(?:s?html?)", filename, re.I)
    return bool(ARTICLE_PATH.search(path)) and not is_listing


def search_endpoint_url(base, value, site):
    """Restrict search hosts to verified endpoint paths and fixed site scope."""
    url = real_url(base, value)
    if not url:
        return ""
    parsed = urlsplit(url)
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    for endpoint in site.get("search_endpoints", []):
        configured = urlsplit(endpoint["url"])
        if ((parsed.scheme, parsed.netloc, parsed.path) !=
                (configured.scheme, configured.netloc, configured.path)):
            continue
        allowed = {endpoint["query_field"], *endpoint.get("fixed_params", {}),
                   *endpoint.get("page_fields", [])}
        if any(key not in allowed for key, _ in pairs) or len({k for k, _ in pairs}) != len(pairs):
            continue
        params = dict(pairs)
        if any(params.get(key) != str(expected)
               for key, expected in endpoint.get("fixed_params", {}).items()):
            continue
        if not params.get(endpoint["query_field"], "").strip():
            continue
        return url
    return ""


def _record_link_diagnostic(diagnostics, key, url="", title="", reason=""):
    if diagnostics is None:
        return
    diagnostics[key] = diagnostics.get(key, 0) + 1
    if reason and key == "irrelevant_articles":
        samples = diagnostics.setdefault("rejected_article_samples", [])
        if len(samples) < DIAGNOSTIC_SAMPLE_LIMIT:
            parsed = urlsplit(url)
            samples.append({"url": urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", "")),
                            "title": title[:120], "reason": reason})
    if not reason or len(diagnostics["samples"]) >= DIAGNOSTIC_SAMPLE_LIMIT:
        return
    parsed = urlsplit(url)
    safe_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    diagnostics["samples"].append({"url": safe_url, "title": title[:120], "reason": reason})


def pagination_link(link, title, url, page_url, page_kind):
    """Accept only real pagination URLs within the current list/search path."""
    if page_kind in {"home", "article", "search_entry"}:
        return False
    if page_kind is None and (urlsplit(page_url).path == "/" or is_article_url(page_url)):
        return False
    current, target = urlsplit(page_url), urlsplit(url)
    if current.hostname != target.hostname or current.path == "/":
        return False
    if (current.path, current.query) == (target.path, target.query):
        return False
    parent = current.path if current.path.endswith("/") else current.path.rsplit("/", 1)[0] + "/"
    same_branch = pagination_branch(page_url) == pagination_branch(url)
    if target.path != current.path and (parent == "/" or not target.path.startswith(parent)) and not same_branch:
        return False
    label = re.sub(r"[\s<>›»→·\[\]]", "", title)
    rel_next = "next" in [str(x).lower() for x in link.get("rel", [])]
    next_label = label.lower() in {"下一页", "下页", "后页", "next"}
    numeric = bool(re.fullmatch(r"\d{1,4}", label))
    pager = link.find_parent(class_=re.compile(r"pag(?:e|ination)|fenye|turn", re.I))
<<<<<<< HEAD
    return rel_next or next_label or (numeric and pager is not None)
=======
    current_node = re.fullmatch(r"(.*/node_\d+)(?:_\d+)?\.(s?html?)", current.path, re.I)
    target_node = re.fullmatch(r"(.*/node_\d+)(?:_\d+)?\.(s?html?)", target.path, re.I)
    if re.fullmatch(r"/(?:Video|News)-index(?:-s\d+-\d+)*(?:-p-\d+)?\.html", current.path, re.I):
        if not same_branch:
            return False
        if numeric:
            return True
    if current_node and target_node:
        if current_node.group(1, 2) != target_node.group(1, 2) or current.query != target.query:
            return False
        if numeric:
            return True
    return rel_next or next_label or (numeric and pager is not None)


def script_pagination_links(soup, page_url, site, depth, *, page_kind=None,
                            video_route="", search_query=""):
    """Decode the observed publisher paging call, never execute page scripts."""
    if page_kind not in {"column", "pagination"} or urlsplit(page_url).hostname != "qingdao.dzwww.com":
        return []
    helper = "https://www.dzwww.com/tpl/v2015/js/xilan2015.js"
    if not any(real_url(page_url, script.get("src")) == helper for script in soup.find_all("script")):
        return []
    results = []
    pattern = re.compile(r'''myClipPage\s*\(\s*L[.]tool[.]createClipPage\s*\(\s*([0-9]+)\s*,\s*([0-9]+)\s*\)\s*,\s*["']([A-Za-z0-9_-]+)["']\s*,\s*["'](s?html?)["']\s*\)''')
    for script in soup.find_all("script"):
        for match in pattern.finditer(script.get_text()):
            count, current = int(match[1]), int(match[2])
            name, ext = match[3], match[4]
            if not (0 <= current < count <= 10000) or current + 1 >= count:
                continue
            filename = urlsplit(page_url).path.rsplit("/", 1)[-1]
            expected = name + ("_" + str(current) if current else "") + "." + ext
            if filename and filename != expected:
                continue
            value = name + "_" + str(current + 1) + "." + ext
            url = official_page_url(page_url, value, site)
            if url:
                results.append(Candidate(url, "栏目脚本翻页：" + str(current + 2), site["id"],
                    "pagination", 8, depth + 1, "页面实际调用的已核实大众网分页函数",
                    branch=pagination_branch(page_url, site), video_route=video_route,
                    search_query=search_query))
    return results


def qingdao_tourism_pagination_links(soup, page_url, site, depth, *, page_kind=None):
    """Follow only the verified page-index contract on the Qingdao tourism list."""
    parsed = urlsplit(page_url)
    if (page_kind not in {"column", "pagination"} or site.get("id") != "tourism"
            or parsed.hostname != "whlyj.qingdao.gov.cn"
            or parsed.path != "/wlzx/index.shtml"):
        return []
    helper = "http://whlyj.qingdao.gov.cn/images/pageTotalChangeInfo_newsList.js"
    if not any(real_url(page_url, script.get("src")) == helper
               for script in soup.find_all("script")):
        return []
    inline = "\n".join(script.get_text() for script in soup.find_all("script")
                       if not script.get("src"))
    if not re.search(r"\bPAGE_COUNT\s*=", inline) or not re.search(
            r"\bPAGE_NAME\s*=\s*[\"']index[\"']", inline):
        return []
    if not re.search(r"\bPAGE_EXT\s*=\s*[\"']shtml[\"']", inline):
        return []
    if not re.search(r"url\s*:\s*[\"']\./", inline) or ".json" not in inline:
        return []
    count_match = re.search(r"\bPAGE_COUNT\s*=\s*[\"']?(\d+)[\"']?\s*;", inline)
    if not count_match:
        return []
    page_count = int(count_match.group(1))
    if not 1 < page_count <= 10000:
        return []
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if not query:
        page_index = 0
    elif len(query) == 1 and query[0][0] == "i" and query[0][1].isdigit():
        page_index = int(query[0][1])
    else:
        return []
    if not 0 <= page_index < page_count - 1:
        return []
    next_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path,
                           urlencode({"i": page_index + 1}), ""))
    return [Candidate(next_url, f"文旅资讯分页：第 {page_index + 2} 页", site["id"],
                      "pagination", 8, depth + 1, "页面声明的 i=N 分页参数及 JSON 列表数据",
                      branch=pagination_branch(page_url, site))]
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e


def find_links(html, page_url, site, plan, depth=0, *, page_kind=None, diagnostics=None,
               video_route="", search_query=""):
    plan = normalize_plan(plan)
    if diagnostics is not None:
        diagnostics.clear()
        diagnostics.update({"links_seen": 0, "invalid_or_unapproved_urls": 0,
                            "static_urls_skipped": 0, "invalid_titles": 0,
                            "irrelevant_articles": 0, "irrelevant_columns": 0,
                            "samples": []})
    soup = BeautifulSoup(html, "html.parser")
<<<<<<< HEAD
=======
    video_requested = plan.media_type in {"video", "all"}
    if video_requested and not video_route:
        video_route = next((url for url, media_type in site.get("entry_media_types", {}).items()
                            if media_type == "video" and canonical_url(url) == canonical_url(page_url)), "")
    if not video_requested:
        video_route = ""
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    found = {}
    for link in soup.select("a[href], a[data-href], a[data-url], button[data-href], button[data-url]"):
        if diagnostics is not None:
            diagnostics["links_seen"] += 1
        url = official_page_url(page_url, link.get("href"), site)
        if not url:
            url = official_page_url(page_url, link.get("data-href") or link.get("data-url"), site)
        if not url and page_kind in {"search", "pagination"} and search_endpoint_url(page_url, page_url, site):
            possible = search_endpoint_url(page_url, link.get("href"), site)
            if possible and pagination_branch(possible, site) == pagination_branch(page_url, site):
                url = possible
        if not url:
            _record_link_diagnostic(diagnostics, "invalid_or_unapproved_urls",
                                    reason="无效地址或不在该站主机名白名单")
            continue
<<<<<<< HEAD
=======
        if SKIP_SUFFIX.search(urlsplit(url).path):
            _record_link_diagnostic(diagnostics, "static_urls_skipped", url,
                                    reason="静态文件或媒体地址不是文章页")
            continue
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        title = clean(link.get("title") or link.get_text(" ", strip=True))
        if not title:
            img = link.find("img")
            title = clean(img.get("alt", "")) if img else ""
<<<<<<< HEAD
        if pagination_link(link, title, url, page_url, page_kind):
=======
        numeric_search_page = (search_query and search_endpoint_url(page_url, url, site)
                               and pagination_branch(url, site) == pagination_branch(page_url, site)
                               and bool(re.fullmatch(r"[0-9]{1,4}", title))
                               and canonical_url(url) != canonical_url(page_url))
        if numeric_search_page or pagination_link(link, title, url, page_url, page_kind):
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
            found[url] = Candidate(url, "栏目/搜索翻页：" + (title or "下一页"), site["id"],
                                   "pagination", 8, depth + 1, "页面实际提供的翻页链接",
                                    branch=pagination_branch(page_url, site), video_route=video_route,
                                    search_query=search_query)
            continue
        if len(title) < 2 or len(title) > 220:
            _record_link_diagnostic(diagnostics, "invalid_titles", url, title,
                                    "链接标题为空或长度超出限制")
            continue
        if site.get("search_enabled", True) and title in {"站内搜索", "搜索", "高级搜索", "全文搜索"}:
            found[url] = Candidate(url, title, site["id"], "search_entry", 9, depth + 1,
                                   "页面中的真实站内搜索入口")
            continue
        is_article = is_article_url(url)
        ok, score, reason = worth_opening(title, plan)
<<<<<<< HEAD
=======
        in_navigation = link.find_parent(["nav", "header", "footer", "aside"]) is not None
        if not in_navigation:
            in_navigation = any(re.search(r"(?:^|\s)(?:nav|header|footer|related|recommend)(?:\s|[-_]|$)",
                                          " ".join(parent.get("class", [])), re.I)
                                for parent in link.parents if getattr(parent, "attrs", None))
        if video_route and is_article and page_kind in {"column", "pagination"} and not in_navigation:
            if diagnostics is not None:
                diagnostics.setdefault("video_column_article_urls", []).append(url)
            compact_title = re.sub(r"\s+", "", content_title(title))
            # Open plausible video stories for body verification even when a
            # creative headline omits the literal theme. This is not approval.
            discovery_hints = (*plan.targets, *plan.themes, *plan.theme_keywords,
                               "航拍", "穿越", "老城", "夜景", "灯光秀", "海鸥", "冬游", "漫游", "美景",
                               "四季", "秋景", "春色", "水墨", "花海")
            if (not ok and any(term in compact_title for term in discovery_hints)
                    and district_evidence(compact_title, "", "", plan)["status"] != "mismatch"
                    and not any(term in compact_title for term in (*plan.exclude_terms, *NEWS_NOISE,
                                                                  "巴士", "驾驶员", "司机", "法院"))
                    and not scenic_commercial_reason(title, plan)):
                ok, score, reason = True, 1, "真实视频栏目中的内容线索，留待正文核实地点和主题"
        if search_query and is_article and search_endpoint_url(page_url, page_url, site):
            card = link.find_parent("li")
            snippet_node = card.select_one(".news") if card else None
            snippet = snippet_node.get_text("", strip=True) if snippet_node else ""
            context = title + " " + snippet[:1200]
            if (snippet and district_evidence(content_title(title), "", "", plan)["status"] != "mismatch"
                    and not scenic_commercial_reason(title, plan, snippet)
                    and (not plan.targets or any(target in context for target in plan.targets))
                    and matches_theme_context(context, plan)
                    and (not tourism_editorial_scope(plan) or tourism_body_evidence(title, snippet, "", plan))
                    and not any(term in context for term in plan.exclude_terms)):
                if not ok:
                    ok, score, reason = True, 1, "搜索结果摘要有对象及主题线索，留待独立文章正文复核"
                score += 30  # Prefer actual target/theme evidence over target-only news.
            elif (ok and score == 1 and snippet and plan.city in context
                  and "视频" in search_query and matches_theme_context(context, plan)):
                score = 150  # Scenic video result beats target-only news; body verifies target.
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        if is_article and not ok:
            _record_link_diagnostic(diagnostics, "irrelevant_articles", url, title,
                                    "文章标题相关度不足：" + reason)
            continue
        if not is_article:
            # 栏目只进入带主题/对象/区县或视频线索的入口，不穷举网站。
            city_terms = config.CITY_DEFAULT_TERMS.get(plan.city, TOURISM_TERMS)
            hints = (*plan.targets, *plan.themes, *plan.theme_keywords, *plan.districts, *plan.district_aliases,
<<<<<<< HEAD
                     *TOURISM_TERMS, "视频", "视听", "影像", "全景")
            if not any(t in title for t in hints):
=======
                     *city_terms, "视频", "视听", "影像", "全景")
            if not any(t in title for t in hints) and not matches_seaside_context(title, plan):
                _record_link_diagnostic(diagnostics, "irrelevant_columns", url, title,
                                        "栏目标题未命中需求主题或文旅线索")
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
                continue
            score = max(score, 2)
            if plan.media_type == "video" and any(t in title for t in ("视频", "视听", "影像")):
                score += 20
            reason = reason if score > 2 else "文旅或视频栏目入口"
        candidate = Candidate(url, title, site["id"], "article" if is_article else "column",
                              score, depth + 1, reason)
        if search_query and is_article:
            candidate.parent_url = page_url
            candidate.search_query = search_query
        # Only an actual video column or its content links inherit priority.
        # Navigation, related links and articles found inside another article do not.
        if video_requested and not is_article and (
                site.get("entry_media_types", {}).get(url) == "video"
                or any(term in title for term in ("视频", "视听", "影像"))
                or (video_route and urlsplit(video_route).hostname == urlsplit(url).hostname
                    and re.fullmatch(r"/Video-index(?:-s[0-9]+-[0-9]+)*(?:-p-[0-9]+)?[.]html",
                                     urlsplit(video_route).path, re.I)
                    and re.fullmatch(r"/Video-index(?:-s[0-9]+-[0-9]+)*(?:-p-[0-9]+)?[.]html",
                                     urlsplit(url).path, re.I))):
            candidate.video_route = url
        elif video_route and is_article and page_kind in {"column", "pagination"} and not in_navigation:
            candidate.video_route = video_route
            candidate.parent_url = page_url
        if url not in found or candidate.score > found[url].score:
            found[url] = candidate
    for candidate in script_pagination_links(soup, page_url, site, depth, page_kind=page_kind,
                                             video_route=video_route, search_query=search_query):
        found[candidate.url] = candidate
    for candidate in qingdao_tourism_pagination_links(soup, page_url, site, depth,
                                                      page_kind=page_kind):
        found[candidate.url] = candidate
    if page_kind == "article":
        for frame in soup.select("iframe[src]"):
            if not _is_video_player(frame):
                continue
            url = official_page_url(page_url, frame.get("src"), site)
            if not url or SKIP_SUFFIX.search(urlsplit(url).path):
                continue
            title = clean(frame.get("title") or frame.get("aria-label") or "视频播放器嵌入页")
            found[url] = Candidate(
                url, title, site["id"], "embedded_player", 50, depth + 1,
                "文章明确提供的同站视频播放器页面", parent_url=page_url, video_route=video_route,
            )
    # 站内查询只使用页面实际提供的 GET 表单、字段和隐藏参数。
    if site.get("search_enabled", True) and page_kind not in {"search", "pagination"}:
        found.update({c.url: c for c in search_links(soup, page_url, site, plan, depth)})
    result = sorted(found.values(), key=lambda c: (c.score, c.kind == "article"), reverse=True)[:config.MAX_LINKS_PER_PAGE]
    if diagnostics is not None:
        diagnostics["accepted_links"] = len(result)
        diagnostics["accepted_articles"] = sum(item.kind == "article" for item in result)
        diagnostics["accepted_columns"] = sum(item.kind == "column" for item in result)
        diagnostics["accepted_pagination"] = sum(item.kind == "pagination" for item in result)
        diagnostics["accepted_search_entries"] = sum(item.kind == "search_entry" for item in result)
        diagnostics["accepted_embedded_players"] = sum(item.kind == "embedded_player" for item in result)
    return result


def search_links(soup, page_url, site, plan, depth):
    intent = finalize_intent(plan)
    plan = normalize_plan(plan)
    results = []
    keywords = intent.get("search_terms", plan.theme_keywords)
    if not keywords and not plan.targets and tourism_editorial_scope(plan):
        # App defaults guide retrieval without fabricating a user theme.
        keywords = ["文旅", "风光", "古建", "非遗", "美食", "民俗"]
    if plan.districts and not plan.targets:
        keywords = list(dict.fromkeys([*plan.themes, *plan.search_keywords, *keywords]))
    if plan.targets and keywords:
        prefixes = [plan.city, *plan.districts[:2]]
        queries = [
            " ".join((prefix, target, keyword))
            for target in plan.targets
            for keyword in keywords
            for prefix in prefixes
        ]
    else:
        queries = list(plan.targets)
        for target in plan.targets:
            if plan.districts:
                queries.extend(district + " " + target for district in plan.districts[:2])
            queries.append(plan.city + " " + target)
    if keywords and not plan.targets:
        prefix = plan.districts[:1] or [plan.city]
<<<<<<< HEAD
        queries = [" ".join([*prefix, term]) for term in (plan.theme_keywords or ["文旅"])]
=======
        queries.extend(" ".join([*prefix, term]) for term in keywords)
    if not queries:
        # City-only requests remain useful: the model has already confirmed the
        # city, while broad retrieval terms are only discovery vocabulary.
        queries = [plan.city + " " + term
                   for term in config.CITY_DEFAULT_TERMS.get(plan.city, TOURISM_TERMS)]
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    queries = list(dict.fromkeys(queries))[:config.MAX_SEARCH_QUERIES]
    for form in soup.find_all("form"):
        if form.get("method", "get").lower() != "get":
            continue
<<<<<<< HEAD
        action = official_page_url(page_url, form.get("action") or page_url, site)
=======
        # A JavaScript-driven form without a real action does not establish a
        # search endpoint. Appending ?q= to an article/home merely rereads it.
        submit = form.get("onsubmit", "").strip()
        charset_only = submit.replace(" ", "").lower() in {
            "document.charset='utf-8';", 'document.charset="utf-8";',
            "document.charset='utf-8'", 'document.charset="utf-8"'}
        if submit and not charset_only:
            continue
        raw_action = clean(form.get("action"))
        if not raw_action:
            path = urlsplit(page_url).path
            if is_article_url(page_url) or not re.search(r"search|query|retriev", path, re.I):
                continue
        action = official_page_url(page_url, raw_action or page_url, site)
        endpoint = None
        if not action:
            raw_url = real_url(page_url, raw_action)
            endpoint = next((e for e in site.get("search_endpoints", [])
                             if raw_url and raw_url.split("?", 1)[0] == e["url"]), None)
            if endpoint:
                action = raw_url
        if charset_only and not (endpoint and endpoint.get("charset_only_submit")):
            continue
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        if not action:
            continue
        field = next((x for x in form.select("input[name]")
                      if x.get("name", "").lower() in SEARCH_FIELDS), None)
        if field is None:
            continue
        hidden = [(x["name"], x.get("value", "")) for x in form.select('input[type="hidden"][name]')]
        form_queries = queries
        if endpoint and (plan.targets or plan.districts) and keywords:
            # The endpoint already fixes the city; short target queries improve
            # recall, while article qualification still requires the theme.
            anchors = plan.targets or plan.districts
            short = [" ".join((target, keyword)) for target in anchors for keyword in keywords]
            if plan.media_type in {"video", "all"}:
                video_queries = [query + " 视频" for query in short[:3]]
                if not plan.targets and plan.districts:
                    video_queries = [*video_queries[:2], (plan.district_aliases[:1] or anchors[:1])[0] + " 视频"]
                form_queries = list(dict.fromkeys([
                    *video_queries,
                    *short[:2], *anchors,
                    *queries]))[:config.MAX_SEARCH_QUERIES]
            else:
                form_queries = list(dict.fromkeys([*anchors, *short, *queries]))[:config.MAX_SEARCH_QUERIES]
            if not plan.targets and not plan.themes and district_landmarks(plan):
                # Audit-backed landmarks are retrieval hints, never new targets.
                hints = district_landmarks(plan)[:2]
                district_prefix = (plan.district_aliases or plan.districts)[0]
                direct = [district_prefix + " " + term + (" 视频" if plan.media_type in {"video", "all"} else "") for term in hints]
                form_queries = list(dict.fromkeys([*direct, *form_queries]))[:config.MAX_SEARCH_QUERIES]
        if plan.media_type in {"video", "all"} and not (endpoint and (plan.targets or plan.districts) and keywords):
            # Every confirmed GET search form receives video-oriented discovery
            # queries, including city-only requests and the Liaocheng sources.
            # Keep the first broad query and turn one alternate query into its
            # video variant without increasing the per-form query limit.
            form_queries = list(form_queries)
            if form_queries and not any("视频" in query for query in form_queries):
                index = 1 if len(form_queries) > 1 else 0
                form_queries[index] += " 视频"
        for query in form_queries:
            p = urlsplit(action)
            params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) + hidden
                      if k != field["name"]]
            params.append((field["name"], query))
            url = urlunsplit((p.scheme, p.netloc, p.path, urlencode(params), ""))
<<<<<<< HEAD
            results.append(Candidate(url, "站内搜索：" + query, site["id"], "search", 10,
                                     depth + 1, "页面提供的 GET 搜索表单"))
=======
            if endpoint and (field["name"] != endpoint["query_field"]
                             or not search_endpoint_url(page_url, url, site)):
                continue
            results.append(Candidate(url, "站内搜索：" + query, site["id"], "search", 10,
                                     depth + 1, "页面提供的 GET 搜索表单",
                                     branch=pagination_branch(url, site), search_query=query))
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    return results[:config.MAX_SEARCH_QUERIES]


def _body_metrics(node):
    script_media = any(re.search(
        r'''["'][^"'<>\s]+\.(?:mp4|webm|mov|m3u8)(?:\?[^"'<>\s]*)?["']''',
        script.get_text().replace("\\/", "/").replace("\\u0026", "&"), re.I)
        for script in node.find_all("script"))
    clone = BeautifulSoup(str(node), "html.parser")
    for tag in clone.select(NOISE_SELECTORS):
        tag.decompose()
    text = clean(clone.get_text(" ", strip=True))
    linked = sum(len(clean(a.get_text())) for a in clone.find_all("a"))
    density = linked / max(1, len(text))
    paragraphs = sum(len(clean(p.get_text())) >= 25 for p in clone.find_all("p"))
    return clone, text, density, paragraphs, script_media


def extract_article(html, url):
    soup = BeautifulSoup(html, "html.parser")
<<<<<<< HEAD
    heading = soup.find("h1")
    title = clean(heading.get_text(" ")) if heading else ""
=======
    title = _content_heading(soup)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
    if not title:
        meta = soup.find("meta", attrs={"property": "og:title"})
        title = clean(meta.get("content")) if meta else clean(soup.title.get_text() if soup.title else "")
    published = ""
    for tag in soup.select('meta[name="PubDate"],meta[name="pubdate"],meta[name="publishdate"],'
                           'meta[property="article:published_time"],time[datetime]'):
        published = clean(tag.get("content") or tag.get("datetime"))
        if published:
            break
    # 选择紧凑正文，避免包含站点导航的宽泛 content 容器。
    candidates = []
<<<<<<< HEAD
    for selector in BODY_SELECTORS:
=======
    selectors = BODY_SELECTORS
    # Qingdaonews video articles use a different, compact body than #endText.
    # Restrict this template to its observed article hosts, not all websites.
    if urlsplit(url).hostname in {"www.qingdaonews.com", "news.qingdaonews.com"}:
        selectors = (".m-ct", *selectors)
    elif urlsplit(url).hostname == "whlyj.qingdao.gov.cn":
        selectors = ("#Content .trs_editor_view", *selectors)
    for selector in selectors:
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        for node in soup.select(selector):
            clone, text, density, paragraphs, script_media = _body_metrics(node)
            if density > 0.35:
                continue
            media_count = len(clone.select("img,video,iframe,embed,object")) + int(script_media)
            explicit = selector not in {"article", "main", ".content", "#content"}
            if len(text) < 50 and not (explicit and media_count):
                continue
            score = min(len(text), 3000) + paragraphs * 100 + (2500 if explicit else 0) - density * 6000
            candidates.append((score, selector, node, clone, text))
    if not candidates:
        return Article(url, title, "", [], published)
    _, selector, original, body, text = max(candidates, key=lambda row: row[0])
    # 正文选择器也可能套在栏目上：要求文章标题/文章URL/时间证据。
    article_path = is_article_url(url)
    is_article = bool(article_path or (title and (published or selector == "article")))
    if not is_article:
        return Article(url, title, text, [], published, selector, False)
    media = extract_media(body, original, url)
    # Observed Dazhong template places its primary player beside .news-con,
    # outside the compact .TRS_Editor text. Never scan all page scripts.
    if urlsplit(url).hostname == "qingdao.dzwww.com":
        article_body = original if "news-con" in original.get("class", []) else original.find_parent(class_="news-con")
        container = article_body.parent if article_body is not None else None
        if container is not None and "main" in container.get("class", []):
            player = container.find("div", id="videocontent", recursive=False)
            if player is not None:
                known = {m.url for m in media}
                for item in extract_media(player, player, url):
                    if item.media_type == "video" and item.url not in known:
                        item.locator = "大众网文章主播放器 #videocontent（正文同级）"
                        media.append(item)
                        known.add(item.url)
    return Article(url, title, text, media, published, selector, True,
                   extract_video_embed_urls(body, url))


def article_matches_targets(article, plan):
    """Avoid model calls for media from articles with no evidence of the requested target."""
    plan = normalize_plan(plan)
<<<<<<< HEAD
    text = " ".join([content_title(article.title), article.text, *(m.caption for m in article.media)])
    if any(term in text for term in plan.exclude_terms):
        return False
    if plan.targets:
        return any(target in text for target in plan.targets)
    if plan.theme_keywords:
        return any(term in text for term in plan.theme_keywords)
    return True
=======
    district = district_evidence(content_title(article.title), article.text,
                                 " ".join(m.caption for m in article.media), plan)
    if district["status"] in {"mismatch", "uncertain"}:
        return False
    if scenic_commercial_reason(article.title, plan, article.text):
        return False
    text = " ".join([content_title(article.title), article.text, *(m.caption for m in article.media)])
    if any(term in text for term in plan.exclude_terms):
        return False
    target_match = not plan.targets or any(target in text for target in plan.targets)
    if tourism_editorial_scope(plan) and not tourism_body_evidence(
            content_title(article.title), article.text, " ".join(m.caption for m in article.media), plan):
        return False
    theme_match = matches_theme_context(text, plan)
    return target_match and theme_match


def city_evidence(article, plan):
    """Classify article location using explicit local names, never publisher domain alone."""
    plan = normalize_plan(plan)
    title = content_title(article.title)
    fields = (
        ("title", title),
        ("article_text", article.text),
        ("media_caption", " ".join(media.caption for media in article.media)),
    )
    local_terms = list(config.CITY_LOCATION_TERMS.get(plan.city, (plan.city,)))
    other_cities = [city for city in config.SHANDONG_CITY_NAMES if city != plan.city]
    # A different city named in the actual headline outranks publisher branding,
    # which may contain the city where the site is based rather than the article.
    for other_city in other_cities:
        if other_city in title and not any(term in title for term in local_terms):
            return {"status": "mismatch", "evidence_type": "title", "evidence": other_city}
    # A user-named object is a valid anchor only because the article must also
    # pass article_matches_targets before any media can be collected.
    local_terms.extend(plan.targets)
    for field, value in fields:
        for term in local_terms:
            if term and term in value:
                return {"status": "confirmed", "evidence_type": field, "evidence": term}
    district = district_evidence(title, article.text, " ".join(m.caption for m in article.media), plan)
    if district["status"] == "confirmed" and district["evidence_type"].startswith("verified_landmark_"):
        return {"status": "confirmed", "evidence_type": district["evidence_type"],
                "evidence": district["evidence"], "mapping_source": district["mapping_source"]}
    for other_city in other_cities:
        for field, value in fields:
            if other_city in value:
                return {"status": "mismatch", "evidence_type": field, "evidence": other_city}
    return {"status": "uncertain", "evidence_type": "", "evidence": ""}
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e


def extract_media(body, original, url):
    results = {}
    for img in body.select("img"):
        src = ""
        for attr in ("data-original", "data-src", "data-actualsrc", "data-lazy-src", "src"):
            src = real_url(url, img.get(attr))
            if src:
                break
        srcset = img.get("data-srcset") or img.get("srcset")
        if srcset and not any(img.get(a) for a in ("data-original", "data-src", "data-actualsrc")):
            choices = []
            for entry in srcset.split(","):
                pieces = entry.strip().split()
                if pieces:
                    candidate = real_url(url, pieces[0])
                    size = float(re.sub(r"[^\d.]", "", pieces[-1]) or 1) if len(pieces) > 1 else 1
                    if candidate:
                        choices.append((size, candidate))
            if choices:
                src = max(choices)[1]
        if not src or urlsplit(src).path.lower().endswith((".svg", ".ico")):
            continue
        caption = clean(img.get("alt") or img.get("title"))
<<<<<<< HEAD
        figure = img.find_parent("figure")
        if figure and figure.find("figcaption"):
            caption = clean(figure.find("figcaption").get_text(" "))
        if not caption and img.parent and img.parent.name == "p":
            sibling = img.parent.find_next_sibling("p")
            if sibling:
                line = clean(sibling.get_text(" "))
                if len(line) <= 120:
                    caption = line
=======
        if re.fullmatch(r"(?:image|img|photo|picture|[0-9]+)(?:[._-][\w-]+)*\.(?:jpe?g|png|gif|webp)", caption, re.I):
            caption = ""
        figure = img.find_parent("figure")
        if figure and figure.find("figcaption"):
            caption = clean(figure.find("figcaption").get_text(" "))
        if not caption:
            item = img.find_parent("li")
            label = item.find(["figcaption", "strong"]) if item else None
            caption = clean(label.get_text(" ")) if label else ""
        if not caption:
            caption = _adjacent_image_caption(img)
        nearby_context = _nearby_media_context(img)
>>>>>>> 4b74d383d89718da76316931da361fee6f3f1a9e
        if any(word in src.lower() for word in ("/logo", "icon.", "qrcode", "weixin", "banner-bg", "dayinji")):
            continue
        results[src] = Media(src, "image", caption[:300], "正文 " + img.name,
                             nearby_context=nearby_context)
    for node in body.select("video[src],video source[src],a[href],embed[src],object[data],iframe[src]"):
        src = real_url(url, node.get("src") or node.get("href") or node.get("data"))
        if not src:
            continue
        # Some players put a poster image in src; it is not a video candidate.
        if re.search(r"\.(?:jpe?g|png|webp|gif|svg|ico|avif|bmp)$", urlsplit(src).path, re.I):
            continue
        if str(node.get("type", "")).lower().startswith("image/"):
            continue
        if node.name == "a" and not re.search(r"\.(?:mp4|webm|mov|m3u8)(?:\?|$)", src, re.I):
            continue
        if node.name in {"embed", "object"} and not re.search(r"\.(?:mp4|webm|mov|m3u8)(?:\?|$)", src, re.I):
            continue
        if node.name == "iframe" and not (
                re.search(r"\.(?:mp4|webm|mov|m3u8)(?:\?|$)", src, re.I)
                or str(node.get("type", "")).lower().startswith("video/")):
            continue
        caption = clean(node.get("title") or node.get_text(" "))[:300]
        results[src] = Media(src, "video", caption, "正文播放器/附件")
    # 播放器地址常存在正文内脚本中，只解析明确的真实媒体字符串。
    for script in original.find_all("script"):
        content = script.get_text().replace("\\/", "/").replace("\\u0026", "&")
        for match in re.finditer(r'''["']([^"'<>\s]+\.(?:mp4|webm|mov|m3u8)(?:\?[^"'<>\s]*)?)["']''', content, re.I):
            src = real_url(url, match.group(1))
            if src:
                results[src] = Media(src, "video", "", "正文播放器脚本")
    return list(results.values())


def extract_video_embed_urls(body, url):
    embeds = {}
    for frame in body.select("iframe[src]"):
        if not _is_video_player(frame):
            continue
        src = real_url(url, frame.get("src"))
        explicit_video_type = str(frame.get("type", "")).lower().startswith("video/")
        if (src and not explicit_video_type
                and not re.search(r"\.(?:mp4|webm|mov|m3u8)(?:\?|$)", src, re.I)):
            embeds[src] = src
    return list(embeds.values())


def extract_video_player_media(html, url):
    """Extract only explicit media addresses from a same-site player page."""
    soup = BeautifulSoup(html, "html.parser")
    return [media for media in extract_media(soup, soup, url) if media.media_type == "video"]


def _is_video_player(node):
    values = [node.get("src"), node.get("title"), node.get("aria-label"),
              node.get("id"), " ".join(node.get("class", []))]
    return bool(node.has_attr("allowfullscreen") or VIDEO_PLAYER_HINT.search(" ".join(
        str(value or "") for value in values)))


def _adjacent_image_caption(node):
    """Use short, explicitly styled adjacent source captions, not body prose."""
    block = node.find_parent("p") or node
    sibling = block.find_next_sibling()
    for _ in range(3):
        if sibling is None or sibling.find(["img", "video", "iframe"]) is not None:
            return ""
        text = clean(sibling.get_text(" ", strip=True))
        if not text:
            sibling = sibling.find_next_sibling()
            continue
        style = str(sibling.get("style", "")).replace(" ", "").lower()
        classes = " ".join(sibling.get("class", []))
        explicit = (sibling.name == "figcaption" or sibling.get("align", "").lower() == "center"
                    or "text-align:center" in style
                    or bool(re.search(r"caption|img[-_]?desc|pic[-_]?desc", classes, re.I)))
        # Centered itinerary headings describe the NEXT section, not the
        # preceding photograph. Styling alone is not an image association.
        heading = bool(sibling.find(["strong", "b", "h2", "h3", "h4"]))
        section_label = bool(re.match(r"^.{2,30}[：:]", text))
        next_block = sibling.find_next_sibling()
        itinerary = next_block is not None and bool(re.search(
            r"打卡点位|地址[：:]|推荐理由|关键词[：:]", clean(next_block.get_text(" ", strip=True))))
        if explicit and len(text) <= 160 and not heading and not section_label and not itinerary:
            return text
        return ""
    return ""


def _nearby_media_context(node):
    block = node.find_parent("figure") or node.find_parent("p") or node.find_parent("li") or node
    fragments = []
    previous = block.find_previous_sibling(["p", "figcaption"])
    following = block.find_next_sibling(["p", "figcaption"])
    for sibling in (previous, block, following):
        if sibling:
            if sibling is following and (sibling.find(["strong", "b", "h2", "h3", "h4"])
                    or re.match(r"^.{2,30}[：:]", clean(sibling.get_text(" ", strip=True)))):
                continue
            text = clean(sibling.get_text(" ", strip=True))
            if text:
                fragments.append(text[:240])
    return clean(" ".join(fragments))[:600]
