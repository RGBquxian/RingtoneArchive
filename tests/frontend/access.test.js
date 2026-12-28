'use strict';
const assert = require('node:assert/strict');
const load = require('./harness');

module.exports = {
  async 'management: bootstrap a fresh local token and forbid redirects'() {
    const calls = [];
    const api = load('', {location: {protocol: 'http:', hostname: 'localhost'}, fetch: async (url, options) => {
      calls.push({url, options});
      return {ok: true, json: async () => ({token: 'fixture'})};
    }});
    await api.servicePost({action: 'restart'});
    assert.deepEqual(calls.map(x => x.url), ['/__service/token', '/__service']);
    assert.equal(calls[0].options.headers['X-Ringtone-Bootstrap'], '1');
    assert.equal(calls[1].options.headers['X-Ringtone-Token'], 'fixture');
    assert.equal(calls[1].options.method, 'POST');
    for (const {options} of calls) {
      assert.equal(options.cache, 'no-store');
      assert.equal(options.mode, 'same-origin');
      assert.equal(options.redirect, 'error');
    }
  },
  async 'LAN: use same-origin audio and never request a management token'() {
    let calls = 0;
    const api = load('', {location: {protocol: 'http:', hostname: '192.0.2.8'}, fetch: () => { calls++; }});
    assert.match(api.audioUrl(api.rows[0]), /^\/__audio[?]/);
    await assert.rejects(api.servicePost({action: 'stop'}));
    assert.equal(calls, 0);
  }
};
