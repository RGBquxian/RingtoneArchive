'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

const previousFiles = {filePkg: 'p0026-s01', fileQ: 'old', fileScope: 'path', filePage: 3,
  fileExt: 'mp3', fileQm: 'keep', fileMin: 100, fileMax: 900};

function pendingFileView(online = true) {
  const scripts = [];
  const t = load('', {navigator: {onLine: online}, onScript: script => scripts.push(script)});
  Object.assign(t.S, previousFiles, {page: 3, pageSize: 1});
  assert.equal(t.fileHitTarget('b', 'alarm'), true);
  Object.assign(t.S, {detailReturn: 'b', fileFocusRow: 2});
  t.renderAnalysis();
  assert.equal(scripts.length, 1);
  return {t, script: scripts[0]};
}

function assertRestored(t) {
  assert.equal(t.S.filePrev, null);
  for (const [key, expected] of Object.entries(previousFiles)) assert.equal(t.S[key], expected, key);
  assert.equal(t.S.fileFocusRow, null);
  assert.equal(t.S.detailReturn, '');
}

module.exports = {
  'file exit: bottom navigation restores a pending search even when the script finishes late'() {
    const {t, script} = pendingFileView();
    t.handleArchiveNavigation('files');
    assertRestored(t);
    assert.equal(t.S.page, 3);
    t.setFilePart('b', []);
    script.onload();
    assert.equal(t.S.analysis, '');
    assertRestored(t);
  },
  'file exit: switching to the list from a failed shard restores the original filters'() {
    const {t, script} = pendingFileView();
    script.onerror();
    t.handleArchiveNavigation('all');
    assertRestored(t);
    assert.equal(t.S.page, 3);
  },
  'file exit: both failed and offline states keep retry, list and detail actions'() {
    for (const online of [true, false]) {
      const {t, script} = pendingFileView(online);
      assert.match(t.element('file-panel').innerHTML, /正在加载文件清单/);
      script.onerror();
      const html = t.element('file-panel').innerHTML;
      assert.match(html, /id="file-retry"/);
      assert.match(html, /id="file-back-list"/);
      assert.match(html, /id="file-back-detail"/);
      t.element('file-back-list').onclick();
      assertRestored(t);
      assert.equal(t.S.analysis, '');
    }
  },
  'file exit: switching to the queue while loading does not get overwritten by a late failure'() {
    const {t, script} = pendingFileView();
    t.handleArchiveNavigation('playlist');
    const panel = t.element('file-panel');
    const html = panel.innerHTML;
    script.onerror();
    assertRestored(t);
    assert.equal(t.S.playlistOnly, true);
    assert.equal(panel.hidden, false);
    assert.equal(panel.innerHTML, html);
  },
  'file exit: leaving a loaded result restores the last file browser page and scope'() {
    const t = load();
    Object.assign(t.S, previousFiles);
    t.fileHitTarget('p0026', '00001');
    t.renderAnalysis();
    assert.match(t.element('file-panel').innerHTML, /id="file-results"/);
    t.handleArchiveNavigation('files');
    assertRestored(t);
  },
  'search: year ranges, quoted fields and combined filters'() {
    const t = load();
    function ids(q) {
      t.S.q = q;
      return Array.from(t.filtered(), item => item.id).sort();
    }
    for (const q of ['年份:2014 - 2016', '年份:2014-2016', 'year：2016 ～ 2014']) {
      assert.deepEqual(ids(q), ['a', 'b', 'c'], q);
    }
    assert.deepEqual(ids('品牌:华为 年份:2015'), ['a']);
    assert.deepEqual(ids('品牌:华为 年份:2016'), []);
    assert.deepEqual(ids('家族:"Windows Phone"'), ['d']);
  },

  'search: pinyin initials and full names'() {
    const t = load();
    for (const q of ['类型:ldls', '类型:铃声', '类型:laidianlingsheng']) {
      t.S.q = q;
      assert.deepEqual(Array.from(t.filtered(), it => it.id).sort(), ['a', 'c'], q);
    }
    for (const q of ['品牌:sanxing', '品牌:sx', '品牌:三星']) {
      t.S.q = q;
      assert.deepEqual(Array.from(t.filtered(), it => it.id).sort(), ['b', 'c'], q);
    }
  },

  'sort: unknown years last in both directions'() {
    const t = load();
    for (const order of ['asc', 'desc']) {
      t.S.sort = 'system-year-' + order;
      const years = Array.from(t.filtered(), row => row.y ?? null);
      const expected = [2013, 2014, 2015, 2016];
      if (order === 'desc') expected.reverse();
      assert.deepEqual(years, [...expected, null, null, null]);
    }
  },

  'URL: invalid sizes fall back to 48, valid sizes survive'() {
    for (const size of ['0', '-1', '24x', '1.5', 'Infinity', '400', '24', '48', '96', '200']) {
      const t = load('#size=' + size);
      const expected = ['24', '48', '96', '200'].includes(size) ? Number(size) : 48;
      assert.equal(t.S.pageSize, expected, size);
      assert.equal(t.element('page-size').value, String(expected));
      assert(Number.isFinite(Math.ceil(t.filtered().length / t.S.pageSize)));
    }
  },

  'URL: shareable filters round-trip into a fresh page'() {
    const t = load();
    const fields = {
      q: '华为', view: 'pkg', brand: '华为', family: 'Android', kind: 'ringtone', alpha: 'P',
      sort: 'system-year-desc', page: 2, pageSize: 96, yFrom: 2014, yTo: 2016, dupOnly: true
    };
    Object.assign(t.S, fields);
    const sets = {src: ['explicit'], conf: ['high'], gran: ['package'], qmFilter: ['pending', 'confirmed']};
    for (const [key, values] of Object.entries(sets)) values.forEach(v => t.S[key].add(v));
    t.writeHash();
    t.flushHash();
    const restored = load(t.location.hash).S;
    for (const [key, value] of Object.entries(fields)) assert.equal(restored[key], value, key);
    for (const [key, values] of Object.entries(sets)) assert.deepEqual([...restored[key]], values, key);
  },

  async 'search: schema 2 index distinguishes package and subpackage ownership'() {
    const index = {schema: 2, owners: ['a', 'b', 'p0026', 'p0026-s01', 'p0026-s02'], entries: [
      [0, 'alarm_one.mp3'], [0, 'Alarm_Two.ogg'], [1, 'galaxy_ring.mp3'],
      [2, 'boom_alarm.wav'], [3, 'larus_alarm.wav'], [4, 'c5_alarm.wav'], [4, 'other.wav']
    ]};
    const loaded = [];
    const t = load('', {onScript(script, win) { loaded.push(script.src); win.CATALOG_NAME_INDEX = index; script.onload(); }});
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    const ids = () => Array.from(t.filtered(), it => it.id).sort();
    // p0026 自身 1 条 + 两个子包各 1 条：整包与子包卡片都在，但各自计数独立。
    assert.deepEqual(ids(), ['a', 'p0026', 'p0026-s01', 'p0026-s02']);
    assert.deepEqual(loaded, ['name_index.js']);
    await t.nameSearchLoad();
    assert.equal(loaded.length, 1);
    const status = t.nameSearchStatus();
    assert.equal(status.loaded, true);
    assert.equal(status.hits.totalFiles, 5);
    assert.equal(status.hits.pkgCount, 2);
    assert.equal(status.hits.subCount, 2);
    assert.equal(status.hits.pkgHits.p0026.count, 3);
    assert.equal(status.hits.ownerHits['p0026-s01'].count, 1);
    assert.deepEqual(Array.from(status.hits.pkgHits.a.samples, s => s.name), ['alarm_one.mp3', 'Alarm_Two.ogg']);
    assert.deepEqual(Array.from(status.hits.pkgHits.p0026.samples, s => [s.name, s.row, s.owner]), [
      ['boom_alarm.wav', 0, 'p0026'], ['larus_alarm.wav', 1, 'p0026-s01'], ['c5_alarm.wav', 2, 'p0026-s02']
    ]);
    // 子包不继承父包命中：两个词只命中 p0026 自己的 boom_alarm.wav，子包不应出现。
    t.S.q = 'alarm boom';
    assert.deepEqual(ids(), ['p0026']);
    t.S.q = 'notfound';
    assert.equal(t.filtered().length, 0);
    t.S.fileSearch = false;
    t.S.q = 'Galaxy';
    assert.deepEqual(ids(), ['b', 'c']);
  },

  async 'search: schema 1 index only shows whole-package hits'() {
    const index = {schema: 1, packages: ['a', 'p0026'], entries: [[0, 'alarm.wav'], [1, 'alarm_two.wav']]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    await t.nameSearchLoad();
    Object.assign(t.S, {fileSearch: true, q: 'alarm'});
    assert.deepEqual(Array.from(t.filtered(), it => it.id).sort(), ['a', 'p0026']);
    assert.equal(t.nameSearchStatus().hits.pkgHits.p0026.count, 1);
    assert.equal(t.fileHitRows().length, 2);
    assert.deepEqual(Array.from(t.fileHitRows()[0]), ['a', 'P8', '华为', 'alarm.wav', '', '', '']);
  },

  async 'search: filename load failure allows a real retry and recovers'() {
    let attempts = 0;
    const index = {schema: 2, owners: ['a', 'p0026', 'p0026-s01'], entries: [
      [0, 'alarm.mp3'], [1, 'alarm_pkg.mp3'], [2, 'alarm_sub.mp3']
    ]};
    const t = load('', {onScript(el, win) {
      attempts++;
      if (attempts === 1) Promise.resolve().then(() => el.onerror && el.onerror());
      else { win.CATALOG_NAME_INDEX = index; el.onload(); }
    }});
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    await assert.rejects(t.nameSearchLoad());
    assert.equal(t.nameSearchStatus().error, '文件名索引加载失败');
    t.nameSearchRetry();
    await t.nameSearchLoad();
    assert.equal(t.nameSearchStatus().loaded, true);
    assert.deepEqual(Array.from(t.filtered(), it => it.id).sort(), ['a', 'p0026', 'p0026-s01']);
    assert.equal(t.nameSearchStatus().hits.totalFiles, 3);
  },

  async 'search: invalid payload or mismatched catalog metadata is rejected atomically'() {
    const make = entries => ({schema: 2, owners: ['p0026', 'p0026-s01'], entries});
    const scripts = [];
    let payload = make([[0, 'alarm.mp3']]);
    const t = load('', {
      location: {protocol: 'http:'},
      fetch: async () => ({status: 200}),
      onScript(el, win) { scripts.push(el); win.CATALOG_NAME_INDEX = payload; el.onload(); }
    });
    t.catalog.cache_version = 'v-demo';
    t.catalog.name_index = {schema: 2, owners: 2, rows: 2, integrity: 'demo-digest'};
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    // 行数与目录元数据不符：整个载荷被拒绝，索引保持未加载。
    await assert.rejects(t.nameSearchLoad(), /版本不匹配/);
    assert.equal(t.nameSearchStatus().loaded, false);
    payload = make([[0, 'alarm.mp3'], [1, 'alarm_sub.mp3']]);
    t.nameSearchRetry();
    await t.nameSearchLoad();
    assert.equal(t.nameSearchStatus().loaded, true);
    assert.deepEqual(scripts.map(s => s.src), ['name_index.js?v=v-demo', 'name_index.js?v=v-demo']);
    assert.deepEqual(scripts.map(s => s.integrity), ['sha256-demo-digest', 'sha256-demo-digest']);
    // 归属下标越界、非法子包、重复归属同样拒绝。
    for (const bad of [
      make([[5, 'x.mp3']]),
      {schema: 2, owners: ['p0026'], entries: [[0, 'x.mp3'], [1, 'bad.mp3']]},
      {schema: 2, owners: ['p0026', 'p0026'], entries: [[0, 'x.mp3']]},
      {schema: 2, owners: ['p0026', 'p0026-s99'], entries: [[1, 'x.mp3']]},
      {schema: 2, owners: ['p0026', 'p0026-s01'], entries: [[0, ''], [0, 'y']]}
    ]) {
      assert.throws(() => t.nameIndexNormalize(bad));
    }
  },

  async 'search: stale page gets a clear update message when the worker answers 409'() {
    let script = null;
    const t = load('', {
      location: {protocol: 'http:'},
      fetch: async () => ({status: 409}),
      onScript(el) { script = el; Promise.resolve().then(() => el.onerror && el.onerror()); }
    });
    t.catalog.cache_version = 'v-old';
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    await assert.rejects(t.nameSearchLoad(), /目录已更新/);
    assert.equal(script.src, 'name_index.js?v=v-old');
    assert.equal(t.nameSearchStatus().error, '目录已更新，请刷新页面后继续');
    assert.equal(t.nameSearchStatus().loaded, false);
  },

  'search: filename hit opens file browser in name-only scope and clears stale file filters'() {
    const t = load();
    Object.assign(t.S, {filePkg: 'p0026', fileQ: 'old', fileScope: 'path', filePage: 3,
      fileExt: 'mp3', fileQm: 'keep', fileMin: 100, fileMax: 900, page: 4});
    t.S.q = '  00001 ';
    assert.equal(t.fileHitTarget('p0026'), true);
    assert.equal(t.S.analysis, 'files');
    assert.equal(t.S.filePkg, 'p0026');
    assert.equal(t.S.fileQ, '00001');
    assert.equal(t.S.fileScope, 'name');
    assert.equal(t.S.fileExt, '');
    assert.equal(t.S.fileQm, '');
    assert.equal(t.S.fileMin, null);
    assert.equal(t.S.fileMax, null);
    assert.equal(t.S.filePage, 1);
    assert.equal(t.S.page, 4);
    assert.deepEqual(Array.from(t.getFilteredFiles(), r => r.n), ['00001.mp3']);
    // 仅文件名：目录 Alarm tones 不再让任何文件因“alarm”进入结果。
    t.S.fileQ = 'alarm';
    assert.deepEqual(Array.from(t.getFilteredFiles(), r => r.n), []);
    // 显式切回“文件名或目录”才恢复目录匹配。
    t.S.fileScope = 'path';
    assert.deepEqual(Array.from(t.getFilteredFiles(), r => r.n).sort(),
      ['00001.mp3', '00002.mp3', 'LarusC5_2.mid', 'other.ogg']);
    t.S.fileScope = 'name';
    t.S.fileQ = 'alarm 00001';
    t.restoreFilePrev();
    assert.equal(t.S.filePkg, 'p0026');
    assert.equal(t.S.fileQ, 'old');
    assert.equal(t.S.fileScope, 'path');
    assert.equal(t.S.filePage, 3);
    assert.equal(t.S.fileExt, 'mp3');
    assert.equal(t.S.fileQm, 'keep');
    assert.equal(t.S.fileMin, 100);
    assert.equal(t.S.fileMax, 900);
    // 子包也可以作为文件名命中入口，只显示该子包的文件。
    assert.equal(t.fileHitTarget('p0026-s01'), true);
    assert.equal(t.S.filePkg, 'p0026-s01');
    assert.equal(t.fileHitTarget('missing'), false);
    assert.equal(t.S.filePkg, 'p0026-s01');
  },

  'search: file matching helper shares filename terms with global search'() {
    const t = load();
    const row = t.rows.find(r => r.n === 'other.ogg');
    assert.equal(t.fileMatchesQuery(row, '  ALARM   other ', 'name'), false); // 目录不参与
    assert.equal(t.fileMatchesQuery(row, 'other OGG', 'name'), true);         // 扩展名来自含后缀的 n
    assert.equal(t.fileMatchesQuery(row, 'alarm other', 'name'), false);      // 不同词不能跨目录/文件名拼
    assert.equal(t.fileMatchesQuery(row, 'alarm other', 'path'), true);
    assert.deepEqual(Array.from(t.fileQueryTerms('  A   b ')), ['a', 'b']);
  },

  'help: documents filename search and its offline note'() {
    const t = load();
    const html = t.helpBodyHtml();
    assert.ok(html.includes('文件名搜索'));
    assert.ok(html.includes('130,107'));
    assert.ok(html.includes('name_index') || html.includes('按需加载'));
    assert.ok(html.includes('alarm cloud'));
  },

  'search: filename hits CSV follows visible cards with subpackage, row and version columns'() {
    const index = {schema: 2, owners: ['a', 'p0026', 'p0026-s01'], entries: [
      [0, 'alarm_one.mp3'], [0, 'Alarm_Two.ogg'],
      [1, 'boom_alarm.wav'], [2, 'larus_alarm.wav']
    ]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    t.catalog.cache_version = 'v-csv';
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    t.filtered();
    const rows = Array.from(t.fileHitRows(), row => Array.from(row));
    assert.deepEqual(rows, [
      ['a', 'P8', '华为', 'alarm_one.mp3', '', '0', 'v-csv'],
      ['a', 'P8', '华为', 'Alarm_Two.ogg', '', '1', 'v-csv'],
      ['p0026', 'DEXP', 'DEXP', 'boom_alarm.wav', '', '0', 'v-csv'],
      ['p0026', 'DEXP', 'DEXP', 'larus_alarm.wav', 'p0026-s01', '1', 'v-csv']
    ]);
    const csv = t.fileHitsCsv();
    assert.ok(csv.startsWith('\ufeff"package","package_name","brand","file_name","subpackage","package_row","catalog_version"'));
    assert.ok(csv.includes('"a","P8","华为","alarm_one.mp3","","0","v-csv"'));
    // 父子的同一行只出现一次。
    assert.equal(t.filtered().length, 3);
    t.S.q = 'zzz';
    assert.equal(Array.from(t.fileHitRows()).length, 0);
    t.S.fileSearch = false;
    assert.equal(Array.from(t.fileHitRows()).length, 0);
  },

  async 'readonly: LAN and offline views block local-only tools while localhost stays admin'() {
    const lan = load('', {location: {protocol: 'http:', hostname: '192.168.1.50', port: '8765'}});
    assert.equal(lan.isReadonlyView(), true);
    for (const action of ['intake', 'backup', 'overlap']) {
      lan.notices.length = 0;
      lan.handleArchiveNavigation(action);
      assert.equal(lan.S.analysis, '');
      assert.match(lan.notices.at(-1).message, /只读访问/);
    }
    // 拖拽入库最终都走 intakeAddFiles：只读视图下同样被拦截（防止拖到页面空白处绕过导航守卫）。
    lan.notices.length = 0;
    await lan.intakeAddFiles([]);
    assert.equal(lan.S.analysis, '');
    assert.match(lan.notices.at(-1).message, /只读访问/);
    const offline = load('');
    assert.equal(offline.isReadonlyView(), true);
    const local = load('', {location: {protocol: 'http:', hostname: '127.0.0.1', port: '8765'}});
    assert.equal(local.isReadonlyView(), false);
  },

  async 'search: direct CSV builder matches row-based escaping and export output'() {
    const index = {schema: 2, owners: ['a', 'b', 'p0026', 'p0026-s01'], entries: [
      [0, 'Alarm, "quoted".mp3'], [1, '=SUM(A1) alarm.wav'], [2, 'alarm_plain.ogg'], [3, 'sub_alarm.mp3']
    ]};
    const t = load('#q=alarm&fs=1&sort=id', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    await t.nameSearchLoad();
    const rows = Array.from(t.fileHitRows(), row => Array.from(row));
    const header = ['package', 'package_name', 'brand', 'file_name', 'subpackage', 'package_row', 'catalog_version'];
    const expected = '\ufeff' + [header].concat(rows).map(row => row.map(t.csvCell).join(',')).join('\r\n');
    assert.equal(t.fileHitsCsv(), expected);
    t.exportFileHits();
    assert.equal(t.downloads.length, 1);
    // Node 的 Blob.text() 按 UTF-8 解码会去掉开头 BOM；用字节数确认 BOM 已写入下载内容。
    assert.equal(t.downloads[0].size, Buffer.byteLength(expected, 'utf8'));
    assert.equal(await t.downloads[0].text(), expected.slice(1));
    // 逐行结构与 fileHitRows 完全一致；父包与子包对同一行只计一次。
    assert.equal(rows.length, 4);
    assert.deepEqual(rows.map(r => [r[0], r[4], r[5]]), [
      ['a', '', '0'], ['b', '', '0'], ['p0026', '', '0'], ['p0026', 'p0026-s01', '1']
    ]);
  },

  async 'search: filename CSV and counts follow brand, view and year on all pages'() {
    const index = {schema: 2, owners: ['a', 'b', 'c'], entries: [
      [0, 'alarm_cloud.mp3'], [1, 'Cloud_Alarm.ogg'], [1, 'alarm_only.wav'], [2, 'alarm_cloud.wav']
    ]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    await t.nameSearchLoad();
    Object.assign(t.S, {fileSearch: true, q: '  ALARM   cloud ', pageSize: 1, page: 2});
    const ids = () => Array.from(t.fileHitRows(), row => row[0]);
    assert.deepEqual(ids(), ['a', 'b', 'c']);
    t.S.brand = '三星';
    assert.deepEqual(ids(), ['b', 'c']);
    assert.match(t.fileSearchInfoHtml(t.filtered()), /当前筛选下包内文件名命中 <b>2<\/b> 条 \/ <b>2<\/b> 个包/);
    assert.match(t.fileSearchInfoHtml(t.filtered()), /全库 3 条 \/ 3 个包/);
    t.exportFileHits();
    const csv = (await t.downloads[0].text()).split(/\r?\n/);
    assert.deepEqual(csv.slice(1), [
      '"b","Galaxy","三星","Cloud_Alarm.ogg","","0",""',
      '"c","Galaxy Note","三星","alarm_cloud.wav","","0",""'
    ]);
    t.S.yFrom = 2015;
    assert.deepEqual(ids(), ['c']);
    t.S.brand = '';
    t.S.yFrom = null;
    assert.deepEqual(ids(), ['a', 'b', 'c']);
  },

  async 'search: parent count includes children once, sub-only view excludes package-owned rows'() {
    const index = {schema: 2, owners: ['a', 'p0026', 'p0026-s01', 'p0026-s02'], entries: [
      [0, 'alarm.wav'], [1, 'alarm.wav'], [2, 'alarm.wav'], [3, 'other.wav']
    ]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    await t.nameSearchLoad();
    Object.assign(t.S, {fileSearch: true, q: 'alarm'});
    assert.equal(t.filtered().length, 3);                  // a、p0026、p0026-s01；s02 不继承
    assert.equal(t.fileHitRows().length, 3);
    const status = t.nameSearchStatus();
    assert.equal(status.hits.pkgHits.p0026.count, 2);
    assert.equal(status.hits.ownerHits['p0026-s02'], undefined);
    assert.match(t.fileSearchInfoHtml(t.filtered()), /当前筛选下包内文件名命中 <b>3<\/b> 条 \/ <b>2<\/b> 个包/);
    t.S.view = 'sub';
    assert.deepEqual(Array.from(t.filtered(), it => it.id), ['p0026-s01']);
    assert.deepEqual(Array.from(t.fileHitRows(), row => [row[0], row[4], row[5]]), [['p0026', 'p0026-s01', '1']]);
    assert.match(t.fileSearchInfoHtml(t.filtered()), /当前筛选下包内文件名命中 <b>1<\/b> 条 \/ <b>1<\/b> 个包/);
  },

  'search: hits card badges target subpackages directly and samples carry package rows'() {
    const index = {schema: 2, owners: ['p0026', 'p0026-s01', 'p0026-s02'], entries: [
      [0, 'pkg_alarm.wav'], [1, 's01_alarm.wav'], [2, 's02_other.wav']
    ]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    t.S.fileSearch = true;
    t.S.q = 'alarm';
    t.filtered();
    const subCard = {kind: 'sub', id: 'p0026-s01', pkg: 'p0026'};
    const subHtml = t.fileHitsCardHtml(subCard);
    assert.ok(subHtml.includes('data-file-hit="p0026-s01"'));
    assert.ok(subHtml.includes('data-file-row="1"'));
    assert.ok(subHtml.includes('s01_alarm.wav'));
    const pkgHtml = t.fileHitsCardHtml({kind: 'pkg', id: 'p0026', pkg: 'p0026'});
    assert.ok(pkgHtml.includes('data-file-hit="p0026"'));
    assert.ok(pkgHtml.includes('文件名命中 <b>2</b>'));
    assert.ok(!pkgHtml.includes('s02_other.wav'));
    assert.equal(t.fileHitsCardHtml({kind: 'sub', id: 'p0026-s02', pkg: 'p0026'}), '');
  },

  async 'search: empty filters, unmatched terms and disabled filename mode never download a CSV'() {
    const index = {schema: 2, owners: ['a'], entries: [[0, 'alarm.mp3']]};
    const t = load('', {onScript(script, win) { win.CATALOG_NAME_INDEX = index; script.onload(); }});
    await t.nameSearchLoad();
    for (const [fileSearch, q, brand] of [[true, 'alarm', '三星'], [true, 'missing', ''], [true, '  ', ''], [false, 'alarm', '']]) {
      Object.assign(t.S, {fileSearch, q, brand});
      assert.equal(t.fileHitRows().length, 0);
      assert.equal(t.fileHitsCsv(), '');
      t.exportFileHits();
      assert.equal(t.downloads.length, 0);
    }
  },

  async 'search: requested page is held while filename index loads and clamped after it resolves'() {
    const entries = Array.from({length: 200}, (_, i) => [0, 'alarm_' + i + '.mp3']);
    const index = {schema: 2, owners: ['a'], entries};
    let release = null;
    const t = load('#q=alarm&fs=1&page=4', {onScript(el, win) { release = () => { win.CATALOG_NAME_INDEX = index; el.onload(); }; }});
    assert.equal(t.S.page, 4);
    assert.equal(t.fileSearchPageHold(), true);           // 索引尚未就绪：保留请求页码，渲染层不夹取也不写回
    let w = t.pageWindow(0, 48, t.S.page, t.fileSearchPageHold());
    assert.equal(w.page, 4); assert.equal(w.held, true);
    const pending = t.nameSearchLoad();
    release();
    await pending;
    assert.equal(t.fileSearchPageHold(), false);
    const total = t.nameSearchResult().totalFiles;
    assert.equal(total, 200);
    w = t.pageWindow(total, 48, 4, false);
    assert.equal(w.page, 4); assert.equal(w.pages, 5); assert.equal(w.start, 144);
    // 超出末页：索引就绪后按真实页数收敛
    w = t.pageWindow(total, 48, 999, false);
    assert.equal(w.page, 5); assert.equal(w.start, 192);
    // 普通列表不保留越界页码
    w = t.pageWindow(10, 48, 4, false);
    assert.equal(w.page, 1);
  },

  async 'search: error state keeps requested page until a successful retry'() {
    let attempts = 0;
    const entries = Array.from({length: 200}, (_, i) => [0, 'alarm_' + i + '.mp3']);
    const index = {schema: 2, owners: ['a'], entries};
    const t = load('', {onScript(el, win) {
      attempts++;
      if (attempts === 1) Promise.resolve().then(() => el.onerror && el.onerror());
      else { win.CATALOG_NAME_INDEX = index; el.onload(); }
    }});
    Object.assign(t.S, {fileSearch: true, q: 'alarm', page: 4});
    await assert.rejects(t.nameSearchLoad());
    assert.equal(t.nameSearchStatus().error, '文件名索引加载失败');
    assert.equal(t.fileSearchPageHold(), true);           // 加载失败页同样保留请求页码
    assert.equal(t.pageWindow(0, 48, 4, t.fileSearchPageHold()).page, 4);
    t.nameSearchRetry();
    await t.nameSearchLoad();
    assert.equal(t.fileSearchPageHold(), false);
    assert.equal(t.nameSearchStatus().hits.totalFiles, 200);
    assert.equal(t.pageWindow(200, 48, 4, false).page, 4);
  },

  'URL: filename search flag round-trips'() {
    const t = load();
    t.S.fileSearch = true;
    t.writeHash();
    t.flushHash();
    assert.equal(load(t.location.hash).S.fileSearch, true);
    const t2 = load();
    t2.S.fileSearch = false;
    t2.writeHash();
    t2.flushHash();
    assert.equal(load(t2.location.hash).S.fileSearch, false);
  }
};
