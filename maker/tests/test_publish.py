import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from maker import publish, vault


def git(folder, *args):
    return subprocess.run(['git', '-C', str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def episode(day):
    return {'id': f'2026-12-{day:02}', 'duration': 900.0, 'items': [{'title': f'기사 {day}', 'start': 0}]}


class Publish(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.remote, self.state = root / 'remote.git', root / 'state'
        self.state.mkdir()
        git(root, 'init', '-q', '--bare', '-b', 'main', str(self.remote))
        work = root / 'work'
        git(root, 'init', '-q', '-b', 'main', str(work))
        (work / 'app.js').write_text('1')
        git(work, 'add', '.')
        git(work, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'app')
        git(work, 'push', '-q', str(self.remote), 'main')
        self.main = git(self.remote, 'rev-parse', 'main')

    def read(self, sha, name):
        return subprocess.run(['git', '-C', str(self.remote), 'show', f'{sha}:{name}'], capture_output=True, check=True).stdout

    def site(self, read=None):
        return publish.Site(self.state, str(self.remote), 'pass', read or self.read)

    def names(self):
        return git(self.remote, 'ls-tree', '--name-only', 'episodes').split()

    def index(self):
        return json.loads(vault.unseal(self.read('episodes', 'index.enc'), 'pass'))['episodes']

    def test_keeps_ten_and_single_commit(self):
        for day in range(1, 13):
            self.site().publish(episode(day), f'mp3 {day}'.encode())
        self.assertEqual(git(self.remote, 'rev-list', '--count', 'episodes'), '1')
        self.assertEqual(len(self.names()), 11)
        self.assertEqual([e['id'] for e in self.index()], [f'2026-12-{d:02}' for d in range(12, 2, -1)])
        self.assertEqual(vault.unseal(self.read('episodes', self.index()[-1]['file']), 'pass'), b'mp3 3')
        self.assertEqual(git(self.remote, 'rev-parse', 'main'), self.main)

    def test_commit_has_no_personal_name(self):
        self.site().publish(episode(1), b'mp3')
        self.assertEqual(git(self.remote, 'log', '-1', '--format=%an %ae %cn %ce', 'episodes'), 'morning-brief morning-brief@localhost morning-brief morning-brief@localhost')

    def test_same_day_again_replaces(self):
        self.site().publish(episode(1), b'old')
        self.site().publish(episode(1), b'new')
        self.assertEqual(len(self.index()), 1)
        self.assertEqual(len(self.names()), 2)
        self.assertEqual(vault.unseal(self.read('episodes', self.index()[0]['file']), 'pass'), b'new')

    def test_broken_blob_is_not_pushed(self):
        with mock.patch.object(publish, 'seal', lambda data, key: b'MB1' + b'0' * 40):
            with self.assertRaises(publish.InvalidTag):
                self.site().publish(episode(1), b'mp3')
        self.assertEqual(git(self.remote, 'branch', '--list', 'episodes'), '')

    def test_bad_remote_is_rolled_back_after_one_retry(self):
        self.site().publish(episode(1), b'one')
        before = git(self.remote, 'rev-parse', 'episodes')
        seen = []

        def broken(sha, name):
            seen.append(sha)
            return b'MB1broken-bytes-from-server'
        with self.assertRaises(publish.BadUpload):
            self.site(broken).publish(episode(2), b'two')
        self.assertEqual(len(set(seen)), 2)
        self.assertEqual(git(self.remote, 'rev-parse', 'episodes'), before)
        self.assertEqual([e['id'] for e in self.site().episodes()], ['2026-12-01'])

    def test_unreachable_check_does_not_roll_back(self):
        self.site().publish(episode(1), b'one')

        def offline(sha, name):
            raise OSError('network')
        with self.assertRaises(OSError):
            self.site(offline).publish(episode(2), b'two')
        self.assertEqual([e['id'] for e in self.index()], ['2026-12-02', '2026-12-01'])
        self.assertEqual([e['id'] for e in self.site().episodes()], ['2026-12-01'])

    def test_crash_while_saving_keeps_old_list(self):
        self.site().publish(episode(1), b'one')
        with mock.patch.object(Path, 'replace', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.site().publish(episode(2), b'two')
        self.assertEqual([e['id'] for e in self.site().episodes()], ['2026-12-01'])
        self.assertFalse(self.site().finish_pending())

    def test_bad_upload_found_on_rerun_is_rolled_back(self):
        self.site().publish(episode(1), b'one')
        before = git(self.remote, 'rev-parse', 'episodes')

        def offline(sha, name):
            raise OSError('network')
        with self.assertRaises(OSError):
            self.site(offline).publish(episode(2), b'two')
        self.assertFalse(self.site(lambda sha, name: b'MB1broken-bytes-from-server').finish_pending())
        self.assertEqual(git(self.remote, 'rev-parse', 'episodes'), before)

    def test_episode_gone_from_remote_is_dropped(self):
        self.site().publish(episode(1), b'one')
        git(self.remote, 'update-ref', '-d', 'refs/heads/episodes')
        self.site().publish(episode(2), b'two')
        self.assertEqual([e['id'] for e in self.index()], ['2026-12-02'])

    def test_crash_after_push_is_checked_on_rerun(self):
        def offline(sha, name):
            raise OSError('network')
        with self.assertRaises(OSError):
            self.site(offline).publish(episode(1), b'one')
        pushed = git(self.remote, 'rev-parse', 'episodes')
        self.assertTrue(self.site().finish_pending())
        self.assertEqual(git(self.remote, 'rev-parse', 'episodes'), pushed)
        self.assertEqual([e['id'] for e in self.site().episodes()], ['2026-12-01'])
        self.assertFalse(self.site().finish_pending())

    def test_crash_before_push_is_pushed_on_rerun(self):
        remote = self.remote.rename(self.remote.with_name('away'))
        with self.assertRaises(publish.GitError):
            self.site().publish(episode(1), b'one')
        self.assertEqual(self.site().episodes(), [])
        remote.rename(self.remote)
        self.site().publish(episode(1), b'one')
        self.assertEqual([e['id'] for e in self.index()], ['2026-12-01'])


if __name__ == '__main__':
    unittest.main()
