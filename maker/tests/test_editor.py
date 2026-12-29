import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from maker import editor
from maker.editor import Pick, Script
from maker.feeds import Article


def article(n, source='sbs', title=None, body='본문'):
    kind = 'dev' if source in ('zdnet', 'yozm', 'geeknews', 'etnews', 'aitimes') else 'news'
    return Article(f'{source}{n}', source, kind, source in ('sbs', 'zdnet', 'yozm'), title or f'{source} 제목 {n}', body,
                   f'https://{source}.kr/{n}', '2026-12-28T07:00:00+09:00', '2026-12-28T07:50:00+09:00')


class FakeAsk:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, prompt, schema):
        self.prompts.append(prompt)
        return self.answers.pop(0)


def picks(*rows, politics=()):
    return {'picks': [{'id': i, 'matched': list(m), 'area': '정치' if i in politics else '사회', 'reason': '이유'} for i, m in rows]}


NONE = {'picks': []}


class Rank(unittest.TestCase):
    news = [article(n) for n in range(1, 13)] + [article(n, 'newsis') for n in range(1, 13)]

    def test_unknown_article_id_is_rejected(self):
        with self.assertRaises(ValueError):
            editor.rank(self.news, [], FakeAsk(picks(('A99', [])), picks(('A99', []))))

    def test_unknown_matched_id_is_rejected(self):
        with self.assertRaises(ValueError):
            editor.rank(self.news, [], FakeAsk(picks(('A1', ['B99'])), picks(('A1', ['B99']))))

    def test_wrong_id_is_asked_once_more(self):
        got = editor.rank(self.news, [], FakeAsk(picks(('A99', [])), picks(('A1', ['B1'])), NONE))
        self.assertEqual([p.article.id for p in got], ['sbs1'])

    def test_candidate_id_in_matched_is_asked_once_more(self):
        got = editor.rank(self.news, [], FakeAsk(picks(('A1', ['A1'])), picks(('A1', ['B1'])), NONE))
        self.assertEqual([p.article.id for p in got], ['sbs1'])

    def test_solo_comes_after_all_matched(self):
        rows = [(f'A{n}', [f'B{n}'] if n % 2 else []) for n in range(1, 13)]
        got = editor.rank(self.news, [], FakeAsk(picks(*rows), NONE))
        self.assertEqual([p.solo for p in got], [False] * 6 + [True] * 6)
        self.assertEqual([p.article.id for p in got[:2]], ['sbs1', 'sbs3'])
        self.assertEqual(got[0].matched, [self.news[12]])

    def test_third_politics_goes_to_the_end(self):
        rows = [(f'A{n}', [f'B{n}'] if n < 6 else []) for n in range(1, 8)]
        got = editor.rank(self.news, [], FakeAsk(picks(*rows, politics=('A1', 'A2', 'A3', 'A6')), NONE))
        self.assertEqual([p.article.id for p in got], ['sbs1', 'sbs2', 'sbs4', 'sbs5', 'sbs7', 'sbs3', 'sbs6'])

    def test_same_article_twice_is_one_pick(self):
        got = editor.rank(self.news, [], FakeAsk(picks(('A1', ['B1']), ('A1', [])), NONE))
        self.assertEqual(len(got), 1)

    def test_dev_may_be_few_and_is_never_solo(self):
        dev = [article(1, 'zdnet'), article(2, 'zdnet'), article(1, 'geeknews')]
        got = editor.rank(self.news + dev, [], FakeAsk(picks(('A1', ['B1'])), picks(('A1', ['B1']), ('A2', []))))
        self.assertEqual([(p.article.id, p.solo) for p in got if p.article.kind == 'dev'], [('zdnet1', False), ('zdnet2', False)])

    def test_dev_is_told_what_news_took(self):
        ask = FakeAsk(picks(('A1', ['B1'])), NONE)
        editor.rank(self.news + [article(1, 'zdnet')], [], ask)
        self.assertIn('sbs 제목 1\n', ask.prompts[1].split('<이미 고른 기사>\n')[1])

    def test_candidates_show_their_source(self):
        ask = FakeAsk(NONE)
        editor.rank([article(1, 'yozm')], [], ask)
        self.assertIn('| yozm |', ask.prompts[0].split('<후보>')[1])

    def test_past_event_is_excluded(self):
        ask = FakeAsk(NONE, NONE)
        editor.rank(self.news, ['sbs 제목 1', '어제 다른 사건'], ask)
        candidates = ask.prompts[0].split('<지난 방송>')[0]
        self.assertNotIn('sbs 제목 1\n', candidates)
        self.assertIn('sbs 제목 2\n', candidates)
        self.assertIn('어제 다른 사건', ask.prompts[0])


SOURCE = '서울시는 내년 3월부터 버스 요금을 1500원에서 1700원으로 올린다고 28일 밝혔다. 청소년 요금은 그대로다. 시장은 "더는 미룰 수 없는 어려운 결정이었다"고 말했다.'
FILL = '버스를 타는 값이 봄부터 이백 원 오릅니다. ' * 14
GOOD = {'title': '버스 요금 인상', 'display': '버스 요금이 1700원이 됩니다.', 'speech': FILL}


class Write(unittest.TestCase):
    pick = Pick(article(1, body=SOURCE), [article(1, 'newsis', body='뉴시스가 전한 버스 요금 본문')], False, '이유')

    def test_good_script_is_returned(self):
        ask = FakeAsk(GOOD)
        self.assertEqual(editor.write(self.pick, ask), Script(**{**GOOD, 'speech': FILL.strip()}))
        self.assertIn(SOURCE, ask.prompts[0])
        self.assertIn('뉴시스가 전한', ask.prompts[0])

    def assert_rewritten(self, bad, word):
        ask = FakeAsk({**GOOD, **bad}, GOOD)
        self.assertIsNotNone(editor.write(self.pick, ask))
        self.assertIn(word, ask.prompts[1])

    def test_speech_has_no_digits_or_latin(self):
        self.assert_rewritten({'speech': FILL + '18개'}, '18')
        self.assert_rewritten({'speech': FILL + 'AI'}, 'AI')

    def test_big_native_numbers_are_rejected(self):
        # 음성 엔진이 일흔한 명을 '이르는 한 명'으로 읽는다
        self.assert_rewritten({'speech': FILL + '모두 일흔한 명입니다.'}, '일흔한')
        self.assertIsNotNone(editor.write(self.pick, FakeAsk({**GOOD, 'speech': FILL + '모두 스물세 명입니다.'})))

    def test_source_name_is_not_spoken(self):
        self.assert_rewritten({'display': 'SBS 보도에 따르면 버스 요금이 1700원이 됩니다.'}, '매체 이름')

    def test_length_is_checked(self):
        self.assert_rewritten({'speech': '짧습니다.'}, '5자')

    def test_copied_sentence_is_rejected(self):
        self.assert_rewritten({'display': '서울시는 내년 3월부터 버스 요금을 1500원에서 1700원으로 올립니다.'}, '서울시는 내년 3월부터')

    def test_short_sentence_copied_whole_is_rejected(self):
        self.assert_rewritten({'display': '값이 오릅니다. 청소년 요금은 그대로다. 봄부터입니다.'}, '청소년 요금은 그대로다.')

    def test_direct_quote_is_allowed(self):
        quote = {**GOOD, 'display': '시장은 "더는 미룰 수 없는 어려운 결정이었다"고 했습니다.'}
        self.assertIsNotNone(editor.write(self.pick, FakeAsk(quote)))

    def test_third_rewrite_is_not_asked(self):
        ask = FakeAsk(*[{**GOOD, 'speech': '짧습니다.'}] * 5)
        self.assertIsNone(editor.write(self.pick, ask))
        self.assertEqual(len(ask.prompts), 3)

    def test_feedback_from_verify_is_passed(self):
        ask = FakeAsk(GOOD)
        editor.write(self.pick, ask, ['요금이 1800원이라고 했다'])
        self.assertIn('요금이 1800원이라고 했다', ask.prompts[0])


class Verify(unittest.TestCase):
    script = Script('제목', 'DISPLAY 1700원', '읽을 문장')

    def run_verify(self, answer):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / 'verify.json'
            ask = FakeAsk(answer, answer)
            problems = editor.verify(Write.pick, self.script, ask, record)
            editor.verify(Write.pick, self.script, ask, record)
            return problems, ask.prompts[0], json.loads(record.read_text(encoding='utf-8'))

    def test_verify_gets_everything_and_saves_record(self):
        answer = {'sentences': [{'sentence': '읽을 문장', 'evidence': '청소년 요금은 그대로다.', 'ok': True, 'problem': ''}], 'mismatches': []}
        problems, prompt, record = self.run_verify(answer)
        self.assertEqual(problems, [])
        for part in (SOURCE, '뉴시스가 전한', '읽을 문장', 'DISPLAY 1700원'):
            self.assertIn(part, prompt)
        self.assertEqual(len(record), 2)
        self.assertEqual(record[0]['id'], 'sbs1')
        self.assertEqual(record[0]['sentences'], answer['sentences'])

    def test_wrong_sentence_and_mismatch_are_problems(self):
        problems, _, _ = self.run_verify({
            'sentences': [{'sentence': '읽을 문장', 'evidence': '', 'ok': False, 'problem': '요금이 다름'}], 'mismatches': ['읽는 글은 1800원']})
        self.assertEqual(problems, ['요금이 다름', '읽는 글은 1800원'])

    def test_made_up_evidence_is_a_problem(self):
        for evidence in ('원문에 없는 문장', '', '.'):
            with self.subTest(evidence):
                problems, _, _ = self.run_verify({
                    'sentences': [{'sentence': '읽을 문장', 'evidence': evidence, 'ok': True, 'problem': ''}], 'mismatches': []})
                self.assertEqual(len(problems), 1)

    def test_every_sentence_must_be_checked(self):
        script = Script('제목', '표기', '요금이 오릅니다. 버스는 무료입니다.')
        row = lambda s: {'sentence': s, 'evidence': '청소년 요금은 그대로다.', 'ok': True, 'problem': ''}
        for said, missing in (([], 2), (['요금이 오릅니다.'], 1), (['요금이 오릅니다.', '다른 문장입니다.'], 1), (['요금이  오릅니다', '버스는 무료입니다.'], 0)):
            with self.subTest(said), tempfile.TemporaryDirectory() as tmp:
                got = editor.verify(Write.pick, script, FakeAsk({'sentences': [row(s) for s in said], 'mismatches': []}), Path(tmp) / 'v.json')
                self.assertEqual(len(got), missing)

    def test_title_is_checked_too(self):
        _, prompt, _ = self.run_verify({'sentences': [], 'mismatches': []})
        self.assertIn('<제목>\n제목\n</제목>', prompt)


class Ask(unittest.TestCase):
    def result(self, code=0, **out):
        return subprocess.CompletedProcess([], code, json.dumps(out), '')

    def test_ask_runs_without_tools_or_personal_settings(self):
        seen = {}

        def run(cmd, **kw):
            seen.update(cmd=cmd, **kw)
            return self.result(is_error=False, structured_output={'a': 1})
        self.assertEqual(editor.ask('질문', {'type': 'object'}, run), {'a': 1})
        self.assertEqual(seen['cmd'][seen['cmd'].index('--tools') + 1], '')
        self.assertIn('--safe-mode', seen['cmd'])
        self.assertEqual((seen['input'], seen['timeout']), ('질문', 300))

    def test_login_expired_is_told_apart(self):
        with self.assertRaises(editor.LoginExpired):
            editor.ask('질문', {}, lambda *a, **k: self.result(1, is_error=True, result='Failed to authenticate: this login reached its time limit'))

    def test_other_error_is_raised(self):
        with self.assertRaisesRegex(RuntimeError, 'overloaded'):
            editor.ask('질문', {}, lambda *a, **k: self.result(1, is_error=True, result='overloaded'))

    def test_hung_call_is_cut_and_retried_once(self):
        calls = []

        def run(cmd, **kw):
            calls.append(1)
            raise subprocess.TimeoutExpired(cmd, 300)
        with self.assertRaises(subprocess.TimeoutExpired):
            editor.ask('질문', {}, run)
        self.assertEqual(len(calls), 2)


if __name__ == '__main__':
    unittest.main()
