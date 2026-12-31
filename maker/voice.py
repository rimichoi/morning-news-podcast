import json
import os
import re
import select
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from maker.config import DEV, NEWS, STATE

GAP = 1.5
TRIES = 3
FULL = NEWS + DEV
LENGTH = (9 * 60, 11 * 60)
# 이보다 바꾸면 말투가 어색하게 들린다
SPEED = (0.93, 1.07)
TTS = 'mlx-community/VoxCPM2-8bit'
ASR = 'mlx-community/Qwen3-ASR-1.7B-8bit'


@dataclass(frozen=True)
class Clip:
    id: str
    path: Path
    seconds: float


UNITS = {'십': 10, '백': 100, '천': 1000, '만': 10**4, '억': 10**8, '조': 10**12}
DIGITS = r'\d[\d,]*(?:\.\d+)?'
NUMBER = re.compile(rf'{DIGITS}(?:[십백천만억조]+(?:\s?{DIGITS})?)*')
NEGATION = re.compile(r'않|못|없|아[니닌닙닐]|안\s?[되됩된돼했합하한]')
SINO = '영일이삼사오육칠팔구'
ONES = ('', '한 하나', '두 둘', '세 셋 석 서', '네 넷 넉 너', '다섯', '여섯', '일곱', '여덟', '아홉')
TENS = ('', '열', '스물', '서른', '마흔', '쉰', '예순', '일흔', '여든', '아흔')


def _value(text):
    total = section = number = 0
    for token in re.findall(rf'{DIGITS}|[십백천만억조]', text):
        unit = UNITS.get(token)
        if unit is None:
            number = float(token.replace(',', ''))
        elif unit < 10**4:
            section, number = section + (number or 1) * unit, 0
        else:
            total, section, number = total + (section + number or 1) * unit, 0, 0
    return round(total + section + number, 4)


def _sino(n):
    if n < 10:
        return SINO[n]
    for unit, name in ((10**12, '조'), (10**8, '억'), (10**4, '만'), (1000, '천'), (100, '백'), (10, '십')):
        if n >= unit:
            head, rest = divmod(n, unit)
            return ('' if head == 1 and unit <= 10**4 else _sino(head)) + name + (_sino(rest) if rest else '')


def _readings(value):
    whole, _, fraction = f'{value:.4f}'.rstrip('0').rstrip('.').partition('.')
    n = int(whole)
    if fraction:
        return [f'{_sino(n)}점{"".join(SINO[int(d)] for d in fraction)}']
    # 코로나 일구
    readings = [_sino(n), ''.join(SINO[int(d)] for d in whole)]
    if 10**4 <= n < 2 * 10**4:
        readings.append('일' + _sino(n))
    if 0 < n < 100:
        ones = ONES[n % 10].split() or ['']
        # 예순두 명을 육십두 명으로도 받아쓴다
        readings += [tens + one for tens in (TENS[n // 10], _sino(n - n % 10) if n >= 20 else TENS[n // 10]) for one in ones]
    # 유월, 시월, 스무 명
    return readings + {6: ['유월'], 10: ['시월'], 20: ['스무']}.get(n, [])


def _numbers(text):
    return [_value(m) for m in NUMBER.findall(text)]


def _plain(text):
    text = NUMBER.sub(lambda m: f'{_value(m.group()):g}' if _value(m.group()) < 10**6 else str(int(_value(m.group()))), text)
    return re.sub(r'[^가-힣A-Za-z0-9]', '', text).lower()


def _in_order(numbers, text):
    text, at = re.sub(r'\s', '', NUMBER.sub(lambda m: f'<{_value(m.group())}>', text)), 0
    for n in numbers:
        ends = [i + len(r) for r in [f'<{n}>', *_readings(n)] if (i := text.find(r, at)) >= 0]
        if not ends:
            return False
        at = min(ends)
    return True


def _same_numbers(script, heard):
    want, have = _numbers(script.display), _numbers(heard)
    a, b = [n for n in want if n in have], [n for n in have if n in want]
    # 이·오 같은 읽기는 조사나 낱말에도 있어, 둘 다 숫자로 적힌 것은 따로 견준다
    swapped = sorted(a) == sorted(b) and a != b
    return not swapped and _in_order(want, heard) and _in_order(have, script.speech)


def _same_words(expected, heard):
    sentences = [_plain(s) for s in re.split(r'(?<=[.?!])\s', expected)]
    text = ''.join(sentences)
    match = SequenceMatcher(None, text, _plain(heard), autojunk=False)
    if match.ratio() < 0.9:
        return False
    # 문장 하나가 빠져도 전체 유사도는 0.9 를 넘는다
    covered = [False] * len(text)
    for start, _, size in match.get_matching_blocks():
        covered[start:start + size] = [True] * size
    at = 0
    for s in sentences:
        if s and sum(covered[at:at + len(s)]) < len(s) / 2:
            return False
        at += len(s)
    return True


def matches(script, heard):
    return (_same_numbers(script, heard) and len(NEGATION.findall(script.speech)) == len(NEGATION.findall(heard))
            and (_same_words(script.display, heard) or _same_words(script.speech, heard)))


def speak(id, script, say, path):
    # 다시 읽다 틀린 소리가 이미 쓰고 있는 파일을 덮지 않게 한다
    part = path.with_name(f'part-{path.name}')
    for _ in range(TRIES):
        heard, seconds = say(script.speech, part)
        if matches(script, heard):
            part.replace(path)
            return Clip(id, path, seconds)
        print(f'받아쓰기가 대본과 다름: {id}\n  {heard}', file=sys.stderr)
    return None


class Engine:
    """음성 모델을 올려 둔 프로세스. 합성이 멈추면 안에서는 끊을 수 없어 따로 띄운다."""

    def __init__(self, command=(sys.executable, '-m', 'maker.voice'), timeout=300):
        self.command, self.timeout, self.process = command, timeout, None

    def _once(self, request):
        if self.process is None:
            env = {**os.environ, 'HF_HOME': str(STATE / 'models'), 'HF_HUB_OFFLINE': '1'}
            self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                            env=env, cwd=Path(__file__).parent.parent)
        self.process.stdin.write(request + '\n')
        self.process.stdin.flush()
        if not select.select([self.process.stdout], [], [], self.timeout)[0]:
            raise TimeoutError(f'음성 합성이 {self.timeout}초 안에 끝나지 않음')
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError('음성 프로세스가 종료됨')
        answer = json.loads(line)
        return answer['heard'], answer['seconds']

    def say(self, text, path):
        request = json.dumps({'text': text, 'path': str(path)})
        for last in (False, True):
            try:
                return self._once(request)
            except (OSError, RuntimeError):
                self.close()
                if last:
                    raise

    def close(self):
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process.stdout.close()
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            self.process = None


def _serve():
    # 모델 라이브러리가 표준 출력에 진행 상황을 찍는다
    answers = os.fdopen(os.dup(1), 'w')
    os.dup2(2, 1)
    import numpy as np
    import soundfile
    from mlx_audio.stt.utils import load_model as load_asr
    from mlx_audio.tts.utils import load_model as load_tts
    tts, asr = load_tts(TTS), load_asr(ASR)
    # 기준 음성에 이어 읽게 하지 않으면 기사마다 목소리 높이가 달라진다
    # 모델은 prompt_text 뒤에 기사를 그대로 붙이므로 끝에 공백이 있어야 한다
    sample = str(STATE / 'voice-ref.wav')
    voice = {'ref_audio': sample, 'prompt_audio': sample, 'prompt_text': (STATE / 'voice-ref.txt').read_text(encoding='utf-8').strip() + ' '}
    for line in sys.stdin:
        request = json.loads(line)
        parts = list(tts.generate(request['text'], **voice))
        audio = np.concatenate([np.array(p.audio).reshape(-1) for p in parts])
        rate = getattr(parts[0], 'sample_rate', None) or tts.sample_rate
        soundfile.write(request['path'], audio, rate)
        heard = asr.generate(request['path'], language='Korean').text
        print(json.dumps({'heard': heard, 'seconds': len(audio) / rate}), file=answers, flush=True)


def _total(clips):
    return sum(c.seconds for c in clips) + GAP * (len(clips) - 1)


def _needed_speed(clips):
    low, high = LENGTH
    if low <= _total(clips) <= high:
        return 1
    # 이어 붙인 뒤의 길이 오차로 경계를 넘지 않게 1초 안쪽을 노린다
    target = low + 1 if _total(clips) < low else high - 1
    return sum(c.seconds for c in clips) / (target - GAP * (len(clips) - 1))


def fit(clips, rewrite):
    """방송에 넣을 소리와 속도. rewrite(clip, 'longer'|'shorter') 는 다시 만든 소리나 None 을 준다."""
    if len(clips) < FULL:
        return clips, 1
    asked = set()
    while True:
        speed = _needed_speed(clips)
        left = [c for c in clips if c.id not in asked]
        if SPEED[0] <= speed <= SPEED[1] or not left:
            return clips, min(max(speed, SPEED[0]), SPEED[1])
        short = speed < 1
        old = (min if short else max)(left, key=lambda c: c.seconds)
        asked.add(old.id)
        if new := rewrite(old, 'longer' if short else 'shorter'):
            clips = [new if c.id == old.id else c for c in clips]


def length(path):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                                capture_output=True, text=True, check=True).stdout)


def join(clips, out, speed=1):
    with tempfile.TemporaryDirectory() as tmp:
        joined = Path(tmp) / 'joined.wav'
        starts, at = [], 0
        with wave.open(str(joined), 'wb') as whole:
            whole.setparams((1, 2, 44100, 0, 'NONE', ''))
            for i, clip in enumerate(clips):
                part = Path(tmp) / 'part.wav'
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', clip.path, '-af', f'atempo={speed},loudnorm=I=-18:TP=-2',
                                '-ac', '1', '-ar', '44100', '-c:a', 'pcm_s16le', part], check=True)
                if i:
                    whole.writeframes(b'\0\0' * int(44100 * GAP))
                    at += int(44100 * GAP)
                starts.append(round(at / 44100, 2))
                with wave.open(str(part)) as w:
                    whole.writeframes(w.readframes(w.getnframes()))
                    at += w.getnframes()
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', joined, '-c:a', 'libmp3lame', '-b:a', '48k', out], check=True)
    duration = length(out)
    if abs(duration - at / 44100) > 0.5:
        raise RuntimeError(f'이어 붙인 길이 {at / 44100:.1f}초와 mp3 길이 {duration:.1f}초가 다름')
    return duration, starts


if __name__ == '__main__':
    _serve()
