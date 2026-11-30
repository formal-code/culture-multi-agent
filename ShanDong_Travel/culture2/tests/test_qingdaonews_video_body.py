"""Observed Qingdaonews video-body template, tested without network or models."""
import unittest

from culture.extract import article_matches_targets, city_evidence, extract_article


class QingdaonewsVideoBodyTests(unittest.TestCase):
    url = 'https://www.qingdaonews.com/content/2025-03/13/content_23647646.htm'
    # Minimal reproduction of the live .m-ct / flashContent / source structure.
    # Surrounding navigation and recommendations are synthetic negative fixtures.
    html = '''<title>青岛崂山：云海奇观 宛如仙境</title>
        <nav><video src='/navigation.mp4'></video></nav>
        <div class='g-box-3 fl'><div class='m-ct mb80'>
          <div id='flashContent'><video class='main_video' controls='true'
            poster='/images/cloud-sea.jpg'>
            <source class='mp4' src='http://v.qingdaonews.com/vod/3d379551619f622da95e7b3e0e19df0f.mp4'>
            <source src=''>
            <source src='http://v.qingdaonews.com/vod/3d379551619f622da95e7b3e0e19df0f.mp4'>
            您的浏览器暂时无法播放此视频。
          </video></div>
          <p>近日，青岛崂山风景名胜区惊现云海景观。</p>
        </div><div class='recommend'><video src='/unrelated.mp4'></video></div></div>'''

    def test_observed_video_body_extracts_single_explicit_mp4(self):
        article = extract_article(self.html, self.url)
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, '.m-ct')
        self.assertEqual(len(article.media), 1)
        self.assertEqual(article.media[0].media_type, 'video')
        self.assertEqual(article.media[0].url,
                         'http://v.qingdaonews.com/vod/3d379551619f622da95e7b3e0e19df0f.mp4')
        self.assertIn('崂山风景名胜区', article.text)
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'], 'media_type': 'video'}
        self.assertTrue(article_matches_targets(article, plan))
        self.assertEqual(city_evidence(article, plan)['status'], 'confirmed')

    def test_template_is_scoped_to_observed_hosts(self):
        article = extract_article(self.html, 'https://example.org/content/2025-03/13/content_1.htm')
        self.assertFalse(article.is_article)
        self.assertEqual(article.media, [])

    def test_video_only_body_and_news_subdomain_remain_supported(self):
        html = '<title>青岛崂山云海</title><div class="m-ct"><video src="/cloud.mp4"></video></div>'
        article = extract_article(html, self.url.replace('www.', 'news.'))
        self.assertTrue(article.is_article)
        self.assertEqual([m.url for m in article.media], ['https://news.qingdaonews.com/cloud.mp4'])

    def test_column_with_same_css_class_is_not_an_article(self):
        article = extract_article(self.html, 'https://www.qingdaonews.com/node/node_146133.htm')
        self.assertFalse(article.is_article)
        self.assertEqual(article.media, [])

    def test_existing_endtext_article_template_is_preserved(self):
        html = '<title>航拍青岛：雪后崂顶美如画</title><div id="endText">'
        html += '<p>雪后的青岛崂山，呈现出与往昔不一样的景色。</p><video src="/snow.mp4"></video></div>'
        article = extract_article(html, self.url)
        self.assertTrue(article.is_article)
        self.assertEqual(article.body_selector, '#endText')
        self.assertEqual(len(article.media), 1)


if __name__ == '__main__':
    unittest.main()
