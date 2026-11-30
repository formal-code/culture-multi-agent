"""按文章自己的标题评分；不把整页菜单文字算到每条链接上。"""
from collections import defaultdict
import re
from urllib.parse import urlsplit, urlunsplit

from config import CITY_DEFAULT_TERMS, NEWS_NOISE, TOURISM_TERMS
from culture.types import Candidate
from culture.location import district_evidence, district_landmarks
from culture.intent import (SCENIC_THEMES, finalize_intent, matches_seaside_context,
                            matches_theme_context, tourism_editorial_scope, DEFAULT_TOURISM_TERMS)

OFF_TOPIC_TITLE_CUES = (
    "会议", "活动", "工作部署", "调研", "车展", "门票", "价格", "公益",
    "竞赛", "比赛", "培训", "招聘", "招标", "采购", "政策", "项目", "产业",
    "座谈", "宣讲", "发布会", "通知", "公告", "开业", "工会",
    "展演", "心理服务", "定向赛", "主题活动",
)
SCENIC_NON_VISUAL_TITLE_CUES = (
    "门票价格", "收费标准", "收费价目", "暂停运行", "暂停开放",
    "职工工位", "工位创意",
)


def canonical_url(url):
    p = urlsplit(url)
    # 保留查询参数，避免丢失站内搜索和媒体签名。
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", p.query, ""))


def page_key(url):
    """只对页面去重时合并 HTTP/HTTPS；媒体签名不经过本函数。"""
    p = urlsplit(canonical_url(url))
    return (p.hostname, p.path.rstrip("/"), p.query)


def content_title(title):
    """Exclude site and breadcrumb labels from title-based relevance."""
    parts = re.split(r"\s*[_|>›»]\s*|\s+-\s+", str(title or "").strip())
    publisher = r"大众网|新闻网|人民政府|文化和旅游局|文旅局|官方网站|新闻类综合门户网站"
    if len(parts) > 1 and re.search(publisher, parts[0]):
        return parts[-1]
    for index, part in enumerate(parts[1:], 1):
        if re.search(publisher, part):
            return " - ".join(parts[:index]).strip()
    return str(title or "").strip()


def article_score(title, plan):
    plan = finalize_intent(plan)
    get = plan.get
    title = re.sub(r"\s+", "", content_title(title))
    if any(x in title for x in get("exclude_terms")):
        return -1000, "命中用户排除项"
    targets = [x for x in get("targets") if x in title]
    themes = [x for x in get("themes") if x in title]
    related_themes = [x for x in get("theme_keywords") if x in title]
    if any(theme in SCENIC_THEMES for theme in get("themes")) and not matches_theme_context(title, plan):
        themes, related_themes = [], []
    tourism = [x for x in CITY_DEFAULT_TERMS.get(get("city"), TOURISM_TERMS) if x in title]
    aliases = get("district_aliases", None)
    if aliases is None:
        aliases = [s[:-1] for s in get("districts") if len(s) > 2 and s.endswith(("区", "县", "市"))]
    districts = [x for x in (*get("districts"), *aliases) if x in title]
    noise = [x for x in NEWS_NOISE if x in title]
    # 对象命中明显高于区县命中；区县自身不会让无关新闻合格。
    score = 100 * len(targets) + 18 * len(themes) + min(32, 8 * len(related_themes)) + min(24, 6 * len(tourism))
    score += 4 if districts else 0
    landmarks = [term for term in district_landmarks(plan) if term in title]
    if landmarks:
        score += 45
    if tourism_editorial_scope(plan) and any(t in title for t in (
            "工作部署", "资金预算", "评审", "人事", "发布会", "治理", "赋能", "招聘", "通知公告")):
        score -= 50
    score -= 35 * len(noise)
    if get("targets") and not targets:
        score -= 12
    seaside_match = matches_seaside_context(title, plan)
    if get("themes") and not get("targets") and not related_themes and not seaside_match:
        score -= 30
    if seaside_match:
        score += 24
    reason = "；".join(filter(None, ["对象：" + "、".join(targets) if targets else "",
        "主题：" + "、".join(themes or related_themes or tourism) if themes or related_themes or tourism else "",
        "滨海文旅语境命中" if seaside_match else "",
        "区县辅助命中" if districts else "", "有来源的区县景点：" + "、".join(landmarks) if landmarks else "",
        "新闻事务降权" if noise else ""]))
    return score, reason or "缺少明确文旅线索"


def worth_opening(title, plan):
    normalized = finalize_intent(plan)
    score, reason = article_score(title, plan)
    clean_title = re.sub(r"\s+", "", content_title(title))
    district = district_evidence(clean_title, "", "", normalized)
    if district["status"] == "mismatch":
        return False, score, "标题明确属于其他区县，避免下载及付费审核"
    commercial = scenic_commercial_reason(clean_title, normalized)
    if commercial:
        return False, score, commercial
    if normalized.get("themes") and all(theme in SCENIC_THEMES for theme in normalized["themes"]):
        if (any(cue in clean_title for cue in SCENIC_NON_VISUAL_TITLE_CUES)
                and not matches_theme_context(clean_title, normalized)):
            return False, score, "风光需求下的票价/运行通知或工位展示，缺少独立景观线索"
    if normalized.get("targets") and normalized.get("themes"):
        clean_title = re.sub(r"\s+", "", content_title(title))
        target_match = any(target in clean_title for target in normalized["targets"])
        theme_match = matches_theme_context(clean_title, normalized)
        if (target_match and not theme_match
                and any(cue in clean_title for cue in OFF_TOPIC_TITLE_CUES)):
            return False, score, "标题命中指定地点，但只有事务/活动信息，未命中内容主题"
    # A local scenic headline may omit the exact target name, e.g. 雪后崂顶.
    # Let it reach body verification, without inventing aliases or treating
    # a headline as proof that its media matches the requested location.
    clean_title = re.sub(r"\s+", "", content_title(title))
    if (score <= 0 and normalized.get("targets") and normalized.get("themes")
            and normalized.get("city") and normalized["city"] in clean_title
            and any(term in clean_title for term in normalized["theme_keywords"])
            and not any(term in clean_title for term in normalized["exclude_terms"])
            and not any(cue in clean_title for cue in (*NEWS_NOISE, *OFF_TOPIC_TITLE_CUES))):
        return True, 1, "标题有城市和主题线索，指定对象留待正文复核"
    # 不以区县两个字就打开学校、会议和政务新闻。
    return score > 0, score, reason


def scenic_commercial_reason(title, plan, text=""):
    """Reject explicit property sales for scenery-only requests before paid review."""
    value = finalize_intent(plan)
    if not tourism_editorial_scope(value) and not all(theme in SCENIC_THEMES for theme in value["themes"]):
        return ""
    headline = re.sub(r"\s+", "", content_title(title))
    subject = re.sub(r"\s+", "", str(text or ""))
    sales = ("置业", "楼盘", "售楼", "买房", "购房", "住宅销售", "起拍总价",
             "起拍楼面价", "低密宅地", "商品住宅", "样板间", "房产广告", "房产推广")
    if any(term in headline for term in sales):
        return "自然风光需求排除明确房产销售/土地出让内容，下载与模型审核前跳过"
    if (any(term in headline for term in ("前海一线实景兑现", "山海生活无需等待"))
            and any(term in subject for term in ("地产", "置业", "楼盘", "住宅", "人居"))):
        return "自然风光需求排除明确房产项目推广，下载与模型审核前跳过"
    return ""


def scenic_review_priority(media, article, plan):
    """Order review attempts from source evidence; never approve from keywords."""
    value = finalize_intent(plan)
    broad = tourism_editorial_scope(value)
    if not broad and not all(t in SCENIC_THEMES for t in value["themes"]):
        return 0
    title = re.sub(r"\s+", "", content_title(article.title))
    caption = re.sub(r"\s+", "", media.caption or "")
    nearby = re.sub(r"\s+", "", media.nearby_context or "")
    scenes = ("风景", "风光", "海景", "日出", "日落", "云海", "瀑布", "雪景",
              "建筑外观", "建筑外景", "城市风貌", "老城风貌", "街巷风貌", "海岸线", "灯光秀")
    if broad:
        # "文旅/旅游" in a policy headline or "非遗" in an event backdrop
        # do not establish what a photograph actually depicts.
        scenes = (*scenes, "街景", "古建", "古城风貌", "老街", "街巷", "海滨", "公园景色",
                  "传统技艺制作", "手工制作", "现场制作", "地方美食", "特色小吃", "菜肴",
                  "民俗表演", "舞龙", "舞狮", "龙舟竞渡")
    irrelevant = ("合影", "启动仪式", "宣传海报", "活动海报", "品牌标识", "颁奖", "婚纱照", "走秀",
                  "新闻发布会", "发布会现场", "背景板", "小程序", "界面截图", "二维码", "宣传展板")
    background = ("时装周", "健身", "启动", "防疫", "餐饮新模式", "托举", "救人",
                  "廉洁", "纪委", "招聘", "发布会", "婚博会", "油画作品展", "剪彩", "甜蜜经济",
                  "活动公布", "活动举办", "活动举行", "活动走进", "服务与景区治理", "赋能文旅",
                  "文明实践", "移风易俗", "文明养宠")
    score = 35 if any(t in title for t in scenes) else 0
    if any(t in title for t in ("旅游攻略", "风景图集", "风光图集", "赏景", "观景", "航拍")):
        score += 35
    if any(t in title for t in background):
        score -= 100
    # A scenic photograph inside an event article can still be useful.
    if any(t in caption for t in scenes):
        score += 140
    elif any(t in nearby for t in scenes):
        score += 10
    if any(t in caption for t in irrelevant):
        score -= 300
    elif any(t in nearby for t in irrelevant) and not any(t in caption for t in scenes):
        score -= 100
    return score


class SiteQueue:
    """Rotate sites; prefer video routes in bursts of at most three pages."""
    def __init__(self, site_ids, batch=5):
        self.order = list(site_ids)
        self.batch = batch
        self.index = 0
        self.used = 0
        self.pending = defaultdict(dict)
        self.visited = set()
        self.video_used = defaultdict(int)
        self.video_articles_used = defaultdict(int)
        self.active_video_page = {}
        self.search_gap = defaultdict(lambda: 2)

    def add(self, candidate):
        key = page_key(candidate.url)
        if key in self.visited or candidate.site_id not in self.order:
            return
        old = self.pending[candidate.site_id].get(key)
        if old is None or (bool(candidate.video_route), candidate.score) > (bool(old.video_route), old.score):
            self.pending[candidate.site_id][key] = candidate

    def pop(self):
        for _ in range(len(self.order) + 1):
            sid = self.order[self.index]
            if self.used >= self.batch or not self.pending[sid]:
                self.index = (self.index + 1) % len(self.order)
                self.used = 0
                continue
            kind_order = {"article": 3, "column": 2, "pagination": 2,
                          "search": 1, "search_entry": 1, "home": 0}
            pool = list(self.pending[sid].values())
            home = [x for x in pool if x.kind == "home"]
            video = [x for x in pool if x.video_route]
            ordinary = [x for x in pool if not x.video_route]
            search = [x for x in pool if x.kind in {"search", "search_entry"}
                      or (x.kind == "pagination" and x.search_query)]
            if home and max(x.score for x in home) >= max(x.score for x in pool):
                pool = home
            elif search and self.search_gap[sid] >= 2:
                pool = search
            elif video and (self.video_used[sid] < 3 or not ordinary):
                pool = video
                pagination = [x for x in video if x.kind == "pagination"]
                columns = [x for x in video if x.kind == "column"]
                current_articles = [x for x in video if x.kind == "article"
                                    and x.parent_url == self.active_video_page.get(sid)]
                if pagination and self.video_articles_used[sid] >= 2:
                    pool = pagination
                elif columns:
                    pool = columns
                elif current_articles:
                    pool = current_articles
            elif ordinary:
                pool = ordinary
            candidate = max(pool, key=lambda x: (
                x.score, kind_order.get(x.kind, 0), -x.depth))
            self.video_used[sid] = self.video_used[sid] + 1 if candidate.video_route else 0
            self.search_gap[sid] = 0 if candidate in search else self.search_gap[sid] + 1
            if candidate.video_route:
                self.video_articles_used[sid] = (self.video_articles_used[sid] + 1
                                                if candidate.kind == "article" else 0)
                if candidate.kind in {"column", "pagination"}:
                    self.active_video_page[sid] = candidate.url
            key = page_key(candidate.url)
            del self.pending[sid][key]
            self.visited.add(key)
            self.used += 1
            return candidate
        return None

    def __len__(self):
        return sum(len(v) for v in self.pending.values())

    def pending_candidates(self):
        """Read-only snapshot for bounded discovery diagnostics and later inspection."""
        return [candidate for sid in self.order for candidate in self.pending[sid].values()]
