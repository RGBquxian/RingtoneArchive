'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.resolve(__dirname, '../../templates/catalog.js');
const source = fs.readFileSync(filename, 'utf8');
// 只在测试进程里替换闭包末尾的页面启动序列。所有待测函数均来自原模板。
const startup = source.lastIndexOf('\n  readHash();');
assert(startup > 0, 'catalog.js 启动位置已变更，请检查测试入口');
const script = new vm.Script(source.slice(0, startup) + [
  'playFile = capturePlay; notify = captureNotice;',
  'window.api = { S, FILE_BY_PKG, filtered, readHash, writeHash, flushHash,',
  '  getFilteredFiles, renderAnalysis, playPackage, exportCurrent, exportMarkdown, servicePost, audioUrl,',
  '  csvCell, mergePlanCsv, intakeManifestCsv, exportFavoritesCsv, qmExportCsv,',
  '  setQualityMark(key) { QM[key] = {mark: "keep"}; },',
  '  backupParse, backupMerge, backupReplace, bindBackupPanel,',
  '  intakeBuildManifest, intakeCommandsPs1, setService(data) { LOCAL_SERVICE_DATA = data; },',
  '  setBackup(parsed) { BK_PENDING = {parsed}; } };',
  '})();'
].join('\n'), {filename});

function fixture() {
  return {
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
        value: '', classList: {contains: () => false},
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
  const window = {CATALOG: fixture(), confirm: () => true, setTimeout, addEventListener() {}};
  script.runInNewContext({
    window, localStorage, location, fetch: options.fetch, URLSearchParams, Blob, setTimeout, clearTimeout() {},
    navigator: {}, document: {getElementById: element, createElement: element, body: {appendChild() {}, removeChild() {}}},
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
  window.api.FILE_BY_PKG.p0026 = rows;
  window.api.readHash();
  return {...window.api, catalog: window.CATALOG, rows, location, element, data, localStorage, downloads, played, notices};
}

module.exports = load;
