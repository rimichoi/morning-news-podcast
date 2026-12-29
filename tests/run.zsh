#!/bin/zsh
# 화면 시험: zsh tests/run.zsh [앱 폴더]  (기본은 이 저장소)
here=${0:A:h}; app=${1:-${here:h}}; port=8793
rm -rf $app/dev; $here/../maker/.venv/bin/python $here/fixture.py $app/dev || exit 1
python3 $here/serve.py $port $app & server=$!
trap "kill $server" EXIT
sleep 1
out=$(sed "s#__URL__#http://localhost:$port/index.html#; s#__SERVER__#http://127.0.0.1:$port#" $here/app.mjs | ego-browser nodejs 2>&1); code=$?
print -r -- "$out"
print -r -- 'const t = await useTaskSpace("출근길 방송 시험"); await t.finish({ keep: [] });' | ego-browser nodejs > /dev/null 2>&1
(( code == 0 )) && print -r -- "$out" | grep -q '^PASS' && ! print -r -- "$out" | grep -qE '^(FAIL|ERROR)'
