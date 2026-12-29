"""시험 서버: python3 serve.py <포트> <앱 폴더>

앱의 방송 주소를 다른 출처(127.0.0.1)의 dev/ 로 바꿔 준다.
/use?index=all|without-today|…&slow=<초>&down=1 로 다음 응답을 바꾼다.
"""
import functools
import http.server
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

NORMAL = {'index': 'all', 'slow': '0', 'down': '0'}
use = dict(NORMAL)


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Access-Control-Allow-Origin', '*')
        super().end_headers()

    # 기본 서버는 Range 를 몰라 크롬이 mp3 를 탐색하지 못한다
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == '/use':
            use.update({**NORMAL, **dict(parse_qsl(url.query))})
            return self.reply(b'ok')
        if use['down'] == '1':
            self.close_connection = True
            return
        if url.path == '/js/config.js':
            code = Path(self.translate_path(url.path)).read_text(encoding='utf-8')
            return self.reply(re.sub(r"EPISODES_BASE: '[^']*'", f"EPISODES_BASE: 'http://127.0.0.1:{sys.argv[1]}/dev/'", code).encode(), 'text/javascript')
        if url.path == '/dev/index.enc':
            self.path = f"/dev/{use['index']}.enc"
        elif url.path.endswith('.enc'):
            time.sleep(float(use['slow']))
        path = Path(self.translate_path(self.path))
        m = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        if not m or not path.is_file():
            return super().do_GET()
        data = path.read_bytes()
        start, end = int(m[1]), min(int(m[2] or len(data) - 1), len(data) - 1)
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(str(path)))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Range', f'bytes {start}-{end}/{len(data)}')
        self.send_header('Content-Length', str(end - start + 1))
        self.end_headers()
        self.wfile.write(data[start:end + 1])

    def reply(self, body, kind='text/plain'):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), functools.partial(Handler, directory=sys.argv[2])).serve_forever()
