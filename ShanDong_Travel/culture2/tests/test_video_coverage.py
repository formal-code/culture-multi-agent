"""Coverage diagnostics use production discovery with no models or media I/O."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import config
from check_video_coverage import NoMediaWeb, NoModel, run_coverage
from culture.collector import _collect_plan
from culture.extract import find_links, pagination_branch
from culture.types import Budget, CollectionError


class VideoCoverageTests(unittest.TestCase):
    def fixtures(self):
        sites = [{'id': sid, 'name': sid, 'url': f'https://{sid}.example/',
                  'hosts': [f'{sid}.example'], 'search_enabled': False} for sid in ('a', 'b')]
        pages = {
            sites[0]['url']: '<a href="/cloud.html">青岛崂山云海风光</a>'
                            '<a href="/folk.html">青岛崂山民俗</a>'
                            '<a href="/empty.html">青岛崂山秋景风光</a>'
                            '<a href="/unknown.html">青岛崂山雪景视频</a>',
            'https://a.example/cloud.html': '<h1>青岛崂山云海风光</h1><div class="article-content">'
                '<p>青岛崂山云海景观。</p><video src="/cloud.mp4"></video>'
                '<video src="/stream.m3u8"></video></div>',
            'https://a.example/folk.html': '<h1>青岛崂山民俗</h1><div class="article-content">'
                '<p>传统手艺制作。</p><video src="/folk.mp4"></video></div>',
            'https://a.example/empty.html': '<h1>青岛崂山秋景风光</h1><div class="article-content">'
                '<p>青岛崂山秋景和云海。</p><img src="/photo.jpg"></div>',
            'https://a.example/unknown.html': '<h1>青岛崂山雪景视频</h1>',
            sites[1]['url']: '<a href="/bay.html">青岛崂山海景风光</a>',
            'https://b.example/bay.html': '<h1>青岛崂山海景风光</h1><div class="article-content">'
                '<p>青岛崂山海景。</p><video src="https://a.example/cloud.mp4"></video></div>',
        }
        return sites, pages

    def test_records_before_after_filter_counts_and_deduplicates_without_download(self):
        sites, pages = self.fixtures()
        web = Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        web.download.side_effect = AssertionError('must never download')
        messages = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            city = root / 'data' / '青岛'
            city.mkdir(parents=True)
            (city / 'research.json').write_bytes(b'unchanged')
            source = root / 'previous.json'
            source.write_text(json.dumps({'plan': {'raw_request': '青岛崂山风光的图片和视频',
                'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'],
                'search_keywords': ['云海'], 'media_type': 'all'}}), encoding='utf-8')
            with patch.object(config, 'ROOT', root), \
                    patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': sites}):
                with patch.object(config, 'INITIAL_PAGES', 1):
                    report, directory = run_coverage(source, max_pages=20, per_site=10,
                                                    web_factory=lambda _: web, progress=messages.append)
            discovery = report['discovery']
            self.assertEqual(discovery['unique_video_addresses_before_filter'], 3)
            self.assertEqual(discovery['unique_video_addresses_matching_request'], 2)
            self.assertEqual(discovery['download_status'], 'not_run')
            self.assertEqual(discovery['model_review_status'], 'not_run')
            self.assertTrue(any('站内关键词搜索执行0次' in gap for gap in discovery['coverage_gaps']))
            self.assertFalse(discovery['complete_site_search_verified'])
            self.assertIn('2个前置匹配', report['reason'])
            self.assertNotIn('通过 0', report['reason'])
            self.assertTrue(any('[自动扩展]' in message for message in messages))
            self.assertFalse(any('通过 0' in message for message in messages))
            self.assertEqual(len(discovery['articles']), 4)
            self.assertEqual(report['funnel_counts']['overall']['article_bodies_recognized'], 4)
            self.assertEqual(report['funnel_counts']['overall']['media_downloaded'], 0)
            self.assertEqual(report['candidates_attempted'], 0)
            self.assertEqual(report['model_calls'], 0)
            self.assertEqual(report['download_bytes'], 0)
            self.assertTrue(report['verification']['formal_delivery_hashes_unchanged'])
            self.assertEqual((city / 'research.json').read_bytes(), b'unchanged')
            self.assertEqual(report['plan']['media_type'], 'video')
            self.assertEqual(report['plan']['raw_request'], '青岛崂山风光的图片和视频')
            self.assertTrue((directory / 'source_check.json').is_file())
            self.assertTrue((directory / 'source_check.txt').is_file())
            summary = (directory / 'source_check.txt').read_text(encoding='utf-8')
            self.assertIn('前置匹配的视频候选：2个去重地址', summary)
            self.assertIn('青岛崂山云海风光', summary)
            self.assertNotIn('通过 0', summary)
            self.assertFalse((directory / 'research.json').exists())
            site_a = next(r for r in discovery['by_site'] if r['site_id'] == 'a')
            self.assertEqual(site_a['body_recognition_failures'], 1)
            self.assertEqual(site_a['matching_articles_without_video'], 1)
            self.assertEqual(next(r for r in discovery['video_addresses'] if r['hls'])['url'],
                             'https://a.example/stream.m3u8')
        web.download.assert_not_called()

    def test_per_site_limit_leaves_other_sites_a_turn_and_records_deferred(self):
        sites, pages = self.fixtures()
        web = Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['风光'], 'media_type': 'video'}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': sites}):
            report = _collect_plan(plan, Budget(max_pages=20, max_calls=0), NoModel(), web,
                lambda _: None, output_dir=Path(tmp), discovery_only=True, max_pages_per_site=1)
        opened = [c.args[0] for c in web.html.call_args_list]
        self.assertEqual(opened, [sites[0]['url'], sites[1]['url']])
        self.assertTrue(report['discovery']['deferred_by_site_limit'])
        self.assertTrue(any('达到每站页数上限' in gap for gap in report['discovery']['coverage_gaps']))
        self.assertNotIn('队列已探索完毕', report['reason'])
        self.assertTrue(all(r['pages_attempted'] == 1 for r in report['discovery']['by_site']))
        web.download.assert_not_called()

    def test_total_page_budget_is_honored_and_pending_queue_is_saved(self):
        sites, pages = self.fixtures()
        web = Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': sites}):
            report = _collect_plan({'city': '青岛', 'themes': ['风光'], 'targets': ['崂山'],
                                    'media_type': 'video'},
                Budget(max_pages=1, max_calls=0), NoModel(), web, lambda _: None,
                output_dir=Path(tmp), discovery_only=True)
        self.assertEqual(report['pages_read'], 1)
        self.assertEqual(report['status'], '发现检查停止')
        self.assertNotIn('通过 0', report['reason'])
        self.assertIn('未执行下载或模型审核', report['reason'])
        self.assertTrue(report['discovery']['pending_candidates'])
        web.download.assert_not_called()

    def test_production_discovery_follows_qingdao_tourism_index_pagination(self):
        site = {
            'id': 'tourism', 'name': '青岛市文化和旅游局',
            'url': 'http://whlyj.qingdao.gov.cn/',
            'hosts': ['whlyj.qingdao.gov.cn'], 'search_enabled': False,
            'entry_urls': ['http://whlyj.qingdao.gov.cn/wlzx/index.shtml'],
        }
        index = site['entry_urls'][0]
        second_page = index + '?i=1'
        article_one = 'http://whlyj.qingdao.gov.cn/wlzx/202611/t20261129_10000001.shtml'
        article_two = 'http://whlyj.qingdao.gov.cn/wlzx/202611/t20261128_10000002.shtml'
        pager = '''<script src="../images/pageTotalChangeInfo_newsList.js"></script>
            <script>
              var PAGE_COUNT="490"; var PAGE_INDEX="0";
              var PAGE_NAME="index"; var PAGE_EXT="shtml";
              $.ajax({url:'./' + curNum + ".json?v="});
            </script>'''
        pages = {
            site['url']: '<html></html>',
            index: '<a href="' + article_one + '">崂山云海风光</a>' + pager,
            second_page: '<a href="' + article_two + '">崂山秋日自然风光</a>' + pager,
            article_one: '<h1>崂山云海风光</h1><div id="Content"><div class="trs_editor_view">'
                         '<p>青岛崂山云海风光，山间云雾随风变化，景色秀丽。</p>'
                         '</div></div>',
            article_two: '<h1>崂山秋日自然风光</h1><div id="Content"><div class="trs_editor_view">'
                         '<p>青岛崂山秋日自然风光，山林层次分明，沿途景色宜人。</p>'
                         '</div></div>',
        }
        web = Mock()
        web.html.side_effect = lambda url, **kwargs: (url, pages[url])
        web.download.side_effect = AssertionError('discovery must not download media')
        plan = {'city': '青岛', 'targets': ['崂山'], 'themes': ['自然风光'],
                'media_type': 'video'}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(config, 'OFFICIAL_SITES_BY_CITY', {'青岛': [site]}):
            report = _collect_plan(plan, Budget(max_pages=8, max_calls=0), NoModel(), web,
                lambda _: None, output_dir=Path(tmp), discovery_only=True)

        self.assertFalse(any(candidate.kind == 'pagination' for candidate in
            find_links(pager, 'https://other.example/wlzx/index.shtml', site, plan,
                       page_kind='column')))
        self.assertEqual(pagination_branch(index, site), pagination_branch(second_page, site))
        opened = [call.args[0] for call in web.html.call_args_list]
        self.assertIn(second_page, opened)
        self.assertIn(article_two, opened)
        self.assertEqual(report['funnel_counts']['overall']['article_links_discovered'], 2)
        self.assertEqual(report['funnel_counts']['overall']['article_pages_opened'], 2)
        self.assertEqual(report['discovery']['media_requests'], 0)
        self.assertEqual(report['model_calls'], 0)
        web.download.assert_not_called()

    def test_diagnostic_mode_requires_explicit_output_directory(self):
        with self.assertRaisesRegex(ValueError, '独立报告目录'):
            _collect_plan({'city': '青岛', 'media_type': 'video'}, Budget(), NoModel(),
                          Mock(), lambda _: None, discovery_only=True)

    def test_no_model_or_media_download_can_accidentally_run(self):
        with self.assertRaises(AssertionError):
            NoModel().complete('unused', 'unused')
        with patch('culture.web.requests.Session'):
            web = NoMediaWeb(Budget())
            try:
                with self.assertRaises(AssertionError):
                    web.download('https://example.org/clip.mp4', Path('unused'), 'video', '')
                with self.assertRaisesRegex(CollectionError, '不请求媒体'):
                    web.html('https://example.org/clip.mp4')
            finally:
                web.close()

    def test_irrelevant_title_examples_survive_other_diagnostic_noise(self):
        site = {'id': 'fixture', 'url': 'https://example.org/', 'hosts': ['example.org']}
        html = '<a href="javascript:void(0)">导航</a>' * 8
        html += '<a href="/school.html">小学教学会议</a>'
        diagnostics = {}
        find_links(html, site['url'], site, {'city': '青岛', 'themes': ['风光']},
                   page_kind='home', diagnostics=diagnostics)
        self.assertEqual(diagnostics['rejected_article_samples'][0]['title'], '小学教学会议')


if __name__ == '__main__':
    unittest.main()
