"""Verified publisher search endpoints and script pagination, entirely offline."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import config
from culture.collector import _collect_plan
from culture.extract import find_links, pagination_branch, search_endpoint_url, extract_article
from culture.ranking import SiteQueue
from culture.types import Budget, Candidate


class PublisherSearchRouteTests(unittest.TestCase):
    def setUp(self):
        self.site = next(s for s in config.QINGDAO_SITES if s['id'] == 'dazhong')
        self.plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'], 'media_type': 'video'}
        self.form = ('<form action="https://so.dzwww.com/df/" method="get" '
                     'onsubmit="document.charset=&quot;utf-8&quot;;">'
                     '<input name="site" type="hidden" value="qingdao">'
                     '<input name="query"></form>')

    def test_observed_form_generates_scoped_target_and_theme_queries(self):
        links = find_links(self.form, self.site['url'], self.site, self.plan, page_kind='home')
        searches = [c for c in links if c.kind == 'search']
        self.assertEqual(len(searches), config.MAX_SEARCH_QUERIES)
        queries = [parse_qs(urlsplit(c.url).query)['query'][0] for c in searches]
        self.assertIn('崂山', queries)
        self.assertIn('崂山 云海 视频', queries)
        for c in searches:
            self.assertTrue(search_endpoint_url(c.url, c.url, self.site))
            self.assertEqual(c.search_query, parse_qs(urlsplit(c.url).query)['query'][0])

    def test_endpoint_rejects_changed_scope_unapproved_path_duplicate_and_redirect_parameter(self):
        base = 'https://so.dzwww.com/df/?site=qingdao&query=崂山'
        for url in [base.replace('site=qingdao', 'site=other'), base.replace('/df/', '/admin/'),
                    base + '&redirect=https://example.org', base + '&site=qingdao',
                    base.replace('https:', 'http:')]:
            with self.subTest(url=url):
                self.assertFalse(search_endpoint_url(url, url, self.site))

    def test_search_results_keep_only_configured_articles_and_same_query_pagination(self):
        url = 'https://so.dzwww.com/df/?site=qingdao&query=崂山'
        html = '<a href="https://qingdao.dzwww.com/jcsp/202611/t20261129_123.htm">崂山云海</a>'
        html += '<a href="https://other.dzwww.com/x.html">崂山云海</a>'
        html += '<a href="?query=崂山&site=qingdao&ref=2">2</a>'
        html += '<a href="?query=其他&site=qingdao&ref=2">2</a>'
        links = find_links(html, url, self.site, self.plan, page_kind='search', search_query='崂山')
        self.assertEqual(sum(c.kind == 'article' for c in links), 1)
        pages = [c for c in links if c.kind == 'pagination']
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0].search_query, '崂山')
        self.assertEqual(pagination_branch(url, self.site), pagination_branch(pages[0].url, self.site))

    def test_search_gets_early_turn_in_busy_queue(self):
        q = SiteQueue(['a'])
        q.add(Candidate('https://a.example/', 'home', 'a', kind='home', score=1000))
        for n in range(20):
            q.add(Candidate(f'https://a.example/{n}', 'ordinary', 'a', score=100))
        q.add(Candidate('https://a.example/search?q=崂山', 'search', 'a', kind='search', score=10))
        self.assertEqual(q.pop().kind, 'home')
        self.assertEqual(q.pop().kind, 'search')

    def test_result_snippet_can_recover_scenic_title_missing_named_target(self):
        url = 'https://so.dzwww.com/df/?site=qingdao&query=崂山+云海+视频'
        html = '<ul><li><h3><a href="https://qingdao.dzwww.com/jcsp/202611/t20261129_1.htm">70秒！日出青岛</a></h3>'
        html += '<div class="news"><p>视频记录崂山云海和日出。</p></div></li></ul>'
        links = find_links(html, url, self.site, self.plan, page_kind='search', search_query='崂山 云海 视频')
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].kind, 'article')
        self.assertGreater(links[0].score, 0)
        # Navigation text alone cannot supply evidence for the result card.
        links = find_links(html.replace('<div class="news">', '<nav>')
                           .replace('</div>', '</nav>'), url, self.site, self.plan,
                           page_kind='search', search_query='崂山 云海 视频')
        self.assertLess(links[0].score, 30)

    def test_observed_script_pagination_reaches_second_page(self):
        html = '<script src="//www.dzwww.com/tpl/v2015/js/xilan2015.js"></script>'
        html += '<script>myClipPage(L.tool.createClipPage(2,0),"default","htm");</script>'
        url = 'https://qingdao.dzwww.com/jcsp/'
        links = find_links(html, url, self.site, self.plan, page_kind='column', video_route=url)
        self.assertEqual([(c.kind, c.url) for c in links],
                         [('pagination', url + 'default_1.htm')])
        self.assertEqual(links[0].video_route, url)
        self.assertEqual(find_links(html, url + 'article.htm', self.site, self.plan, page_kind='article'), [])
        last = html.replace('(2,0)', '(2,1)')
        self.assertEqual(find_links(last, url + 'default_1.htm', self.site, self.plan, page_kind='pagination'), [])

    def test_scenic_video_title_beats_target_only_search_news(self):
        url = 'https://so.dzwww.com/df/?site=qingdao&query=崂山+云海+视频'
        html = '<li><h3><a href="https://qingdao.dzwww.com/jcsp/202611/t20261129_1.htm">70秒！日出青岛</a></h3>'
        html += '<div class="news">视频穿越云海，看青岛日出。</div></li>'
        html += '<li><h3><a href="https://qingdao.dzwww.com/gjzzz/202611/t20261129_2.htm">崂山住房信息</a></h3>'
        html += '<div class="news">城区住房供应情况。</div></li>'
        links = find_links(html, url, self.site, self.plan, page_kind='search', search_query='崂山 云海 视频')
        self.assertEqual(links[0].title, '70秒！日出青岛')

    def test_primary_sibling_player_is_extracted_but_sidebar_player_is_not(self):
        html = '<h1>70秒！日出青岛</h1><div class="col-sm-8 main">'
        html += '<div id="videocontent"><script>pv("https://vfile.dzwww.com/fc/fixture.mp4","95%","400","videocontent");</script></div>'
        html += '<div class="news-con"><div class="TRS_Editor"><p>青岛崂山云海与日出。</p><img src="/scene.jpg"></div></div></div>'
        html += '<aside><div id="videocontent"><script>pv("https://vfile.dzwww.com/ad.mp4");</script></div></aside>'
        article = extract_article(html, 'https://qingdao.dzwww.com/sytp/qhpic/201909/t20190919_1.htm')
        self.assertEqual([m.url for m in article.media if m.media_type == 'video'],
                         ['https://vfile.dzwww.com/fc/fixture.mp4'])
        article = extract_article(html, 'https://other.example/fixture.htm')
        self.assertFalse(any(m.media_type == 'video' for m in article.media))

    def test_production_search_route_fetches_results_then_article_without_model_or_media(self):
        article = 'https://qingdao.dzwww.com/jcsp/202611/t20261129_123.htm'
        opened = []
        web, model = Mock(), Mock()
        def fetch(url, **kwargs):
            opened.append((url, kwargs['hosts']))
            if url == self.site['url']:
                return url, self.form
            if urlsplit(url).hostname == 'so.dzwww.com':
                return url, '<a href="' + article + '">青岛崂山云海</a>'
            return url, '<h1>青岛崂山云海</h1><div class="news-con"><p>青岛崂山云海翻涌。</p><video src="/v.mp4"></video></div>'
        web.html.side_effect = fetch
        web.download.side_effect = AssertionError('no media')
        model.complete.side_effect = AssertionError('no model')
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [self.site]})):
            report = _collect_plan(self.plan, Budget(max_pages=12, max_calls=0), model, web,
                lambda _: None, output_dir=Path(tmp), discovery_only=True)
        self.assertGreater(report['funnel_counts']['overall']['search_pages_opened'], 0)
        self.assertEqual(report['discovery']['unique_video_addresses_matching_request'], 1)
        self.assertIn(article, [u for u, _ in opened])
        for url, hosts in opened:
            self.assertEqual('so.dzwww.com' in hosts, urlsplit(url).hostname == 'so.dzwww.com')
        web.download.assert_not_called()
        model.complete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
