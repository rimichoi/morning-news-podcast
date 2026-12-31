"""평일 방송 하나를 만들어 올린다.

python -m maker.make          오늘 방송을 만든다
python -m maker.make hourly   기사를 모으고, 08:50 에 오늘 방송이 있는지 본다
"""
import fcntl
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

import truststore

from maker import editor, feeds, voice
from maker.config import DEV, KST, NEWS, SOURCE_NAMES, STATE
from maker.files import load, save
from maker.publish import GitError, Site, load_episodes

# 시사가 이보다 적으면 올리지 않는다
NEWS_MIN = 7
DUE = '08:50'
NETWORK_WAIT, NETWORK_STEP = 300, 30
PAST_DAYS = 5
HOLIDAYS = {line.split()[0] for line in (Path(__file__).parent / 'holidays.txt').read_text(encoding='utf-8').splitlines() if line}


class Stop(Exception):
    pass


@dataclass
class Deps:
    state: Path
    remote: str
    passphrase: Callable
    opener: Callable
    ask: Callable
    say: Callable
    join: Callable
    read: Callable
    send: Callable
    sleep: Callable
    pause: float


@contextmanager
def _lock(path, wait):
    """잠갔으면 True. 기다리지 않을 때 다른 프로세스가 쥐고 있으면 False"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w') as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def _workday(now):
    return now.weekday() < 5 and f'{now:%Y-%m-%d}' not in HOLIDAYS


@contextmanager
def _alerts(d):
    # 방송 제작과 시간별 수집이 동시에 고치면 한쪽 알림이 사라진다
    with _lock(d.state / 'alerts.lock', wait=True):
        path = d.state / 'alerts.json'
        alerts = load(path, {'keys': [], 'unsent': []})
        yield alerts
        save(path, alerts)


def notify(d, key, text):
    """같은 key 는 한 번만 알린다. 보내지 못한 알림은 다음 시간별 수집 때 다시 보낸다."""
    with _alerts(d) as alerts:
        if key in alerts['keys']:
            return
        alerts['keys'] = [*alerts['keys'][-50:], key]
        if not d.send(text):
            alerts['unsent'].append(text)


def _send_unsent(d):
    with _alerts(d) as alerts:
        alerts['unsent'] = [text for text in alerts['unsent'] if not d.send(text)]


def send_with(command):
    def send(text):
        try:
            done = subprocess.run([*command, text], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return False
        # 알림 스크립트는 보내지 못해도 종료 코드가 0 이다
        return bool(re.search(r'^fail_alert morning-brief sent$', done.stdout.strip(), re.M))
    return send


def last_read(state, now):
    made = load(state / 'made.json', [])
    return datetime.fromisoformat(made[-1]['read_at']) if made else now - timedelta(days=1)


def _collect(d, now):
    with _lock(d.state / 'collect.lock', wait=True):
        results = feeds.collect(now, d.opener, d.state, d.pause)
    for url, result in results.items():
        print(f'수집 {result} {url}')


def _wait_network(d, site):
    waited = 0
    while True:
        try:
            return site.check_remote()
        except (GitError, subprocess.TimeoutExpired):
            if waited >= NETWORK_WAIT:
                raise Stop('네트워크가 5분 동안 연결되지 않음')
            d.sleep(NETWORK_STEP)
            waited += NETWORK_STEP


def _pick(d, now, folder):
    saved = load(folder / 'picks.json', None)
    if not saved:
        _collect(d, now)
        past = [title for day in load(d.state / 'made.json', [])[-PAST_DAYS:] for title in day['titles']]
        picks = editor.rank(feeds.candidates(last_read(d.state, now), now, d.state), past, d.ask)
        saved = {'read_at': now.isoformat(), 'picks': [asdict(p) for p in picks]}
        save(folder / 'picks.json', saved)
    return saved['read_at'], [
        editor.Pick(feeds.Article(**p['article']), [feeds.Article(**a) for a in p['matched']], p['solo'], p['reason']) for p in saved['picks']]


def _script(d, folder, pick, feedback=()):
    record = folder / 'verify' / f'{pick.article.id}.json'
    record.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            script = editor.write(pick, d.ask, feedback)
            feedback = script and editor.verify(pick, script, d.ask, record)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            # 기사 하나의 호출 오류로 방송 전체를 버리지 않는다
            print(f'대본 오류 {pick.article.title}: {error}')
            return None
        if script is None or not feedback:
            return script
        print(f'원문과 다름 {pick.article.title}: {feedback}')
    return None


class _Maker:
    def __init__(self, d, folder):
        self.d, self.folder, self.done, self.hung = d, folder, {}, False

    def _saved(self, pick):
        return self.folder / 'clips' / f'{pick.article.id}.json'

    def _speak(self, pick, script, name):
        try:
            clip = voice.speak(pick.article.id, script, self.d.say, self.folder / 'clips' / f'{name}.wav')
        except TimeoutError as error:
            # 음성 엔진이 고장 났을 때 기사마다 10분씩 기다리지 않는다
            if self.hung:
                raise
            self.hung = True
            print(f'음성 오류 {pick.article.title}: {error}')
            return None
        if clip:
            save(self._saved(pick), {'script': asdict(script), 'file': clip.path.name, 'seconds': clip.seconds})
            self.done[clip.id] = (pick, script)
        return clip

    def gather(self, queue, want):
        clips = []
        while queue and len(clips) < want:
            batch = queue[:want - len(clips)]
            # 남은 후보는 개발·AI 가 모자랄 때 이어서 쓴다
            del queue[:len(batch)]
            saved = {p.article.id: load(self._saved(p), None) for p in batch}
            with ThreadPoolExecutor(4) as pool:
                scripts = list(pool.map(lambda p: None if saved[p.article.id] else _script(self.d, self.folder, p), batch))
            for pick, script in zip(batch, scripts):
                if old := saved[pick.article.id]:
                    self.done[pick.article.id] = (pick, editor.Script(**old['script']))
                    clips.append(voice.Clip(pick.article.id, self.folder / 'clips' / old['file'], old['seconds']))
                elif script and (clip := self._speak(pick, script, pick.article.id)):
                    clips.append(clip)
                else:
                    print(f'뺀 기사 {pick.article.title}')
        return clips

    def rewrite(self, clip, way):
        pick, _ = self.done[clip.id]
        low, high = editor.SPEECH_LENGTH
        wish = f'{high - 20}자에 가깝게 늘려라' if way == 'longer' else f'{low + 20}자에 가깝게 줄여라'
        script = _script(self.d, self.folder, pick, [f'방송 길이를 맞춰야 한다. speech 를 {wish}'])
        return script and self._speak(pick, script, f'{clip.id}-2')


def _finish(d, read_at, titles):
    made = load(d.state / 'made.json', [])
    if not made or made[-1]['read_at'] != read_at:
        save(d.state / 'made.json', [*made[-PAST_DAYS:], {'read_at': read_at, 'titles': titles}])


def _make(now, d, site):
    today = f'{now:%Y-%m-%d}'
    folder = d.state / 'runs' / today
    _wait_network(d, site)
    site.finish_pending()
    # 올린 뒤 기록하기 전에 멈춘 방송은 다음 날에야 확인되기도 한다
    if (last := site.episodes()[:1]) and (ready := load(d.state / 'runs' / last[0]['id'] / 'ready.json', None)):
        _finish(d, ready['read_at'], ready['titles'])
    if any(e['id'] == today for e in site.episodes()):
        return
    (folder / 'clips').mkdir(parents=True, exist_ok=True)
    read_at, picks = _pick(d, now, folder)
    maker = _Maker(d, folder)
    more_news = [p for p in picks if p.article.kind == 'news']
    news = maker.gather(more_news, NEWS)
    if len(news) < NEWS_MIN:
        # 다시 실행할 때 그 사이 나온 기사까지 새로 고른다
        (folder / 'picks.json').unlink()
        raise Stop(f'쓸 수 있는 시사 기사가 {len(news)}개뿐임')
    dev = maker.gather([p for p in picks if p.article.kind == 'dev'], DEV)
    news += maker.gather(more_news, voice.FULL - len(news) - len(dev))
    clips, speed = voice.fit(news + dev, maker.rewrite)
    audio = folder / 'episode.mp3'
    duration, starts = d.join(clips, audio, speed)
    chosen = [maker.done[c.id] for c in clips]
    episode = {'id': today, 'duration': round(duration, 1), 'items': [
        {'title': script.title, 'source': SOURCE_NAMES[pick.article.source], 'url': pick.article.url, 'start': start,
         'kind': pick.article.kind, 'solo': pick.solo} for (pick, script), start in zip(chosen, starts)]}
    titles = [pick.article.title for pick, _ in chosen]
    save(folder / 'ready.json', {'read_at': read_at, 'titles': titles})
    site.publish(episode, audio.read_bytes())
    _finish(d, read_at, titles)
    low, high = voice.LENGTH
    length_ok = len(clips) < voice.FULL or low <= duration <= high
    save(folder / 'result.json', {'started': now.isoformat(), 'published': datetime.now(KST).isoformat(), 'items': len(clips),
                                   'duration': duration, 'speed': speed, 'length_ok': length_ok})
    if not length_ok:
        notify(d, f'{today} length', f'오늘 출근길 방송은 올렸지만 길이가 {duration / 60:.1f}분입니다.')
    if f'{now:%H:%M}' > DUE:
        notify(d, f'{today} late', f'오늘 출근길 방송을 늦게 올렸습니다. {now:%H:%M} 에 시작했습니다.')
    feeds.prune(datetime.fromisoformat(read_at), now, d.state)
    for path in (d.state / 'runs').rglob('*'):
        if path.suffix in ('.wav', '.mp3') and folder not in path.parents:
            path.unlink()


def run(now, d):
    if not _workday(now):
        return 0
    with _lock(d.state / 'make.lock', wait=False) as mine:
        if not mine:
            return 0
        try:
            _make(now, d, Site(d.state, d.remote, d.passphrase(), d.read))
            return 0
        except editor.LoginExpired:
            reason = 'Claude 로그인이 만료됐습니다. 다시 로그인해 주세요.'
        except Exception as error:
            traceback.print_exc()
            reason = str(error)[:200] or type(error).__name__
        notify(d, f'{now:%Y-%m-%d} fail', f'오늘 출근길 방송을 만들지 못했습니다. {reason}')
        return 1


def hourly(now, d):
    try:
        _collect(d, now)
    except Exception:
        # 수집이 깨져도 08:50 확인은 한다
        traceback.print_exc()
    _send_unsent(d)
    today = f'{now:%Y-%m-%d}'
    # 예약이 몇 초 일찍 시작하기도 한다
    if not _workday(now) or not DUE <= f'{now + timedelta(minutes=1):%H:%M}' < '09:50':
        return 0
    if any(e['id'] == today for e in load_episodes(d.state)):
        return 0
    with _lock(d.state / 'make.lock', wait=False) as idle:
        pass
    if idle:
        notify(d, f'{today} fail', '오늘 출근길 방송을 만들지 못했습니다. 08:50 까지 올라온 방송이 없습니다.')
    else:
        notify(d, f'{today} making', '오늘 출근길 방송을 아직 만드는 중입니다.')
    return 0


def _read_from(remote):
    owner_repo = re.search(r'github\.com[/:](.+?)(?:\.git)?$', remote).group(1)

    def read(sha, name):
        for left in range(5, -1, -1):
            try:
                with urllib.request.urlopen(f'https://raw.githubusercontent.com/{owner_repo}/{sha}/{name}', timeout=60) as response:
                    return response.read()
            except OSError:
                # 방금 올린 커밋이 몇 초 동안 404 일 수 있다
                if not left:
                    raise
                time.sleep(10)
    return read


def _keychain():
    return subprocess.run(['security', 'find-generic-password', '-s', 'morning-brief', '-w'], capture_output=True, text=True, check=True, timeout=30).stdout.strip()


def main(argv):
    # 회사망이 바꿔 끼운 인증서는 macOS 신뢰 목록에만 있다
    truststore.inject_into_ssl()
    config = load(STATE / 'config.json', {})
    os.environ['CLAUDE_CONFIG_DIR'] = config['claude_config_dir']
    remote = subprocess.run(['git', '-C', str(Path(__file__).parent), 'remote', 'get-url', 'origin'], capture_output=True, text=True, check=True).stdout.strip()
    engine = voice.Engine()
    d = Deps(state=STATE, remote=remote, passphrase=_keychain, opener=feeds.fetch, ask=editor.ask, say=engine.say, join=voice.join,
             read=_read_from(remote), send=send_with(config['alert_command']), sleep=time.sleep, pause=2)
    now = datetime.now(KST)
    print(f'--- {now:%Y-%m-%d %H:%M:%S} {argv}', flush=True)
    try:
        return hourly(now, d) if argv == ['hourly'] else run(now, d)
    finally:
        engine.close()
        print(f'--- 끝 {datetime.now(KST):%H:%M:%S}', flush=True)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
