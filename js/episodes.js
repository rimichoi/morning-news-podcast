// 방송 목록 로드

import { CONFIG } from './config.js';

/**
 * @typedef {Object} Episode
 * @property {string} id
 * @property {string} title
 * @property {string} dateISO
 * @property {string} audioUrl
 */

/** 최신 방송이 맨 앞인 목록 */
export async function loadEpisodes() {
    const response = await fetch(`${CONFIG.EPISODES_BASE}index.json`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { episodes } = await response.json();
    return episodes.map((e) => ({
        id: e.id,
        title: `${e.items[0].title} 외 ${e.items.length - 1}건`,
        dateISO: `${e.id}T00:00:00`,
        audioUrl: CONFIG.EPISODES_BASE + e.file
    }));
}
