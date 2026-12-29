// 앱 상태 + 파생 getter + 진행률(이어듣기) 저장/복원

import { CONFIG } from './config.js';
import { UI } from './dom.js';

export const state = {
    /** @type {import('./episodes.js').Episode[]} */
    episodes: [],
    // 번호로 두면 새 방송이 앞에 끼어들 때 다른 방송을 가리킨다
    /** @type {import('./episodes.js').Episode|null} */
    playing: null,
    /** @type {Set<string>} 기사를 펼친 방송 */
    opened: new Set(),
    currentSpeed: CONFIG.DEFAULT_SPEED,
    lastSaveTime: 0,
    loading: false,
    // rapid 전환 시 이전 loadedmetadata seek가 새 회차에 적용되는 것을 방지
    loadToken: 0,
    // seek 바 드래그 중 여부 (timeupdate가 UI를 덮어쓰지 않도록)
    scrubbing: false
};

/** 재생 중인 방송의 목록 위치. 없으면 -1 */
export function getPlayingIndex() {
    return state.episodes.findIndex((e) => e.id === state.playing?.id);
}

/** 듣고 있는 기사의 번호 */
export function getArticleIndex() {
    const { currentTime } = UI.audioPlayer;
    // 탐색한 뒤의 위치가 시작 시각보다 조금 앞설 수 있다
    return Math.max(0, state.playing.items.findLastIndex((item) => item.start <= currentTime + 0.1));
}

// --- 진행률(이어듣기) ---

const progressKey = (episode) => `progress_${episode.id}`;

export function saveProgress(episode, currentTime, duration) {
    try {
        localStorage.setItem(progressKey(episode), JSON.stringify({ currentTime, duration, timestamp: Date.now() }));
    } catch (error) {
        console.error('Save progress error:', error);
    }
}

export function getProgress(episode) {
    try {
        const data = localStorage.getItem(progressKey(episode));
        return data ? JSON.parse(data) : null;
    } catch (error) {
        console.error('Get progress error:', error);
        return null;
    }
}

export function isFinished(progress) {
    return !!progress && progress.duration > 0 && progress.duration - progress.currentTime <= CONFIG.FINISHED_REMAINING;
}

export function getProgressPercent(episode) {
    const progress = getProgress(episode);
    if (progress && progress.duration > 0) {
        return Math.min(100, (progress.currentTime / progress.duration) * 100);
    }
    return 0;
}

/**
 * 현재 재생 중인 회차의 위치를 "즉시" 저장한다.
 * 5초 주기 저장과 별개로 일시정지·백그라운드 진입·앱 종료 등 정지 직전 시점에 호출하여
 * 정확히 그 지점부터 이어듣기가 되도록 한다.
 */
export function saveCurrentProgress() {
    const { playing } = state;
    const { currentTime, duration } = UI.audioPlayer;
    if (playing && duration) {
        saveProgress(playing, currentTime, duration);
        state.lastSaveTime = Date.now();
    }
}
