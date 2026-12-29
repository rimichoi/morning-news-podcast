import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from maker import feeds
from maker.config import FEEDS, KST, Feed

NOW = datetime(2026, 12, 28, 8, 0, tzinfo=KST)


def rss(items, extra=''):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>{items}{extra}</channel></rss>'''.encode()


def item(n=1, date='<pubDate>Mon, 28 Dec 2026 07:19:00 +0900</pubDate>', **tags):
    tags = {'title': f'제목 {n}', 'link': f'https://a.kr/{n}?utm_source=x', 'guid': f'https://a.kr/{n}', 'description': f'요약 {n}', **tags}
    return '<item>' + ''.join(f'<{k}><![CDATA[{v}]]></{k}>' for k, v in tags.items()) + date + '</item>'


def parse(source, xml):
    return feeds.parse(source, xml)[0]


class Parse(unittest.TestCase):
    def test_sbs_uses_full_body(self):
        promo = '<br>▶ SBS 뉴스 앱 다운로드<br>▶ 뉴스에 지식을 담다 - 스브스프리미엄 앱 다운로드<br>' + chr(0x24D2) + ' SBS &amp; SBS i  : 무단복제 및 재배포 금지'
        html = (chr(0x24D2) + ' SBS &amp; SBS i / RSS 피드는 개인 리더 이용 목적으로 허용 되어 있습니다. 피드를 이용한 게시 등의 무단 복제는 금지 되어 있습니다.'
                + promo + '▶ SBS기자들의 생생한 취재현장 뒷이야기 \'취재파일\'<p>첫 문장입니다.</p>▶ 영상 시청\n<p>둘째 &amp; 셋째.</p>▶ 이 기사의 전체 내용 확인하기' + promo)
        a, = parse('sbs', rss(item(**{'content:encoded': html})))
        self.assertEqual(a.body, '첫 문장입니다. 둘째 & 셋째.')

    def test_zdnet_body(self):
        a, = parse('zdnet', rss(item(description='짧은 요약', **{'content:encoded': '<p>긴 본문</p>'})))
        self.assertEqual(a.body, '긴 본문')

    def test_summary_is_body_when_no_full_text(self):
        a, = parse('newsis', rss(item(description='<b>요약</b>만')))
        self.assertEqual(a.body, '요약만')

    def test_published_is_normalized_to_kst(self):
        cases = {
            '<dc:date>2026-12-28T12:24:00+09:00</dc:date>': '2026-12-28T12:24:00+09:00',
            '<pubDate>Mon, 28 Dec 2026 12:19:00 +0900</pubDate>': '2026-12-28T12:19:00+09:00',
            '<pubDate>Mon, 28 Dec 2026 03:19:00 GMT</pubDate>': '2026-12-28T12:19:00+09:00',
            '<pubDate>2026-12-28 14:28:43</pubDate>': '2026-12-28T14:28:43+09:00',
        }
        for tag, want in cases.items():
            with self.subTest(tag):
                self.assertEqual(parse('khan', rss(item(date=tag)))[0].published, want)

    def test_geeknews_atom_entry(self):
        xml = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>새 도구</title>
<link rel="alternate" href="https://news.hada.io/topic?id=1&amp;utm_source=geeknews"/><id>https://news.hada.io/topic?id=1</id>
<updated>2026-12-28T12:49:47+09:00</updated><published>2026-12-28T12:49:47+09:00</published><content type="html">&lt;p&gt;설명&lt;/p&gt;</content></entry></feed>'''.encode()
        a, = parse('geeknews', xml)
        self.assertEqual((a.title, a.url, a.body), ('새 도구', 'https://news.hada.io/topic?id=1', '설명'))

    def test_etnews_uses_link_not_guid(self):
        a, = parse('etnews', rss(item(link='https://www.etnews.com/20261228000276', guid='20261228000276')))
        self.assertEqual(a.url, 'https://www.etnews.com/20261228000276')

    def test_magazine_bodies_are_cleaned(self):
        c = chr(0x24D2)
        for source, body in {
            'yozm': f'&lt;![CDATA[&lt;b&gt;&lt;p&gt;본문이다.&lt;/p&gt;&lt;p&gt;{c}요즘IT의 모든 콘텐츠는 저작권법의 보호를 받는 바, 무단 전재와 복사, 배포 등을 금합니다.&lt;/p&gt;]]&gt;',
            'tech42': '&lt;h5&gt;본문이다.&lt;/h5&gt;'}.items():
            xml = rss('<item><title>가</title><link>https://a.kr/1</link>'
                      f'<content:encoded>{body}</content:encoded></item>')
            self.assertEqual(parse(source, xml)[0].body, '본문이다.')

    def test_missing_date_is_empty(self):
        self.assertEqual(parse('yozm', rss(item(date='')))[0].published, '')

    def test_kind_and_base_come_from_feed(self):
        self.assertEqual([(a.kind, a.base) for s in ('sbs', 'newsis', 'zdnet', 'geeknews') for a in parse(s, rss(item()))],
                         [('news', True), ('news', False), ('dev', True), ('dev', False)])


class Collect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.calls = []

    def opener(self, bodies):
        def open_(url):
            self.calls.append(url)
            body = bodies.get(url, rss(''))
            if isinstance(body, Exception):
                raise body
            return body
        return open_

    def collect(self, now=NOW, bodies={}):
        return feeds.collect(now, self.opener(bodies), self.state, pause=0)

    def test_same_article_twice_is_stored_once(self):
        url = FEEDS[0].url
        self.collect(NOW, {url: rss(item(1))})
        self.collect(NOW + timedelta(hours=1), {url: rss(item(1) + item(2))})
        got = feeds.since(NOW - timedelta(days=1), self.state)
        self.assertEqual([(a.title, a.collected) for a in got],
                         [('제목 1', NOW.isoformat()), ('제목 2', (NOW + timedelta(hours=1)).isoformat())])

    def test_same_article_in_two_feeds_is_stored_once(self):
        self.collect(NOW, {FEEDS[0].url: rss(item(1)), FEEDS[1].url: rss(item(1))})
        self.assertEqual(len(feeds.since(NOW - timedelta(days=1), self.state)), 1)

    def test_one_feed_failing_keeps_others(self):
        zdnet = next(f.url for f in FEEDS if f.source == 'zdnet')
        got = self.collect(NOW, {zdnet: OSError('HTTP Error 500'), FEEDS[0].url: rss(item(1))})
        self.assertEqual(got[zdnet], 'error: HTTP Error 500')
        self.assertEqual(got[FEEDS[0].url], '1')
        self.assertEqual(len(feeds.since(NOW - timedelta(days=1), self.state)), 1)

    def test_broken_item_is_skipped(self):
        for bad in ('<item><title>주소 없음</title></item>', '<item><link>https://a.kr/9</link></item>', item(9, '<pubDate>어제쯤</pubDate>')):
            with self.subTest(bad), tempfile.TemporaryDirectory() as tmp:
                got = feeds.collect(NOW, self.opener({FEEDS[0].url: rss(item(1) + bad + item(2))}), Path(tmp), 0)
                self.assertEqual(got[FEEDS[0].url], '2 (깨진 항목 1)')

    def test_all_items_broken_is_an_error(self):
        got = self.collect(NOW, {FEEDS[0].url: rss('<item><title>주소 없음</title></item>')})
        self.assertTrue(got[FEEDS[0].url].startswith('error: '))

    def test_unreachable_feed_is_asked_again_soon(self):
        down, blocked = FEEDS[0].url, FEEDS[1].url
        self.collect(NOW, {down: urllib.error.URLError('no network'), blocked: urllib.error.HTTPError(blocked, 500, 'x', {}, None)})
        self.calls.clear()
        self.collect(NOW + timedelta(minutes=1))
        self.assertEqual(self.calls, [down])

    def test_crash_while_saving_keeps_old_articles(self):
        self.collect(NOW, {FEEDS[0].url: rss(item(1))})
        with mock.patch.object(Path, 'replace', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.collect(NOW + timedelta(hours=1), {FEEDS[0].url: rss(item(2))})
        self.assertEqual([a.title for a in feeds._read(self.state)], ['제목 1'])
        self.assertEqual(json.loads((self.state / 'fetched.json').read_text())[FEEDS[0].url], NOW.isoformat())

    def test_broken_xml_is_an_error_not_a_crash(self):
        got = self.collect(NOW, {FEEDS[0].url: b'<html>block'})
        self.assertTrue(got[FEEDS[0].url].startswith('error: '))

    def test_feed_is_not_requested_again_within_the_hour(self):
        self.collect(NOW)
        self.calls.clear()
        self.collect(NOW + timedelta(minutes=30))
        self.assertEqual(self.calls, [])
        # 매시 예약이 몇 초 일찍 시작해도 그 시간을 건너뛰지 않는다
        self.collect(NOW + timedelta(minutes=59, seconds=50))
        self.assertEqual(len(self.calls), len(FEEDS))

    def test_since_uses_collected_time(self):
        self.collect(NOW, {FEEDS[0].url: rss(item(1))})
        late = NOW + timedelta(hours=1)
        self.collect(late, {FEEDS[0].url: rss(item(2))})
        # 07:19 에 발행됐지만 08:00 뒤에 처음 보인 기사는 다음 방송 몫이다
        self.assertEqual([a.title for a in feeds.since(NOW + timedelta(minutes=5), self.state)], ['제목 2'])

    def test_since_skips_items_published_long_before(self):
        # 처음 모을 때 피드에 남아 있던 나흘 전 기사
        old = item(1, date='<pubDate>Thu, 24 Dec 2026 15:06:00 +0900</pubDate>')
        self.collect(NOW, {FEEDS[0].url: rss(old + item(2))})
        self.assertEqual([a.title for a in feeds.since(NOW - timedelta(days=1), self.state)], ['제목 2'])

    def test_undated_article_is_dated_when_first_seen(self):
        yozm = next(f.url for f in FEEDS if f.source == 'yozm')
        self.collect(NOW, {yozm: rss(item(1, date=''))})
        self.assertEqual([a.published for a in feeds.since(NOW - timedelta(days=1), self.state)], [NOW.isoformat()])

    def test_magazine_articles_stay_for_a_week(self):
        tech42 = next(f.url for f in FEEDS if f.source == 'tech42')
        dated = lambda n, days: item(n, f'<pubDate>{NOW - timedelta(days=days):%Y-%m-%d %H:%M:%S}</pubDate>')
        self.collect(NOW, {tech42: rss(dated(1, 5) + dated(2, 8)), FEEDS[0].url: rss(dated(3, 5))})
        self.assertEqual([a.title for a in feeds.candidates(NOW + timedelta(hours=1), NOW + timedelta(hours=2), self.state)], ['제목 1'])

    def test_prune_keeps_articles_after_cutoff(self):
        for d in reversed(range(12)):
            self.collect(NOW - timedelta(days=d), {FEEDS[0].url: rss(item(d, date=f'<pubDate>{NOW - timedelta(days=d, hours=1):%Y-%m-%d %H:%M:%S}</pubDate>'))})
        cutoff = NOW - timedelta(days=9)
        feeds.prune(cutoff, NOW, self.state)
        self.assertEqual(len(feeds.since(cutoff, self.state)), 9)

    def test_prune_keeps_a_week_so_old_items_are_not_new_again(self):
        for d in reversed(range(9)):
            self.collect(NOW - timedelta(days=d), {FEEDS[0].url: rss(item(d, date=f'<pubDate>{NOW - timedelta(days=d, hours=1):%Y-%m-%d %H:%M:%S}</pubDate>'))})
        feeds.prune(NOW, NOW, self.state)
        self.assertEqual(len(list((self.state / 'articles').iterdir())), 8)


class Config(unittest.TestCase):
    def test_only_agreed_sources(self):
        self.assertEqual({f.source for f in FEEDS}, {'sbs', 'newsis', 'khan', 'donga', 'zdnet', 'yozm', 'tech42', 'geeknews', 'etnews', 'aitimes'})
        self.assertIsInstance(FEEDS[0], Feed)


if __name__ == '__main__':
    unittest.main()
