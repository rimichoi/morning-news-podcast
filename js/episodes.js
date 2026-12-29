// 잠근 방송 목록과 음성을 받아 두고 푼다

import { CONFIG } from './config.js';
import { unseal } from './vault.js';

/**
 * @typedef {Object} Article
 * @property {string} title
 * @property {string} source
 * @property {string} url
 * @property {number} start 방송 안에서 시작하는 초
 * @property {boolean} solo 다른 언론사에서 확인하지 못한 기사
 */

/**
 * @typedef {Object} Episode
 * @property {string} id
 * @property {string} dateISO
 * @property {string} file
 * @property {number} duration
 * @property {Article[]} items
 */

const INDEX = 'index.enc';
const urlOf = (file) => CONFIG.EPISODES_BASE + file;
const openCache = () => caches.open(CONFIG.EPISODES_CACHE);

async function download(file) {
    // GitHub 이 5분 동안 옛 목록을 쓰게 하므로 매번 새것인지 묻는다
    const response = await fetch(urlOf(file), { cache: 'no-cache' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    await (await openCache()).put(urlOf(file), response.clone());
    return response.arrayBuffer();
}

async function stored(file) {
    return (await (await openCache()).match(urlOf(file)))?.arrayBuffer();
}

/** 잠긴 목록. 네트워크가 없으면 받아 둔 것 */
export async function fetchIndex() {
    try {
        return await download(INDEX);
    } catch (error) {
        const old = await stored(INDEX);
        if (old) return old;
        throw error;
    }
}

/** 최신 방송이 맨 앞인 목록 */
export async function loadEpisodes() {
    const { episodes } = JSON.parse(new TextDecoder().decode(await unseal(await fetchIndex())));
    return episodes.map((e) => ({ ...e, dateISO: `${e.id}T00:00:00` }));
}

/** @type {Map<string, Promise<string>>} 푼 음성의 Blob URL */
const audioUrls = new Map();

export function audioUrlFor({ file }) {
    if (!audioUrls.has(file)) {
        const url = (async () => {
            const sealed = (await stored(file)) ?? (await download(file));
            return URL.createObjectURL(new Blob([await unseal(sealed)], { type: 'audio/mpeg' }));
        })();
        url.catch(() => audioUrls.delete(file));
        audioUrls.set(file, url);
    }
    return audioUrls.get(file);
}

/** 쓰지 않는 음성을 메모리에서 내린다 */
export function releaseAudio(keep) {
    for (const [file, url] of audioUrls) {
        if (keep.some((episode) => episode?.file === file)) continue;
        audioUrls.delete(file);
        url.then(URL.revokeObjectURL, () => {});
    }
}

/** 목록에서 빠진 음성을 폰에서 지운다 */
export async function pruneStored(episodes) {
    const cache = await openCache();
    const wanted = new Set([INDEX, ...episodes.map((e) => e.file)].map((file) => new URL(urlOf(file), location.href).href));
    for (const request of await cache.keys()) {
        if (!wanted.has(request.url)) await cache.delete(request);
    }
}
