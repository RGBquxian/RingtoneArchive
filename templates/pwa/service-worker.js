const CACHE_NAME = "ringtone-archive-shell-v11";
// 第 7 项（后续）：文件清单分片（files/pXXXX.js）运行时缓存上限。
// 1110 个分片合计约 16 MB，这里只保留最近写入的 480 个（约 6～7 MB），超出的按写入顺序淘汰最早的。
const FILES_CACHE_MAX = 480;
self.addEventListener("message", event => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});
const APP_SHELL = [
  "./",
  "./catalog.html",
  "./catalog_data.js",
  "./manifest.json",
  "./icon.svg",
  "./icon-192.png",
  "./icon-512.png",
  "./icon-maskable-512.png"
];

self.addEventListener("install", event => {
  // 第 31 步（清单第 12 项）：升级时不再在 install 里自动 skipWaiting，
  // 让新 SW 停在 waiting 状态，由页面提示「立即更新」后 postMessage SKIP_WAITING 再切换；
  // 首次安装没有旧 SW 接管，会照常直接激活并由 activate 里的 clients.claim() 接管。
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(APP_SHELL)));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});

function isFreshAsset(url) {
  return url.pathname.endsWith("/") || url.pathname.endsWith("/catalog.html") || url.pathname.endsWith("/catalog_data.js") || url.pathname.endsWith("/service-worker.js");
}

// 第 7 项（后续）：按包拆分的文件清单分片，例如 /index/files/p0035.js
function isFilesAsset(url) {
  return url.pathname.includes("/files/") && url.pathname.endsWith(".js");
}

function isCachedFileRequest(req) {
  try {
    return isFilesAsset(new URL(req.url));
  } catch (e) {
    return false;
  }
}

// 缓存键只用同源「路径」：忽略查询串，避免同一分片因 ?v= 之类的参数重复占位
function filesCacheKey(url) {
  return new Request(url.origin + url.pathname);
}

// 只淘汰 /files/ 分片，APP_SHELL 的页面与图标条目始终保留
function pruneFilesCache(cache) {
  return cache.keys().then(keys => {
    const fileKeys = keys.filter(isCachedFileRequest);
    const extra = fileKeys.length - FILES_CACHE_MAX;
    if (extra <= 0) return 0;
    return Promise.all(fileKeys.slice(0, extra).map(req => cache.delete(req))).then(() => extra);
  });
}

function filesCachePut(cache, request, response) {
  return cache.put(request, response).then(() => pruneFilesCache(cache)).catch(() => 0);
}

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  // 所有服务接口（含管理凭据和一次性配对链接）均不得进入离线缓存。
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/__")) return;
  if (isFilesAsset(url)) {
    // 第 7 项（后续）：文件清单分片走网络优先并写入运行时缓存；离线或请求失败时回退到已缓存的分片。
    // 网络优先保证目录重建后分片内容与 catalog_data.js 一致；从没访问过的包在离线下返回 503，由页面显示「文件清单加载失败」。
    const cacheKey = filesCacheKey(url);
    event.respondWith(fetch(request).then(response => {
      if (response && response.status === 200 && response.type === "basic") {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => filesCachePut(cache, cacheKey, copy));
      }
      return response;
    }).catch(() => caches.open(CACHE_NAME).then(cache => cache.match(cacheKey)).then(cached => cached || new Response("", { status: 503, statusText: "offline" }))));
    return;
  }
  if (isFreshAsset(url)) {
    // 页面与数据走网络优先：保证模板更新及时生效，离线时回退缓存
    event.respondWith(fetch(request).then(response => {
      if (response && response.status === 200) {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
      }
      return response;
    }).catch(() => caches.match(request).then(cached => cached || caches.match("./catalog.html"))));
    return;
  }
  event.respondWith(caches.match(request).then(cached => cached || fetch(request).then(response => {
    if (!response || response.status !== 200 || response.type === "opaque") return response;
    const copy = response.clone();
    caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
    return response;
  }).catch(() => caches.match("./catalog.html"))));
});
