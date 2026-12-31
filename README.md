# 출근길 방송 (개인용 PWA)

평일 아침마다 기사 14개 안팎을 골라 40초쯤씩 읽어 주는 10분짜리 방송과, 그 방송을 듣는 모바일 웹앱입니다.
방송은 내 PC 가 만들고, 앱과 음성은 GitHub 에서 받습니다. 음성과 목록은 암호로 잠겨 있습니다.

- 시사 8개: SBS 기사를 기준으로, 다른 언론사도 다룬 사건을 먼저 고릅니다.
- 개발·AI 최대 6개: ZDNet 코리아, 요즘IT, 테크42 기사에서 고릅니다. 모자라면 시사로 채웁니다.
- 주말과 공휴일에는 만들지 않습니다.

## ✨ 앱 기능

- **암호 잠금**: 폰에서 한 번 풀면 다시 묻지 않습니다.
- **기사 고르기**: 날짜를 펼쳐 기사를 누르면 그 기사부터 재생합니다. 기사마다 출처와 원문 링크가 있습니다.
- **오프라인**: 앱을 열 때 최신 방송을 받아 두어 네트워크가 끊겨도 들을 수 있습니다.
- **이어듣기**: 재생 위치를 방송마다 저장해 다시 열어도 이어서 재생합니다.
- **연속 재생**: 방송이 끝나면 더 최신 방송을 이어 재생합니다.
- **±15초 이동, 진행바 끌기, 배속**(`1.0x`~`2.0x`, 고른 배속 유지)
- **잠금화면 제어**(이전·다음은 기사 이동), **다크 모드**, **홈 화면 설치**

## 🎙 방송 만들기 (`maker/`)

1. 매시 50분에 RSS 를 모읍니다 (`feeds.py`).
2. 평일 08:00 에 Claude 가 기사를 고르고, 40초 대본을 새로 쓰고, 원문과 문장마다 대조합니다 (`editor.py`).
3. VoxCPM2 로 읽고, Qwen3-ASR 로 받아써서 대본과 숫자·문장이 맞는지 봅니다. 틀리면 다시 만듭니다 (`voice.py`).
4. 암호로 잠가 `episodes` 브랜치에 최근 10회분만 올리고, 다시 받아 풀어 봅니다 (`vault.py`, `publish.py`).
5. 08:50 까지 방송이 없으면 알립니다 (`make.py`).

### 설치 (Apple Silicon Mac)

`uv`, `ffmpeg`, 로그인한 Claude Code 가 필요합니다. `~/Library/Application Support/morning-brief/` 에 세 파일을 둡니다.

- `voice-ref.wav`: 따라 할 목소리 견본
- `voice-ref.txt`: 그 견본에서 읽은 글
- `config.json`: `{"claude_config_dir": "Claude 설정 폴더", "alert_command": ["알림 명령", "..."]}`. 알림 문구가 마지막 인자로 붙고, 보냈으면 `fail_alert morning-brief sent` 를 출력해야 합니다.

```
zsh maker/install.zsh
```

암호는 처음 설치할 때 만들어 Keychain 의 `morning-brief` 항목에 넣습니다. 기록과 로그는 위 폴더에 남습니다.
공휴일은 `maker/holidays.txt` 에 해마다 더합니다.

### 시험

```
maker/.venv/bin/python -m unittest discover -s maker/tests -t .   # 방송 만들기
zsh tests/run.zsh                                                  # 앱 화면 (ego-browser)
```

## 🛠 앱 구조

HTML5, CSS3, Vanilla JavaScript(ES Modules, 빌드 도구 없음), Service Worker

- `js/vault.js`: 암호 확인, 잠근 파일 풀기
- `js/episodes.js`: 방송 목록과 음성을 받아 두기
- `js/store.js`: 상태, 이어듣기 저장
- `js/player.js`: 재생 제어, 잠금화면
- `js/ui.js`: 화면 그리기, 테마
- `js/app.js`: 시작, 이벤트 연결
- `js/config.js` `js/dom.js` `js/util.js`: 상수, 화면 요소, 도우미
- `sw.js`: 앱 파일 캐시

## 📱 앱 설치

- **iPhone (Safari)**: 하단 '공유' 버튼 → '홈 화면에 추가'
- **Android (Chrome)**: 상단 메뉴(⋮) → '앱 설치' 또는 '홈 화면에 추가'

## ⚠️ 저작권 및 고지사항

- 개인적으로 듣기 위한 비공식 프로젝트입니다. 저장소에는 기사 본문과 대본을 두지 않습니다.
- 기사의 저작권은 각 언론사에 있습니다. 각 사가 공개한 RSS 만 읽고, 원문 링크를 함께 보여 줍니다.

## 📝 라이선스

MIT License
