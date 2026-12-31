'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

function filteredPage() {
  const t = load();
  Object.assign(t.S, {
    analysis: 'files', filePkg: 'p0026-s01', fileQ: 'ALARM', fileExt: 'mp3',
    fileMin: 100, fileMax: 200, filePage: 2, filePageSize: 1
  });
  t.renderAnalysis();
  const panel = t.element('file-panel').innerHTML + t.element('file-summary').innerHTML + t.element('file-results').innerHTML;
  assert.match(panel, /<strong>2<\/strong><span>匹配文件/);
  assert.match(panel, /00002\.mp3/);
  assert.doesNotMatch(panel, /00001\.mp3/);
  assert.deepEqual(Array.from(t.getFilteredFiles()), [t.rows[1], t.rows[2]]);
  return t;
}

module.exports = {
  'CSV: protect formula prefixes, keep quotes, Unicode, numbers and multiline fields'() {
    const t = load();
    for (const input of ['=1+2', '+demo', '-demo', '@demo', '  =demo', '\t+demo', '\rabc',
                         '\nabc', '\u200b@demo', '\uFEFF-1', '＝Ａ', '＋demo', '－demo', '＠demo']) {
      assert.equal(t.csvCell(input), '"\'' + input + '"');
    }
    assert.equal(t.csvCell('包,"名"\n第二行'), '"包,""名""\n第二行"');
    assert.equal(t.csvCell('C++'), '"C++"');
    assert.equal(t.csvCell(0), '"0"');
    assert.equal(t.csvCell(null), '""');
    assert.equal(t.csvCell("'=1"), '"\'=1"');
  },

  async 'CSV: all five exporters protect package and file names'() {
    const t = load();
    const merge = t.mergePlanCsv({groups: [{keep: {name: '=demo'}, members: [{name: '@demo'}]}]});
    assert.ok(merge.includes('"\'=demo"') && merge.includes('"\'@demo"'));
    const manifest = t.intakeManifestCsv({items: [{zip: {}, source_file: '  +zip', brand: '-demo'}]});
    assert.ok(manifest.includes('"\'  +zip"') && manifest.includes('"\'-demo"'));
    Object.assign(t.S, {analysis: 'files', filePkg: 'p0026'});
    t.rows[0].n = '=1,"tone".wav';
    t.exportCurrent();
    assert.ok((await t.downloads[0].text()).includes('"\'=1,""tone"".wav"'));
    t.localStorage.catalogFavorites = JSON.stringify([{p: 'p0026', n: '@tone.wav'}]);
    t.exportFavoritesCsv();
    assert.ok((await t.downloads[1].text()).includes('"\'@tone.wav"'));
    t.catalog.packages[0].name = '+package';
    t.setQualityMark('pkg:a');
    t.qmExportCsv();
    assert.ok((await t.downloads[2].text()).includes('"\'+package"'));
    assert.equal(t.rows[0].n, '=1,"tone".wav');
  },

  'intake: manifest and PowerShell use the selected library and index'() {
    const t = load();
    t.catalog.meta = {source_root: 'E:\\old'};
    t.S.intakeItems = [{brand: 'Demo', name: 'A.zip', pname: 'A', parsed: {audio: 1, topDirs: [], dates: {}, unsafe: []}}];
    const local = t.intakeBuildManifest();
    assert.equal(local.target_archive_root, 'E:\\old');
    assert.equal(local.index_dir, 'index');
    t.setService({source_root: "F:\\音乐 $User's", index_dir: 'X:\\移动 目录'});
    const m = t.intakeBuildManifest();
    assert.equal(m.items[0].archive_target, "F:\\音乐 $User's\\Demo\\A.zip");
    assert.ok(m.items[0].import_command.includes("--source-root 'F:\\音乐 $User''s'"));
    assert.ok(m.items[0].import_command.includes("--index-dir 'X:\\移动 目录'"));
    const script = t.intakeCommandsPs1(m);
    assert.ok(script.includes("$ArchiveRoot = 'F:\\音乐 $User''s'"));
    assert.ok(script.includes("--source-root $ArchiveRoot --index-dir $IndexDir"));
    assert.ok(!script.includes('E:\\old'));
  },

  async 'export: CSV includes every match across pages, excluding other files'() {
    const t = filteredPage();
    t.exportCurrent();
    const lines = (await t.downloads[0].text()).split(/\r?\n/);
    assert.equal(lines.length - 1, t.getFilteredFiles().length);
    assert.deepEqual(lines.slice(1), [
      '"p0026","p0026-s01","DEXP Larus S3/Alarm tones","00001.mp3","mp3","100"',
      '"p0026","p0026-s01","DEXP Larus S3/Alarm tones","00002.mp3","mp3","200"'
    ]);
  },

  async 'export: Markdown uses actual line breaks and child rows'() {
    const t = filteredPage();
    t.exportMarkdown();
    const md = await t.downloads[0].text();
    assert(!md.includes('\\n'));
    assert.deepEqual(md.split(/\r?\n/).filter(line => line.startsWith('|p')), [
      '|p0026|p0026-s01|DEXP Larus S3/Alarm tones|00001.mp3|mp3|100|',
      '|p0026|p0026-s01|DEXP Larus S3/Alarm tones|00002.mp3|mp3|200|'
    ]);
  },

  async 'export: parent selection and zero matches'() {
    const t = load();
    Object.assign(t.S, {analysis: 'files', filePkg: 'p0026'});
    for (const [fileQ, count] of [['', 5], ['not-a-match', 0]]) {
      t.S.fileQ = fileQ;
      t.exportCurrent();
      t.exportMarkdown();
      const csv = await t.downloads.shift().text();
      const md = await t.downloads.shift().text();
      assert.equal(csv.split(/\r?\n/).length - 1, count);
      assert.equal(md.split(/\r?\n/).filter(row => row.startsWith('|p')).length, count);
    }
  }
};
