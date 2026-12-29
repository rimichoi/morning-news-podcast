// 렌더링 · 플레이어 바 · 버퍼링/에러 표시 · 테마

import {
    state,
    getPlayingIndex,
    getArticleIndex,
    getProgress,
    getProgressPercent,
    isFinished
} from './store.js';
import { UI } from './dom.js';
import { ICONS, CONFIG } from './config.js';
import { escapeHtml, formatDate, formatTime, todayId } from './util.js';

// --- 목록 ---

export function renderPodcasts() {
    UI.podcastList.innerHTML = '';

    state.episodes.forEach((episode, index) => {
        const li = document.createElement('li');
        li.className = 'podcast-item';
        li.dataset.index = String(index);
        li.dataset.id = episode.id;

        li.innerHTML = `
            <div class="podcast-head">
                <div class="podcast-info">
                    <div class="podcast-date">${escapeHtml(formatDate(episode.dateISO))}</div>
                    <div class="podcast-title when-closed">${escapeHtml(`${episode.items[0].title} 외 ${episode.items.length - 1}건`)}</div>
                    <div class="podcast-title when-open">${formatTime(episode.duration)} · 기사 ${episode.items.length}개</div>
                    <div class="episode-progress">${progressHTML(episode)}</div>
                </div>
                <button class="more-button" aria-label="기사 목록">${ICONS.MORE}</button>
                <button class="play-button" aria-label="재생">${ICONS.PLAY}</button>
            </div>
            <ol class="articles">${episode.items.map(articleHTML).join('')}</ol>
        `;

        UI.podcastList.appendChild(li);
        showArticles(li, state.opened.has(episode.id));
    });

    updateRowStates();
}

function articleHTML(item, index) {
    return `
        <li class="article">
            <button class="article-button" data-article="${index}">${escapeHtml(item.title)}</button>
            <span class="article-source">${escapeHtml(item.source)}${item.solo ? ' 단독 확인' : ''}</span>
            <a class="article-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener" aria-label="원문 보기">${ICONS.LINK}</a>
        </li>
    `;
}

function showArticles(li, open) {
    li.classList.toggle('open', open);
    li.querySelector('.more-button').setAttribute('aria-expanded', String(open));
}

export function toggleArticles(episode) {
    if (!state.opened.delete(episode.id)) state.opened.add(episode.id);
    showArticles(UI.podcastList.querySelector(`[data-id="${episode.id}"]`), state.opened.has(episode.id));
}

export function updateNotice() {
    const weekend = [0, 6].includes(new Date().getDay());
    UI.notice.textContent = weekend ? '주말에는 방송이 없습니다' : '오늘 방송이 아직 없습니다';
    UI.notice.hidden = state.episodes[0]?.id === todayId();
}

// --- 잠금 ---

export function showLock() {
    state.episodes = [];
    UI.podcastList.innerHTML = '';
    UI.notice.hidden = true;
    UI.loading.classList.remove('active');
    UI.lock.hidden = false;
}

export function hideLock() {
    UI.lock.hidden = true;
}

function progressHTML(episode) {
    const progress = getProgress(episode);
    const percent = getProgressPercent(episode);
    if (!progress || percent <= 0) return '';
    const finished = isFinished(progress);
    const text = finished ? '다 들음' : `${formatTime(progress.currentTime)} / ${formatTime(progress.duration)}`;
    return `
        <div class="episode-progress-bar">
            <div class="episode-progress-fill" style="width: ${finished ? 100 : percent}%"></div>
        </div>
        <div class="episode-progress-text">${text}</div>
    `;
}

export function updateRowProgress(episode) {
    if (!episode) return;
    const index = state.episodes.findIndex((e) => e.id === episode.id);
    const slot = UI.podcastList.querySelector(`.podcast-item[data-index="${index}"] .episode-progress`);
    if (slot) slot.innerHTML = progressHTML(episode);
}

/** 목록 행 + 하단 재생/일시정지 버튼을 현재 재생 상태에 맞춰 동기화 */
export function updateRowStates() {
    const items = UI.podcastList.children;
    const playingIndex = getPlayingIndex();
    const playing = !UI.audioPlayer.paused;

    for (let i = 0; i < items.length; i++) {
        const li = items[i];
        const btn = li.querySelector('.play-button');
        const isThis = i === playingIndex;
        const showPause = isThis && playing;

        li.classList.toggle('playing', isThis);
        if (btn) {
            btn.innerHTML = showPause ? ICONS.PAUSE : ICONS.PLAY;
            btn.classList.toggle('playing', showPause);
            btn.setAttribute('aria-label', showPause ? '일시정지' : '재생');
        }
    }

    updateArticle();

    // 하단 바 중앙 재생/일시정지 버튼 (버퍼링 중이 아닐 때만 아이콘 반영)
    if (UI.playPauseBtn && !UI.playPauseBtn.classList.contains('buffering')) {
        UI.playPauseBtn.innerHTML = playing ? ICONS.PAUSE : ICONS.PLAY;
        UI.playPauseBtn.setAttribute('aria-label', playing ? '일시정지' : '재생');
    }
}

// --- 플레이어 바 ---

/** 목록과 재생 바에 지금 듣는 기사를 보인다 */
export function updateArticle() {
    const { playing } = state;
    const index = playing ? getArticleIndex() : -1;
    UI.podcastList.querySelectorAll('.article').forEach((li) => {
        const on = index >= 0 && li.closest('.podcast-item').dataset.id === playing.id && li.querySelector('.article-button').dataset.article === String(index);
        li.classList.toggle('playing', on);
    });
    if (playing) {
        UI.currentProgram.textContent = playing.items[index].title;
        UI.currentDate.textContent = `${formatDate(playing.dateISO)} · ${index + 1}/${playing.items.length}`;
    }
}

export function updateDateButtons() {
    const index = getPlayingIndex();
    UI.prevBtn.disabled = index < 0 || index === state.episodes.length - 1;
    UI.nextBtn.disabled = index <= 0;
}

export function showPlayerControls() {
    UI.playerControls.classList.add('active');
    updateArticle();
    updateDateButtons();
    document.body.style.paddingBottom = `calc(${UI.playerControls.offsetHeight + 30}px + env(safe-area-inset-bottom))`;
}

/** 버퍼링(로딩) 상태 표시 — 중앙 버튼에 스피너 */
export function setBuffering(isBuffering) {
    if (!UI.playPauseBtn) return;
    UI.playPauseBtn.classList.toggle('buffering', isBuffering);
    if (!isBuffering) {
        // 스피너 해제 후 현재 재생상태 아이콘 복원
        updateRowStates();
    }
}

/** 진행바/썸 위치 갱신 (0~1 비율). 드래그 중이 아닐 때만 시간 표시도 갱신 */
export function updateProgressUI(ratio, currentTime, duration) {
    const pct = Math.min(100, Math.max(0, ratio * 100));
    UI.progressFill.style.width = `${pct}%`;
    if (UI.progressThumb) UI.progressThumb.style.left = `${pct}%`;
    if (currentTime != null && duration != null) {
        UI.timeDisplay.textContent = `${formatTime(currentTime)} / ${formatTime(duration)}`;
    }
}

// --- 에러 ---

export function showError(message, retryFn) {
    UI.errorMessage.textContent = message;
    UI.error.style.display = 'flex';
    if (retryFn) {
        UI.errorRetry.style.display = 'inline-block';
        UI.errorRetry.onclick = retryFn;
    } else {
        UI.errorRetry.style.display = 'none';
        UI.errorRetry.onclick = null;
    }
}

export function clearError() {
    UI.error.style.display = 'none';
}

// --- 테마(다크모드) ---

/** 저장된 선택 > 시스템 설정 순으로 테마 적용 */
export function initTheme() {
    const saved = localStorage.getItem(CONFIG.THEME_KEY);
    if (saved === 'dark' || saved === 'light') {
        applyTheme(saved);
    } else {
        // 저장값 없으면 시스템 추종 (data-theme 미설정 → CSS의 prefers-color-scheme가 담당)
        document.documentElement.removeAttribute('data-theme');
        updateThemeButton(currentTheme());
    }
}

export function toggleTheme() {
    const next = currentTheme() === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    localStorage.setItem(CONFIG.THEME_KEY, next);
}

function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    updateThemeButton(theme);
    // theme-color 의 media 조건은 시스템 설정만 따르므로 수동 선택은 직접 덮어쓴다
    const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
    document.querySelectorAll('meta[name="theme-color"]').forEach((meta) => { meta.content = bg; });
}

/** 현재 유효 테마 (명시 설정 없으면 시스템 값) */
function currentTheme() {
    const attr = document.documentElement.getAttribute('data-theme');
    if (attr) return attr;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function updateThemeButton(theme) {
    if (!UI.themeBtn) return;
    UI.themeBtn.textContent = theme === 'dark' ? '☀️' : '🌙';
    UI.themeBtn.setAttribute('aria-label', theme === 'dark' ? '라이트 모드' : '다크 모드');
}

export function updateSpeedLabel() {
    UI.speedBtn.textContent = state.currentSpeed + 'x';
}
