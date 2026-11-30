"""Regression for the news-con body observed on Qingdao Dazhong, offline."""
import unittest

from culture.extract import (article_matches_targets, city_evidence, extract_article,
                             find_links, is_article_url)
from culture.types import Article


SITE = {"id": "dazhong", "name": "大众网青岛", "url": "https://qingdao.dzwww.com/",
        "hosts": ["qingdao.dzwww.com"], "search_enabled": False}


class QingdaoArticleTests(unittest.TestCase):
    def test_city_evidence_uses_content_not_source_domain(self):
        plan = {"raw_request": "青岛的海边风景", "city": "青岛", "targets": [],
                "themes": ["海边风景"], "search_keywords": ["海边"], "districts": [],
                "exclude_terms": [], "media_type": "all"}
        self.assertEqual(city_evidence(Article("u", "沿海日落", "海边风光。", []), plan)["status"],
                         "uncertain")
        self.assertEqual(city_evidence(Article("u", "青岛海边日落", "海边风光。", []), plan),
                         {"status": "confirmed", "evidence_type": "title", "evidence": "青岛"})
        self.assertEqual(city_evidence(Article("u", "聊城海边日落", "海边风光。", []), plan),
                         {"status": "mismatch", "evidence_type": "title", "evidence": "聊城"})

    def test_publisher_suffix_cannot_make_out_of_city_article_match(self):
        plan = {"raw_request": "青岛崂山风光", "city": "青岛", "targets": ["崂山"],
                "themes": ["风光"], "search_keywords": ["崂山", "风光"], "districts": [],
                "exclude_terms": [], "media_type": "all"}
        article = Article(
            "u", "威海：避暑胜地 风光秀美_青岛大众网_青岛新闻类综合门户网站",
            "本文介绍威海的避暑风光，并提到崂山旅游专题。", [])
        self.assertEqual(
            city_evidence(article, plan),
            {"status": "mismatch", "evidence_type": "title", "evidence": "威海"})

    def test_seaside_listing_discovers_destination_not_maritime_industry_news(self):
        html = '''<div class="list">
            <a href="./201205/t20120514_7129961.htm">青岛海泉湾度假区·海鲜大世界</a>
            <a href="./202611/t20261128_10787843.shtml">青岛海洋产业会议召开</a>
            </div>'''
        plan = {"raw_request": "青岛的海边风景", "city": "青岛", "targets": [],
                "themes": ["海边风景"], "search_keywords": ["青岛海边", "青岛海滨", "青岛海景"],
                "districts": [], "exclude_terms": [], "media_type": "all"}
        diagnostics = {}
        links = find_links(html, "https://qingdao.dzwww.com/luyou/Photo/",
                           SITE, plan, page_kind="column", diagnostics=diagnostics)
        articles = [link for link in links if link.kind == "article"]
        self.assertEqual([link.title for link in articles], ["青岛海泉湾度假区·海鲜大世界"])
        self.assertEqual(diagnostics["accepted_articles"], 1)
        self.assertEqual(diagnostics["irrelevant_articles"], 1)
        self.assertTrue(article_matches_targets(Article("u", articles[0].title, "", []), plan))

    def test_tourism_department_coastal_article_title_is_discoverable(self):
        html = '''<a href="/wlzx/202611/t20261127_10787086.shtml">
            收藏！橘子海、高空观景台、沿海公路……青岛宝藏日落机位一次集齐</a>'''
        plan = {"raw_request": "青岛的海边风景", "city": "青岛", "targets": [],
                "themes": ["海边风景"], "search_keywords": [], "districts": [],
                "exclude_terms": [], "media_type": "all"}
        links = find_links(html, "http://whlyj.qingdao.gov.cn/wlzx/index.shtml",
                           {"id": "tourism", "name": "青岛文旅局",
                            "url": "http://whlyj.qingdao.gov.cn/",
                            "hosts": ["whlyj.qingdao.gov.cn"], "search_enabled": True},
                           plan, page_kind="column")
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].kind, "article")
        self.assertTrue(article_matches_targets(Article("u", links[0].title, "", []), plan))

    def test_link_diagnostics_explain_rejected_article_title(self):
        html = '<a href="/202611/t20261128_10787843.shtml">青岛海洋产业会议召开</a>'
        diagnostics = {}
        links = find_links(html, "https://qingdao.dzwww.com/", SITE,
                           {"city": "青岛", "themes": ["海边风景"], "targets": [],
                            "search_keywords": ["青岛海边"]},
                           page_kind="home", diagnostics=diagnostics)
        self.assertEqual(links, [])
        self.assertEqual(diagnostics["links_seen"], 1)
        self.assertEqual(diagnostics["irrelevant_articles"], 1)
        self.assertIn("文章标题相关度不足", diagnostics["samples"][0]["reason"])
        self.assertNotIn("?", diagnostics["samples"][0]["url"])

    def test_news_con_images_are_extracted_without_navigation_images(self):
        html = '''<title>海景如画_文旅频道_青岛大众网</title>
            <nav><img src='/logo.png'><a href='/'>首页</a></nav>
            <div class='main'><h2>海景如画</h2>
              <div class='news-con'><p>海湾的海景与海岸风光。</p>
                <p><img src='/bay.jpg' alt='海湾海景'></p>
                <p><img data-original='/coast.jpg' src='/placeholder.jpg' alt='海岸'></p>
              </div>
            </div><div class='recommend'><img src='/other.jpg'></div>'''
        article = extract_article(html, 'https://qingdao.dzwww.com/tour/202606/t20260629_17881212.htm')
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, '.news-con')
        self.assertEqual({m.url.rsplit('/', 1)[-1] for m in article.media}, {'bay.jpg', 'coast.jpg'})
        self.assertTrue(article_matches_targets(article, {
            'city': '青岛', 'themes': ['海边风景'], 'search_keywords': ['青岛海景'],
            'targets': [], 'districts': [], 'exclude_terms': []}))

    def test_qingdaonews_endtext_body_and_adjacent_image_context_are_extracted(self):
        html = '''<title>“冬趣崂山”采风走进百果溪谷 - 青岛新闻网</title>
            <div class="qtree">青岛新闻网 &gt; 文旅频道 &gt; 正文</div>
            <div class="commonLeft"><div class="padding">
              <h1>“冬趣崂山”采风走进百果溪谷</h1>
              <div id="endText" class="s">
                <p>采风活动走进位于崂山区北宅街道的百果溪谷，感受现代化乡村风貌。</p>
                <p style="text-align:center"><img src="https://news.qingdaonews.com/images/valley.jpg"></p>
                <p>示范区依山傍水，规划了多条乡村游览路线。</p>
              </div>
              <div class="flink"><p>相关链接</p></div>
            </div></div>'''
        article = extract_article(html, "https://news.qingdaonews.com/content/2024-03/07/content_23546979.htm")
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, "#endText")
        self.assertIn("崂山区北宅街道", article.text)
        self.assertEqual(len(article.media), 1)
        self.assertIn("崂山区北宅街道", article.media[0].nearby_context)
        self.assertIn("多条乡村游览路线", article.media[0].nearby_context)
        self.assertNotIn("相关链接", article.media[0].nearby_context)

    def test_qingdao_tourism_bureau_trs_body_is_scoped_and_keeps_target_filter(self):
        html = '''<title>崂山山海风光</title>
            <meta name="ArticleTitle" content="崂山山海风光">
            <meta name="PubDate" content="2026-11-27 13:53">
            <div class="related"><video src="/related.mp4"></video></div>
            <div id="Content"><div class="trs_editor_view">
              <p>青岛崂山的山海风光与日落景色。</p>
              <p><img src="./cloud.jpg" alt="崂山云海"></p>
              <video src="./scenic.mp4"></video>
            </div></div>'''
        url = "http://whlyj.qingdao.gov.cn/wlzx/202611/t20261127_10787086.shtml"
        article = extract_article(html, url)
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, "#Content .trs_editor_view")
        self.assertIn("崂山的山海风光", article.text)
        self.assertEqual(
            {(media.media_type, media.url.rsplit("/", 1)[-1]) for media in article.media},
            {("image", "cloud.jpg"), ("video", "scenic.mp4")},
        )
        self.assertTrue(article_matches_targets(article, {
            "city": "青岛", "targets": ["崂山"], "themes": ["风光"],
            "exclude_terms": [], "media_type": "video",
        }))

        unrelated_host = extract_article(html, "https://example.org/202611/t20261127_10787086.shtml")
        self.assertFalse(unrelated_host.is_article)

    def test_qingdao_tourism_bureau_scenic_article_without_laoshan_stays_out_of_scope(self):
        html = '''<title>收藏！橘子海、高空观景台、沿海公路……青岛宝藏日落机位</title>
            <meta name="PubDate" content="2026-11-27 13:53">
            <div id="Content"><div class="trs_editor_view">
              <p>青岛傍晚的橘子海与日落景色十分迷人。</p>
              <p><img src="./sunset.jpg"></p>
            </div></div>'''
        article = extract_article(
            html, "http://whlyj.qingdao.gov.cn/wlzx/202611/t20261127_10787086.shtml")
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, "#Content .trs_editor_view")
        self.assertEqual([media.media_type for media in article.media], ["image"])
        self.assertFalse(article_matches_targets(article, {
            "city": "青岛", "targets": ["崂山"], "themes": ["风光"],
            "exclude_terms": [], "media_type": "video",
        }))

    def test_laoshan_scenic_news_body_and_gallery_captions_are_extracted(self):
        news_html = '''<title>崂山的秋瀑有多迷人？来了你就懂了-青岛崂山风景区</title>
            <div class="m-txt"><h2>崂山的秋瀑有多迷人？来了你就懂了</h2>
              <p>崂山的秋瀑从岩缝、林间一路奔涌而下。</p>
              <p><img src="/upload/autumn-waterfall.jpg"></p></div>'''
        article = extract_article(news_html, "https://qdlaoshan.cn/News-info-nid-6591.html")
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, ".m-txt")
        self.assertEqual(article.media[0].url, "https://qdlaoshan.cn/upload/autumn-waterfall.jpg")
        plan = {"raw_request": "青岛崂山风光", "city": "青岛", "targets": ["崂山"],
                "themes": ["风光"], "search_keywords": ["崂山风光"], "districts": [],
                "exclude_terms": [], "media_type": "all"}
        self.assertTrue(article_matches_targets(article, plan))

        gallery_html = '''<title>四季崂山-青岛崂山风景区</title>
            <div class="m-pic-3"><ul>
              <li><img src="/upload/cloud-sea.jpg"><strong>崂山云海</strong></li>
              <li><img src="/upload/stone.jpg"><strong>人文石刻</strong></li>
            </ul></div>'''
        gallery = extract_article(gallery_html, "https://qdlaoshan.cn/Jing-season-s1-3.html")
        self.assertTrue(gallery.is_article)
        self.assertIn("四季崂山", gallery.title)
        self.assertEqual(gallery.body_selector, ".m-pic-3")
        self.assertEqual([media.caption for media in gallery.media], ["崂山云海", "人文石刻"])
        self.assertIn("崂山云海", gallery.media[0].nearby_context)
        self.assertTrue(article_matches_targets(gallery, plan))

        winter_html = '''<title>四季崂山-青岛崂山风景区</title>
            <div class="m-pic-3"><ul>
              <li><img src="/upload/snowy-peak.jpg"><strong>雪中狮子峰</strong></li>
              <li><img src="/upload/icefall.jpg"><strong>九水冰瀑</strong></li>
            </ul></div>'''
        winter = extract_article(winter_html, "https://qdlaoshan.cn/Jing-season-s1-4.html")
        self.assertTrue(article_matches_targets(winter, plan))

    def test_laoshan_scenic_video_detail_extracts_relative_mp4(self):
        html = '''<title>崂山的海-青岛崂山风景区</title>
            <div class="m-txt"><h2>崂山的海</h2>
              <div class="m-txt-2"><div id="video"></div>
                <script>new ChimeePlayer({src: 'lsh.mp4'});</script>
              </div></div>'''
        article = extract_article(html, "https://qdlaoshan.cn/Video-info-vid-35.html")
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, ".m-txt")
        self.assertEqual([(media.media_type, media.url) for media in article.media],
                         [("video", "https://qdlaoshan.cn/lsh.mp4")])
        plan = {"raw_request": "青岛崂山风光", "city": "青岛", "targets": ["崂山"],
                "themes": ["风光"], "search_keywords": ["崂山风光"], "districts": [],
                "exclude_terms": [], "media_type": "all"}
        self.assertTrue(article_matches_targets(article, plan))

    def test_laoshan_catalog_pages_are_not_mistaken_for_articles(self):
        self.assertFalse(is_article_url("https://qdlaoshan.cn/News-index-s1-2.html"))
        self.assertFalse(is_article_url("https://qdlaoshan.cn/Video-index-s1-1-s2-5.html"))
        self.assertTrue(is_article_url("https://qdlaoshan.cn/Video-info-vid-35.html"))

    def test_news_con_on_index_does_not_make_column_an_article(self):
        article = extract_article("<div class='news-con'><img src='/thumb.jpg'></div>",
                                  'https://qingdao.dzwww.com/tour/')
        self.assertFalse(article.is_article)
        self.assertEqual(article.media, [])


if __name__ == '__main__':
    unittest.main()
