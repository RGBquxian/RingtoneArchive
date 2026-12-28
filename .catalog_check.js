(function () {
  "use strict";
  var C = window.CATALOG;
  if (!C) { document.body.insertAdjacentHTML("beforeend", "<pre style='padding:20px'>未加载到目录数据（catalog_data.js）。请先用 python tools/build_catalog.py 生成。</pre>"); return; }

  var S = {
    q: "",
    analysis: "", // files=文件浏览，overlap=重复重叠
    filePkg: "",
    fileQ: "",
    filePage: 1,
    filePageSize: 50,
    fileExt: "",
    fileMin: null,
    fileMax: null,
    view: "all",          // all=全部条目（整包 + 子包）| pkg=仅整包 | sub=仅子包
    src: new Set(),
    conf: new Set(),
    gran: new Set(),
    family: "",
    kind: "",
    brand: "",
    pendingBrand: "",
    selectedId: "",
    yFrom: null,
    yTo: null,
    sort: "name-asc",
    page: 1,
    pageSize: 48,
    dupOnly: false,
    alpha: "",
    selectedIndex: -1,
    review: Object.create(null),
    favoriteOnly: false,
    playlistOnly: false,
    playlist: [],
    playlistIndex: -1,
    detailReturn: ""
  };
  try { if (localStorage.catalogTheme === "dark") document.body.classList.add("dark-theme"); } catch (e) {}
  var PKG = Object.create(null);
  var SUB = Object.create(null);
  var SUB_OF = Object.create(null);   // 父包 id -> 子包列表
  var FILES = [];
  var AUDIO_BASE = (location.port === "8765" || location.protocol === "http:" && location.hostname === "127.0.0.1" && location.port === "8765") ? "" : "http://127.0.0.1:8765";
  var FILE_BY_PKG = Object.create(null);
  var FILE_LOADING = Object.create(null);
  var OVERLAPS = C.overlap_pairs || [];
  function filesFor(pkg, callback) {
    if (FILE_BY_PKG[pkg]) { callback(FILE_BY_PKG[pkg]); return; }
    if (FILE_LOADING[pkg]) { FILE_LOADING[pkg].push(callback); return; }
    FILE_LOADING[pkg] = [callback];
    var src = "files/" + pkg + ".js";
    var sc = document.createElement("script");
    sc.onload = function () { var rows = (window.CATALOG_FILES && window.CATALOG_FILES[pkg]) || []; FILE_BY_PKG[pkg] = rows; FILE_LOADING[pkg].forEach(function (cb) { cb(rows); }); delete FILE_LOADING[pkg]; sc.remove(); };
    sc.onerror = function () { FILE_LOADING[pkg].forEach(function (cb) { cb([]); }); delete FILE_LOADING[pkg]; sc.remove(); };
    sc.src = src; document.head.appendChild(sc);
  }
  C.packages.forEach(function (p) { PKG[p.id] = p; });
  C.subpackages.forEach(function (s) {
    SUB[s.id] = s;
    (SUB_OF[s.pkg] = SUB_OF[s.pkg] || []).push(s);
  });

  /* 统一条目：包与子包共用一套浏览/筛选/排序/卡片渲染。
     包：id=pXXXX，kind=pkg；子包：id=pXXXX-sNN，kind=sub，pkg=父包 id。 */
  var ITEMS = [];
  C.packages.forEach(function (p) {
    ITEMS.push({
      id: p.id, kind: "pkg", pkg: p.id, name: p.name, brand: p.brand,
      audio: p.audio, bytes: p.size_bytes, granularity: p.granularity,
      y: p.y, r: p.r, src: p.src, c: p.c, os_family: p.os_family,
      special: !!p.special, split: !!p.split, subCount: p.subpackage_count || 0,
      dup: !!p.dup_group, dupPrimary: !!p.dup_primary, overlaps: p.overlaps || 0,
      folders: p.folders || [], path: p.path, kinds: p.kinds || {},
      entry: p.entry, ref: p
    });
  });
  C.subpackages.forEach(function (s) {
    ITEMS.push({
      id: s.id, kind: "sub", pkg: s.pkg, pname: s.pname, name: s.name, brand: s.brand || "",
      audio: s.audio, bytes: s.bytes || 0, granularity: s.granularity,
      y: s.y, r: s.r, src: s.src, c: s.c, os_family: s.os_family,
      special: false, split: false, subCount: 0,
      dup: false, dupPrimary: false, overlaps: 0,
      folders: [], path: "", kinds: s.kinds || {},
      entry: null, ref: s
    });
  });

  // 搜索文本（预计算）
  ITEMS.forEach(function (it) {
    var t = [it.name, it.id, it.brand, it.pkg, it.pname || "", it.path || "",
      (it.folders || []).join(" ")];
    if (it.kind === "sub") t.push(SUB[it.id] && SUB[it.id].os_family, SUB[it.id] && SUB[it.id].os_version);
    else t.push(it.ref.os_family, it.ref.os_version, it.ref.os_line, it.ref.os_line_version);
    it._s = t.filter(Boolean).join(" ").toLowerCase();
  });

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt !== undefined && txt !== null) e.textContent = txt;
    return e;
  }
  function esc(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function fmtNum(n) {
    if (n === null || n === undefined) return "—";
    return Number(n).toLocaleString("zh-CN");
  }
  function fmtSize(bytes) {
    if (!bytes) return "—";
    var units = ["B", "KB", "MB", "GB"], i = 0, v = bytes;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return (i === 0 ? v : v.toFixed(v >= 100 ? 0 : 1)) + " " + units[i];
  }
  function yearText(it) {
    if (it.y !== null && it.y !== undefined) return String(it.y);
    if (it.r) return it.r[0] + "–" + it.r[1];
    return "无";
  }
  function yearRange(it) {
    if (it.y !== null && it.y !== undefined) return [it.y, it.y];
    if (it.r) return [it.r[0], it.r[1]];
    return null;
  }
  function confLabel(c) { return C.labels.conf[c] || c || ""; }
  function srcLabel(s) { return C.labels.src[s] || s || ""; }

  /* ---------- 初始化头部/统计 ---------- */
  function initHeader() {
    var st = C.stats, m = C.meta;
    $("page-title").textContent = (m.collection || "系统铃声合集") + " · 目录";
    $("page-sub").textContent = st.packages + " 个包（含 " + st.subpackages + " 个已拆子包）· " +
      fmtNum(st.audio) + " 个音频文件 · " + fmtSize(st.size_bytes) + " · " + st.brands + " 个品牌";
    document.title = (m.collection || "系统铃声合集") + " · 目录浏览";
    $("foot-info").textContent = "共 " + st.packages + " 包 / " + fmtNum(st.audio) + " 音频 / " +
      C.subpackages.length + " 子包（旧拆包 " + C.stats.legacy_subpackages + " + 补充拆包 " +
      C.stats.supplement_subpackages + "，覆盖 " + C.stats.split_packages + " 个合集包）· 年份有提示 " +
      st.with_hint + " · 无提示 " + st.no_hint;
  }

  function initStats() {
    var st = C.stats, box = $("stats");
    var items = [
      ["包", fmtNum(st.packages)],
      ["音频文件", fmtNum(st.audio)],
      ["体积", fmtSize(st.size_bytes)],
      ["子包", fmtNum(st.subpackages)],
      ["已拆合集包", fmtNum(st.split_packages)],
      ["品牌", fmtNum(st.brands)],
      ["系统家族", fmtNum(st.os_families)],
      ["有年份提示", st.with_hint + " / " + st.packages],
      ["无年份提示", fmtNum(st.no_hint)],
      ["年份范围", (st.year_min || "—") + " – " + (st.year_max || "—")]
    ];
    box.innerHTML = items.map(function (it) {
      return '<div class="stat"><div class="v">' + esc(it[1]) + '</div><div class="k">' + esc(it[0]) + "</div></div>";
    }).join("");
  }

  function chip(label, count, on, onClick) {
    var b = el("button", "chip" + (on ? " on" : ""));
    b.type = "button";
    b.innerHTML = esc(label) + (count !== null && count !== undefined ? ' <span class="n">' + esc(count) + "</span>" : "");
    b.addEventListener("click", onClick);
    return b;
  }

  function initViewTabs() {
    var tabs = $("view-tabs");
    if (!tabs) return;
    Array.prototype.forEach.call(tabs.querySelectorAll("[data-view]"), function (b) {
      b.className = "chip" + (b.getAttribute("data-view") === S.view ? " on" : "");
    });
  }

  function initFilters() {
    var bySrc = {}, byConf = {}, byGran = {};
    ITEMS.forEach(function (it) {
      if (it.src) bySrc[it.src] = (bySrc[it.src] || 0) + 1;
      if (it.c) byConf[it.c] = (byConf[it.c] || 0) + 1;
      byGran[it.granularity] = (byGran[it.granularity] || 0) + 1;
    });

    // 年份来源
    var srcOrder = ["explicit", "os", "os_est", "model", "research", "entry", "parent"];
    var sb = $("filter-src");
    sb.innerHTML = "";
    srcOrder.forEach(function (s) {
      sb.appendChild(chip(srcLabel(s), bySrc[s] || 0, S.src.has(s), function () {
        toggle(S.src, s); S.page = 1; initFilters(); render();
      }));
    });
    // 置信度
    var cb = $("filter-conf");
    cb.innerHTML = "";
    ["high", "mid", "low"].forEach(function (c) {
      cb.appendChild(chip(confLabel(c), byConf[c] || 0, S.conf.has(c), function () {
        toggle(S.conf, c); S.page = 1; initFilters(); render();
      }));
    });
    // 粒度
    var gb = $("filter-gran");
    gb.innerHTML = "";
    [["file", "已归类(逐条)"], ["package", "整包(未归类)"]].forEach(function (g) {
      gb.appendChild(chip(g[1], byGran[g[0]] || 0, S.gran.has(g[0]), function () {
        toggle(S.gran, g[0]); S.page = 1; initFilters(); render();
      }));
    });
    // 系统家族（包 + 子包）
    var fams = {};
    ITEMS.forEach(function (it) { if (it.os_family) fams[it.os_family] = 1; });
    var famList = Object.keys(fams).sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    var sel = $("filter-family");
    sel.innerHTML = '<option value="">全部</option>' + famList.map(function (f) {
      return '<option value="' + esc(f) + '"' + (S.family === f ? " selected" : "") + ">" + esc(f) + "</option>";
    }).join("");
    sel.onchange = function () { S.family = sel.value; S.page = 1; render(); };
    var kindSel = $("filter-kind");
    var kindCounts = {};
    ITEMS.forEach(function(it){Object.keys(it.kinds||{}).forEach(function(k){kindCounts[k]=(kindCounts[k]||0)+1;});});
    kindSel.innerHTML = '<button type="button" class="chip'+(S.kind===""?' on':'')+'">全部</button>' + Object.keys(kindCounts).sort().map(function(k){return '<button type="button" class="chip'+(S.kind===k?' on':'')+'" data-kind="'+esc(k)+'">'+esc(({ringtone:"电话/铃声",notification:"通知音",alarm:"闹钟",ui:"系统音效"}[k]||C.labels.kind[k]||k))+' <span class="n">'+kindCounts[k]+'</span></button>';}).join('');
    kindSel.onclick=function(e){var b=e.target.closest("button"); if(!b)return; S.kind=b.getAttribute("data-kind")||""; S.page=1; initFilters(); render();};

    // 品牌轨（统计包含子包条目）
    var rail = $("brand-rail");
    rail.innerHTML = "";
    var allBtn = el("button", "brand-row" + (S.pendingBrand === "" ? " on" : ""));
    allBtn.type = "button";
    allBtn.innerHTML = "<span>全部品牌</span><span class='n'>" + C.stats.brands + "</span>";
    allBtn.onclick = function () { S.pendingBrand = ""; initFilters(); };
    rail.appendChild(allBtn);
    var brandCnt = {};
    ITEMS.forEach(function (it) { if (it.brand) brandCnt[it.brand] = (brandCnt[it.brand] || 0) + 1; });
    C.brands.forEach(function (b) {
      var btn = el("button", "brand-row" + (S.pendingBrand === b ? " on" : ""));
      btn.type = "button";
      btn.innerHTML = "<span>" + esc(b) + "</span><span class='n'>" + (brandCnt[b] || 0) + "</span>";
      btn.onclick = function () { S.pendingBrand = b; initFilters(); };
      rail.appendChild(btn);
    });
    initViewTabs();
  }

  function toggle(set, v) { if (set.has(v)) set.delete(v); else set.add(v); }

  /* ---------- 筛选与排序 ---------- */
  function firstLetter(s) {
    s = String(s || "").trim(); if (!s) return "#";
    var c = s.charAt(0).toUpperCase();
    return /[A-Z]/.test(c) ? c : (/[0-9]/.test(c) ? "0-9" : "中");
  }
  function renderNavigation(list) {
    var letters = {}; list.forEach(function(it){ letters[firstLetter(it.name)] = 1; });
    var ix = $("alpha-index"); ix.innerHTML = "";
    ["全部","0-9"].concat("ABCDEFGHIJKLMNOPQRSTUVWXYZ".split(""),["中"]).forEach(function(letter){
      if (letter !== "全部" && !letters[letter]) return;
      var b=el("button",letter===S.alpha?"on":"",letter); b.type="button"; b.onclick=function(){S.alpha=letter==="全部"?"":letter;S.page=1;render();}; ix.appendChild(b);
    });
    var br=$("breadcrumbs"); var parts=['<a data-crumb="all">全部条目</a>'];
    if(S.view!=="all") parts.push('<span class="sep">›</span><span>'+esc(S.view==="pkg"?"整包":"子包")+'</span>');
    if(S.brand) parts.push('<span class="sep">›</span><span>'+esc(S.brand)+'</span>');
    if(S.alpha) parts.push('<span class="sep">›</span><span>首字 '+esc(S.alpha)+'</span>');
    br.innerHTML=parts.join("");
  }
  function filtered() {
    var q = S.q.trim().toLowerCase();
    var res = ITEMS.filter(function (it) {
      if (S.view === "pkg" && it.kind !== "pkg") return false;
      if (S.view === "sub" && it.kind !== "sub") return false;
      if (S.view === "review" && !it.dup && !it.overlaps) return false;
      if (S.brand && it.brand !== S.brand) return false;
      if (S.family && it.os_family !== S.family) return false;
      if (S.kind && !(it.kinds && it.kinds[S.kind])) return false;
      if (S.src.size && !S.src.has(it.src || "none")) return false;
      if (S.conf.size && !S.conf.has(it.c || "none")) return false;
      if (S.gran.size && !S.gran.has(it.granularity)) return false;
      var yr = yearRange(it);
      if (S.yFrom !== null && S.yTo !== null) {
        if (!yr) return false;
        if (yr[1] < S.yFrom || yr[0] > S.yTo) return false;
      } else if (S.yFrom !== null) {
        if (!yr || yr[1] < S.yFrom) return false;
      } else if (S.yTo !== null) {
        if (!yr || yr[0] > S.yTo) return false;
      }
      if (S.dupOnly && !it.dup) return false;
      if (S.alpha && firstLetter(it.name) !== S.alpha) return false;
      if (q && it._s.indexOf(q) === -1) return false;
      return true;
    });
    var key = S.sort;
    // 同名时稳定兜底：先按类型（父包在前），再按编号
    function cmpId(a, b) {
      if (a.kind !== b.kind) return a.kind === "pkg" ? -1 : 1;
      return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
    }
    res.sort(function (a, b) {
      var av, bv;
      if (key === "name-asc") return a.name.localeCompare(b.name, "zh-CN") || cmpId(a, b);
      if (key === "name-desc") return b.name.localeCompare(a.name, "zh-CN") || cmpId(a, b);
      if (key === "audio-desc") return (b.audio - a.audio) || cmpId(a, b);
      if (key === "audio-asc") return (a.audio - b.audio) || cmpId(a, b);
      if (key === "size-desc") return ((b.bytes || 0) - (a.bytes || 0)) || cmpId(a, b);
      if (key === "id") return a.id < b.id ? -1 : (a.id > b.id ? 1 : 0);
      if (key === "system-year-asc" || key === "system-year-desc") {
        var ar = yearRange(a), br = yearRange(b);
        av = ar ? ar[0] : Infinity; bv = br ? br[0] : Infinity;
        if (av === bv) return a.name.localeCompare(b.name, "zh-CN") || cmpId(a, b);
        return key === "system-year-asc" ? av - bv : bv - av;
      }
      return 0;
    });
    return res;
  }

  /* ---------- 渲染卡片 ---------- */
  function kindTags(it) {
    var ks = it.kinds || {};
    var arr = Object.keys(ks).filter(function (k) { return ks[k] > 0; });
    arr.sort(function (a, b) { return ks[b] - ks[a]; });
    if (!arr.length) return "";
    var shown = arr.slice(0, 3).map(function (k) {
      var label = {ringtone:"电话/铃声", notification:"通知音", alarm:"闹钟", ui:"系统音效"}[k] || C.labels.kind[k] || k;
      var cls = {ringtone:"kind-ring", notification:"kind-notify", alarm:"kind-alarm", ui:"kind-ui"}[k] || "kind-other";
      return "<span class='tag kind-tag " + cls + "'>" + esc(label) + " " + ks[k] + "</span>";
    }).join("");
    return shown + (arr.length > 3 ? "<span class='tag gray'>+" + (arr.length - 3) + "</span>" : "");
  }

  function kindDisplay(f) {
    var k = f.k || f.kind || "other";
    var path = ((f.d || "") + "/" + (f.n || "")).toLowerCase();
    if (k === "ringtone") return "电话/来电铃声";
    if (k === "alarm") return "闹钟";
    if (k === "notification") return "通知铃声";
    if (k === "ui" && /(lock|screen|锁屏)/.test(path)) return "锁屏/系统音效";
    if (k === "ui") return "系统 UI 音效";
    return C.labels.kind[k] || k || "其他";
  }

  function cardHtml(it) {
    var yb = '<span class="year-badge ' + (it.y ? (it.c || "low") : (it.r ? (it.c || "mid") : "none")) + '">' + esc(yearText(it));
    if (it.src) yb += "<small>" + esc(srcLabel(it.src)) + "</small>";
    yb += "</span>";
    var meta = '<span class="brand">' + esc(it.brand || "未分类") + "</span>";
    if (it.os_family) meta += "<span>· " + esc(it.os_family + (it.ref.os_version ? " " + it.ref.os_version : "")) + "</span>";
    if (it.kind === "pkg" && it.ref.os_line) meta += "<span>· " + esc(it.ref.os_line) + (it.ref.os_line_version ? " " + esc(it.ref.os_line_version) : "") + "</span>";
    var foot = "";
    if (it.kind === "sub") foot += '<span class="tag purple">子包</span>';
    if (it.granularity === "package") foot += '<span class="tag amber">整包</span>';
    if (it.special) foot += '<span class="tag gray">特殊</span>';
    if (it.split) foot += '<span class="tag blue">已拆 ' + it.subCount + "</span>";
    if (it.dup) foot += '<span class="tag red">近重复' + (it.dupPrimary ? "·代表" : "") + "</span>";
    if (it.overlaps) foot += '<span class="tag amber">与 ' + it.overlaps + " 包重叠</span>";
    foot += '<span>' + fmtNum(it.audio) + " 音频</span>";
    if (it.bytes) foot += "<span>" + fmtSize(it.bytes) + "</span>";
    var sub =
      (it.kind === "sub" ? '<div class="card-parent">↳ 属于 ' + esc(it.pname || (PKG[it.pkg] && PKG[it.pkg].name) || it.pkg) + "</div>" : "") +
      (it.kind === "pkg" && it.split ? '<div class="card-parent">含 ' + it.subCount + " 个子包</div>" : "");
    return '<article class="card' + (it.kind === "sub" ? " card-sub" : "") + (S.selectedId === it.id ? " selected-card" : "") + '" tabindex="0" role="button" data-id="' + esc(it.id) + '" aria-label="' + esc(it.name) + '">' +
      '<div class="card-top"><div class="card-name">' + esc(it.name) + "</div>" + yb + "</div>" +
      '<div class="card-meta">' + meta + "</div>" +
      (Object.keys(it.kinds || {}).length ? '<div class="card-meta">' + kindTags(it) + "</div>" : "") +
      sub +
      '<div class="card-foot">' + foot + '<button type="button" class="play-card ghost small" data-play-package="' + esc(it.id) + '" title="直接试听该包中的第一个铃声">▶ 试听</button><span style="margin-left:auto">' + esc(it.id) + "</span></div>" +
      "</article>";
  }

  function renderOverlapDiff(a, b) {
    var op = $("overlap-panel");
    if (!FILE_BY_PKG[a] || !FILE_BY_PKG[b]) {
      op.insertAdjacentHTML("beforeend", '<p class="d-note">正在加载差异文件清单…</p>');
      var wait = function(){ if (FILE_BY_PKG[a] && FILE_BY_PKG[b]) renderOverlapDiff(a,b); };
      filesFor(a, wait); filesFor(b, wait); return;
    }
    function key(f){ return [f.d||"",f.n||"",f.e||"",f.s||0].join("/"); }
    var aa={},bb={}; FILE_BY_PKG[a].forEach(function(f){aa[key(f)]=f;}); FILE_BY_PKG[b].forEach(function(f){bb[key(f)]=f;});
    var common=Object.keys(aa).filter(function(k){return bb[k];}), onlyA=Object.keys(aa).filter(function(k){return !bb[k];}), onlyB=Object.keys(bb).filter(function(k){return !aa[k];});
    var box=document.createElement("div"); box.className="analysis-panel"; box.innerHTML='<h4>文件差异：'+esc((PKG[a]||{}).name||a)+' ↔ '+esc((PKG[b]||{}).name||b)+'</h4><div class="metric">共同文件 '+common.length+'</div><div class="metric">A 独有 '+onlyA.length+'</div><div class="metric">B 独有 '+onlyB.length+'</div><details open><summary>共同文件（前 100）</summary><div class="file-path">'+common.slice(0,100).map(function(k){return esc(k);}).join('<br>')+'</div></details><details><summary>A 独有（前 100）</summary><div class="file-path">'+onlyA.slice(0,100).map(function(k){return esc(k);}).join('<br>')+'</div></details><details><summary>B 独有（前 100）</summary><div class="file-path">'+onlyB.slice(0,100).map(function(k){return esc(k);}).join('<br>')+'</div></details>';
    op.appendChild(box);
  }

  function favKey(f){ return [f.p,f.sp||"",f.d||"",f.n||"",f.s||0].join("|"); }
  function getFavorites(){ try{return JSON.parse(localStorage.catalogFavorites||"[]");}catch(e){return [];} }
  function isFavorite(f){ return getFavorites().some(function(x){return x.key===favKey(f);}); }
  function toggleFavorite(f){
    var list=getFavorites(), key=favKey(f), i=list.findIndex(function(x){return x.key===key;});
    if(i>=0) list.splice(i,1); else { var p=PKG[f.p]||{}, s=f.sp&&SUB[f.sp], y=s&&s.y!==undefined?s.y:p.y; list.push({key:key,p:f.p,sp:f.sp||"",d:f.d||"",n:f.n||"",e:f.e||"",s:f.s||0,brand:p.brand||"",year:y||null,kind:f.k||"other",kindLabel:C.labels.kind[f.k||"other"]||f.k||"其他"}); }
    localStorage.catalogFavorites=JSON.stringify(list); return i<0;
  }
  var PLAYABLE_FORMATS = {ogg:1, mp3:1, wav:1, m4a:1, aac:1, flac:1, amr:1, opus:1};
  var FORMAT_LABELS = {mid:'MIDI', midi:'MIDI', wma:'WMA', aif:'AIFF', aiff:'AIFF', ape:'APE', mka:'MKA', oga:'OGA', imy:'IMY', mxmf:'MXMF', mmf:'MMF', qcp:'QCP', pmd:'PMD'};
  function fileExt(f){
    var ext = String(f && f.e || '').toLowerCase().replace(/^\./, '');
    if (!ext && f && f.n) { var m = String(f.n).toLowerCase().match(/\.([a-z0-9]+)$/); ext = m ? m[1] : ''; }
    return ext;
  }
  function playable(f){ return !!PLAYABLE_FORMATS[fileExt(f)]; }
  function formatLabel(f){ var ext=fileExt(f); return FORMAT_LABELS[ext] || ext.toUpperCase() || '未知格式'; }
  function unsupportedReason(f){
    var ext=fileExt(f);
    if (!ext) return '未识别文件格式';
    if (ext === 'mid' || ext === 'midi') return 'MIDI 格式通常需要专用播放器或先转换为 WAV/MP3';
    return formatLabel(f) + ' 格式通常不受浏览器原生音频控件支持';
  }
  function playNext(){ if(S.playlistIndex + 1 >= S.playlist.length) return; S.playlistIndex++; playFile(S.playlist[S.playlistIndex]); }
  function playbackErrorText(audio){
    var code = audio && audio.error ? audio.error.code : 0;
    if (code === 1) return '播放已取消';
    if (code === 2) return '试听服务连接失败，请确认本地服务已启动';
    if (code === 3) return '浏览器无法解码该音频，请检查格式或转换为 WAV/MP3';
    if (code === 4) return '音频格式或试听地址不可用，请检查文件与服务';
    return '播放失败，请检查试听服务、文件路径或音频格式';
  }
  function playFile(f){
    var url=AUDIO_BASE+"/__audio?p="+encodeURIComponent(f.p)+"&d="+encodeURIComponent(f.d||"")+"&n="+encodeURIComponent(f.n||"");
    var p=PKG[f.p]||{}, s=f.sp&&SUB[f.sp], year=s ? yearText({y:s.y,r:s.r}) : yearText({y:p.y,r:p.r}), meta=[p.brand||"",s?s.name:(p.name||f.p),year !== "无" ? year : "年份未知",kindDisplay(f)].filter(Boolean).join(" · ");
    var a=document.querySelector("#audio-player"); if(!a){a=document.createElement("audio");a.id="audio-player";a.controls=true;a.style.cssText="position:fixed;bottom:12px;right:12px;z-index:80;max-width:calc(100vw - 24px)";document.body.appendChild(a);}
    a.title=f.n+" · "+meta; a.setAttribute("aria-label","正在播放："+f.n+"，"+meta); a.src=url; a.dataset.file=JSON.stringify(f); a.onended=function(){playNext();}; a.onerror=function(){updateNowPlaying(f,meta+" · "+playbackErrorText(a));}; a.play().catch(function(err){ if(err && err.name === 'AbortError') return; updateNowPlaying(f,meta+" · 浏览器阻止了自动播放，请点击播放器的播放按钮"); }); updateNowPlaying(f,meta);
  }
  function updateNowPlaying(f,meta){
    var box=$("now-playing"); if(!box)return; box.hidden=false; box.innerHTML='<b>正在播放</b><span class="now-name">'+esc(f.n||"未知文件")+'</span><span class="now-meta">'+esc(meta)+'</span><span class="now-kind">'+esc(kindDisplay(f))+'</span><button class="ghost small" data-now-fav="1">'+(isFavorite(f)?"已收藏":"收藏")+'</button>'; box.querySelector("[data-now-fav]").onclick=function(){toggleFavorite(f);updateNowPlaying(f,meta);renderFavorites();};
  }
  function renderFavorites(){
    var panel=$("file-panel"); if(!panel || !S.favoriteOnly)return;
    var list=getFavorites();
    panel.hidden=false; $("overlap-panel").hidden=true; $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true;
    panel.innerHTML='<h3>收藏铃声 <span class="d-note">共 '+list.length+' 条，保存在当前浏览器</span></h3>' + (list.length ? '<div class="favorite-list">'+list.map(function(f){return '<div class="favorite-row"><div class="favorite-main"><b>'+esc(f.n||"未知文件")+'</b><span>'+esc([f.brand||"未分类",f.year||"年份未知",f.kindLabel||kindDisplay(f),f.sp?((SUB[f.sp]||{}).name||f.sp):((PKG[f.p]||{}).name||f.p)].join(" · "))+'</span><small>'+esc([f.d,f.n].filter(Boolean).join("/"))+'</small></div><button class="ghost small" data-fav-play="'+esc(f.key)+'">▶ 播放</button><button class="ghost small" data-fav-remove="'+esc(f.key)+'">移除</button></div>';}).join('')+'</div>' : '<p class="d-note">还没有收藏铃声。点击播放条中的“收藏”即可保存。</p>');
  }
  function renderPlaylist(){
    var panel=$("file-panel"); if(!panel || !S.playlistOnly)return;
    panel.hidden=false; $("overlap-panel").hidden=true; $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true;
    panel.innerHTML='<h3>播放队列 <span class="d-note">共 '+S.playlist.length+' 条</span></h3>'+(S.playlist.length?'<div class="favorite-list">'+S.playlist.map(function(f,i){return '<div class="favorite-row"><div class="favorite-main"><b>'+esc(f.n||"未知文件")+'</b><span>'+esc([f.d,kindDisplay(f)].filter(Boolean).join(" · "))+'</span></div><button class="ghost small" data-queue-play="'+i+'">播放</button><button class="ghost small" data-queue-remove="'+i+'">移除</button></div>';}).join('')+'</div>':'<p class="d-note">播放队列为空。打开文件浏览后，可以使用“加入队列”。</p>');
  }
  function removeFavorite(key){var list=getFavorites().filter(function(f){return f.key!==key;});localStorage.catalogFavorites=JSON.stringify(list);renderFavorites();}
  function downloadText(name,text,type){var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type:type}));a.download=name;a.click();setTimeout(function(){URL.revokeObjectURL(a.href);},500);}
  function exportFavoritesJson(){downloadText('catalog_favorites.json',JSON.stringify(getFavorites(),null,2),'application/json;charset=utf-8');}
  function exportFavoritesCsv(){
    var rows=getFavorites(), headers=['key','p','sp','d','n','e','s','brand','year','kind','kindLabel'];
    var csv=[headers].concat(rows.map(function(r){return headers.map(function(k){return r[k]===undefined?'':r[k];});})).map(function(row){return row.map(function(v){return '"'+String(v).replace(/"/g,'""')+'"';}).join(',');}).join('\\r\\n');
    downloadText('catalog_favorites.csv','\\ufeff'+csv,'text/csv;charset=utf-8');
  }
  function parseCsvLine(line){var out=[],cur='',quoted=false;for(var i=0;i<line.length;i++){var c=line[i];if(c==='"'&&quoted&&line[i+1]==='"'){cur+='"';i++;}else if(c==='"'){quoted=!quoted;}else if(c===','&&!quoted){out.push(cur);cur='';}else cur+=c;}out.push(cur);return out;}
  function importFavoritesText(text,name){
    var rows=[];
    if(/\\.json$/i.test(name)){rows=JSON.parse(text);if(!Array.isArray(rows))throw new Error('JSON 必须是收藏数组');}
    else {var lines=text.replace(/^\\ufeff/,'').split(/\\r?\\n/).filter(Boolean), headers=parseCsvLine(lines.shift()||'');rows=lines.map(function(line){var vals=parseCsvLine(line),r={};headers.forEach(function(h,i){r[h]=vals[i]||'';});return r;});}
    var valid=rows.filter(function(r){return r&&r.p&&r.n;}).map(function(r){r.key=r.key||favKey(r);return r;});
    var merged=getFavorites(), seen={};merged.forEach(function(r){seen[r.key]=1;});valid.forEach(function(r){if(!seen[r.key]){merged.push(r);seen[r.key]=1;}});localStorage.catalogFavorites=JSON.stringify(merged);renderFavorites();alert('已导入 '+valid.length+' 条收藏，去重后共 '+merged.length+' 条。');
  }
  function firstAudio(pkgId, cb){ filesFor(SUB[pkgId]?SUB[pkgId].pkg:pkgId,function(rows){var f=rows.find(function(x){return playable(x) && x.n && (!SUB[pkgId] || x.sp===pkgId);}); if(f)cb(f); else { var any=rows.find(function(x){return x.e && x.n && (!SUB[pkgId] || x.sp===pkgId);}); if(any) updateNowPlaying(any, unsupportedReason(any)); }}); }
  function playPackage(pkgId){ firstAudio(SUB[pkgId]?SUB[pkgId].pkg:pkgId,function(f){if(SUB[pkgId])f=Object.assign({},f,{sp:pkgId});playFile(f);}); }
  function renderAnalysis() {
    var fp = $("file-panel"), op = $("overlap-panel");
    fp.hidden = S.analysis !== "files"; op.hidden = S.analysis !== "overlap";
    if (S.analysis === "files") {
      if (S.filePkg && !FILE_BY_PKG[SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg]) { fp.innerHTML = '<h3>文件级浏览</h3><p class="d-note">正在加载该包的文件清单…</p>'; filesFor(SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg, function(){ renderAnalysis(); }); return; }
      var target = (S.filePkg && (PKG[S.filePkg] || SUB[S.filePkg])) || null;
      if (!target) { fp.innerHTML = '<h3>文件级浏览</h3><p class="d-note">请从包详情中打开文件列表，文件索引按包按需加载。</p>'; return; }
      var pkgId = SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg;
      var q = S.fileQ.trim().toLowerCase(), rows = (FILE_BY_PKG[pkgId] || []).filter(function (f) { if (SUB[S.filePkg] && f.sp !== S.filePkg) return false;
        var path = [f.p, f.sp || "", f.d, f.n, f.e].join(" ").toLowerCase();
        if (q && path.indexOf(q) < 0) return false;
        if (S.fileExt && f.e !== S.fileExt) return false;
        if (S.fileMin !== null && f.s < S.fileMin) return false;
        if (S.fileMax !== null && f.s > S.fileMax) return false;
        return true;
      });
      var exts = {}; rows.forEach(function (f) { if (f.e) exts[f.e] = 1; });
      var pages = Math.max(1, Math.ceil(rows.length / S.filePageSize)); if (S.filePage > pages) S.filePage = pages;
      var pageRows = rows.slice((S.filePage-1)*S.filePageSize, S.filePage*S.filePageSize);
      fp.innerHTML = '<div class="panel-head"><h3>文件级浏览 · '+esc(target.name||S.filePkg)+' <span class="d-note">匹配 ' + fmtNum(rows.length) + '</span></h3>' + (S.detailReturn ? '<button class="ghost small" id="file-back-detail">返回详情</button>' : '') + '</div>' +
        '<div class="analysis-tools"><input id="file-q" placeholder="包内搜索文件名/目录" value="'+esc(S.fileQ)+'"><select id="file-ext"><option value="">全部格式</option>' + Object.keys(exts).sort().map(function(e){return '<option value="'+esc(e)+'"'+(S.fileExt===e?' selected':'')+'>'+esc(e)+'</option>';}).join('') + '</select>' +
        '<input id="file-min" type="number" placeholder="最小字节数" value="'+(S.fileMin===null?'':S.fileMin)+'"><input id="file-max" type="number" placeholder="最大字节数" value="'+(S.fileMax===null?'':S.fileMax)+'"></div>' +
        '<div class="file-list"><table class="analysis-table"><thead><tr><th>子包</th><th>目录/文件名</th><th>格式</th><th>大小</th><th>操作</th></tr></thead><tbody>' + pageRows.map(function(f){ var can=playable(f), ext=fileExt(f), formatText=(ext==='mid'||ext==='midi')?'MIDI（需转换）':(f.e||'—'); return '<tr><td>'+esc(f.sp||f.p)+'</td><td class="file-path">'+esc([f.d,f.n].filter(Boolean).join('/') )+'</td><td>'+esc(formatText)+'</td><td class="num">'+fmtSize(f.s)+'</td><td>'+(can?'<button class="ghost small" data-play="'+esc(f.p)+'" data-dir="'+esc(f.d||'')+'" data-name="'+esc(f.n||'')+'">播放</button> <button class="ghost small" data-queue-add="'+esc(JSON.stringify(f))+'">加入队列</button>':'<span class="d-note" title="'+esc(unsupportedReason(f))+'">不可直接播放</span>')+'</td></tr>';}).join('') + '</tbody></table></div><div class="pager"><button id="file-prev">‹</button><span>'+S.filePage+' / '+pages+'</span><button id="file-next">›</button></div>';
      var backDetail=$("file-back-detail"); if(backDetail) backDetail.onclick=function(){var id=S.detailReturn;S.detailReturn="";S.analysis="";render();if(id)openDrawer(id);};
      $("file-q").oninput=function(){S.fileQ=this.value;S.filePage=1;renderAnalysis();}; $("file-ext").onchange=function(){S.fileExt=this.value;S.filePage=1;renderAnalysis();}; $("file-min").onchange=function(){S.fileMin=parseInt(this.value,10);if(isNaN(S.fileMin))S.fileMin=null;S.filePage=1;renderAnalysis();}; $("file-max").onchange=function(){S.fileMax=parseInt(this.value,10);if(isNaN(S.fileMax))S.fileMax=null;S.filePage=1;renderAnalysis();}; $("file-prev").onclick=function(){if(S.filePage>1){S.filePage--;renderAnalysis();}}; $("file-next").onclick=function(){if(S.filePage<pages){S.filePage++;renderAnalysis();}};
    } else if (S.analysis === "overlap") {
      op.innerHTML = '<h3>重复 / 重叠分析 <span class="d-note">近重复组 '+C.dup_groups.length+' · 重叠关系 '+OVERLAPS.length+'</span></h3>' +
        '<h4>近重复组</h4><table class="analysis-table"><thead><tr><th>组</th><th>代表包</th><th>成员</th><th>相似度</th></tr></thead><tbody>' + C.dup_groups.map(function(g){return '<tr><td>'+esc(g.id)+'</td><td><a class="analysis-link" data-open="'+esc(g.primary)+'">'+esc((PKG[g.primary]||{}).name||g.primary)+'</a></td><td>'+g.members.map(function(id){return '<a class="analysis-link" data-open="'+esc(id)+'">'+esc((PKG[id]||{}).name||id)+'</a>';}).join('、')+'</td><td>'+esc((g.min_jaccard*100).toFixed(1))+'%</td></tr>';}).join('')+'</tbody></table>'+
        '<h4>重叠包对（按共享音频数降序）</h4><table class="analysis-table"><thead><tr><th>包 A</th><th>包 B</th><th>共享</th><th>Jaccard</th><th>关系</th><th>差异</th></tr></thead><tbody>'+OVERLAPS.slice().sort(function(a,b){return b.shared-a.shared;}).map(function(o){return '<tr><td><a class="analysis-link" data-open="'+esc(o.a)+'">'+esc(o.an)+'</a></td><td><a class="analysis-link" data-open="'+esc(o.b)+'">'+esc(o.bn)+'</a></td><td class="num">'+fmtNum(o.shared)+'</td><td class="num">'+(o.jaccard*100).toFixed(1)+'%</td><td>'+esc(o.kind)+'</td><td><button class="ghost small" data-diff-a="'+esc(o.a)+'" data-diff-b="'+esc(o.b)+'">查看文件差异</button></td></tr>';}).join('')+'</tbody></table>';
    }
  }

  function render() {
    if (S.favoriteOnly) { renderFavorites(); return; }
    if (S.playlistOnly) { renderPlaylist(); return; }
    renderAnalysis();
    if (S.analysis) { $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true; return; }
    $("cards").hidden=false; $("pager").hidden=false;
    var list = filtered();
    renderNavigation(list);
    var total = list.length;
    var pages = Math.max(1, Math.ceil(total / S.pageSize));
    if (S.page > pages) S.page = pages;
    var start = (S.page - 1) * S.pageSize;
    var pageItems = list.slice(start, start + S.pageSize);

    var info = $("result-info");
    var scope = S.view === "all" ? "条目（整包 + 子包）" : (S.view === "pkg" ? "整包" : (S.view === "sub" ? "子包" : "整理候选"));
    info.innerHTML = "匹配 <b>" + fmtNum(total) + "</b> / " + fmtNum(ITEMS.length) + " 个" + scope + "（" +
      C.stats.packages + " 包 + " + C.subpackages.length + " 子包）" +
      (total ? "　·　第 <b>" + S.page + "</b> / " + pages + " 页（显示 " + (start + 1) + "–" + Math.min(start + S.pageSize, total) + "）" : "");

    $("cards").innerHTML = pageItems.map(cardHtml).join("");
    $("empty").hidden = total > 0;

    renderPager(pages, total);
    writeHash();
  }

  function renderPager(pages, total) {
    var pager = $("pager");
    pager.innerHTML = "";
    if (pages <= 1) return;
    function btn(label, page, disabled, cls) {
      var b = el("button", cls || "", label);
      b.type = "button";
      if (disabled) b.disabled = true;
      b.onclick = function () { S.page = page; render(); window.scrollTo({ top: 0, behavior: "smooth" }); };
      pager.appendChild(b);
      return b;
    }
    btn("‹ 上一页", S.page - 1, S.page <= 1);
    var set = {};
    set[1] = true; set[pages] = true;
    for (var i = S.page - 2; i <= S.page + 2; i++) if (i >= 1 && i <= pages) set[i] = true;
    var nums = Object.keys(set).map(Number).sort(function (a, b) { return a - b; });
    var prev = 0;
    nums.forEach(function (n) {
      if (prev && n - prev > 1) pager.appendChild(el("span", "ellipsis", "…"));
      btn(String(n), n, false, n === S.page ? "on" : "");
      prev = n;
    });
    btn("下一页 ›", S.page + 1, S.page >= pages);
    var jump = el("span", "jump");
    jump.innerHTML = "到第 <input type='number' min='1' max='" + pages + "' value='" + S.page + "'> 页";
    pager.appendChild(jump);
    var inp = jump.querySelector("input");
    inp.addEventListener("change", function () {
      var n = parseInt(inp.value, 10);
      if (!isNaN(n)) { S.page = Math.min(pages, Math.max(1, n)); render(); window.scrollTo({ top: 0, behavior: "smooth" }); }
    });
  }

  /* ---------- 详情抽屉 ---------- */
  function hintStr(h) {
    var y;
    if (h.y !== null && h.y !== undefined) y = h.y + (h.c ? "（" + confLabel(h.c) + "）" : "");
    else if (h.r) y = h.r[0] + "–" + h.r[1];
    else y = "无";
    return y;
  }
  function subLine(s, isSub) {
    var y = hintStr(s);
    return '<div class="sub-item' + (isSub ? " active" : "") + '">' +
      '<span class="nm">' + esc(s.name) + " <span class='d-note'>· " + fmtNum(s.audio) + " 音频 · " + esc(s.id) + "</span></span>" +
      "<span class='yr'>" + esc(y) + "</span></div>";
  }

  // 打开条目详情：子包显示父包并可跳回父包；父包列出全部子包
  function openDrawer(id) {
    var item = PKG[id] || SUB[id];
    if (!item) return;
    var isSub = !!SUB[id];
    var drawer = $("drawer"), mask = $("drawer-mask");
    if (!drawer || !mask) return;
    var headEl = drawer.querySelector(".drawer-head h3");
    var bodyEl = drawer.querySelector(".drawer-body");
    var h = "", d = "";

    if (isSub) {
      var s = item, par = PKG[s.pkg] || {};
      d += '<div class="d-sec quick-play"><h4>快速试听</h4><button class="ghost small" data-play-package="' + esc(s.id) + '">▶ 试听第一个铃声</button> <button class="ghost small" data-files="' + esc(s.id) + '">打开文件浏览</button></div>';
      var fam = [s.os_family, s.os_version].filter(Boolean).join(" ") || "—";
      var fmts = s.formats || {};
      var fmtStr = Object.keys(fmts).sort(function (a, b) { return fmts[b] - fmts[a]; })
        .map(function (k) { return k + " " + fmts[k]; }).join("、") || "—";
      var hintDetail = s.y !== null && s.y !== undefined
        ? s.y + "（来源：" + srcLabel(s.src) + "，置信度：" + confLabel(s.c) + "）"
        : (s.r ? s.r[0] + "–" + s.r[1] + "（来源：" + srcLabel(s.src) + "，置信度：" + confLabel(s.c) + "）" : "无（未给出年份）");
      h = esc(s.name);
      d += '<div class="d-sec"><h4>所属父包</h4><div class="d-back">' +
        '<a href="#" class="link" data-open="' + esc(s.pkg) + '">↰ ' + esc(s.pname || par.name || s.pkg) +
        "（" + esc(s.pkg) + "，整包 " + fmtNum(par.audio || 0) + " 音频）</a></div></div>";
      d += '<div class="d-sec"><h4>基本信息</h4><dl class="d-kv">' +
        "<dt>编号</dt><dd>" + esc(s.id) + "</dd>" +
        "<dt>子包名</dt><dd>" + esc(s.name) + "</dd>" +
        "<dt>品牌</dt><dd>" + esc(s.brand || par.brand || "—") + "</dd>" +
        "<dt>父包路径</dt><dd>" + esc(par.path || "—") + "</dd>" +
        "<dt>年份提示</dt><dd>" + esc(hintDetail) + (s.src === "parent" ? "　<span class='d-note'>（无独立年份，继承父包）</span>" : "") + "</dd>" +
        "<dt>粒度</dt><dd>" + (s.granularity === "file" ? "file（逐条已归类）" : "package（整包，未逐条归类）") + "</dd>" +
        "<dt>系统</dt><dd>" + esc(fam) + "</dd>" +
        "</dl></div>";
      var kinds = s.kinds || {};
      var kindStr = Object.keys(kinds).filter(function (k) { return kinds[k] > 0; })
        .sort(function (a, b) { return kinds[b] - kinds[a]; })
        .map(function (k) { return (C.labels.kind[k] || k) + " " + kinds[k]; }).join("、") || "—";
      d += '<div class="d-sec"><h4>音频与体量</h4><dl class="d-kv">' +
        "<dt>音频文件</dt><dd>" + fmtNum(s.audio) + "</dd>" +
        "<dt>音频体积</dt><dd>" + fmtSize(s.bytes) + "</dd>" +
        "<dt>音频类型</dt><dd>" + esc(kindStr) + "</dd>" +
        "<dt>格式</dt><dd>" + esc(fmtStr) + "</dd>" +
        (s.subdirs && Object.keys(s.subdirs).length ? "<dt>二级目录</dt><dd>" + esc(Object.keys(s.subdirs).slice(0, 8).join("、")) + (Object.keys(s.subdirs).length > 8 ? " 等" : "") + "</dd>" : "") +
        "</dl></div>";
      if (s.source === "supplement") {
        d += '<div class="d-sec"><h4>来源</h4><div class="d-note">本子包由「补充拆包 v2」从父包顶层子目录拆分而来（只读 zip 目录项），' +
          "字段口径与旧索引子包一致。</div></div>";
      }
    } else {
      var p = item;
      var subs = SUB_OF[id] || [];
      var pk = p.kinds || {};
      var kStr = Object.keys(pk).filter(function (k) { return pk[k] > 0; })
        .sort(function (a, b) { return pk[b] - pk[a]; })
        .map(function (k) { return (C.labels.kind[k] || k) + " " + pk[k]; }).join("、") || "—";
      var pf = p.formats || {};
      var pFmt = Object.keys(pf).sort(function (a, b) { return pf[b] - pf[a]; })
        .map(function (k) { return k + " " + pf[k]; }).join("、") || "—";
      var pHint = p.y !== null && p.y !== undefined
        ? p.y + "（来源：" + srcLabel(p.src) + "，置信度：" + confLabel(p.c) + "）"
        : (p.r ? p.r[0] + "–" + p.r[1] + "（来源：" + srcLabel(p.src) + "，置信度：" + confLabel(p.c) + "）" : "无（未给出年份）");
      h = esc(p.name);
      d += '<div class="d-sec"><h4>基本信息</h4><dl class="d-kv">' +
        "<dt>编号</dt><dd>" + esc(p.id) + "</dd>" +
        "<dt>品牌</dt><dd>" + esc(p.brand || "—") + "</dd>" +
        "<dt>路径</dt><dd>" + esc(p.path) + "</dd>" +
        "<dt>年份提示</dt><dd>" + esc(pHint) + "</dd>" +
        "<dt>粒度</dt><dd>" + (p.granularity === "file" ? "file（逐条已归类）" : "package（整包，未逐条归类）") + "</dd>" +
        "<dt>系统</dt><dd>" + esc([p.os_family, p.os_version].filter(Boolean).join(" ") || "—") + (p.os_line ? " · " + esc(p.os_line + (p.os_line_version ? " " + p.os_line_version : "")) : "") + "</dd>" +
        "</dl></div>";
      d += '<div class="d-sec quick-play"><h4>快速试听</h4><button class="ghost small" data-play-package="' + esc(p.id) + '">▶ 试听第一个铃声</button> <button class="ghost small" data-files="' + esc(p.id) + '">打开文件浏览</button></div>';
      d += '<div class="d-sec"><h4>音频与体量</h4><dl class="d-kv">' +
        "<dt>音频文件</dt><dd>" + fmtNum(p.audio) + "（去重 " + fmtNum(p.audio_unique) + "，包内重复 " + fmtNum(p.dup_intra) + "）</dd>" +
        "<dt>压缩包</dt><dd>" + fmtSize(p.size_bytes) + " · " + fmtNum(p.file_count) + " 个条目</dd>" +
        "<dt>音频类型</dt><dd>" + esc(kStr) + "</dd>" +
        "<dt>格式</dt><dd>" + esc(pFmt) + "</dd>" +
        "</dl></div>";
      if (p.special || p.dup_group || p.overlaps || p.split) {
        d += '<div class="d-sec"><h4>标记</h4><dl class="d-kv">' +
          (p.special ? "<dt>特殊包</dt><dd>是（特类/非主流机型）</dd>" : "") +
          (p.dup_group ? "<dt>近重复组</dt><dd>" + esc(p.dup_group) + (p.dup_primary ? " · 组内代表包" : "") + "</dd>" : "") +
          (p.overlaps ? "<dt>重叠</dt><dd>与 " + p.overlaps + " 个包存在音频重叠</dd>" : "") +
          (p.split ? "<dt>子包</dt><dd>已拆出 " + p.subpackage_count + " 个子包" + (p.supplement_split ? "（补充拆包 v2）" : "（旧规则）") + "</dd>" : "") +
          (p.entry ? "<dt>文件时间</dt><dd>" + esc(p.entry) + "</dd>" : "") +
          "</dl></div>";
      }
      if (p.review_ev) {
        d += '<div class="d-sec"><h4>年份核查依据</h4><div class="d-evidence">' + esc(p.review_ev) +
          (p.review_src ? '<div class="src">出处：' + esc(p.review_src) + "</div>" : "") +
          '<div class="d-note" style="margin-top:4px">结论：' + esc(p.review === "leave" ? "留空（未给出单一年份）" : "已补充年份") +
          (p.review_group ? " · 分组：" + esc(p.review_group) : "") + "</div></div></div>";
      }
      if (subs.length) {
        var ss = subs.slice().sort(function (a, b) { return b.audio - a.audio; });
        d += '<div class="d-sec"><h4>子包（' + subs.length + "）· 点击查看</h4><div class='sub-list'>" +
          ss.map(function (x) {
            return '<div class="sub-item clickable" data-open="' + esc(x.id) + '">' +
              '<span class="nm">' + esc(x.name) + " <span class='d-note'>· " + fmtNum(x.audio) + " 音频 · " + esc(x.id) + "</span></span>" +
              "<span class='yr'>" + esc(hintStr(x)) + " ›</span></div>";
          }).join("") + "</div></div>";
      }
    }

    headEl.innerHTML = h;
    bodyEl.innerHTML = d;
    drawer.classList.add("open");
    mask.classList.add("open");
    drawer.setAttribute("data-id", id);
    drawer.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    bodyEl.scrollTop = 0;
  }
  function closeDrawer() {
    var dr = $("drawer"), mk = $("drawer-mask");
    if (!dr || !mk) return;
    dr.classList.remove("open");
    mk.classList.remove("open");
    dr.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
    writeHash();
  }

  /* ---------- 事件绑定 ---------- */
  function debounce(fn, ms) {
    var t;
    return function () { clearTimeout(t); var a = arguments; t = setTimeout(function () { fn.apply(null, a); }, ms); };
  }

  function initEvents() {
    $("q").addEventListener("input", debounce(function (e) {
      S.q = e.target.value; S.page = 1; render();
    }, 120));
    $("file-view").addEventListener("click", function(){ S.favoriteOnly=false; S.playlistOnly=false; S.detailReturn=""; S.analysis = S.analysis === "files" ? "" : "files"; render(); });
    $("overlap-view").addEventListener("click", function(){ S.favoriteOnly=false; S.playlistOnly=false; S.analysis = S.analysis === "overlap" ? "" : "overlap"; render(); });
    $("favorites-view").addEventListener("click", function(){ S.analysis=""; S.playlistOnly=false; S.favoriteOnly=!S.favoriteOnly; render(); });
    $("favorites-export-json").addEventListener("click", exportFavoritesJson);
    $("favorites-export-csv").addEventListener("click", exportFavoritesCsv);
    $("favorites-import").addEventListener("click", function(){ $("favorites-import-file").click(); });
    $("favorites-import-file").addEventListener("change", function(e){ var file=e.target.files[0]; if(!file)return; var reader=new FileReader(); reader.onload=function(){ try{importFavoritesText(reader.result,file.name);}catch(err){alert('收藏导入失败：'+err.message);} e.target.value=''; }; reader.readAsText(file,'utf-8'); });
    $("playlist-view").addEventListener("click", function(){ S.analysis=""; S.favoriteOnly=false; S.playlistOnly=!S.playlistOnly; render(); });
    $("export-view").addEventListener("click", function(){ exportCurrent(); });
    $("export-md").addEventListener("click", function(){ exportMarkdown(); });
    $("save-filter").addEventListener("click", function(){ saveFilter(); });
    $("print-view").addEventListener("click", function(){ window.print(); });
    $("theme-toggle").addEventListener("click", function(){ document.body.classList.toggle("dark-theme"); try{localStorage.catalogTheme=document.body.classList.contains("dark-theme")?"dark":"light";}catch(e){} });
    function submitSearch(){ S.q = $("q").value.trim(); S.page = 1; render(); }
    $("q-submit").addEventListener("click", submitSearch);
    $("q").addEventListener("keydown", function(e){ if(e.key === "Enter"){ e.preventDefault(); submitSearch(); } });
    $("q-clear").addEventListener("click", function () {
      $("q").value = ""; S.q = ""; S.page = 1; render(); $("q").focus();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "j" || e.key === "k") {
        if (["INPUT","SELECT","TEXTAREA"].indexOf(document.activeElement.tagName) >= 0) return;
        var cards = Array.prototype.slice.call(document.querySelectorAll("#cards .card")); if (!cards.length) return;
        e.preventDefault(); S.selectedIndex = Math.max(0, Math.min(cards.length-1, S.selectedIndex + (e.key === "j" ? 1 : -1))); cards[S.selectedIndex].focus(); cards[S.selectedIndex].scrollIntoView({block:"nearest"});
      }
      if (e.key === "Enter" && document.activeElement && document.activeElement.classList.contains("card")) { openDrawer(document.activeElement.getAttribute("data-id")); }
      if (e.key === "/" && document.activeElement !== $("q") && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault(); $("q").focus();
      }
      if (e.key === "Escape") { closeDrawer(); }
    });

    var tabs = $("view-tabs");
    if (tabs) {
      tabs.addEventListener("click", function (e) {
        var b = e.target.closest("[data-view]");
        if (!b) return;
        S.view = b.getAttribute("data-view"); S.page = 1;
        initViewTabs(); render();
      });
    }

    $("y-from").addEventListener("input", debounce(function (e) {
      var v = parseInt(e.target.value, 10);
      S.yFrom = isNaN(v) ? null : v; S.page = 1; render();
    }, 150));
    $("y-to").addEventListener("input", debounce(function (e) {
      var v = parseInt(e.target.value, 10);
      S.yTo = isNaN(v) ? null : v; S.page = 1; render();
    }, 150));

    $("brand-apply").addEventListener("click", function(){ S.brand = S.pendingBrand; S.page = 1; S.alpha = ""; initFilters(); render(); var label = S.brand || "全部品牌"; var info = $("result-info"); if (info) { info.classList.add("flash-feedback"); setTimeout(function(){ info.classList.remove("flash-feedback"); }, 900); } });
    $("reset").addEventListener("click", function () {
      S.q = ""; S.view = "all"; S.src.clear(); S.conf.clear(); S.gran.clear(); S.family = ""; S.kind = ""; S.brand = ""; S.pendingBrand = ""; S.selectedId = ""; S.alpha = "";
      S.yFrom = null; S.yTo = null; S.dupOnly = false; S.page = 1;
      $("q").value = ""; $("y-from").value = ""; $("y-to").value = "";
      $("filter-family").value = "";
      initViewTabs(); initFilters(); render();
    });

    $("sort").addEventListener("change", function (e) { S.sort = e.target.value; S.page = 1; render(); });
    $("page-size").addEventListener("change", function (e) { S.pageSize = parseInt(e.target.value, 10); S.page = 1; render(); });

    $("cards").addEventListener("click", function (e) {
      var card = e.target.closest(".card");
      if (card && !e.target.closest("button")) { S.selectedId = card.getAttribute("data-id"); render(); var selected = $("cards").querySelector('[data-id="' + CSS.escape(S.selectedId) + '"]'); if (selected) selected.scrollIntoView({block:"nearest"}); }
      var play = e.target.closest("[data-play-package]");
      if (play) { e.preventDefault(); e.stopPropagation(); playPackage(play.getAttribute("data-play-package")); return; }
      var card = e.target.closest(".card");
      if (card) openDrawer(card.getAttribute("data-id"));
    });
    $("cards").addEventListener("focusin", function(e){ var card=e.target.closest(".card"); if(card){ S.selectedIndex=Array.prototype.indexOf.call($("cards").querySelectorAll(".card"),card); } });
    $("breadcrumbs").addEventListener("click", function(e){ if(e.target.closest("[data-crumb]")){S.view="all";S.brand="";S.alpha="";S.page=1;initFilters();render();} });
    $("cards").addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        var card = e.target.closest(".card");
        if (card) { e.preventDefault(); openDrawer(card.getAttribute("data-id")); }
      }
    });
    var dm = $("drawer-mask"), dc = $("drawer-close");
    if (dm) dm.addEventListener("click", closeDrawer);
    if (dc) dc.addEventListener("click", closeDrawer);

    // 抽屉内：点击父包链接 / 子包条目跳转
    var drawer = $("drawer");
    $("file-panel").addEventListener("click", function(e){var qa=e.target.closest("[data-queue-add]");if(qa){try{S.playlist.push(JSON.parse(qa.getAttribute("data-queue-add")));}catch(err){} return;} var b=e.target.closest("[data-play]");if(b){var f={p:b.getAttribute("data-play"),d:b.getAttribute("data-dir"),n:b.getAttribute("data-name"),e:(b.getAttribute("data-name").split('.').pop()||'').toLowerCase()};playFile(f);return;} var fp=e.target.closest("[data-fav-play]");if(fp){var f=getFavorites().find(function(x){return x.key===fp.getAttribute("data-fav-play")});if(f)playFile(f);return;} var fr=e.target.closest("[data-fav-remove]");if(fr){removeFavorite(fr.getAttribute("data-fav-remove"));return;} var qp=e.target.closest("[data-queue-play]");if(qp){S.playlistIndex=parseInt(qp.getAttribute("data-queue-play"),10)-1;playNext();return;} var qr=e.target.closest("[data-queue-remove]");if(qr){S.playlist.splice(parseInt(qr.getAttribute("data-queue-remove"),10),1);renderPlaylist();}});
    $("overlap-panel").addEventListener("click", function(e){ var b=e.target.closest("[data-diff-a]"); if(b){ renderOverlapDiff(b.getAttribute("data-diff-a"),b.getAttribute("data-diff-b")); } });
    if (drawer) {
      drawer.addEventListener("click", function (e) {
        var pp = e.target.closest("[data-play-package]");
        if (pp) { e.preventDefault(); e.stopPropagation(); playPackage(pp.getAttribute("data-play-package")); return; }
        var fb = e.target.closest("[data-files]");
        if (fb) { S.analysis = "files"; S.filePkg = fb.getAttribute("data-files"); S.detailReturn = drawer.getAttribute("data-id") || S.filePkg; S.fileQ = ""; S.filePage = 1; render(); closeDrawer(); return; }
        var a = e.target.closest("[data-open]");
        if (!a) return;
        e.preventDefault();
        openDrawer(a.getAttribute("data-open"));
      });
    }
  }

  function exportMarkdown(){
    var rows = S.analysis === "files" ? ((S.filePkg && FILE_BY_PKG[S.filePkg]) || []) : (S.analysis === "overlap" ? OVERLAPS : filtered());
    var md = "# 系统铃声合集导出\\n\\n生成时间：" + new Date().toLocaleString("zh-CN") + "\\n\\n";
    if (S.analysis === "files") md += "| 包 | 子包 | 目录 | 文件名 | 格式 | 字节 |\\n|---|---|---|---|---|---|\\n" + rows.map(function(r){return "|"+[r.p,r.sp||"",r.d,r.n,r.e||"",r.s].join("|")+"|";}).join("\\n");
    else if (S.analysis === "overlap") md += "| 包 A | 包 B | 共享 | Jaccard | 类型 |\\n|---|---|---:|---:|---|\\n" + rows.map(function(r){return "|"+[r.an||r.a,r.bn||r.b,r.shared,(r.jaccard*100).toFixed(1)+"%",r.kind].join("|")+"|";}).join("\\n");
    else md += "| 编号 | 名称 | 品牌 | 年份 | 来源 | 置信度 | 音频 |\\n|---|---|---|---|---|---|---:|\\n" + rows.map(function(r){return "|"+[r.id,r.name,r.brand,yearText(r),r.src||"",r.c||"",r.audio].join("|")+"|";}).join("\\n");
    var a=document.createElement("a"); a.href=URL.createObjectURL(new Blob([md],{type:"text/markdown;charset=utf-8"})); a.download="catalog_export.md"; a.click();
  }
  function saveFilter(){
    var name=window.prompt("给当前筛选起个名字：", "我的筛选"); if(!name)return;
    var saved; try{saved=JSON.parse(localStorage.catalogFilters||"[]");}catch(e){saved=[];}
    saved.push({name:name,hash:location.hash,at:new Date().toISOString()}); localStorage.catalogFilters=JSON.stringify(saved); alert("已保存筛选："+name);
  }
  function exportCurrent(){
    var rows = S.analysis === "files" ? FILES : (S.analysis === "overlap" ? OVERLAPS : filtered());
    var headers = S.analysis === "files" ? ["package","subpackage","directory","name","extension","bytes"] : (S.analysis === "overlap" ? ["package_a","package_b","shared","unique","jaccard","containment","kind"] : ["id","name","brand","year","source","confidence","audio"]);
    var vals = rows.map(function(r){ if(S.analysis === "files") return [r.p,r.sp||"",r.d,r.n,r.e,r.s]; if(S.analysis === "overlap") return [r.a,r.b,r.shared,r.unique,r.jaccard,r.containment,r.kind]; return [r.id,r.name,r.brand,yearText(r),r.src||"",r.c||"",r.audio]; });
    var csv = [headers].concat(vals).map(function(row){return row.map(function(v){return '"'+String(v===undefined?"":v).replace(/"/g,'""')+'"';}).join(',');}).join('\r\n');
    var blob = new Blob(["\ufeff"+csv],{type:"text/csv;charset=utf-8"}), a=document.createElement("a"); a.href=URL.createObjectURL(blob); a.download=(S.analysis||"catalog")+"_export.csv"; a.click(); setTimeout(function(){URL.revokeObjectURL(a.href);},500);
  }

  /* ---------- URL hash 状态（可收藏/分享筛选条件） ---------- */
  function readHash() {
    var h = (location.hash || "").replace(/^#/, "");
    if (!h) return;
    var ps = new URLSearchParams(h.startsWith("?") ? h.slice(1) : h);
    function g(k) { return ps.get(k); }
    if (g("q")) { S.q = g("q"); $("q").value = S.q; }
    if (g("view")) S.view = g("view");
    if (g("brand")) S.brand = g("brand");
    if (g("fam")) S.family = g("fam");
    if (g("sort")) { S.sort = g("sort"); $("sort").value = S.sort; }
    if (g("page")) { var n = parseInt(g("page"), 10); if (!isNaN(n) && n > 0) S.page = n; }
    if (g("size")) { var sz = parseInt(g("size"), 10); if (!isNaN(sz)) S.pageSize = sz; }
    if (g("yf")) { S.yFrom = parseInt(g("yf"), 10); $("y-from").value = S.yFrom; }
    if (g("yt")) { S.yTo = parseInt(g("yt"), 10); $("y-to").value = S.yTo; }
    (g("src") || "").split(",").filter(Boolean).forEach(function (x) { S.src.add(x); });
    (g("conf") || "").split(",").filter(Boolean).forEach(function (x) { S.conf.add(x); });
    (g("gran") || "").split(",").filter(Boolean).forEach(function (x) { S.gran.add(x); });
    if (g("dup") === "1") S.dupOnly = true;
    if (g("detail")) S.openId = g("detail");
  }
  function writeHash() {
    var ps = new URLSearchParams();
    if (S.q) ps.set("q", S.q);
    if (S.view !== "all") ps.set("view", S.view);
    if (S.brand) ps.set("brand", S.brand);
    if (S.family) ps.set("fam", S.family);
    if (S.sort !== "name-asc") ps.set("sort", S.sort);
    if (S.page > 1) ps.set("page", String(S.page));
    if (S.pageSize !== 48) ps.set("size", String(S.pageSize));
    if (S.yFrom !== null) ps.set("yf", String(S.yFrom));
    if (S.yTo !== null) ps.set("yt", String(S.yTo));
    if (S.src.size) ps.set("src", Array.from(S.src).join(","));
    if (S.conf.size) ps.set("conf", Array.from(S.conf).join(","));
    if (S.gran.size) ps.set("gran", Array.from(S.gran).join(","));
    if (S.dupOnly) ps.set("dup", "1");
    var dr = $("drawer");
    var sid = dr && dr.classList.contains("open") ? dr.getAttribute("data-id") : "";
    if (sid) ps.set("detail", sid);
    var str = ps.toString();
    var url = location.pathname + location.search + (str ? "#" + str : "");
    try { history.replaceState(null, "", url); } catch (e) { /* file:// 下个别环境不支持 */ }
  }

  /* ---------- 启动 ---------- */
  readHash();
  initHeader();
  initStats();
  initFilters();
  initEvents();
  render();
  if (S.openId) { openDrawer(S.openId); S.openId = null; }
})();
