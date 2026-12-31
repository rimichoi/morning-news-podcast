#!/bin/zsh
# 이 PC 에서 매일 방송을 만들게 한다. 다시 실행해도 된다: zsh maker/install.zsh
set -e
cd "${0:A:h}/.."
state="$HOME/Library/Application Support/morning-brief"
for need in config.json voice-ref.wav voice-ref.txt; do
  [[ -f "$state/$need" ]] || { print -u2 "없음: $state/$need (README '방송 만들기' 참고)"; exit 1 }
done
for tool in uv claude ffmpeg git; do
  whence -p $tool >/dev/null || { print -u2 "설치되지 않음: $tool"; exit 1 }
done
mkdir -p "$state/logs"

[[ -d maker/.venv ]] || uv venv -q -p 3.12 maker/.venv
uv pip install -q -p maker/.venv/bin/python -r maker/requirements.txt
HF_HOME="$state/models" maker/.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
from maker.voice import ASR, TTS
for name in (TTS, ASR):
    try:
        snapshot_download(name, local_files_only=True)
    except Exception:
        snapshot_download(name)
PY

if ! security find-generic-password -s morning-brief >/dev/null 2>&1; then
  # 나중에 launchd 로 도는 security 가 확인 창 없이 읽게 한다
  security add-generic-password -s morning-brief -a morning-brief -T /usr/bin/security \
    -w "$(maker/.venv/bin/python -c 'from maker.vault import new_passphrase; print(new_passphrase())')"
  print "새 암호를 Keychain 의 morning-brief 항목에 넣었다"
fi

register() {
  local label=$1 plist="$HOME/Library/LaunchAgents/$1.plist"
  shift
  LABEL=$label STATE=$state TOOLS="${$(whence -p claude):h}:${$(whence -p ffmpeg):h}" maker/.venv/bin/python - "$plist" "$@" <<'PY'
import os, plistlib, sys
plist, schedule, *args = sys.argv[1:]
when = [{'Weekday': d, 'Hour': 8, 'Minute': 0} for d in range(1, 6)] if schedule == 'morning' else {'Minute': 50}
log = f"{os.environ['STATE']}/logs/{os.environ['LABEL']}.log"
with open(plist, 'wb') as f:
    plistlib.dump({
        'Label': os.environ['LABEL'],
        'ProgramArguments': ['/usr/bin/caffeinate', '-i', f'{os.getcwd()}/maker/.venv/bin/python', '-u', '-m', 'maker.make', *args],
        'WorkingDirectory': os.getcwd(),
        'EnvironmentVariables': {'PATH': os.environ['TOOLS'] + ':/usr/bin:/bin:/usr/sbin:/sbin'},
        'StartCalendarInterval': when,
        'StandardOutPath': log, 'StandardErrorPath': log,
    }, f)
PY
  launchctl bootout "gui/$UID/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$UID" "$plist"
  print "등록함: $label"
}
# 고른 것만 등록한다: zsh maker/install.zsh hourly
[[ ${1:-all} == (all|hourly) ]] && register morning-brief.hourly hourly hourly
[[ ${1:-all} == (all|make) ]] && register morning-brief.make morning
true
