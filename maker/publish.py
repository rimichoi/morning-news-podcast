"""잠근 방송을 episodes 브랜치에 커밋 하나로 올리고, 올라간 것을 다시 받아 확인한다."""
import json
import os
import subprocess
from hashlib import sha256

from cryptography.exceptions import InvalidTag

from maker.vault import seal, unseal

KEEP = 10
BRANCH = 'refs/heads/episodes'
PREVIOUS = 'refs/morning-brief/previous'
# 공개 저장소에 개인 이름과 메일을 남기지 않는다
IDENTITY = {f'GIT_{who}_{what}': value for who in ('AUTHOR', 'COMMITTER')
            for what, value in (('NAME', 'morning-brief'), ('EMAIL', 'morning-brief@localhost'))}


class GitError(RuntimeError):
    pass


class BadUpload(RuntimeError):
    pass


class Site:
    """read(sha, name) 은 올라간 커밋의 파일을 돌려준다."""

    def __init__(self, state, remote, passphrase, read):
        self.repo, self.remote, self.passphrase, self.read = state / 'site.git', remote, passphrase, read
        self.saved, self.pending = state / 'episodes.json', state / 'pending.json'

    def _git(self, *args, data=None):
        if not self.repo.exists():
            subprocess.run(['git', 'init', '-q', '--bare', str(self.repo)], check=True)
        done = subprocess.run(['git', '-C', str(self.repo), *args], input=data, capture_output=True, timeout=300,
                              env={**os.environ, **IDENTITY, 'GIT_TERMINAL_PROMPT': '0'})
        if done.returncode:
            raise GitError(f'git {args[0]}: {done.stderr.decode(errors="replace").strip()}')
        return done.stdout.decode().strip()

    def episodes(self):
        return json.loads(self.saved.read_text(encoding='utf-8')) if self.saved.exists() else []

    def _remote_tip(self):
        return self._git('ls-remote', self.remote, BRANCH).split('\t')[0]

    def published_dates(self):
        """확인까지 마친 방송 날짜. 원격에 닿지 않으면 GitError"""
        self._remote_tip()
        return [e['id'] for e in self.episodes()]

    def _save_previous(self):
        """지금 올라가 있는 커밋을 남겨 두고, 그 안의 파일 이름과 blob 을 돌려준다."""
        if not self._remote_tip():
            return {}
        self._git('fetch', '-q', self.remote, f'+{BRANCH}:{PREVIOUS}')
        rows = (line.split('\t') for line in self._git('ls-tree', PREVIOUS).splitlines())
        return {name: meta.split()[2] for meta, name in rows}

    def _rollback(self, had_previous):
        self._git('push', '-q', '--force', self.remote, f'{PREVIOUS if had_previous else ""}:{BRANCH}')

    def _commit(self, files):
        tree = self._git('mktree', data=''.join(f'100644 blob {blob}\t{name}\n' for name, blob in sorted(files.items())).encode())
        return self._git('commit-tree', tree, '-m', 'episodes')

    def _is_good(self, sha, episodes, digest):
        try:
            index = json.loads(unseal(self.read(sha, 'index.enc'), self.passphrase))
            audio = unseal(self.read(sha, episodes[0]['file']), self.passphrase)
        except (InvalidTag, ValueError):
            return False
        return index == {'episodes': episodes} and sha256(audio).hexdigest() == digest

    def _finish(self, episodes):
        self.saved.write_text(json.dumps(episodes, ensure_ascii=False), encoding='utf-8')
        self.pending.unlink()
        self._git('gc', '-q', '--prune=now')

    def finish_pending(self):
        """올린 뒤 확인하기 전에 멈춘 방송을 마저 확인한다. 확인이 끝났으면 True"""
        if not self.pending.exists():
            return False
        work = json.loads(self.pending.read_text(encoding='utf-8'))
        if self._remote_tip() == work['sha']:
            if self._is_good(work['sha'], work['episodes'], work['digest']):
                self._finish(work['episodes'])
                return True
            self._rollback(work['had_previous'])
        self.pending.unlink()
        return False

    def publish(self, episode, mp3):
        self.finish_pending()
        old = self._save_previous()
        digest = sha256(mp3).hexdigest()
        episode = {**episode, 'file': f'{episode["id"]}-{digest[:8]}.enc'}
        rest = [e for e in self.episodes() if e['id'] != episode['id'] and e['file'] in old]
        episodes = [episode, *rest][:KEEP]
        for _ in range(2):
            sealed = {'index.enc': seal(json.dumps({'episodes': episodes}, ensure_ascii=False).encode(), self.passphrase),
                      episode['file']: seal(mp3, self.passphrase)}
            for blob in sealed.values():
                unseal(blob, self.passphrase)
            blobs = {name: self._git('hash-object', '-w', '--stdin', data=blob) for name, blob in sealed.items()}
            sha = self._commit({**{e['file']: old[e['file']] for e in episodes[1:]}, **blobs})
            self.pending.write_text(json.dumps({'sha': sha, 'episodes': episodes, 'digest': digest, 'had_previous': bool(old)},
                                               ensure_ascii=False), encoding='utf-8')
            self._git('push', '-q', '--force', self.remote, f'{sha}:{BRANCH}')
            if self._is_good(sha, episodes, digest):
                self._finish(episodes)
                return episode
            self._rollback(bool(old))
        self.pending.unlink()
        raise BadUpload('올린 방송이 풀리지 않아 직전 방송으로 되돌렸다')
