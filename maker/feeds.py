import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

from maker.config import FEEDS, KST
from maker.files import load, save, write

# 매시 예약이 몇 초 일찍 시작해도 건너뛰지 않게 한 시간보다 조금 짧다
INTERVAL = timedelta(minutes=55)
NOTICES = re.compile(
    r'^.{0,2}SBS & SBS i / RSS 피드는.*?금지 되어 있습니다\.'
    r'|\S SBS & SBS i ?: 무단복제 및 재배포 금지'
    r"|▶ (?:SBS 뉴스 앱 다운로드|뉴스에 지식을 담다 - 스브스프리미엄 앱 다운로드|이 기사의 전체 내용 확인하기|영상 시청|SBS기자들의 생생한 취재현장 뒷이야기 '취재파일')"
    r'|\S{1,2}요즘IT의 모든 콘텐츠는 저작권법의.*?금합니다\.|\]\]>'
)
# 발행하고 이만큼 늦게 피드에 실린 기사까지 새 기사로 본다
LATE = timedelta(hours=6)
# 피드에 며칠 남아 있는 기사가 다시 새 기사로 들어오지 않게 하는 최소 보관
KEEP = timedelta(days=7)


@dataclass(frozen=True)
class Article:
    id: str
    source: str
    kind: str
    base: bool
    title: str
    body: str
    url: str
    published: str
    collected: str = ''


def clean(text):
    text = text.replace('<![CDATA[', '')
    text = re.sub(r'</?(?:p|div|br|li|ul|h\d|tr|td|table|figure|figcaption|blockquote)\b[^>]*>', ' ', text)
    text = html.unescape(re.sub(r'<[^>]+>', '', text))
    text = NOTICES.sub('', re.sub(r'\s+', ' ', text))
    return re.sub(r' +', ' ', text).strip()


def to_kst(text):
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        when = parsedate_to_datetime(text)
    # AI타임스는 시간대 없이 한국 시각만 적는다
    return (when.astimezone(KST) if when.tzinfo else when.replace(tzinfo=KST)).isoformat()


def _article(feed, node):
    tags = {}
    for child in node:
        tags.setdefault(child.tag.split('}')[-1], (child.text or child.get('href') or '').strip())
    # link 에는 유입 표시가 붙어 피드마다 달라진다. 전자신문 guid 는 주소가 아니다
    ids = [tags.get('guid', ''), tags.get('id', ''), tags.get('link', '')]
    url = next((u for u in ids if u.startswith('http')), '')
    title = clean(tags.get('title', ''))
    if not url or not title:
        raise ValueError('제목이나 주소가 없음')
    return Article(
        id=hashlib.sha256(url.encode()).hexdigest()[:10],
        source=feed.source, kind=feed.kind, base=feed.base, title=title,
        body=clean(tags.get('encoded') or tags.get('content') or tags.get('description', '')),
        url=url,
        published=to_kst(date) if (date := tags.get('published') or tags.get('pubDate') or tags.get('date')) else '',
    )


def parse(source, xml):
    """기사와, 깨져서 건너뛴 항목 수"""
    feed = next(f for f in FEEDS if f.source == source)
    articles, broken = [], 0
    for node in ET.fromstring(xml).iter():
        if node.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        try:
            articles.append(_article(feed, node))
        except (ValueError, TypeError):
            broken += 1
    if broken and not articles:
        raise ValueError(f'항목 {broken}개가 모두 깨짐')
    return articles, broken


def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (RSS reader)'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def _read(state):
    for path in sorted((state / 'articles').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            yield Article(**json.loads(line))


def collect(now, opener, state, pause):
    """피드 주소별 결과. 새 기사 수, 또는 'error: 이유'"""
    today = state / 'articles' / f'{now:%Y-%m-%d}.jsonl'
    fetched = load(state / 'fetched.json', {})
    seen = {a.url for a in _read(state)}
    results = {}
    for feed in FEEDS:
        last = fetched.get(feed.url)
        if last and now - datetime.fromisoformat(last) < INTERVAL:
            continue
        if results:
            time.sleep(pause)
        try:
            articles, broken = parse(feed.source, opener(feed.url))
        except Exception as error:
            # 피드 하나가 막히거나 형식이 바뀌어도 나머지는 모은다
            results[feed.url] = f'error: {error}'
            # 서버에 닿지 못한 것은 요청으로 세지 않는다. 잠에서 깬 직후에는 네트워크가 없다
            if isinstance(error, urllib.error.HTTPError) or not isinstance(error, OSError):
                fetched[feed.url] = now.isoformat()
            continue
        fetched[feed.url] = now.isoformat()
        new = []
        for a in articles:
            if a.url not in seen:
                seen.add(a.url)
                new.append(a)
        if new:
            lines = [json.dumps({**asdict(a), 'published': a.published or now.isoformat(), 'collected': now.isoformat()}, ensure_ascii=False) + '\n'
                     for a in new]
            write(today, (today.read_text(encoding='utf-8') if today.exists() else '') + ''.join(lines))
        results[feed.url] = f'{len(new)} (깨진 항목 {broken})' if broken else str(len(new))
    save(state / 'fetched.json', fetched)
    return results


def since(when, state):
    """when 뒤에 처음 보인 기사. 발행 시각으로 자르면 피드에 늦게 실린 기사를 잃는다."""
    return [a for a in _read(state)
            if datetime.fromisoformat(a.collected) > when and datetime.fromisoformat(a.published) > when - LATE]


def candidates(when, now, state):
    """방송 후보. 새 기사와, 하루 두세 건만 올리는 매체의 최근 글"""
    magazines = {f.source for f in FEEDS if f.magazine}
    recent = [a for a in _read(state) if a.source in magazines and datetime.fromisoformat(a.published) > now - KEEP]
    return [a for a in since(when, state) if a.source not in magazines] + recent


def prune(cutoff, now, state):
    oldest = f'{min(cutoff, now - KEEP):%Y-%m-%d}'
    for path in (state / 'articles').glob('*.jsonl'):
        if path.stem < oldest:
            path.unlink()
