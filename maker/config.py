from datetime import timedelta, timezone
from pathlib import Path
from typing import NamedTuple

KST = timezone(timedelta(hours=9))
STATE = Path.home() / 'Library/Application Support/morning-brief'


class Feed(NamedTuple):
    source: str
    kind: str   # news | dev
    base: bool  # 대본의 근거가 되는 매체인지. 아니면 비교에만 쓴다
    url: str


SBS = 'https://news.sbs.co.kr/news/'
# 정치 경제 사회 국제 생활·문화 연예 스포츠
SBS_SECTIONS = ('01', '02', '03', '07', '08', '14', '09')

FEEDS = [
    Feed('sbs', 'news', True, f'{SBS}headlineRssFeed.do?plink=RSSREADER'),
    *(Feed('sbs', 'news', True, f'{SBS}SectionRssFeed.do?sectionId={s}&plink=RSSREADER') for s in SBS_SECTIONS),
    Feed('newsis', 'news', False, 'https://www.newsis.com/RSS/sokbo.xml'),
    Feed('khan', 'news', False, 'https://www.khan.co.kr/rss/rssdata/total_news.xml'),
    Feed('donga', 'news', False, 'https://rss.donga.com/total.xml'),
    Feed('zdnet', 'dev', True, 'https://zdnet.co.kr/feed/'),
    Feed('geeknews', 'dev', False, 'https://news.hada.io/rss/news'),
    Feed('etnews', 'dev', False, 'https://rss.etnews.com/Section901.xml'),
    Feed('aitimes', 'dev', False, 'https://www.aitimes.com/rss/allArticle.xml'),
]
