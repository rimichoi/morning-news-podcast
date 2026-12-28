import math
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

from maker import voice
from maker.editor import Script
from maker.voice import Clip

DISPLAY = ('SBS 보도입니다. 버스 노선이 12개에서 18개로 늘어납니다. 요금은 1,700원이고 이용자는 4만 8,469명입니다. '
           '배차 간격은 평균 40분에서 25분으로 줄어듭니다. 새 노선은 내년 3월부터 달립니다. 시는 예산 1조 136억 원을 씁니다.')
SPEECH = ('에스비에스 보도입니다. 버스 노선이 열두 개에서 열여덟 개로 늘어납니다. 요금은 천칠백 원이고 이용자는 사만 팔천사백육십구 명입니다. '
          '배차 간격은 평균 사십 분에서 이십오 분으로 줄어듭니다. 새 노선은 내년 삼월부터 달립니다. 시는 예산 일조 백삼십육억 원을 씁니다.')
SCRIPT = Script('제목', DISPLAY, SPEECH)


def clip(name, seconds):
    return Clip(name, Path(f'/none/{name}.wav'), seconds)


def items(count, seconds, name):
    return [clip(f'{name}{i}', seconds) for i in range(count)]


class Matches(unittest.TestCase):
    def test_accepts_same_numbers(self):
        self.assertTrue(voice.matches(SCRIPT, DISPLAY))

    def test_accepts_numbers_written_another_way(self):
        self.assertTrue(voice.matches(SCRIPT, DISPLAY.replace('12개에서 18개', '열두 개에서 열여덟 개').replace('4만 8,469', '48,469')))

    def test_accepts_mixed_reading(self):
        script = Script('제목', DISPLAY + ' 모두 62명입니다.', SPEECH + ' 모두 육십이 명입니다.')
        self.assertTrue(voice.matches(script, DISPLAY + ' 모두 육십 두 명입니다.'))
        self.assertFalse(voice.matches(script, DISPLAY + ' 모두 육십 세 명입니다.'))

    def test_accepts_digits_when_display_has_words(self):
        script = Script('제목', DISPLAY.replace('12개에서', '열두 개에서'), SPEECH)
        self.assertTrue(voice.matches(script, DISPLAY))

    def test_rejects_changed_number(self):
        self.assertFalse(voice.matches(SCRIPT, DISPLAY.replace('18개', '13개')))
        self.assertFalse(voice.matches(SCRIPT, DISPLAY.replace('8,469', '8,496')))
        self.assertFalse(voice.matches(SCRIPT, DISPLAY.replace('12개에서 18개', '열 개에서 열 개')))

    def test_rejects_missing_sentence(self):
        for sentence in ('시는 예산 1조 136억 원을 씁니다.', '새 노선은 내년 3월부터 달립니다.', 'SBS 보도입니다.'):
            with self.subTest(sentence):
                self.assertFalse(voice.matches(SCRIPT, DISPLAY.replace(sentence, '')))

    def test_similarity_boundary(self):
        text = ''.join(chr(0xAC00 + i * 7) for i in range(100))
        script = Script('', text, text)
        self.assertTrue(voice.matches(script, ''.join('x' if i % 10 == 5 else c for i, c in enumerate(text))))
        self.assertFalse(voice.matches(script, ''.join('x' if i % 10 == 5 or i == 50 else c for i, c in enumerate(text))))


class Speak(unittest.TestCase):
    def test_retries_until_heard_right(self):
        heard = ['엉뚱한 말', DISPLAY]
        got = voice.speak('a', SCRIPT, lambda text, path: (heard.pop(0), 61.5), Path('/none/a.wav'))
        self.assertEqual(got, Clip('a', Path('/none/a.wav'), 61.5))

    def test_reads_speech_not_display(self):
        said = []
        voice.speak('a', SCRIPT, lambda text, path: said.append(text) or (DISPLAY, 1), Path('/none/a.wav'))
        self.assertEqual(said, [SPEECH])

    def test_three_failures_return_none(self):
        calls = []
        self.assertIsNone(voice.speak('a', SCRIPT, lambda *a: calls.append(1) or ('엉뚱한 말', 1), Path('/none/a.wav')))
        self.assertEqual(len(calls), 3)


class Fit(unittest.TestCase):
    def total(self, clips, speed):
        return sum(c.seconds / speed for c in clips) + voice.GAP * (len(clips) - 1)

    def no_rewrite(self, *args):
        self.fail('다시 쓰면 안 된다')

    def test_good_length_is_left_alone(self):
        clips, speed = voice.fit(items(10, 60, 'n'), items(5, 58, 'd'), self.no_rewrite)
        self.assertEqual((len(clips), speed), (15, 1))

    def test_dev_over_five_minutes_drops_last(self):
        clips, _ = voice.fit(items(10, 60, 'n'), items(5, 64, 'd'), self.no_rewrite)
        self.assertEqual([c.id for c in clips[10:]], ['d0', 'd1', 'd2', 'd3'])

    def test_fifteen_items_fit_14_to_16(self):
        for total in (800, 1010):
            with self.subTest(total):
                each = (total - 14 * voice.GAP) / 15
                dev = min(each, 55)
                clips, speed = voice.fit(items(10, (total - 14 * voice.GAP - 5 * dev) / 10, 'n'), items(5, dev, 'd'), self.no_rewrite)
                self.assertEqual(len(clips), 15)
                self.assertTrue(0.93 <= speed <= 1.07)
                self.assertTrue(840 <= self.total(clips, speed) <= 960)

    def test_dev_over_after_stretch_drops_last(self):
        clips, speed = voice.fit(items(10, 49, 'n'), items(5, 58, 'd'), self.no_rewrite)
        self.assertEqual((len(clips), speed), (14, 1))

    def test_out_of_speed_range_asks_rewrite_once(self):
        for seconds, way in ((46, 'longer'), (76, 'shorter')):
            with self.subTest(way):
                asked = []

                def rewrite(c, direction):
                    asked.append((c.id, direction))
                    return None
                clips, speed = voice.fit(items(10, seconds, 'n'), items(5, min(seconds, 55), 'd'), rewrite)
                self.assertEqual(len(clips), 15)
                self.assertEqual(len(asked), len(set(asked)))
                self.assertEqual({d for _, d in asked}, {way})
                self.assertIn(speed, (0.93, 1.07))

    def test_rewritten_clip_is_used(self):
        news = [clip('short', 20), *items(9, 53, 'n')]
        clips, _ = voice.fit(news, items(5, 53, 'd'), lambda c, way: clip(c.id, 60))
        self.assertEqual(clips[0].seconds, 60)

    def test_fewer_items_are_not_stretched(self):
        clips, speed = voice.fit(items(10, 55, 'n'), items(3, 55, 'd'), self.no_rewrite)
        self.assertEqual((len(clips), speed), (13, 1))


class Join(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def tone(self, name, seconds):
        path = self.dir / f'{name}.wav'
        with wave.open(str(path), 'wb') as w:
            w.setparams((1, 2, 48000, 0, 'NONE', ''))
            w.writeframes(b''.join(struct.pack('<h', int(9000 * math.sin(i / 20))) for i in range(int(48000 * seconds))))
        return Clip(name, path, seconds)

    def sounds(self, path):
        log = subprocess.run(['ffmpeg', '-i', path, '-af', 'silencedetect=n=-40dB:d=0.4', '-f', 'null', '-'], capture_output=True, text=True).stderr
        return [0.0, *(float(x) for x in re.findall(r'silence_end: ([\d.]+)', log))]

    def test_starts_match_final_file(self):
        for speed, want in ((1, [0, 10.8]), (1.05, [0, 10 / 1.05 + 0.8])):
            with self.subTest(speed):
                out = self.dir / 'out.mp3'
                duration, starts = voice.join([self.tone('a', 10), self.tone('b', 20)], out, speed)
                for got, expected, heard in zip(starts, want, self.sounds(out), strict=True):
                    self.assertAlmostEqual(got, expected, delta=0.06)
                    self.assertAlmostEqual(got, heard, delta=0.1)
                self.assertAlmostEqual(duration, voice.length(out), delta=0.1)


class Engine(unittest.TestCase):
    def engine(self, code, timeout=5):
        e = voice.Engine([sys.executable, '-c', code], timeout)
        self.addCleanup(e.close)
        return e

    def test_say_returns_heard_text_and_length(self):
        e = self.engine('import sys,json\nfor l in sys.stdin:\n r=json.loads(l); print(json.dumps({"heard": r["text"]+"!", "seconds": 2.5}), flush=True)')
        self.assertEqual(e.say('가', Path('/none/a.wav')), ('가!', 2.5))
        self.assertEqual(e.say('나', Path('/none/a.wav')), ('나!', 2.5))

    def test_hung_engine_is_restarted_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'starts'
            e = self.engine(f'import time\nopen({str(log)!r},"a").write("x")\ntime.sleep(60)', 0.5)
            with self.assertRaises(TimeoutError):
                e.say('가', Path('/none/a.wav'))
            self.assertEqual(log.read_text(), 'xx')


if __name__ == '__main__':
    unittest.main()
