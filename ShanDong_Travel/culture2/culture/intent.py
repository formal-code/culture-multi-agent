"""Separate named objects from broad cultural themes and derive retrieval vocabulary."""
from dataclasses import asdict, is_dataclass
import re


# Retrieval synonyms are not claims about a city and never invent named locations.
# Each row is (user-facing topic names, search vocabulary for that topic).
THEME_GROUPS = (
    (("风土人情", "民风民俗", "民俗风情", "风俗习惯", "地方风俗", "人文风情"),
     ("民俗", "婚俗", "风俗", "民风", "非遗", "节庆", "庙会", "年俗", "传统技艺",
      "手艺", "戏曲", "舞龙", "舞狮", "秧歌", "大集", "赶集", "地方美食", "小吃")),
    (("民俗", "婚俗", "节庆", "年俗", "传统节日"),
     ("民俗", "婚俗", "风俗", "节庆", "庙会", "年俗", "端午", "龙舟", "元宵", "花灯", "舞龙", "秧歌")),
    (("非遗", "非遗文化", "传统技艺", "传统文化", "手工艺"),
     ("非遗", "传统技艺", "手艺", "手工艺", "传承", "剪纸", "刺绣", "木雕", "泥塑", "戏曲")),
    (("美食", "地方美食", "饮食文化", "特色小吃", "小吃"),
     ("美食", "小吃", "饮食", "传统名吃", "老字号", "烹饪", "菜肴", "面食", "特产")),
    (("自然风光", "自然景观", "山水风光", "风景", "风光", "湖光山色"),
     ("风光", "风景", "湖景", "湖畔", "河景", "河畔", "水岸", "湿地", "山水",
      "荷塘", "自然景观", "落日", "日出")),
    (("海边风景", "海滨风光", "滨海风光", "海岸风景", "海岸风光", "海景"),
     ("海边", "海滨", "滨海", "海景", "海岸", "海湾", "海滩", "沙滩", "海岛",
      "海岸线", "沿海", "海水浴场", "海上", "海上日出", "海上日落", "日落机位",
      "海鸥", "海鸟", "出海", "追鸥逐浪", "橘子海")),
    (("古建筑", "古建", "历史建筑", "古城风貌"),
     ("古建筑", "古建", "古城", "古楼", "城楼", "古街", "古桥", "古镇", "传统建筑")),
    (("历史文化", "人文历史", "地方历史", "历史故事"),
     ("历史", "文化遗产", "文物", "博物馆", "古迹", "历史人物", "历史故事")),
    (("市井生活", "烟火气", "市井烟火", "百姓生活", "乡土生活"),
     ("市井", "烟火", "老街", "集市", "赶集", "大集", "小吃", "乡村", "乡土", "民俗")),
    (("文旅", "文旅宣传", "旅游", "文化"),
     ("文旅", "旅游", "景点", "景区", "风光", "古城", "文化", "非遗", "美食", "博物馆", "民俗")),
)
SCENIC_THEMES = {"自然风光", "自然景观", "山水风光", "风景", "风光", "湖光山色"}
SCENIC_MATCH_TERMS = ("风光", "风景", "景色", "景观", "山景", "山水", "山海", "自然景观",
                      "日出", "日落", "云海", "海景", "观海", "瀑布", "秋瀑", "冰瀑",
                      "溪流", "山涧", "山峰", "雪", "红叶", "山花", "田园风光", "乡村风貌")
SCENIC_SEARCH_TERMS = ("风光", "风景", "云海", "瀑布", "山海", "山景", "山水", "溪流",
                       "冰瀑", "海景", "红叶", "雪景", "观景", "登山", "日出", "日落",
                       "田园风光", "村落景观")
SCENIC_TARGET_CONTEXT_TERMS = ("的海", "海景", "观海", "山海", "云海", "瀑", "溪", "涧",
                               "潭", "泉", "雪", "雾凇", "红叶", "山花")
BROAD_THEMES = {name for names, _ in THEME_GROUPS for name in names}
SEASIDE_THEMES = {"海边风景", "海滨风光", "滨海风光", "海岸风景", "海岸风光", "海景"}
SEASIDE_CONTEXT = ("度假区", "景区", "景点", "旅游", "风景", "风光", "观光", "海水浴场")

DEFAULT_TOURISM_TERMS = ("风景", "风光", "海景", "景观", "日出", "日落", "航拍", "城市风貌",
                         "街景", "古建", "古城", "老街", "街巷", "海岸", "海湾", "海滨", "公园",
                         "景点", "景区", "旅游", "文旅", "非遗", "民俗", "传统技艺", "手工艺",
                         "美食", "小吃", "老字号", "节庆", "庙会", "龙舟", "舞龙", "舞狮")
TOURISM_EDITORIAL_THEMES = {"文旅", "文旅宣传", "旅游"}
PURPOSE_TERMS = {"文旅宣传", "文旅推广", "旅游宣传", "旅游推广", "城市宣传", "城市推广",
                 "宣传用途", "宣传推广"}


def tourism_editorial_scope(plan):
    """Use the app's default purpose without inserting an unrequested theme."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    themes = value.get("themes", [])
    return not themes or all(t in TOURISM_EDITORIAL_THEMES for t in themes)


def tourism_body_evidence(title, text, captions, plan):
    """Reject ordinary business/news context for requests without a theme."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    headline = re.sub(r"\s+", "", str(title or ""))
    subject = re.sub(r"\s+", "", " ".join((headline, str(text or ""), str(captions or "")))).replace("文化和旅游局", "")
    affairs = ("工作会议", "工作部署", "调研", "招标", "采购", "招聘", "教学", "启动仪式",
               "人事任免", "防疫", "廉洁", "纪委", "时装周", "品牌发布", "主题班会")
    if any(term in headline for term in affairs):
        return False
    return (any(term in subject for term in DEFAULT_TOURISM_TERMS)
            or any(target in subject for target in value.get("targets", [])))


def matches_seaside_context(text, plan):
    """Match coastal travel coverage without treating every maritime article as scenery."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    if not any(theme in SEASIDE_THEMES for theme in value.get("themes", [])):
        return False
    text = str(text or "")
    seaside_terms = ("海边", "海滨", "滨海", "海景", "海岸", "海湾", "海滩",
                     "沙滩", "海岛", "海岸线", "海水浴场")
    if any(term in text for term in seaside_terms):
        return True
    return "海" in text and any(term in text for term in SEASIDE_CONTEXT)


def matches_scenic_target_context(text, plan):
    """Recognize scene-bearing wording attached to a user-named scenic target."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    if not any(theme in SCENIC_THEMES for theme in value.get("themes", [])):
        return False
    targets = value.get("targets", [])
    if not targets or not any(target in text for target in targets):
        return False
    return matches_scenic_evidence(text, value)


def matches_scenic_evidence(text, plan):
    """Require scenery wording independent of brands, slogans and metaphors."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    subject = re.sub(r"\s+", "", str(text or ""))
    for name in ("风景名胜区", "风景区", "景观设计", "景观工程",
                 "风景线", "最美风景", "风景如画", "风光无限"):
        subject = subject.replace(name, "")
    # 山海 by itself is often an event slogan; require actual scene language.
    subject = subject.replace("山海", "")
    for target in value.get("targets", []):
        subject = subject.replace(target, "")
    scene_terms = ("云海", "海景", "观海", "瀑布", "秋瀑", "冰瀑",
                   "溪流", "山涧", "山峰", "群峰", "山峦", "山色",
                   "日出", "日落", "落日", "雪景", "雪后", "披雪",
                   "积雪", "雾凇", "红叶", "山花", "碧海", "海浪",
                    "海岸线", "层林尽染", "田园风光", "乡村风貌",
                    "城市风貌", "城市风光", "老城风貌", "街巷风貌", "灯光秀", "夜景")
    if any(term in subject for term in scene_terms):
        return True
    # Concise scenic titles such as 崂山的海 remain eligible; a park named
    # as an event venue alone does not establish what the media depicts.
    if any(target + "的海" in str(text or "") for target in value.get("targets", [])):
        return True
    event_terms = ("活动", "展演", "定向赛", "心理服务", "社会治理",
                   "工作会议", "人才", "医美", "矿泉水", "工位")
    if any(term in subject for term in event_terms):
        return False
    generic_terms = ("自然景观", "山水", "山景", "风光", "风景", "景色", "景观", "美景")
    if any(term in subject for term in generic_terms):
        return True
    # Preserve specific model-derived landscape wording, without letting an
    # institution name or broad search slogan become qualification evidence.
    for keyword in value.get("search_keywords", []):
        term = keyword.removeprefix(value.get("city", "")).strip()
        for target in value.get("targets", []):
            term = term.replace(target, "")
        term = term.removeprefix("的")
        if (len(term) >= 2 and term in subject
                and not any(word in term for word in ("山海", "风景区", "风景名胜区", "最美风景"))):
            return True
    return False


def matches_theme_context(text, plan):
    """Keep OR semantics for explicit themes; scenery has its own evidence gate."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    themes = value.get("themes", [])
    if not themes:
        return True
    if not any(theme in SCENIC_THEMES for theme in themes):
        normalized = finalize_intent(value)
        return (any(term in text for term in normalized["theme_keywords"])
                or matches_seaside_context(text, value))
    if matches_scenic_evidence(text, value):
        return True
    other_themes = [theme for theme in themes if theme not in SCENIC_THEMES]
    if not other_themes:
        return False
    # Model search terms for scenery must not leak into the other-theme path.
    other = dict(value, themes=other_themes, search_keywords=[])
    return matches_theme_context(text, other)


def museum_displays_requested(plan):
    """Require an affirmative, verbatim request for displays, not just a museum name."""
    evidence = plan.get("museum_display_request_evidence", "")
    if (plan.get("museum_display_requested") is not True or not isinstance(evidence, str)
            or not evidence.strip() or evidence.strip() not in plan.get("raw_request", "")):
        return False
    display_words = ("展品", "藏品", "馆藏", "展柜", "展板", "陈列", "展陈", "展览", "展出",
                     "标本", "蜡像", "文物", "瓷器", "陶器", "青铜器", "藏画")
    return (any(word in evidence for word in display_words)
            and not any(word in evidence for word in ("不要", "不需要", "排除", "拒绝", "不想要", "不包括", "不包含")))


def finalize_intent(plan):
    """Repair a model's category mistake without broadening any named-object constraint."""
    value = asdict(plan) if is_dataclass(plan) else dict(plan)
    value.setdefault("districts", [])
    value.setdefault("exclude_terms", [])
    targets = list(value.get("targets", []))
    themes = list(value.get("themes", []))
    search_keywords = list(value.get("search_keywords", []))
    for term in targets:
        if term in BROAD_THEMES:
            themes.append(term)
    value["purpose"] = "文旅宣传"
    value["targets"] = list(dict.fromkeys(term for term in targets
                              if term not in BROAD_THEMES and term not in PURPOSE_TERMS))
    value["themes"] = list(dict.fromkeys(term for term in themes if term not in PURPOSE_TERMS))
    value["content_policy"] = {
        "purpose": "tourism_promotion",
        "scope": "default_tourism" if not value["themes"] else "explicit_themes",
        "default_media_type": "all",
        "user_theme_required": False,
    }
    excluded = value.get("exclude_terms", [])
    words = list(value["themes"])
    search_terms = list(value["themes"])
    for names, synonyms in THEME_GROUPS:
        if any(theme in names for theme in value["themes"]):
            if any(theme in SCENIC_THEMES for theme in names):
                words.extend(SCENIC_MATCH_TERMS)
                search_terms.extend(SCENIC_SEARCH_TERMS)
            else:
                words.extend(synonyms)
                search_terms.extend(synonyms)
    # Model terms may contain a city prefix (e.g. 青岛海景). Keep the
    # original model output for provenance; match the subject without requiring
    # a source headline to repeat the city. Do not strip named targets.
    city = value.get("city", "")
    discovery_keywords = []
    for keyword in search_keywords:
        term = keyword.strip()
        if city and term.startswith(city) and term not in value["targets"]:
            term = term[len(city):].strip().removeprefix("市").removeprefix("的").strip()
        if len(term) >= 2:
            discovery_keywords.append(term)
            if not value["themes"]:
                # Retrieval expansion cannot invent a user's content theme.
                continue
            target_residue = term
            for target in value["targets"]:
                target_residue = target_residue.replace(target, "")
            target_residue = target_residue.replace("的", "").strip()
            if target_residue == term:
                words.append(term)
                search_terms.append(term)
            elif target_residue and any(theme_word in target_residue
                                        for theme_word in words if len(theme_word) >= 2):
                words.append(target_residue)
                search_terms.append(target_residue)
    value["theme_keywords"] = [word for word in dict.fromkeys(words)
                               if not any(term in word for term in excluded)]
    value["discovery_keywords"] = list(dict.fromkeys(discovery_keywords))
    value["search_terms"] = [word for word in dict.fromkeys(search_terms)
                             if len(word) >= 2 and not any(term in word for term in excluded)]
    return value
