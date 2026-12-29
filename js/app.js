// 엔트리: 초기화 · 목록 로드 · 이벤트 연결

import { initUI, UI } from './dom.js';
import { state } from './store.js';
import { loadEpisodes, fetchIndex, audioUrlFor, releaseAudio, pruneStored } from './episodes.js';
import { hasKey, unlock } from './vault.js';
import { todayId } from './util.js';
import { CONFIG } from './config.js';
import {
    renderPodcasts,
    showError,
    clearError,
    showLock,
    hideLock,
    toggleArticles,
    updateNotice,
    updateDateButtons,
    initTheme,
    toggleTheme,
    updateSpeedLabel
} from './ui.js';
import {
    initPlayer,
    playEpisode,
    playPrevious,
    playNext,
    previousArticle,
    nextArticle,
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
        const [before] = state.episodes;
        state.episodes = await loadEpisodes();
        const [latest] = state.episodes;
        if (latest && latest.id !== before?.id) state.opened = new Set([latest.id]);
        hideLock();
        renderPodcasts();
        updateNotice();
        updateDateButtons();
        if (state.episodes.length === 0) showError('재생 가능한 방송이 없습니다.', loadPodcasts);
        releaseAudio([latest, state.playing]);
        await pruneStored(state.episodes);
        // 누른 뒤에 받기 시작하면 브라우저가 자동 재생으로 보고 막을 수 있다
        if (latest) audioUrlFor(latest).catch((error) => console.warn('Preload failed:', error));
    } catch (error) {
        if (error.name === 'OperationError') {
            showLock();
            return;
        }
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

async function submitPassphrase() {
    UI.lockMessage.textContent = '확인하는 중입니다';
    try {
        if (!(await unlock(UI.passphrase.value, await fetchIndex()))) {
            UI.lockMessage.textContent = '암호가 맞지 않습니다';
            return;
        }
    } catch (error) {
        console.error('Unlock error:', error);
        UI.lockMessage.textContent = '방송 목록을 받지 못했습니다. 인터넷 연결을 확인해 주세요';
        return;
    }
    UI.passphrase.value = '';
    navigator.storage?.persist?.();
    await loadPodcasts();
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
        const episode = state.episodes[e.target.closest('.podcast-item')?.dataset.index];
        if (!episode) return;
        const article = e.target.closest('.article-button');
        if (article) playEpisode(episode, episode.items[article.dataset.article].start).catch(logErr);
        else if (e.target.closest('.play-button')) playEpisode(episode).catch(logErr);
        else if (e.target.closest('.more-button')) toggleArticles(episode);
    });
    UI.showPassphrase.addEventListener('change', () => {
        UI.passphrase.type = UI.showPassphrase.checked ? 'text' : 'password';
    });
    UI.lock.addEventListener('submit', (e) => {
        e.preventDefault();
        submitPassphrase().catch(logErr);
    });
    // 어제 열어 둔 앱을 다시 보면 오늘 방송을 받는다
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && UI.lock.hidden && state.episodes[0]?.id !== todayId()) loadPodcasts().catch(logErr);
    });

    UI.refreshBtn.addEventListener('click', () => {
        loadPodcasts().catch((err) => console.error('Refresh error:', err));
    });
    UI.themeBtn.addEventListener('click', toggleTheme);
    UI.speedBtn.addEventListener('click', toggleSpeed);

    UI.prevBtn.addEventListener('click', () => playPrevious().catch(logErr));
    UI.prevArticleBtn.addEventListener('click', previousArticle);
    UI.back15Btn.addEventListener('click', () => skipBy(-CONFIG.SKIP_SECONDS));
    UI.playPauseBtn.addEventListener('click', () => {
        if (state.playing) togglePlayback().catch(logErr);
    });
    UI.fwd15Btn.addEventListener('click', () => skipBy(CONFIG.SKIP_SECONDS));
    UI.nextArticleBtn.addEventListener('click', nextArticle);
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
        if (hasKey()) await loadPodcasts();
        else showLock();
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
