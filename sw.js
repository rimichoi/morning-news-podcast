const CACHE_NAME = 'morning-news-v16';
// js/config.js 의 EPISODES_CACHE. 받아 둔 방송이라 앱을 업데이트해도 지우지 않는다
const EPISODES_CACHE = 'episodes-v1';
const urlsToCache = [
    './',
    './index.html',
    './manifest.json',
    './icon.png',
    './icon-192.png',
    './icon-maskable.png',
    './icon-maskable-192.png',
    './styles.css',
    './js/app.js',
    './js/config.js',
    './js/util.js',
    './js/dom.js',
    './js/episodes.js',
    './js/vault.js',
    './js/store.js',
    './js/ui.js',
    './js/player.js'
];

self.addEventListener('install', (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            // HTTP 캐시(GitHub Pages max-age=600)에 남은 이전 배포본을 새 캐시에 담지 않게 한다
            .then((cache) => cache.addAll(urlsToCache.map((u) => new Request(u, { cache: 'reload' }))))
            .then(() => self.skipWaiting())
    );
});

function networkFirst(request) {
    return fetch(request)
        .then((response) => {
            // 유효한 기본/CORS 응답만 캐시 (opaque/부분응답 제외)
            if (response && response.status === 200 &&
                (response.type === 'basic' || response.type === 'cors')) {
                const clone = response.clone();
                caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
            }
            return response;
        })
        .catch(() => caches.match(request));
}

self.addEventListener('fetch', (event) => {
    const url = new URL(event.request.url);
    const isSameOrigin = url.origin === self.location.origin;

    // 앱 리소스(동일 출처): 네트워크 우선 + 캐시 폴백
    if (isSameOrigin) {
        event.respondWith(networkFirst(event.request));
        return;
    }

    // 그 외(잠근 방송, 글꼴)는 가로채지 않는다. 방송은 js/episodes.js 가 직접 받아 둔다.
});

// 오래된 캐시 정리 및 즉시 제어권 획득
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((cacheNames) => {
            return Promise.all(
                cacheNames.map((cacheName) => {
                    if (cacheName !== CACHE_NAME && cacheName !== EPISODES_CACHE) {
                        console.log('Deleting old cache:', cacheName);
                        return caches.delete(cacheName);
                    }
                })
            );
        }).then(() => self.clients.claim())
    );
});
