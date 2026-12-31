import fcntl
import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from subprocess import TimeoutExpired
from unittest import mock

from maker import editor, feeds, make, vault
from maker.config import FEEDS, KST
from maker.files import load
from maker.tests.test_feeds import item, rss

TUESDAY = datetime(2026, 12, 29, 8, 0, tzinfo=KST)
SENTENCE = '버스를 타는 값이 봄부터 이백 원 오릅니다. ' * 14
SBS, ZDNET, NEWSIS = (next(f.url for f in FEEDS if f.source == s) for s in ('sbs', 'zdnet', 'newsis'))


def feed(name, count, at=TUESDAY):
    date = f'<pubDate>{at - timedelta(hours=1):%Y-%m-%d %H:%M:%S}</pubDate>'
    return rss(''.join(item(n, date, title=f'{name} 기사 {n}', link=f'https://{name}.kr/{n}', guid=f'https://{name}.kr/{n}') for n in range(1, count + 1)))


class Fake(unittest.TestCase):
    """Claude, 음성, 네트워크만 가짜다. 저장소는 진짜 git 이다."""

    matched, solo, dev = 14, 3, 11

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state, self.remote = self.root / 'state', self.root / 'remote.git'
        self.state.mkdir()
        subprocess.run(['git', 'init', '-q', '--bare', str(self.remote)], check=True)
        self.feeds = {SBS: feed('sbs', self.matched + self.solo), NEWSIS: feed('newsis', 1), ZDNET: feed('zdnet', self.dev)}
        self.sent, self.said, self.slept = [], [], []
        self.alert_ok, self.seconds = True, 40.0
        self.wrong, self.no_script, self.unheard = {}, set(), set()
        self.ask_error = None

    def ask(self, prompt, schema):
        if self.ask_error:
            raise self.ask_error
        if schema is editor.PICKS:
            dev = '개발·AI' in prompt.split('\n')[0]
            lines = [l for l in prompt.split('<후보>')[1].split('</후보>')[0].split('\n') if l.startswith('A')]
            rows = [(l.split(' | ')[0], int(l.rsplit(' ', 1)[1])) for l in lines]
            return {'picks': [{'id': i, 'matched': ['B1'] if not dev and n <= self.matched else [], 'area': '사회', 'reason': ''} for i, n in rows]}
        title, evidence = prompt.split('<기준 기사')[1].split('\n')[1:3]
        evidence = f'{title} {evidence}'
        if schema is editor.SCRIPT:
            speech = '짧다' if title in self.no_script else f'{SENTENCE.strip()}'
            return {'title': f'{title} 요약', 'display': SENTENCE.strip(), 'speech': speech}
        self.wrong[title] = self.wrong.get(title, 0) - 1
        bad = self.wrong[title] >= 0
        return {'sentences': [{'sentence': SENTENCE, 'evidence': evidence, 'ok': not bad, 'problem': '숫자가 다름' if bad else ''}], 'mismatches': []}

    def say(self, text, path):
        name = path.stem.removeprefix('part-')
        self.said.append(name)
        path.touch()
        return ('엉뚱한 말' if name in self.unheard else SENTENCE), self.seconds

    def join(self, clips, out, speed):
        out.write_bytes(b'mp3' + str(len(clips)).encode())
        at, starts = 0, []
        for c in clips:
            starts.append(round(at, 2))
            at += c.seconds / speed + 0.8
        return at - 0.8, starts

    def read(self, sha, name):
        return subprocess.run(['git', '-C', str(self.remote), 'show', f'{sha}:{name}'], capture_output=True, check=True).stdout

    def opener(self, url):
        body = self.feeds.get(url, rss(''))
        if isinstance(body, Exception):
            raise body
        return body

    def send(self, text):
        self.sent.append(text)
        return self.alert_ok

    def deps(self, **over):
        return make.Deps(**{**dict(state=self.state, remote=str(self.remote), passphrase=lambda: 'pass', opener=self.opener, ask=self.ask,
                                   say=self.say, join=self.join, read=self.read, send=self.send, sleep=self.slept.append, pause=0), **over})

    def run_make(self, now=TUESDAY, **over):
        return make.run(now, self.deps(**over))

    def index(self):
        return json.loads(vault.unseal(self.read('refs/heads/episodes', 'index.enc'), 'pass'))['episodes']

    def next_day(self, count=17):
        self.feeds = {SBS: feed('next', count, TUESDAY + timedelta(days=1)), NEWSIS: feed('next-newsis', 1, TUESDAY + timedelta(days=1))}

    def id_of(self, name, n):
        return next(a.id for a in feeds._read(self.state) if a.title == f'{name} 기사 {n}')


class Make(Fake):
    def test_weekday_makes_and_publishes(self):
        self.assertEqual(self.run_make(), 0)
        episode, = self.index()
        self.assertEqual(episode['id'], '2026-12-29')
        self.assertEqual([i['kind'] for i in episode['items']], ['news'] * 8 + ['dev'] * 6)
        # 비교 일치가 넉넉하면 단독 기사는 쓰지 않는다
        self.assertEqual({i['solo'] for i in episode['items']}, {False})
        self.assertEqual({k: episode['items'][1][k] for k in ('title', 'source', 'url', 'start')},
                         {'title': 'sbs 기사 2 요약', 'source': 'SBS', 'url': 'https://sbs.kr/2', 'start': 40.8})
        self.assertEqual(self.sent, [])

    def test_weekend_and_holiday_do_nothing(self):
        for day in (datetime(2027, 1, 1, 8, tzinfo=KST), datetime(2027, 1, 2, 8, tzinfo=KST)):
            self.assertEqual(self.run_make(day), 0)
        self.assertEqual((self.said, self.sent), ([], []))

    def test_second_run_same_day_does_nothing(self):
        self.run_make()
        tip = subprocess.run(['git', '-C', str(self.remote), 'rev-parse', 'episodes'], capture_output=True).stdout
        self.said.clear()
        self.assertEqual(self.run_make(TUESDAY + timedelta(hours=1)), 0)
        self.assertEqual(self.said, [])
        self.assertEqual(subprocess.run(['git', '-C', str(self.remote), 'rev-parse', 'episodes'], capture_output=True).stdout, tip)

    def test_late_start_publishes_and_says_late(self):
        self.assertEqual(self.run_make(TUESDAY.replace(hour=9, minute=20)), 0)
        self.assertEqual(len(self.index()), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('늦', self.sent[0])

    def test_resume_after_crash_reuses_clips(self):
        def broken(*args):
            raise RuntimeError('이어 붙이다 멈춤')
        self.assertEqual(self.run_make(join=broken), 1)
        self.assertEqual(len(self.said), 14)
        self.said.clear()
        self.ask_error = AssertionError('다시 부르면 안 된다')
        self.assertEqual(self.run_make(TUESDAY + timedelta(minutes=30)), 0)
        self.assertEqual(self.said, [])

    def test_crash_after_push_is_checked_on_rerun(self):
        def offline(sha, name):
            raise OSError('network')
        self.assertEqual(self.run_make(read=offline), 1)
        self.said.clear()
        self.assertEqual(self.run_make(TUESDAY + timedelta(minutes=30)), 0)
        self.assertEqual(self.said, [])
        self.assertEqual(len(self.index()), 1)
        # 확인만 마친 날도 다음 방송의 기준 시각이 된다
        self.assertEqual(make.last_read(self.state, TUESDAY + timedelta(days=1)), TUESDAY)

    def test_upload_checked_next_day_is_remembered(self):
        def offline(sha, name):
            raise OSError('network')
        monday, wednesday = TUESDAY - timedelta(days=1), TUESDAY + timedelta(days=1)
        for name, day, over in (('mon', monday, {}), ('tue', TUESDAY, {'read': offline}), ('wed', wednesday, {})):
            self.feeds = {SBS: feed(name, 17, day), NEWSIS: feed(f'{name}-newsis', 1, day)}
            self.assertEqual(self.run_make(day, **over), int(bool(over)))
        self.assertEqual({i['title'][:3] for i in self.index()[0]['items']}, {'wed'})
        self.assertEqual([m['read_at'][:10] for m in load(self.state / 'made.json', [])], ['2026-12-28', '2026-12-29', '2026-12-30'])

    def test_waking_up_without_network_reads_news_again(self):
        def down(url):
            raise urllib.error.URLError('no network')
        make.hourly(TUESDAY, self.deps(opener=down))
        self.assertEqual(self.run_make(TUESDAY + timedelta(minutes=1)), 0)

    def test_one_hung_or_failed_script_is_skipped(self):
        for error in (TimeoutExpired('claude', 300), RuntimeError('overloaded')):
            with self.subTest(error):
                self.setUp()

                def ask(prompt, schema):
                    if schema is editor.SCRIPT and '\nsbs 기사 3\n' in prompt:
                        raise error
                    return self.ask(prompt, schema)
                self.assertEqual(self.run_make(ask=ask), 0)
                self.assertNotIn('sbs 기사 3 요약', [i['title'] for i in self.index()[0]['items']])

    def test_one_hung_voice_is_skipped_but_not_two(self):
        for hung, code in ((1, 0), (2, 1)):
            with self.subTest(hung):
                self.setUp()
                left = [1] * hung

                def say(text, path):
                    if left:
                        left.pop()
                        raise TimeoutError('음성 합성이 300초 안에 끝나지 않음')
                    return self.say(text, path)
                self.assertEqual(self.run_make(say=say), code)

    def test_failed_reread_keeps_the_clip_in_use(self):
        self.seconds = 30.0

        def say(text, path):
            path.write_text('good')
            return self.say(text, path)
        self.assertEqual(self.run_make(say=say, join=lambda *a: 1 / 0), 1)

        def wrong(text, path):
            path.write_text('BAD')
            return '엉뚱한 말', 30.0
        used = []

        def join(clips, out, speed):
            used.extend(c.path.read_text() for c in clips)
            return self.join(clips, out, speed)
        self.assertEqual(self.run_make(TUESDAY + timedelta(minutes=30), say=wrong, join=join), 0)
        self.assertEqual(set(used), {'good'})

    def test_git_timeout_is_retried(self):
        real, calls = make.Site.check_remote, []

        def dates(site):
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutExpired('git', 300)
            return real(site)
        with mock.patch.object(make.Site, 'check_remote', dates):
            self.assertEqual(self.run_make(), 0)
        self.assertEqual(self.slept, [30])

    def test_old_articles_are_pruned_after_publishing(self):
        old = self.state / 'articles/2026-12-01.jsonl'
        old.parent.mkdir()
        old.write_text('')
        self.run_make()
        self.assertFalse(old.exists())

    def test_broken_upload_alerts(self):
        self.assertEqual(self.run_make(read=lambda sha, name: b'MB1' + b'0' * 50), 1)
        self.assertEqual(len(self.sent), 1)

    def test_wrong_script_is_fixed_then_dropped(self):
        self.wrong = {'sbs 기사 1': 1, 'sbs 기사 2': 2}
        self.run_make()
        titles = [i['title'] for i in self.index()[0]['items']]
        self.assertIn('sbs 기사 1 요약', titles)
        self.assertNotIn('sbs 기사 2 요약', titles)
        self.assertIn('sbs 기사 9 요약', titles)

    def test_write_or_speak_none_uses_next_pick(self):
        feeds.collect(TUESDAY - timedelta(minutes=10), self.opener, self.state, 0)
        self.no_script, self.unheard = {'sbs 기사 1'}, {self.id_of('sbs', 2)}
        self.assertEqual(self.run_make(), 0)
        self.assertEqual([i['title'] for i in self.index()[0]['items'][:8]], [f'sbs 기사 {n} 요약' for n in range(3, 11)])

    def test_feed_failure_still_publishes(self):
        feeds.collect(TUESDAY - timedelta(hours=2), self.opener, self.state, 0)
        self.feeds[ZDNET] = OSError('HTTP Error 500')
        self.assertEqual(self.run_make(), 0)
        self.assertEqual(sum(i['kind'] == 'dev' for i in self.index()[0]['items']), 6)

    def test_length_out_of_range_publishes_and_alerts(self):
        self.seconds = 30.0
        self.assertEqual(self.run_make(), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('길이', self.sent[0])
        result = json.loads((self.state / 'runs/2026-12-29/result.json').read_text(encoding='utf-8'))
        self.assertFalse(result['length_ok'])

    def test_network_back_within_five_minutes(self):
        away = self.remote.rename(self.root / 'away')

        def sleep(seconds):
            self.slept.append(seconds)
            if sum(self.slept) >= 180 and away.exists():
                away.rename(self.remote)
        self.assertEqual(self.run_make(sleep=sleep), 0)
        self.assertEqual(self.sent, [])

    def test_network_down_retries_five_minutes_then_keeps_alert(self):
        self.remote.rename(self.root / 'away')
        self.alert_ok = False
        self.assertEqual(self.run_make(), 1)
        self.assertEqual(sum(self.slept), 300)
        self.assertEqual(self.said, [])
        self.alert_ok = True
        make.hourly(TUESDAY + timedelta(minutes=50), self.deps())
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[0], self.sent[1])

    def test_failure_alerts_once_and_keeps_last_episode(self):
        self.run_make()
        self.next_day(3)
        for minutes in (0, 10):
            self.assertEqual(self.run_make(TUESDAY + timedelta(days=1, minutes=minutes)), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([e['id'] for e in self.index()], ['2026-12-29'])

    def test_claude_login_expired_alert_says_login(self):
        self.ask_error = editor.LoginExpired('Failed to authenticate')
        self.assertEqual(self.run_make(), 1)
        self.assertIn('Claude 로그인', self.sent[0])

    def test_hung_call_alerts(self):
        for error in (TimeoutExpired('claude', 300), TimeoutError('음성 합성이 300초 안에 끝나지 않음')):
            with self.subTest(error):
                self.ask_error = error
                self.assertEqual(self.run_make(), 1)

    def test_yesterday_articles_are_not_offered_again(self):
        self.run_make()
        asked = []
        self.next_day()

        def ask(prompt, schema):
            if schema is editor.PICKS:
                asked.append(prompt)
            return self.ask(prompt, schema)
        self.run_make(TUESDAY + timedelta(days=1), ask=ask)
        self.assertNotIn('sbs 기사 11', asked[0].split('<지난 방송>')[0])
        self.assertIn('sbs 기사 1\n', asked[0].split('<지난 방송>')[1])

    def test_old_audio_is_removed_but_records_stay(self):
        self.run_make()
        self.next_day()
        old = self.state / 'runs/2026-12-29'
        (old / 'x.wav').write_bytes(b'')
        self.assertEqual(self.run_make(TUESDAY + timedelta(days=1)), 0)
        self.assertEqual([p for p in old.rglob('*') if p.suffix in ('.wav', '.mp3')], [])
        self.assertTrue(any((old / 'verify').iterdir()))


class FewMatched(Fake):
    matched, solo = 6, 5

    def test_solo_fills_shortage_after_matched(self):
        self.assertEqual(self.run_make(), 0)
        self.assertEqual([i['solo'] for i in self.index()[0]['items'][:8]], [False] * 6 + [True] * 2)


class FewDev(Fake):
    dev = 2

    def test_news_fills_missing_dev(self):
        self.assertEqual(self.run_make(), 0)
        items = self.index()[0]['items']
        self.assertEqual([i['kind'] for i in items], ['news'] * 12 + ['dev'] * 2)
        self.assertEqual([i['title'] for i in items[:12]], [f'sbs 기사 {n} 요약' for n in range(1, 13)])


class SevenNews(Fake):
    matched, solo = 5, 2

    def test_exactly_seven_goes_out(self):
        self.assertEqual(self.run_make(), 0)
        self.assertEqual(sum(i['kind'] == 'news' for i in self.index()[0]['items']), 7)


class TooFew(Fake):
    matched, solo = 4, 2

    def test_news_shortage_stops_and_alerts(self):
        self.assertEqual(self.run_make(), 1)
        self.assertEqual(subprocess.run(['git', '-C', str(self.remote), 'branch'], capture_output=True).stdout, b'')
        self.assertIn('6개', self.sent[0])

    def test_rerun_after_shortage_reads_new_articles(self):
        self.assertEqual(self.run_make(), 1)
        later = TUESDAY + timedelta(hours=1)
        self.feeds = {SBS: feed('later', 7, later), NEWSIS: feed('later-newsis', 1, later)}
        self.assertEqual(self.run_make(later), 0)


class Hourly(Fake):
    at = TUESDAY.replace(minute=50)

    def test_missing_at_0850_alerts_once(self):
        make.hourly(self.at, self.deps())
        make.hourly(self.at + timedelta(hours=1), self.deps())
        self.assertEqual(len(self.sent), 1)
        self.assertIn('만들지 못', self.sent[0])

    def test_starting_seconds_early_still_checks_once(self):
        for wait in (timedelta(), timedelta(hours=1)):
            make.hourly(self.at - timedelta(seconds=5) + wait, self.deps())
            self.assertEqual(len(self.sent), 1)

    def test_broken_state_does_not_stop_the_check(self):
        (self.state / 'fetched.json').write_text('{"잘')
        make.hourly(self.at, self.deps())
        self.assertEqual(len(self.sent), 1)

    def test_alert_written_while_resending_is_kept(self):
        self.alert_ok = False
        make.notify(self.deps(), 'old', '옛 알림')
        threads = []

        def send(text):
            threads.append(threading.Thread(target=make.notify, args=(self.deps(), 'new', '새 알림')))
            threads[0].start()
            threads[0].join(0.5)
            return True
        make._send_unsent(self.deps(send=send))
        threads[0].join()
        self.assertEqual(json.loads((self.state / 'alerts.json').read_text(encoding='utf-8')), {'keys': ['old', 'new'], 'unsent': ['새 알림']})

    def test_still_making_is_told_apart(self):
        with open(self.state / 'make.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            make.hourly(self.at, self.deps())
        self.assertIn('아직 만드는 중', self.sent[0])

    def test_quiet_when_published_holiday_or_other_hours(self):
        self.run_make()
        make.hourly(self.at, self.deps())
        for when in (datetime(2027, 1, 1, 8, 50, tzinfo=KST), TUESDAY.replace(day=30, hour=7, minute=50), TUESDAY.replace(day=30, hour=9, minute=50)):
            make.hourly(when, self.deps())
        self.assertEqual(self.sent, [])

    def test_already_told_failure_is_not_repeated(self):
        self.ask_error = RuntimeError('overloaded')
        self.run_make()
        make.hourly(self.at, self.deps())
        self.assertEqual(len(self.sent), 1)

    def test_collects_articles(self):
        make.hourly(TUESDAY.replace(hour=14, minute=50), self.deps())
        self.assertEqual(sum(1 for _ in feeds._read(self.state)), 29)


class Send(unittest.TestCase):
    def test_only_sent_counts(self):
        for word, ok in (('sent', True), ('no_point_chat', False), ('send_failed', False)):
            self.assertEqual(make.send_with(['echo', 'fail_alert', 'morning-brief', word])(''), ok)

    def test_text_is_last_argument(self):
        self.assertTrue(make.send_with(['python3', '-c', 'import sys; print("fail_alert morning-brief", "sent" if sys.argv[1:] == ["가 나"] else "x")'])('가 나'))


if __name__ == '__main__':
    unittest.main()
