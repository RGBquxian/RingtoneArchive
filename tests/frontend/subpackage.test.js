'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

module.exports = {
  'play: S3 uses its own audio even when C5 is first'() {
    const t = load();
    const original = JSON.stringify(t.rows);
    t.playPackage('p0026-s01');
    const file = t.played[0];
    assert.equal(file.sp, 'p0026-s01');
    assert.equal(file.d + '/' + file.n, 'DEXP Larus S3/Alarm tones/00001.mp3');
    t.playPackage('p0026-s02');
    t.playPackage('p0026');
    assert.deepEqual(t.played, [t.rows[1], t.rows[0], t.rows[0]]);
    assert.equal(JSON.stringify(t.rows), original);
  },

  'play: an empty child never falls back to a sibling'() {
    const t = load();
    t.FILE_BY_PKG.p0026 = [t.rows[0]];
    t.playPackage('p0026-s01');
    assert.equal(t.played.length, 0);
  }
};
