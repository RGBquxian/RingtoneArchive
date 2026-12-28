'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

module.exports = {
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
    for (const q of ['品牌:sanxing', '品牌:sx']) {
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
  }
};
