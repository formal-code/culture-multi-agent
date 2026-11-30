"""运行配置：在 PyCharm 中运行 main.py；密钥只从环境变量读取。"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUPPORTED_CITIES = ("聊城", "青岛")
SHANDONG_CITY_NAMES = ("济南", "青岛", "淄博", "枣庄", "东营", "烟台", "潍坊", "济宁",
                       "泰安", "威海", "日照", "临沂", "德州", "聊城", "滨州", "菏泽")
CITY = "聊城"  # Backward-compatible default used by older callers and tests.
# 模型名称从环境变量读取
MODEL = os.getenv("CULTURE_MODEL", "qwen4-max")
# 延用旧项目的北京业务空间主机名；这不是 API 密钥。
API_HOST = os.getenv("DASHSCOPE_API_HOST", "ws-vclbcdqdhsclgzcb.cn-beijing.maas.aliyuncs.com")
# 固定使用A原始交付的接口
API_BASE = "https://ws-vclbcdqdhsclgzcb.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
# 密钥从这个环境变量读取
API_KEY_ENV = "DATA_OPENAI_API_KEY"

INITIAL_PAGES = 35                # 每站5页，7站完成一轮；之后继续扩展
MAX_PAGES = 280                   # 页面总上限；不设素材或视频最低数量
MAX_CANDIDATES = 500              # 下载失败、review、reject也计入候选尝试
MAX_MODEL_CALLS = 501             # 1次需求解析 + 最多500次素材审核
MAX_REQUESTS = 1800               # 含规则文件、跳转、网页和下载
MAX_SECONDS = 90 * 60
MAX_DOWNLOAD_BYTES = 15 * 1024 ** 3  # 整轮媒体已读取数据最多15GiB（含失败及丢弃文件）
SITE_BATCH = 5
MIXED_IMAGE_REVIEW_BATCH = 2       # 每篇先审2张；其余图片在页面发现阶段后继续，不删除候选
MAX_LINKS_PER_PAGE = 300
MAX_SEARCH_QUERIES = 6
MAX_EMPTY_PAGINATION_PAGES = 3    # 同一栏目连续没有新相关文章时停止该栏翻页
PAGE_TIMEOUT = 20                 # HTTP 单页总读取时限
MODEL_CONNECT_TIMEOUT = 8         # 建立接口连接的等待上限
MODEL_TIMEOUT = 45                # 等待回复数据的读取超时，不是整轮运行时长
DOWNLOAD_TIMEOUT = 120
MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 250 * 1024 * 1024
OUTPUT_DIR = ROOT / "data" / CITY

# 用户明确要求尝试这些页面提供的视频地址：仅此域名、路径和视频类型
# 将可读取的 robots 禁止声明改为提示；不会忽略媒体HTTP错误或登录限制。
# 改为空字典即可恢复全部遵守 robots 禁止规则。
VIDEO_ROBOTS_WARNING_ONLY = {"api.lcxw.cn": ("/upload/mp4/",)}

# 新增官网主要在这里加入口；不要把媒体 CDN 当作文章网站加入。
OFFICIAL_SITES = [
    {"id": "news", "name": "聊城新闻网", "url": "https://www.lcxw.cn/",
     "hosts": ["www.lcxw.cn", "lcxw.cn"], "search_enabled": False,
     "prefer_https": True,
     "entry_urls": ["https://www.lcxw.cn/shiting/", "https://www.lcxw.cn/shipin/shupingshipin/"]},
    {"id": "gov", "name": "聊城市人民政府", "url": "http://www.liaocheng.gov.cn/",
     "hosts": ["www.liaocheng.gov.cn"], "search_enabled": True,
     "entry_urls": ["http://www.liaocheng.gov.cn/channel_t_156_11744/"]},
    {"id": "tourism", "name": "聊城市文化和旅游局", "url": "http://wlj.liaocheng.gov.cn/",
     "hosts": ["wlj.liaocheng.gov.cn"], "search_enabled": True,
     "entry_urls": ["http://wlj.liaocheng.gov.cn/channel_t_296_26904/",
                    "http://wlj.liaocheng.gov.cn/channel_t_296_26879/"]},
    {"id": "dongchangfu", "name": "东昌府区人民政府", "url": "http://www.dongchangfu.gov.cn/",
     "hosts": ["www.dongchangfu.gov.cn", "dongchangfu.gov.cn"], "search_enabled": True},
    {"id": "dazhong", "name": "大众网聊城", "url": "https://liaocheng.dzwww.com/",
     "hosts": ["liaocheng.dzwww.com"], "search_enabled": True},
    {"id": "natural_resources", "name": "聊城市自然资源和规划局", "url": "http://zrghj.liaocheng.gov.cn/",
     "hosts": ["zrghj.liaocheng.gov.cn"], "search_enabled": True},
    {"id": "canal_museum", "name": "中国运河文化博物馆", "url": "https://yunhebowuguan.cn/",
     "hosts": ["yunhebowuguan.cn", "www.yunhebowuguan.cn"], "search_enabled": True},
]

# Keep the original Liaocheng configuration intact and route each request to
# sources configured for its explicitly requested city.
QINGDAO_SITES = [
    {"id": "laoshan_scenic", "name": "青岛崂山风景名胜区", "url": "https://qdlaoshan.cn/",
     "hosts": ["qdlaoshan.cn", "www.qdlaoshan.cn"], "search_enabled": False,
     "entry_urls": ["https://qdlaoshan.cn/News-index-s1-2.html",
                    "https://qdlaoshan.cn/Video-index-s1-1-s2-5.html"],
     "entry_media_types": {"https://qdlaoshan.cn/Video-index-s1-1-s2-5.html": "video"},
     "media_page_urls": [
         {"url": "https://qdlaoshan.cn/Jing-season-s1-1.html", "title": "四季崂山春季图片"},
         {"url": "https://qdlaoshan.cn/Jing-season-s1-2.html", "title": "四季崂山夏季图片"},
         {"url": "https://qdlaoshan.cn/Jing-season-s1-3.html", "title": "四季崂山秋季图片"},
         {"url": "https://qdlaoshan.cn/Jing-season-s1-4.html", "title": "四季崂山冬季图片"},
     ]},
    {"id": "dazhong", "name": "大众网青岛", "url": "https://qingdao.dzwww.com/",
     "hosts": ["qingdao.dzwww.com"], "search_enabled": True,
     # Observed publisher GET form, 2026-11-29. Not an article-source host.
     "search_endpoints": [{"url": "https://so.dzwww.com/df/", "query_field": "query",
                           "fixed_params": {"site": "qingdao"}, "page_fields": ["ref"],
                           "charset_only_submit": True}]},
    {"id": "gov", "name": "青岛市人民政府", "url": "https://www.qingdao.gov.cn/",
     "hosts": ["www.qingdao.gov.cn", "qingdao.gov.cn"], "search_enabled": True},
    {"id": "tourism", "name": "青岛市文化和旅游局", "url": "http://whlyj.qingdao.gov.cn/",
     "hosts": ["whlyj.qingdao.gov.cn"], "search_enabled": True,
     "entry_urls": ["http://whlyj.qingdao.gov.cn/wlzx/index.shtml"]},
    {"id": "qingdaonews", "name": "青岛新闻网", "url": "https://www.qingdaonews.com/",
     "hosts": ["www.qingdaonews.com", "news.qingdaonews.com", "v.qingdaonews.com"],
     # Reuse the video-news column recorded by the earlier source verification.
     # This is a column seed, not a manually supplied article counted as discovery.
     "entry_urls": ["https://www.qingdaonews.com/node/node_146133.htm"],
     "entry_media_types": {"https://www.qingdaonews.com/node/node_146133.htm": "video"},
     "search_enabled": True},
    {"id": "natural_resources", "name": "青岛市自然资源和规划局",
     "url": "http://zrzygh.qingdao.gov.cn/", "hosts": ["zrzygh.qingdao.gov.cn"],
     "search_enabled": True},
]

OFFICIAL_SITES_BY_CITY = {"聊城": OFFICIAL_SITES, "青岛": QINGDAO_SITES}


def sites_for_city(city):
    """Return only configured sources for a supported, model-parsed city."""
    if city == CITY:
        return OFFICIAL_SITES
    try:
        return OFFICIAL_SITES_BY_CITY[city]
    except KeyError as exc:
        raise ValueError("暂不支持该城市；当前支持：" + "、".join(SUPPORTED_CITIES)) from exc


def output_dir_for_city(city):
    """Keep city deliveries separate; preserve the legacy Liaocheng override."""
    if city == CITY:
        return OUTPUT_DIR
    if city not in SUPPORTED_CITIES:
        raise ValueError("暂不支持该城市：" + str(city))
    return ROOT / "data" / city

TOURISM_TERMS = ("文旅", "旅游", "景区", "景点", "风光", "古城", "古建筑", "非遗",
                 "传统技艺", "民俗", "美食", "博物馆", "夜景", "夜游", "文化", "运河")
CITY_DEFAULT_TERMS = {
    "聊城": TOURISM_TERMS,
    "青岛": ("文旅", "旅游", "景区", "景点", "海滨", "海岸", "海景", "沙滩", "山海",
             "自然风光", "古建筑", "非遗", "传统技艺", "民俗", "美食", "博物馆", "文化"),
}
CITY_LOCATION_TERMS = {
    "聊城": ("聊城", "东昌府", "临清", "高唐", "阳谷", "莘县", "冠县", "东阿", "茌平",
             "光岳楼", "东昌湖", "山陕会馆", "景阳冈", "狮子楼"),
    "青岛": ("青岛", "崂山", "市南区", "市北区", "李沧区", "城阳区", "黄岛区",
             "西海岸新区", "即墨区", "胶州市", "平度市", "莱西市", "胶州湾"),
}
NEWS_NOISE = ("会议", "调研", "工作部署", "表彰", "招聘", "招标", "采购", "小学", "教学",
              "养老服务", "照护", "贯彻", "条例", "公示", "通知公告", "人事任免")

# Source-backed discovery vocabulary, not user-supplied targets or themes.
# Each location must have an explicit address or district/venue statement.
DISTRICT_LANDMARKS = {
    "青岛": {"市南区": ("银鱼巷", "八大关", "花石楼", "太平角", "奥帆中心", "情人坝", "栈桥")},
}
DISTRICT_LANDMARK_EVIDENCE = {
    "青岛:市南区": [
        {"landmarks": ["银鱼巷", "八大关", "花石楼", "太平角", "奥帆中心", "情人坝"],
         "source_url": "https://qingdao.dzwww.com/gjzzz/202610/t20261008_18181739.htm",
         "evidence": "银鱼巷 地址： 市南区宁阳路；八大关风景区 地址： 市南区南海路11号；地址： 市南区太平角；地址： 市南区奥帆中心；地址： 市南区奥帆中心情人坝",
         "basis": "Explicit address sections in saved candidate_sources; semicolon-separated excerpts."},
        {"landmarks": ["栈桥"],
         "source_url": "http://whlyj.qingdao.gov.cn/wlzx/202611/t20261120_10782186.shtml",
         "evidence": "当天市南区在栈桥同步启动一年一度·鸥友赴约会",
         "basis": "Explicit district and venue statement in saved candidate_sources."},
    ],
}
