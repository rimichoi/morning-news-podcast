// 앱 전역 상수

export const CONFIG = {
    EPISODES_BASE: 'https://raw.githubusercontent.com/rimichoi/morning-news-podcast/episodes/',
    // sw.js 가 앱을 업데이트할 때 지우지 않는 이름
    EPISODES_CACHE: 'episodes-v1',
    SPEEDS: [1.0, 1.25, 1.5, 2.0],
    PROGRESS_SAVE_INTERVAL: 5000,
    MIN_RESUME_TIME: 3,
    // 마지막 기사가 40초쯤이라 끝에서 몇 초만 봐준다
    FINISHED_REMAINING: 3,
    SKIP_SECONDS: 15,
    // 기사를 이만큼 들은 뒤 이전 기사를 누르면 그 기사 처음으로 간다
    ARTICLE_RESTART: 3,
    DEFAULT_SPEED: 1.0,
    SPEED_KEY: 'app_speed',
    THEME_KEY: 'app_theme'
};

export const ICONS = {
    PLAY: '<svg viewBox="0 0 24 24" width="24" height="24"><path fill="currentColor" d="M8 5v14l11-7z"/></svg>',
    PAUSE: '<svg viewBox="0 0 24 24" width="24" height="24"><path fill="currentColor" d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/></svg>',
    MORE: '<svg viewBox="0 0 24 24" width="20" height="20"><path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M6 9l6 6 6-6"/></svg>',
    LINK: '<svg viewBox="0 0 24 24" width="18" height="18"><path fill="currentColor" d="M14 4h6v6h-2V7.4l-8.3 8.3-1.4-1.4L16.6 6H14V4zM5 6h6v2H7v9h9v-4h2v6H5V6z"/></svg>'
};
