'use strict';
const assert = require('node:assert/strict');
const load = require('./harness');

module.exports = {
  'drawer: rendering a file view and returning to details synchronizes selection and liquid indicator'() {
    for (const hostname of ['192.168.1.3', '127.0.0.1']) {
      const items = ['all', 'favorites', 'playlist', 'files'].map((action, index) => {
        const button = {'data-nav-action': action, 'data-nav-index': String(index),
          getAttribute(name) { return this[name]; },
          setAttribute(name, value) { this[name] = value; },
          removeAttribute(name) { delete this[name]; },
          classList: {toggle(name, on) { button[name] = on; }}
        };
        return button;
      });
      const liquid = {style: {setProperty(key, value) { this[key] = value; }}};
      const nav = {classList: {toggle() {}}, querySelectorAll: () => items,
        querySelector: s => s === '.mobile-nav-liquid' ? liquid : items.find(x => x.on)};
      const t = load('', {location: {protocol: 'http:', hostname}, nav});
      function selected(action) {
        const current = items.filter(i => i['aria-current'] === 'page');
        assert.deepEqual(current.map(i => i['data-nav-action']), [action]);
        assert.equal(current[0].on, true);
        assert.equal(liquid.style['--liquid-index'], current[0]['data-nav-index']);
      }
      t.handleArchiveNavigation('all');
      selected('all');
      t.openDrawer('p0026');
      t.openDrawerFiles('p0026', 'p0026');
      assert.equal(t.S.fileScope, 'path');
      selected('files');
      t.element('file-back-detail').onclick();
      selected('all');
      assert.equal(t.element('drawer')['data-id'], 'p0026');
    }
  },
  'drawer: only a local administrator sees the duplicate analysis action'() {
    for (const hostname of ['192.168.1.3', '', '127.0.0.1']) {
      const api = load('', {location: {protocol: hostname ? 'http:' : 'file:', hostname}});
      api.catalog.packages[0].dup_group = 'group-fixture';
      api.openDrawer('a');
      const html = api.element('.drawer-body').innerHTML;
      assert.match(html, /group-fixture/);
      assert.equal(html.includes('data-goto-overlap'), hostname === '127.0.0.1');
      if (hostname !== '127.0.0.1') {
        api.qmGotoOverlap();
        assert.equal(api.S.analysis, '');
        assert.match(api.notices.at(-1).message, /只读访问/);
      }
    }
  },
  async 'LAN: 403 expires pairing in banner, panel and playback probes without retrying startup'() {
    let calls = 0, expired = true;
    const api = load('', {location: {protocol: 'http:', hostname: '192.168.0.2'}, fetch: async url => {
      assert.equal(url, '/__status');
      calls++;
      return expired ? {ok: false, status: 403} :
        {ok: true, json: async () => ({read_only: true, mode: 'lan'})};
    }});
    const banner = api.element('offline-banner'), panel = api.element('service-body');
    await api.probeLocalService();
    for (const box of [banner, panel]) {
      assert.match(box.innerHTML, /配对已过期，请重新扫码/);
      assert.doesNotMatch(box.innerHTML, /服务未运行|catalog_service/);
    }
    let result;
    await api.waitForService(true, 8, ok => { result = ok; });
    assert.equal(result, false);
    assert.equal(calls, 2);
    expired = false;
    await api.probeLocalService();
    assert.equal(banner.hidden, true);
    assert.match(panel.textContent, /已配对/);
    expired = true;
    await api.playbackLibraryHint();
    assert.match(banner.innerHTML, /配对已过期，请重新扫码/);
  },
  async 'LAN: network failure and offline browser still show their previous messages'() {
    const navigator = {onLine: true};
    let expired = true;
    const api = load('', {navigator, location: {protocol: 'http:', hostname: '192.168.0.2'}, fetch: async () => {
      if (expired) return {ok: false, status: 403};
      throw Error('connection lost');
    }});
    await api.probeLocalService();
    expired = false;
    await api.probeLocalService();
    assert.match(api.element('offline-banner').innerHTML, /本地服务未运行 · 离线模式/);
    assert.doesNotMatch(api.element('offline-banner').innerHTML, /配对已过期/);
    navigator.onLine = false;
    await api.probeLocalService();
    assert.match(api.element('offline-banner').innerHTML, /网络已断开/);
  },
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
