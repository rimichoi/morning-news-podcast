"""시험용 방송 10회분(각 5분, 기사 5개)을 만든다: python3 fixture.py <폴더>"""
import json
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
base = out / 'base.mp3'
if not base.exists():
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=300', '-ac', '1', '-b:a', '16k', str(base)], check=True)

days, day = [], date.today()
while len(days) < 10:
    if day.weekday() < 5:
        days.append(day.isoformat())
    day -= timedelta(days=1)

episodes = []
for d in days:
    shutil.copy(base, out / f'{d}.mp3')
    items = [{
        'title': f'{d} 기사 {i + 1}',
        'source': 'ZDNet 코리아' if i == 4 else 'SBS',
        'url': f'https://example.com/{d}/{i + 1}',
        'start': i * 60,
        'kind': 'dev' if i == 4 else 'news',
        'solo': i == 3,
    } for i in range(5)]
    episodes.append({'id': d, 'file': f'{d}.mp3', 'duration': 300, 'items': items})
(out / 'index.json').write_text(json.dumps({'episodes': episodes}, ensure_ascii=False), encoding='utf-8')
