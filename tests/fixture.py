"""시험용으로 잠근 방송 10회분(각 5분, 기사 5개)을 만든다: maker/.venv/bin/python tests/fixture.py <폴더>"""
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from maker.vault import seal

PASS, OTHER = 'test-pass', 'other-pass'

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
    (out / f'{d}.enc').write_bytes(seal(base.read_bytes(), PASS))
    items = [{
        'title': f'{d} 기사 {i + 1}',
        'source': 'ZDNet 코리아' if i == 4 else 'SBS',
        'url': f'https://example.com/{d}/{i + 1}',
        'start': i * 60,
        'kind': 'dev' if i == 4 else 'news',
        'solo': i == 3,
    } for i in range(5)]
    episodes.append({'id': d, 'file': f'{d}.enc', 'duration': 300, 'items': items})

def index(name, chosen, passphrase=PASS):
    (out / f'{name}.enc').write_bytes(seal(json.dumps({'episodes': chosen}, ensure_ascii=False).encode(), passphrase))


index('all', episodes)
index('without-today', episodes[1:])
index('newest-three', episodes[:3])
index('other-pass', episodes, OTHER)
quote = json.loads(json.dumps(episodes))
quote[0]['items'][0]['url'] = 'https://example.com/"onclick="window.hit=1'
index('quote', quote)
(out / 'broken.enc').write_bytes(b'<html>login</html>')
