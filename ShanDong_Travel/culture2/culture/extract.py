"""发现真实链接并定位正文；不推测下载地址，不把推荐图当作文章插图。"""
import re
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit, parse_qsl

from bs4 import BeautifulSoup

import config
from config import TOURISM_TERMS
from culture.ranking import canonical_url, worth_opening, content_title, article_context_rejection
from culture.types import Article, Candidate, CollectionError, Media, Plan
from culture.intent import finalize_intent, matching_theme_terms
from culture.geography import learn_places, learn_place_text, learn_place_card, place_rows

BODY_SELECTORS = (
    ".wenzhang", ".article-body", ".TRS_Editor", "#zoom", "#zoomcon", "#articleContent", "#article-content",
    ".article-content", ".article_content", ".article-cont", ".news_content",
    ".news-content", ".detail-content", ".content-article", ".content_main",
    "[itemprop=articleBody]", "article", "main", ".content", "#content",
)
# Confirmed against user-supplied saved article pages. Keep generic
# layout class names scoped to their publishers instead of accepting them globally.
SITE_ARTICLE_LAYOUTS = {
    "www.qingdao.gov.cn": {
        "headline": ".js_ydtitle",
        "body": ("#js_content .view.TRS_UEDITOR",),
    },
    "news.qingdaonews.com": {
        "headline": "h1.m-tt-1",
        "body": (".g-box-3 .m-ct", "#endText"),
    },
    "qingdao.dzwww.com": {
        "headline": "#xl-headline h2",
        "body": (".news-con",),
    },
    "www.qingdaonews.com": {
        "headline": "h1.m-tt-1",
        "body": (".g-box-3 .m-ct", "#endText"),
    },
    "whlyj.qingdao.gov.cn": {
        "headline": ".wz-titlez",
        "body": ("#Content .trs_editor_view",),
    },
}
NOISE_SELECTORS = (
    "nav,header,footer,aside,.nav,.footer,.header,.related,.recommend,"
    ".related-news,.recommend-list,.share,.copyright,.breadcrumb,.advertisement,"
    ".bdsharebuttonbox,.pagination,script,style,noscript"
)
SKIP_SUFFIX = re.compile(r"\.(?:jpg|jpeg|png|webp|gif|svg|pdf|docx?|xlsx?|zip|css|js|mp4|m3u8|mp3)(?:$|\?)", re.I)
ARTICLE_PATH = re.compile(r"(?:doc_[^/]+|/\d{6,8}/[^/]+|\.(?:s?html?))$", re.I)
SEARCH_FIELDS = {"q", "query", "keyword", "keywords", "searchword", "searchtext", "wd", "key"}
QINGDAO_PAGER_HOSTS = {"www.qingdao.gov.cn", "whlyj.qingdao.gov.cn", "zrzygh.qingdao.gov.cn"}


def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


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
                media_type=plan.get("media_type", "all"), place_evidence=plan.get('place_evidence', []),
                purpose=plan["purpose"])


def pagination_branch(url):
    """Keep each column/search chain's unproductive pagination count separate."""
    p = urlsplit(url)
    path = p.path if p.path.endswith("/") else p.path.rsplit("/", 1)[0] + "/"
    node = re.fullmatch(r"(/(?:[^/]+/)*node_\d+)(?:_\d+)?\.htm", p.path, re.I)
    if node and p.hostname in {"www.qingdaonews.com", "news.qingdaonews.com"}:
        path = node.group(1) + ".htm"
    if "search" in p.path.lower():
        path = p.path
    page_fields = {"page", "p", "pageno", "pagenum", "pagenumber", "pageindex", "offset"}
    if p.hostname in QINGDAO_PAGER_HOSTS and (
            p.path.endswith("/") or re.search(r"/index(?:_\d+)?\.shtml$", p.path, re.I)):
        page_fields.update({"i", "v"})
    query = [(key, value) for key, value in parse_qsl(p.query, keep_blank_values=True)
             if key.lower() not in page_fields]
    return urlunsplit(("", p.netloc, path, urlencode(sorted(query)), ""))


def _same_search_path(actual, expected):
    # Accept an ordinary HTTP -> HTTPS upgrade without retrying a denied URL.
    return (actual.scheme == expected.scheme or
            (expected.scheme == "http" and actual.scheme == "https")) and (
                actual.netloc, actual.path) == (expected.netloc, expected.path)


def _search_endpoint(url, site, *, require_query=True):
    """Match only configured search paths with their fixed site-scope parameters."""
    p = urlsplit(url)
    pairs = parse_qsl(p.query, keep_blank_values=True)
    query = dict(pairs)
    if len(query) != len(pairs):
        return None
    for endpoint in site.get("search_endpoints", []):
        expected = urlsplit(endpoint["url"])
        if (_same_search_path(p, expected)
                and endpoint["query_field"] in query
                and (not require_query or query[endpoint["query_field"]].strip())
                and all(query.get(key) == value for key, value in endpoint["params"].items())):
            return endpoint
    return None


def page_hosts(url, site):
    """Allow a confirmed external search without expanding article discovery hosts."""
    if _search_endpoint(url, site) or _search_api(url, site):
        return {urlsplit(url).hostname}
    return set(site["hosts"])


def official_page_url(base, value, site):
    url = real_url(base, value)
    if not url:
        return ""
    if urlsplit(url).hostname not in site["hosts"]:
        return url if _search_endpoint(url, site) or _search_api(url, site) else ""
    # Canonicalize newly found pages to the configured website scheme before first use.
    # This never retries denied URLs via an alternate scheme or changes media URLs.
    if site.get("prefer_https"):
        p = urlsplit(url)
        url = urlunsplit(("https", p.netloc, p.path, p.query, ""))
    return url


def is_article_url(url):
    parts = urlsplit(url)
    path = parts.path
    # These publisher node pages are columns, despite their .htm suffix.
    if (parts.hostname in {"www.qingdaonews.com", "news.qingdaonews.com"}
            and re.fullmatch(r"/(?:[^/]+/)*node_\d+(?:_\d+)?\.htm", path, re.I)):
        return False
    filename = path.rsplit("/", 1)[-1]
    return bool(ARTICLE_PATH.search(path)) and not re.match(
        r"^(?:index|list|search|channel)(?:[_-]\d+)?\.(?:s?html?)$", filename, re.I)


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
    if target.path != current.path and (parent == "/" or not target.path.startswith(parent)):
        return False
    label = re.sub(r"[\s<>›»→·\[\]]", "", title)
    rel_next = "next" in [str(x).lower() for x in link.get("rel", [])]
    next_label = label.lower() in {"下一页", "下页", "后页", "next"}
    numeric = bool(re.fullmatch(r"\d{1,4}", label))
    pager = link.find_parent(class_=re.compile(r"pag(?:e|ination)|fenye|turn", re.I))
    # Qingdao News puts numeric pagination in an unclassed <div>. Match its
    # actual node family instead of depending on a CSS class or link caption.
    node = re.fullmatch(r"(/(?:[^/]+/)*node_\d+)(?:_\d+)?\.htm", current.path, re.I)
    same_node = (current.hostname in {"www.qingdaonews.com", "news.qingdaonews.com"}
                 and node is not None and re.fullmatch(
                     re.escape(node.group(1)) + r"(?:_\d+)?\.htm", target.path, re.I)
                 and current.query == target.query)
    return rel_next or next_label or (numeric and (pager is not None or same_node))


def search_query_score(query, plan, *, result_page=False):
    """Finish an actual search hop before visiting more equal-priority shells."""
    plan = normalize_plan(plan)
    words = query.split()
    media_terms = {'视频', '航拍'} if plan.media_type in {'all', 'video'} else {'图片', '摄影'}
    score = 30 if any(word in media_terms for word in words) else 10
    # Specific user themes stay above generic media hints.
    broad_themes = {'文旅', '文旅宣传', '旅游', '文化', '自然风光', '风光'}
    if any(theme not in broad_themes and theme in words for theme in plan.themes):
        score = 40
    return score + int(result_page)


def navigation_matches_media(url, title, site, plan):
    """Skip known video-only navigation for image requests, never article links."""
    plan = normalize_plan(plan)
    if plan.media_type != 'image':
        return True
    for entry, kind in site.get('entry_media_types', {}).items():
        if kind == 'video' and pagination_branch(entry) == pagination_branch(url):
            return False
    return clean(title) not in {'视频', '短视频', '视频新闻', '视听', '影像', '视频中心'}


def _script_pagination(soup, page_url, site, depth, page_kind):
    """Read the saved Qingdao government pager contract without executing JS.

    pageTotalChangeInfo_newsList.js uses zero-based PAGE_INDEX and either
    index_N.shtml (isChipPublish=false) or index.shtml?i=N. Only enqueue the
    next page, so all HTTP, page limits and empty-branch checks stay upstream.
    """
    current = urlsplit(page_url)
    if (page_kind not in {"column", "pagination"} or
            current.hostname not in QINGDAO_PAGER_HOSTS or current.hostname not in site["hosts"] or
            soup.select_one(".js_listPager") is None):
        return []
    if not any(urlsplit(real_url(page_url, tag.get("src"))).hostname == current.hostname and
               urlsplit(real_url(page_url, tag.get("src"))).path.endswith(
                   "/images/pageTotalChangeInfo_newsList.js")
               for tag in soup.select("script[src]")):
        return []
    scripts = "\n".join(tag.get_text() for tag in soup.select("script:not([src])"))
    # Match literal declarations only; never evaluate expressions or handlers.
    scripts = re.sub(r"/\*.*?\*/|//[^\r\n]*", "", scripts, flags=re.S)
    fields = {}
    for field in ("PAGE_COUNT", "PAGE_INDEX", "PAGE_NAME", "PAGE_EXT"):
        values = re.findall(r"\bvar\s+" + field + r"\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|(\d+))\s*;", scripts)
        literals = {next((part for part in value if part), "") for value in values}
        if len(literals) != 1:
            return []
        fields[field] = literals.pop()
    if (fields["PAGE_NAME"] != "index" or fields["PAGE_EXT"] != "shtml" or
            not re.fullmatch(r"[1-9]\d{0,5}", fields["PAGE_COUNT"]) or
            not re.fullmatch(r"\d{1,6}", fields["PAGE_INDEX"])):
        return []
    if not (current.path.endswith("/") or re.search(r"/index(?:_\d+)?\.shtml$", current.path, re.I)):
        return []
    pairs = parse_qsl(current.query, keep_blank_values=True)
    if len(dict(pairs)) != len(pairs):
        return []
    query = dict(pairs)
    static_mode = bool(re.search(r"\bvar\s+isChipPublish\s*=\s*false\s*;", scripts))
    index, count = int(fields["PAGE_INDEX"]), int(fields["PAGE_COUNT"])
    filename_page = re.search(r"/index_(\d+)\.shtml$", current.path, re.I)
    if static_mode:
        if "i" in query or index != (int(filename_page.group(1)) if filename_page else 0):
            return []
    else:
        if filename_page:
            return []
        if "i" in query:
            if (not re.fullmatch(r"\d{1,6}", query["i"]) or not pairs or pairs[0][0] != "i" or
                    "PAGE_INDEX = params[0].replace('i=', '')" not in scripts):
                return []
            index = int(query["i"])
    if index >= count - 1:
        return []
    next_index = index + 1
    base = urljoin(page_url, "index.shtml")
    if static_mode:
        url = urljoin(base, f"index_{next_index}.shtml")
        params = [(key, value) for key, value in pairs if key != "v"]
        if params:
            url += "?" + urlencode(params)
    else:
        params = [("i", str(next_index)), *((key, value) for key, value in pairs if key not in {"i", "v"})]
        url = base + "?" + urlencode(params)
    url = official_page_url(page_url, url, site)
    if not url:
        return []
    return [Candidate(url, "栏目/搜索翻页：下一页", site["id"], "pagination", 8,
                      depth + 1, "已核对的官网脚本分页元数据", branch=pagination_branch(page_url))]


def find_links(html, page_url, site, plan, depth=0, *, page_kind=None):
    plan = normalize_plan(plan)
    soup = BeautifulSoup(html, "html.parser")
    endpoint = _search_endpoint(page_url, site)
    if endpoint and endpoint.get("api") and site.get("search_enabled", True):
        # The saved page loads this exact script; don't execute JavaScript or
        # infer an endpoint from arbitrary handlers on an unrelated page.
        expected_script = urlsplit(endpoint["url"])._replace(
            path="/images/gov2022_tysearchAll2.js", query="", fragment="")
        if any(_same_search_path(urlsplit(real_url(page_url, script.get("src"))), expected_script)
               for script in soup.select("script[src]")):
            api = endpoint["api"]
            query = dict(parse_qsl(urlsplit(page_url).query))[endpoint["query_field"]]
            params = dict(api["params"])
            params.update({api["query_field"]: query, api["page_field"]: "1"})
            url = api["url"] + "?" + urlencode(params)
            return [Candidate(url, "站内搜索结果：" + query, site["id"], "search",
                              search_query_score(query, plan, result_page=True),
                              depth + 1, "已核对的统一搜索脚本JSON接口",
                              branch=pagination_branch(url))]
    found = {c.url: c for c in _script_pagination(soup, page_url, site, depth, page_kind)}
    # The culture bureau's real /wlzy/index.shtml is a meta-refresh shell.
    # Queue its explicit same-source target as a page, preserving request/page
    # budgets, redirect checks and round-robin scheduling.
    if site["id"] == "qingdao_tourism" and not is_article_url(page_url):
        for meta in soup.select("meta[http-equiv]"):
            if str(meta.get("http-equiv", "")).lower() != "refresh":
                continue
            match = re.fullmatch(r"\s*\d+(?:\.\d+)?\s*;\s*url\s*=\s*(.+?)\s*", meta.get("content", ""), re.I)
            if not match:
                continue
            target = official_page_url(page_url, match.group(1).strip("\"'"), site)
            if target and canonical_url(target) != canonical_url(page_url):
                found[target] = Candidate(target, "文旅资源跳转入口", site["id"], "column", 4,
                                          depth + 1, "页面实际提供的HTML跳转")
    for link in soup.select("a[href], a[data-href], a[data-url], button[data-href], button[data-url]"):
        url = official_page_url(page_url, link.get("href"), site)
        if not url:
            url = official_page_url(page_url, link.get("data-href") or link.get("data-url"), site)
        if not url or SKIP_SUFFIX.search(urlsplit(url).path):
            continue
        # The configured shared search is not a new source of city-wide articles.
        # Its template link is expanded below using this request's own keywords.
        if _search_endpoint(url, site, require_query=False) and page_kind not in {"search", "pagination"}:
            continue
        title = clean(link.get("title") or link.get_text(" ", strip=True))
        if title.startswith("更多"):
            if site["id"] == "qingdao_tourism" and urlsplit(url).path == "/rdzt/index.shtml":
                title = "热点专题"
            elif site["id"] == "qingdao_gov" and urlsplit(url).path == "/ywdt/zwzl/":
                title = "专题"
        if not title and site["id"] == "qingdao_tourism" and urlsplit(url).path.startswith("/syztzl_64/"):
            title = "文旅专题入口" if not is_article_url(url) else ""
        if not title:
            img = link.find("img")
            title = clean(img.get("alt") or img.get("title")) if img else ""
        if pagination_link(link, title, url, page_url, page_kind):
            if not navigation_matches_media(url, '', site, plan):
                continue
            found[url] = Candidate(url, "栏目/搜索翻页：" + (title or "下一页"), site["id"],
                                   "pagination", 8, depth + 1, "页面实际提供的翻页链接",
                                   branch=pagination_branch(page_url))
            continue
        if len(title) < 2 or len(title) > 220:
            continue
        if site.get("search_enabled", True) and title in {"站内搜索", "搜索", "高级搜索", "全文搜索"}:
            found[url] = Candidate(url, title, site["id"], "search_entry", 9, depth + 1,
                                   "页面中的真实站内搜索入口")
            continue
        is_article = is_article_url(url)
        ok, score, reason = worth_opening(title, plan)
        if (is_article and not ok and score > -1000 and plan.districts and not plan.targets
                and site['id'] == 'qingdao_gov'
                and urlsplit(page_url).path.startswith('/yfqd/')
                and urlsplit(url).path.startswith('/yfqd/qdwl/cjfw/')
                and len(title) <= 20 and title.endswith(('广场', '公园', '浴场', '景区', '栈桥', '岛', '湾'))
                and not any(term in title for term in plan.exclude_terms)):
            ok, score, reason = True, 14, '官网景点介绍：读取后仍须确认区县与主题'
        if is_article and not ok:
            continue
        if not is_article:
            if not navigation_matches_media(url, title, site, plan):
                continue
            # 栏目只进入带主题/对象/区县或视频线索的入口，不穷举网站。
            hints = (*plan.targets, *plan.themes, *plan.theme_keywords, *plan.districts, *plan.district_aliases,
                     *TOURISM_TERMS, "视频", "视听", "影像", "全景", "宣传片", "短片", "航拍",
                     "图片", "图集", "组图", "摄影", "专题", "扬帆青岛")
            if not any(t in title for t in hints):
                continue
            score = max(score, 2)
            if (plan.media_type == 'image'
                    and any(t in title for t in ('图片', '图集', '组图', '摄影'))):
                score += 24
            # An exact district navigation label is a better entry than generic
            # food/culture menus, even when it contains no theme vocabulary.
            if title in (*plan.districts, *plan.district_aliases):
                score += 24
            if (plan.districts and not plan.targets and site['id'] == 'qingdao_gov'
                    and urlsplit(url).path == '/yfqd/'):
                score = max(score, 42)
            if (plan.media_type in {"all", "video"}
                    and not any(t in title for t in ("视频会", "监控", "视频签约", "视频调度"))
                    and any(t in title for t in ("视频", "视听", "影像", "航拍", "宣传片", "短片"))):
                score += 20
            reason = reason if score > 2 else "文旅或视频栏目入口"
        candidate = Candidate(url, title, site["id"], "article" if is_article else "column",
                              score, depth + 1, reason)
        if url not in found or candidate.score > found[url].score:
            found[url] = candidate
    # 站内查询只使用页面实际提供的 GET 表单、字段和隐藏参数。
    if site.get("search_enabled", True) and page_kind not in {"search", "pagination"}:
        found.update({c.url: c for c in search_links(soup, page_url, site, plan, depth)})
    return sorted(found.values(), key=lambda c: (c.score, c.kind == "article"), reverse=True)[:config.MAX_LINKS_PER_PAGE]


def search_links(soup, page_url, site, plan, depth):
    plan = normalize_plan(plan)
    results = []
    queries = list(plan.targets)
    for target in plan.targets:
        if plan.districts:
            queries.append(plan.districts[0] + " " + target)
        queries.append(plan.city + " " + target)
    if not queries:
        prefix = plan.districts[:1] or [plan.city]
        queries = [" ".join([*prefix, term]) for term in plan.discovery_keywords]
        if not plan.themes:
            # Preserve an unqualified place query and media queries before
            # optional broad hints, within the existing query allowance.
            location = prefix[0]
            media_terms = ('视频', '航拍') if plan.media_type in {'all', 'video'} else ('图片', '摄影')
            queries = [location, *(location + ' ' + term for term in media_terms
                       if term not in plan.exclude_terms), *queries]
        if plan.districts and plan.themes:
            # Diversify a district-only request instead of repeating one literal
            # theme. These are search hints, never asserted landmark locations.
            district = plan.districts[0]
            alias = next(iter(plan.district_aliases), district)
            expanded = [term for term in plan.theme_keywords if term not in plan.themes]
            retrieval_theme = next(iter(expanded), plan.themes[0])
            media_terms = ('视频', '航拍') if plan.media_type in {'all', 'video'} else ('图片', '摄影')
            diverse = [district + ' ' + plan.themes[0], district + ' ' + retrieval_theme]
            if alias != district:
                diverse.append(alias + ' ' + retrieval_theme)
            diverse.extend(district + ' ' + retrieval_theme + ' ' + term for term in media_terms
                           if term not in plan.exclude_terms)
            diverse.append(district + ' 旅游景点')
            learned = list(dict.fromkeys(row['name'] for row in place_rows(plan)))
            if learned:
                # Share the existing query allowance between two source-backed
                # places instead of always refining only the first one.
                place_queries = [query for name in learned[:2] for query in (
                    name + ' ' + retrieval_theme,
                    name + ' ' + retrieval_theme + ' ' + media_terms[0])]
                diverse = [*place_queries, *diverse]
            diverse.extend(queries)
            queries = diverse
    elif len(plan.targets) == 1 and config.MAX_SEARCH_QUERIES > 2:
        # Preserve two broad fallbacks, but first search for the requested
        # subject/theme and media. Retrieval hints never become factual claims.
        target = plan.targets[0]
        modifiers = list(plan.themes[:2]) or ["风光", "游览"]
        modifiers.extend(("视频", "航拍") if plan.media_type in {"all", "video"} else ("图片",))
        specific = [target + " " + term for term in dict.fromkeys(modifiers)
                    if term not in target and not any(word in term for word in plan.exclude_terms)]
        queries = specific[:max(0, config.MAX_SEARCH_QUERIES - 2)] + queries
    queries = list(dict.fromkeys(queries))[:config.MAX_SEARCH_QUERIES]
    # Some official sites link to a shared search through JavaScript and a real
    # mobile <a>. Use that actual link, never infer an endpoint from handler code.
    for link in soup.select("a[href]"):
        source = real_url(page_url, link.get("href"))
        endpoint = _search_endpoint(source, site, require_query=False) if source else None
        if endpoint is None:
            continue
        p = urlsplit(source)
        for query in queries:
            params = [(key, value) for key, value in parse_qsl(p.query, keep_blank_values=True)
                      if key != endpoint["query_field"]]
            params.append((endpoint["query_field"], query))
            url = urlunsplit((p.scheme, p.netloc, p.path, urlencode(params), ""))
            results.append(Candidate(url, "站内搜索：" + query, site["id"], "search",
                                     search_query_score(query, plan),
                                     depth + 1, "页面真实搜索链接，保留原站点范围参数"))
    for form in soup.find_all("form"):
        if form.get("method", "get").lower() != "get":
            continue
        # A JS click/submit handler can navigate elsewhere; its missing action
        # is not evidence that adding query parameters to this page will search.
        if form.has_attr("onsubmit") or form.select_one("[onclick]") is not None:
            continue
        action_value = str(form.get("action") or "").strip()
        # Submitting an actionless form on an article only reloads that article.
        # Do not label this as a discovered search endpoint. Native forms on a
        # real search page keep their ordinary same-page GET behavior.
        static_news_node = (urlsplit(page_url).hostname in site["hosts"]
                            and "qingdaonews.com" in site["hosts"][0]
                            and "/node_" in urlsplit(page_url).path)
        if not action_value and (is_article_url(page_url) or static_news_node):
            continue
        action = official_page_url(page_url, action_value or page_url, site)
        if not action:
            continue
        field = next((x for x in form.select("input[name]")
                      if x.get("name", "").lower() in SEARCH_FIELDS), None)
        if field is None:
            continue
        hidden = [(x["name"], x.get("value", "")) for x in form.select('input[type="hidden"][name]')]
        for query in queries:
            p = urlsplit(action)
            params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) + hidden
                      if k != field["name"]]
            params.append((field["name"], query))
            url = urlunsplit((p.scheme, p.netloc, p.path, urlencode(params), ""))
            results.append(Candidate(url, "站内搜索：" + query, site["id"], "search",
                                     search_query_score(query, plan),
                                     depth + 1, "页面提供的 GET 搜索表单"))
    return results[:config.MAX_SEARCH_QUERIES]



def _search_api(url, site):
    """Authorize only the configured API, exact bureau scope and valid page."""
    p = urlsplit(url)
    pairs = parse_qsl(p.query, keep_blank_values=True)
    query = dict(pairs)
    if len(pairs) != len(query):
        return None
    for endpoint in site.get("search_endpoints", []):
        api = endpoint.get("api")
        if not api or not _same_search_path(p, urlsplit(api["url"])):
            continue
        page = query.get(api["page_field"], "")
        if (query.get(api["query_field"], "").strip() and re.fullmatch(r"[1-9][0-9]{0,8}", page)
                and all(query.get(key) == value for key, value in api["params"].items())):
            return api
    return None


def _result_integer(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not re.fullmatch(r"[0-9]{1,12}", str(value)):
        raise CollectionError("搜索分页字段无效：" + name)
    result = int(value)
    if result < minimum:
        raise CollectionError("搜索分页字段无效：" + name)
    return result


def find_search_results(payload, page_url, site, plan, depth=0):
    """Parse the saved script's data.page contract; retain existing title scores."""
    api = _search_api(page_url, site)
    if api is None:
        raise CollectionError("搜索接口地址或部门范围不匹配")
    page = payload.get("page") if isinstance(payload, dict) else None
    if not isinstance(page, dict) or not isinstance(page.get("content"), list):
        raise CollectionError("搜索接口缺少page.content结果列表")
    number = _result_integer(page.get("pageNumber"), "pageNumber", 1)
    size = _result_integer(page.get("pageSize"), "pageSize", 1)
    total = _result_integer(page.get("total"), "total", 0)
    query = dict(parse_qsl(urlsplit(page_url).query, keep_blank_values=True))
    if number != int(query[api["page_field"]]) or size != int(query["pageSize"]):
        raise CollectionError("搜索接口返回的页码或每页数量与请求不一致")
    plan = normalize_plan(plan)
    found = {}
    for row in page["content"]:
        if not isinstance(row, dict) or not isinstance(row.get("title"), str):
            continue
        title = clean(BeautifulSoup(row["title"], "html.parser").get_text())
        value = row.get("LinkUrl")
        if isinstance(value, str):
            value = value.strip()
            # The real script supports URLs without a scheme. Only recognize
            # that form for a configured article host, never a guessed hostname.
            if any(value.startswith(host + "/") for host in site["hosts"]):
                value = "http://" + value
        try:
            url = official_page_url(page_url, value, site)
        except ValueError:
            continue
        if (not url or urlsplit(url).hostname not in site["hosts"] or
                SKIP_SUFFIX.search(urlsplit(url).path) or not is_article_url(url) or
                not 2 <= len(title) <= 220):
            continue
        ok, score, reason = worth_opening(title, plan)
        if ok and (url not in found or score > found[url].score):
            found[url] = Candidate(url, title, site["id"], "article", score, depth + 1, reason)
    results = sorted(found.values(), key=lambda c: (c.score, c.kind == "article"), reverse=True)
    # Use server pagination metadata, including pages containing only filtered
    # records. Never generate pages after an empty or final server result.
    if page["content"] and number * size < total:
        p = urlsplit(page_url)
        params = [(key, str(number + 1) if key == api["page_field"] else value)
                  for key, value in parse_qsl(p.query, keep_blank_values=True)]
        url = urlunsplit((p.scheme, p.netloc, p.path, urlencode(params), ""))
        results.append(Candidate(url, "栏目/搜索翻页：下一页", site["id"], "pagination", 8,
                                 depth + 1, "JSON结果page分页字段", branch=pagination_branch(page_url)))
    return sorted(results, key=lambda c: (c.score, c.kind == "article"), reverse=True)[:config.MAX_LINKS_PER_PAGE]


class PlaceDiscoveryCache:
    """Re-score bounded, already-read navigation after new source place evidence."""
    def __init__(self):
        self.pages = []
        self.size = 0
        self.known = set()

    def refresh(self, html, url, site, plan, depth, kind):
        count = sum(item[2]['id'] == site['id'] for item in self.pages)
        if (kind in {'home', 'column', 'pagination', 'search_entry'} and html
                and len(html) <= 1024 * 1024 and self.size + len(html) <= 8 * 1024 * 1024
                and len(self.pages) < 15 and count < 3
                and not any(item[1] == url for item in self.pages)):
            self.pages.append((html, url, site, depth, kind))
            self.size += len(html)
        keys = {(r['name'], r['district']) for r in place_rows(plan)}
        if not keys - self.known:
            return []
        self.known = keys
        return [link for body, address, origin, level, page_kind in self.pages
                for link in find_links(body, address, origin, plan, level, page_kind=page_kind)]


def read_discovery_page(web, url, site, plan, depth=0, *, page_kind=None):
    """Share JSON discovery between collection and the model-free site check."""
    api = _search_api(url, site)
    if api:
        final_url, payload = web.json(url, hosts=page_hosts(url, site))
        # A redirect must not silently switch keywords, scope, or page number.
        if (_search_api(final_url, site) is None or
                dict(parse_qsl(urlsplit(final_url).query, keep_blank_values=True)) !=
                dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))):
            raise CollectionError("搜索接口跳转改变了查询参数或部门范围")
        return final_url, "", find_search_results(payload, final_url, site, plan, depth)
    final_url, html = web.html(url, hosts=page_hosts(url, site))
    if (site['id'] == 'qingdao_gov' and page_kind == 'column'
            and urlsplit(final_url).path == '/yfqd/'):
        soup = BeautifulSoup(html, 'html.parser')
        for node in soup.select('.note p.info'):
            if node.find_parent(['header', 'footer', 'nav', 'aside']) is not None:
                continue
            learn_place_text(clean(node.get_text('', strip=True)), final_url,
                             '扬帆青岛景点介绍', '', plan, site)
        for card in soup.select('.artbox'):
            if card.find_parent(['header', 'footer', 'nav', 'aside']) is not None:
                continue
            heading = card.select_one('.art-title a[title]')
            summary = card.select_one('p.art-info')
            if heading is None or summary is None:
                continue
            name = clean(heading.get_text(' ', strip=True))
            detail = official_page_url(final_url, heading.get('href'), site)
            if not detail or name != clean(heading.get('title')):
                continue
            learn_place_card(name, clean(summary.get_text(' ', strip=True)), final_url,
                             clean(soup.title.get_text()) if soup.title else '扬帆青岛',
                             detail, plan, site)
    if page_kind == 'article':
        learn_places(extract_article(html, final_url), plan, site)
    return final_url, html, find_links(html, final_url, site, plan, depth, page_kind=page_kind)


def _body_metrics(node):
    clone = BeautifulSoup(str(node), "html.parser")
    for tag in clone.select(NOISE_SELECTORS):
        tag.decompose()
    text = clean(clone.get_text(" ", strip=True))
    linked = sum(len(clean(a.get_text())) for a in clone.find_all("a"))
    density = linked / max(1, len(text))
    paragraphs = sum(len(clean(p.get_text())) >= 25 for p in clone.find_all("p"))
    return clone, text, density, paragraphs


def extract_article(html, url):
    soup = BeautifulSoup(html, "html.parser")
    layout = SITE_ARTICLE_LAYOUTS.get((urlsplit(url).hostname or "").lower(), {})
    heading = soup.select_one(layout["headline"]) if layout else None
    if heading is None:
        heading = soup.find("h1")
    title = clean(heading.get_text(" ")) if heading else ""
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
    for selector in (*layout.get("body", ()), *BODY_SELECTORS):
        for node in soup.select(selector):
            clone, text, density, paragraphs = _body_metrics(node)
            if density > 0.35:
                continue
            media_count = len(clone.select("img,video,iframe,embed,object"))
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
    is_article = bool(article_path or (heading and (published or selector == "article")))
    if not is_article:
        return Article(url, title, text, [], published, selector, False)
    media = extract_media(body, original, url)
    return Article(url, title, text, media, published, selector, True)


def article_matches_targets(article, plan):
    """Avoid model calls for media from articles with no evidence of the requested target."""
    plan = normalize_plan(plan)
    if article_context_rejection(article.title, plan):
        return False
    text = " ".join([content_title(article.title), article.text, *(m.caption for m in article.media)])
    if any(term in text for term in plan.exclude_terms):
        return False
    if plan.targets:
        return any(target in text for target in plan.targets)
    if (plan.districts and not any(term in text for term in (*plan.districts, *plan.district_aliases))
            and not place_rows(plan, text)):
        return False
    if plan.theme_keywords:
        return bool(matching_theme_terms(text, plan.theme_keywords))
    return True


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
        if re.fullmatch(r'(?:图片|照片|图|image|photo)\s*\d*', caption, re.I):
            caption = ''
        figure = img.find_parent("figure")
        if figure and figure.find("figcaption"):
            caption = clean(figure.find("figcaption").get_text(" "))
        if not caption and img.parent and img.parent.name == "p":
            sibling = img.parent.find_next_sibling("p")
            if sibling:
                line = clean(sibling.get_text(" "))
                centered = ('center' in sibling.get('style', '').lower()
                            or sibling.get('align', '').lower() == 'center')
                heading = sibling.find(['strong', 'b', 'h1', 'h2', 'h3', 'h4'])
                heading_only = heading is not None and clean(heading.get_text(' ')) == line
                if (len(line) <= 120 and not sibling.find('img')
                        and (not heading_only or centered)):
                    caption = line
        if any(word in src.lower() for word in ("/logo", "icon.", "qrcode", "weixin", "banner-bg", "dayinji")):
            continue
        results[src] = Media(src, "image", caption[:300], "正文 " + img.name)
    for node in body.select("video[src],video source[src],a[href],embed[src],object[data]"):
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
