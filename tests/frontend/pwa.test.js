'use strict';

// 用真实 Worker 源码驱动事件。内存缓存实现浏览器的整批提交和 Fetch 完整性检查。
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const template = fs.readFileSync(path.resolve(__dirname, '../../templates/pwa/service-worker.js'), 'utf8');
const scope = 'http://127.0.0.1:8765/index/';
const prefix = 'ringtone-archive:' + encodeURIComponent(scope) + ':';
const old = 'a'.repeat(24), next = 'b'.repeat(24);
const shard = 'files/p0026.js';
const shell = ['catalog.html', 'catalog_data.js', 'manifest.json', 'icon.svg',
               'icon-192.png', 'icon-512.png', 'icon-maskable-512.png'];
const sha = s => createHash('sha256').update(s).digest('base64');
const url = x => new URL(x.url || x, scope).href;
const versioned = (name, v) => name + '?v=' + v;

function site() {
  const stores = new Map();
  const state = {version: old, online: true, calls: [], claims: 0, missed: '', full: false};
  const body = (name, v) => name + ' ' + v;
  async function fetch(req) {
    const name = url(req).slice(scope.length).split('?')[0] || 'catalog.html';
    state.calls.push(name);
    if (!state.online || state.missed === name) throw Error('network interrupted');
    const value = body(name, state.version);
    if (req.integrity && 'sha256-' + sha(value) !== req.integrity) throw Error('integrity mismatch');
    return new Response(value, {headers: state.noStore ? {'Cache-Control': 'private, No-Store'} : {}});
  }
  const caches = {
    async keys() { return [...stores.keys()]; },
    async delete(key) { return stores.delete(key); },
    async match(req) {
      for (const cache of stores.values()) {
        const found = await cache.match(req);
        if (found) return found;
      }
    },
    async open(key) {
      if (!stores.has(key)) {
        const entries = new Map();
        stores.set(key, {
          async match(req) { return entries.get(url(req))?.clone(); },
          async put(req, response) {
            if (state.full) throw Error('quota');
            entries.set(url(req), response);
          },
          async delete(req) { return entries.delete(url(req)); },
          async keys() { return Array.from(entries.keys(), url => ({url})); },
          async addAll(requests) {
            const values = await Promise.all(requests.map(fetch));
            if (state.full) throw Error('quota');
            requests.forEach((req, i) => entries.set(url(req), values[i]));
          }
        });
      }
      return stores.get(key);
    }
  };
  function load(version) {
    const handlers = {};
    const names = [...shell, shard, 'files/p0065.js', 'name_index.js'];
    const digests = Object.fromEntries(names.map(name => [name, sha(body(name, version))]));
    const code = template.replace('__CATALOG_VERSION__', version)
      .replace('/*__ASSET_DIGESTS__*/{}', JSON.stringify(digests));
    const self = {
      registration: {scope}, location: new URL(scope),
      addEventListener(kind, cb) { handlers[kind] = cb; },
      clients: {async claim() { state.claims++; }},
      async skipWaiting() { state.skipped = true; }
    };
    vm.runInNewContext(code, {self, caches, fetch, URL, Request, Response}, {filename: 'service-worker.js'});
    async function fire(kind, fields) {
      let result;
      const pending = [];
      handlers[kind]({...fields, waitUntil(p) { pending.push(p); }, respondWith(p) { result = p; }});
      await Promise.all(pending);
      return result;
    }
    return {
      install: () => fire('install'), activate: () => fire('activate'),
      update: () => fire('message', {data: {type: 'SKIP_WAITING'}}),
      get: (name, opt = {}) => fire('fetch', {request: {
        url: url(name), method: 'GET', mode: 'same-origin', headers: new Headers(), ...opt
      }})
    };
  }
  const first = load(old);
  return {state, caches, first, load, async start() { await first.install(); await first.activate(); }};
}

module.exports = {
  async 'PWA loader versions and verifies HTTP scripts; missing payload is retried on reconnect'() {
    const scripts = [];
    const ui = require('./harness')('', {
      location: {protocol: 'http:'}, onScript: script => scripts.push(script)
    });
    ui.catalog.cache_version = old;
    ui.catalog.shard_integrity = {p0065: 'demo'};
    let result;
    const request = () => ui.filesFor('p0065', rows => { result = rows; });
    request();
    assert.equal(scripts[0].src, versioned('files/p0065.js', old));
    assert.equal(scripts[0].integrity, 'sha256-demo');
    scripts[0].onload();
    assert.equal(result.length, 0);
    assert.equal(ui.FILE_BY_PKG.p0065, undefined);
    ui.retryFailedParts();
    request();
    assert.equal(scripts.length, 2);
    ui.setFilePart('p0065', [{p: 'p0065'}]);
    scripts[1].onload();
    assert.equal(result[0].p, 'p0065');
  },
  async 'PWA local file double click still uses plain script paths'() {
    const scripts = [];
    const ui = require('./harness')('', {onScript: script => scripts.push(script)});
    ui.catalog.cache_version = old;
    ui.catalog.shard_integrity = {p0065: 'demo'};
    ui.filesFor('p0065', () => {});
    assert.equal(scripts[0].src, 'files/p0065.js');
    assert.equal(scripts[0].integrity, undefined);
    scripts[0].onerror();
  },
  async 'PWA only removes this scope’s old catalog cache'() {
    const {caches, start} = site();
    const preserved = ['other-app', 'ringtone-archive:' + encodeURIComponent(scope + 'other/') + ':' + next,
                       'ringtone-archive-shell-v11-custom', prefix + 'custom'];
    for (const key of [...preserved, prefix + next, 'ringtone-archive-shell-v11']) await caches.open(key);
    await start();
    assert.deepEqual((await caches.keys()).sort(), [...preserved, prefix + old].sort());
  },
  async 'PWA interrupted update leaves old offline shell and shard usable, then retries'() {
    const {state, first, load, start, caches} = site();
    await start();
    assert.equal(await (await first.get(versioned(shard, old))).text(), shard + ' ' + old);
    const second = load(next);
    state.version = next;
    state.missed = 'icon.svg';
    await assert.rejects(second.install());
    assert.equal(state.claims, 1);
    state.online = false;
    assert.equal(await (await first.get('./', {mode: 'navigate'})).text(), 'catalog.html ' + old);
    assert.equal(await (await first.get(versioned(shard, old))).text(), shard + ' ' + old);
    assert.equal((await (await caches.open(prefix + next)).keys()).length, 0);
    state.online = true;
    state.missed = '';
    await second.install();
    assert.equal(state.claims, 1);
    assert.ok((await caches.keys()).includes(prefix + old));
    assert.ok(!state.skipped);
    await second.update();
    assert.ok(state.skipped);
    await second.activate();
    assert.equal(state.claims, 2);
    assert.ok(!(await caches.keys()).includes(prefix + old));
    state.online = false;
    assert.equal((await second.get(versioned(shard, next))).status, 503);
    assert.equal(await (await second.get(versioned('catalog_data.js', next))).text(), 'catalog_data.js ' + next);
    state.online = true;
    assert.equal(await (await second.get(versioned(shard, next))).text(), shard + ' ' + next);
    state.online = false;
    assert.equal(await (await second.get(versioned(shard, next))).text(), shard + ' ' + next);
  },
  async 'PWA rejects stale URLs and refuses changed bytes even under an old URL'() {
    const {state, first, load, start} = site();
    await start();
    await assert.rejects(load(next).install());
    for (const name of [shard, 'catalog_data.js', 'name_index.js']) {
      assert.equal((await first.get(versioned(name, next))).status, 409);
      assert.equal((await first.get(name)).status, 409);
    }
    assert.equal((await first.get(versioned('files/p9999.js', old))).status, 404);
    state.version = next;
    assert.equal((await first.get(versioned(shard, old))).status, 503);
    state.online = false;
    assert.equal((await first.get(versioned(shard, old))).status, 503);
    assert.equal(await (await first.get('catalog.html', {mode: 'navigate'})).text(), 'catalog.html ' + old);
  },
  async 'PWA does not persist paired file lists or filename indexes marked no-store'() {
    const {state, first, start} = site();
    await start();
    state.noStore = true;
    const urls = [shard, 'name_index.js'].map(name => versioned(name, old));
    for (const url of urls) assert.equal((await first.get(url)).status, 200);
    state.online = false;
    for (const url of urls) assert.equal((await first.get(url)).status, 503);
  },
  async 'PWA caches optional filename index on demand under the current version and serves it offline'() {
    const {state, first, start} = site();
    await start();
    assert.equal((await first.get('name_index.js')).status, 409);
    assert.equal((await first.get(versioned('name_index.js', next))).status, 409);
    assert.equal((await first.get(versioned('name_index.js', old))).status, 200);
    assert.equal(await (await first.get(versioned('name_index.js', old))).text(), 'name_index.js ' + old);
    state.online = false;
    assert.equal(await (await first.get(versioned('name_index.js', old))).text(), 'name_index.js ' + old);
    assert.equal((await first.get('name_index.js')).status, 409);
  },
  async 'PWA bypasses APIs, external URLs, Range and arbitrary resources; only navigations get HTML'() {
    const {state, first, start, caches} = site();
    await start();
    const count = state.calls.length;
    for (const name of ['/__status', '/__audio?file=x', '/__pair?ticket=x', '/__stop', '__status',
                        '/other/files/p0026.js', 'https://example.org/index/catalog.html',
                        'catalog.html', 'private.json', 'service-worker.js']) {
      assert.equal(await first.get(name), undefined, name);
    }
    assert.equal(await first.get('manifest.json', {method: 'POST'}), undefined);
    assert.equal(await first.get(versioned(shard, old), {headers: new Headers({Range: 'bytes=0-8'})}), undefined);
    assert.equal(state.calls.length, count);
    assert.equal((await (await caches.open(prefix + old)).keys()).length, shell.length);
    state.online = false;
    for (const name of ['./', 'catalog.html?launch=1']) {
      assert.equal(await (await first.get(name, {mode: 'navigate'})).text(), 'catalog.html ' + old);
    }
    assert.equal(await first.get('unknown.js'), undefined);
    assert.equal((await first.get('covers/brand-demo.webp')).status, 503);
    await (await caches.open(prefix + old)).delete(versioned('catalog_data.js', old));
    const missing = await first.get(versioned('catalog_data.js', old));
    assert.equal(missing.status, 503);
    assert.equal(await missing.text(), '');
  },
  async 'PWA offline missing file list explains uncached state and retries on reload'() {
    const scripts = [];
    const ui = require('./harness')('', {onScript: script => scripts.push(script), navigator: {onLine: false}});
    ui.catalog.cache_version = old;
    ui.catalog.shard_integrity = {p0065: 'demo'};
    let rows = null;
    ui.filesFor('p0065', result => { rows = result; });
    assert.equal(scripts.length, 1);
    scripts[0].onerror();
    assert.equal(rows.length, 0);
    assert.match(ui.notices.map(n => n.message).join(' | '), /尚未缓存|离线/);
    ui.retryFailedParts();
    ui.filesFor('p0065', result => { rows = result; });
    assert.equal(scripts.length, 2);
    ui.setFilePart('p0065', [{p: 'p0065', n: 'a.mp3'}]);
    scripts[1].onload();
    assert.equal(rows[0].n, 'a.mp3');
  },
  async 'PWA partition eviction caps file lists at 480, keeps shell, tolerates quota errors'() {
    const {caches, state, first, start} = site();
    await start();
    const cache = await caches.open(prefix + old);
    for (let i = 1000; i < 1480; i++) await cache.put(versioned('files/p' + i + '.js', old), new Response('x'));
    assert.equal((await first.get(versioned(shard, old))).status, 200);
    assert.equal((await cache.keys()).length, 480 + shell.length);
    assert.equal(await cache.match(versioned('files/p1000.js', old)), undefined);
    assert.ok(await cache.match('catalog.html'));
    state.full = true;
    const key = versioned('files/p0065.js', old);
    assert.equal((await first.get(key)).status, 200);
    state.online = false;
    assert.equal((await first.get(key)).status, 503);
  }
};
