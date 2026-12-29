import { CONFIG } from './config.js';
import { unseal, isSealed } from './vault.js';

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
    const sealed = await response.arrayBuffer();
    if (!isSealed(sealed)) throw new Error('방송 파일이 아닙니다');
    return sealed;
}

async function store(file, sealed) {
    try {
        await (await openCache()).put(urlOf(file), new Response(sealed));
    } catch (error) {
        // 저장할 자리가 없어도 받은 것은 들을 수 있다
        console.warn('Store failed:', error);
    }
}

async function stored(file) {
    return (await (await openCache()).match(urlOf(file)))?.arrayBuffer();
}

export async function fetchIndex() {
    try {
        const sealed = await download(INDEX);
        await store(INDEX, sealed);
        return sealed;
    } catch (error) {
        const old = await stored(INDEX);
        if (old) return old;
        throw error;
    }
}

export async function loadEpisodes() {
    const { episodes } = JSON.parse(new TextDecoder().decode(await unseal(await fetchIndex())));
    return episodes.map((e) => ({ ...e, dateISO: `${e.id}T00:00:00` }));
}

/** @type {Map<string, Promise<string>>} 푼 음성의 Blob URL */
const audioUrls = new Map();

async function openAudio(file) {
    const old = await stored(file);
    if (old) {
        try {
            return await unseal(old);
        } catch (error) {
            console.warn('Stored audio is broken:', error);
        }
    }
    const sealed = await download(file);
    const audio = await unseal(sealed);
    await store(file, sealed);
    return audio;
}

export function audioUrlFor({ file }) {
    if (!audioUrls.has(file)) {
        const url = openAudio(file).then((audio) => URL.createObjectURL(new Blob([audio], { type: 'audio/mpeg' })));
        url.catch(() => audioUrls.delete(file));
        audioUrls.set(file, url);
    }
    return audioUrls.get(file);
}

export function releaseAudio(keep) {
    for (const [file, url] of audioUrls) {
        if (keep.some((episode) => episode?.file === file)) continue;
        audioUrls.delete(file);
        url.then(URL.revokeObjectURL, () => {});
    }
}

export async function pruneStored(episodes) {
    const cache = await openCache();
    const wanted = new Set([INDEX, ...episodes.map((e) => e.file)].map((file) => new URL(urlOf(file), location.href).href));
    for (const request of await cache.keys()) {
        if (!wanted.has(request.url)) await cache.delete(request);
    }
}
