'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

const favorite = key => ({key, p: 'p0026', n: key + '.mp3'});
const original = new Map([
  ['catalogFavorites', JSON.stringify([favorite('original')])],
  ['catalogRecent', JSON.stringify([favorite('recent')])],
  ['catalogTheme', 'light'], ['catalogDisplayMode', 'cards'], ['other', 'untouched']
]);
const incoming = {
  catalogFavorites: JSON.stringify([favorite('new')]),
  catalogTags: JSON.stringify({new: ['tag']}),
  catalogTheme: 'dark'
};
const backup = data => JSON.stringify({kind: 'catalogBackup', version: 1, data});

function setup() {
  const t = load();
  for (const [key, value] of original) t.data.set(key, value);
  t.bindBackupPanel();
  return t;
}

function simulateFailure(mode, method, key) {
  const t = setup();
  t.setBackup(t.backupParse(backup(incoming)));
  const normal = t.localStorage[method];
  let triggered = false;
  t.localStorage[method] = (k, ...args) => {
    if (k === key) {
      triggered = true;
      throw Error('simulated storage failure');
    }
    return normal(k, ...args);
  };
  t.element('backup-panel').click({target: {closest: q => q === '#bk-apply-' + mode}});
  assert(triggered, method + ' ' + key);
  assert.deepEqual(t.data, original);
  assert.deepEqual(t.notices.map(n => n.kind), ['error']);
  assert.match(t.notices[0].message, /恢复失败/);
}

module.exports = {
  'backup: failed snapshot or first write preserves recent plays'() {
    simulateFailure('replace', 'getItem', 'catalogRecent');
    simulateFailure('replace', 'setItem', 'catalogFavorites');
  },

  'backup: partial replace and merge both roll back'() {
    for (const mode of ['replace', 'merge']) simulateFailure(mode, 'setItem', 'catalogTags');
  },

  'backup: failed cleanup restores removed keys and undoes new ones'() {
    simulateFailure('replace', 'removeItem', 'catalogDisplayMode');
  },

  'backup: malformed backup rejected without changing storage'() {
    const t = setup();
    assert.throws(() => t.backupParse(backup({...incoming, catalogRecent: '{}'})), /校验失败/);
    assert.deepEqual(t.data, original);
  },

  'backup: successful replace and merge preserve unrelated keys'() {
    const t = setup();
    const parsed = t.backupParse(backup(incoming));
    assert.equal(t.backupMerge(parsed).failed, 0);
    assert.deepEqual(JSON.parse(t.data.get('catalogFavorites')), [favorite('original'), favorite('new')]);
    assert.equal(t.data.get('catalogTags'), incoming.catalogTags);
    assert.equal(t.data.get('catalogTheme'), 'light');
    assert.equal(t.data.get('other'), 'untouched');
    assert.equal(t.backupReplace(parsed).failed, 0);
    assert.deepEqual(t.data, new Map([...Object.entries(incoming), ['other', 'untouched']]));
  }
};
