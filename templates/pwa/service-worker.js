// build_catalog.py 根据实际发布的字节注入版本和 SHA-256。
const VERSION = "__CATALOG_VERSION__";
const DIGESTS = /*__ASSET_DIGESTS__*/{};
const SCOPE = new URL(self.registration.scope);
const PREFIX = "ringtone-archive:" + encodeURIComponent(SCOPE.href) + ":";
const CACHE_NAME = PREFIX + VERSION;
const FILES_CACHE_MAX = 480;
const SHELL = ["catalog.html", "catalog_data.js", "manifest.json", "icon.svg",
               "icon-192.png", "icon-512.png", "icon-maskable-512.png"];
const SHARD = /^files\/p[0-9]{4,}\.js$/;
const COVER = /^covers\/(?:brand|family|kind)-[a-z0-9]+(?:-[a-z0-9]+)*\.webp$/;

function keyFor(name) {
  const url = new URL(name, SCOPE);
  if (name === "catalog_data.js" || name === "name_index.js" || SHARD.test(name)) url.searchParams.set("v", VERSION);
  return url.href;
}

function unavailable(status = 503) {
  return new Response("", {status, headers: {"Cache-Control": "no-store"}});
}

function checkedRequest(name) {
  // 即使站点已换版，旧页面也不能把新分片缓存到旧目录。
  if (!DIGESTS[name]) throw new Error("Missing asset digest: " + name);
  return new Request(keyFor(name), {cache: "no-store", mode: "same-origin",
                                    redirect: "error", integrity: "sha256-" + DIGESTS[name]});
}

self.addEventListener("install", event => {
  // addAll 整批写入。下载中断或摘要不符会使安装失败，原活动版本继续工作。
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(SHELL.map(checkedRequest))));
});

self.addEventListener("message", event => {
  if (event.data && event.data.type === "SKIP_WAITING") event.waitUntil(self.skipWaiting());
});

function superseded(key) {
  if (SCOPE.pathname === "/index/" && key === "ringtone-archive-shell-v11") return true;
  return key !== CACHE_NAME && key.startsWith(PREFIX) && /^[0-9a-f]{24}$/.test(key.slice(PREFIX.length));
}

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    const installed = await Promise.all(SHELL.map(name => cache.match(keyFor(name))));
    if (installed.some(value => !value)) throw new Error("Incomplete catalog shell");
    const keys = await caches.keys();
    await Promise.all(keys.filter(superseded).map(key => caches.delete(key)));
    await self.clients.claim();
  })());
});

async function prune(cache) {
  const files = (await cache.keys()).filter(req => {
    const path = new URL(req.url).pathname;
    return path.startsWith(SCOPE.pathname) && SHARD.test(path.slice(SCOPE.pathname.length));
  });
  const excess = files.length - FILES_CACHE_MAX;
  if (excess > 0) await Promise.all(files.slice(0, excess).map(req => cache.delete(req)));
}

async function asset(name) {
  const key = keyFor(name);
  let cache;
  try {
    cache = await caches.open(CACHE_NAME);
    const saved = await cache.match(key);
    if (saved) return saved;
  } catch (_) { /* 存储不可用时仍可联网读取。 */ }
  try {
    const request = COVER.test(name) ? new Request(key, {redirect: "error", mode: "same-origin"})
                                    : checkedRequest(name);
    const response = await fetch(request);
    // Cache Storage 不会自动执行 HTTP 的 no-store，不能留存配对后取得的私有数据。
    const noStore = (response.headers.get("Cache-Control") || "").split(",")
      .some(value => value.trim().toLowerCase() === "no-store");
    if (cache && !noStore && response.status === 200 && response.type !== "opaque") {
      try {
        await cache.put(key, response.clone());
        if (SHARD.test(name)) await prune(cache);
      } catch (_) { /* 配额不足时仍返回已取得的响应。 */ }
    }
    return response;
  } catch (_) {
    return unavailable();
  }
}

self.addEventListener("fetch", event => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== SCOPE.origin || url.pathname.startsWith("/__") ||
      !url.pathname.startsWith(SCOPE.pathname) || req.headers.has("Range")) return;
  const name = url.pathname.slice(SCOPE.pathname.length);
  if (req.mode === "navigate" && (!name || name === "catalog.html")) {
    event.respondWith(asset("catalog.html"));
    return;
  }
  if (name === "catalog_data.js" || name === "name_index.js" || SHARD.test(name)) {
    if (url.searchParams.get("v") !== VERSION) {
      event.respondWith(Promise.resolve(unavailable(409)));
      return;
    }
    if (!DIGESTS[name]) {
      event.respondWith(Promise.resolve(unavailable(404)));
      return;
    }
  } else if (!(SHELL.includes(name) && name !== "catalog.html") && !COVER.test(name)) {
    return;
  }
  event.respondWith(asset(name));
});
