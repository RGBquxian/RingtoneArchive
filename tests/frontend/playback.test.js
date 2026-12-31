'use strict';

const assert = require('node:assert/strict');
const load = require('./harness');

function player(duration = 100) {
  let position = 10;
  const seeks = [];
  const audio = {
    paused: true, controls: true, duration,
    get currentTime() { return position; },
    set currentTime(value) { seeks.push(value); position = value; }
  };
  const api = load('', {audio});
  api.ensurePlayerControls();
  return {audio, api, seeks, bar: api.element('player-progress'), time: api.element('player-time')};
}

function input(bar, value) {
  bar.value = String(value);
  bar.oninput();
}

module.exports = {
  'playback: drag previews time and commits one seek in either browser event order'() {
    for (const earlyChange of [true, false]) {
      const {audio, bar, time, seeks} = player();
      assert.equal(audio.controls, false, 'native controls must not cover the seek bar');
      bar.onpointerdown({pointerType: 'touch', pointerId: 1});
      for (let n = 11; n <= 70; n++) {
        input(bar, n);
        audio.ontimeupdate();
      }
      if (earlyChange) bar.onchange();
      assert.deepEqual(seeks, []);
      assert.equal(bar.value, '70');
      assert.equal(time.textContent, '01:10 / 01:40');
      assert.equal(bar['aria-valuetext'], time.textContent);
      bar.onpointerup();
      if (!earlyChange) bar.onchange();
      bar.onlostpointercapture();
      bar.onblur();
      assert.deepEqual(seeks, [70]);
    }
  },

  'playback: cancel or track change drops the pending seek'() {
    const {api, bar, time, seeks} = player();
    bar.onpointerdown({pointerType: 'mouse'});
    input(bar, 82);
    bar.onpointercancel();
    bar.onchange();
    assert.deepEqual(seeks, []);
    assert.equal(time.textContent, '00:10 / 01:40');
    assert.equal(Number(bar.value), 10);
    bar.onpointerdown({pointerType: 'touch'});
    input(bar, 75);
    api.ensurePlayerControls();
    bar.onpointerup();
    bar.onchange();
    assert.deepEqual(seeks, []);
  },

  'playback: keyboard, unknown duration and seeking to zero'() {
    for (const duration of [NaN, Infinity, 0]) {
      const {audio, bar, seeks} = player(duration);
      assert.ok(bar.disabled);
      input(bar, 50);
      bar.onchange();
      assert.deepEqual(seeks, []);
      audio.duration = 90;
      audio.ondurationchange();
      assert.equal(bar.disabled, false);
      input(bar, 50);
      bar.onchange();
      input(bar, 0);
      bar.onchange();
      assert.deepEqual(seeks, [45, 0]);
    }
  },

  'playback: same registered member in a different library gets a new audio URL'() {
    const api = load('', {location: {protocol: 'http:', hostname: 'localhost'}});
    api.setService({root_rev: 'first'});
    const old = api.audioUrl(api.rows[0]);
    api.setService({root_rev: 'second'});
    const current = api.audioUrl(api.rows[0]);
    assert.match(old, /[?&]v=first(?:&|$)/);
    assert.equal(current, old.replace('v=first', 'v=second'));
  }
};
