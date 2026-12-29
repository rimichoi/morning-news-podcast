// 재생 제어: 재생/토글/이전·다음/스킵/배속/seek 드래그/미디어세션/오디오 이벤트

import {
    state,
    getPlayingIndex,
    getArticleIndex,
    getProgress,
    saveProgress,
    isFinished,
    saveCurrentProgress
} from './store.js';
import { UI } from './dom.js';
import { CONFIG } from './config.js';
import { audioUrlFor, releaseAudio } from './episodes.js';
import { clamp, formatDate } from './util.js';
import {
    updateRowStates,
    updateArticle,
    showPlayerControls,
    showError,
    clearError,
    setBuffering,
    updateProgressUI,
    updateRowProgress
} from './ui.js';

function saveAndShowProgress() {
    saveCurrentProgress();
    updateRowProgress(state.playing);
}

/** start(초)를 주면 그 위치부터, 없으면 듣던 곳부터 */
export async function playEpisode(episode, start) {
    if (episode.id === state.playing?.id && UI.audioPlayer.duration) {
        if (start !== undefined) {
            UI.audioPlayer.currentTime = start;
            if (UI.audioPlayer.paused) await togglePlayback();
            return;
        }
        // 같은 회차를 다시 누르면 재생/일시정지 토글
        if (UI.audioPlayer.paused && isFinished(getProgress(episode))) {
            UI.audioPlayer.currentTime = 0;
        }
        await togglePlayback();
        return;
    }

    // 다른 회차로 넘어가기 전에 지금까지 듣던 회차 위치를 저장(이어듣기 정확도)
    saveAndShowProgress();

    // 새 음성을 받는 동안 앞 방송이 새 방송의 위치로 저장되지 않게 비운다
    UI.audioPlayer.removeAttribute('src');
    UI.audioPlayer.load();
    clearError();

    state.playing = episode;
    updateRowStates();

    // 하단 바를 즉시 표시(기사 제목·방송 날짜) + 진행 상태 초기화 + 버퍼링 스피너
    showPlayerControls();
    updateProgressUI(0, 0, 0);
    setBuffering(true);

    // 이어듣기: src 설정 직후 currentTime 세팅은 메타데이터 로드 전이라 무시됨.
    // loadedmetadata 시점에 1회성 seek, 그 사이 회차가 바뀌면(loadToken) 적용하지 않는다.
    const token = ++state.loadToken;
    const savedProgress = getProgress(episode);
    const resumeTime = start ?? (
        savedProgress && savedProgress.currentTime > CONFIG.MIN_RESUME_TIME && !isFinished(savedProgress)
            ? savedProgress.currentTime
            : 0);

    if (resumeTime > 0) {
        UI.audioPlayer.addEventListener(
            'loadedmetadata',
            () => {
                if (token !== state.loadToken) return;
                if (UI.audioPlayer.duration && resumeTime < UI.audioPlayer.duration - 1) {
                    UI.audioPlayer.currentTime = resumeTime;
                }
            },
            { once: true }
        );
    }

    updateMediaMetadata();

    try {
        const url = await audioUrlFor(episode);
        if (token !== state.loadToken) return;
        releaseAudio([state.episodes[0], episode]);
        // src 를 넣으면 배속이 기본값으로 돌아간다. 재생이 막혔다가 잠금화면에서 시작해도 맞게 둔다
        UI.audioPlayer.defaultPlaybackRate = state.currentSpeed;
        UI.audioPlayer.src = url;
        UI.audioPlayer.playbackRate = state.currentSpeed;
        await UI.audioPlayer.play();
    } catch (error) {
        // 빠른 전환으로 play()가 새 load에 의해 중단되는 것은 정상 동작 → 조용히 무시
        if (error.name === 'AbortError' || token !== state.loadToken) return;
        setBuffering(false);
        // 받는 동안 누른 지 오래돼 막힌 것이다. 재생 버튼을 한 번 더 누르면 된다
        if (error.name === 'NotAllowedError') return;
        console.error('Play error:', error);
        showError(`재생할 수 없습니다: ${error.message}`, () => playEpisode(episode, start));
        updateRowStates();
    }
}

export async function togglePlayback() {
    // 아직 받는 중이면 다 받은 뒤 저절로 재생된다
    if (!UI.audioPlayer.getAttribute('src')) {
        if (!UI.playPauseBtn.classList.contains('buffering')) await playEpisode(state.playing);
        return;
    }
    try {
        if (UI.audioPlayer.paused) {
            await UI.audioPlayer.play();
        } else {
            UI.audioPlayer.pause();
        }
        updateRowStates();
    } catch (error) {
        if (error.name === 'AbortError') return;
        console.error('Toggle playback error:', error);
        showError(`재생 오류: ${error.message}`);
    }
}

/** 목록은 최신순이라 이전(더 과거) 날짜는 +1, 다음(더 최신) 날짜는 -1 */
async function playNeighbor(offset) {
    const index = getPlayingIndex();
    const target = index < 0 ? null : state.episodes[index + offset];
    if (target) await playEpisode(target);
}

export const playPrevious = () => playNeighbor(1);
export const playNext = () => playNeighbor(-1);

function moveArticle(pick) {
    const { currentTime, duration } = UI.audioPlayer;
    if (!duration) return;
    const { items } = state.playing;
    const index = getArticleIndex();
    const target = items[pick(index, currentTime - items[index].start)];
    if (target) UI.audioPlayer.currentTime = target.start;
}

export const previousArticle = () => moveArticle((index, heard) => (heard > CONFIG.ARTICLE_RESTART ? index : Math.max(0, index - 1)));
export const nextArticle = () => moveArticle((index) => index + 1);

/** 현재 위치에서 delta초 만큼 스킵 (음수=되감기) */
export function skipBy(delta) {
    const { duration } = UI.audioPlayer;
    if (!duration) return;
    UI.audioPlayer.currentTime = clamp(UI.audioPlayer.currentTime + delta, 0, duration);
    updateProgressUI(UI.audioPlayer.currentTime / duration, UI.audioPlayer.currentTime, duration);
}

export function toggleSpeed() {
    let idx = CONFIG.SPEEDS.indexOf(state.currentSpeed);
    idx = (idx + 1) % CONFIG.SPEEDS.length;
    state.currentSpeed = CONFIG.SPEEDS[idx];
    UI.audioPlayer.playbackRate = state.currentSpeed;
    UI.speedBtn.textContent = state.currentSpeed + 'x';
    try {
        localStorage.setItem(CONFIG.SPEED_KEY, String(state.currentSpeed));
    } catch (e) {
        /* localStorage 사용 불가 시 무시 */
    }
}

// --- MediaSession ---

let shownArticle = '';

function updateMediaMetadata() {
    const { playing } = state;
    if (!('mediaSession' in navigator) || !playing) return;
    const index = getArticleIndex();
    if (shownArticle === `${playing.id}/${index}`) return;
    shownArticle = `${playing.id}/${index}`;
    navigator.mediaSession.metadata = new MediaMetadata({
        title: playing.items[index].title,
        artist: `출근길 방송 ${formatDate(playing.dateISO)}`,
        album: playing.items[index].source,
        artwork: [{ src: 'icon.png', sizes: '512x512', type: 'image/png' }]
    });
}

function setupMediaSession() {
    if (!('mediaSession' in navigator)) return;
    const set = (action, handler) => {
        try {
            navigator.mediaSession.setActionHandler(action, handler);
        } catch (e) {
            /* 미지원 액션 무시 */
        }
    };
    set('play', () => UI.audioPlayer.play().catch((e) => console.error(e)));
    set('pause', () => UI.audioPlayer.pause());
    set('previoustrack', previousArticle);
    set('nexttrack', nextArticle);
    set('seekbackward', () => skipBy(-CONFIG.SKIP_SECONDS));
    set('seekforward', () => skipBy(CONFIG.SKIP_SECONDS));
    set('seekto', (d) => {
        if (d.seekTime != null && UI.audioPlayer.duration) {
            UI.audioPlayer.currentTime = d.seekTime;
        }
    });
}

// --- 오디오 이벤트 ---

function handleAudioTimeUpdate() {
    const { duration, currentTime, playbackRate } = UI.audioPlayer;
    if (!duration) return;

    updateArticle();
    updateMediaMetadata();
    if (!state.scrubbing) {
        updateProgressUI(currentTime / duration, currentTime, duration);
    }

    if ('mediaSession' in navigator && 'setPositionState' in navigator.mediaSession) {
        try {
            navigator.mediaSession.setPositionState({ duration, playbackRate, position: currentTime });
        } catch (e) {
            /* 일부 브라우저에서 예외 가능 */
        }
    }

    const now = Date.now();
    if (state.playing && now - state.lastSaveTime > CONFIG.PROGRESS_SAVE_INTERVAL) {
        state.lastSaveTime = now;
        saveAndShowProgress();
    }
}

async function handleAudioEnded() {
    try {
        const finished = state.playing;
        if (finished && UI.audioPlayer.duration) {
            saveProgress(finished, UI.audioPlayer.duration, UI.audioPlayer.duration);
            updateRowProgress(finished);
        }
        updateRowStates();
        await playNext();
    } catch (error) {
        console.error('Audio ended error:', error);
    }
}

function handleAudioError() {
    // 네트워크/디코드 오류 등. 재시도 버튼과 함께 안내.
    const { playing } = state;
    setBuffering(false);
    if (playing) {
        showError('재생 중 오류가 발생했습니다. 다시 시도해 주세요.', () => playEpisode(playing));
    }
}

// --- seek 바 드래그 ---

function ratioFromPointer(clientX) {
    const rect = UI.progressBar.getBoundingClientRect();
    return clamp((clientX - rect.left) / rect.width, 0, 1);
}

function setupSeekBar() {
    const bar = UI.progressBar;

    const onMove = (e) => {
        if (!state.scrubbing) return;
        const ratio = ratioFromPointer(e.clientX);
        const dur = UI.audioPlayer.duration || 0;
        updateProgressUI(ratio, ratio * dur, dur);
    };

    const onUp = (e) => {
        if (!state.scrubbing) return;
        state.scrubbing = false;
        const dur = UI.audioPlayer.duration;
        if (dur) {
            UI.audioPlayer.currentTime = ratioFromPointer(e.clientX) * dur;
        }
    };

    bar.addEventListener('pointerdown', (e) => {
        if (!UI.audioPlayer.duration) return;
        state.scrubbing = true;
        bar.setPointerCapture(e.pointerId);
        onMove(e);
    });
    bar.addEventListener('pointermove', onMove);
    bar.addEventListener('pointerup', onUp);
    bar.addEventListener('pointercancel', () => {
        state.scrubbing = false;
    });
}

/** 오디오 엘리먼트 이벤트 · 미디어세션 · seek 바 · 저장 시점 이벤트를 한 번에 연결 */
export function initPlayer() {
    const audio = UI.audioPlayer;

    audio.addEventListener('timeupdate', handleAudioTimeUpdate);
    audio.addEventListener('play', updateRowStates);
    audio.addEventListener('pause', () => {
        saveAndShowProgress();
        updateRowStates();
    });
    // ±15초·진행바 드래그·잠금화면 탐색이 모두 여기로 모인다
    audio.addEventListener('seeked', saveAndShowProgress);
    audio.addEventListener('ended', () => {
        handleAudioEnded().catch((e) => console.error('Handle audio ended error:', e));
    });
    audio.addEventListener('error', handleAudioError);

    // 버퍼링 인디케이터
    audio.addEventListener('waiting', () => setBuffering(true));
    audio.addEventListener('stalled', () => setBuffering(true));
    audio.addEventListener('playing', () => setBuffering(false));
    audio.addEventListener('canplay', () => setBuffering(false));

    setupSeekBar();
    setupMediaSession();

    // 정지 직전 시점에 즉시 저장
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) saveCurrentProgress();
    });
    window.addEventListener('pagehide', saveCurrentProgress);
}
