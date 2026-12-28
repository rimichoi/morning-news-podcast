// 엔트리: 초기화 · 목록 로드 · 이벤트 연결

import { initUI, UI } from './dom.js';
import { state } from './store.js';
import { loadEpisodes } from './episodes.js';
import { CONFIG } from './config.js';
import {
    renderPodcasts,
    showError,
    clearError,
    initTheme,
    toggleTheme,
    updateSpeedLabel
} from './ui.js';
import {
    initPlayer,
    playEpisode,
    playPrevious,
    playNext,
    skipBy,
    togglePlayback,
    toggleSpeed
} from './player.js';

async function loadPodcasts() {
    if (state.loading) return;
    state.loading = true;

    UI.loading.classList.add('active');
    clearError();
    UI.podcastList.style.opacity = '0.5';

    try {
        state.episodes = await loadEpisodes();
        renderPodcasts();
        if (state.episodes.length === 0) showError('재생 가능한 방송이 없습니다.', loadPodcasts);
    } catch (error) {
        console.error('Load podcasts error:', error);
        const msg = !navigator.onLine
            ? '인터넷 연결을 확인해주세요. (오프라인)'
            : `방송을 불러오는데 실패했습니다: ${error.message}`;
        showError(msg, loadPodcasts);
    } finally {
        state.loading = false;
        UI.loading.classList.remove('active');
        UI.podcastList.style.opacity = '1';
    }
}

function loadPersistedSpeed() {
    const saved = parseFloat(localStorage.getItem(CONFIG.SPEED_KEY));
    if (!isNaN(saved) && CONFIG.SPEEDS.includes(saved)) {
        state.currentSpeed = saved;
    }
    updateSpeedLabel();
}

function setupEventListeners() {
    UI.podcastList.addEventListener('click', (e) => {
        const btn = e.target.closest('.play-button');
        if (!btn) return;
        const index = parseInt(btn.dataset.index, 10);
        if (state.episodes[index]) playEpisode(state.episodes[index]).catch((err) => console.error('Play error:', err));
    });

    UI.refreshBtn.addEventListener('click', () => {
        loadPodcasts().catch((err) => console.error('Refresh error:', err));
    });
    UI.themeBtn.addEventListener('click', toggleTheme);
    UI.speedBtn.addEventListener('click', toggleSpeed);

    UI.prevBtn.addEventListener('click', () => playPrevious().catch(logErr));
    UI.back15Btn.addEventListener('click', () => skipBy(-CONFIG.SKIP_SECONDS));
    UI.playPauseBtn.addEventListener('click', () => {
        if (state.playing) togglePlayback().catch(logErr);
    });
    UI.fwd15Btn.addEventListener('click', () => skipBy(CONFIG.SKIP_SECONDS));
    UI.nextBtn.addEventListener('click', () => playNext().catch(logErr));
}

function logErr(err) {
    console.error(err);
}

async function registerServiceWorker() {
    if (!('serviceWorker' in navigator)) return;
    try {
        await navigator.serviceWorker.register('./sw.js');
        console.log('Service Worker registered');
    } catch (error) {
        console.warn('Service Worker registration failed:', error);
    }
}

async function init() {
    try {
        initUI();
        initTheme();
        loadPersistedSpeed();
        setupEventListeners();
        initPlayer();
        await loadPodcasts();
        await registerServiceWorker();
    } catch (error) {
        console.error('Initialization error:', error);
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => init().catch((e) => console.error(e)));
} else {
    init().catch((e) => console.error(e));
}
