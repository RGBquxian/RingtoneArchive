'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.resolve(__dirname, '../../templates/catalog.js');
const source = fs.readFileSync(filename, 'utf8');
// 模板在 CommonJS 环境下导出内部函数并跳过 boot()；浏览器页面照常启动，不暴露任何全局 API。
const script = new vm.Script(source, {filename});

function fixture() {
  return {
    stats: {packages: 5},
    labels: {kind: {ringtone: '来电铃声', alarm: '闹钟音'}, src: {}, conf: {}},
    packages: [
      {id: 'a', name: 'P8', brand: '华为', y: 2015, kinds: {ringtone: 1}},
      {id: 'b', name: 'Galaxy', brand: '三星', y: 2014, kinds: {alarm: 1}},
      {id: 'c', name: 'Galaxy Note', brand: '三星', y: 2016, kinds: {ringtone: 2}},
      {id: 'd', name: 'Lumia', brand: '诺基亚', y: 2013, os_family: 'Windows Phone'},
      {id: 'p0026', name: 'DEXP', brand: 'DEXP', y: null, split: true}
    ],
    subpackages: [
      {id: 'p0026-s01', pkg: 'p0026', name: 'DEXP Larus S3', audio: 4},
      {id: 'p0026-s02', pkg: 'p0026', name: 'DEXP Larus C5', audio: 1}
    ]
  };
}

function load(hash = '', options = {}) {
  const elements = new Map();
  const data = new Map();
  const downloads = [], played = [], notices = [];
  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, {
        value: '', classList: {contains: () => false, remove() {}, add() {}, toggle() {}},
        appendChild() {},
        querySelector(selector) {
          return ['input', '.drawer-head h3', '.drawer-body'].includes(selector) ? element(selector) : null;
        },
        getAttribute(name) { return this[name] ?? null; },
        removeAttribute(name) { delete this[name]; },
        setAttribute(name, value) { this[name] = String(value); },
        addEventListener(type, listener) { this[type] = listener; },
        click() {}
      });
    }
    return elements.get(id);
  }
  const location = {protocol: 'file:', hostname: '', hash, pathname: '/catalog.html', search: '', ...options.location};
  const localStorage = {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: key => data.delete(key)
  };
  const setTimeout = () => 1;
  const window = {CATALOG: fixture(), fetch: options.fetch, confirm: () => true, setTimeout, scrollTo() {}, addEventListener() {}};
  const moduleObj = {exports: {}};
  script.runInNewContext({
    module: moduleObj,
    window, localStorage, location, fetch: options.fetch, URLSearchParams, Blob, setTimeout, clearTimeout() {},
    navigator: options.navigator || {}, document: {getElementById: element, querySelectorAll: selector => selector === '.archive-nav, .mobile-bottom-nav' && options.nav ? [options.nav] : [],
      querySelector: selector => selector === '#audio-player' ? options.audio :
        selector === '.mobile-bottom-nav' ? options.nav : null,
      createElement: tag => tag === 'script' ? {remove() {}} : element(tag),
      head: {appendChild: script => (options.onScript ? options.onScript(script, window) : undefined)}, body: {style: {}, appendChild() {}, removeChild() {}}},
    URL: {
      createObjectURL(blob) { downloads.push(blob); return 'blob:unit-test'; },
      revokeObjectURL() {}
    },
    history: {replaceState(_state, _title, link) { location.hash = new URL(link, 'file:///').hash; }},
    capturePlay: file => played.push(file),
    captureNotice: (message, kind) => notices.push({message, kind})
  });
  // 故意让另一子包的可播放文件排第一，以便复现串包。
  const rows = [
    {sp: 'p0026-s02', d: 'DEXP Larus C5/Alarm tones', n: 'LarusC5_2.mid', e: 'mid', s: 547},
    {sp: 'p0026-s01', d: 'DEXP Larus S3/Alarm tones', n: '00001.mp3', e: 'mp3', s: 100},
    {sp: 'p0026-s01', d: 'DEXP Larus S3/Alarm tones', n: '00002.mp3', e: 'mp3', s: 200},
    {sp: 'p0026-s01', d: 'DEXP Larus S3/Alarm tones', n: 'other.ogg', e: 'ogg', s: 150},
    {sp: 'p0026-s01', d: 'DEXP Larus S3/System', n: 'system.mp3', e: 'mp3', s: 110}
  ].map(f => ({p: 'p0026', ...f}));
  const api = moduleObj.exports;
  assert.ok(api && typeof api.readHash === 'function', 'catalog.js 未导出测试入口');
  api.FILE_BY_PKG.p0026 = rows;
  api.readHash();
  return {...api, catalog: window.CATALOG, rows, location, element, data, localStorage, downloads, played, notices};
}

module.exports = load;
