(function () {
  "use strict";
  var C = window.CATALOG;
  var dataScript = document.getElementById("catalog-data");
  if (dataScript && dataScript.dataset && dataScript.dataset.version &&
      (!C || dataScript.dataset.version !== C.cache_version)) {
    document.body.insertAdjacentHTML("beforeend", "<pre style='padding:20px'>目录数据未就绪或版本不匹配。请在目录重建完成后联网刷新。</pre>");
    return;
  }
  if (!C) { document.body.insertAdjacentHTML("beforeend", "<pre style='padding:20px'>未加载到目录数据（catalog_data.js）。请先用 python tools/build_catalog.py 生成。</pre>"); return; }

  var S = {
    q: "",
    fileSearch: false,     // 是否按包内文件名搜索（使用可选索引 name_index.js）
    analysis: "", // files=文件浏览，overlap=重复重叠
    filePkg: "",
    pendingFilePkg: "",
    fileQ: "",
    fileScope: "path",     // path=文件名或目录 | name=仅文件名（从文件名结果进入时）
    fileFocusRow: null,    // 待定位的包内原始行号（点击命中示例时设置）
    fileHighlightObj: null, // 当前高亮的文件行对象
    filePrev: null,        // 跳入文件名结果前的文件浏览状态，返回列表时还原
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
    favoriteGroup: "all",
    favoriteView: "all",
    favRenaming: "",
    favoriteTag: "all",          // 第 20 项：收藏按标签筛选（"all" / "__none" / 标签名）
    favTagRenaming: "",          // 第 20 项：按标签视图里正在重命名的标签
    statBrandMetric: "packages",
    statKindMode: "donut",
    qmFilter: new Set(),         // 第 24 步：按质量标记筛选（多选）
    qmPanelTab: "",              // 第 24 步：质量标记面板当前页签（空=全部已标记）
    fileQm: "",                  // 第 24 步：文件浏览按质量标记筛选（""=全部，"none"=未标记）
    randomMode: "file",          // file=随机抽文件 | pkg=随机抽包
    randomPlayableOnly: true,
    randomCurrent: null,
    randomRecent: [],
    randomHistory: [],
    randomCount: 0,
    randomBusy: false,
    randomBlocked: false,
    randomHint: "",
    playlistOnly: false,
    playlist: [],
    playlistIndex: -1,
    detailReturn: "",
    displayMode: "cards",
    intakeItems: [],             // 第 25 步：新包入库向导队列（只存在内存，不上传）
    intakeSeq: 0,
    intakeStaging: ".\\铃声待上传",
    intakeNetdisk: "铃声音效合集",
    intakeHistory: [],
    intakeLastExport: null
  };
  /* 主题（浅色/深色/跟随系统）在启动时由 initTheme() 统一应用 */
  var PKG = Object.create(null);
  var SUB = Object.create(null);
  var SUB_OF = Object.create(null);   // 父包 id -> 子包列表
  // 手机与电脑使用各自页面的同源端口。离线打开仅供浏览，不能借用本机管理凭据。
  var LOCAL_SERVICE_ORIGIN = "";
  var LOCAL_ADMIN = location.protocol === "http:" &&
    ["localhost", "127.0.0.1", "::1", "[::1]"].indexOf((location.hostname || "").toLowerCase()) >= 0;
  // 只读外观（手机 / 局域网 / 离线 file://）：隐藏仅本机有意义的浏览器本地工具入口。
  // 这些入口有的只写浏览器 localStorage，有的需桌面操作；保留节点以免破坏已绑定的事件。
  var READONLY_HIDDEN_NAV = { overlap: 1, intake: 1, backup: 1 };
  var READONLY_HIDDEN_IDS = ["hero-intake", "intake-view", "backup-view", "overlap-view",
    "favorites-export-json", "favorites-export-csv", "favorites-import", "save-filter"];
  function isReadonlyView() { return !LOCAL_ADMIN; }
  function applyReadonlyView() {
    if (!isReadonlyView() || !document.body) return false;
    document.body.classList.add("readonly-view");
    Array.prototype.forEach.call(document.querySelectorAll(".archive-nav-item[data-nav-action]"), function (el) {
      if (READONLY_HIDDEN_NAV[el.getAttribute("data-nav-action")]) el.hidden = true;
    });
    READONLY_HIDDEN_IDS.forEach(function (id) { var el = $(id); if (el) el.hidden = true; });
    var mobile = document.querySelector(".mobile-bottom-nav");
    if (mobile) {
      // 移除移动底栏的本机工具项，并把剩余项按顺序重排索引，滑动指示器与网格继续等分。
      var kept = 0;
      Array.prototype.forEach.call(mobile.querySelectorAll(".mobile-nav-item[data-nav-action]"), function (el) {
        if (READONLY_HIDDEN_NAV[el.getAttribute("data-nav-action")]) {
          if (el.parentNode) el.parentNode.removeChild(el);
          return;
        }
        el.setAttribute("data-nav-index", String(kept++));
      });
      mobile.style.setProperty("--nav-count", String(kept || 1));
    }
    return true;
  }
  function servicePost(payload) {
    if (!LOCAL_ADMIN) return Promise.reject(new Error("请从本机服务页面管理"));
    // 凭据仅在本次操作的闭包中使用，不进 URL、缓存、导出数据或浏览器存储。
    return fetch("/__service/token", {
      cache: "no-store", mode: "same-origin", redirect: "error",
      headers: { "X-Ringtone-Bootstrap": "1" }
    }).then(function (r) {
      if (!r.ok) throw new Error("本机授权失败");
      return r.json();
    }).then(function (grant) {
      if (!grant || !grant.token) throw new Error("本机授权失败");
      return fetch("/__service", {
        method: "POST", cache: "no-store", mode: "same-origin", redirect: "error",
        headers: { "Content-Type": "application/json", "X-Ringtone-Token": grant.token },
        body: JSON.stringify(payload)
      });
    });
  }
  var AUDIO_BASE = LOCAL_SERVICE_ORIGIN;
  var FILE_BY_PKG = Object.create(null);
  var FILE_LOADING = Object.create(null);
  var FILE_QUIET = 0;   // >0 时文件清单加载不弹 toast（第 25 步：入库向导后台比对重复时静默加载）
  var OVERLAPS = C.overlap_pairs || [];
  /* ---------- 第 31 步（清单第 12 项）：PWA 更新提示（新 SW 先等待，提示后由用户点击刷新切换） ---------- */
  var PWA_WAITING = null;
  var PWA_UPDATE_DISMISSED = false;   // 本次页面会话里点过「稍后」，不再主动弹条；刷新后若仍有等待中的新版本会再次提示
  var PWA_RELOADING = false;
  var PWA_REG = null;
  var PWA_LAST_CHECK = 0;
  function notify(message, kind, ms) {
    var region = $("toast-region"); if (!region) return;
    var toast = document.createElement("div"); toast.className = "toast " + (kind || "info"); toast.textContent = message; region.appendChild(toast);
    window.setTimeout(function () { toast.classList.add("out"); window.setTimeout(function () { if (toast.parentNode) toast.parentNode.removeChild(toast); }, 220); }, ms || 2600);
  }
  function showPwaUpdate(worker) {
    if (worker) PWA_WAITING = worker;
    if (!PWA_WAITING || PWA_UPDATE_DISMISSED) return;
    var box = $("pwa-update"); if (box) box.hidden = false;
  }
  function hidePwaUpdate() {
    var box = $("pwa-update"); if (box) box.hidden = true;
  }
  var PWA_INSTALL_PROMPT = null;
  function isStandaloneMode() {
    return (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
  }
  function pwaPlatform() {
    var ua = navigator.userAgent || "";
    var ios = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    if (ios) return "ios";
    if (/Edg\//.test(ua)) return "edge";
    if (/OPR\//.test(ua)) return "opera";
    if (/Firefox\//.test(ua)) return "firefox";
    if (/Chrome\//.test(ua)) return "chrome";
    if (/Safari\//.test(ua)) return "safari";
    return "other";
  }
  function openPwaGuide(force) {
    var mask = $("pwa-guide-mask"), box = $("pwa-guide"), body = $("pwa-guide-body");
    if (!mask || !box || !body) return;
    var plat = pwaPlatform(), steps = [], note = "";
    if (isStandaloneMode()) {
      steps = ["档案馆已经在独立窗口中运行。", "下次可以直接从桌面或任务栏的“铃声档案馆”图标打开。"];
      note = "如果桌面没有图标，可重新打开浏览器中的安装入口。";
    } else if (plat === "ios") {
      steps = ["用 Safari 打开本页。", "点击底部工具栏中间的“分享”按钮。", "在菜单里选择“添加到主屏幕”。", "确认名称为“铃声档案馆”，点“添加”。"];
      note = "iPhone / iPad 上只有 Safari 支持添加到主屏幕；添加到桌面后以全屏独立窗口运行，数据仍保存在本机。";
    } else if (plat === "chrome" || plat === "edge" || plat === "opera") {
      steps = ["点击浏览器地址栏右侧的“安装”图标（显示器加向下箭头）。", "或打开浏览器菜单，选择“安装应用 / 安装 系统铃声档案馆”。", "在弹出的窗口中确认安装，桌面会出现独立图标。"];
      note = "安装后无需浏览器标签页即可打开；页面数据和收藏仍保存在本机浏览器存储中。";
    } else if (plat === "firefox") {
      steps = ["Firefox 桌面版对 PWA 安装支持有限。", "可用浏览器菜单把本页加入书签，或改用 Chrome / Edge 打开后安装。"];
      note = "如果只需要离线查看，直接保留本页标签即可，Service Worker 仍会缓存页面。";
    } else if (plat === "safari") {
      steps = ["在 macOS 的 Safari 菜单栏选择“文件 → 添加到程序坞”。", "确认名称为“铃声档案馆”后添加。"];
      note = "较旧版本的 Safari 可能没有该菜单项，可改用 Chrome / Edge 安装。";
    } else {
      steps = ["打开浏览器菜单，寻找“安装应用”“安装到桌面”或“添加到主屏幕”。", "按提示确认即可。"];
      note = "如果菜单里没有安装入口，当前浏览器可能不支持 PWA，可改用 Chrome / Edge。";
    }
    body.innerHTML = '<p>把档案馆安装到桌面或主屏幕后，可以像普通应用一样从图标直接打开，窗口更干净，也支持离线查看已缓存的目录内容。</p>' +
      '<ol class="pwa-guide-steps">' + steps.map(function (s, i) { return '<li><b>' + (i + 1) + '</b><span>' + esc(s) + '</span></li>'; }).join("") + '</ol>' +
      '<div class="pwa-guide-note">' + esc(note) + '</div>' +
      '<div class="pwa-guide-actions"><button type="button" class="primary-action small" id="pwa-guide-ok">知道了</button></div>';
    box.hidden = false; mask.hidden = false;
    var ok = $("pwa-guide-ok"); if (ok) ok.onclick = closePwaGuide;
    if (force) { try { localStorage.catalogPwaGuideSeen = "1"; } catch (e) {} }
  }
  function closePwaGuide() {
    var mask = $("pwa-guide-mask"), box = $("pwa-guide");
    if (mask) mask.hidden = true;
    if (box) box.hidden = true;
  }
  function initPwaInstall() {
    var btn = $("pwa-install"); if (!btn) return;
    var mask = $("pwa-guide-mask"), close = $("pwa-guide-close");
    if (mask) mask.addEventListener("click", closePwaGuide);
    if (close) close.addEventListener("click", closePwaGuide);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closePwaGuide(); });
    function refresh() {
      if (isStandaloneMode()) { btn.hidden = true; return; }
      btn.hidden = false;
      btn.textContent = PWA_INSTALL_PROMPT ? "⤓ 安装应用" : "⤓ 安装指引";
      btn.title = PWA_INSTALL_PROMPT ? "把档案馆安装到桌面或主屏幕" : "查看把档案馆安装到桌面或主屏幕的方法";
    }
    window.addEventListener("beforeinstallprompt", function (e) {
      e.preventDefault();
      PWA_INSTALL_PROMPT = e;
      refresh();
    });
    window.addEventListener("appinstalled", function () {
      PWA_INSTALL_PROMPT = null;
      refresh();
      notify("已安装到桌面，可从桌面图标直接打开档案馆。", "success", 2600);
    });
    btn.addEventListener("click", function () {
      if (!PWA_INSTALL_PROMPT) { openPwaGuide(false); return; }
      PWA_INSTALL_PROMPT.prompt();
      PWA_INSTALL_PROMPT.userChoice.then(function (choice) {
        if (choice && choice.outcome === "accepted") notify("正在安装档案馆…", "success", 1800);
        PWA_INSTALL_PROMPT = null;
        refresh();
        if (choice && choice.outcome === "dismissed") openPwaGuide(false);
      }).catch(function () { PWA_INSTALL_PROMPT = null; refresh(); });
    });
    refresh();
    var seen = false; try { seen = localStorage.catalogPwaGuideSeen === "1"; } catch (e) {}
    if (/[?&]pwa=guide/.test(location.search)) { window.setTimeout(function () { openPwaGuide(false); }, 300); return; }
    if (!seen && !isStandaloneMode() && pwaPlatform() === "ios") {
      window.setTimeout(function () {
        var s2 = false; try { s2 = localStorage.catalogPwaGuideSeen === "1"; } catch (e) {}
        if (!s2 && !PWA_INSTALL_PROMPT && !isStandaloneMode()) openPwaGuide(true);
      }, 2600);
    }
  }
  var SERVICE_STATUS_BASE = LOCAL_SERVICE_ORIGIN;
  /* 第 17 项（清单）：手机访问二维码——服务面板默认展开（局域网模式），可收起/展开；导出 PNG 走离屏 Canvas */
  var SERVICE_QR_COLLAPSED = false;
  function setLocalStatus(mode, text, title) {
    var box = $("local-status"), label = $("local-status-text");
    if (!box || !label) return;
    label.textContent = text;
    box.classList.remove("offline", "lan");
    if (mode === "offline") box.classList.add("offline");
    if (mode === "lan") box.classList.add("lan");
    box.title = title || text;
  }
  var LOCAL_SERVICE_DATA = null;
  var SERVICE_PROBED = false;    // 第 32 步：至少完成过一次 /__status 探测
  var SERVICE_OFFLINE = false;   // 第 32 步：最近一次探测失败（本地服务未运行）
  function fmtUptime(sec) {
    sec = Math.max(0, parseInt(sec, 10) || 0);
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    if (h > 0) return h + " 小时 " + m + " 分";
    if (m > 0) return m + " 分 " + s + " 秒";
    return s + " 秒";
  }
  function fmtClock(ts) {
    if (!ts) return "—";
    var d = new Date(ts * 1000);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0") + " " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }
  function applyServiceCaps(data) {
    var ok = !(data && data.ffmpeg === false);
    if (ok === SERVICE_CAP_FFMPEG) return;
    SERVICE_CAP_FFMPEG = ok;
    STATS_CACHE = null;
    var sp = $("stats-panel");
    if (sp && !sp.hidden && typeof renderStats === "function") renderStats();
    var rp = $("random-panel");
    if (rp && !rp.hidden && typeof renderRandom === "function") renderRandom();
  }
  /* ---------- 第 22 项（素材库路径可配置）：服务面板里的素材库目录行 ----------
     设置保存在服务进程的数据目录 .workbuddy/library.json（不写 localStorage），
     换浏览器 / 手机局域网访问都读同一份配置；浏览… 在运行服务的电脑上弹文件夹选择框。 */
  var SERVICE_LIB_BUSY = false;
  var SERVICE_LIB_MSG = null;
  function serviceLibState(d) {
    var ok = !!(d && d.root_ok), root = (d && d.source_root) || "", custom = !!(d && d.root_custom), err = (d && d.root_error) || "";
    var state = ok ? (custom ? "custom" : "default") : "bad";
    var key = [state, root, err, SERVICE_LIB_BUSY ? "b" : "", SERVICE_LIB_MSG ? (SERVICE_LIB_MSG.kind + ":" + SERVICE_LIB_MSG.text) : ""].join("|");
    var html = '<div class="service-root-row"><div class="service-root-main"><span title="试听音频的来源目录">素材库目录（试听来源）</span><code title="' + esc(root) + '">' + esc(root || "未设置") + '</code></div>' +
      '<span class="service-root-state ' + (ok ? (custom ? "custom" : "") : "bad") + '">' + (ok ? (custom ? "自定义" : "默认") : "不可用") + '</span>' +
      '<div class="service-root-btns"><button type="button" class="ghost small" id="service-lib-pick"' + (SERVICE_LIB_BUSY ? " disabled" : "") + '>浏览…</button><button type="button" class="ghost small" id="service-lib-edit"' + (SERVICE_LIB_BUSY ? " disabled" : "") + '>输入路径</button>' + (custom ? '<button type="button" class="ghost small" id="service-lib-reset"' + (SERVICE_LIB_BUSY ? " disabled" : "") + '>恢复默认</button>' : '') + '</div></div>' +
      (ok ? '' : '<p class="service-root-warn">' + esc(err || "素材库目录不可用") + '。现在可以浏览目录，但试听会失败；请点「浏览…」或「输入路径」设置素材库根目录（包含各品牌子文件夹的那个文件夹）。</p>') +
      (SERVICE_LIB_MSG ? '<p class="service-root-msg ' + esc(SERVICE_LIB_MSG.kind || "") + '">' + esc(SERVICE_LIB_MSG.text) + '</p>' : '');
    return { key: key, html: html };
  }
  function bindServiceLibButtons() {
    var pick = $("service-lib-pick"); if (pick) pick.onclick = serviceLibraryPick;
    var edit = $("service-lib-edit"); if (edit) edit.onclick = serviceLibraryEdit;
    var reset = $("service-lib-reset"); if (reset) reset.onclick = serviceLibraryReset;
  }
  function serviceLibraryPost(payload, okText, failText) {
    servicePost(payload)
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "服务返回异常（HTTP " + r.status + "）" }; }); })
      .then(function (j) {
        SERVICE_LIB_BUSY = false;
        if (j && j.ok) {
          if (j.cancelled) { SERVICE_LIB_MSG = null; notify("未选择目录，素材库保持不变", "info", 1800); }
          else {
            var lb = j.library || {};
            var text = okText(lb);
            if (lb && lb.root_ok === false && !lb.root_custom) { SERVICE_LIB_MSG = { kind: "bad", text: text }; notify(failText || text, "error", 3000); }
            else { SERVICE_LIB_MSG = { kind: "ok", text: text }; notify("素材库目录已更新", "success", 2000); }
            /* 立即把响应里的素材库信息合入本地状态（含 root_rev），避免等下一轮探测才生效 */
            LOCAL_SERVICE_DATA = Object.assign({}, LOCAL_SERVICE_DATA || {}, lb);
            setLocalStatusFromData(LOCAL_SERVICE_DATA);
            updateOfflineBanner();
          }
        } else {
          SERVICE_LIB_MSG = { kind: "bad", text: (j && j.error) || failText || "设置素材库目录失败" };
          notify((j && j.error) || failText || "设置素材库目录失败", "error", 3000);
        }
        probeLocalService(); renderServicePanel(true);
      })
      .catch(function () {
        SERVICE_LIB_BUSY = false;
        SERVICE_LIB_MSG = { kind: "bad", text: "服务未响应，设置未保存；请确认本地服务正在运行后重试。" };
        notify("服务未响应，操作未执行", "error", 2600);
        renderServicePanel(true);
      });
  }
  function serviceLibraryPick() {
    if (SERVICE_LIB_BUSY) return;
    SERVICE_LIB_BUSY = true; SERVICE_LIB_MSG = null;
    renderServicePanel(true);
    notify("已在这台电脑上打开文件夹选择窗口…", "info", 2400);
    serviceLibraryPost({ action: "library_pick" },
      function (lb) { return "已设置素材库目录：" + (lb.source_root || ""); },
      "设置素材库目录失败");
  }
  function serviceLibraryEdit() {
    var cur = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.source_root) || "";
    var val = window.prompt("输入素材库根目录（包含各品牌子文件夹的那个文件夹，例如 " + ((LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.default_root) || intakeArchiveRoot()) + "）：", cur);
    if (val === null) return;
    val = String(val).trim();
    if (!val) { SERVICE_LIB_MSG = { kind: "bad", text: "路径不能为空。" }; renderServicePanel(true); return; }
    if (val === cur) { SERVICE_LIB_MSG = null; renderServicePanel(true); return; }
    serviceLibrarySet(val);
  }
  function serviceLibrarySet(path) {
    if (SERVICE_LIB_BUSY) return;
    SERVICE_LIB_BUSY = true; SERVICE_LIB_MSG = null;
    renderServicePanel(true);
    serviceLibraryPost({ action: "library_set", path: path },
      function (lb) { return "已设置素材库目录：" + (lb.source_root || path); },
      "设置素材库目录失败");
  }
  function serviceLibraryReset() {
    if (SERVICE_LIB_BUSY) return;
    SERVICE_LIB_BUSY = true; SERVICE_LIB_MSG = null;
    renderServicePanel(true);
    serviceLibraryPost({ action: "library_reset" },
      function (lb) { return (lb && lb.root_ok === false) ? ("已恢复默认目录，但它当前不可用：" + (lb.root_error || "目录不存在")) : ("已恢复默认素材库目录：" + (lb.source_root || "")); },
      "恢复默认素材库目录失败");
  }
  /* ---------- 第 23 项（一键诊断 / 反馈报告）：服务面板里的「导出诊断报告」 ----------
     点按钮 → POST /__service {"action":"diag"}，报告写在运行服务的这台电脑的数据目录（打包版 %LOCALAPPDATA%\RingtoneArchive\，
     源码运行 .workbuddy\）里的 catalog_diag_*.txt；面板内给出文件名与中文说明
     （局域网手机点也会生成在电脑上，所以说明里强调「在电脑上」）。 */
  var SERVICE_DIAG_BUSY = false;
  var SERVICE_DIAG_MSG = null;
  function serviceDiagRow() {
    var key = [SERVICE_DIAG_BUSY ? "b" : "", SERVICE_DIAG_MSG ? (SERVICE_DIAG_MSG.kind + ":" + SERVICE_DIAG_MSG.text) : ""].join("|");
    var html = '<div class="service-diag-row"><div class="service-diag-main"><span title="导出运行环境、服务状态、素材库目录、试听能力、浏览器版本与最近服务日志（只读采集，不联网）">诊断与反馈</span><em>遇到问题时导出诊断报告，发反馈时附上它可帮助定位；只读采集，不联网、不上传。</em></div>' +
      '<div class="service-diag-btns"><button type="button" class="ghost small" id="service-diag-btn"' + (SERVICE_DIAG_BUSY ? " disabled" : "") + '>' + (SERVICE_DIAG_BUSY ? "正在导出…" : "导出诊断报告") + '</button></div></div>' +
      (SERVICE_DIAG_MSG ? '<p class="service-root-msg ' + esc(SERVICE_DIAG_MSG.kind || "") + '">' + esc(SERVICE_DIAG_MSG.text) + '</p>' : '');
    return { key: key, html: html };
  }
  function bindServiceDiagButtons() {
    var btn = $("service-diag-btn"); if (btn) btn.onclick = serviceDiagExport;
  }
  function serviceDiagExport() {
    if (SERVICE_DIAG_BUSY) return;
    SERVICE_DIAG_BUSY = true; SERVICE_DIAG_MSG = null;
    renderServicePanel(true);
    servicePost({ action: "diag" })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "服务返回异常（HTTP " + r.status + "）" }; }); })
      .then(function (j) {
        SERVICE_DIAG_BUSY = false;
        if (j && j.ok) {
          SERVICE_DIAG_MSG = { kind: "ok", text: j.hint || ("诊断报告已导出到电脑上的数据目录（" + (j.file || "") + "）；需要反馈时请从电脑上取该文件附上。") };
          notify("诊断报告已导出：" + (j.file || ""), "success", 2600);
        } else {
          SERVICE_DIAG_MSG = { kind: "bad", text: (j && j.error) || "导出诊断报告失败" };
          notify((j && j.error) || "导出诊断报告失败", "error", 3000);
        }
        renderServicePanel(true);
      })
      .catch(function () {
        SERVICE_DIAG_BUSY = false;
        SERVICE_DIAG_MSG = { kind: "bad", text: "服务未响应，诊断报告未导出；请确认本地服务正在运行后重试。" };
        notify("服务未响应，操作未执行", "error", 2600);
        renderServicePanel(true);
      });
  }
  /* ---------- 第 30 项延伸（按需下载 ffmpeg）：服务面板里的 ffmpeg 行 ----------
     未检测到 ffmpeg 时显示「下载 ffmpeg」按钮（约 114 MiB，后台下载，完成后自动刷新探测）；
     已安装时显示来源，仅托管组件可删除，手动安装只能停用或恢复。状态来自 GET /__ffmpeg，每秒轮询一次直到下载结束。 */
  var SERVICE_FFMPEG = null;     // 最近一次 /__ffmpeg 的响应
  var SERVICE_FFMPEG_BUSY = false;
  var SERVICE_FFMPEG_MSG = null;
  var SERVICE_FFMPEG_TIMER = null;
  function serviceFfmpegRow() {
    var d = SERVICE_FFMPEG || {};
    var dl = d.download || {};
    var installed = !!d.installed;
    var downloading = dl.status === "downloading" || SERVICE_FFMPEG_BUSY;
    var key = [!!d.manual_disabled, !!d.managed, !!d.unverified, installed ? "i" : "n", downloading ? "d" : "o", dl.status || "", dl.bytes || 0, d.source || "", SERVICE_FFMPEG_MSG ? (SERVICE_FFMPEG_MSG.kind + ":" + SERVICE_FFMPEG_MSG.text) : ""].join("|");
    var desc = installed
      ? ("已检测到 ffmpeg（" + esc(d.source || "未知来源") + "），amr / wma / aiff / ape / qcp 6 类可转码试听。")
      : "未检测到 ffmpeg：amr / wma / aiff / ape / qcp 6 类（约 3%）暂不可试听，其余 97% 照常。";
    if (d.unverified) desc = "托管文件缺少有效收据或已被替换，已保留原件。";
    else if (d.source === "环境变量已禁用") desc = "RINGTONE_FFMPEG 已禁用转码。";
    else if (d.manual_disabled && !installed) desc = "已停用外部 ffmpeg，原文件保留。";
    var btn = "";
    if (downloading) {
      var mb = Math.round((dl.bytes || 0) / 1024 / 1024);
      btn = '<button type="button" class="ghost small" id="service-ffmpeg-dl" disabled>正在下载… ' + mb + ' MB</button>';
    } else if (d.managed) {
      btn = '<button type="button" class="ghost small" id="service-ffmpeg-remove">移除托管组件</button>';
    } else if (!d.unverified && d.source !== "环境变量已禁用") {
      if (!installed) btn = '<button type="button" class="ghost small" id="service-ffmpeg-dl">下载 ffmpeg（约 114 MiB）</button>';
      if (installed || d.manual_disabled) btn += '<button type="button" class="ghost small" id="service-ffmpeg-remove">' +
        (d.manual_disabled ? "恢复使用外部组件" : "停用外部组件") + '</button>';
    }
    var html = '<div class="service-diag-row"><div class="service-diag-main"><span title="amr / wma / aiff / ape / qcp 转码试听需要 ffmpeg；下载后校验并安装到独立托管目录">试听转换（ffmpeg）</span><em>' + desc + '</em></div>' +
      '<div class="service-diag-btns">' + btn + '</div></div>' +
      (SERVICE_FFMPEG_MSG ? '<p class="service-root-msg ' + esc(SERVICE_FFMPEG_MSG.kind || "") + '">' + esc(SERVICE_FFMPEG_MSG.text) + '</p>' : '');
    return { key: key, html: html };
  }
  function bindServiceFfmpegButtons() {
    var dl = $("service-ffmpeg-dl"); if (dl) dl.onclick = serviceFfmpegDownload;
    var rm = $("service-ffmpeg-remove"); if (rm) rm.onclick = serviceFfmpegRemove;
    var rd = $("service-ffmpeg-refresh"); if (rd) rd.onclick = function () { serviceFfmpegRefresh(true); };
  }
  function serviceFfmpegRefresh(force) {
    if (SERVICE_FFMPEG_TIMER) { clearTimeout(SERVICE_FFMPEG_TIMER); SERVICE_FFMPEG_TIMER = null; }
    fetch(SERVICE_STATUS_BASE + "/__ffmpeg", { cache: "no-store" })
      .then(function (r) { return r.json().catch(function () { return null; }); })
      .then(function (j) {
        if (j && j.ok) { SERVICE_FFMPEG = j; renderServicePanel(true); }
        var dl = j && j.download;
        if (dl && dl.status === "downloading") { SERVICE_FFMPEG_TIMER = setTimeout(serviceFfmpegRefresh, 1000); }
        else if (dl && dl.status === "done" && j.installed) { SERVICE_FFMPEG_MSG = { kind: "ok", text: "ffmpeg 已安装，amr / wma / aiff / ape / qcp 6 类现在可以转码试听了。" }; notify("ffmpeg 已安装", "success", 2600); renderServicePanel(true); }
        else if (dl && dl.status === "error") { SERVICE_FFMPEG_MSG = { kind: "bad", text: dl.error || "ffmpeg 下载失败" }; notify(dl.error || "ffmpeg 下载失败", "error", 3000); renderServicePanel(true); }
      })
      .catch(function () {});
  }
  function serviceFfmpegDownload() {
    if (SERVICE_FFMPEG_BUSY) return;
    SERVICE_FFMPEG_BUSY = true; SERVICE_FFMPEG_MSG = null;
    renderServicePanel(true);
    servicePost({ action: "ffmpeg_download" })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "服务返回异常（HTTP " + r.status + "）" }; }); })
      .then(function (j) {
        SERVICE_FFMPEG_BUSY = false;
        if (j && j.ok) {
          SERVICE_FFMPEG_MSG = { kind: "ok", text: "已开始后台下载（约 114 MiB），完成后会自动提示。" };
          notify("已开始下载 ffmpeg", "info", 2200);
          serviceFfmpegRefresh();
        } else {
          SERVICE_FFMPEG_MSG = { kind: "bad", text: (j && j.error) || "启动下载失败" };
          renderServicePanel(true);
        }
      })
      .catch(function () {
        SERVICE_FFMPEG_BUSY = false;
        SERVICE_FFMPEG_MSG = { kind: "bad", text: "服务未响应，下载未开始；请确认本地服务正在运行后重试。" };
        renderServicePanel(true);
      });
  }
  function serviceFfmpegRemove() {
    SERVICE_FFMPEG_MSG = null;
    var enable = SERVICE_FFMPEG && SERVICE_FFMPEG.manual_disabled && !SERVICE_FFMPEG.managed;
    servicePost({ action: enable ? "ffmpeg_enable" : "ffmpeg_remove" })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "服务返回异常" }; }); })
      .then(function (j) {
        if (j && j.ok) {
          var message = enable ? "已恢复外部组件检测。" : j.disabled ? "已停用外部组件，文件已保留。" : "已移除托管组件。";
          SERVICE_FFMPEG_MSG = { kind: "ok", text: message };
          notify(message, "success", 2200);
        }
        else { SERVICE_FFMPEG_MSG = { kind: "bad", text: (j && j.error) || "组件操作失败" }; }
        serviceFfmpegRefresh();
      })
      .catch(function () { SERVICE_FFMPEG_MSG = { kind: "bad", text: "服务未响应，请刷新确认组件状态。" }; renderServicePanel(true); });
  }

  function renderServicePanel(force) {
    if (LOCAL_ADMIN && SERVICE_FFMPEG === null && typeof serviceFfmpegRefresh === "function") { if (!SERVICE_FFMPEG_TIMER) serviceFfmpegRefresh(); }
    var body = $("service-body"); if (!body) return;
    var d = LOCAL_SERVICE_DATA;
    if (!d) {
      body.removeAttribute("data-service-qr-key");
      body.innerHTML = stateBox({ kind: "offline", title: "本地服务未运行", html: '当前只显示缓存内容，试听不可用。请在项目目录运行 <code>' + OFFLINE_SERVICE_CMD + '</code> 后刷新。', actions: '<button type="button" class="primary-action small" id="service-retry">重新检测</button>' });
      var retryBtn = $("service-retry");
      if (retryBtn) retryBtn.onclick = function () {
        waitForService(true, 8, function (ok) {
          if (ok) notify("本地服务已恢复", "success", 1800);
          else notify("仍然无法连接本地服务，请确认已启动", "error", 2600);
        });
      };
      return;
    }
    if (d.read_only || !LOCAL_ADMIN) {
      body.removeAttribute("data-service-qr-key");
      body.textContent = "已配对。此设备仅可浏览与试听，管理操作请在电脑上完成。";
      return;
    }
    var lan = d.mode === "lan";
    var rows = [
      ["运行模式", lan ? "局域网模式" : "仅本机模式"],
      ["监听地址", (d.host || "127.0.0.1") + ":" + (d.port || (location.port || 8765))],
      ["进程 PID", String(d.pid || "—")],
      ["启动时间", fmtClock(d.started_at)],
      ["已运行", fmtUptime(d.uptime)],
      ["档案包数", String(d.packages || 0)],
      ["试听转换", (d.ffmpeg === false ? "内置合成（未检测到 ffmpeg，转码格式暂不可试听）" : "内置合成 · ffmpeg 转码（amr / wma / aiff / ape / qcp）")]
    ];
    /* 第 17 项（清单）：30 秒轮询会反复调用本函数；若面板结构与二维码地址都没变，只刷新会变的文字，不重建 DOM
       （避免二维码 <img> 重载闪烁、也保留用户刚展开/收起的二维码与焦点）。收起/展开状态计入 key，切换时会重建。
       第 22 项：素材库目录状态（可用/自定义/报错/操作提示）也计入 key，变了或 force=true 时重建。 */
    var libNow = serviceLibState(d);
    var diagNow = serviceDiagRow();
    var ffmpegNow = serviceFfmpegRow();
    var qrKeyNow = (lan ? "lan|" + (d.lan_url || "") : "local") + "|" + (SERVICE_QR_COLLAPSED ? "c" : "o") + "|lib:" + libNow.key + "|diag:" + diagNow.key + "|ff:" + ffmpegNow.key;
    var keepKey = body.getAttribute("data-service-qr-key");
    if (!force && keepKey === qrKeyNow && body.querySelector(".service-status-line")) {
      var line = body.querySelector(".service-status-line");
      if (line) {
        line.className = "service-status-line " + (lan ? "lan" : "online");
        var lb = line.querySelector("b"), ls = line.querySelector("span");
        if (lb) lb.textContent = lan ? "局域网模式已开启" : "本地目录服务在线";
        if (ls) ls.textContent = lan ? "仅允许扫码配对的设备访问" : "仅这台电脑可访问";
      }
      var factDd = body.querySelectorAll(".service-facts dd");
      for (var fi = 0; fi < rows.length && fi < factDd.length; fi++) {
        if (factDd[fi].textContent !== rows[fi][1]) factDd[fi].textContent = rows[fi][1];
      }
      return;
    }
    body.setAttribute("data-service-qr-key", qrKeyNow);
    body.innerHTML = '<div class="service-status-line ' + (lan ? "lan" : "online") + '"><i></i><b>' + (lan ? "局域网模式已开启" : "本地目录服务在线") + '</b><span>' + (lan ? "仅允许扫码配对的设备访问" : "仅这台电脑可访问") + '</span></div>' +
      '<dl class="service-facts">' + rows.map(function (r) { return '<div><dt>' + esc(r[0]) + '</dt><dd>' + esc(r[1]) + '</dd></div>'; }).join("") + '</dl>' +
      libNow.html +
      diagNow.html +
      ffmpegNow.html +
      (lan && d.lan_url ? '<div class="service-url"><span>手机访问地址</span><code>' + esc(d.lan_url) + '</code><button type="button" class="ghost small" id="service-copy-url">复制</button></div>' + serviceQrHtml(d.lan_url) : '') +
      (!lan ? '<div class="service-qr-hint"><span class="service-qr-hint-icon" aria-hidden="true">▦</span><span>开启局域网模式后，这里会显示手机扫码访问的二维码。</span><button type="button" class="ghost small" id="service-qr-lan-on">开启局域网模式</button></div>' : '') +
      '<div class="service-actions">' +
        (lan ? '<button type="button" class="ghost small" id="service-lan-off">关闭局域网模式</button>' : '<button type="button" class="ghost small" id="service-lan-on">开启局域网模式</button>') +
        '<button type="button" class="ghost small" id="service-restart">重启服务</button>' +
        '<button type="button" class="ghost small danger" id="service-stop">停止服务</button>' +
      '</div>' +
      '<p class="service-note">二维码 10 分钟内可使用一次，配对有效期最长 8 小时。仅在可信网络使用，手机只可浏览与试听。用完请关闭局域网模式。</p>';
    var copyBtn = $("service-copy-url");
    if (copyBtn) copyBtn.onclick = function () {
      var text = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.lan_url) || "";
      if (!text) return;
      if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(function () { notify("已复制访问地址", "success", 1600); }).catch(function () { notify("复制失败，请手动选择地址", "error", 2200); }); }
      else notify("当前环境不支持自动复制，请手动选择地址", "info", 2400);
    };
    var qrToggle = $("service-qr-toggle");
    if (qrToggle) qrToggle.onclick = function () { SERVICE_QR_COLLAPSED = !SERVICE_QR_COLLAPSED; renderServicePanel(); };
    var qrDlSvg = $("service-qr-svg");
    if (qrDlSvg) qrDlSvg.onclick = function () { serviceQrDownloadSvg(); };
    var qrDlPng = $("service-qr-png");
    if (qrDlPng) qrDlPng.onclick = function () { serviceQrDownloadPng(); };
    var qrLanOn = $("service-qr-lan-on"); if (qrLanOn) qrLanOn.onclick = function () { serviceAction("lan_on", "正在开启局域网模式…"); };
    var lanOn = $("service-lan-on"); if (lanOn) lanOn.onclick = function () { serviceAction("lan_on", "正在开启局域网模式…"); };
    var lanOff = $("service-lan-off"); if (lanOff) lanOff.onclick = function () { serviceAction("lan_off", "正在关闭局域网模式…"); };
    var restart = $("service-restart"); if (restart) restart.onclick = function () { serviceAction("restart", "正在重启服务…"); };
    var stop = $("service-stop"); if (stop) stop.onclick = function () { serviceAction("stop", "正在停止服务…"); };
    bindServiceLibButtons();
    bindServiceDiagButtons();
    bindServiceFfmpegButtons();
  }
  /* ---------- 第 17 项（清单）：手机访问二维码 ---------- */
  function serviceQrSrc(url) { return SERVICE_STATUS_BASE + "/__qr?text=" + encodeURIComponent(url || ""); }
  function serviceQrHtml(url) {
    var src = serviceQrSrc(url);
    return '<div class="service-qr' + (SERVICE_QR_COLLAPSED ? ' collapsed' : '') + '">' +
      '<div class="service-qr-head"><div class="service-qr-title"><b>手机扫码访问</b><span>手机与电脑连同一 Wi-Fi，相机 / 浏览器扫一扫</span></div><button type="button" class="ghost small" id="service-qr-toggle" aria-expanded="' + (SERVICE_QR_COLLAPSED ? 'false' : 'true') + '">' + (SERVICE_QR_COLLAPSED ? '展开二维码' : '收起二维码') + '</button></div>' +
      '<div class="service-qr-body">' +
        '<div class="service-qr-frame"><img id="service-qr-img" class="service-qr-img" src="' + esc(src) + '" alt="手机访问地址二维码：' + esc(url) + '" width="176" height="176" decoding="sync"><span class="service-qr-badge" aria-hidden="true">扫码打开</span></div>' +
        '<div class="service-qr-side">' +
          '<p class="service-qr-tip">扫码后手机直接打开「系统铃声档案馆」目录页；也可在手机浏览器手动输入上方地址。</p>' +
          '<ul class="service-qr-steps"><li><b>1</b><span>手机连接与电脑相同的 Wi-Fi</span></li><li><b>2</b><span>用系统相机或浏览器扫左侧二维码</span></li><li><b>3</b><span>用完在电脑上关闭局域网模式</span></li></ul>' +
          '<div class="service-qr-actions"><button type="button" class="ghost small" id="service-qr-svg" title="保存矢量二维码，放大不失真">下载 SVG</button><button type="button" class="ghost small" id="service-qr-png" title="保存 176×176 PNG，方便发到手机">下载 PNG</button></div>' +
        '</div>' +
      '</div>' +
    '</div>';
  }
  function serviceQrCanvas(cb) {
    var url = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.lan_url) || "";
    if (!url) { cb(null, null); return; }
    var size = 176, pad = 12, total = size + pad * 2, dpr = 2;
    function paint(source) {
      try {
        var canvas = document.createElement("canvas");
        canvas.width = total * dpr; canvas.height = total * dpr;
        var g = canvas.getContext("2d");
        g.fillStyle = "#ffffff"; g.fillRect(0, 0, canvas.width, canvas.height);
        g.drawImage(source, pad * dpr, pad * dpr, size * dpr, size * dpr);
        cb(canvas.toDataURL("image/png"), url);
      } catch (e) { cb(null, url); }
    }
    function fallbackRaster() {
      var img = new Image();
      img.onload = function () { paint(img); };
      img.onerror = function () { cb(null, url); };
      img.src = serviceQrSrc(url);
    }
    // 先取 SVG 文本再作为矢量图绘制到 2× Canvas（边缘锐利）；任何一步失败则回退为绘制 <img>
    fetch(serviceQrSrc(url), { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("bad status"); return r.text(); }).then(function (svgText) {
      if (svgText.indexOf("<svg") !== 0) throw new Error("not svg");
      var blobUrl = URL.createObjectURL(new Blob([svgText], { type: "image/svg+xml;charset=utf-8" }));
      var sv = new Image();
      sv.onload = function () { try { paint(sv); } finally { URL.revokeObjectURL(blobUrl); } };
      sv.onerror = function () { URL.revokeObjectURL(blobUrl); fallbackRaster(); };
      sv.src = blobUrl;
    }).catch(fallbackRaster);
  }
  function serviceQrDownload(url, name, label) {
    if (!url) { notify("当前没有局域网访问地址，无法导出二维码", "info", 2200); return; }
    var a = document.createElement("a"); a.href = url; a.download = name; a.rel = "noopener";
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    notify("二维码已保存：" + label, "success", 2000);
  }
  function serviceQrDownloadSvg() {
    var url = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.lan_url) || "";
    if (!url) { notify("当前没有局域网访问地址，无法导出二维码", "info", 2200); return; }
    serviceQrDownload(SERVICE_STATUS_BASE + "/__qr?text=" + encodeURIComponent(url) + "&download=1", "ringtone-lan-qr.svg", "ringtone-lan-qr.svg");
  }
  function serviceQrDownloadPng() {
    serviceQrCanvas(function (dataUrl, url) {
      if (!dataUrl) { notify("二维码 PNG 生成失败，请改用「下载 SVG」", "error", 2400); return; }
      var fname = "ringtone-lan-qr-" + String(url).replace(/[^0-9A-Za-z]+/g, "-").replace(/^-+|-+$/g, "").slice(-28) + ".png";
      serviceQrDownload(dataUrl, fname, fname);
    });
  }
  function waitForService(expectOnline, tries, done) {
    fetch(SERVICE_STATUS_BASE + "/__status", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("服务不可用或配对过期"); return r.json(); }).then(function (data) {
      LOCAL_SERVICE_DATA = data;
      SERVICE_PROBED = true; SERVICE_OFFLINE = false;
      applyServiceCaps(data);
      setLocalStatusFromData(data);
      renderServicePanel();
      updateOfflineBanner();
      if (expectOnline) done(true, data);
    }).catch(function () {
      LOCAL_SERVICE_DATA = null;
      SERVICE_PROBED = true; SERVICE_OFFLINE = true;
      setLocalStatus("offline", "离线模式", OFFLINE_STATUS_TEXT);
      renderServicePanel();
      updateOfflineBanner();
      if (!expectOnline) { done(true, null); return; }
      if (tries <= 0) { done(false, null); return; }
      window.setTimeout(function () { waitForService(expectOnline, tries - 1, done); }, 500);
    });
  }
  function serviceAction(action, message) {
    notify(message, "info", 1800);
    servicePost({ action: action }).then(function (r) { return r.json(); }).then(function (res) {
      if (!res || !res.ok) { notify("操作失败：" + ((res && res.error) || "服务未响应"), "error", 2600); return; }
      if (action === "stop") {
        window.setTimeout(function () {
          LOCAL_SERVICE_DATA = null;
          SERVICE_PROBED = true; SERVICE_OFFLINE = true;
          setLocalStatus("offline", "离线模式", OFFLINE_STATUS_TEXT);
          renderServicePanel();
          updateOfflineBanner();
          notify("本地服务已停止", "success", 2200);
        }, 900);
        return;
      }
      window.setTimeout(function () {
        waitForService(true, 14, function (ok) {
          if (ok) notify(action === "lan_on" ? "局域网模式已开启" : action === "lan_off" ? "局域网模式已关闭" : "服务已重启", "success", 2200);
          else notify("服务响应超时，请稍后刷新或检查服务日志", "error", 3000);
        });
      }, 900);
    }).catch(function () { notify("服务未响应，操作未执行", "error", 2600); });
  }
  /* ---------- 第 28 步（清单第 9 项）：主题三态（浅色 / 深色 / 跟随系统） ---------- */
  var THEME_STORE_KEY = "catalogTheme";
  var THEME_MODES = ["light", "dark", "auto"];
  var THEME_META = {
    light: { icon: "☀", label: "浅色", next: "深色" },
    dark: { icon: "☾", label: "深色", next: "跟随系统" },
    auto: { icon: "◐", label: "跟随系统", next: "浅色" }
  };
  function themeNormalize(v) { v = String(v === undefined || v === null ? "" : v); return THEME_MODES.indexOf(v) >= 0 ? v : "auto"; }
  function themeMode() { var v = null; try { v = localStorage.getItem(THEME_STORE_KEY); } catch (e) {} return themeNormalize(v); }
  function themeSystemDark() { try { return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches); } catch (e) { return false; } }
  function themeEffective(mode) { mode = mode || themeMode(); return mode === "dark" || (mode === "auto" && themeSystemDark()); }
  function themeApply(mode, opts) {
    opts = opts || {};
    mode = themeNormalize(mode);
    var dark = themeEffective(mode);
    document.body.classList.toggle("dark-theme", dark);
    document.body.classList.toggle("auto-theme", mode === "auto");
    try { document.documentElement.style.colorScheme = dark ? "dark" : "light"; } catch (e) {}
    var btn = $("theme-toggle");
    if (btn) {
      var meta = THEME_META[mode];
      btn.textContent = meta.icon;
      btn.setAttribute("data-theme-mode", mode);
      btn.setAttribute("aria-label", "主题：" + meta.label + "（点击切换为" + meta.next + "）");
      btn.title = "主题：" + meta.label + " · 点击切换为「" + meta.next + "」";
    }
    var mt = document.querySelector('meta[name="theme-color"]');
    if (mt) mt.setAttribute("content", dark ? "#0f172a" : "#2563eb");
    return mode;
  }
  function themeSet(mode, opts) {
    mode = themeNormalize(mode);
    try { localStorage.setItem(THEME_STORE_KEY, mode); } catch (e) {}
    return themeApply(mode, opts);
  }
  function themeCycle() {
    var cur = themeMode(), next = THEME_MODES[(THEME_MODES.indexOf(cur) + 1) % THEME_MODES.length];
    themeSet(next);
    var meta = THEME_META[next];
    notify("主题：" + meta.label + (next === "auto" ? "（当前系统为" + (themeSystemDark() ? "深色" : "浅色") + "）" : ""), "info", 1500);
    return next;
  }
  function initTheme() {
    themeApply(themeMode(), { silent: true });
    try {
      var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
      if (mq) {
        var onChange = function () { if (themeMode() === "auto") themeApply("auto", { silent: true }); };
        if (mq.addEventListener) mq.addEventListener("change", onChange);
        else if (mq.addListener) mq.addListener(onChange);
      }
    } catch (e) {}
  }

  /* ---------- 第 27 步（清单第 8 项）：快捷键与帮助面板 ---------- */
  var HELP_OPEN = false;
  function helpIsTyping(target) {
    var el = target || document.activeElement;
    if (!el) return false;
    var tag = (el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }
  function helpAnyOverlayOpen() {
    var ids = ["help-panel", "service-panel", "pwa-guide"];
    for (var i = 0; i < ids.length; i++) {
      var el = $(ids[i]);
      if (el && !el.hidden) return true;
    }
    // 详情抽屉 / 队列抽屉：只看 open 类（队列抽屉的 open 不影响快捷键，按 Q 可开关）
    var dr = $("drawer"); if (dr && dr.classList.contains("open")) return true;
    return false;
  }
  function helpBodyHtml() {
    var niRowsText = (C.name_index && C.name_index.rows) ? fmtNum(C.name_index.rows) : "130,107";
    var niSizeText = nameIndexSizeLabel();
    var groups = [
      ["搜索与导航", [
        ["/", "聚焦搜索框（输入时先按 Esc 退出输入）"],
        ["?", "打开 / 关闭本帮助面板"],
        ["j / k", "在卡片列表中移到下一张 / 上一张"],
        ["Enter", "打开当前聚焦卡片的详情抽屉"],
        ["1 – 9", "切换侧栏视图：全部 / 收藏 / 队列 / 文件 / 重复 / 统计 / 随机 / 质量 / 入库"],
        ["Esc", "关闭最上面的抽屉、队列、帮助或弹层"],
        ["g", "回到页面顶部"]
      ]],
      ["试听与播放", [
        ["空格", "播放 / 暂停当前音频（焦点不在输入框或按钮上时）"],
        ["N", "下一首（播放队列）"],
        ["P", "上一首（播放队列）"],
        ["F", "收藏 / 取消收藏当前正在播放的文件"],
        ["M", "静音 / 取消静音"],
        ["R", "随机发现：抽一个并播放"],
        ["Q", "打开 / 关闭播放队列抽屉"]
      ]],
      ["界面", [
        ["T", "切换主题：浅色 → 深色 → 跟随系统"],
        ["?", "再次显示这个帮助面板"],
        ["Esc", "关闭帮助面板"]
      ]],
      ["搜索语法与建议", [
        ["↑ / ↓", "在搜索建议（历史、补全、条目）之间上下移动高亮"],
        ["Enter", "采用当前高亮的建议；未高亮时直接执行搜索"],
        ["Tab", "采用当前高亮的建议并继续留在搜索框"],
        ["Esc", "关闭搜索建议（不影响其他面板）"],
        ["品牌:华为", "按字段筛选：可用 品牌 / 年份 / 类型 / 家族 / 来源 / 置信度，全角冒号也行"],
        ["年份:2014-2016", "年份支持区间；多个条件以空格分隔（与关键词同时生效，如「类型:铃声 huawei」）"],
        ["sanxing / sx", "拼音全拼或首字母均可匹配名称、品牌、系统（多音字按词组定音，如 音乐→yinyue、长虹→changhong）"]
      ]],
      ["文件名搜索", [
        ["文件名", "点击搜索框右侧「文件名」开关，把搜索范围切换为全库 " + niRowsText + " 条包内文件名；再点一次恢复包名 / 品牌 / 拼音搜索"],
        ["alarm cloud", "多个关键词用空格分隔，需同时包含、大小写不敏感；整包统计包含其子包，子包卡片只显示自身命中"],
        ["命中数", "卡片上的命中徽标与示例文件名可点击：徽标以「仅文件名」打开文件浏览（可切回文件名或目录），示例定位到该行并高亮；工具栏「导出命中 CSV」只导出当前筛选范围全部页的命中（含子包与包内行号）"],
        ["离线", "文件名索引首次使用时按需加载（" + niSizeText + "，按目录版本缓存）；离线且尚未缓存时先联网加载一次；旧页面遇到目录更新会提示刷新"]
      ]]
    ];
    var html = groups.map(function (g) {
      return '<section class="help-section"><h4>' + esc(g[0]) + '</h4><dl class="help-list">' + g[1].map(function (r) {
        return '<div class="help-row"><dt>' + r[0].split(" / ").map(function (k) { return '<kbd>' + esc(k) + '</kbd>'; }).join('<span class="help-or">/</span>') + '</dt><dd>' + esc(r[1]) + '</dd></div>';
      }).join("") + '</dl></section>';
    }).join("");
    return html + '<p class="help-note">提示：快捷键在输入框、下拉框或搜索建议打开时不生效；需要手动输入文字时不会触发单键快捷键。移动端没有键盘，可通过右上角「?」按钮打开本面板。搜索框的 ↑↓ / Enter / Tab 只作用于搜索建议，不影响上表的全局快捷键。</p>';
  }
  function renderHelp() {
    var body = $("help-body"); if (!body) return;
    if (!body.getAttribute("data-ready")) { body.innerHTML = helpBodyHtml(); body.setAttribute("data-ready", "1"); }
  }
  function openHelpPanel() {
    var mask = $("help-mask"), box = $("help-panel"); if (!mask || !box) return;
    renderHelp();
    box.hidden = false; mask.hidden = false; HELP_OPEN = true;
    try { box.scrollTop = 0; } catch (e) {}
    var close = $("help-close"); if (close && close.focus) { try { close.focus(); } catch (e) {} }
  }
  function closeHelpPanel() {
    var mask = $("help-mask"), box = $("help-panel"); if (!mask || !box) return;
    mask.hidden = true; box.hidden = true; HELP_OPEN = false;
    try { if (lgRefreshAll) window.setTimeout(lgRefreshAll, 30); } catch (e) {}
  }
  function toggleHelpPanel() { if (HELP_OPEN) closeHelpPanel(); else openHelpPanel(); }
  function initHelpPanel() {
    var btn = $("help-open"), mask = $("help-mask"), close = $("help-close");
    if (btn) btn.addEventListener("click", function (e) { e.preventDefault(); toggleHelpPanel(); });
    if (mask) mask.addEventListener("click", closeHelpPanel);
    if (close) close.addEventListener("click", closeHelpPanel);
  }
  /* 监听所有「快捷键」，在 initEvents 里调用 */
  function initKeyboardShortcuts() {
    document.addEventListener("keydown", function (e) {
      // 先处理帮助/弹层内 Esc，并且不要在弹层打开时触发其它单键快捷键
      if (e.key === "Escape") {
        if (HELP_OPEN) { e.preventDefault(); closeHelpPanel(); return; }
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "")) return;
      if (document.activeElement && document.activeElement.isContentEditable) return;
      // ? 永远可用（即使焦点在输入框里也不抢输入；这里已排除输入框）
      if (e.key === "?" || (e.key === "/" && e.shiftKey)) { e.preventDefault(); toggleHelpPanel(); return; }
      if (HELP_OPEN) return; // 帮助面板打开时，除 Esc/? 外不响应其它单键
      // 抽屉/队列/服务面板/安装指引打开时，不触发全局单键
      if (helpAnyOverlayOpen()) return;
      var key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
      var actTag = (document.activeElement || {}).tagName || "";
      if ((key === " " || key === "Enter") && (actTag === "BUTTON" || actTag === "A" || actTag === "SUMMARY")) return;
      // 视图切换 1-9
      if (/^[1-9]$/.test(key)) {
        var navActions = ["all", "favorites", "playlist", "files", "overlap", "stats", "random", "quality", "intake"];
        var act = navActions[parseInt(key, 10) - 1];
        if (act) { e.preventDefault(); handleArchiveNavigation(act); return; }
      }
      if (key === "g") { e.preventDefault(); window.scrollTo({ top: 0, behavior: "smooth" }); return; }
      if (key === "t") { e.preventDefault(); var th = $("theme-toggle"); if (th) th.click(); return; }
      if (key === "q") {
        e.preventDefault();
        var qdr = $("queue-drawer");
        if (qdr && qdr.classList.contains("open")) closeQueueDrawer(); else openQueueDrawer();
        return;
      }
      if (key === "f") {
        var a = currentAudio();
        if (!a || !a.dataset || !a.dataset.file) { notify("还没有正在播放的音频，先点一首试听", "info", 1600); return; }
        try {
          var f = JSON.parse(a.dataset.file), added = toggleFavorite(f);
          notify(added ? "已收藏铃声" : "已取消收藏", "success", 1400);
          var box = $("now-playing"); if (box && !box.hidden) { var q = box.querySelector("[data-now-fav]"); if (q) { q.textContent = added ? "已收藏" : "收藏"; } }
          if (S.favoriteOnly) renderFavorites();
        } catch (err) {}
        return;
      }
      if (key === "m") {
        var ma = currentAudio(), mb = $("player-mute");
        if (!ma) return; ma.muted = !ma.muted; if (mb) mb.textContent = ma.muted ? "取消静音" : "静音";
        notify(ma.muted ? "已静音" : "已取消静音", "info", 1200);
        return;
      }
      if (key === " ") {
        var sa = currentAudio();
        if (!sa || !sa.src) return;
        e.preventDefault();
        if (sa.paused) sa.play().catch(function () {}); else sa.pause();
        return;
      }
      if (key === "n") { e.preventDefault(); playNext(); return; }
      if (key === "p") { e.preventDefault(); playPrevious(); return; }
      if (key === "r") { e.preventDefault(); var rb = document.querySelector("[data-nav-action=\"random\"]"); if (rb) rb.click(); return; }
    });
    // 提示：按 ? 打开帮助（首次打开页面不强弹，避免打扰）
  }
  function openServicePanel() {
    var mask = $("service-mask"), box = $("service-panel");
    if (!mask || !box) return;
    box.hidden = false; mask.hidden = false;
    renderServicePanel();
    waitForService(true, 2, function () {});
  }
  function closeServicePanel() {
    var mask = $("service-mask"), box = $("service-panel");
    if (mask) mask.hidden = true;
    if (box) box.hidden = true;
  }
  function setLocalStatusFromData(data) {
    var box = $("local-status");
    if (box) box.classList.remove("rootbad");
    if (data && data.mode === "lan") {
      setLocalStatus("lan", "局域网模式", "已启用扫码配对。点击查看服务状态。");
    } else if (data && data.root_ok === false) {
      /* 第 22 项：素材库目录不可用——浏览正常，但试听会失败；状态灯提示去服务面板设置 */
      setLocalStatus("online", "本地目录", "本地服务在线，但素材库目录不可用，试听会失败；点击设置素材库目录。");
      if (box) box.classList.add("rootbad");
    } else {
      setLocalStatus("online", "本地目录", "本地服务在线，仅本机可访问；点击查看服务状态。");
    }
  }
  function probeLocalService() {
    if (!window.fetch) return;
    fetch(SERVICE_STATUS_BASE + "/__status", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("服务不可用或配对过期"); return r.json(); }).then(function (data) {
      LOCAL_SERVICE_DATA = data;
      SERVICE_PROBED = true; SERVICE_OFFLINE = false;
      applyServiceCaps(data);
      setLocalStatusFromData(data);
      var box = $("service-panel");
      if (box && !box.hidden) renderServicePanel();
      updateOfflineBanner();
    }).catch(function () {
      LOCAL_SERVICE_DATA = null;
      SERVICE_PROBED = true; SERVICE_OFFLINE = true;
      setLocalStatus("offline", "离线模式", OFFLINE_STATUS_TEXT);
      var box = $("service-panel");
      if (box && !box.hidden) renderServicePanel();
      updateOfflineBanner();
    });
  }
  /* 第 32 步（清单第 13 项）：离线横幅（网络断开 / 本地服务未运行），与空态/错误态共用 .state 组件 */
  function offlineBannerHtml() {
    if (navigator.onLine === false) {
      return stateBox({ kind: "offline", extra: "state-banner", title: "网络已断开", text: "页面只显示本机已缓存的内容；试听与未缓存的包内文件清单需恢复联网后使用，联网后会自动重试。", actions: '<button type="button" class="ghost small" data-offline-retry="1">重新检查</button>' });
    }
    if (SERVICE_PROBED && SERVICE_OFFLINE) {
      return stateBox({ kind: "offline", extra: "state-banner", title: "本地服务未运行 · 离线模式", html: '当前只显示已缓存的内容，试听不可用。请在项目目录运行 <code>' + OFFLINE_SERVICE_CMD + '</code> 后刷新或重新检测。', actions: '<button type="button" class="primary-action small" data-offline-retry="1">重新检测</button><button type="button" class="ghost small" data-offline-service="1">服务状态</button>' });
    }
    /* 第 22 项：本地服务在线但素材库目录不可用（未设置 / 目录不存在 / 没有索引中的 zip）→ 顶部横幅提示去设置 */
    if (SERVICE_PROBED && !SERVICE_OFFLINE && LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.root_ok === false) {
      var errText = LOCAL_SERVICE_DATA.root_error || "素材库目录不可用";
      return stateBox({ kind: "warn", extra: "state-banner", title: "素材库目录不可用 · 试听会失败", html: '目录页可以照常浏览，但试听找不到音频文件。原因：' + esc(errText) + '。请点击「设置素材库目录」选择包含各品牌子文件夹的素材库根目录。', actions: '<button type="button" class="primary-action small" data-offline-service="1">设置素材库目录</button>' });
    }
    return "";
  }
  function updateOfflineBanner() {
    var box = $("offline-banner"); if (!box) return;
    var html = offlineBannerHtml();
    box.innerHTML = html;
    box.hidden = !html;
  }
  function initOfflineState() {
    var box = $("offline-banner");
    if (box) box.addEventListener("click", function (e) {
      if (e.target.closest("[data-offline-service]")) { openServicePanel(); return; }
      if (e.target.closest("[data-offline-retry]")) {
        if (navigator.onLine === false) { notify("当前网络已断开，请恢复联网后再试", "info", 2200); updateOfflineBanner(); return; }
        notify("正在重新检测本地服务…", "info", 1400);
        probeLocalService();
      }
    });
    window.addEventListener("offline", function () { updateOfflineBanner(); });
    window.addEventListener("online", function () {
      updateOfflineBanner();
      probeLocalService();
      retryFailedParts();
    });
    updateOfflineBanner();
  }
  function initServicePanel() {
    initHelpPanel();
    initKeyboardShortcuts();
    var status = $("local-status"), mask = $("service-mask"), close = $("service-close");
    if (status) status.addEventListener("click", openServicePanel);
    if (mask) mask.addEventListener("click", closeServicePanel);
    if (close) close.addEventListener("click", closeServicePanel);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeServicePanel(); });
  }
  function initPwaUpdate() {
    initPwaInstall();
    initServicePanel();
    probeLocalService();
    window.setInterval(function () { probeLocalService(); }, 30000);
    var update = $("pwa-update-btn"), close = $("pwa-update-close");
    if (update) update.onclick = function () {
      if (!PWA_WAITING) return;
      PWA_RELOADING = true;
      notify("正在更新档案馆…", "info", 1800);
      try { PWA_WAITING.postMessage({ type: "SKIP_WAITING" }); } catch (e) {}
      // 兜底：4 秒内未收到 controllerchange 时重新加载已激活的完整版本。
      window.setTimeout(function () { if (PWA_RELOADING) window.location.reload(); }, 4000);
    };
    if (close) close.onclick = function () { PWA_UPDATE_DISMISSED = true; hidePwaUpdate(); };
    if (!("serviceWorker" in navigator) || (location.protocol !== "http:" && location.protocol !== "https:")) return;
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (PWA_RELOADING) { PWA_RELOADING = false; window.location.reload(); return; }
      // 首次安装时 clients.claim 也会触发，此时 PWA_WAITING 为空，不处理
      if (!PWA_WAITING) return;
      // 其它标签页点了「立即更新」：本页不自动刷新（避免打断正在播放的试听），只收起提示条并说明
      PWA_WAITING = null;
      var wasDismissed = PWA_UPDATE_DISMISSED;
      hidePwaUpdate();
      if (!wasDismissed) notify("新版本已就绪，刷新页面即可使用", "info", 2600);
    });
    // 新 SW 走到 installed 且页面已被旧 SW 接管：说明是「更新」而不是首次安装，提示用户刷新
    function watchWorker(reg, worker) {
      if (!worker) return;
      function check() { if (worker.state === "installed" && navigator.serviceWorker.controller) showPwaUpdate(reg.waiting || worker); }
      worker.addEventListener("statechange", check);
      check();
    }
    function attachPwaRegistration(reg) {
      PWA_REG = reg;
      if (reg.waiting) showPwaUpdate(reg.waiting);
      if (reg.installing) watchWorker(reg, reg.installing);
      reg.addEventListener("updatefound", function () { watchWorker(reg, reg.installing); });
    }
    function checkPwaUpdate(force) {
      if (!PWA_REG) return;
      var now = Date.now();
      if (!force && now - PWA_LAST_CHECK < 10 * 60 * 1000) return;
      PWA_LAST_CHECK = now;
      PWA_REG.update().catch(function () {});
    }
    function registerPwaWorker() {
      navigator.serviceWorker.register("service-worker.js", { updateViaCache: "none" }).then(function (reg) {
        attachPwaRegistration(reg);
        checkPwaUpdate(true);
      }).catch(function () {});
    }
    if (document.readyState === "complete") registerPwaWorker(); else window.addEventListener("load", registerPwaWorker);
    // 切回标签页 / 恢复联网 / 每 30 分钟静默检查一次；10 分钟内不重复请求 service-worker.js
    document.addEventListener("visibilitychange", function () { if (!document.hidden) checkPwaUpdate(false); });
    window.addEventListener("online", function () {
      if (!PWA_REG) registerPwaWorker();
      else checkPwaUpdate(true);
    });
    window.setInterval(function () { if (!document.hidden) checkPwaUpdate(false); }, 30 * 60 * 1000);
  }
  function serviceHint() { notify("试听服务未响应，请确认本地服务已启动后重试。", "error", 3600); }
  function retryPlayback(f, meta) { notify("正在重试试听…", "info", 1200); window.setTimeout(function () { playFile(f, meta, true); }, 120); }
  var FILE_QUEUE = [];
  var FILE_ACTIVE = 0;
  var FILE_MAX_ACTIVE = 2;
  var FILE_FAILED = Object.create(null);
  function retryFailedParts() {
    if (!Object.keys(FILE_FAILED).length) return;
    FILE_FAILED = Object.create(null);
    // 联网恢复后，已打开的文件浏览页立即重新请求清单（其它面板保留原状态）。
    if (S.analysis === "files") renderAnalysis();
  }
  function filesFor(pkg, callback) {
    if (FILE_BY_PKG[pkg]) { callback(FILE_BY_PKG[pkg]); return; }
    if (FILE_FAILED[pkg]) { callback([]); return; }
    if (FILE_LOADING[pkg]) { FILE_LOADING[pkg].push(callback); return; }
    FILE_LOADING[pkg] = [callback];
    FILE_QUEUE.push(pkg);
    if (FILE_ACTIVE === 0 && FILE_QUEUE.length === 1 && !FILE_QUIET) notify("正在加载文件清单…", "info", 1400);
    pumpFileQueue();
  }
  function pumpFileQueue() {
    while (FILE_ACTIVE < FILE_MAX_ACTIVE && FILE_QUEUE.length) {
      loadFilePart(FILE_QUEUE.shift());
    }
  }
  function loadFilePart(pkg) {
    FILE_ACTIVE++;
    var sc = document.createElement("script");
    var done = false;
    function finish(rows, ok) {
      if (done) return; done = true;
      var quiet = FILE_QUIET > 0;   // 在回调执行前捕获：回调里会把 FILE_QUIET 减回去
      FILE_ACTIVE = Math.max(0, FILE_ACTIVE - 1);
      var cbs = FILE_LOADING[pkg] || [];
      var offline = !ok && navigator.onLine === false;
      if (ok) { FILE_BY_PKG[pkg] = rows; delete FILE_FAILED[pkg]; }
      else FILE_FAILED[pkg] = offline ? "offline" : "error";
      delete FILE_LOADING[pkg];
      sc.remove();
      cbs.forEach(function (cb) { try { cb(rows); } catch (e) {} });
      if (ok) { if (!quiet) notify("文件清单加载完成，共 " + rows.length + " 项。", "success", 1600); }
      else if (!quiet) notify(offline ? "该包的文件清单尚未缓存：当前离线，联网后会自动重试。" : "文件清单加载失败，请检查本地服务或网络后重试。", "error", 3200);
      pumpFileQueue();
    }
    sc.onload = function () {
      var rows = window.CATALOG_FILES && window.CATALOG_FILES[pkg];
      finish(Array.isArray(rows) ? rows : [], Array.isArray(rows));
    };
    sc.onerror = function () { finish([], false); };
    var web = location.protocol === "http:" || location.protocol === "https:";
    if (web && C.shard_integrity && C.shard_integrity[pkg]) sc.integrity = "sha256-" + C.shard_integrity[pkg];
    sc.src = "files/" + pkg + ".js" + (web && C.cache_version ? "?v=" + encodeURIComponent(C.cache_version) : "");
    document.head.appendChild(sc);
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
  /* ---------- 第 32 步（清单第 13 项）：空态 / 加载态 / 错误态 / 离线态统一组件 ---------- */
  var STATE_ICONS = { empty: "◇", loading: "◌", error: "✕", offline: "⚡", warn: "△", info: "ℹ" };
  var OFFLINE_STATUS_TEXT = "本地服务未启动，当前只显示缓存内容，试听不可用。";
  var OFFLINE_SERVICE_CMD = "python tools/catalog_service.py start";
  function stateInner(kind, opts) {
    opts = opts || {};
    var icon = opts.icon || STATE_ICONS[kind] || STATE_ICONS.empty;
    var html = '<span class="state-icon" aria-hidden="true">' + esc(icon) + '</span><div class="state-body">';
    if (opts.title) html += '<strong>' + esc(opts.title) + '</strong>';
    if (opts.html) html += '<span>' + opts.html + '</span>';
    else if (opts.text) html += '<span>' + esc(opts.text) + '</span>';
    html += '</div>';
    return html;
  }
  function stateBox(opts) {
    opts = opts || {};
    var kind = opts.kind || "empty";
    var cls = "state state-" + kind + (opts.extra ? " " + opts.extra : "");
    var attrs = (opts.id ? ' id="' + esc(opts.id) + '"' : "") + ' role="' + (kind === "error" || kind === "offline" ? "alert" : "status") + '"';
    var html = '<div class="' + cls + '"' + attrs + '>' + stateInner(kind, opts);
    if (opts.actions) html += '<div class="state-actions">' + opts.actions + '</div>';
    html += '</div>';
    return html;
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

  /* ---------- 第 24 步：档案质量标记（只存 localStorage，不改原始数据） ---------- */
  var QM_STORE_KEY = "catalogQualityMarks";
  var QM_MARKS = {
    pending: { label: "待核查", cls: "qm-pending", desc: "年份或来源存疑，需要人工复核" },
    noyear: { label: "缺年份", cls: "qm-noyear", desc: "档案没有年份提示" },
    dup: { label: "疑似重复", cls: "qm-dup", desc: "与其他包内容高度相似，可能是重复入库" },
    confirmed: { label: "已确认", cls: "qm-confirmed", desc: "已人工核对，信息可信" }
  };
  var QM_ORDER = ["pending", "noyear", "dup", "confirmed"];
  var QM = Object.create(null);   // target -> { mark, at }；target 形如 pkg:p0035 / sub:p0035-s01 / file:p0035||dir|name|size
  function qmValid(mark) { return !!QM_MARKS[mark]; }
  function qmLoad() {
    QM = Object.create(null);
    try {
      var raw = JSON.parse(localStorage.getItem(QM_STORE_KEY) || "{}");
      if (raw && typeof raw === "object" && !Array.isArray(raw)) {
        Object.keys(raw).forEach(function (k) {
          var v = raw[k];
          if (v && typeof v === "object") {
            var mk = v.mark || "";
            if (qmValid(mk)) QM[k] = { mark: mk, at: Number(v.at || 0) || 0 };
          } else if (typeof v === "string" && qmValid(v)) {
            QM[k] = { mark: v, at: 0 };
          }
        });
      }
    } catch (e) { QM = Object.create(null); }
  }
  function qmSave() {
    try { localStorage.setItem(QM_STORE_KEY, JSON.stringify(QM)); return true; }
    catch (e) { notify("质量标记保存失败：浏览器本地存储不可用或已满", "error", 2800); return false; }
  }
  function qmTargetOf(it) { return (it.kind === "sub" ? "sub:" : "pkg:") + it.id; }
  function qmFileTarget(f) { return "file:" + favKey(f); }
  function qmOf(target) { var r = QM[target]; return r && QM_MARKS[r.mark] ? r.mark : ""; }
  function qmRec(target) { return QM[target] || null; }
  function qmLabel(mark) { return (QM_MARKS[mark] && QM_MARKS[mark].label) || "未标记"; }
  function qmTime(ts) {
    if (!ts) return "—";
    var d = new Date(ts), p = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }
  function qmSet(target, mark) {
    if (!target) return "";
    if (!mark) { delete QM[target]; qmSave(); return ""; }
    if (!qmValid(mark)) return qmOf(target);
    QM[target] = { mark: mark, at: Date.now() };
    qmSave();
    return mark;
  }
  function qmClearAll() { QM = Object.create(null); qmSave(); }
  function qmDescribe(target) {
    var kind = "其他", id = target, name = target, brand = "", year = "", openId = "", valid = false;
    if (target.indexOf("pkg:") === 0) {
      id = target.slice(4); var p = PKG[id];
      kind = "整包"; openId = id;
      if (p) { valid = true; name = p.name || id; brand = p.brand || ""; year = yearText({ y: p.y, r: p.r }); }
    } else if (target.indexOf("sub:") === 0) {
      id = target.slice(4); var s = SUB[id];
      kind = "子包"; openId = id;
      if (s) { valid = true; name = s.name || id; brand = s.brand || (PKG[s.pkg] && PKG[s.pkg].brand) || ""; year = yearText({ y: s.y, r: s.r }); }
    } else if (target.indexOf("file:") === 0) {
      var parts = target.slice(5).split("|"), fp = parts[0] || "", fsp = parts[1] || "", fn = parts[3] || "";
      var pkg = PKG[fp], sub = fsp && SUB[fsp];
      kind = "文件"; name = fn || "（未知文件）"; openId = fsp || fp;
      if (pkg || sub) { valid = true; id = fp; brand = (sub && sub.brand) || (pkg && pkg.brand) || ""; year = sub ? yearText({ y: sub.y, r: sub.r }) : yearText({ y: pkg.y, r: pkg.r }); }
    }
    return { kind: kind, id: id, name: name, brand: brand, year: year, openId: openId, valid: valid };
  }
  function qmSelectHtml(target, extraCls) {
    var cur = qmOf(target);
    var cls = "qm-select" + (extraCls ? " " + extraCls : "") + (cur ? " " + QM_MARKS[cur].cls : "");
    return '<select class="' + cls + '" data-qm-target="' + esc(target) + '" aria-label="档案质量标记" title="档案质量标记（只存本机浏览器）">' +
      '<option value=""' + (cur ? "" : " selected") + '>未标记</option>' +
      QM_ORDER.map(function (m) { return '<option value="' + m + '"' + (cur === m ? " selected" : "") + '>' + esc(QM_MARKS[m].label) + '</option>'; }).join("") +
      '</select>';
  }
  function qmSyncSelect(sel) {
    if (!sel) return;
    var cur = qmOf(sel.getAttribute("data-qm-target"));
    var small = sel.classList.contains("qm-select-sm");
    sel.value = cur;
    sel.className = "qm-select" + (small ? " qm-select-sm" : "") + (cur ? " " + QM_MARKS[cur].cls : "");
  }
  function qmDrawerHtml(target) {
    var cur = qmOf(target), rec = qmRec(target);
    var btns = QM_ORDER.map(function (m) {
      return '<button type="button" class="qm-btn ' + QM_MARKS[m].cls + (cur === m ? " on" : "") + '" data-qm-set="' + esc(target) + '" data-qm-mark="' + m + '" aria-pressed="' + (cur === m ? "true" : "false") + '" title="' + esc(QM_MARKS[m].desc) + '">' + esc(QM_MARKS[m].label) + '</button>';
    }).join("");
    return '<h4>档案质量标记</h4><div class="qm-btns">' + btns + '</div>' +
      '<div class="qm-drawer-foot"><span>' + (cur ? '当前标记：<b>' + esc(qmLabel(cur)) + '</b>' + (rec && rec.at ? " · " + esc(qmTime(rec.at)) : "") : "尚未标记，点上方按钮选择") + '</span>' +
      (cur ? '<button type="button" class="ghost small" data-qm-set="' + esc(target) + '" data-qm-mark="">清除标记</button>' : "") + '</div>' +
      '<p class="qm-note">标记只保存在本机浏览器（localStorage · catalogQualityMarks），不写入索引，也不改动原始文件。</p>';
  }
  function qmRenderFilterChips() {
    var box = $("filter-qm"); if (!box) return;
    var cnt = {}; QM_ORDER.forEach(function (m) { cnt[m] = 0; });
    ITEMS.forEach(function (it) { var mk = qmOf(qmTargetOf(it)); if (mk) cnt[mk]++; });
    box.innerHTML = QM_ORDER.map(function (m) {
      return '<button type="button" class="chip qm-chip ' + QM_MARKS[m].cls + (S.qmFilter.has(m) ? " on" : "") + '" data-qm-filter="' + m + '" aria-pressed="' + (S.qmFilter.has(m) ? "true" : "false") + '" title="' + esc(QM_MARKS[m].desc) + '">' + esc(QM_MARKS[m].label) + ' <span class="n">' + cnt[m] + '</span></button>';
    }).join("");
  }
  function qmApply(target, mark, opts) {
    opts = opts || {};
    var before = qmOf(target);
    if (mark && before === mark) return;
    if (!mark && !before) return;
    qmSet(target, mark);
    notify(mark ? "已标记为「" + qmLabel(mark) + "」" : "已清除该条目的质量标记", mark ? "success" : "info", 1500);
    qmAfterChange(target, opts);
  }
  function qmAfterChange(target, opts) {
    opts = opts || {};
    Array.prototype.forEach.call(document.querySelectorAll("select[data-qm-target]"), function (sel) {
      if (sel.getAttribute("data-qm-target") === target) qmSyncSelect(sel);
    });
    qmRenderFilterChips();
    if (opts.drawer) {
      var sec = $("qm-drawer-sec");
      if (sec) sec.innerHTML = qmDrawerHtml(target);
    }
    if (S.analysis === "quality") { renderQuality(); return; }
    if (S.analysis === "files") { if (S.fileQm) renderAnalysis(); return; }
    if (!S.favoriteOnly && !S.playlistOnly) render();
  }
  function qmSuggestList(kind) {
    var out = [];
    ITEMS.forEach(function (it) {
      if (it.kind !== "pkg") return;
      var hit = false;
      if (kind === "noyear") hit = (it.y === null || it.y === undefined) && !it.r;
      else if (kind === "dup") hit = !!it.dup && !it.dupPrimary;
      else if (kind === "pending") hit = it.c === "low";
      if (hit) out.push(it);
    });
    return out;
  }
  function qmApplySuggest(kind) {
    if (!QM_MARKS[kind]) return;
    var cands = qmSuggestList(kind), added = 0, skipped = 0;
    cands.forEach(function (it) {
      var t = qmTargetOf(it);
      if (qmOf(t)) { skipped++; return; }
      QM[t] = { mark: kind, at: Date.now() }; added++;
    });
    if (!added) { notify("这些候选条目都已经有标记了，未做改动", "info", 2000); return; }
    qmSave();
    notify("已把 " + added + " 个包标为「" + qmLabel(kind) + "」" + (skipped ? "（跳过已有的 " + skipped + " 个标记）" : ""), "success", 2400);
    qmRenderFilterChips();
    renderQuality();
  }
  function qmGotoFilter(mark) {
    S.qmFilter.clear();
    if (mark) S.qmFilter.add(mark);
    if (S.qmFilter.size && !S.qmPanelTab) S.qmPanelTab = "";
    S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.page = 1;
    qmRenderFilterChips();
    syncArchiveNavigation("all");
    render();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  /* 第 14 项（清单）：质量标记「疑似重复」与「重复与重叠」面板联动 */
  function dupGroupById(gid) {
    var gs = C.dup_groups || [];
    for (var i = 0; i < gs.length; i++) { if (gs[i].id === gid) return gs[i]; }
    return null;
  }
  function dupNonPrimaryMembers(g) {
    return (g && g.members ? g.members : []).filter(function (id) { var p = PKG[id]; return p && !p.dup_primary; });
  }
  function dupNonPrimaryOfPair(o) {
    var ids = [o.a, o.b], hit = "";
    for (var i = 0; i < ids.length; i++) {
      var p = PKG[ids[i]];
      if (p && p.dup_group && !p.dup_primary) { if (hit) return ""; hit = ids[i]; }
    }
    return hit;
  }
  function qmGotoOverlap() {
    if (isReadonlyView()) { notify("只读访问不提供重复 / 重叠分析", "info", 2200); return; }
    S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = "overlap";
    syncArchiveNavigation("overlap");
    render();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  function qmMarkDupPkgs(ids) {
    var added = 0, already = 0, skipped = 0, changed = [];
    (ids || []).forEach(function (id) {
      if (!PKG[id]) return;
      var t = "pkg:" + id, cur = qmOf(t);
      if (cur === "dup") { already++; return; }
      if (cur) { skipped++; return; }
      QM[t] = { mark: "dup", at: Date.now() }; added++; changed.push(t);
    });
    if (!added) {
      if (already && !skipped) notify("这些包都已经标为「疑似重复」了，未做改动", "info", 2200);
      else if (skipped) notify("这些包已有其他质量标记，未覆盖（" + skipped + " 个）；可在质量面板里调整", "info", 2800);
      else notify("没有可标记的包", "info", 1800);
      return false;
    }
    qmSave();
    notify("已把 " + added + " 个包标为「疑似重复」" + (already ? "（另 " + already + " 个已标过）" : "") + (skipped ? "（跳过已有其他标记的 " + skipped + " 个）" : ""), "success", 2600);
    changed.forEach(function (t) {
      Array.prototype.forEach.call(document.querySelectorAll("select[data-qm-target]"), function (sel) {
        if (sel.getAttribute("data-qm-target") === t) qmSyncSelect(sel);
      });
    });
    qmRenderFilterChips();
    if (S.analysis === "overlap") renderAnalysis();
    else if (S.analysis === "quality") renderQuality();
    else if (S.analysis === "files") { if (S.fileQm) renderAnalysis(); }
    else if (!S.favoriteOnly && !S.playlistOnly) render();
    return true;
  }
  /* 第 19 项（清单）：重复包合并清单导出（近重复组 → 建议保留代表包 / 合并移除成员包；只读导出，不改原始数据与质量标记） */
  function dupPairOf(a, b) {
    for (var i = 0; i < OVERLAPS.length; i++) {
      var o = OVERLAPS[i];
      if ((o.a === a && o.b === b) || (o.a === b && o.b === a)) return o;
    }
    return null;
  }
  function dupPkgBrief(id) {
    var p = PKG[id] || {}, mk = qmOf("pkg:" + id);
    return {
      id: id, name: p.name || id, brand: p.brand || "", year: yearText(p),
      audio: p.audio || 0, audio_unique: p.audio_unique || 0, size_bytes: p.size_bytes || 0,
      dup_group: p.dup_group || "", dup_primary: !!p.dup_primary, dup_intra: p.dup_intra || 0,
      mark: mk || "", mark_label: mk ? qmLabel(mk) : ""
    };
  }
  function mergePlanData() {
    var groups = (C.dup_groups || []).map(function (g) {
      var keep = dupPkgBrief(g.primary);
      var rel = "", releaseAudio = 0, releaseUnique = 0, releaseBytes = 0, uniqueOnly = 0;
      var members = dupNonPrimaryMembers(g).map(function (id) {
        var m = dupPkgBrief(id), o = dupPairOf(g.primary, id) || {};
        var kind = o.kind || (g.min_jaccard >= 1 ? "identical" : "near_duplicate");
        var shared = o.shared || 0, only = Math.max(0, m.audio_unique - shared);
        if (!rel) rel = kind;
        uniqueOnly += only; releaseAudio += m.audio; releaseUnique += m.audio_unique; releaseBytes += m.size_bytes;
        return {
          id: m.id, name: m.name, brand: m.brand, year: m.year,
          audio: m.audio, audio_unique: m.audio_unique, size_bytes: m.size_bytes, dup_intra: m.dup_intra,
          mark: m.mark, mark_label: m.mark_label,
          relation: kind, shared: shared, jaccard: o.jaccard !== undefined ? o.jaccard : g.min_jaccard, containment: o.containment,
          unique_only: only,
          action: kind === "identical" ? "remove" : "merge_then_remove",
          action_label: kind === "identical" ? "可移除（与代表包完全一致，无需迁移音频）" : (only > 0 ? "可合并后移除（先迁移 " + only + " 个成员独有音频）" : "可合并后移除（成员音频代表包已全覆盖，无需迁移）"),
          release_audio: m.audio, release_unique: m.audio_unique, release_bytes: m.size_bytes
        };
      });
      return {
        id: g.id, primary: g.primary, keep: keep, relation: rel || (g.min_jaccard >= 1 ? "identical" : "near_duplicate"),
        similarity: g.min_jaccard, audio_unique_min: g.audio_unique_min, audio_unique_max: g.audio_unique_max,
        release_audio: releaseAudio, release_unique: releaseUnique, release_bytes: releaseBytes, member_unique_only: uniqueOnly,
        members: members
      };
    });
    var dupPairs = OVERLAPS.filter(function (o) { return o.kind === "identical" || o.kind === "near_duplicate"; }).map(function (o) {
      var mergeId = dupNonPrimaryOfPair(o) || "", keepId = "";
      if (mergeId) keepId = (o.a === mergeId ? o.b : o.a);
      else {
        var pa = PKG[o.a] || {}, pb = PKG[o.b] || {};
        if ((pb.audio_unique || 0) > (pa.audio_unique || 0)) { mergeId = o.a; keepId = o.b; } else { mergeId = o.b; keepId = o.a; }
      }
      var kp = dupPkgBrief(keepId), mp = dupPkgBrief(mergeId);
      return {
        kind: o.kind, keep_id: keepId, keep_name: kp.name, merge_id: mergeId, merge_name: mp.name,
        a: o.a, an: o.an, b: o.b, bn: o.bn,
        shared: o.shared, unique: o.unique, jaccard: o.jaccard, containment: o.containment,
        member_unique_only: Math.max(0, mp.audio_unique - (o.shared || 0))
      };
    }).sort(function (x, y) { return (y.jaccard - x.jaccard) || (x.keep_id < y.keep_id ? -1 : (x.keep_id > y.keep_id ? 1 : 0)); });
    var containPairs = OVERLAPS.filter(function (o) { return o.kind === "subset" || o.kind === "superset"; }).map(function (o) {
      var smallId = o.kind === "subset" ? o.a : o.b, largeId = o.kind === "subset" ? o.b : o.a;
      var sp = dupPkgBrief(smallId), lp = dupPkgBrief(largeId);
      return {
        kind: o.kind, small_id: smallId, small_name: sp.name, large_id: largeId, large_name: lp.name,
        shared: o.shared, small_unique: sp.audio_unique, large_unique: lp.audio_unique,
        small_only: Math.max(0, sp.audio_unique - o.shared), large_only: Math.max(0, lp.audio_unique - o.shared),
        jaccard: o.jaccard, containment: o.containment, a: o.a, an: o.an, b: o.b, bn: o.bn
      };
    }).sort(function (x, y) { return (y.shared - x.shared) || (x.small_id < y.small_id ? -1 : 1); });
    var tot = { audio: 0, unique: 0, bytes: 0, only: 0, markedDup: 0, members: 0 };
    groups.forEach(function (g) {
      tot.audio += g.release_audio; tot.unique += g.release_unique; tot.bytes += g.release_bytes; tot.only += g.member_unique_only;
      g.members.forEach(function (m) { tot.members++; if (m.mark === "dup") tot.markedDup++; });
    });
    var kinds = {};
    dupPairs.forEach(function (p) { kinds[p.kind] = (kinds[p.kind] || 0) + 1; });
    var summary = {
      dup_groups: groups.length, merge_candidates: tot.members,
      release_audio: tot.audio, release_unique: tot.unique, release_bytes: tot.bytes, member_unique_only: tot.only,
      identical_pairs: kinds.identical || 0, near_duplicate_pairs: kinds.near_duplicate || 0,
      subset_pairs: containPairs.filter(function (p) { return p.kind === "subset"; }).length,
      superset_pairs: containPairs.filter(function (p) { return p.kind === "superset"; }).length,
      containment_pairs: containPairs.length,
      overlap_pairs_total: OVERLAPS.length,
      marked_dup: tot.markedDup
    };
    return { generated_at: statLocalIso(), index_generated_at: C.generated_at || "", summary: summary, groups: groups, duplicate_pairs: dupPairs, containment_pairs: containPairs };
  }
  function mergeMdCell(v) { return String(v === undefined || v === null ? "" : v).replace(/\|/g, "\\|").replace(/\r?\n/g, " "); }
  function mergePct(v) { return (Number(v || 0) * 100).toFixed(1) + "%"; }
  function mergePlanMarkdown(plan) {
    var s = plan.summary, L = [];
    L.push("# 系统铃声档案馆 · 重复包合并清单");
    L.push("");
    L.push("- 导出时间：" + plan.generated_at + "（本机时间）");
    if (plan.index_generated_at) L.push("- 索引生成时间：" + plan.index_generated_at);
    L.push("- 数据范围：" + fmtNum(C.stats.packages) + " 个包 / " + fmtNum(C.stats.audio) + " 个音频；近重复组 " + fmtNum(s.dup_groups) + " 组，重叠包对 " + fmtNum(s.overlap_pairs_total) + " 对");
    L.push("- **只读清单**：不会删除或改动原始压缩包、索引与质量标记；「可合并 / 可移除」均为建议，执行前请人工确认。");
    L.push("");
    L.push("## 一、结论摘要");
    L.push("");
    L.push("- 建议保留的代表包 **" + fmtNum(s.dup_groups) + "** 个；建议合并后移除的非代表包 **" + fmtNum(s.merge_candidates) + "** 个");
    L.push("- 移除后预计释放 **" + fmtNum(s.release_audio) + "** 个音频文件（去重后 " + fmtNum(s.release_unique) + " 个唯一音频）/ " + fmtNum(s.release_bytes) + " 字节（约 " + fmtSize(s.release_bytes) + "）");
    var onlyParts = plan.groups.filter(function (g) { return g.member_unique_only > 0; }).map(function (g) { return g.id + " " + g.member_unique_only + " 个"; });
    L.push("- 其中仅存在于待移除成员包、代表包里没有的唯一音频 **" + fmtNum(s.member_unique_only) + "** 个" + (onlyParts.length ? "（" + onlyParts.join("、") + "）" : "") + "，移除前需迁移到代表包");
    L.push("- 近重复包对：`identical`（完全一致）" + s.identical_pairs + " 对，`near_duplicate`（高度相似）" + s.near_duplicate_pairs + " 对");
    L.push("- 仅作参考：`subset` " + s.subset_pairs + " 对、`superset` " + s.superset_pairs + " 对（包含关系，不自动判删）；一般重叠（`overlap`）" + Math.max(0, s.overlap_pairs_total - s.identical_pairs - s.near_duplicate_pairs - s.containment_pairs) + " 对（仅部分重叠，不列入合并建议）");
    L.push("- 当前质量标记「疑似重复」：已标 " + s.marked_dup + " / " + s.merge_candidates + " 个非代表成员（本清单不修改标记）");
    L.push("");
    L.push("## 二、可合并 / 可移除的近重复组");
    L.push("");
    L.push("| 组 | 建议保留（代表包） | 建议合并移除 | 关系 | 相似度 | 成员独有音频 | 释放音频 | 释放空间 | 建议动作 |");
    L.push("|---|---|---|---|---:|---:|---:|---:|---|");
    plan.groups.forEach(function (g) {
      g.members.forEach(function (m, i) {
        L.push("| " + (i === 0 ? mergeMdCell(g.id) : "") + " | " + (i === 0 ? mergeMdCell(g.primary + " " + g.keep.name) : "") + " | " + mergeMdCell(m.id + " " + m.name) + " | " + mergeMdCell(m.relation) + " | " + mergePct(m.jaccard) + " | " + m.unique_only + " | " + fmtNum(m.audio) + " | " + fmtSize(m.size_bytes) + " | " + mergeMdCell(m.action_label) + " |");
      });
    });
    L.push("");
    L.push("## 三、逐包明细（保留包 / 待合并成员）");
    L.push("");
    L.push("| 组 | 包 | 名称 | 品牌 | 年份 | 角色 | 音频文件 | 唯一音频 | 包内重复 | 字节 | 当前质量标记 |");
    L.push("|---|---|---|---|---|---|---:|---:|---:|---:|---|");
    plan.groups.forEach(function (g) {
      L.push("| " + mergeMdCell(g.id) + " | " + mergeMdCell(g.primary) + " | " + mergeMdCell(g.keep.name) + " | " + mergeMdCell(g.keep.brand) + " | " + mergeMdCell(g.keep.year) + " | 保留（代表包） | " + fmtNum(g.keep.audio) + " | " + fmtNum(g.keep.audio_unique) + " | " + fmtNum(g.keep.dup_intra) + " | " + fmtNum(g.keep.size_bytes) + " | " + mergeMdCell(g.keep.mark_label || "—") + " |");
      g.members.forEach(function (m) {
        L.push("| " + mergeMdCell(g.id) + " | " + mergeMdCell(m.id) + " | " + mergeMdCell(m.name) + " | " + mergeMdCell(m.brand) + " | " + mergeMdCell(m.year) + " | 待合并移除 | " + fmtNum(m.audio) + " | " + fmtNum(m.audio_unique) + " | " + fmtNum(m.dup_intra) + " | " + fmtNum(m.size_bytes) + " | " + mergeMdCell(m.mark_label || "未标记") + " |");
      });
    });
    L.push("");
    L.push("## 四、完全一致 / 近重复包对（identical · near_duplicate）");
    L.push("");
    L.push("| 关系 | 建议保留 | 建议合并 | 共享唯一音频 | 成员独有音频 | Jaccard | 包含度 |");
    L.push("|---|---|---|---:|---:|---:|---:|");
    plan.duplicate_pairs.forEach(function (p) {
      L.push("| " + mergeMdCell(p.kind) + " | " + mergeMdCell(p.keep_id + " " + p.keep_name) + " | " + mergeMdCell(p.merge_id + " " + p.merge_name) + " | " + fmtNum(p.shared) + " | " + fmtNum(p.member_unique_only) + " | " + mergePct(p.jaccard) + " | " + mergePct(p.containment) + " |");
    });
    L.push("");
    L.push("## 五、包含关系参考（subset · superset，仅提示，不自动判删）");
    L.push("");
    L.push("| 关系 | 被包含的小包 | 包含方大包 | 共享唯一音频 | 小包独有 | 大包独有 | Jaccard | 包含关系 |");
    L.push("|---|---|---|---:|---:|---:|---:|---|");
    plan.containment_pairs.forEach(function (p) {
      L.push("| " + mergeMdCell(p.kind) + " | " + mergeMdCell(p.small_id + " " + p.small_name) + " | " + mergeMdCell(p.large_id + " " + p.large_name) + " | " + fmtNum(p.shared) + " | " + fmtNum(p.small_only) + " | " + fmtNum(p.large_only) + " | " + mergePct(p.jaccard) + " | " + mergeMdCell(p.small_id + " ⊂ " + p.large_id) + " |");
    });
    L.push("");
    L.push("## 六、口径说明");
    L.push("");
    L.push("- **唯一音频**：同一包内按音频内容去重后的音频数；「音频文件」为压缩包内实际文件数，二者之差为包内重复（`包内重复`）。");
    L.push("- **共享 / Jaccard / 包含度**：共享 = 两包共有的唯一音频数；Jaccard = 共享 ÷ 两包唯一音频并集；包含度 = 共享 ÷ 包 A 的唯一音频数。");
    L.push("- **identical**：两包唯一音频集合完全相同（Jaccard 100%），可保留一个、移除另一个，无需迁移音频。");
    L.push("- **near_duplicate**：Jaccard ≥ 0.95 且高度包含，仅少量音频不一致；建议先把「成员独有音频」迁移到代表包，再移除成员包。");
    L.push("- **subset / superset**：一个包的音频几乎全部被另一个包包含，但双方仍有独有内容（可能是同系列不同版本），需人工核对，不作为删除依据。");
    L.push("- **overlap**：仅部分重叠，不列入本清单建议；可在「重复 / 重叠分析」面板逐对查看文件差异。");
    L.push("- 质量标记「疑似重复」与其它个人数据只存本机浏览器；本清单导出不修改任何标记。");
    return L.join("\n");
  }
  function mergePlanJson(plan) {
    return JSON.stringify({
      app: "铃声档案馆", kind: "catalogMergePlan", exported_at: plan.generated_at, index_generated_at: plan.index_generated_at,
      readonly: true, summary: plan.summary, groups: plan.groups, duplicate_pairs: plan.duplicate_pairs, containment_pairs: plan.containment_pairs
    }, null, 2);
  }
  // 表格软件会把带引号的公式当作公式执行。先按文本保护，再做 CSV 双引号转义。
  function csvCell(value) {
    var text = value == null ? "" : String(value);
    if (/^[\t\r\n]|^[\s\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f]*[=+\-@＝＋－＠]/.test(text)) {
      text = "'" + text;
    }
    return '"' + text.replace(/"/g, '""') + '"';
  }
  function csvRows(rows) {
    return rows.map(function (row) { return row.map(csvCell).join(","); }).join("\r\n");
  }
  function mergePlanCsv(plan) {
    var headers = ["group_id", "action", "action_label", "keep_id", "keep_name", "merge_id", "merge_name", "brand", "year", "relation", "jaccard", "shared_unique", "member_unique_only", "member_audio", "member_unique", "member_intra_dup", "member_size_bytes", "release_audio", "release_unique", "release_bytes", "current_mark", "current_mark_label"];
    var rows = [];
    plan.groups.forEach(function (g) {
      g.members.forEach(function (m) {
        rows.push([g.id, m.action, m.action_label, g.primary, g.keep.name, m.id, m.name, m.brand, m.year, m.relation, Number(m.jaccard || 0).toFixed(4), m.shared, m.unique_only, m.audio, m.audio_unique, m.dup_intra, m.size_bytes, m.release_audio, m.release_unique, m.release_bytes, m.mark, m.mark_label]);
      });
    });
    var csv = csvRows([headers].concat(rows));
    return "\ufeff" + csv;
  }
  function mergePlanExport(kind) {
    var plan = mergePlanData();
    if (!plan.groups.length && !plan.duplicate_pairs.length) { notify("当前索引没有识别出可合并的重复包", "info", 2200); return; }
    var base = "catalog_merge_plan_" + statStamp();
    if (kind === "md") downloadTextFile(base + ".md", mergePlanMarkdown(plan) + "\n", "text/markdown");
    else if (kind === "json") downloadTextFile(base + ".json", mergePlanJson(plan), "application/json");
    else if (kind === "csv") downloadTextFile(base + ".csv", mergePlanCsv(plan), "text/csv");
  }
  /* 第 4 项（清单）：近重复成员独有音频迁移清单（只读，数据由 build_catalog.py 写入 C.dup_migration；不改原始合集与索引） */
  function dupMigrationPlan() {
    var dm = C.dup_migration;
    if (!dm || !Array.isArray(dm.groups)) return null;
    return dm;
  }
  function dupMigStats(dm) {
    var s = (dm && dm.summary) || {}, tot = { groups: 0, members: 0, withUnique: 0, uniqueOnly: 0, uniqueBytes: 0, conflicts: 0 };
    (dm.groups || []).forEach(function (g) {
      tot.groups++;
      (g.members || []).forEach(function (m) {
        tot.members++;
        if (m.unique_only > 0) tot.withUnique++;
        tot.uniqueOnly += m.unique_only || 0;
        tot.uniqueBytes += m.unique_only_bytes || 0;
        tot.conflicts += m.same_path_conflict || 0;
      });
    });
    return { summary: s, tot: tot };
  }
  function dupMigMarkdown(dm) {
    var st = dupMigStats(dm), t = st.tot, L = [];
    L.push("# 系统铃声档案馆 · 近重复成员独有音频迁移单");
    L.push("");
    L.push("- 导出时间：" + statLocalIso() + "（本机时间）");
    L.push("- 清单生成时间：" + (dm.generated_at || "—") + "；索引生成时间：" + (dm.index_generated_at || C.generated_at || "—"));
    L.push("- **只读清单**：比对口径 = zip 中央目录 CRC32 + 文件字节数（与项目索引器一致）；不改动原始合集、所选索引。");
    L.push("");
    L.push("## 一、摘要");
    L.push("");
    L.push("- 近重复组 " + t.groups + " 组，非代表成员 " + t.members + " 个；其中 **" + t.withUnique + " 个成员** 有代表包未覆盖的独有音频，共 **" + t.uniqueOnly + "** 个（" + t.uniqueBytes + " 字节，约 " + fmtSize(t.uniqueBytes) + "）。");
    L.push("- 同名不同内容的路径冲突 **" + t.conflicts + "** 处：迁移包内改名为 `<原名>__from_<成员包id>.<原扩展名>` 保留，不覆盖代表包同名文件。");
    L.push("- 其余 " + (t.members - t.withUnique) + " 个成员独有音频为 0，可直接按合并清单移除。");
    L.push("");
    L.push("## 二、迁移包清单（有独有音频的成员）");
    L.push("");
    L.push("| 组 | 代表包（保留） | 成员包（待合并移除） | 独有音频 | 独有字节 | 冲突 | 迁移包名 |");
    L.push("|---|---|---|---:|---:|---:|---|");
    var none = [];
    (dm.groups || []).forEach(function (g) {
      (g.members || []).forEach(function (m) {
        if (!m.unique_only) { none.push(m); return; }
        L.push("| " + g.id + " | " + g.primary.id + " " + mergeMdCell(g.primary.name) + " | " + m.id + " " + mergeMdCell(m.name) + " | " + m.unique_only + " | " + m.unique_only_bytes + " | " + (m.same_path_conflict || 0) + " | `merge_" + g.id + "_" + m.id + "_into_" + g.primary.id + ".zip` |");
      });
    });
    L.push("");
    L.push("## 三、无需迁移的成员（独有音频 0，可直接按合并清单移除）");
    L.push("");
    if (none.length) none.forEach(function (m) { L.push("- " + m.id + " " + mergeMdCell(m.name) + "（" + (m.path || "") + "）"); });
    else L.push("- 无");
    L.push("");
    L.push("## 四、独有音频明细");
    L.push("");
    (dm.groups || []).forEach(function (g) {
      (g.members || []).forEach(function (m) {
        if (!m.files || !m.files.length) return;
        L.push("### " + g.id + " · " + m.id + " " + mergeMdCell(m.name) + " → 迁移入 " + g.primary.id + " " + mergeMdCell(g.primary.name));
        L.push("");
        L.push("| 路径 | 字节 | CRC32 | 冲突 |");
        L.push("|---|---:|---|---|");
        m.files.forEach(function (f) {
          L.push("| `" + mergeMdCell(f.path) + "` | " + f.size + " | " + f.crc32 + " | " + (f.same_path_conflict ? "同名不同内容，迁移包改名" : "—") + " |");
        });
        L.push("");
      });
    });
    L.push("## 五、执行步骤（人工）");
    L.push("");
    L.push("1. 生成迁移包：`python tools/catalog_fp.py export --out \"<目标目录>\"`（只读原始合集，输出 3 个迁移 zip + `migration_export_report.json` + `migration_plan.md`）。");
    L.push("2. 抽查迁移包：条目数 = 代表包条目数 + 独有音频数；`__from_` 改名文件存在；`zipfile.testzip()` 无坏块。");
    L.push("3. 替换代表包：把迁移包复制为对应代表包的原始路径（旧代表包先另存备份），再按入库流程重建索引（tools/build_index.py + `tools/build_catalog.py` + `tools/validate_catalog.py`），确认新代表包 `audio_unique` = 旧值 + 独有音频数。");
    L.push("4. 确认新代表包可试听、文件清单齐全后，再把成员包移出合集并重建索引。");
    L.push("");
    L.push("> 本工具不改动原始合集、所选索引；如不放心，可先在副本目录用 `--root` 参数试验。");
    return L.join("\n");
  }
  function dupMigJson(dm) {
    return JSON.stringify({
      app: "铃声档案馆", kind: "catalogDupMigrationPlan", exported_at: statLocalIso(),
      generated_at: dm.generated_at || "", index_generated_at: dm.index_generated_at || C.generated_at || "",
      readonly: true, summary: dupMigStats(dm).tot, groups: dm.groups || []
    }, null, 2);
  }
  function dupMigCommands(dm) {
    var L = ["# 近重复成员独有音频迁移（在项目目录执行；只读原始合集）", "python tools/catalog_fp.py export --out \"铃声音效待合并\""];
    (dm.groups || []).forEach(function (g) {
      (g.members || []).forEach(function (m) {
        if (!m.unique_only) return;
        L.push("# " + g.id + "：" + m.id + " " + m.name + " 的 " + m.unique_only + " 个独有音频 → 迁入 " + g.primary.id + " " + g.primary.name + "（目标路径 " + (g.primary.path || g.primary.id) + "）");
      });
    });
    L.push("# 生成后核对 migration_export_report.json 与 migration_plan.md，再按迁移单替换代表包并重建索引");
    return L.join("\n");
  }
  function dupMigExport(kind) {
    var dm = dupMigrationPlan();
    if (!dm) { notify("当前索引没有独有音频迁移数据（请先重新构建目录）", "info", 2400); return; }
    var base = "catalog_dup_migration_" + statStamp();
    if (kind === "md") downloadTextFile(base + ".md", dupMigMarkdown(dm) + "\n", "text/markdown");
    else if (kind === "json") downloadTextFile(base + ".json", dupMigJson(dm), "application/json");
  }
  function dupMigBlockHtml() {
    var dm = dupMigrationPlan();
    if (!dm) return "";
    var st = dupMigStats(dm), t = st.tot;
    if (!t.members) return "";
    var rows = "";
    (dm.groups || []).forEach(function (g) {
      (g.members || []).forEach(function (m) {
        var filesHtml = "";
        if (m.files && m.files.length) {
          filesHtml = '<details class="dup-mig-files"><summary>查看 ' + m.unique_only + ' 个独有音频（' + fmtSize(m.unique_only_bytes) + '）</summary><ul>' + m.files.map(function (f) {
            return '<li><code>' + esc(f.path) + '</code> <span class="d-note">' + fmtSize(f.size) + ' · CRC32 ' + esc(String(f.crc32)) + '</span>' + (f.same_path_conflict ? ' <span class="tag qm-tag dup-mig-conflict" title="与代表包同名但内容不同：迁移包内改名为 原名__from_' + esc(m.id) + '.原扩展名 保留">同名冲突→改名</span>' : '') + '</li>';
          }).join("") + '</ul></details>';
        } else filesHtml = '<span class="d-note">无需迁移</span>';
        rows += '<tr' + (m.unique_only ? '' : ' class="dup-mig-none"') + '><td>' + esc(g.id) + '</td><td><a class="analysis-link" data-open="' + esc(g.primary.id) + '">' + esc(g.primary.id + ' ' + g.primary.name) + '</a></td><td><a class="analysis-link" data-open="' + esc(m.id) + '">' + esc(m.id + ' ' + m.name) + '</a></td><td class="num">' + (m.unique_only ? '<b>' + fmtNum(m.unique_only) + '</b>' : '0') + '</td><td class="num">' + (m.unique_only ? fmtSize(m.unique_only_bytes) : '—') + '</td><td class="num">' + (m.same_path_conflict ? '<span class="dup-mig-warn">' + m.same_path_conflict + '</span>' : '—') + '</td><td>' + filesHtml + '</td></tr>';
      });
    });
    return '<section class="dup-mig" id="dup-mig" aria-label="成员独有音频迁移">' +
      '<div class="dup-mig-head"><h4>成员独有音频迁移 <span class="d-note">· 只读：按 zip 中央目录 CRC32 + 字节数比对，与项目索引器同口径</span></h4>' +
      '<div class="dup-mig-tools"><button type="button" class="ghost small" data-mig-export="md" title="导出可读的独有音频迁移单（Markdown）">导出迁移单 .md</button>' +
      '<button type="button" class="ghost small" data-mig-export="json" title="导出结构化迁移清单（JSON，kind: catalogDupMigrationPlan）">导出 .json</button>' +
      '<button type="button" class="ghost small" data-mig-copy="cmd" title="复制生成迁移包的 Python 命令（只读导出，不改原始合集）">复制迁移命令</button></div></div>' +
      '<p class="d-note dup-mig-line"><b>' + fmtNum(t.withUnique) + '</b> / ' + fmtNum(t.members) + ' 个待移除成员有代表包未覆盖的独有音频，共 <b>' + fmtNum(t.uniqueOnly) + '</b> 个（' + fmtSize(t.uniqueBytes) + '）；同名不同内容冲突 <b>' + fmtNum(t.conflicts) + '</b> 处（迁移包内改名为 <code>原名__from_包id.扩展名</code> 保留）。其余 ' + fmtNum(t.members - t.withUnique) + ' 个成员无独有音频，可直接按合并清单移除。</p>' +
      '<div class="qm-table-wrap"><table class="analysis-table dup-mig-table"><thead><tr><th>组</th><th>代表包（保留）</th><th>成员包（待合并移除）</th><th class="num">独有音频</th><th class="num">独有大小</th><th class="num">冲突</th><th>明细 / 迁移包</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<p class="d-note dup-mig-line">生成迁移包在本机命令行执行：<code>python tools/catalog_fp.py export --out "铃声音效待合并"</code>（只读原始合集，输出 <code>merge_g05_p0906_into_p0907.zip</code> 这类「代表包全部条目 + 成员独有音频」候选 zip 与 <code>migration_export_report.json</code> / <code>migration_plan.md</code>）；人工核对后再替换代表包并重建索引，本页面不会改动原合集与索引。</p></section>';
  }
  function qmExportRows() {
    var rows = Object.keys(QM).map(function (target) {
      var rec = QM[target], info = qmDescribe(target);
      return { target: target, type: info.kind, item_id: info.id, name: info.name, brand: info.brand, year: info.year, mark: rec.mark, mark_label: qmLabel(rec.mark), marked_at: rec.at ? qmTime(rec.at) : "" };
    });
    rows.sort(function (a, b) { return a.mark.localeCompare(b.mark) || (a.target < b.target ? -1 : (a.target > b.target ? 1 : 0)); });
    return rows;
  }
  function qmExportJson() {
    var rows = qmExportRows();
    if (!rows.length) { notify("还没有任何质量标记可导出", "info", 2000); return; }
    var payload = { app: "铃声档案馆", kind: "catalogQualityMarks", exported_at: statLocalIso(), count: rows.length, marks: rows };
    downloadTextFile("catalog_quality_marks_" + statStamp() + ".json", JSON.stringify(payload, null, 2), "application/json");
  }
  function qmExportCsv() {
    var rows = qmExportRows();
    if (!rows.length) { notify("还没有任何质量标记可导出", "info", 2000); return; }
    var headers = ["target", "type", "item_id", "name", "brand", "year", "mark", "mark_label", "marked_at"];
    var csv = csvRows([headers].concat(rows.map(function (r) {
      return [r.target, r.type, r.item_id, r.name, r.brand, r.year, r.mark, r.mark_label, r.marked_at];
    })));
    downloadTextFile("catalog_quality_marks_" + statStamp() + ".csv", "\ufeff" + csv, "text/csv");
  }
  /* 质量标记导入：恢复 / 合并导出的 JSON（catalogQualityMarks），只改本机 localStorage */
  function qmImportPlanPayload(payload) {
    var rows = null;
    if (Array.isArray(payload)) rows = payload;
    else if (payload && typeof payload === "object") {
      if (Array.isArray(payload.marks)) rows = payload.marks;
      else if (payload.marks && typeof payload.marks === "object") {
        rows = Object.keys(payload.marks).map(function (k) {
          var v = payload.marks[k];
          return { target: k, mark: (v && typeof v === "object") ? v.mark : v, at: (v && typeof v === "object") ? v.at : 0 };
        });
      }
    }
    if (!rows) throw new Error("不是质量标记文件（缺少 marks 列表）");
    var added = 0, updated = 0, same = 0, invalid = 0, skipped = 0, unknownTarget = 0;
    var plan = [], seen = {};
    rows.forEach(function (r) {
      if (!r || typeof r !== "object") { invalid++; return; }
      var target = String(r.target || "").trim();
      var mark = String(r.mark || "").trim();
      if (!target || !qmValid(mark)) { invalid++; return; }
      if (seen[target]) { same++; return; }
      seen[target] = 1;
      var t = qmParseTime(r.at || r.marked_at);
      var prev = QM[target];
      if (t && prev && prev.at && prev.at >= t) { skipped++; return; }
      plan.push({ target: target, mark: mark, at: t || 0 });
      if (!prev) added++; else if (prev.mark !== mark) updated++;
      else same++;
      if (target.indexOf("file:") !== 0 && !qmDescribe(target).valid) unknownTarget++;
    });
    return { added: added, updated: updated, same: same, invalid: invalid, skipped: skipped, unknownTarget: unknownTarget, plan: plan, total: rows.length };
  }
  function qmParseTime(v) {
    if (v === undefined || v === null || v === "") return 0;
    if (typeof v === "number" && isFinite(v)) return v > 1e11 ? Math.floor(v) : Math.floor(v * 1000);
    var n = Number(v);
    if (isFinite(n) && String(v).trim() !== "" && n > 1e11) return Math.floor(n);
    var d = new Date(v); return isNaN(d.getTime()) ? 0 : d.getTime();
  }
  function qmCommitPlan(plan) {
    (plan || []).forEach(function (p) { QM[p.target] = { mark: p.mark, at: p.at || Date.now() }; });
    return qmSave();
  }
  function importQualityText(text, name) {
    var txt = String(text || "").replace(/^\ufeff/, "").trim();
    if (!txt) throw new Error("文件是空的");
    var ext = String(name || "").toLowerCase().split(".").pop();
    if (ext === "csv") throw new Error("暂不支持 CSV 导入：请使用「导出 JSON」得到的 .json 文件恢复");
    var payload;
    try { payload = JSON.parse(txt); } catch (e) { throw new Error("JSON 解析失败，请确认是质量标记导出的 .json 文件"); }
    if (payload && payload.kind && payload.kind !== "catalogQualityMarks") throw new Error("文件不是质量标记导出（kind=" + payload.kind + "）");
    var plan = qmImportPlanPayload(payload);
    if (!plan.plan.length) {
      var why = [];
      if (plan.same) why.push("相同 " + plan.same + " 条");
      if (plan.skipped) why.push("更旧跳过 " + plan.skipped + " 条");
      if (plan.invalid) why.push("无效 " + plan.invalid + " 条");
      notify("没有需要导入的变更（" + why.join("，") + "）", "info", 2800);
      return plan;
    }
    var msg = "将导入 " + plan.plan.length + " 条质量标记：新增 " + plan.added + " 条" + (plan.updated ? "，更新 " + plan.updated + " 条" : "") +
      (plan.same ? "，相同 " + plan.same + " 条" : "") + (plan.skipped ? "，更旧跳过 " + plan.skipped + " 条" : "") + (plan.invalid ? "，无效 " + plan.invalid + " 条" : "") +
      (plan.unknownTarget ? "，其中 " + plan.unknownTarget + " 条在当前索引里找不到对应包/子包" : "") +
      "。\n导入只写本机浏览器 localStorage，不改索引、不改原始文件。\n\n确定导入吗？";
    if (!window.confirm(msg)) { notify("已取消导入质量标记", "info", 1800); return null; }
    qmCommitPlan(plan.plan);
    S.qmPanelTab = "";
    qmRenderFilterChips();
    notify("已导入质量标记：新增 " + plan.added + " · 更新 " + plan.updated + " · 共 " + Object.keys(QM).length + " 条", "success", 2600);
    if (S.analysis === "quality") renderQuality();
    else if (S.analysis === "files") { if (S.fileQm) renderAnalysis(); }
    else if (!S.favoriteOnly && !S.playlistOnly) render();
    var sec = $("qm-drawer-sec");
    var dr = $("drawer");
    if (sec && dr && dr.classList.contains("open")) { var did = dr.getAttribute("data-id"); if (did) sec.innerHTML = qmDrawerHtml((SUB[did] ? "sub:" : "pkg:") + did); }
    return plan;
  }
  function renderQuality() {
    var qp = $("quality-panel"); if (!qp) return;
    var total = Object.keys(QM).length, byMark = {}, fileMarks = 0, validMarks = 0;
    QM_ORDER.forEach(function (m) { byMark[m] = 0; });
    Object.keys(QM).forEach(function (t) {
      var rec = QM[t]; if (!rec) return;
      byMark[rec.mark] = (byMark[rec.mark] || 0) + 1;
      if (t.indexOf("file:") === 0) fileMarks++;
      if (qmDescribe(t).valid) validMarks++;
    });
    var itemMarked = 0;
    ITEMS.forEach(function (it) { if (qmOf(qmTargetOf(it))) itemMarked++; });
    var tab = S.qmPanelTab || "";
    var rows = qmExportRows().filter(function (r) { return !tab || r.mark === tab; });
    // 面板列表按标记时间倒序
    rows.sort(function (a, b) { var ra = QM[a.target], rb = QM[b.target]; return ((rb && rb.at) || 0) - ((ra && ra.at) || 0) || (a.target < b.target ? -1 : 1); });
    var sugDefs = [
      ["noyear", "标出缺年份的包", "索引里没有年份提示（y 与年份区间都为空）的整包"],
      ["dup", "标出疑似重复", "近重复组里除代表包以外的成员（内容与组内代表高度相似）"],
      ["pending", "标出低置信度待核查", "年份置信度为「低」的整包，建议优先人工复核"]
    ];
    var sugHtml = sugDefs.map(function (s) {
      var all = qmSuggestList(s[0]), todo = all.filter(function (it) { return !qmOf(qmTargetOf(it)); });
      var done = all.length - todo.length;
      return '<button type="button" class="ghost small qm-suggest-btn ' + QM_MARKS[s[0]].cls + '" data-qm-suggest="' + s[0] + '" title="' + esc(s[2]) + '"' + (todo.length ? "" : " disabled") + '>' + esc(s[1]) + ' <b>' + todo.length + '</b>' + (done ? ' <span>已标 ' + done + '</span>' : "") + '</button>';
    }).join("");
    var tabs = '<button type="button" class="qm-tab' + (tab === "" ? " on" : "") + '" data-qm-tab="">全部已标记<span class="n">' + total + '</span></button>' +
      QM_ORDER.map(function (m) { return '<button type="button" class="qm-tab ' + QM_MARKS[m].cls + (tab === m ? " on" : "") + '" data-qm-tab="' + m + '">' + esc(qmLabel(m)) + '<span class="n">' + byMark[m] + '</span></button>'; }).join("");
    var table;
    if (!total) {
      table = stateBox({kind:"empty",title:"还没有任何质量标记",text:"点卡片或详情里的下拉框（抽屉里也有一组按钮）给档案打标记；也可以先用上面的「快速建议」，或到「重复与重叠」面板从近重复组直接标疑似重复。"});
    } else if (!rows.length) {
      table = stateBox({kind:"empty",title:"这个标记下暂无条目",text:"换一个页签看看，或者点下面的按钮把主列表按该标记筛选；还没有标「疑似重复」的话，可以去「重复与重叠」面板从近重复组一键标记。"});
    } else {
      table = '<div class="qm-table-wrap"><table class="qm-table"><thead><tr><th>条目</th><th>类型</th><th>品牌</th><th>年份</th><th>质量标记</th><th>标记时间</th><th>操作</th></tr></thead><tbody>' +
        rows.map(function (r) {
          var info = qmDescribe(r.target), rec = QM[r.target];
          var nm = info.valid && info.openId ? '<button type="button" class="analysis-link qm-open-link" data-qm-open="' + esc(info.openId) + '">' + esc(info.name) + '</button>' : esc(info.name);
          return '<tr><td class="qm-name"><b>' + nm + '</b><small>' + esc(r.target) + '</small></td><td>' + esc(info.kind) + '</td><td>' + esc(info.brand || "—") + '</td><td>' + esc(info.year || "—") + '</td><td>' + qmSelectHtml(r.target, "qm-select-sm") + '</td><td class="qm-when">' + esc(rec && rec.at ? qmTime(rec.at) : "—") + '</td><td class="qm-ops"><button type="button" class="ghost small" data-qm-clear="' + esc(r.target) + '">清除</button></td></tr>';
        }).join("") + '</tbody></table></div>';
    }
    var gotoBtn = tab ? '<button type="button" class="primary-action small" data-qm-goto="' + tab + '">在主列表筛选「' + esc(qmLabel(tab)) + '」</button>' : (total ? '<button type="button" class="ghost small" data-qm-goto="pending">在主列表筛选「待核查」</button>' : "");
    var overlapBtn = '<button type="button" class="ghost small qm-overlap-link" data-qm-goto-overlap="1" title="打开重复 / 重叠分析，可在近重复组里直接标疑似重复">查看重复与重叠</button>';
    qp.innerHTML = '<div class="panel-head qm-head"><div><span class="panel-kicker">QUALITY CONTROL</span><h3>档案质量标记 <span class="d-note">· 只存本机浏览器，不改动原始数据</span></h3></div>' +
      '<div class="qm-tools"><button type="button" class="ghost small" id="qm-export-json">导出 JSON</button><button type="button" class="ghost small" id="qm-export-csv">导出 CSV</button><button type="button" class="ghost small" id="qm-import" title="从导出的 catalog_quality_marks_*.json 恢复或合并标记">导入 JSON</button><input type="file" id="qm-import-file" accept=".json,application/json" hidden><button type="button" class="ghost small qm-danger" id="qm-clear-all"' + (total ? "" : " disabled") + '>清除全部标记</button></div></div>' +
      '<div class="stat-cards qm-cards">' +
        '<div class="stat-card"><span>已标记</span><strong>' + fmtNum(total) + '</strong><small>当前索引条目 ' + fmtNum(itemMarked) + ' · 文件标记 ' + fmtNum(fileMarks) + '</small></div>' +
        QM_ORDER.map(function (m) { return '<div class="stat-card qm-card ' + QM_MARKS[m].cls + '"><span>' + esc(qmLabel(m)) + '</span><strong>' + fmtNum(byMark[m]) + '</strong><small>' + esc(QM_MARKS[m].desc) + '</small></div>'; }).join("") +
        '<div class="stat-card"><span>未标记条目</span><strong>' + fmtNum(Math.max(0, ITEMS.length - itemMarked)) + '</strong><small>共 ' + fmtNum(ITEMS.length) + ' 个整包 + 子包条目</small></div>' +
      '</div>' +
      '<section class="qm-suggest"><h4>快速建议</h4><p>根据现有索引自动找出需要复核的档案；只标记「尚未标记」的条目，不会覆盖你做过的标记。</p><div class="qm-suggest-btns">' + sugHtml + '</div></section>' +
      '<div class="qm-tabs" role="tablist" aria-label="按质量标记查看">' + tabs + '</div>' +
      '<div class="qm-tab-actions">' + gotoBtn + overlapBtn + '</div>' +
      table +
      '<p class="stat-foot">标记保存在本机浏览器的 localStorage（键名 catalogQualityMarks），不会写入索引、不会修改素材库或任何原始文件；换浏览器或清除站点数据会丢失，建议用「导出 JSON / CSV」留档。共 ' + fmtNum(total) + ' 条标记，其中 ' + fmtNum(validMarks) + ' 条能对上当前索引，' + fmtNum(fileMarks) + ' 条是文件级标记。</p>';
    var cp = $("qm-clear-all"); if (cp) cp.disabled = !total;
  }

  /* ---------- 第 39 项：热门铃声榜（预生成 C.charts + 本机试听/收藏计数；只读，不改索引） ---------- */
  var CH_PLAYS_KEY = "catalogChartPlays";
  var CHART_UI = { tab: "all", brand: "", kind: "" };
  var CHART_ACTIVE = {};

  function chPlays() {
    try {
      var o = JSON.parse(localStorage.getItem(CH_PLAYS_KEY) || "{}");
      return (o && typeof o === "object" && !Array.isArray(o)) ? o : {};
    } catch (e) { return {}; }
  }
  function chPlayCount(id) { var p = chPlays()[id]; return p ? (+p.n || 0) : 0; }
  function chRecordPlay(id) {
    try {
      var all = chPlays(), rec = all[id] || { n: 0 };
      rec.n = (+rec.n || 0) + 1; rec.at = Date.now(); all[id] = rec;
      localStorage.setItem(CH_PLAYS_KEY, JSON.stringify(all));
    } catch (e) {}
  }
  function chVersionFile(v) {
    return { p: v.p, sp: v.sp || "", d: v.d || "", n: v.n || "", e: v.e || "", s: v.s || 0, k: v.k || "other" };
  }
  function chEntryFav(e) {
    var favs = getFavorites();
    if (!favs.length) return false;
    var keys = {};
    favs.forEach(function (x) { if (x && x.key) keys[x.key] = 1; });
    return (e.versions || []).some(function (v) { return !!keys[favKey(chVersionFile(v))]; });
  }
  function chActiveIndex(e) {
    var i = CHART_ACTIVE[e.id];
    if (typeof i === "number" && i >= 0 && i < (e.versions || []).length) return i;
    var p = (typeof e.primary_index === "number") ? e.primary_index : 0;
    return (p >= 0 && p < (e.versions || []).length) ? p : 0;
  }
  function chLocalBonus(e) {
    var n = chPlayCount(e.id);
    return Math.min(10, n) + (chEntryFav(e) ? 2 : 0);
  }
  function chScore(e) { return (e.heat || 0) + chLocalBonus(e); }
  function chEvidenceHtml(list) {
    if (!list || !list.length) return "";
    var parts = [];
    list.forEach(function (x) {
      if (!x) return;
      var t = esc(x.title || x.url || "");
      if (/^https?:\/\//i.test(x.url || "")) parts.push('<a href="' + esc(x.url) + '" target="_blank" rel="noopener noreferrer">' + t + '</a>');
      else parts.push('<span>' + t + '</span>');
    });
    return parts.length ? '<div class="ch-evidence">依据：' + parts.join(" · ") + '</div>' : "";
  }
  function chRowHtml(e, rank, tab) {
    var vers = e.versions || [];
    if (!vers.length) return "";
    var ai = chActiveIndex(e), pv = vers[ai] || vers[0];
    var pkg = PKG[pv.p] || null;
    var plays = chPlayCount(e.id), fav = chEntryFav(e), score = chScore(e), bonus = chLocalBonus(e);
    var sub = e.sub ? '<span class="ch-sub">' + esc(e.sub) + '</span>' : "";
    var tags = (e.tags || []).map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join("");
    var metaBits = [e.brand_label || e.brand || "未分类", e.family || "", e.year ? String(e.year) : ""].filter(Boolean);
    var cover = pkg ? coverBlockHtml(pkg, "ch-cover")
      : '<div class="ch-cover cover-missing"><span class="card-cover-fb">' + esc(e.family || e.brand || "系统铃声档案馆") + '</span></div>';
    var activeVer = vers.length > 1 ? '<div class="ch-vers"><span class="ch-vers-label">收录版本</span>' + vers.map(function (v, i) {
      var title = (v.pkg_name || v.p || "") + " · " + (v.d ? v.d + "/" : "") + (v.n || "");
      return '<button type="button" class="ch-vchip' + (i === ai ? " on" : "") + '" data-ch-ver="' + i + '" title="' + esc(title) + '" aria-pressed="' + (i === ai ? "true" : "false") + '">' + esc(v.label || v.n || "") + '</button>';
    }).join("") + '</div>' : "";
    var localText = plays > 0 ? ("本机试听 " + plays + " 次") : (fav ? "本机已收藏" : "本机未试听");
    if (plays > 0 && fav) localText += " · 已收藏";
    var breakText = "编辑 " + fmtNum(e.editor || 0) + " · " + (e.coverage ? ("覆盖 " + e.coverage + " 包") : "未统计覆盖") + (bonus ? (" · 本机 +" + bonus) : "");
    return '<article class="ch-row' + (rank <= 3 ? " is-top" : "") + '" data-ch-entry="' + esc(e.id) + '">' +
      '<div class="ch-rank' + (rank <= 3 ? " r" + rank : "") + '" title="' + (tab === "mine" ? "本机常听排行" : "热度排行") + '">' + String(rank).padStart(2, "0") + '</div>' +
      cover +
      '<div class="ch-main">' +
        '<div class="ch-title"><b>' + esc(e.name || "") + '</b>' + sub + '</div>' +
        '<div class="ch-meta">' + esc(metaBits.join(" · ")) + (e.kind_label ? ' · ' + esc(e.kind_label) : '') + '</div>' +
        (tags ? '<div class="ch-tags">' + tags + '</div>' : '') +
        (e.status ? '<div class="ch-status">' + esc(e.status) + '</div>' : '') +
        activeVer +
        (e.note ? '<div class="ch-note">' + esc(e.note) + '</div>' : '') +
        chEvidenceHtml(e.evidence) +
      '</div>' +
      '<div class="ch-side">' +
        '<div class="ch-heat" title="热度 = 编辑热度×75% + 合集覆盖×25% + 本机试听/收藏加成（最多 +12）"><b>' + fmtNum(score) + '</b><span>热度</span></div>' +
        '<div class="ch-break">' + esc(breakText) + '</div>' +
        '<div class="ch-local' + (plays > 0 || fav ? " has" : "") + '">' + esc(localText) + '</div>' +
        '<div class="ch-actions">' +
          '<button type="button" class="primary-action small" data-ch-play="1" title="试听所选版本，并计入本机热度">▶ 试听</button>' +
          '<button type="button" class="ghost small" data-ch-open="' + esc(pv.sp || pv.p) + '" title="打开所属包详情">所属包</button>' +
        '</div>' +
      '</div>' +
    '</article>';
  }
  function renderCharts() {
    var panel = $("charts-panel"); if (!panel) return;
    var CH = (C.charts && typeof C.charts === "object") ? C.charts : null;
    var all = (CH && Array.isArray(CH.entries)) ? CH.entries : [];
    if (!all.length) {
      panel.innerHTML = '<div class="panel-head"><div><span class="panel-kicker">RINGTONE CHARTS</span><h3>热门铃声榜</h3></div></div>' +
        stateBox({ kind: "empty", title: "还没有榜单数据", text: "请先运行 python tools/build_charts.py 生成 index/charts.json，再运行 python tools/build_catalog.py 重建目录页。" });
      return;
    }
    var plays = chPlays();
    var mineIds = {}, brands = [], kinds = [];
    all.forEach(function (e) {
      if (chPlayCount(e.id) > 0 || chEntryFav(e)) mineIds[e.id] = 1;
      var bl = e.brand_label || e.brand || "未分类";
      if (brands.indexOf(bl) < 0) brands.push(bl);
      if (kinds.indexOf(e.kind) < 0) kinds.push(e.kind);
    });
    if (CHART_UI.brand && brands.indexOf(CHART_UI.brand) < 0) CHART_UI.brand = "";
    if (CHART_UI.kind && kinds.indexOf(CHART_UI.kind) < 0) CHART_UI.kind = "";
    var tab = CHART_UI.tab || "all";
    var list = all.filter(function (e) {
      if (tab === "brand" && CHART_UI.brand && (e.brand_label || e.brand) !== CHART_UI.brand) return false;
      if (tab === "kind" && CHART_UI.kind && e.kind !== CHART_UI.kind) return false;
      if (tab === "mine" && !mineIds[e.id]) return false;
      return true;
    });
    list = list.slice().sort(function (a, b) {
      if (tab === "mine") {
        var pa = +((plays[a.id] || {}).n || 0), pb = +((plays[b.id] || {}).n || 0);
        if (pa !== pb) return pb - pa;
        var fa = chEntryFav(a) ? 1 : 0, fb = chEntryFav(b) ? 1 : 0;
        if (fa !== fb) return fb - fa;
      }
      var d = chScore(b) - chScore(a);
      if (d) return d;
      if ((b.editor || 0) !== (a.editor || 0)) return (b.editor || 0) - (a.editor || 0);
      return String(a.name).localeCompare(String(b.name), "zh-CN");
    });
    var totalVers = 0, totalPlays = 0;
    all.forEach(function (e) { totalVers += (e.versions || []).length; totalPlays += +((plays[e.id] || {}).n || 0); });
    var myCount = Object.keys(mineIds).length;
    var tabsHtml = '<div class="qm-tabs ch-tabs" role="tablist" aria-label="榜单分类">' +
      [["all", "总榜", all.length], ["brand", "品牌榜", brands.length], ["kind", "类型榜", kinds.length], ["mine", "我的常听", myCount]].map(function (t) {
        return '<button type="button" class="qm-tab' + (tab === t[0] ? " on" : "") + '" data-ch-tab="' + t[0] + '" role="tab" aria-selected="' + (tab === t[0] ? "true" : "false") + '">' + t[1] + '<span class="n">' + t[2] + '</span></button>';
      }).join("") + '</div>';
    var filters = "";
    if (tab === "brand") {
      filters = '<div class="ch-filters"><span class="ch-filter-label">品牌</span>' + [""].concat(brands).map(function (b) {
        return '<button type="button" class="chip' + (CHART_UI.brand === b ? " on" : "") + '" data-ch-brand="' + esc(b) + '">' + esc(b || "全部品牌") + '</button>';
      }).join("") + '</div>';
    } else if (tab === "kind") {
      filters = '<div class="ch-filters"><span class="ch-filter-label">类型</span>' + [""].concat(kinds).map(function (k) {
        var lab = k ? (((all.filter(function (e) { return e.kind === k; })[0]) || {}).kind_label || k) : "全部类型";
        return '<button type="button" class="chip' + (CHART_UI.kind === k ? " on" : "") + '" data-ch-kind="' + esc(k) + '">' + esc(lab) + '</button>';
      }).join("") + '</div>';
    }
    var body = list.length ? '<div class="ch-list">' + list.map(function (e, i) { return chRowHtml(e, i + 1, tab); }).join("") + '</div>'
      : stateBox({
          kind: "empty",
          title: tab === "mine" ? "本机还没有试听记录" : "没有匹配的条目",
          text: tab === "mine" ? "在总榜里点「试听」或收藏任意铃声后，这里会按你的本机试听次数排出「我的常听」。" : "换一个品牌或类型试试。",
          actions: tab === "mine" ? '<button type="button" class="primary-action small" data-ch-tab="all">去总榜看看</button>' : ""
        });
    var srcLinks = (CH.sources || []).map(function (s) {
      if (!s) return "";
      var t = esc(s.title || s.url || "");
      return /^https?:\/\//i.test(s.url || "") ? '<a href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer">' + t + '</a>' : t;
    }).filter(Boolean);
    var head = '<div class="panel-head ch-head"><div><span class="panel-kicker">RINGTONE CHARTS</span><h3>热门铃声榜 <span class="d-note">· 编辑策展 + 合集覆盖 + 本机常听</span></h3></div><span class="d-note">按公开资料核对品牌与系统版本；点版本可切换试听</span></div>';
    var intro = '<div class="ch-intro"><b>热度怎么算：</b>编辑热度 × 75% + 合集覆盖 × 25%，再叠加本机试听（最多 +10）与收藏（+2）。<b>编辑热度</b>依据公开资料与抖音热度线索人工设定（0–100）；<b>合集覆盖</b>是本库中收录该铃声的整包数（按品牌 + 文件名自动统计，40 包封顶）。这是本地参考榜，<b>不是全网播放量</b>。当前 ' + fmtNum(all.length) + ' 首 / ' + fmtNum(totalVers) + ' 个版本；本机累计试听 ' + fmtNum(totalPlays) + ' 次。</div>';
    var sourcesHtml = srcLinks.length ? '<details class="ch-sources"><summary>参考来源（' + srcLinks.length + ' 条，点击展开）</summary><div>' + srcLinks.join(" · ") + '</div><div>说明：' + esc(CH.note || "") + ' 榜单数据由 tools/build_charts.py 从 tools/charts_seed.json 生成（' + esc(CH.generated_at || "") + '）；收藏/试听计数只存在本机 localStorage（键 ' + CH_PLAYS_KEY + '）。</div></details>' : '';
    panel.innerHTML = head + intro + tabsHtml + filters + body + sourcesHtml;
  }
  function bindChartsPanel() {
    var panel = $("charts-panel"); if (!panel) return;
    panel.addEventListener("click", function (e) {
      var t = e.target; if (!t || !t.closest) return;
      var tabBtn = t.closest("[data-ch-tab]");
      if (tabBtn) { CHART_UI.tab = tabBtn.getAttribute("data-ch-tab") || "all"; CHART_UI.brand = ""; CHART_UI.kind = ""; renderCharts(); return; }
      var brBtn = t.closest("[data-ch-brand]");
      if (brBtn) { CHART_UI.brand = brBtn.getAttribute("data-ch-brand") || ""; renderCharts(); return; }
      var kdBtn = t.closest("[data-ch-kind]");
      if (kdBtn) { CHART_UI.kind = kdBtn.getAttribute("data-ch-kind") || ""; renderCharts(); return; }
      var rowEl = t.closest("[data-ch-entry]"); if (!rowEl) return;
      var eid = rowEl.getAttribute("data-ch-entry");
      var all = (C.charts && Array.isArray(C.charts.entries)) ? C.charts.entries : [], entry = null;
      for (var i = 0; i < all.length; i++) if (all[i].id === eid) { entry = all[i]; break; }
      if (!entry) return;
      var verBtn = t.closest("[data-ch-ver]");
      if (verBtn) {
        var vi = parseInt(verBtn.getAttribute("data-ch-ver"), 10);
        if (!isNaN(vi) && vi >= 0 && vi < (entry.versions || []).length) { CHART_ACTIVE[eid] = vi; renderCharts(); }
        return;
      }
      var openBtn = t.closest("[data-ch-open]");
      if (openBtn) { var oid = openBtn.getAttribute("data-ch-open"); if (oid) openDrawer(oid); return; }
      if (t.closest("[data-ch-play]")) {
        var v = (entry.versions || [])[chActiveIndex(entry)];
        if (!v) return;
        playFile(chVersionFile(v));
        chRecordPlay(eid);
        renderCharts();
        return;
      }
    });
  }

  /* ---------- 第 25 步：新包入库向导（纯前端读 zip 中央目录；只读本地 zip，绝不覆盖已有包、绝不改动原始合集） ---------- */
  var INTAKE_AUDIO_EXT = { ogg: 1, wav: 1, mp3: 1, opus: 1, mid: 1, midi: 1, m4a: 1, aac: 1, flac: 1, amr: 1, oga: 1, wma: 1, aif: 1, aiff: 1, mka: 1, imy: 1, "3gp": 1, m4r: 1, mmf: 1, qcp: 1, ape: 1, pmd: 1, mxmf: 1 };
  var INTAKE_JUNK = { "__macosx": 1, ".ds_store": 1, "thumbs.db": 1, "desktop.ini": 1 };
  var INTAKE_STORE_KEY = "catalogIntakeHistory";
  var INTAKE_MAX_HISTORY = 60;
  var INTAKE_HASH_LIMIT = 600 * 1024 * 1024;
  var INTAKE_SIG_EOCD = 0x06054b50, INTAKE_SIG_CENTRAL = 0x02014b50, INTAKE_SIG_ZIP64_EOCD = 0x06064b50, INTAKE_SIG_ZIP64_LOC = 0x07064b50;
  var INTAKE_STATE_META = {
    ready: { label: "可入库", cls: "st-ready", ico: "✓" },
    warn: { label: "有相似提醒", cls: "st-warn", ico: "△" },
    blocked: { label: "需处理", cls: "st-blocked", ico: "⚠" },
    skipped: { label: "已跳过", cls: "st-skipped", ico: "—" },
    error: { label: "解析失败", cls: "st-error", ico: "✕" },
    parsing: { label: "解析中", cls: "st-parsing", ico: "…" }
  };
  // 品牌关键词规则（按优先级从具体到宽泛；命中结果只是「自动识别建议」，可在界面上手动修改）
  var INTAKE_BRAND_RULES = [
    ["OPPO＆真我", /\b(oppo|realme|color\s?os|color\s?rom)\b|真我/i],
    ["一加", /\b(oneplus|oxygenos|hydrogenos)\b|一加|氢os|氧os/i],
    ["vivo", /\b(vivo|iqoo|funtouch|originos)\b/i],
    ["小米", /\b(xiaomi|redmi|miui|hyperos|poco)\b|小米|红米|澎湃/i],
    ["华为", /\b(huawei|emui|harmonyos|ascend)\b|华为|鸿蒙/i],
    ["荣耀", /\b(honor|magicos|magic\s?ui)\b|荣耀/i],
    ["三星", /\b(samsung|galaxy|one\s?ui)\b|三星/i],
    ["苹果", /\b(iphone|ipad|ipod|ios|ipados|macos|watchos|tvos|visionos|apple)\b|苹果/i],
    ["魅族", /\b(meizu|flyme)\b|魅族/i],
    ["诺基亚", /\b(nokia|ovi)\b|诺基亚/i],
    ["微软", /\b(microsoft|lumia|surface\s?duo|windows\s?phone|windows\s?mobile|pocket\s?pc|smartphone\s?2002)\b|微软/i],
    ["摩托罗拉", /\b(motorola|moto)\b|摩托罗拉/i],
    ["索尼", /\b(sony|xperia|walkman)\b|索尼/i],
    ["谷歌", /\b(google|pixel|nexus|android|aosp)\b|谷歌/i],
    ["LG", /\blg\b|乐金/i],
    ["传音", /\b(tecno|infinix|itel)\b|传音/i],
    ["努比亚", /\b(nubia|redmagic)\b|努比亚|红魔/i],
    ["中兴", /\bzte\b|中兴/i],
    ["酷派", /\b(coolpad)\b|酷派/i],
    ["联想", /\b(lenovo|zuk)\b|联想/i],
    ["华硕＆ROG", /\b(asus|zenfone|rog)\b|华硕/i],
    ["黑莓", /\b(blackberry|bb10)\b|黑莓/i],
    ["金立", /\b(gionee)\b|金立/i],
    ["360", /\b360\s?os\b|\b360\b|360手机/i],
    ["HTC", /\bhtc\b/i],
    ["泛泰", /\b(pantech)\b|泛泰/i],
    ["TCL＆阿尔卡特", /\b(tcl|alcatel)\b|阿尔卡特/i],
    ["黑鲨", /\b(black\s?shark)\b|黑鲨/i],
    ["雷蛇", /\b(razer)\b|雷蛇/i],
    ["坚果（锤子）", /\b(smartisan)\b|锤子|坚果/i],
    ["蔚来", /\bnio\b|蔚来/i],
    ["京瓷", /\b(kyocera)\b|京瓷/i],
    ["富士通", /\b(fujitsu)\b|富士通/i],
    ["夏普", /\b(sharp)\b|夏普/i],
    ["海信", /\b(hisense)\b|海信/i],
    ["海尔", /\b(haier)\b|海尔/i],
    ["飞利浦", /\b(philips)\b|飞利浦/i],
    ["松下", /\b(panasonic)\b|松下/i],
    ["惠普", /\bhp\b|惠普/i],
    ["亚马逊", /\b(amazon|kindle)\b|亚马逊/i],
    ["美图", /\b(meitu)\b|美图/i],
    ["朵唯", /\b(doov)\b|朵唯/i],
    ["步步高教育", /\b(bbk|imoo)\b|小天才|步步高/i],
    ["乐视", /\b(leeco|letv)\b|乐视/i],
    ["中国移动", /\bcmcc\b|中国移动/i],
    ["中国电信", /\b(surfing|ctcc)\b|中国电信|天翼/i],
    ["沃达丰", /\b(vodafone)\b|沃达丰/i],
    ["Nothing", /\bnothing\b/i],
    ["Palm", /\bpalm\b/i],
    ["柔宇", /\b(royole)\b|柔宇/i],
    ["格力", /\b(gree)\b|格力/i],
    ["康佳", /\b(konka)\b|康佳/i],
    ["天语", /\b(ktouch)\b|天语/i],
    ["长虹", /\b(changhong)\b|长虹/i],
    ["国美", /\bgome\b|国美/i],
    ["HMD", /\bhmd\b/i]
  ];
  var INTAKE_YEAR_RE = /(?<![0-9A-Za-z])(19[89]\d|20[0-2]\d)(?![0-9A-Za-z])/g;
  var INTAKE_YEAR_RANGE_RE = /(?<![0-9A-Za-z])(19[89]\d|20[0-2]\d)\s*(?:年)?\s*[—–\-~至到]\s*(19[89]\d|20[0-2]\d)/;
  var INTAKE_OS_ALIASES = {
    "Android": ["Android"], "iOS": ["iOS", "iPhone OS", "iPhoneOS"], "iPadOS": ["iPadOS"], "watchOS": ["watchOS"], "tvOS": ["tvOS"], "visionOS": ["visionOS"], "macOS": ["macOS", "Mac OS", "OS X"],
    "Windows Phone": ["Windows Phone"], "Windows Mobile": ["Windows Mobile", "Pocket PC", "Windows CE"], "Windows": ["Windows"], "Symbian": ["Symbian", "Series 60", "Series 40", "塞班"], "Bada": ["Bada OS", "Bada"],
    "Tizen": ["Tizen"], "webOS": ["webOS", "HP webOS"], "Palm OS": ["Palm OS", "PalmOS", "Garnet OS"], "BlackBerry": ["BlackBerry OS", "BlackBerry"], "Firefox OS": ["Firefox OS", "FirefoxOS"], "Sailfish OS": ["Sailfish OS", "Sailfish"],
    "Ubuntu": ["Ubuntu Touch", "Ubuntu"], "MeeGo": ["MeeGo", "Maemo"], "MIUI": ["MIUI"], "HyperOS": ["HyperOS", "澎湃OS", "澎湃"], "ColorOS": ["ColorOS", "Color OS"], "OxygenOS": ["OxygenOS"], "HydrogenOS": ["HydrogenOS", "氢OS"],
    "Realme UI": ["Realme UI", "realme UI"], "Flyme": ["Flyme"], "EMUI": ["EMUI"], "Magic UI": ["Magic UI", "MagicUI"], "MagicOS": ["MagicOS"], "HarmonyOS": ["HarmonyOS", "鸿蒙"], "OpenHarmony": ["OpenHarmony"],
    "One UI": ["One UI", "OneUI"], "Funtouch OS": ["Funtouch OS", "Funtouch", "FuntouchOS"], "OriginOS": ["OriginOS"], "HiOS": ["HiOS"], "XOS": ["XOS"], "ZUI": ["ZUI"], "VIBE UI": ["VIBE UI", "VIBEUI"],
    "360OS": ["360OS", "360 OS"], "CoolUI": ["CoolUI", "Cool UI"], "EUI": ["EUI"], "JoyUI": ["JoyUI", "Joy UI"], "Nubia UI": ["Nubia UI", "努比亚UI"], "RedMagic OS": ["RedMagic OS", "Redmagic OS", "RedMagicOS"],
    "MyOS": ["MyOS"], "Smartisan OS": ["Smartisan OS", "Smartisan"], "Amigo OS": ["Amigo OS", "Amigo", "amigoOS"], "Freeme OS": ["Freeme OS"], "YunOS": ["YunOS", "阿里云OS", "AliOS", "云OS"], "WaterOS": ["WaterOS"],
    "HALO UI": ["HALO UI"], "dido OS": ["dido OS"], "Nothing OS": ["Nothing OS"], "iQOO UI": ["iQOO UI"], "MEIOS": ["MEIOS"], "MYUI": ["MYUI"], "MiFavor UI": ["MiFavor UI", "MiFavor", "MiFavorUI"], "OPhone OS": ["OPhone OS", "OPhone"],
    "Wear OS": ["Wear OS", "WearOS"], "CyanogenMod": ["CyanogenMod"], "LineageOS": ["LineageOS"], "Sense": ["HTC Sense"]
  };
  var INTAKE_OS_PAIRS = (function () {
    var pairs = [];
    Object.keys(INTAKE_OS_ALIASES).forEach(function (fam) {
      INTAKE_OS_ALIASES[fam].forEach(function (al) { pairs.push([fam, al]); });
    });
    pairs.sort(function (a, b) { return b[1].length - a[1].length; });
    return pairs.map(function (p) {
      var escAl = p[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      return { family: p[0], alias: p[1], rx: new RegExp("(?<![A-Za-z0-9])" + escAl + "(?![A-Za-z0-9])", "i") };
    });
  })();
  var INTAKE_BATCH = "";
  var INTAKE_RENDER_DEFERRED = false;
  var INTAKE_BRANDS_SORTED = null;
  function intakeBrandsSorted() {
    if (!INTAKE_BRANDS_SORTED) INTAKE_BRANDS_SORTED = (C.brands || []).filter(function (b) { return b && b.charAt(0) !== "▲"; }).slice().sort(function (a, b) { return b.length - a.length; });
    return INTAKE_BRANDS_SORTED;
  }
  function intakeFmtDateNum(n) { var s = String(n); return s.slice(0, 4) + "-" + s.slice(4, 6) + "-" + s.slice(6, 8); }
  function intakeFmtMtime(ms) {
    if (!ms) return "";
    var d = new Date(ms), p = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }
  function intakeCleanName(s) {
    return String(s || "").replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").replace(/^[ .]+|[ .]+$/g, "");
  }
  function intakeSafePart(s) {
    var v = intakeCleanName(s);
    if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(v)) v += "_";
    return v;
  }
  function intakeNameKey(s) { return String(s || "").toLowerCase().replace(/[\s_\-—–·.,，。:：;；'"!?！？()（）\[\]【】{}<>《》+＋&＆@#]/g, ""); }
  function intakeDice(a, b) {
    if (!a || !b) return 0;
    if (a === b) return 1;
    if (a.length < 2 || b.length < 2) return 0;
    var map = Object.create(null), i, g;
    for (i = 0; i < a.length - 1; i++) { g = a.substr(i, 2); map[g] = (map[g] || 0) + 1; }
    var inter = 0;
    for (i = 0; i < b.length - 1; i++) { g = b.substr(i, 2); if (map[g]) { map[g]--; inter++; } }
    return 2 * inter / (a.length - 1 + b.length - 1);
  }
  function intakeSuggestBrand(stem) {
    var low = String(stem || "").toLowerCase(), i;
    for (i = 0; i < INTAKE_BRAND_RULES.length; i++) {
      var m = low.match(INTAKE_BRAND_RULES[i][1]);
      if (m) return { brand: INTAKE_BRAND_RULES[i][0], why: "命中关键词「" + m[0] + "」", conf: "高" };
    }
    var sorted = intakeBrandsSorted();
    for (i = 0; i < sorted.length; i++) {
      if (low.indexOf(sorted[i].toLowerCase()) === 0) return { brand: sorted[i], why: "包名以品牌名开头", conf: "高" };
    }
    for (i = 0; i < sorted.length; i++) {
      var b = sorted[i];
      if (b.length >= 4 && low.indexOf(b.toLowerCase()) >= 0) return { brand: b, why: "包名包含品牌名", conf: "中" };
    }
    return { brand: "", why: "", conf: "" };
  }
  function intakeParseMeta(text) {
    var out = { year: null, yearRange: null, yearBasis: "", osFamily: "", osVersion: "" };
    var rm = INTAKE_YEAR_RANGE_RE.exec(text);
    if (rm) {
      var a = parseInt(rm[1], 10), b = parseInt(rm[2], 10);
      if (a <= b) { out.yearRange = [a, b]; out.year = a; out.yearBasis = "文件名年份区间 " + a + "–" + b; }
    }
    if (out.year === null) {
      var ym = text.match(INTAKE_YEAR_RE);
      if (ym && ym.length) { out.year = parseInt(ym[0], 10); out.yearBasis = "文件名显式年份"; }
    }
    for (var i = 0; i < INTAKE_OS_PAIRS.length; i++) {
      var p = INTAKE_OS_PAIRS[i], m = p.rx.exec(text);
      if (!m) continue;
      out.osFamily = p.family;
      var tail = text.slice(m.index + m[0].length, m.index + m[0].length + 12);
      var vm = /^\s*[vV]?(?:ersion\s*)?(\d+(?:\.\d+)*)/.exec(tail);
      if (vm) out.osVersion = vm[1];
      break;
    }
    if (out.year === null && out.osFamily) out.yearBasis = "仅识别到系统 " + out.osFamily + (out.osVersion ? " " + out.osVersion : "") + "（年份待入库后补强）";
    if (out.year === null && !out.osFamily) out.yearBasis = "未识别（入库后由年份补强流程处理）";
    return out;
  }
  function intakeBatch() {
    if (!INTAKE_BATCH) { var s = statStamp(); INTAKE_BATCH = "incoming_" + s.slice(0, 8) + "-" + s.slice(9); }
    return INTAKE_BATCH;
  }
  function intakeLoadSettings() {
    try {
      var raw = JSON.parse(localStorage.getItem("catalogIntakeSettings") || "{}");
      if (raw && typeof raw === "object") {
        if (typeof raw.staging === "string" && raw.staging.trim()) S.intakeStaging = raw.staging;
        if (typeof raw.netdisk === "string" && raw.netdisk.trim()) S.intakeNetdisk = raw.netdisk;
      }
    } catch (e) {}
  }
  function intakeTrySaveSettings() {
    try { localStorage.setItem("catalogIntakeSettings", JSON.stringify({ staging: S.intakeStaging, netdisk: S.intakeNetdisk })); } catch (e) {}
  }
  function intakeLoadHistory() {
    try {
      var h = JSON.parse(localStorage.getItem(INTAKE_STORE_KEY) || "[]");
      S.intakeHistory = Array.isArray(h) ? h.filter(function (x) { return x && typeof x === "object"; }).slice(0, INTAKE_MAX_HISTORY) : [];
    } catch (e) { S.intakeHistory = []; }
  }
  function intakeSaveHistory() { try { localStorage.setItem(INTAKE_STORE_KEY, JSON.stringify(S.intakeHistory.slice(0, INTAKE_MAX_HISTORY))); } catch (e) {} }
  function intakeAddHistory(rows, mode, batch) {
    var at = statLocalIso();
    rows.slice().reverse().forEach(function (r) {
      S.intakeHistory.unshift({ at: at, mode: mode, batch: batch || "", source_file: r.source_file, source_size: r.source_size, sha256: r.sha256 || "", brand: r.brand, package_name: r.package_name, canonical_path: r.canonical_path, netdisk_target: r.netdisk_target });
    });
    S.intakeHistory = S.intakeHistory.slice(0, INTAKE_MAX_HISTORY);
    intakeSaveHistory();
  }
  function intakeById(fid) {
    for (var i = 0; i < S.intakeItems.length; i++) if (String(S.intakeItems[i].fid) === String(fid)) return S.intakeItems[i];
    return null;
  }
  function intakeWinPath(s) { return String(s || "").trim().replace(/\//g, "\\").replace(/\\+$/g, ""); }
  function intakeStagingRoot() { return intakeWinPath(S.intakeStaging) || ".\\铃声待上传"; }
  function intakeNetdiskRoot() { return String(S.intakeNetdisk || "").trim().replace(/\\/g, "/").replace(/^\/+|\/+$/g, "") || "铃声音效合集"; }
  function intakeBrandDir(it) { return intakeSafePart(it.brand || ""); }
  function intakePkgName(it) { var n = intakeSafePart(String(it.pname || "").replace(/\.zip$/i, "")); return n; }
  function intakeZipName(it) { var n = intakePkgName(it); return n ? n + ".zip" : ""; }
  function intakeCanonical(it) { var b = intakeBrandDir(it), z = intakeZipName(it); return (b || "（未填品牌）") + "/" + (z || "（未填包名）.zip"); }
  function intakeNetdiskTarget(it) { return intakeNetdiskRoot() + "/" + (intakeBrandDir(it) || "（品牌）") + "/" + (intakeZipName(it) || "（包名）.zip"); }
  function intakeArchiveRoot() {
    var root = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.source_root) || (C.meta && C.meta.source_root);
    var path = intakeWinPath(root);
    return /^[A-Za-z]:$/.test(path) ? path + "\\" : path;
  }
  function intakeIndexDir() {
    return (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.index_dir) || "index";
  }
  function intakeArchiveTarget(it) {
    return (intakeWinPath(intakeArchiveRoot()) || "（素材库）") + "\\" + (intakeBrandDir(it) || "（品牌）") + "\\" + (intakeZipName(it) || "（包名）.zip");
  }

  /* ---- zip 中央目录解析（只读元数据，不解压；支持 ZIP64 / UTF-8 / GBK 文件名回退） ---- */
  function intakeDecodeZipName(bytes, utf8Flag) {
    if (utf8Flag) {
      try { return { name: new TextDecoder("utf-8").decode(bytes), fixed: false }; } catch (e) {}
    }
    if (!utf8Flag) {
      var hasHi = false;
      for (var i = 0; i < bytes.length; i++) if (bytes[i] >= 0x80) { hasHi = true; break; }
      if (hasHi) {
        try { return { name: new TextDecoder("utf-8", { fatal: true }).decode(bytes), fixed: true }; } catch (e) {}
        try { return { name: new TextDecoder("gbk").decode(bytes), fixed: true }; } catch (e) {}
      }
    }
    try { return { name: new TextDecoder("utf-8").decode(bytes), fixed: false }; } catch (e) { return { name: "", fixed: false }; }
  }
  async function intakeParseZip(file) {
    var size = file.size;
    if (size < 22) throw new Error("文件太小，不是有效的 zip");
    var tailLen = Math.min(size, 65557);
    var tail = new Uint8Array(await file.slice(size - tailLen).arrayBuffer());
    var tv = new DataView(tail.buffer);
    var eocd = -1;
    for (var i = tailLen - 22; i >= 0; i--) { if (tv.getUint32(i, true) === INTAKE_SIG_EOCD) { eocd = i; break; } }
    if (eocd < 0) throw new Error("未找到 zip 中央目录结束记录（可能不是 zip，或文件已损坏/被截断）");
    var entriesTotal = tv.getUint16(eocd + 10, true);
    var cdSize = tv.getUint32(eocd + 12, true), cdOffset = tv.getUint32(eocd + 16, true);
    if (entriesTotal === 0xFFFF || cdSize === 0xFFFFFFFF || cdOffset === 0xFFFFFFFF) {
      var loc = eocd - 20;
      if (loc < 0 || tv.getUint32(loc, true) !== INTAKE_SIG_ZIP64_LOC) throw new Error("ZIP64 定位记录缺失，无法解析");
      var z64off = Number(tv.getBigUint64(loc + 8, true));
      if (z64off + 56 > size) throw new Error("ZIP64 记录超出文件范围");
      var zv = new DataView(await file.slice(z64off, z64off + 56).arrayBuffer());
      if (zv.getUint32(0, true) !== INTAKE_SIG_ZIP64_EOCD) throw new Error("ZIP64 结束记录损坏");
      entriesTotal = Number(zv.getBigUint64(32, true));
      cdSize = Number(zv.getBigUint64(40, true));
      cdOffset = Number(zv.getBigUint64(48, true));
    }
    if (cdSize <= 0 || cdOffset < 0 || cdOffset + cdSize > size) throw new Error("中央目录超出文件范围，zip 可能被截断");
    if (cdSize > 256 * 1024 * 1024) throw new Error("中央目录过大（超过 256 MB），请改用命令行工具处理");
    var cd = new Uint8Array(await file.slice(cdOffset, cdOffset + cdSize).arrayBuffer());
    var v = new DataView(cd.buffer);
    var pos = 0, count = 0, files = 0, junk = 0, encrypted = 0, fixes = 0;
    var audioCount = 0, audioBytes = 0, formats = Object.create(null), fps = new Set(), nameSize = new Set();
    var unsafe = [], sample = [], dates = [], topMap = new Map();
    while (pos + 46 <= cd.length && count < entriesTotal) {
      if (v.getUint32(pos, true) !== INTAKE_SIG_CENTRAL) throw new Error("中央目录记录损坏（偏移 " + pos + "）");
      var flags = v.getUint16(pos + 8, true);
      var dosDate = v.getUint16(pos + 14, true);
      var crc = v.getUint32(pos + 16, true);
      var csize = v.getUint32(pos + 20, true), usize = v.getUint32(pos + 24, true);
      var nlen = v.getUint16(pos + 28, true), elen = v.getUint16(pos + 30, true), clen = v.getUint16(pos + 32, true);
      var lho = v.getUint32(pos + 42, true);
      var nameEnd = pos + 46 + nlen;
      if (nameEnd + elen + clen > cd.length) throw new Error("中央目录条目越界（偏移 " + pos + "）");
      if (usize === 0xFFFFFFFF || csize === 0xFFFFFFFF || lho === 0xFFFFFFFF) {
        var ep = nameEnd, eEnd = nameEnd + elen;
        while (ep + 4 <= eEnd) {
          var hid = v.getUint16(ep, true), hsz = v.getUint16(ep + 2, true), hp = ep + 4;
          if (hid === 0x0001) {
            if (usize === 0xFFFFFFFF && hp + 8 <= eEnd) { usize = Number(v.getBigUint64(hp, true)); hp += 8; }
            if (csize === 0xFFFFFFFF && hp + 8 <= eEnd) { csize = Number(v.getBigUint64(hp, true)); hp += 8; }
          }
          ep += 4 + hsz;
        }
      }
      var nameBytes = cd.subarray(pos + 46, nameEnd);
      pos = nameEnd + elen + clen; count++;
      var dec = intakeDecodeZipName(nameBytes, !!(flags & 0x800));
      var rawName = dec.name.replace(/\\/g, "/");
      if (rawName.charAt(0) === "/" || rawName.indexOf("../") === 0 || rawName.split("/").indexOf("..") >= 0) { unsafe.push(rawName); continue; }
      if (!rawName || rawName.charAt(rawName.length - 1) === "/") continue;
      if (dec.fixed) fixes++;
      var segs = rawName.split("/"), base = segs[segs.length - 1], low = rawName.toLowerCase();
      if (low.indexOf("__macosx/") === 0 || low.indexOf("/__macosx/") >= 0 || INTAKE_JUNK[base.toLowerCase()]) { junk++; continue; }
      if (flags & 1) encrypted++;
      files++;
      var dot = base.lastIndexOf("."), ext = dot > 0 ? base.slice(dot + 1).toLowerCase() : "";
      var top = segs.length > 1 ? segs[0] : "(root)";
      var td = topMap.get(top);
      if (!td) { td = { name: top, files: 0, audio: 0 }; topMap.set(top, td); }
      td.files++;
      if (INTAKE_AUDIO_EXT[ext]) {
        audioCount++; audioBytes += usize; td.audio++;
        formats[ext] = (formats[ext] || 0) + 1;
        fps.add(crc + ":" + usize);
        nameSize.add(base.toLowerCase() + "|" + usize);
        if (sample.length < 6) sample.push(base);
      }
      var dy = ((dosDate >> 9) & 0x7f) + 1980, dm = (dosDate >> 5) & 0xf, dd = dosDate & 0x1f;
      if (dy >= 1995 && dy <= 2026 && dm >= 1 && dm <= 12 && dd >= 1 && dd <= 31) dates.push(dy * 10000 + dm * 100 + dd);
    }
    if (!count) throw new Error("zip 内没有任何条目（空压缩包）");
    dates.sort(function (a, b) { return a - b; });
    var topArr = [];
    topMap.forEach(function (t) { topArr.push(t); });
    topArr.sort(function (a, b) { return b.audio - a.audio || b.files - a.files || (a.name < b.name ? -1 : 1); });
    return {
      entries: count, files: files, junk: junk, encrypted: encrypted, fixes: fixes,
      audio: audioCount, audioUnique: fps.size, audioBytes: audioBytes, formats: formats,
      fps: fps, nameSize: nameSize, unsafe: unsafe, sample: sample,
      dates: { min: dates.length ? intakeFmtDateNum(dates[0]) : "", max: dates.length ? intakeFmtDateNum(dates[dates.length - 1]) : "" },
      topDirs: topArr.slice(0, 12), topDirsTotal: topArr.length
    };
  }

  /* ---- 入库条目生命周期 ---- */
  async function intakeHashFile(item) {
    try {
      if (item.size > INTAKE_HASH_LIMIT) { item.sha = "big"; return; }
      if (!(window.crypto && window.crypto.subtle && window.crypto.subtle.digest)) { item.sha = "na"; return; }
      var buf = await item.file.arrayBuffer();
      var dig = await window.crypto.subtle.digest("SHA-256", buf);
      var arr = new Uint8Array(dig), hex = "";
      for (var i = 0; i < arr.length; i++) hex += arr[i].toString(16).padStart(2, "0");
      item.sha = hex;
    } catch (e) { item.sha = "na"; }
  }
  function intakeSyncExact(it) {
    var nm = String(it.pname || "").trim();
    it.exactExist = nm ? C.packages.filter(function (p) { return String(p.name || "").trim().toLowerCase() === nm.toLowerCase(); }) : [];
  }
  function intakeCandidates(item) {
    if (!item.parsed) return [];
    var nm = String(item.pname || "").trim() || item.name.replace(/\.zip$/i, "");
    var nk = intakeNameKey(nm), pa = item.parsed.audio || 0, out = [];
    C.packages.forEach(function (p) {
      var pn = String(p.name || "").trim(), pk = intakeNameKey(pn);
      var exact = nk !== "" && pn.toLowerCase() === nm.toLowerCase();
      var sameSize = p.size_bytes === item.size;
      var sim = intakeDice(nk, pk);
      var nearAudio = pa > 0 && p.audio > 0 && Math.abs(p.audio - pa) <= Math.max(2, Math.round(p.audio * 0.12));
      if (exact || sameSize || sim >= 0.45 || (nearAudio && sim >= 0.2)) {
        out.push({ p: p, sim: sim, sameSize: sameSize, nearAudio: nearAudio, exact: exact, score: sim + (exact ? 1 : 0) + (sameSize ? 0.6 : 0) + (nearAudio ? 0.1 : 0) });
      }
    });
    out.sort(function (a, b) { return b.score - a.score || (a.p.id < b.p.id ? -1 : 1); });
    return out.slice(0, 4);
  }
  function intakeFilesOf(pid) {
    return new Promise(function (resolve) {
      if (FILE_BY_PKG[pid]) { resolve(FILE_BY_PKG[pid] || []); return; }
      FILE_QUIET++;
      filesFor(pid, function (rows) { FILE_QUIET = Math.max(0, FILE_QUIET - 1); resolve(rows || []); });
    });
  }
  function intakeCompareSets(newSet, oldSet) {
    var shared = 0;
    newSet.forEach(function (k) { if (oldSet.has(k)) shared++; });
    var ua = newSet.size, ub = oldSet.size, union = ua + ub - shared;
    return { shared: shared, jac: union ? shared / union : 0, contain: Math.min(ua, ub) ? shared / Math.min(ua, ub) : 0 };
  }
  async function intakeCheckItem(item) {
    if (!item.parsed) return;
    var token = ++item.checkToken;
    intakeSyncExact(item);
    var cands = intakeCandidates(item);
    item.matches = cands.map(function (c, idx) {
      var m = { order: idx, pid: c.p.id, name: c.p.name, brand: c.p.brand || "", path: c.p.path || "", audio: c.p.audio || 0, size: c.p.size_bytes || 0, sim: c.sim, sameSize: c.sameSize, nearAudio: c.nearAudio, exact: c.exact, jac: null, contain: null, shared: null, oldCount: 0, newCount: 0, checked: false, kind: "" };
      m.kind = m.exact ? "exact" : (m.sameSize ? "same-size" : "similar");
      return m;
    });
    intakeRecheckAll();
    intakeSafeRender();
    var newSet = item.parsed.nameSize;
    if (!newSet || !newSet.size || !item.matches.length) return;
    for (var i = 0; i < item.matches.length && i < 3; i++) {
      var mm = item.matches[i];
      if (!mm.audio) { mm.checked = true; continue; }
      var rows = await intakeFilesOf(mm.pid);
      if (token !== item.checkToken) return;
      var oldSet = new Set();
      (rows || []).forEach(function (r) { if (r && r.n) oldSet.add(String(r.n).toLowerCase() + "|" + (r.s || 0)); });
      mm.newCount = newSet.size; mm.oldCount = oldSet.size;
      if (oldSet.size) {
        var cmp = intakeCompareSets(newSet, oldSet);
        mm.jac = cmp.jac; mm.contain = cmp.contain; mm.shared = cmp.shared; mm.checked = true;
        if (cmp.jac >= 0.999 && oldSet.size === newSet.size) mm.kind = "identical";
        else if (cmp.jac >= 0.95) mm.kind = "near";
        else if (cmp.contain >= 0.98) mm.kind = "subset";
        else if (cmp.jac >= 0.5 || cmp.contain >= 0.8) mm.kind = "overlap";
      } else mm.checked = true;
      intakeRecheckAll();
      intakeSafeRender();
    }
  }
  function intakeRecheckAll() {
    var items = S.intakeItems;
    items.forEach(function (it) {
      it.conflicts = []; it.warnMatch = null; it.sameNameOther = [];
      if (!it.parsed || it.error) return;
      intakeSyncExact(it);
      var nm = String(it.pname || "").trim(), key = nm.toLowerCase();
      var bd = intakeBrandDir(it).toLowerCase();
      if (!nm) return;
      /* 冲突口径与 tools/import_package.py 对齐：只有素材库内「<品牌>\<包名>.zip」这个目标文件已存在才算阻断；
         同名但品牌目录不同（现有目录本就有 8 组同名包）只做提示，不阻断。 */
      (it.exactExist || []).forEach(function (p) {
        var pb = intakeSafePart(p.brand || "").toLowerCase();
        if (bd && pb === bd) it.conflicts.push({ type: "target", pid: p.id, name: p.name, brand: p.brand || "", path: p.path || "", reason: "入库目标已存在（同品牌同名）" });
        else it.sameNameOther.push({ pid: p.id, name: p.name, brand: p.brand || "", path: p.path || "" });
      });
      if (!bd) return;
      items.forEach(function (other) {
        if (other === it || !other.parsed || other.skip) return;
        if (String(other.pname || "").trim().toLowerCase() === key && intakeBrandDir(other).toLowerCase() === bd) it.conflicts.push({ type: "batch", name: other.name, reason: "与本批另一个文件同品牌同名（入库目标相同）" });
      });
      (it.matches || []).forEach(function (m) {
        if (m.kind === "exact") return;
        /* 与冲突框重复的同品牌同名目标不再算作「疑似重复」提醒，避免一个包同时出现两种结论 */
        if (String(m.name || "").trim().toLowerCase() === key && intakeSafePart(m.brand || "").toLowerCase() === bd && it.conflicts.length) return;
        if (m.kind === "identical" || m.kind === "near" || m.kind === "subset" || m.kind === "overlap" || m.kind === "same-size") { if (!it.warnMatch) it.warnMatch = m; }
      });
    });
  }
  function intakeStateOf(it) {
    if (it.error) return "error";
    if (!it.parsed) return "parsing";
    if (it.skip) return "skipped";
    if (!String(it.brand || "").trim() || !String(it.pname || "").trim()) return "blocked";
    /* 与 import_package.validate_zip 同口径的硬性拒绝项：不安全路径 / 加密条目 / 没有音频 —— 无论品牌有没有填都要拦下 */
    if (it.parsed.unsafe && it.parsed.unsafe.length) return "blocked";
    if (it.parsed.encrypted) return "blocked";
    if (!it.parsed.audio) return "blocked";
    if (it.conflicts && it.conflicts.length) return "blocked";
    if (it.warnMatch) return "warn";
    return "ready";
  }
  function intakeAltName(item) {
    var base = intakeSafePart(String(item.pname || "").replace(/\.zip$/i, "")) || "未命名包";
    function taken(n) {
      var k = n.toLowerCase(), bd = intakeBrandDir(item).toLowerCase();
      if (bd && C.packages.some(function (p) { return String(p.name || "").trim().toLowerCase() === k && intakeSafePart(p.brand || "").toLowerCase() === bd; })) return true;
      return S.intakeItems.some(function (o) { return o !== item && o.parsed && !o.skip && String(o.pname || "").trim().toLowerCase() === k && intakeBrandDir(o).toLowerCase() === bd; });
    }
    if (!taken(base)) return base;
    for (var i = 2; i < 500; i++) { var c = base + " (" + i + ")"; if (!taken(c)) return c; }
    return base + " (" + Date.now() + ")";
  }
  function intakeExcludeReason(it) {
    var st = intakeStateOf(it);
    if (st === "error") return "解析失败：" + it.error;
    if (st === "parsing") return "仍在解析中";
    if (st === "skipped") return "用户跳过";
    var p = it.parsed;
    if (p) {
      var hard = [];
      if (p.unsafe && p.unsafe.length) hard.push("含 " + p.unsafe.length + " 个不安全路径条目（绝对路径或 ../），import_package.py 会拒绝");
      if (p.encrypted) hard.push("含 " + p.encrypted + " 个加密条目");
      if (!p.audio) hard.push("没有识别到音频文件，import_package.py 会拒绝");
      if (hard.length) return hard.join("；");
    }
    if (!String(it.brand || "").trim()) return "未填写品牌";
    if (!String(it.pname || "").trim()) return "未填写包名";
    if (it.conflicts && it.conflicts.length) return "同名冲突：" + it.conflicts.map(function (c) { return c.type === "target" ? "入库目标已存在（与现有包 " + c.pid + "「" + c.name + "」同品牌同名）" : "与本批文件 " + c.name + " 同品牌同名"; }).join("；");
    return st;
  }
  function intakeKindText(m) {
    var k = m.kind;
    if (k === "exact") return "同名";
    if (k === "same-size") return "zip 体积完全一致";
    if (k === "identical") return "内容完全相同";
    if (k === "near") return "内容近重复";
    if (k === "subset") return "内容高度包含";
    if (k === "overlap") return "内容部分重叠";
    return "名称相似";
  }
  function intakeMatchDetail(m) {
    var parts = [];
    if (m.sim >= 0.4 || m.kind === "exact") parts.push("名称相似 " + Math.round(m.sim * 100) + "%");
    if (m.sameSize) parts.push("体积相同 " + fmtSize(m.size));
    if (m.jac !== null && m.jac !== undefined) parts.push("文件集 Jaccard " + (m.jac * 100).toFixed(1) + "%（共享 " + m.shared + " / 新 " + m.newCount + " · 旧 " + m.oldCount + "）");
    else if (m.audio) parts.push("对方 " + fmtSize(m.size) + " · " + fmtNum(m.audio) + " 音频");
    if (m.kind !== "exact" && m.jac === null && m.audio && !m.checked && (m.order === undefined || m.order < 3)) parts.push("内容比对中…");
    return parts.join(" · ");
  }
  function intakeDupSummary(it) {
    if (it.conflicts && it.conflicts.length) return it.conflicts.map(function (c) { return c.type === "target" ? "目标已存在(" + c.pid + ")" : "本批同名(" + c.name + ")"; }).join(" ");
    var list = (it.matches || []).filter(function (m) { return m.kind !== "similar"; });
    if (list.length) return list.map(function (m) { return intakeKindText(m) + "(" + m.pid + (m.jac !== null && m.jac !== undefined ? " " + (m.jac * 100).toFixed(1) + "%" : "") + ")"; }).join(" ");
    var sims = (it.matches || []).filter(function (m) { return m.kind === "similar" && m.sim >= 0.55; });
    if (sims.length) return "名称相似(" + sims.map(function (m) { return m.pid + " " + Math.round(m.sim * 100) + "%"; }).join("、") + ")";
    return "无";
  }
  function intakeSyncAllRows() { S.intakeItems.forEach(intakeSyncRow); }
  function intakeSyncRow(it) {
    var el = document.querySelector('#intake-panel .intake-item[data-fid="' + it.fid + '"]'); if (!el) return;
    it.altName = (it.conflicts && it.conflicts.length) ? intakeAltName(it) : "";
    var st = intakeStateOf(it), meta = INTAKE_STATE_META[st];
    el.className = "intake-item " + meta.cls + (it.skip ? " is-skipped" : "");
    var badge = el.querySelector(".intake-badge"); if (badge) { badge.className = "intake-badge " + meta.cls; badge.textContent = meta.ico + " " + meta.label; }
    var canon = el.querySelector(".intake-canon"); if (canon) canon.textContent = intakeCanonical(it);
    var nt = el.querySelector(".intake-netdisk"); if (nt) nt.textContent = intakeNetdiskTarget(it);
    var ar = el.querySelector(".intake-archive"); if (ar) ar.textContent = intakeArchiveTarget(it);
    var chk = el.querySelector(".intake-check"); if (chk) chk.innerHTML = intakeCheckInner(it);
    var sb = el.querySelector(".intake-skip-btn"); if (sb) sb.textContent = it.skip ? "恢复" : "跳过";
  }
  function intakeCheckInner(it) {
    if (it.error) return '<div class="intake-check-box is-bad"><b>✕ 解析失败</b><span>' + esc(it.error) + '</span><span>请确认文件是完整的 zip；可移除后重新选择，或改用命令行工具处理。</span></div>';
    if (!it.parsed) return '<div class="intake-check-line"><span class="intake-spin"></span>正在读取 zip 中央目录并识别品牌 / 包名 / 年份…</div>';
    var out = "", bad = false, p = it.parsed, brandOk = !!(String(it.brand || "").trim()), nameOk = !!(String(it.pname || "").trim());
    if (!brandOk) { out += '<div class="intake-check-line is-bad"><b>⚠ 缺少品牌：</b>请填写品牌（对应合集 / 网盘目录名），否则无法生成规范命名。</div>'; bad = true; }
    if (!nameOk) { out += '<div class="intake-check-line is-bad"><b>⚠ 缺少包名：</b>请填写包名（不含 .zip）。</div>'; bad = true; }
    if (brandOk && C.brands.indexOf(it.brand) < 0) out += '<div class="intake-check-line is-info"><b>ℹ 新品牌：</b>现有 ' + fmtNum(C.brands.length) + ' 个品牌目录中没有「' + esc(it.brand) + '」，将作为新目录处理，请确认拼写。</div>';
    if (p.unsafe.length) { out += '<div class="intake-check-line is-bad"><b>⚠ 不安全路径：</b>zip 内含 ' + p.unsafe.length + ' 个绝对路径或 ../ 条目（如 ' + esc(p.unsafe[0]) + '），导入程序会拒绝该文件。</div>'; bad = true; }
    if (p.encrypted) { out += '<div class="intake-check-line is-bad"><b>⚠ 加密条目：</b>zip 内含 ' + p.encrypted + ' 个加密条目，无法确认内容，不建议入库。</div>'; bad = true; }
    if (!p.audio) { out += '<div class="intake-check-line is-bad"><b>⚠ 没有音频：</b>未识别到常见音频文件，import_package.py 会拒绝入库。</div>'; bad = true; }
    if (it.conflicts && it.conflicts.length) {
      bad = true;
      out += '<div class="intake-check-box is-bad"><b>⚠ 同名冲突（目标文件已存在，绝不覆盖）</b>' + it.conflicts.map(function (c) {
        if (c.type === "target") return '<span>入库目标 <code>' + esc(intakeArchiveTarget(it)) + '</code> 已存在：<a href="#" class="intake-link" data-intake-open="' + esc(c.pid) + '">' + esc(c.name) + '</a>（' + esc(c.pid) + ' · ' + esc(c.brand || "—") + ' · ' + esc(c.path || "") + '）</span>';
        return '<span>与本批文件「' + esc(c.name) + '」同品牌同名，入库目标相同</span>';
      }).join("") + '<span>入库程序遇到已存在的目标会直接拒绝（import_package.py 默认拒绝覆盖，向导也永不加 --replace）。请改包名或品牌后再生成清单：<button type="button" class="ghost small" data-intake-alt="' + it.fid + '">采用建议名「' + esc(it.altName || intakeAltName(it)) + '」</button></span></div>';
    } else if (it.sameNameOther && it.sameNameOther.length) {
      out += '<div class="intake-check-line is-info"><b>ℹ 同名但品牌不同：</b>现有 ' + it.sameNameOther.map(function (p) { return '<a href="#" class="intake-link" data-intake-open="' + esc(p.pid) + '">' + esc(p.name) + '</a>（' + esc(p.brand || "—") + '）'; }).join("、") + '，品牌目录不同，入库目标不冲突，可以入库（现有合集本就有同名包）。</div>';
    }
    var bdLow = intakeBrandDir(it).toLowerCase(), nmLow = String(it.pname || "").trim().toLowerCase();
    var dups = (it.matches || []).filter(function (m) {
      /* 同品牌同名的那个包已经在上面的冲突框里展示，不重复列；同名不同品牌保留在相似列表里做提示 */
      if (String(m.name || "").trim().toLowerCase() === nmLow && intakeSafePart(m.brand || "").toLowerCase() === bdLow) return false;
      return m.kind !== "similar" || m.sim >= 0.55;
    });
    if (dups.length) {
      var strong = !!it.warnMatch;
      out += '<div class="intake-check-box ' + (strong ? "is-warn" : "is-info") + '"><b>' + (strong ? "△ 疑似重复 / 重叠（入库目标不冲突，可入库，但请确认不是重复收集）" : "ℹ 相似的现有包（仅供参考，入库目标不冲突）") + '</b>' + dups.map(function (m) {
        return '<span class="intake-match-row"><a href="#" class="intake-link" data-intake-open="' + esc(m.pid) + '">' + esc(m.name) + '</a><small>' + esc(m.pid) + ' · ' + esc(m.brand || "—") + ' · ' + esc(intakeKindText(m)) + (m.sim >= 0.4 || m.kind === "exact" ? "" : "") + ' · ' + esc(intakeMatchDetail(m)) + '</small></span>';
      }).join("") + '<span class="intake-check-note">比对口径：包名 / zip 体积 / 音频数（近似）+ 文件清单（文件名+字节）的 Jaccard 与包含度；精确到内容指纹（CRC32+大小）的重复分析由入库后的索引流程完成。</span></div>';
    }
    if (!bad && !dups.length) out += '<div class="intake-check-line is-ok"><b>✓ 未发现同名冲突或疑似重复</b>，可以进入待上传清单。</div>';
    return out;
  }
  function intakeItemHtml(it) {
    if (it.conflicts && it.conflicts.length) it.altName = intakeAltName(it);
    else it.altName = "";
    var st = intakeStateOf(it), meta = INTAKE_STATE_META[st], p = it.parsed;
    var title = '<div class="intake-item-title"><span class="intake-file-ico">ZIP</span><div><b>' + esc(it.name) + '</b><small>' + fmtSize(it.size) + (p ? ' · ' + fmtNum(p.files) + ' 个文件 · ' + fmtNum(p.audio) + ' 个音频' : '') + (it.mtime ? ' · 修改于 ' + esc(intakeFmtMtime(it.mtime)) : '') + '</small></div></div>';
    var body = "";
    if (it.expanded) {
      if (it.error || !p) body = '<div class="intake-item-body"><div class="intake-check">' + intakeCheckInner(it) + '</div></div>';
      else {
        var fmtStr = Object.keys(p.formats).sort(function (a, b) { return p.formats[b] - p.formats[a]; }).slice(0, 6).map(function (k) { return k.toUpperCase() + " " + p.formats[k]; }).join("、") || "—";
        var topStr = p.topDirs.slice(0, 4).map(function (t) { return t.name + " " + t.audio; }).join("、") || "—";
        var shaHtml;
        if (it.sha && it.sha.length === 64) shaHtml = '<b class="intake-sha" title="' + esc(it.sha) + '">' + esc(it.sha.slice(0, 16)) + '…</b><small><button type="button" class="intake-linkbtn" data-intake-copy-sha="' + it.fid + '">复制完整 SHA-256</button></small>';
        else if (it.sha === "big") shaHtml = '<b>—</b><small>超过 600 MB，未在浏览器内计算</small>';
        else if (it.sha === "na") shaHtml = '<b>—</b><small>当前环境不支持浏览器内哈希</small>';
        else shaHtml = '<b>计算中…</b><small>浏览器本地计算，用于核对上传后的文件</small>';
        var facts = '<div class="intake-facts">' +
          '<div><span>zip 条目</span><b>' + fmtNum(p.entries) + '</b><small>文件 ' + fmtNum(p.files) + ' · 忽略垃圾 ' + fmtNum(p.junk) + '</small></div>' +
          '<div><span>音频</span><b>' + fmtNum(p.audio) + '</b><small>去重 ' + fmtNum(p.audioUnique) + ' · 包内重复 ' + fmtNum(Math.max(0, p.audio - p.audioUnique)) + '</small></div>' +
          '<div><span>音频总体积</span><b>' + fmtSize(p.audioBytes) + '</b><small>压缩包 ' + fmtSize(it.size) + '</small></div>' +
          '<div><span>条目时间</span><b>' + (p.dates.min ? esc(p.dates.min) + ' ~ ' + esc(p.dates.max) : '—') + '</b><small>仅作兜底参考，不可靠</small></div>' +
          '<div><span>SHA-256</span>' + shaHtml + '</div>' +
          '</div>' +
          '<div class="intake-sub"><span>格式：</span>' + esc(fmtStr) + '　<span>顶层目录：</span>' + esc(topStr) + (p.topDirsTotal > 4 ? ' 等 ' + p.topDirsTotal + ' 个' : '') + (p.fixes ? '　<span>文件名编码修复：</span>' + fmtNum(p.fixes) : '') + '　<span>示例音频：</span>' + esc(p.sample.slice(0, 3).join("、") || "—") + '</div>';
        var yearTxt = it.year !== null && it.year !== undefined ? String(it.year) + (it.yearRange ? '（区间 ' + it.yearRange[0] + '–' + it.yearRange[1] + '）' : '') : '未识别';
        var osTxt = it.osFamily ? it.osFamily + (it.osVersion ? ' ' + it.osVersion : '') : '—';
        var form = '<div class="intake-form">' +
          '<label><span>品牌（合集 / 网盘目录名）</span><input type="text" id="intake-brand-' + it.fid + '" data-intake-brand="' + it.fid + '" list="intake-brand-list" value="' + esc(it.brand) + '" placeholder="如 三星 / OPPO＆真我" autocomplete="off" spellcheck="false"><small>' + (it.brandAuto ? esc((it.brandConf === "高" ? "自动识别：" : "推测：") + it.brandAuto + "（" + it.brandWhy + "）") : "自动识别未命中，请手动填写或从列表选择") + '</small></label>' +
          '<label><span>包名（不含 .zip，可修改）</span><input type="text" id="intake-pname-' + it.fid + '" data-intake-pname="' + it.fid + '" value="' + esc(it.pname) + '" placeholder="如 Galaxy S99" autocomplete="off" spellcheck="false"><small>默认取 zip 文件名' + (it.pnameAuto && it.pnameAuto !== it.pname ? '（自动建议：' + esc(it.pnameAuto) + '）' : '') + '</small></label>' +
          '<label><span>年份识别（参考 build_index.py 规则）</span><div class="intake-static"><b>' + esc(yearTxt) + '</b><small>' + esc(it.yearBasis) + '</small></div></label>' +
          '</div>' +
          '<div class="intake-derived">' +
          '<div><span>规范命名</span><code class="intake-canon">' + esc(intakeCanonical(it)) + '</code></div>' +
          '<div><span>网盘目标</span><code class="intake-netdisk">' + esc(intakeNetdiskTarget(it)) + '</code></div>' +
          '<div><span>入库目标（只读，向导不会写入）</span><code class="intake-archive">' + esc(intakeArchiveTarget(it)) + '</code></div>' +
          '<div><span>系统识别</span><span>' + esc(osTxt) + '</span></div>' +
          '</div>';
        body = '<div class="intake-item-body">' + facts + form + '<div class="intake-check">' + intakeCheckInner(it) + '</div></div>';
      }
    }
    return '<div class="intake-item ' + meta.cls + (it.skip ? ' is-skipped' : '') + '" data-fid="' + it.fid + '">' +
      '<div class="intake-item-head">' + title +
      '<div class="intake-item-side"><span class="intake-badge ' + meta.cls + '">' + meta.ico + ' ' + meta.label + '</span>' +
      (it.parsed || it.error ? '<button type="button" class="ghost small" data-intake-toggle="' + it.fid + '">' + (it.expanded ? '收起' : '展开') + '</button><button type="button" class="ghost small intake-skip-btn" data-intake-skip="' + it.fid + '">' + (it.skip ? '恢复' : '跳过') + '</button>' : '') +
      '<button type="button" class="ghost small" data-intake-remove="' + it.fid + '">移除</button></div></div>' + body + '</div>';
  }

  /* ---- 清单生成 ---- */
  function intakeExportableItems() { return S.intakeItems.filter(function (it) { var st = intakeStateOf(it); return st === "ready" || st === "warn"; }); }
  function intakeManifestItem(it, idx, stagingRootAbs, netdiskRoot, stagingRel) {
    var p = it.parsed, brand = intakeBrandDir(it), pname = intakePkgName(it), zipName = pname + ".zip";
    var brandKey = brand || "（品牌）", zipKey = zipName || "（包名）.zip";
    var rel = stagingRel || (brandKey + "/" + zipKey);
    var stagingAbs = stagingRootAbs + "\\" + rel.replace(/\//g, "\\");
    var archiveAbs = intakeArchiveTarget(it);
    var netdiskTarget = netdiskRoot + "/" + brandKey + "/" + zipKey;
    return {
      index: idx + 1,
      source_file: it.name,
      source_size: it.size,
      sha256: it.sha && it.sha.length === 64 ? it.sha : "",
      brand: brand,
      package_name: pname,
      canonical_zip: zipKey,
      canonical_path: intakeCanonical(it),
      staging_relative: rel,
      staging_abs: stagingAbs,
      archive_target: archiveAbs,
      netdisk_target: netdiskTarget,
      state: intakeStateOf(it),
      duplicate_check: intakeDupSummary(it),
      duplicates: (it.matches || []).filter(function (m) { return m.kind !== "similar" || m.sim >= 0.55; }).map(function (m) { return { pid: m.pid, name: m.name, kind: m.kind, kind_label: intakeKindText(m), name_similarity: Math.round(m.sim * 1000) / 1000, same_size: !!m.sameSize, jaccard: m.jac === null || m.jac === undefined ? null : Math.round(m.jac * 10000) / 10000, containment: m.contain === null || m.contain === undefined ? null : Math.round(m.contain * 10000) / 10000, shared_files: m.shared }; }),
      year: it.year,
      year_range: it.yearRange,
      year_basis: it.yearBasis,
      os_family: it.osFamily || "",
      os_version: it.osVersion || "",
      zip: { entries: p.entries, files: p.files, junk: p.junk, encrypted: p.encrypted, audio: p.audio, audio_unique: p.audioUnique, audio_bytes: p.audioBytes, formats: p.formats, top_dirs: p.topDirs.slice(0, 8), entry_date_min: p.dates.min, entry_date_max: p.dates.max, name_encoding_fixed: p.fixes, unsafe_paths: p.unsafe.length },
      import_command: "python tools/import_package.py --zip " + psQuote(stagingAbs) + " --brand " + psQuote(brandKey) +
        " --name " + psQuote(pname) + " --index-dir " + psQuote(intakeIndexDir()) +
        (intakeArchiveRoot() ? " --source-root " + psQuote(intakeArchiveRoot()) : ""),
      upload_hint: "上传到网盘 " + netdiskRoot + "/" + brandKey + "/ 目录，文件名 " + zipKey + "（同名先比对，不要覆盖）"
    };
  }
  function intakeBuildManifest(opt) {
    opt = opt || {};
    var batch = opt.batch || intakeBatch();
    var stagingRootAbs = opt.stagingRootAbs || (intakeStagingRoot() + "\\" + batch);
    var netdiskRoot = intakeNetdiskRoot();
    var cnt = { ready: 0, warn: 0, blocked: 0, skipped: 0, error: 0, parsing: 0 };
    S.intakeItems.forEach(function (it) { cnt[intakeStateOf(it)]++; });
    var rows = [], excluded = [];
    S.intakeItems.forEach(function (it) {
      var st = intakeStateOf(it);
      if (st === "ready" || st === "warn") rows.push(intakeManifestItem(it, rows.length, stagingRootAbs, netdiskRoot, opt.useStaging ? (it.stagingName || "") : ""));
      else excluded.push({ source_file: it.name, source_size: it.size, state: st, reason: intakeExcludeReason(it) });
    });
    return {
      app: "铃声档案馆",
      kind: "catalogIntakeManifest",
      version: 1,
      generated_at: statLocalIso(),
      batch: batch,
      staging_root: stagingRootAbs,
      netdisk_root: netdiskRoot,
      target_archive_root: intakeArchiveRoot(),
      index_dir: intakeIndexDir(),
      policy: { overwrite_existing: false, touch_source_collection: false, touch_original_zips: false, importer: "tools/import_package.py 默认拒绝覆盖同名目标；本向导不会生成 --replace" },
      counts: { exportable: rows.length, ready: cnt.ready, warn: cnt.warn, blocked: cnt.blocked, skipped: cnt.skipped, error: cnt.error, parsing: cnt.parsing },
      items: rows,
      excluded: excluded
    };
  }
  function intakeManifestCsv(m) {
    var headers = ["index", "source_file", "sha256", "size_bytes", "audio_count", "audio_unique", "zip_entries", "brand", "package_name", "canonical_zip", "staging_relative", "staging_abs", "archive_target", "netdisk_target", "year", "year_basis", "os_family", "os_version", "state", "duplicate_check", "import_command"];
    var lines = [headers];
    m.items.forEach(function (r) {
      lines.push([r.index, r.source_file, r.sha256, r.source_size, r.zip.audio, r.zip.audio_unique, r.zip.entries, r.brand, r.package_name, r.canonical_zip, r.staging_relative, r.staging_abs, r.archive_target, r.netdisk_target, r.year === null || r.year === undefined ? "" : r.year, r.year_basis, r.os_family, r.os_version, r.state, r.duplicate_check, r.import_command]);
    });
    return "\ufeff" + csvRows(lines) + "\r\n";
  }
  function intakeManifestMd(m) {
    function cell(v) { return String(v === undefined || v === null ? "" : v).replace(/\|/g, "\\|").replace(/\n/g, " "); }
    var L = [];
    L.push("# 铃声档案馆 · 新包入库清单");
    L.push("");
    L.push("- 生成时间：" + String(m.generated_at || "").replace("T", " "));
    L.push("- 批次目录：" + m.batch + "（待上传根目录：`" + m.staging_root + "`；若由「写入待上传目录」生成，实际位置是 `<你选择的父目录>\\" + m.staging_root + "`，浏览器不暴露父目录的绝对路径，请把 `<你选择的父目录>` 换成实际路径）");
    L.push("- 网盘根目录：`" + m.netdisk_root + "/<品牌>/`");
    L.push("- 入库程序：`tools/import_package.py`（默认拒绝覆盖同名目标；向导不会生成 `--replace`）");
    L.push("");
    L.push("> 本清单由浏览器里的「新包入库向导」在本地生成：只读取所选 zip 的中央目录，不上传、不改动原始文件，也不会写入素材库。");
    L.push("");
    L.push("## 待入库（" + m.items.length + " 个）");
    L.push("");
    if (m.items.length) {
      L.push("| # | 源文件 | 规范命名 | 网盘目标（上传到网盘此路径） | 品牌 | 包名 | 年份 | 体积 | 音频 | SHA-256 | 重复校验 |");
      L.push("|---:|---|---|---|---|---|---|---:|---:|---|---|");
      m.items.forEach(function (r) {
        L.push("| " + [r.index, cell(r.source_file), "`" + cell(r.canonical_path) + "`", "`" + cell(r.netdisk_target) + "`", cell(r.brand), cell(r.package_name), r.year !== null && r.year !== undefined ? r.year : "—", fmtSize(r.source_size), fmtNum(r.zip.audio), r.sha256 ? r.sha256.slice(0, 12) + "…" : "—", cell(r.duplicate_check)].join(" | ") + " |");
      });
    } else L.push("（无）");
    L.push("");
    if (m.items.length) {
      L.push("## 上传与入库步骤");
      L.push("");
      L.push("1. 把批次目录里的 `品牌/包名.zip` 逐个上传到网盘 `" + m.netdisk_root + "/品牌/` 对应目录；**上传前先比对同名文件，不要覆盖网盘上已有的包**。");
      L.push("2. 在本机对批次目录里的每个 zip 执行入库命令（不要加 `--replace`）：");
      L.push("");
      L.push("```powershell");
      m.items.forEach(function (r) { L.push(r.import_command); });
      L.push("```");
      L.push("");
      L.push("3. 也可以直接运行同目录的 `import_commands.ps1`：脚本内置同名保护，目标已存在会跳过并提示。");
      L.push("4. 入库完成后执行 python tools/validate_catalog.py --index-dir " + psQuote(m.index_dir) +
        (m.target_archive_root ? " --source-root " + psQuote(m.target_archive_root) : "") + "，确认 errors 为空后刷新目录页。");
      L.push("");
    }
    if (m.excluded.length) {
      L.push("## 未列入清单（" + m.excluded.length + " 个）");
      L.push("");
      m.excluded.forEach(function (e) { L.push("- `" + e.source_file + "`：" + e.reason); });
      L.push("");
    }
    return L.join("\n") + "\n";
  }
  // PowerShell 单引号字符串避免路径中的 $ 被解释为变量。
  function psQuote(s) { return "'" + String(s || "").replace(/'/g, "''") + "'"; }
  function intakeCommandsPs1(m) {
    var stamp = String(m.generated_at || statLocalIso()).slice(0, 16).replace("T", " ");
    var L = [];
    L.push("# 铃声档案馆 · 新包入库命令清单（由「新包入库向导」生成于 " + stamp + "）");
    L.push("# 安全约定：");
    L.push("#   1. 绝不覆盖已有包：目标已存在时本脚本直接跳过并提示；import_package.py 自身也默认拒绝覆盖，永远不要加 --replace。");
    L.push("#   2. 原始 zip 只读。请先确认素材库目录和索引目录。");
    L.push("#   3. 默认调用 tools/import_package.py 重建索引；加 -CopyOnly 则只复制 zip。");
    L.push("# 用法：在项目目录（含 tools 文件夹）打开 PowerShell，执行  powershell -ExecutionPolicy Bypass -File .\\import_commands.ps1");
    L.push("param([switch]$CopyOnly, [string]$ArchiveRoot = " + psQuote(m.target_archive_root) +
      ", [string]$IndexDir = " + psQuote(m.index_dir || "index") + ")");
    L.push('$ErrorActionPreference = "Stop"');
    L.push('if (-not $ArchiveRoot) { throw "请先通过 -ArchiveRoot 指定素材库目录。" }');
    L.push('$ProjectRoot = (Get-Location).Path');
    L.push("");
    L.push("function Import-NewPackage {");
    L.push("  param([string]$ZipPath, [string]$Brand, [string]$Name)");
    L.push('  if (-not (Test-Path -LiteralPath $ZipPath)) { Write-Host "[缺少文件] 找不到 $ZipPath（请先确认待上传目录路径）" -ForegroundColor Red; return }');
    L.push('  $destDir = Join-Path $ArchiveRoot $Brand');
    L.push('  $dest = Join-Path $destDir ($Name + ".zip")');
    L.push('  if (Test-Path -LiteralPath $dest) { Write-Host "[跳过] 目标已存在，绝不覆盖：$dest" -ForegroundColor Yellow; return }');
    L.push("  if ($CopyOnly) {");
    L.push('    New-Item -ItemType Directory -Force -Path $destDir | Out-Null');
    L.push('    Copy-Item -LiteralPath $ZipPath -Destination $dest -ErrorAction Stop');
    L.push('    Write-Host "[已复制] $dest" -ForegroundColor Green');
    L.push("  } else {");
    L.push('    & python (Join-Path $ProjectRoot "tools\\import_package.py") --zip $ZipPath --brand $Brand --name $Name --source-root $ArchiveRoot --index-dir $IndexDir');
    L.push('    if ($LASTEXITCODE -ne 0) { throw "入库失败，请查看导入日志。" }');
    L.push("  }");
    L.push("}");
    L.push("");
    m.items.forEach(function (r) {
      L.push("# ── " + r.index + ". " + r.brand + " / " + r.canonical_zip + "  →  网盘目录：" + r.netdisk_target + (r.state === "warn" ? "（有相似提醒，确认后再执行）" : ""));
      L.push("Import-NewPackage -ZipPath " + psQuote(r.staging_abs) + " -Brand " + psQuote(r.brand) + " -Name " + psQuote(r.package_name));
      L.push("");
    });
    L.push('# 入库完成后可运行校验：& python (Join-Path $ProjectRoot "tools\\validate_catalog.py") --source-root $ArchiveRoot --index-dir $IndexDir');
    /* 开头带 UTF-8 BOM：Windows PowerShell 5.1 靠 BOM 判断脚本编码，否则中文会乱码 */
    return "\ufeff" + L.join("\r\n") + "\r\n";
  }
  function intakeNeedManifest() {
    var m = intakeBuildManifest();
    if (!m.items.length) { notify("清单里还没有可入库的条目：请先处理同名冲突 / 解析失败，或拖入新的 zip", "info", 3000); return null; }
    return m;
  }
  function intakeDlJson() { var m = intakeNeedManifest(); if (!m) return; downloadTextFile("intake_manifest_" + statStamp() + ".json", JSON.stringify(m, null, 2), "application/json"); intakeAddHistory(m.items, "仅导出清单", m.batch); renderIntake(); }
  function intakeDlCsv() { var m = intakeNeedManifest(); if (!m) return; downloadTextFile("intake_manifest_" + statStamp() + ".csv", intakeManifestCsv(m), "text/csv"); }
  function intakeDlMd() { var m = intakeNeedManifest(); if (!m) return; downloadTextFile("intake_manifest_" + statStamp() + ".md", intakeManifestMd(m), "text/markdown"); }
  function intakeDlPs1() { var m = intakeNeedManifest(); if (!m) return; downloadTextFile("import_commands_" + statStamp() + ".ps1", intakeCommandsPs1(m), "text/plain"); }
  function intakeCopyCmd() {
    var m = intakeNeedManifest(); if (!m) return;
    copyPlainText("# 铃声档案馆 · 新包入库命令（绝不覆盖已有包，不要加 --replace）\n" + m.items.map(function (r) { return r.import_command; }).join("\n") + "\n# 完成后：python tools/validate_catalog.py", "已复制 " + m.items.length + " 条入库命令（import_package.py，拒绝覆盖）");
  }
  async function intakeFreeFileName(dirHandle, name) {
    var stem = name.replace(/\.zip$/i, ""), ext = ".zip";
    for (var i = 1; i < 100; i++) {
      var cand = i === 1 ? name : stem + " (" + i + ")" + ext;
      var exists = true;
      try { await dirHandle.getFileHandle(cand, { create: false }); } catch (e) { exists = false; }
      if (!exists) return cand;
    }
    return stem + " (" + Date.now() + ")" + ext;
  }
  async function intakeFreeBatchName(parent, base) {
    var name = base;
    for (var i = 2; i < 50; i++) {
      var exists = true;
      try { await parent.getDirectoryHandle(name, { create: false }); } catch (e) { exists = false; }
      if (!exists) return name;
      name = base + "_" + i;
    }
    return base + "_" + Date.now();
  }
  async function intakeWriteTextFile(dirHandle, name, text) {
    var fh = await dirHandle.getFileHandle(name, { create: true });
    var w = await fh.createWritable();
    await w.write(new Blob([text], { type: "text/plain;charset=utf-8" }));
    await w.close();
  }
  async function intakeWriteDir() {
    var items = intakeExportableItems();
    if (!items.length) { notify("没有可入库的条目：请先处理同名冲突 / 解析失败，或拖入新的 zip", "info", 2800); return; }
    if (!window.showDirectoryPicker) {
      notify("当前浏览器不支持直接写本地目录（建议用 Chrome / Edge）：已改为下载清单 JSON，请按 .md 操作单手动复制 zip", "info", 4200);
      intakeDlJson();
      return;
    }
    var parent;
    try { parent = await window.showDirectoryPicker({ id: "ringtone-intake", mode: "readwrite" }); }
    catch (e) { if (e && e.name === "AbortError") { notify("已取消选择目录", "info", 1600); return; } notify("无法获得目录写入权限：" + ((e && e.message) || e), "error", 3400); return; }
    try {
      var batch = await intakeFreeBatchName(parent, intakeBatch());
      INTAKE_BATCH = batch;
      var batchDir = await parent.getDirectoryHandle(batch, { create: true });
      var stagingRootAbs = parent.name + "\\" + batch;
      var written = 0, skippedFiles = [];
      for (var i = 0; i < items.length; i++) {
        var it = items[i], brand = intakeBrandDir(it), zipName = intakeZipName(it);
        if (!brand || !zipName) { skippedFiles.push(it.name + "（缺少品牌或包名）"); continue; }
        var bdir = await batchDir.getDirectoryHandle(brand, { create: true });
        var freeName = await intakeFreeFileName(bdir, zipName);
        if (freeName !== zipName) skippedFiles.push(it.name + "：目标已有同名文件，已改名为 " + freeName);
        it.stagingName = brand + "/" + freeName;   // 实际写入名（遇到同名会自动加 (2)）
        var fh = await bdir.getFileHandle(freeName, { create: true });
        var w = await fh.createWritable();
        await w.write(it.file);
        await w.close();
        written++;
      }
      /* 清单在写完之后生成：staging 路径与磁盘上的真实文件名（可能被改名为 xxx (2).zip）一致 */
      var manifest = intakeBuildManifest({ batch: batch, stagingRootAbs: stagingRootAbs, useStaging: true });
      await intakeWriteTextFile(batchDir, "upload_manifest.json", JSON.stringify(manifest, null, 2));
      await intakeWriteTextFile(batchDir, "upload_manifest.csv", intakeManifestCsv(manifest));
      await intakeWriteTextFile(batchDir, "入库操作单.md", intakeManifestMd(manifest));
      await intakeWriteTextFile(batchDir, "import_commands.ps1", intakeCommandsPs1(manifest));
      S.intakeLastExport = { at: statLocalIso(), parent: parent.name, batch: batch, dirName: parent.name + "/" + batch, count: written, notes: skippedFiles };
      intakeAddHistory(manifest.items, "写入待上传目录", batch);
      notify("已写入 " + parent.name + "/" + batch + "：" + written + " 个 zip + 4 个清单文件（未覆盖任何已有文件）", "success", 3800);
    } catch (e) {
      notify("写入待上传目录失败：" + ((e && e.message) || e), "error", 3800);
    }
    renderIntake();
  }
  async function intakeAddFiles(fileList) {
    if (isReadonlyView()) { notify("只读访问不提供本地入库工具", "info", 2200); return; }
    var files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return;
    var zips = [], ignored = 0;
    files.forEach(function (f) { if (/\.zip$/i.test(f.name || "")) zips.push(f); else ignored++; });
    if (ignored) notify("已忽略 " + ignored + " 个非 .zip 文件，入库向导只接收 zip 新包", "info", 2600);
    var added = [];
    zips.forEach(function (f) {
      var dup = S.intakeItems.some(function (it) { return it.name === f.name && it.size === f.size && it.mtime === (f.lastModified || 0); });
      if (dup) return;
      var item = { fid: ++S.intakeSeq, file: f, name: f.name, size: f.size, mtime: f.lastModified || 0, parsed: null, error: "", sha: "", brand: "", brandAuto: "", brandWhy: "", brandConf: "", brandTouched: false, pname: "", pnameAuto: "", pnameTouched: false, year: null, yearRange: null, yearBasis: "", osFamily: "", osVersion: "", matches: [], exactExist: [], conflicts: [], warnMatch: null, skip: false, expanded: true, checkToken: 0, stagingName: "", altName: "" };
      S.intakeItems.push(item); added.push(item);
    });
    if (!added.length) { if (zips.length) notify("这些 zip 已经在队列里了", "info", 1800); return; }
    if (S.analysis !== "intake") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = "intake"; syncArchiveNavigation("intake"); }
    renderIntake();
    for (var i = 0; i < added.length; i++) {
      await intakeAnalyze(added[i]);
      intakeRecheckAll();
      intakeSafeRender();
    }
  }
  async function intakeAnalyze(item) {
    try {
      var parsed = await intakeParseZip(item.file);
      item.parsed = parsed; item.error = "";
      var stem = item.name.replace(/\.zip$/i, "");
      var clean = intakeCleanName(stem) || "未命名包";
      item.pnameAuto = clean; if (!item.pnameTouched) item.pname = clean;
      var b = intakeSuggestBrand(stem);
      if (!b.brand && parsed.topDirs && parsed.topDirs.length) {
        /* 文件名没命中时，再用 zip 里的顶层目录名试一次（不少新包文件名被改过，目录里仍保留品牌 / 机型名） */
        for (var di = 0; di < parsed.topDirs.length && !b.brand; di++) {
          var dn = parsed.topDirs[di].name || "";
          if (!dn || dn === "(root)") continue;
          var b2 = intakeSuggestBrand(dn);
          if (b2.brand) b = { brand: b2.brand, why: "顶层目录「" + dn + "」" + b2.why, conf: "中" };
        }
      }
      item.brandAuto = b.brand; item.brandWhy = b.why; item.brandConf = b.conf;
      if (!item.brandTouched) item.brand = b.brand;
      var meta = intakeParseMeta(stem);
      if (meta.year === null && parsed.topDirs && parsed.topDirs.length) {
        /* 年份同样兜底：文件名没有显式年份时，看顶层目录名（如「MIUI 14（2023）」） */
        for (var yi = 0; yi < parsed.topDirs.length; yi++) {
          var yd = parsed.topDirs[yi].name || "";
          if (!yd || yd === "(root)") continue;
          var m2 = intakeParseMeta(yd);
          if (m2.year !== null) {
            meta.year = m2.year; meta.yearRange = m2.yearRange;
            meta.yearBasis = "顶层目录「" + yd + "」" + (m2.yearRange ? "年份区间 " + m2.yearRange[0] + "–" + m2.yearRange[1] : "显式年份");
            if (!meta.osFamily && m2.osFamily) { meta.osFamily = m2.osFamily; meta.osVersion = m2.osVersion; }
            break;
          }
        }
      }
      item.year = meta.year; item.yearRange = meta.yearRange; item.yearBasis = meta.yearBasis; item.osFamily = meta.osFamily; item.osVersion = meta.osVersion;
    } catch (e) {
      item.parsed = null; item.error = (e && e.message) ? e.message : String(e);
    }
    item.checkToken++;
    intakeRecheckAll();
    intakeSafeRender();
    if (item.parsed) {
      intakeHashFile(item).then(function () { intakeSafeRender(); });
      await intakeCheckItem(item);
    }
  }
  function intakeRemove(fid) {
    var it = intakeById(fid); if (!it) return;
    S.intakeItems = S.intakeItems.filter(function (x) { return x !== it; });
    intakeRecheckAll();
    notify("已移除「" + it.name + "」（磁盘上的原文件不受影响）", "info", 1800);
    intakeSafeRender();
  }
  function intakeClearAll() {
    if (!S.intakeItems.length) return;
    S.intakeItems = []; INTAKE_BATCH = ""; S.intakeLastExport = null;
    intakeSafeRender();
    notify("已清空入库队列（不影响任何文件，原 zip 不受影响）", "info", 2000);
  }
  function intakeSafeRender() {
    if (S.analysis !== "intake") return;
    var ae = document.activeElement;
    if (ae && ae.closest && ae.closest("#intake-panel") && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)) { INTAKE_RENDER_DEFERRED = true; return; }
    INTAKE_RENDER_DEFERRED = false;
    renderIntake();
  }
  function renderIntake() {
    var ip = $("intake-panel"); if (!ip) return;
    INTAKE_RENDER_DEFERRED = false;
    var items = S.intakeItems;
    var cnt = { ready: 0, warn: 0, blocked: 0, skipped: 0, error: 0, parsing: 0 };
    items.forEach(function (it) { cnt[intakeStateOf(it)]++; });
    var exportable = intakeExportableItems();
    var itemHtml = items.length ? items.map(intakeItemHtml).join("") : stateBox({kind:"empty",title:"还没有待入库的 zip",html:'把新收集到的铃声包拖进上面的区域，或点「选择 zip 文件」。向导只在本机浏览器里读取 zip 的中央目录，自动识别品牌 / 包名 / 年份，再与现有 ' + fmtNum(C.packages.length) + ' 个包做重名与重复校验，最后生成待上传目录与上传清单。',actions:'<button type="button" class="primary-action small" data-intake-pick="1">选择 zip 文件</button>'});
    var statusLine = "";
    if (S.analysis === "intake" && items.length) {
      if (cnt.blocked) statusLine += '<div class="intake-check-line is-bad"><b>⚠ ' + cnt.blocked + ' 个条目需要处理</b>（同名冲突 / 缺品牌或包名 / 不安全路径 / 无音频），不会进入上传清单；可点「展开」查看原因。</div>';
      if (cnt.error) statusLine += '<div class="intake-check-line is-bad"><b>✕ ' + cnt.error + ' 个文件解析失败</b>，已从清单排除，可移除后重新选择。</div>';
      if (cnt.warn) statusLine += '<div class="intake-check-line is-warn"><b>△ ' + cnt.warn + ' 个条目有疑似重复提醒</b>（入库目标不冲突，允许入库），请展开确认不是重复收集后再上传。</div>';
      if (!cnt.blocked && !cnt.error && !cnt.warn && (cnt.ready)) statusLine += '<div class="intake-check-line is-ok"><b>✓ ' + cnt.ready + ' 个条目检查通过</b>，可以写入待上传目录 / 生成上传清单。</div>';
    }
    var exportHtml = "";
    if (items.length) {
      var manifest = exportable.length ? intakeBuildManifest() : null;
      var cmdPreview = manifest ? intakeCommandsPs1(manifest) : "";
      var last = S.intakeLastExport;
      var writeLabel = last ? "再次写入待上传目录（新批次）" : "写入待上传目录并生成清单";
      var blockedByHard = items.filter(function (it) { var p = it.parsed; return intakeStateOf(it) === "blocked" && p && ((p.unsafe && p.unsafe.length) || p.encrypted || !p.audio); }).length;
      exportHtml = '<section class="intake-export">' +
        '<div class="intake-export-head"><h4>③ 导出待上传目录与上传清单</h4><span class="d-note">上传网盘只需按清单里的网盘目标放到对应品牌目录</span></div>' +
        '<div class="intake-export-sum"><span>可入库 <b>' + cnt.ready + '</b></span><span>有相似提醒 <b>' + cnt.warn + '</b></span><span>需处理 <b>' + cnt.blocked + '</b></span><span>已跳过 <b>' + cnt.skipped + '</b></span><span>解析失败/中 <b>' + (cnt.error + cnt.parsing) + '</b></span>' + (cnt.blocked ? '<em>需处理的 ' + cnt.blocked + ' 个不会进入清单（' + (blockedByHard ? '含不安全路径/加密/无音频 ' + blockedByHard + ' 个；' : '') + '其余为同名冲突或缺品牌/包名）</em>' : '') + '</div>' +
        '<div class="intake-export-btns">' +
          '<button type="button" class="primary-action small" id="intake-write-dir"' + (exportable.length ? '' : ' disabled') + '>⇪ ' + writeLabel + '</button>' +
          '<button type="button" class="ghost small" id="intake-dl-json"' + (exportable.length ? '' : ' disabled') + '>下载清单 JSON</button>' +
          '<button type="button" class="ghost small" id="intake-dl-csv"' + (exportable.length ? '' : ' disabled') + '>下载清单 CSV</button>' +
          '<button type="button" class="ghost small" id="intake-dl-md"' + (exportable.length ? '' : ' disabled') + '>下载操作单 .md</button>' +
          '<button type="button" class="ghost small" id="intake-dl-ps1"' + (exportable.length ? '' : ' disabled') + '>下载命令 .ps1</button>' +
          '<button type="button" class="ghost small" id="intake-copy-cmd"' + (exportable.length ? '' : ' disabled') + '>复制入库命令</button>' +
        '</div>' +
        (last ? '<div class="intake-last">上次写入：<b>' + esc(last.dirName) + '</b> · ' + esc(last.at.replace("T", " ")) + ' · ' + fmtNum(last.count) + ' 个 zip' + (last.notes && last.notes.length ? ' · 备注：' + esc(last.notes.join("；")) : '') + '</div>' : '') +
        '<p class="intake-note">「写入待上传目录」使用浏览器的目录访问能力（Chrome / Edge 支持）：在所选目录下新建 <code>' + esc(intakeBatch()) + '</code> 批次文件夹，把 zip 放进去并按品牌分目录，同时写入 upload_manifest.json / .csv、入库操作单.md、import_commands.ps1。目标已有同名文件会自动改名，绝不覆盖；向导也永远不会写入素材库。Firefox / Safari 请用「下载清单」后按操作单手动复制。</p>' +
        (manifest ? '<details class="intake-cmd-box"><summary>入库命令预览（' + exportable.length + ' 条 · python tools/import_package.py，自动拒绝覆盖）</summary><pre id="intake-cmd-prev">' + esc(cmdPreview) + '</pre></details>' : '') +
        '</section>';
    }
    var hist = S.intakeHistory.slice(0, 8);
    var histHtml = '<section class="intake-history"><div class="intake-export-head"><h4>最近入库记录 <span class="d-note">· 仅存在本机 localStorage（catalogIntakeHistory）</span></h4>' + (S.intakeHistory.length ? '<button type="button" class="ghost small" id="intake-history-clear">清空记录</button>' : '') + '</div>' +
      (hist.length ? '<div class="intake-history-list">' + hist.map(function (h) {
        return '<div class="intake-history-row"><span class="intake-history-when">' + esc(String(h.at || "").replace("T", " ").slice(0, 16)) + '</span><span class="intake-history-what"><b>' + esc(h.brand + " / " + h.package_name) + '</b><small>' + esc(h.source_file) + ' · ' + fmtSize(h.source_size) + ' · ' + esc(h.mode) + (h.batch ? ' · ' + esc(h.batch) : '') + '</small></span><span class="intake-history-target">' + esc(h.netdisk_target || "") + '</span></div>';
      }).join("") + '</div>' : '<p class="intake-note">还没有记录。每次写入待上传目录或导出清单 JSON 后，这里会留下一条记录，方便回头核对哪些包已准备好上传。</p>') +
      '</section>';
    var datalist = '<datalist id="intake-brand-list">' + C.brands.filter(function (b) { return b && b.charAt(0) !== "▲"; }).map(function (b) { return '<option value="' + esc(b) + '"></option>'; }).join("") + '</datalist>';
    ip.innerHTML = '<div class="panel-head intake-head"><div><span class="panel-kicker">UPDATE ENTRY · INTAKE WIZARD</span><h3>新包入库向导 <span class="d-note">· 本地解析 zip → 识别 → 查重 → 规范命名 → 待上传清单</span></h3></div>' +
      '<div class="intake-tools"><button type="button" class="ghost small" id="intake-clear"' + (items.length ? '' : ' disabled') + '>清空队列</button></div></div>' +
      '<div class="intake-steps"><span><b>①</b>拖入 / 选择 zip</span><i>→</i><span><b>②</b>核对品牌 · 包名 · 年份与重复校验</span><i>→</i><span><b>③</b>写入待上传目录 / 导出清单</span><i>→</i><span><b>④</b>上传网盘并用 import_package.py 入库（拒绝覆盖）</span></div>' +
      '<div class="intake-drop" id="intake-drop" role="button" tabindex="0" aria-label="拖入或选择新 zip 文件">' +
        '<div class="intake-drop-ico">⇪</div>' +
        '<div class="intake-drop-main"><b>把新的铃声 zip 拖到这里，或点击选择文件</b><span>可一次选择多个 zip；只在本机浏览器内读取 zip 中央目录（文件名 / 大小 / CRC / 时间），不上传，不解压改写任何文件</span></div>' +
        '<button type="button" class="primary-action small" id="intake-pick">选择 zip 文件</button>' +
        '<input type="file" id="intake-file" accept=".zip,application/zip" multiple hidden>' +
      '</div>' +
      '<div class="intake-settings">' +
        '<label><span>待上传根目录（本机暂存，按批次建子目录）</span><input type="text" data-intake-setting="staging" value="' + esc(S.intakeStaging) + '" placeholder=".\\铃声待上传" autocomplete="off" spellcheck="false"><small>写入待上传目录时会放到该目录的 ' + esc(intakeBatch()) + ' 批次子目录里；下载清单时按此路径生成命令</small></label>' +
        '<label><span>网盘根目录名（上传清单里的目标根目录）</span><input type="text" data-intake-setting="netdisk" value="' + esc(S.intakeNetdisk) + '" placeholder="铃声音效合集" autocomplete="off" spellcheck="false"><small>清单里的网盘目标：网盘根目录 / 品牌 / 包名.zip</small></label>' +
      '</div>' +
      '<div class="intake-list">' + itemHtml + '</div>' + statusLine +
      exportHtml + histHtml + datalist;
  }

  /* ---------- 初始化头部/统计 ---------- */
  function initHeader() {
    var st = C.stats, m = C.meta;
    $("page-title").textContent = (m.collection || "系统铃声合集") + " · 目录";
    $("page-sub").textContent = st.packages + " 个包（含 " + st.subpackages + " 个已拆子包）· " +
      fmtNum(st.audio) + " 个音频文件 · " + fmtSize(st.size_bytes) + " · " + st.brands + " 个品牌";
    document.title = (m.collection || "系统铃声合集") + " · 目录浏览";
    var heroPackage = $("hero-package-count"), heroAudio = $("hero-audio-count"), heroBrand = $("hero-brand-count");
    if (heroPackage) heroPackage.textContent = fmtNum(st.packages);
    if (heroAudio) heroAudio.textContent = fmtNum(st.audio);
    if (heroBrand) heroBrand.textContent = fmtNum(st.brands);
    $("foot-info").textContent = "共 " + st.packages + " 包 / " + fmtNum(st.audio) + " 音频 / "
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
        toggle(S.src, s); S.page = 1; var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
      }));
    });
    // 置信度
    var cb = $("filter-conf");
    cb.innerHTML = "";
    ["high", "mid", "low"].forEach(function (c) {
      cb.appendChild(chip(confLabel(c), byConf[c] || 0, S.conf.has(c), function () {
        toggle(S.conf, c); S.page = 1; var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
      }));
    });
    // 粒度
    var gb = $("filter-gran");
    gb.innerHTML = "";
    [["file", "已归类(逐条)"], ["package", "整包(未归类)"]].forEach(function (g) {
      gb.appendChild(chip(g[1], byGran[g[0]] || 0, S.gran.has(g[0]), function () {
        toggle(S.gran, g[0]); S.page = 1; var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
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
    sel.onchange = function () { S.family = sel.value; S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); };
    var kindSel = $("filter-kind");
    var kindCounts = {};
    ITEMS.forEach(function(it){Object.keys(it.kinds||{}).forEach(function(k){kindCounts[k]=(kindCounts[k]||0)+1;});});
    kindSel.innerHTML = '<button type="button" class="chip'+(S.kind===""?' on':'')+'">全部</button>' + Object.keys(kindCounts).sort().map(function(k){return '<button type="button" class="chip'+(S.kind===k?' on':'')+'" data-kind="'+esc(k)+'">'+esc(({ringtone:"电话/铃声",notification:"通知音",alarm:"闹钟",ui:"系统音效"}[k]||C.labels.kind[k]||k))+' <span class="n">'+kindCounts[k]+'</span></button>';}).join('');
    kindSel.onclick=function(e){var b=e.target.closest("button"); if(!b)return; S.kind=b.getAttribute("data-kind")||""; S.page=1; var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});};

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
    qmRenderFilterChips();
    initViewTabs();
  }

  function toggle(set, v) { if (set.has(v)) set.delete(v); else set.add(v); }

  /* ---------- 第 30 步（清单第 11 项）：搜索增强（拼音/首字母 + 组合语法 + 历史键盘上下选） ---------- */
  var PY_CHARS = "利虹翰伶苞体碌胰皂塔仗意睦詹尼躬年刺谎垂筹简界齐婆立佑爪屿皱父室操四船紊箔坟药蛔痒蝶蔓善驯斗谴揉膊有剧偷敷镀疮戚靠割货背孝全腮妊侧自济疆塌欢巨竿浑曼野眼轨缄疲秀簿累若哦箍牌秦妆迎丙烬离藕轩费第辣最杠收菊谐琴闺觉腿挟韦睬审敝托初丛土拔迢乱突酒臀吭株营唤烘戊莫任弱酸烦杏疾吐噬峦岩创剂遵字虏梭馒驹颗论朔妒趟为讳谤聚腻镶缘政卵涨喉巩姐疟棠习恍羌倡弛朵菩贪超密便丢癣嚏绳凭治腋路邑渊裔液唇漓因扮鸡囚术扭鸦孽冶竹沧杀味锄岗捞像猪佛驱素执脊碉荷疤勺穿掳入辐酬尽啤三颓谢征踢砾蟹徘妖忌簇星珠慈呜萤泰畦侨纶症雁篓相癌嘲霜必笨聪封颈伸琅计悸娇念篇税桅脏犀嫌仪甫尤奈狗九圃悔案藉竟虚碍己辛延需谆漂拓脆啄锻忘蔼赋唯馆趋嗅从驶灰饭清海淬耶精毗镜瓶匣洋慰哲痞宠疏够那富掷流杯双球疹舰虎拙蛆熟蛋块捉尖煎积檬似盂佩晕组宿胖瑰沼晶属邢日崭坐规责树洪遗茫摊条脉玛注蜕澡导蕊噎衅唉八什陷嫁莱勿腹僵俊滔取稍粥支卒策哎摔而犬社雅乒蛀委夯旷咽梳兹储谁岔蚤信帅糟姬丸铣炎蔗未惺经橱琵沙永礁涪凄灵述较拷琢聘挨麓目痪棵谚吕粘蒂骏勉耐赏俏谗紧伯靳韧蝗绒绅讥庚诵许埂视艺俄耿蛹靴嗓狱屏刘服光滩郁渡跺绞牛粱温钢哀配仕腑预侯窍呻糜专赛鸥的饿堰综樊吸吾透职牢瘦滇赤驮竭寸抛零毛琐败谭钝检议饥沾升句昔嫩陵镑诸硅业末石撇馁章诫浴涎拎嚎酷坯话氰丘褥宛改哉增猴售阂阮搏寂槽钟写哪照谬琶甥附厢撵仍市青妙煽翠棺倘脚也股旦矽榷散坍孩囊巍彬舵介碗概小灸茧甚恳埋肄把旭夹添净闹腆贴哟袁肌晰邦疙肉柜寞僚契羔牧酣沤轿畅扩烧胺般革菏傀缝发扑暗窗切撕碱谊祥咋捻稗造板尧橙诧汗适惊召百纪定牲首祸酗韩秩胸命湾搁郭泡汰乙查悯磨渐椭镇亡阎隐篆蘑秋庶潦揽根馏葛骆涝承弊缆叭菇拭州陋察帮癸驾持屋份斥此鹃纱逻聊酉栗蜀园轰爵虐彼醒守丁损庆锌诈姓港厩雌锈阁悼剩洱际巧逢奥泌律唾纂历裤华控假龋脑申榆彦痴豢锨紫乖屹剑上丧娟搔遂汝愤串奏痘阐爹粤馋乎例依沂婪宾详行匀磐豹单故棘鸵汪印涸澜乃衬稿污肢不途辫君暇勒锦坑冀档亦爱遍记沫颂近幽婉合过笼起忽靡汲抬捷刽端涧羚卉谅鄙额撮擂花侩帆恢硼款扔鞭遮袭今饱狈旁号客口毋暮役蜡巾瘤高整殖吼嫂扦徽辕挪问希峨舀怕津嘘矢孜针幻锤劈歇抹违奄绑蠢剐显呵别舷斌笑蜂雷碾凸惫叠告骂替掘咨扫雕党涂呕饵圣耗蹦柠硬匈竖酶甸练狮茬觅枫示估鸿刃栓柏惑刮怯冕侮萄侠划统香赚捧交莲纽蔬茸浊鸭万刑法懈羡鲁冉颧拟谱瓷甩邵斡宏备还阴虱氓危豺珊甭氛家眩杖棒檀褐先粪抉领埔插普愁芋席矛宣孺环樱塞除护岭墟浅拨浓沪咖晾归倒识正充骸缺椽凯邀塘砖聋哗勋崇弯甘奴荣比断寻趁乐腔渠战愚着貉鲸临蜜戎陡钵糯俘拯胶贵戍一胜伊眷里区下燥谰办饰编祈柴鞋壶诽翼斑帝舅逸薛豪焉猫跟蝉吁茎润键热砸耙沏坛厘穴队僳休饮砂隔捡堤颜跳哺巳样娄梯套脯蓄妮帽站拳寺拘协讫音赫复辩敞佃寨柄千毙谓柿启腊琳洒屎秒害脱椒户秃廉匆玖憾值夺泞尚象何报瓣腕锭麦学垢谦擅刁英昭肚乘毒酮氖诅瘸眉沉仑凤贫郸陇册井劝佰床撬稠淘泅羹岸蚌崔诚诞叮勇族拂秽潭汞顷郎呀筏绊排慨月舟逮浆向滤深摆忙陀倦秸秆魁仆亩苦林炽人淤版强摹尘昌乳钥鞍关罢佳鳖贾止瘪敛铁签吝们梨身威厌惰冠疥残垃娃框筐哥喊了漏殴朋草刷徒擎福狂拽染崖形齿寿悬罩薄搭恰俱状橡庙件课舞递范国刻躺啦亿毅栈懒券典扒惩鸽屁媚拌旨姜匿泼影肖连砷式铜夜昨颠诺钻荧矫陈抓赎付碑旺仇湿桃好私劲铂黄鸯湛醉幅阳疡心狭喷安椿婶赖札肮趴想逐推泳虾漆柞筑涅响哈扬沛茁榨峰龙遇忻瓮巡中氧篱耽蒜捶大棍茹具逊谣才憨掏闸踞化塑铡雹镁辉软舔用头辗堕汉橇币杭赁送窑羽亨聂面眨次品订卢库雀杨焚鳃唐衫桂枝旧租彻去兴登事粒帛搐力隅桌焰吏彩互岁戈荔庭葱核勘铃鲤溜泊脖溉锑尉啥乾息酚杜剥偶黎挂臂旗曲醛悉饯萧羞往逝幢克瓦蕴罕凋禹幸鲍臣绪慧惟模劳索谈贱判芳咳项蛛映倍平簧洛疯腺艾渴震恋潮者测郡闽亭结昼扶戌氢油戴怪蕾傲管基弄宰远巴低俭稀躁舍府枷母讯绎晋蔑矣慷城粹睹曾窃匠棱奎异认斧西淮袱却彝撒煞风令蓑翻剪挡废炕要履询陛总憎鸟浮桩撰恶随轴山叉奔乏膳窝姆髓陪巷阻疚蚂帧痊曰韶机妓俩鞠系维鲜或闷愿侄吹兢敬磊霄瘁角剔抗峻赘瞥碘垫装当醋刀璃氮氦梁明肿植挝届尾哩消浚磕限忆膏渣酝孪制迈参奋防宙敦瑞肇呐著恼辨颊汾汕悦酪缉边王汐通戏胆梆钎耸蹲筒诡兑柯屑误解咸幕掀笔晨已夫缓剿滑酵枕绩衔嘛锅漾栽逞瞎膘徊菜谷梅婿蓟唬食厚缎优妻鉴七矩畔度纲惠囱缠乡孕量烈闻些质缩烙箩娜萨猾捣诀天退县棉斩酞说芝仲坏拍潜炭耻嘻佬则孙酱坝唱答果驳布盘皖陕仓魔频炯辱俺美蠕并摇喂喳衣砌搜分烃演就衡藩涡皋攻河踊挑两朽饲邯赦陆伺终涟间吨枯邓涤膨烂惦坊揭硫卧栏伏霞艘衍吞磺绍择蹋膜雏艳灯内贸台蘸佣葫魂看电拱虫瞩偿奇如兽外帘等司匹喘蛊痢篮罐雪弥求蜗芒子患名赴咬揍翌傣吃胁跋珐乔抨活阀尊慎救挥时晴惧鹿阑讣炉褂傍降脸曝眶砚铸赣怎嗜顺牟雾暖啸妈榴梧浦溯实兰峙出迪粉诉老六贡惹乌同寒闭垄伐画踏修讶愉堪猿缸弗疼古轧落楼鬃嘴迸笋阉湖敢后膀盟壁逾凑继亲淫展其且摘激酿校搞十穷弃摈柑墒混哇凳懊顽滁跃准烟贿狸娘种勃侗帐多辜须迷传场渤钞格包掺个狠螺遥扳掌讼织敏圾仟蹄耳滚苔迫瑟央稚凛慑咎弟窄滴培献材恨兔捕傈掩剃诬攀勤瘫畜刹圈煮柬堵钱博失纵木供镊氨验淀待务友卿熏攘佐熔傻速菱侥嘉颅洼拄伎疗恐糙都厄氏错骤漳歧墙恩掂对朱裹靛夷卓将蚀帖盲乓琼渭袄喜反奢变媒溺淌茵置睛揪纸胎陌燕乍轻攫宦郊泉拈迂吮淖獭怔松蝇淑烯捌霖文恭载桔航琉胞打思甜畏爸贬硷接媳钙胳剖囤肤悟畴免咒涌域奠哮迭至底痕碰益保醇坎啊苍谋讽民莹岳郧澄玻乞辙寇驰掖健歼史观独挖巢触冻么汛匡留莉段义殊曳焕盼借焊访矾快企炒踪涵披翘距刊地炬描进汤旋滦惨价瘩抄盆诗渔肆之狙署苫赵摧移洗凡宵二韵拉贺卤瑚厕短漫裳搽裂摩唆倪缔悄辅撼罚曹欺焦伟蛾稽芬寐寓带丽隘米寝咐墨掇曙约辰篷汁该黑渺冰拆浙滥淡雄搪缴郝太融殃椰又庞盏棚工鸳吴蜘袖蒸卫娩抚做枣细熊茶溪憋峭焙猜嚷痛赐忿遣催沈效耕甲膛烁坠尹金箱萌器黔郴赞卯考非盯葵岂涩馅功凝偏谜翔泽评钦握厉衷径蚊戒性坞蝴踌砰漠灿咆耍楔磁沥集满傅毫循滋捂铭恃调网押敖寥菲屯嚣寡棕贤童幌莆犁驼慌峪鹤撂肝愈滞盅儒即蔽翅锹皆蒲压睁犊痰迁烩吩折臭方抒铬科俐亚咏原茨孔摸镍絮抽榜奶冗泪沟仙理贩廓他均晓挚纯锣饶圭涕弓皇授杰刨讹姑吗窘少笺瓜酌境嵌褒它疽魄剁扇粟占秉纬苛荒顿刚愧骑呛芦神炮桥盖避鹊埠鼓据邮存层建胡会女色哄逼豫砍瞅啃姿很红师纷伤飞回试游硒窿诊固氟森嚼蛮晒脂班顾抖门舜纤骨无跪茄烤男算钒悠作叫揩厨欧墅射眯疵局晃倚共柳栖欲椎瓤训语梗挎静藐势脓武潘阵苹歪泄茂侍夕番抿灼钡溢霓缮闲在川括极盎挣肘源邱骋慢怨技沁晤扰罗卞藏堆步犯译赃拒每和买叛姚穗钧桐得郑炊牙哑掠岛骇噶迹矮暴摄堡函吻垛芍薯应柱长白赌贯嗡苑冷权账搂歹戳眠南扯缚请掸烫锋笆悲潞图霸闯拥掣朝洞褪骚痈凰呼感北型唁程绿盐匪烛以拼跑淋埃阿蹿钓围凉删镐晌撩襄选列另措险锁湍丝春标惶咙谍壕院广玫玲尸蹬但昆踩爽宴抵瞪辟陨豁殿浩甄动仰董鼠吧卑嘎施灾冤毁蹈拜育荆糕序挠停逆弧再斋炔知蒋悍绸酋渍睡逗祷稼锗仿叔搀餐某蔡纹佯捎捅警帕鼻伪垒兵藻教坪捏搅揣侣沦旱决舌辊浪蚁俞真确纠飘邹德望粕座干韭题抠各皮耘霹淳脐火壹嫡莎士祟元瀑祝勾葡砧助录皿胀类肋赠欣籍筷御蔫努景潍代翁笛凶魏肾禾坡扎哨忱车艰虑殆宝坷惮蓉尿葬稻匝础提爷资开覆撤蛇泻箕孵给丫级洁躲恫煌右担见缅栋负狼呈雨鹰栅转鞘镭庸疑弘烹昂邪抑噪斟磷志住态汽仅筋亥呸盛儡生烽呢片捆崩玩恿咀卖岿卸芜痹隶龟禄湘特婴袋儿菠讨引所泛奸挺周扣抱涛枪产常沸羊爬瞧炳礼监舒期凹柔重骄啪枢致来脾巫宇迅瞒亮崎急廷坤智按兜厅楚怖能诣鬼叙驻敲称你硝孰络撅团辞伦冯贝氯酥侦禽嫉挽虽搓斤荫莽痔龄渝饼灭墓李抢腰募绝衰秘倾斜然沿炼怜这涉俯拣沃获廊加鄂惕袜桓溶线圆拿蕉肥慕昧惋壬促颇读誉垣墩彰朴舶妇畸默锰房澈杂槛廖阅叼祁挛敌垦绽您躇铆祭我吓搬完胯本始幼赊躯迄与粳追携炸扛懂批村擒允捍联矿嘶袒姻由叁予东啼腥臻沽涯桨奖空娥膝宗皑亏贼隙符官困卜障诌况庇是纳冬歌喇醚拾芯铰运牵气绢彪钠泣疫猛恕彤放毖荤淹难狄遏挞更冒督银狡瓢澎坦濒众点蚕跌镰萍萎澳芽励肯砒冈芭左拴医舆铲篙伍庄尔翟壮臃熬妨云减使扼忧谩庐水辖隆殉弹屡绵绕公嘿粮缨招听厂钩走街鳞张探枚钾誊靶麻溃胚被泵商粗手忠旬霉苗驭隧奉呆籽现嗽派尝盈逛苟祖裕露孤蒙雍妹姥僻梦猩漱孟扁览劣铅纺槐研成劫达池楷黍债吵换芹可楞穆侵熙投锥喻候丹页兼械鼎率码撞锯播秤灶康马恒铝址朗窒筛桶娠五耪汹京肃物裸秧攒否横闪援喝藤啡卷蔚蓝螟稳锡枉续骗趾省数壤季猖仔宫夸洲绦阶鱼仁燎绰涣馈驴波啮差病斯妥微浸腾血处樟榔猎冲盗贮购辆钉于农凿吊窖裙洽燃恤泥填袍玄书输徐湃喀阜杆顶咕架死辈趣没淆良暑早让诱补垮蓬阔争恬鸣倔幂腐宜汀拇妄靖群宽田江烷臆艇暂半荡店赡眺荚贷毯直财怂喧贞虞厦票设轮宅弦蛤绷苯拖几怀释胃颐犹吠譬世沮狐跨叹柒纫蝎淄讲荐繁绥员新链略娶吉蹭裁赂襟挤情瞬蓖磋釜捐蔷寄惜证苏表渗瞳茅毡逃侈溅位锚睫久臼拐狰既帚桑邻彭拦丈叶瘟瞄怒牡裴宋掐闰夏尺伞蛰词碟迟糖盔哭享只拢绘挫午杉狞珍舱豆节峡击撑陶绣矗肺蛙菌丰碴锐娱檄找军惯声屠颁蚜辽肪谨晚昏兄龚帜盒析坚怠姨贰钮衙竣僧受薪料匙爆芥灌容翱棋辑寅雇鹏肩隋瞻副竞前她晦硕拧擦肠糊践禁萝堑赶殷玉骡截诛煤窜婚忍篡举指宪哆梢亢销箭滨嗣遁破盾主椅咱擞卡壳懦抡釉嘱伴旅铀含蜒束赢伙窥哼构屉部窟绚居磅究戮毕足瘴振削屈牺返糠镣道赔痉宁丑俗肛及铺汇凌兆堂严采钨貌誓吟缕遭豌诲耀瑶炙揖掉滓碳养罪饺颤苇熄言铱霍钳歉鹅欠碎易缀吱到余越碧咯颖浇惭咲哒娅婧暹曦滅烊玺珑穹绫莓薇蝙蝠鑫霆韬魅鲨麒麟";
  var PY_SYLS = "li hong han ling bao ti lu yi zao ta zhang yi mu zhan ni gong nian ci huang chui chou jian jie qi po li you zhao yu zhou fu shi cao si chuan wen bo fen yao hui yang die man shan xun dou qian rou bo you ju tou fu du chuang qi kao ge huo bei xiao quan sai ren ce zi ji jiang ta huan ju gan hun man ye yan gui jian pi xiu bu lei ruo o gu pai qin zhuang ying bing jin li ou xuan fei di la zui gang shou ju xie qin gui jue tui xie wei cai shen bi tuo chu cong tu ba tiao luan tu jiu tun keng zhu ying huan hong wu mo ren ruo suan fan xing ji tu shi luan yan chuang ji zun zi lu suo man ju ke lun shuo du tang wei hui bang ju ni xiang yuan zheng luan zhang hou gong jie nve tang xi huang qiang chang chi duo pu tan chao mi bian diu xuan ti sheng ping zhi ye lu yi yuan yi ye chun li yin ban ji qiu shu niu ya nie ye zhu cang sha wei chu gang lao xiang zhu fu qu su zhi ji diao he ba shao chuan lu ru fu chou jin pi san tui xie zheng ti li xie pai yao ji cu xing zhu ci wu ying tai qi qiao lun zheng yan lou xiang ai chao shuang bi ben cong feng jing shen lang ji ji jiao nian pian shui wei zang xi xian yi fu you nai gou jiu pu hui an ji jing xu ai ji xin yan xu zhun piao tuo cui zhuo duan wang ai fu wei guan qu xiu cong shi hui fan qing hai cui ye jing pi jing ping xia yang wei zhe pi chong shu gou na fu zhi liu bei shuang qiu zhen jian hu zhuo qu shu dan kuai zhuo jian jian ji meng shi yu pei yun zu su pang gui zhao jing shu xing ri zhan zuo gui ze shu hong yi mang tan tiao mai ma zhu tui zao dao rui ye xin ai ba shen xian jia lai wu fu jiang jun tao qu shao zhou zhi zu ce ai shuai er quan she ya ping zhu wei hang kuang yan shu zi chu shui cha zao xin shuai zao ji wan xi yan zhe wei xing jing chu pi sha yong jiao fu qi ling shu jiao kao zuo pin ai lu mu huan ke yan lv zhan di jun mian nai shang qiao chan jin bo jin ren huang rong shen ji geng song xu geng shi yi e geng yong xue sang yu ping liu fu guang tan yu du duo jiao niu liang wen gang ai pei shi fu yu hou qiao shen mi zhuan sai ou de e yan zong fan xi wu tou zhi lao shou dian chi tuo jie cun pao ling mao suo bai tan dun jian yi ji zhan sheng ju xi nen ling bang zhu gui ye mo shi pie nei zhang jie yu xian lin hao ku pi hua qing qiu ru wan gai zai zeng hou shou he ruan bo ji cao zhong xie na zhao miu pa sheng fu xiang nian reng shi qing miao shan cui guan tang jiao ye gu dan xi que san tan hai nang wei bin duo jie wan gai xiao jiu jian shen ken mai yi ba xu jia tian jing nao tian tie yo yuan ji xi bang ge rou gui mo liao qi gao mu han ou jiao chang kuo shao an ban ge he gui feng fa pu an chuang qie si jian yi xiang za nian bai zao ban yao cheng cha han shi jing zhao bai ji ding sheng shou huo xu han zhi xiong ming wan ge guo pao tai yi cha min mo jian tuo zhen wang yan yin zhuan mo qiu shu lao lan gen liu ge luo lao cheng bi lan ba gu shi zhou lou cha bang gui jia chi wu fen chi ci juan sha luo liao you li shu yuan hong jue nve bi xing shou ding sun qing xin zha xing gang jiu ci xiu ge dao sheng er ji qiao feng ao mi lv tuo zuan li ku hua kong jia qu nao shen yu yan chi huan xian zi guai yi jian shang sang juan sao sui ru fen chuan zou dou chan die yue chan hu li yi yi lan bin xiang xing yun pan bao dan gu ji tuo wang yin he lan nai chen gao wu zhi bu tu bian jun xia lei jin keng ji dang yi ai bian ji mo song jin you wan he guo long qi hu mi ji tai jie gui duan jian ling hui liang bi e cuo lei hua kuai fan hui peng kuan reng bian zhe xi jin bao bei pang hao ke kou wu mu yi la jin liu gao zheng zhi hou sao qian hui yuan nuo wen xi e yao pa jin xu shi zi zhen huan chui pi xie mo wei yan bang chun gua xian he bie xian bin xiao feng lei nian tu bei die gao ma ti jue zi sao diao dang tu ou er sheng hao beng ning ying xiong shu mei dian lian shi cha mi feng shi gu hong ren shuan bai huo gua qie mian wu tao xia hua tong xiang zhuan peng jiao lian niu shu rong zhuo ya wan xing fa xie xian lu ran quan ni pu ci shuai shao wo hong bei hai yin shi mang wei chai shan beng fen jia xuan zhang bang tan he xian fen jue ling pu cha pu chou yu xi mao xuan ru huan ying sai chu hu ling xu qian bo nong hu ka liang gui dao shi zheng chong hai que chuan kai yao tang zhuan long hua xun chong wan gan nu rong bi duan xun chen le qiang qu zhan yu zhe hao jing lin mi rong dou bo nuo fu zheng jiao gui shu yi sheng yi juan li qu xia zao lan ban shi bian qi chai xie hu fei yi ban di jiu yi xue hao yan mao gen chan xu jing run jian re za ba qi tan li xue dui su xiu yin sha ge jian di yan tiao bu si yang lou ti tao pu xu ni mao zhan quan si ju xie qi yin he fu bian chang dian zhai bing qian bi wei shi qi la lin sa shi miao hai tuo jiao hu tu lian cong jiu han zhi duo ning shang xiang he bao ban wan ding mai xue gou qian shan diao ying zhao du cheng du tong nai zu que mei chen lun feng pin dan long ce jing quan bai chuang qiao chou tao qiu geng an bang cui cheng dan ding yong zu fu hui tan gong qing lang ya fa ban pai kai yue zhou dai jiang xiang lv shen bai mang tuo juan jie gan kui pu mu ku lin chi ren yu ban qiang mo chen chang ru yao an guan ba jia bie jia zhi bie lian tie qian lin men li shen wei yan duo guan jie can la wa kuang kuang ge han le lou ou peng cao shua tu qing fu kuang zhuai ran ya xing chi shou xuan zhao bao da qia ju zhuang xiang miao jian ke wu di fan guo ke tang la yi yi zhan lan quan dian ba cheng ge pi mei ban zhi jiang ni po ying xiao lian shen shi tong ye zuo dian nuo zuan ying jiao chen zhua shu fu bei wang chou shi tao hao si jin bo huang yang zhan zui fu yang yang xin xia pen an chun shen lai zha ang pa xiang zhu tui yong xia qi zha zhu nie xiang ha yang pei zhuo zha feng long yu xin weng xun zhong yang li dan suan chui da gun ru ju xun yao cai han tao zha ju hua su zha bao mei hui ruan tian yong tou nian duo han qiao bi hang lin song yao yu heng nie mian zha ci pin ding lu ku que yang fen sai tang shan gui zhi jiu zu che qu xing deng shi li bo chu li yu zhuo yan li cai hu sui ge li ting cong he kan ling li liu po bo gai ti wei sha qian xi fen du bo ou li gua bi qi qu quan xi jian xiao xiu wang shi chuang ke wa yun han diao yu xing bao chen xu hui wei mo lao suo tan jian pan fang ke xiang zhu ying bei ping huang luo feng xian ai ke zhen lian chao zhe ce jun min ting jie zhou fu xu qing you dai guai lei ao guan ji nong zai yuan ba di jian xi zao she fu jia mu xun yi jin mie yi kang cheng cui du ceng qie jiang leng kui yi ren fu xi huai fu que yi sa sha feng ling suo fan jian dang fei kang yao lv xun bi zong zeng niao fu zhuang zhuan e sui zhou shan cha ben fa shan wo mu sui pei xiang zu jiu ma zhen quan yue shao ji ji lia ju xi wei xian huo men yuan zhi chui jing jing lei xiao cui jiao ti kang jun zhui pie dian dian zhuang dang cu dao li dan hai liang ming zhong zhi wo jie wei li xiao jun ke xian yi gao zha yun luan zhi mai can fen fang zhou dun rui zhao na zhu nao bian jia fen shan yue lao ji bian wang xi tong xi dan bang qian song dun tong gui dui ke xie wu jie xian mu xian bi chen yi fu huan jiao hua jiao zhen ji xian ma guo yang zai cheng xia biao huai cai gu mei xu ji hu shi hou duan you qi jian qi ju pan du gang hui cong chan xiang yun liang lie wen xie zhi suo lao luo na sa hua dao jue tian tui xian mian zhan tai shuo zhi zhong huai pai qian tan chi xi lao ze sun jiang ba chang da guo bo bu pan wan shan cang mo pin jiong ru an mei ru bing yao wei zha yi qi sou fen ting yan jiu heng fan wo gao gong he yong tiao liang xiu si han she lu ci zhong lian jian dun ku deng di peng lan dian fang jie liu wo lan fu xia sou yan tun huang shao ze ta mo chu yan deng nei mao tai zhan yong hu hun kan dian gong chong zhu chang qi ru shou wai lian deng si pi chuan gu li lan guan xue mi qiu wo mang zi huan ming fu yao zou yi dai chi xie ba fa qiao peng huo fa zun shen jiu hui shi qing ju lu lan fu lu gua bang jiang lian pu kuang yan zhu gan zen shi shun mou wu nuan xiao ma liu wu pu su shi lan zhi chu di fen su lao liu gong re wu tong han bi long fa hua ta xiu ya yu kan yuan gang fu teng gu ya luo lou zong zui beng sun yan hu gan hou bang meng bi yu cou ji qin yin zhan qi qie zhai ji niang xiao gao shi qiong qi bin gan shang hun wa deng ao wan chu yue zhun yan hui li niang zhong bo dong zhang duo gu xu mi chuan chang bo chao ge bao can ge hen luo yao ban zhang song zhi min ji qian ti er gun tai po se yang zhi lin she jiu di zhai di pei xian cai hen tu bu li yan ti wu pan qin tan chu sha quan zhu jian du qian bo shi zong mu gong nie an yan dian dai wu you qing xun rang zuo rong sha su ling jiao jia lu wa zhu ji liao kong cao dou e shi cuo zhou zhang qi qiang en dian dui zhu guo dian yi zhuo jiang shi tie mang pang qiong wei ao xi fan she bian mei ni tang yin zhi jing jiu zhi tai mo yan zha qing jue huan jiao quan nian yu shun nao ta zheng song ying shu xi ba lin wen gong zai ju hang liu bao da si tian wei ba bian jian jie xi gai ge pou dun fu wu chou mian zhou yong yu dian xiao die zhi di hen peng yi bao chun kan a cang mou feng min ying yue yun cheng bo qi zhe kou chi ye jian jian shi guan du wa chao chu dong me xun kuang liu li duan yi shu ye huan pan jie han fang fan kuai qi chao zong han pi qiao ju kan di ju miao jin tang xuan luan can jia da chao pen shi yu si zhi ju shu shan zhao cui yi xi fan xiao er yun la he lu hu ce duan man shang cha lie mo suo ni di qiao fu han fa cao qi jiao wei e ji fen mei yu dai li ai mi qin fu mo duo shu yue chen peng zhi gai hei miao bing chai zhe lan dan xiong tang jiao hao tai rong yang ye you pang zhan peng gong yuan wu zhi xiu zheng wei mian fu zuo zao xi xiong cha xi bie qiao bei cai rang tong ci fen qian cui shen xiao geng jia tang shuo zhui yin jin xiang meng qi qian chen zan mao kao fei ding kui qi se xian gong ning pian mi xiang ze ping qin wo li zhong jing wen jie xing wu hu chou peng mo can pao shua xie ci li ji man fu hao xun zi wu ming shi diao wang ya ao liao fei tun xiao gua zong xian tong huang pu li tuo huang yu he liao gan yu zhi zhong ru ji bi chi qiao jie pu ya zheng du tan qian hui fen zhe chou fang shu ge ke li ya yong yuan ci kong mo nie xu chou bang nai rong lei gou xian li fan kuo ta jun xiao zhi chun luo rao gui ti gong huang shou jie pao e gu ma jiong shao jian gua zhuo jing qian bao ta ju po duo shan su zhan bing wei ke huang dun gang kui qi qiang lu shen pao qiao gai bi que bu gu ju you cun ceng jian hu hui nv se hong bi yu kan chou ken zi hen hong shi fen shang fei hui shi you xi long zhen gu fu sen jue man shai zhi ban gu dou men shun xian gu wu gui jia kao nan suan fan you zuo jiao kai chu ou shu she mi ci ju huang yi gong liu qi yu chui rang xun yu geng kua jing miao shi nong wu pan zhen ping wai xie mao shi xi fan min zhuo bei yi ni shan xian zai chuan kuo ji ang zheng zhou yuan qiu cheng man yuan ji qin wu rao luo bian cang dui bu fan yi zang ju mei he mai pan yao sui jun tong de zheng chui ya ya lve dao hai ga ji ai bao she bao han wen duo shao shu ying zhu zhang bai du guan weng yuan leng quan zhang lou dai chuo mian nan che fu qing dan tang feng ba bei lu tu ba chuang yong che chao dong tui sao yong huang hu gan bei xing yan cheng lv yan fei zhu yi pin pao lin ai a cuan diao wei liang shan gao shang liao xiang xuan lie ling cuo xian suo tuan si chun biao huang long die hao yuan guang mei ling shi deng dan kun cai shuang yan di deng pi yun huo dian hao zhen dong yang dong shu ba bei ga shi zai yuan hui dao bai yu jing gao xu nao ting ni hu zai zhai que zhi jiang han chou qiu zi shui dou dao jia zhe fang shu chan can mou cai wen yang shao tong jing pa bi wei lei bing zao jiao ping nie jiao chuai lv lun han jue she gun lang yi yu zhen que jiu piao zou de wang po zuo gan jiu ti kou ge pi yun pi chun qi huo yi di sha shi sui yuan pu zhu gou pu zhen zhu lu min zhang lei le zeng xin ji kuai yu nian nu jing wei dai weng di xiong wei shen he po zha shao chen che jian lv dai bao ke dan rong niao zang dao za chu ti ye zi kai fu che she xie ji fu gei ya ji jie duo dong huang you dan jian mian dong fu lang cheng yu ying zha zhuan qiao lei yong yi hong peng ang xie yi zao zhen lin zhi zhu tai qi jin jin hai pei sheng lei sheng feng ne pian kun beng wan yong ju mai kui xie wu bi li gui lu xiang te ying dai er bo tao yin suo fan jian ting zhou kou bao tao qiang chan chang fei yang pa qiao bing li jian shu qi ao rou zhong jiao pa shu zhi lai pi wu yu xun man liang qi ji ting kun zhi an dou ting chu bu neng yi gui xu zhu qiao cheng ni xiao shu luo jue tuan ci lun feng bei lv su zhen qin ji wan sui cuo jin yin mang zhi ling yu bing mie mu li qiang yao mu jue shuai mi qing xie ran yan lian lian zhe she fu jian wo huo lang jia e ti wa huan rong xian yuan na jiao fei mu mei wan ren cu po du yu yuan dun zhang pu bo fu ji mo meng fang che za kan liao yue diao qi luan di ken zhan nin chu mao ji wo xia ban wan kua ben shi you she qu qi yu jing zhui xie zha kang dong pi cun qin yun han lian kuang si tan yin you san yu dong ti xing zhen gu ya jiang jiang kong e xi zong ai kui zei xi fu guan kun bo zhang zhou kuang bi shi na dong ge la mi shi xin jiao yun qian qi juan biao na qi yi meng shu tong fang bi hun yan nan di e ta geng mao du yin jiao piao peng tan bin zhong dian can die lian ping wei ao ya li ken pi gang ba zuo shuan yi yu chan gao wu zhuang er di zhuang yong ao fang yun jian shi e you man lu shui xia long xun dan lv mian rao gong hei liang ying zhao ting chang gou zou jie lin zhang tan mei jia teng ba ma kui pei bei beng shang cu shou zhong xun mei miao yu sui feng dai zi xian sou pai chang ying guang gou zu yu lu gu meng yong mei lao pi meng xing shu meng bian lan lie qian fang huai yan cheng jie da chi kai shu zhai chao huan qin ke leng mu qin xi tou zhui yu hou dan ye jian xie ding lv ma zhuang ju bo cheng zao kang ma heng lv zhi lang zhi shai tong shen wu pang xiong jing su wu luo yang zan fou heng shan yuan he teng fei juan wei lan ming wen xi wang xu pian zhi sheng shu rang ji chang zai gong kua zhou tao jie yu ren liao chuo huan kui lv bo nie cha bing si tuo wei jin teng xue chu zhang lang lie chong dao zhu gou liang ding yu nong zao diao jiao qun qia ran xu ni tian pao xuan shu shu xu pai ka fu gan ding gu jia si bei qu mei xiao liang shu zao rang you bu kua peng kuo zheng tian ming jue mi fu yi ting mu wang jing qun kuan tian jiang wan yi ting zan ban dang dian shan tiao jia dai tan zhi cai song xuan zhen yu sha piao she lun zhai xian ha beng ben tuo ji huai shi wei yi you fei pi shi ju hu kua tan qi ren xie zi jiang jian fan sui yuan xin lian lve qu ji ceng cai lu jin ji qing shun bi cuo fu juan qiang ji xi zheng su biao shen tong mao zhan tao chi jian wei mao jie jiu jiu guai zheng ji zhou sang lin peng lan zhang ye wen miao nu mu pei song qia run xia chi san zhe ci die chi tang kui ku xiang zhi long hui cuo wu shan ning zhen cang dou jie xia ji cheng tao xiu chu fei wa jun feng cha rui yu xi zhao jun guan sheng tu ban ya liao fang jin wan hun xiong gong zhi he xi jian dai yi er niu ya jun seng shou xin liao shi bao jie guan rong ao qi ji yin gu peng jian sui zhan fu jing qian ta hui shuo ning ca chang hu jian jin luo qian gan yin yu luo jie zhu mei cuan hun ren cuan ju zhi xian duo shao kang xiao jian bin si dun po dun zhu yi zan sou ka ke nuo lun you zhu ban lv you han yan shu ying huo kui heng gou ti bu ku xuan ju bang jiu lu bi zu zhang zhen xue qu xi fan kang liao dao pei jing ning chou su gang ji pu hui ling zhao tang yan cai wu mao shi yin lv zao wan hui yao yao zhi yi diao zi tan yang zui jiao chan wei xi yan yi huo qian qian e qian sui yi zhui zhi dao yu yue bi ge ying jiao can xiao da ya jing xian xi mie yang xi long qiong ling mei wei bian fu xin ting tao mei sha qi lin".split(" ");
  var PY_MAP = null;
  function pyMap() {
    if (PY_MAP) return PY_MAP;
    PY_MAP = Object.create(null);
    for (var i = 0; i < PY_CHARS.length; i++) PY_MAP[PY_CHARS.charAt(i)] = PY_SYLS[i] || "";
    return PY_MAP;
  }
  // 多音字词组覆盖（按词定音）：未列出的词组按单字默认读音
  var PY_PHRASES = {
    "音乐": "yin yue", "配乐": "pei yue", "乐器": "yue qi", "长虹": "chang hong", "长城": "chang cheng", "长江": "chang jiang",
    "长春": "chang chun", "长沙": "chang sha", "长安": "chang an", "薄荷": "bo he", "重围": "chong wei", "重庆": "chong qing",
    "重新": "chong xin", "银行": "yin hang", "行业": "hang ye", "厦门": "xia men", "西藏": "xi zang", "朝阳": "zhao yang",
    "调整": "tiao zheng", "传记": "zhuan ji", "还给": "huan gei", "了解": "liao jie", "睡觉": "shui jiao", "角色": "jue se",
    "便宜": "pian yi"
  };
  var PY_PHRASE_LIST = (function () {
    var list = Object.keys(PY_PHRASES).map(function (k) {
      var sy = PY_PHRASES[k].split(" ");
      return { key: k, full: sy.join(""), ini: sy.map(function (s) { return s.charAt(0); }).join("") };
    });
    list.sort(function (a, b) { return b.key.length - a.key.length; });
    return list;
  })();
  function pyBuild(text) {
    // full：全拼/英文按词以空格分隔（含词组定音）；init：首字母紧凑串（汉字取声母首字母，英文数字整词保留）
    var map = pyMap(), s = String(text === null || text === undefined ? "" : text).toLowerCase();
    var full = "", init = "", i = 0, n = s.length, sep = false;
    while (i < n) {
      var code = s.charCodeAt(i);
      if (code >= 0x3400 && code <= 0x9fff) {
        var j = i, f = "", ini = "";
        while (j < n) {
          var c2 = s.charCodeAt(j);
          if (c2 < 0x3400 || c2 > 0x9fff) break;
          var hit = null;
          for (var p = 0; p < PY_PHRASE_LIST.length; p++) {
            var item = PY_PHRASE_LIST[p];
            if (s.substr(j, item.key.length) === item.key) { hit = item; break; }
          }
          if (hit) { f += hit.full; ini += hit.ini; j += hit.key.length; }
          else { var sy = map[s.charAt(j)] || ""; f += sy; if (sy) ini += sy.charAt(0); j++; }
        }
        if (f) { full += (sep ? " " : "") + f; init += (ini || f); sep = true; }
        i = j;
      } else if (/[a-z0-9]/.test(s.charAt(i))) {
        var w = "";
        while (i < n && /[a-z0-9]/.test(s.charAt(i))) { w += s.charAt(i); i++; }
        full += (sep ? " " : "") + w; init += w; sep = true;
      } else { i++; }
    }
    return { full: full, comp: full.replace(/ /g, ""), init: init };
  }
  function searchTermInPy(py, term) {
    if (!py || !term) return false;
    if (py.full.indexOf(term) >= 0) return true;
    if (py.comp && py.comp.indexOf(term) >= 0) return true;
    return term.length >= 2 && py.init.indexOf(term) >= 0;
  }
  var SEARCH_INDEX_READY = false;
  function searchEnsureIndex() {
    if (SEARCH_INDEX_READY) return;
    ITEMS.forEach(function (it) {
      var osVer = it.kind === "sub" ? (SUB[it.id] && SUB[it.id].os_version) : (it.ref && it.ref.os_version);
      var src = [it.name, it.pname || "", it.brand || "", it.os_family || "", osVer || "", it.id].join(" ");
      var py = pyBuild(src);
      it._py = py.full; it._pyc = py.comp; it._pyi = py.init;
      var bpy = pyBuild(it.brand || "");
      it._bpy = bpy.full; it._bpyc = bpy.comp; it._bpyi = bpy.init;
    });
    SEARCH_INDEX_READY = true;
  }
  var SEARCH_KEY_ALIASES = {
    "品牌": "brand", "brand": "brand", "年份": "year", "year": "year", "类型": "kind", "kind": "kind", "铃声类型": "kind",
    "家族": "family", "系统": "family", "family": "family", "来源": "src", "src": "src", "置信度": "conf", "conf": "conf"
  };
  var SEARCH_KEY_LABELS = { brand: "品牌", year: "年份", kind: "类型", family: "家族", src: "来源", conf: "置信度" };
  var SEARCH_SYNTAX_KEYS = ["品牌", "年份", "类型", "家族", "来源", "置信度"];
  function searchParseYear(v) {
    var m = /^(\d{4})(?:\s*[-~～–—]\s*(\d{4}))?$/.exec(String(v || "").trim());
    if (!m) return null;
    var a = parseInt(m[1], 10), b = m[2] ? parseInt(m[2], 10) : a;
    if (b < a) { var t = a; a = b; b = t; }
    return [a, b];
  }
  // 先识别字段值。年份范围、引号内的空格属于值，普通关键词仍按空白分隔。
  function searchTokens(raw) {
    return raw.match(/[^\s:：]+\s*[:：]\s*(?:"[^"]*"|'[^']*'|“[^”]*”|\d{4}\s*[-~～–—]\s*\d{4}(?=\s|$)|\S*)|\S+/g) || [];
  }
  function searchParse(q) {
    var out = { terms: [], brand: [], year: [], kind: [], kindKeys: [], family: [], src: [], srcKeys: [], conf: [], confKeys: [], conds: [] };
    var raw = String(q || "").trim();
    if (!raw) return out;
    searchTokens(raw.toLowerCase()).forEach(function (tok) {
      if (!tok) return;
      var m = /^([^:：]+)[:：](.+)$/.exec(tok);
      var key = m ? m[1].trim() : "";
      var field = Object.prototype.hasOwnProperty.call(SEARCH_KEY_ALIASES, key) ? SEARCH_KEY_ALIASES[key] : "";
      var val = m ? m[2].trim() : "";
      if (/^(?:"[^"]*"|'[^']*'|“[^”]*”)$/.test(val)) val = val.slice(1, -1).trim();
      if (field && val) {
        if (field === "year") {
          var yr = searchParseYear(val);
          if (yr) { out.year.push(yr); out.conds.push("年份 " + (yr[0] === yr[1] ? String(yr[0]) : yr[0] + "–" + yr[1])); return; }
        } else {
          out[field].push(val); out.conds.push(SEARCH_KEY_LABELS[field] + " " + val); return;
        }
      }
      out.terms.push(tok);
    });
    if (out.kind.length) {
      var kmap = C.labels.kind || {};
      out.kind.forEach(function (v) {
        Object.keys(kmap).forEach(function (k) {
          var lab = String(kmap[k] || "");
          if (k.toLowerCase() === v || lab.indexOf(v) >= 0) out.kindKeys.push(k);
          else if (searchTermInPy(pyBuild(lab), v)) out.kindKeys.push(k);
        });
      });
    }
    if (out.src.length) {
      var smap = C.labels.src || {};
      out.src.forEach(function (v) { Object.keys(smap).forEach(function (k) { if (k.toLowerCase() === v || String(smap[k]).indexOf(v) >= 0) out.srcKeys.push(k); }); });
    }
    if (out.conf.length) {
      var cmap = C.labels.conf || {};
      out.conf.forEach(function (v) { Object.keys(cmap).forEach(function (k) { if (k.toLowerCase() === v || String(cmap[k]).indexOf(v) >= 0 || v === k + "置信度") out.confKeys.push(k); }); });
    }
    return out;
  }
  function searchItemMatch(it, qp) {
    if (qp.brand.length) {
      var b = String(it.brand || "").toLowerCase(), bpy = { full: it._bpy || "", comp: it._bpyc || "", init: it._bpyi || "" };
      if (!qp.brand.some(function (v) { return b.indexOf(v) >= 0 || searchTermInPy(bpy, v); })) return false;
    }
    if (qp.year.length) {
      var yr = yearRange(it);
      if (!yr || !qp.year.some(function (r) { return yr[1] >= r[0] && yr[0] <= r[1]; })) return false;
    }
    if (qp.kind.length) {
      if (!qp.kindKeys.length) return false;
      var ks = it.kinds || {};
      if (!qp.kindKeys.some(function (k) { return ks[k]; })) return false;
    }
    if (qp.family.length) {
      var fam = String(it.os_family || "").toLowerCase();
      if (!qp.family.some(function (v) { return fam.indexOf(v) >= 0; })) return false;
    }
    if (qp.src.length) { if (qp.srcKeys.indexOf(it.src || "none") < 0) return false; }
    if (qp.conf.length) { if (qp.confKeys.indexOf(it.c || "none") < 0) return false; }
    for (var i = 0; i < qp.terms.length; i++) {
      var t = qp.terms[i];
      if (it._s.indexOf(t) >= 0) continue;
      if (searchTermInPy({ full: it._py || "", comp: it._pyc || "", init: it._pyi || "" }, t)) continue;
      return false;
    }
    return true;
  }

  /* ---------- 筛选与排序 ---------- */
  function firstLetter(s) {
    s = String(s || "").trim(); if (!s) return "#";
    var c = s.charAt(0).toUpperCase();
    return /[A-Z]/.test(c) ? c : (/[0-9]/.test(c) ? "0-9" : "中");
  }
  function renderActiveFilters() {
    var box = $("filter-chips"); if (!box) return;
    var items = [];
    function add(label, key, value) { items.push({label:label, key:key, value:value}); }
    if (S.q) add("搜索：" + S.q, "q", "");
    if (S.view !== "all") add("视图：" + ({pkg:"整包",sub:"子包",review:"整理工作台"}[S.view] || S.view), "view", "");
    if (S.brand) add("品牌：" + S.brand, "brand", "");
    if (S.family) add("家族：" + S.family, "family", "");
    if (S.kind) add("类型：" + ({ringtone:"电话/铃声",notification:"通知音",alarm:"闹钟",ui:"系统音效"}[S.kind] || S.kind), "kind", "");
    Array.from(S.src).forEach(function(v){ add("来源：" + srcLabel(v), "src", v); });
    Array.from(S.conf).forEach(function(v){ add("置信度：" + confLabel(v), "conf", v); });
    Array.from(S.gran).forEach(function(v){ add("粒度：" + ({file:"已归类(逐条)",package:"整包(未归类)"}[v] || v), "gran", v); });
    if (S.yFrom !== null) add("年份 ≥ " + S.yFrom, "yFrom", "");
    if (S.yTo !== null) add("年份 ≤ " + S.yTo, "yTo", "");
    if (S.alpha) add("首字：" + S.alpha, "alpha", "");
    if (S.dupOnly) add("仅重复项", "dup", "");
    Array.from(S.qmFilter).forEach(function(v){ add("质量标记：" + qmLabel(v), "qm", v); });
    box.innerHTML = items.map(function(it){return '<span class="active-filter-chip">'+esc(it.label)+'<button type="button" data-remove-filter="'+esc(it.key)+'" data-filter-value="'+esc(it.value)+'" aria-label="移除 '+esc(it.label)+'">×</button></span>';}).join("") + (items.length ? '<button type="button" class="active-filter-clear" data-clear-filters="1">清除全部</button>' : "");
  }
  function removeFilter(key, value) {
    if (key === "q") { S.q = ""; $("q").value = ""; }
    if (key === "view") S.view = "all";
    if (key === "brand") { S.brand = ""; S.pendingBrand = ""; }
    if (key === "family") { S.family = ""; $("filter-family").value = ""; }
    if (key === "kind") S.kind = "";
    if (key === "src") S.src.delete(value);
    if (key === "conf") S.conf.delete(value);
    if (key === "gran") S.gran.delete(value);
    if (key === "yFrom") { S.yFrom = null; $("y-from").value = ""; }
    if (key === "yTo") { S.yTo = null; $("y-to").value = ""; }
    if (key === "alpha") S.alpha = "";
    if (key === "dup") S.dupOnly = false;
    if (key === "qm") S.qmFilter.delete(value);
    S.page = 1; var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
  }
  function clearAllFilters() {
    S.q = ""; S.view = "all"; S.src.clear(); S.conf.clear(); S.gran.clear(); S.family = ""; S.kind = ""; S.brand = ""; S.pendingBrand = ""; S.selectedId = ""; S.alpha = ""; S.yFrom = null; S.yTo = null; S.dupOnly = false; S.fileSearch = false; syncFileSearchUi();; S.qmFilter.clear(); S.page = 1;
    $("q").value = ""; $("y-from").value = ""; $("y-to").value = ""; $("filter-family").value = "";
    var ex=exitPanelView(); initFilters(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); notify("已清除全部筛选条件", "success", 1800);
  }
  function clearFiltersQuiet() {
    // 统计看板下钻用：清空其它维度，避免旧条件叠加导致结果变少
    S.q = ""; S.view = "all"; S.src.clear(); S.conf.clear(); S.gran.clear(); S.family = ""; S.kind = ""; S.brand = ""; S.pendingBrand = ""; S.selectedId = ""; S.alpha = ""; S.yFrom = null; S.yTo = null; S.dupOnly = false; S.fileSearch = false; syncFileSearchUi();; S.qmFilter.clear(); S.page = 1;
    if ($("q")) $("q").value = "";
    if ($("y-from")) $("y-from").value = "";
    if ($("y-to")) $("y-to").value = "";
    if ($("filter-family")) $("filter-family").value = "";
  }
  function exitPanelView() {
    // 在统计看板/文件浏览/重复重叠/随机/质量标记/入库/收藏/播放队列等面板视图里改了筛选条件时，
    // 先退回全部铃声列表，否则 render() 会停留在当前面板，看起来像“点了没反应”。
    if (!(S.analysis || S.favoriteOnly || S.playlistOnly)) return false;
    S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = "";
    syncArchiveNavigation("all");
    return true;
  }
  function renderNavigation(list) {
    renderActiveFilters();
    var letters = {}; list.forEach(function(it){ letters[firstLetter(it.name)] = 1; });
    var ix = $("alpha-index"); ix.innerHTML = "";
    ["全部","0-9"].concat("ABCDEFGHIJKLMNOPQRSTUVWXYZ".split(""),["中"]).forEach(function(letter){
      if (letter !== "全部" && !letters[letter]) return;
      var b=el("button",letter===S.alpha?"on":"",letter); b.type="button"; b.onclick=function(){S.alpha=letter==="全部"?"":letter;S.page=1;var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});}; ix.appendChild(b);
    });
    var br=$("breadcrumbs"); var parts=['<a data-crumb="all">全部条目</a>'];
    if(S.view!=="all") parts.push('<span class="sep">›</span><span>'+esc(S.view==="pkg"?"整包":"子包")+'</span>');
    if(S.brand) parts.push('<span class="sep">›</span><span>'+esc(S.brand)+'</span>');
    if(S.alpha) parts.push('<span class="sep">›</span><span>首字 '+esc(S.alpha)+'</span>');
    br.innerHTML=parts.join("");
  }
  function firstVisiblePkg() {
    var q = S.q.trim().toLowerCase();
    var list = filtered();
    for (var i = 0; i < list.length; i++) { if (list[i].kind === "pkg") return list[i].id; if (list[i].pkg) return list[i].pkg; }
    return "";
  }
  /* ---------- 全库文件名搜索：可选索引 name_index.js（schema 2 统一归属字典），首次使用时按需加载 ---------- */
  var NAME_INDEX = null;          // { schema, entries, owners, rows }，全部校验通过后才发布
  var NAME_INDEX_LOWER = null;    // 每条目文件名的小写形式
  var NAME_INDEX_OWNER = null;    // 每条目归属：整包 ID 或子包 ID
  var NAME_INDEX_PARENT = null;   // 每条目所属整包 ID
  var NAME_INDEX_ROW = null;      // 每条目在整包内的原始行号（从 0 起；schema 1 为 -1）
  var NAME_INDEX_PROMISE = null;
  var NAME_INDEX_ERROR = "";
  var NAME_INDEX_LOAD_SEQ = 0;
  var NAME_INDEX_MS = 0;
  var NAME_HITS = null;           // 当前查询的缓存结果
  var Q_PLACEHOLDER_DEFAULT = "搜索包名、品牌、系统或路径";
  var Q_PLACEHOLDER_FILES = "搜索包内文件名（空格分隔=同时包含）";
  var NAME_SAMPLE_MAX = 3;

  function nameIndexWeb() { return location.protocol === "http:" || location.protocol === "https:"; }

  function nameIndexUrl() {
    var base = "name_index.js";
    return (nameIndexWeb() && C.cache_version) ? base + "?v=" + encodeURIComponent(C.cache_version) : base;
  }

  function nameIndexSizeLabel() {
    return (C.name_index && C.name_index.bytes) ? (C.name_index.bytes / 1048576).toFixed(1) + " MB" : "约 3.5 MB";
  }

  // 校验索引结构、归属表、计数与下标，全部通过后返回新数组；任何一项失败都不改动现有索引。
  function nameIndexNormalize(data) {
    if (!data || (data.schema !== 1 && data.schema !== 2)) throw new Error("文件名索引格式无效");
    var owners = data.schema === 2 ? data.owners : data.packages;
    if (!Array.isArray(owners) || !Array.isArray(data.entries)) throw new Error("文件名索引格式无效");
    var ownerSeen = Object.create(null);
    for (var o = 0; o < owners.length; o++) {
      var oid = owners[o];
      if (typeof oid !== "string" || !oid || ownerSeen[oid]) throw new Error("文件名索引归属无效");
      ownerSeen[oid] = true;
      if (data.schema === 2) {
        if (PKG[oid]) continue;
        if (!SUB[oid] || !PKG[SUB[oid].pkg]) throw new Error("文件名索引子包归属无效：" + oid);
      } else if (!PKG[oid]) {
        throw new Error("文件名索引包归属无效：" + oid);
      }
    }
    var expected = (data.schema === 2 && C.name_index) ? C.name_index : null;
    if (expected && (expected.schema !== data.schema || expected.owners !== owners.length || expected.rows !== data.entries.length)) {
      throw new Error("文件名索引与当前目录版本不匹配");
    }
    var n = data.entries.length;
    var lower = new Array(n), ownerOf = new Array(n), parentOf = new Array(n), rowOf = new Array(n);
    var counters = Object.create(null);
    for (var i = 0; i < n; i++) {
      var ent = data.entries[i];
      if (!Array.isArray(ent) || ent.length !== 2) throw new Error("文件名索引条目无效");
      var oi = ent[0], nm = ent[1];
      if (typeof oi !== "number" || oi < 0 || oi >= owners.length || Math.floor(oi) !== oi) throw new Error("文件名索引归属下标越界");
      if (typeof nm !== "string" || !nm) throw new Error("文件名索引文件名无效");
      var owner = owners[oi];
      var parent = data.schema === 2 ? (PKG[owner] ? owner : SUB[owner].pkg) : owner;
      var row = data.schema === 2 ? (counters[parent] || 0) : -1;   // 先给全部行编号再过滤
      if (data.schema === 2) counters[parent] = row + 1;
      ownerOf[i] = owner; parentOf[i] = parent; rowOf[i] = row; lower[i] = nm.toLowerCase();
    }
    return {
      index: { schema: data.schema, entries: data.entries, owners: owners.length, rows: n },
      lower: lower, owner: ownerOf, parent: parentOf, row: rowOf
    };
  }

  function nameSearchLoad() {
    if (NAME_INDEX) return Promise.resolve(NAME_INDEX);
    if (NAME_INDEX_PROMISE) return NAME_INDEX_PROMISE;
    NAME_INDEX_ERROR = "";
    var seq = ++NAME_INDEX_LOAD_SEQ;
    NAME_INDEX_PROMISE = new Promise(function (resolve, reject) {
      var script = document.createElement("script");
      var started = Date.now();
      var settled = false;
      function fail(message) {
        if (settled) return;
        settled = true;
        if (seq !== NAME_INDEX_LOAD_SEQ) return;   // 忽略迟到的旧请求
        NAME_INDEX_PROMISE = null;
        NAME_INDEX_ERROR = message || "文件名索引加载失败";
        try { if (script.parentNode && script.parentNode.removeChild) script.parentNode.removeChild(script); else if (script.remove) script.remove(); } catch (e) {}
        reject(new Error(NAME_INDEX_ERROR));
      }
      function succeed(raw) {
        if (settled || seq !== NAME_INDEX_LOAD_SEQ) return;
        var made;
        try { made = nameIndexNormalize(raw); }
        catch (err) { fail(err && err.message ? err.message : "文件名索引格式无效"); return; }
        settled = true;
        NAME_INDEX = made.index;
        NAME_INDEX_MS = Math.max(0, Date.now() - started);
        NAME_INDEX_LOWER = made.lower;
        NAME_INDEX_OWNER = made.owner;
        NAME_INDEX_PARENT = made.parent;
        NAME_INDEX_ROW = made.row;
        NAME_HITS = null;
        try { if (script.parentNode && script.parentNode.removeChild) script.parentNode.removeChild(script); else if (script.remove) script.remove(); } catch (e) {}
        resolve(NAME_INDEX);
      }
      var url = nameIndexUrl();
      script.async = true;
      if (nameIndexWeb() && C.name_index && C.name_index.integrity) script.integrity = "sha256-" + C.name_index.integrity;
      script.src = url;
      script.onload = function () {
        if (settled) return;
        var raw = window.CATALOG_NAME_INDEX;
        try { delete window.CATALOG_NAME_INDEX; } catch (e) { window.CATALOG_NAME_INDEX = undefined; }
        succeed(raw);
      };
      script.onerror = function () {
        if (settled) return;
        if (nameIndexWeb() && typeof fetch === "function") {
          // 旧页面在新版本 Service Worker 下会收到 409：提示刷新，而不是笼统的加载失败。
          fetch(url, {cache: "no-store"}).then(function (resp) {
            fail(resp && resp.status === 409 ? "目录已更新，请刷新页面后继续" : "文件名索引加载失败");
          }).catch(function () { fail("文件名索引加载失败"); });
        } else {
          fail("文件名索引加载失败");
        }
      };
      try { document.head.appendChild(script); } catch (e) { fail("无法加载文件名索引"); }
    });
    return NAME_INDEX_PROMISE;
  }

  function nameSearchEnsure() {
    if (NAME_INDEX || NAME_INDEX_PROMISE || NAME_INDEX_ERROR) return;
    nameSearchLoad().then(function () {
      if (S.fileSearch) { try { render(); } catch (e) {} }
    }).catch(function () {
      if (S.fileSearch) { try { render(); } catch (e) {} }
    });
  }

  function nameSearchRetry() {
    NAME_INDEX_ERROR = "";
    NAME_INDEX_PROMISE = null;
    NAME_HITS = null;
    nameSearchEnsure();
    try { render(); } catch (e) {}
  }

  function nameSearchCompute() {
    var raw = String(S.q || "").trim().toLowerCase();
    if (!raw || !NAME_INDEX) return null;
    if (NAME_HITS && NAME_HITS.query === raw) return NAME_HITS;
    var terms = raw.split(/\s+/).filter(Boolean);
    var started = Date.now();
    var ownerHits = Object.create(null);   // 子包只统计自己的行；整包键也保留自己的行
    var pkgHits = Object.create(null);     // 整包统计整包 + 全部子包的命中行
    var matchedRows = [];  // 仅缓存本次关键词命中的索引行号，筛选条件在导出时读取。
    function addHit(table, key, name, row, owner, parent) {
      var h = table[key];
      if (!h) h = table[key] = { count: 0, samples: [] };
      h.count++;
      if (h.samples.length < NAME_SAMPLE_MAX) h.samples.push({ name: name, row: row, owner: owner, parent: parent });
    }
    for (var i = 0; i < NAME_INDEX_LOWER.length; i++) {
      var lname = NAME_INDEX_LOWER[i];
      var ok = true;
      for (var j = 0; j < terms.length; j++) {
        if (lname.indexOf(terms[j]) < 0) { ok = false; break; }
      }
      if (!ok) continue;
      matchedRows.push(i);
      var owner = NAME_INDEX_OWNER[i], parent = NAME_INDEX_PARENT[i];
      var name = String(NAME_INDEX.entries[i][1]);
      addHit(ownerHits, owner, name, NAME_INDEX_ROW[i], owner, parent);
      addHit(pkgHits, parent, name, NAME_INDEX_ROW[i], owner, parent);
    }
    var subCount = 0;
    for (var k in ownerHits) { if (!PKG[k]) subCount++; }
    NAME_HITS = {
      query: raw, terms: terms, ownerHits: ownerHits, pkgHits: pkgHits, hits: pkgHits,
      matchedRows: matchedRows, totalFiles: matchedRows.length,
      pkgCount: Object.keys(pkgHits).length, subCount: subCount,
      ms: Math.max(0, Date.now() - started)
    };
    return NAME_HITS;
  }

  function fileHitsCardHtml(it) {
    if (!S.fileSearch || !String(S.q || "").trim()) return "";
    var res = nameSearchCompute();
    if (!res) return "";
    var target = it.id;
    var h = it.kind === "pkg" ? res.pkgHits[it.id] : res.ownerHits[it.id];
    if (!h) return "";
    var samples = h.samples.map(function (s) {
      return '<button type="button" class="file-hit-sample" data-file-hit="' + esc(target) + '" data-file-row="' + esc(s.row) + '" title="在文件浏览中定位该命中文件（' + esc(s.name) + '）">' + esc(s.name) + "</button>";
    }).join("");
    var tip = it.kind === "pkg" ? "在文件浏览中查看该包命中文件（仅文件名）" : "在文件浏览中查看该子包命中文件（仅文件名）";
    return '<div class="card-file-hits"><button type="button" class="file-hit-badge" data-file-hit="' + esc(target) + '" title="' + tip + '">文件名命中 <b>' + fmtNum(h.count) + "</b></button>" + samples +
      (h.count > h.samples.length ? '<span class="file-hit-more">+' + fmtNum(h.count - h.samples.length) + "</span>" : "") + "</div>";
  }

  function fileHitTarget(pkgId, query) {
    var id = pkgId;
    if (!id || !(PKG[id] || SUB[id])) return false;
    if (S.analysis !== "files") {
      S.filePrev = { filePkg: S.filePkg, fileQ: S.fileQ, fileScope: S.fileScope, filePage: S.filePage,
        fileExt: S.fileExt, fileQm: S.fileQm, fileMin: S.fileMin, fileMax: S.fileMax };
    }
    S.favoriteOnly = false;
    S.playlistOnly = false;
    S.detailReturn = "";
    S.analysis = "files";
    S.filePkg = id;
    S.fileQ = query === undefined ? String(S.q || "").trim() : String(query || "").trim();
    S.fileScope = "name";   // 文件名结果进入：仅匹配文件名，与卡片口径一致
    S.fileExt = ""; S.fileQm = ""; S.fileMin = null; S.fileMax = null;
    S.fileFocusRow = null; S.fileHighlightObj = null;
    S.filePage = 1;
    var fpe = $("file-panel"); if (fpe && fpe.removeAttribute) fpe.removeAttribute("data-file-pkg");
    return true;
  }

  function openFileHits(pkgId, query, row) {
    if (!fileHitTarget(pkgId, query)) return false;
    if (row !== undefined && row !== null && row !== "") {
      var n = parseInt(row, 10);
      if (!isNaN(n) && n >= 0) S.fileFocusRow = n;
    }
    syncArchiveNavigation("files");
    render();
    if (window.scrollTo) window.scrollTo({ top: 0, behavior: "smooth" });
    return true;
  }

  // 当前筛选列表可见卡片对应的唯一命中行：整包卡片含其子包，子包卡片仅含自身的行。
  function fileHitIndexes(list, res) {
    // matchedRows 由单次遍历生成，行号天然唯一；父包与子包范围在这里一次判定。
    var pkgSet = Object.create(null), subSet = Object.create(null);
    list.forEach(function (it) {
      if (it.kind === "pkg") pkgSet[it.id] = true; else subSet[it.id] = true;
    });
    var out = [];
    var matched = res.matchedRows;
    for (var n = 0; n < matched.length; n++) {
      var i = matched[n];
      if (pkgSet[NAME_INDEX_PARENT[i]] || subSet[NAME_INDEX_OWNER[i]]) out.push(i);
    }
    return out;
  }

  // 兼容旧测试/调用名：返回当前筛选范围的唯一命中行号。
  function fileHitRowsFor(list, res) { return fileHitIndexes(list, res); }

  function fileHitFields(i, version) {
    var owner = NAME_INDEX_OWNER[i], parent = NAME_INDEX_PARENT[i];
    var p = PKG[parent] || {};
    var row = NAME_INDEX_ROW[i];
    return [parent, p.name || "", p.brand || "", String(NAME_INDEX.entries[i][1]),
      owner !== parent ? owner : "", row >= 0 ? String(row) : "", version];
  }

  function fileSearchInfoHtml(list) {
    if (!S.fileSearch) return "";
    var raw = String(S.q || "").trim();
    if (!raw) return '　·　<span class="fs-status">包内文件名搜索：输入关键词，多个词用空格分隔（同时包含）</span>';
    if (NAME_INDEX_ERROR) return '　·　<span class="fs-status error">' + esc(NAME_INDEX_ERROR) + "</span>";
    if (!NAME_INDEX) return '　·　<span class="fs-status loading">正在加载文件名索引…</span>';
    var res = nameSearchCompute();
    if (!res) return "";
    var rows = fileHitIndexes(list, res);
    var parents = Object.create(null);
    rows.forEach(function (i) { parents[NAME_INDEX_PARENT[i]] = true; });
    return '　·　<span class="fs-status">当前筛选下包内文件名命中 <b>' + fmtNum(rows.length) + "</b> 条 / <b>" + fmtNum(Object.keys(parents).length) +
      "</b> 个包　·　全库 " + fmtNum(res.totalFiles) + " 条 / " + fmtNum(res.pkgCount) + " 个包（" + res.ms + " ms）</span>";
  }

  function fileHitRows() {
    if (!S.fileSearch) return [];
    var res = nameSearchCompute();
    if (!res || !res.totalFiles) return [];
    var list = filtered();
    if (!list.length) return [];
    var indexes = fileHitIndexes(list, res);
    if (!indexes.length) return [];
    var version = String(C.cache_version || "");
    return indexes.map(function (i) { return fileHitFields(i, version); });
  }

  // 导出路径不再先生成 79k 行数组再 concat：按唯一命中行号直接拼 CSV 行，峰值为行字符串。
  function fileHitsCsv() {
    if (!S.fileSearch) return "";
    var res = nameSearchCompute();
    if (!res || !res.totalFiles) return "";
    var list = filtered();
    if (!list.length) return "";
    var indexes = fileHitIndexes(list, res);
    if (!indexes.length) return "";
    var version = String(C.cache_version || "");
    var lines = [["package", "package_name", "brand", "file_name", "subpackage", "package_row", "catalog_version"].map(csvCell).join(",")];
    for (var n = 0; n < indexes.length; n++) {
      var fields = fileHitFields(indexes[n], version);
      lines.push(csvCell(fields[0]) + "," + csvCell(fields[1]) + "," + csvCell(fields[2]) + "," +
        csvCell(fields[3]) + "," + csvCell(fields[4]) + "," + csvCell(fields[5]) + "," + csvCell(fields[6]));
    }
    return "\ufeff" + lines.join("\r\n");
  }

  function exportFileHits() {
    var raw = String(S.q || "").trim();
    if (!S.fileSearch || !raw) { notify("请先开启「文件名」并输入关键词", "info", 2000); return; }
    if (!NAME_INDEX) { notify(NAME_INDEX_ERROR ? "文件名索引尚未加载：" + NAME_INDEX_ERROR : "文件名索引正在加载，请稍后再导出", "info", 2400); return; }
    var csv = fileHitsCsv();
    if (!csv) { notify("当前筛选范围内没有命中文件，无法导出", "info", 2000); return; }
    downloadTextFile("filename_hits_" + statStamp() + ".csv", csv, "text/csv");
  }

  function syncFileHitExportUi() {
    var btn = $("export-file-hits");
    if (btn) btn.hidden = !(S.fileSearch && !!String(S.q || "").trim());
  }

  function syncFileSearchUi() {
    var btn = $("q-file-mode");
    if (btn) {
      btn.setAttribute("aria-pressed", S.fileSearch ? "true" : "false");
      if (btn.classList && btn.classList.toggle) btn.classList.toggle("on", !!S.fileSearch);
    }
    var input = $("q");
    if (input) input.setAttribute("placeholder", S.fileSearch ? Q_PLACEHOLDER_FILES : Q_PLACEHOLDER_DEFAULT);
  }

  function toggleFileSearch(on) {
    cancelSearchQTimer();
    S.fileSearch = on === undefined ? !S.fileSearch : !!on;
    S.page = 1;
    syncFileSearchUi();
    if (S.fileSearch && String(S.q || "").trim()) nameSearchEnsure();   // 空查询不下载索引
    var ex = exitPanelView();
    render();
    if (ex) window.scrollTo({ top: 0, behavior: "smooth" });
    closeSearchSuggestions();
    try { var qi = $("q"); if (qi && qi.focus) qi.focus(); } catch (e) {}
  }

  // 文件浏览/冷启动共用的分页窗口：文件名索引未就绪（加载中或加载失败）时保留请求页码，
  // 等索引就绪后再按真实页数校正并写回 URL；普通列表直接收敛到 1..pages。
  function pageWindow(total, pageSize, page, hold) {
    var pages = Math.max(1, Math.ceil(total / pageSize));
    var wanted = Math.max(1, parseInt(page, 10) || 1);
    if (hold) return { pages: pages, page: wanted, start: (wanted - 1) * pageSize, held: true };
    var clamped = Math.min(pages, wanted);
    return { pages: pages, page: clamped, start: (clamped - 1) * pageSize, held: false };
  }
  function fileSearchPageHold() {
    return !!(S.fileSearch && String(S.q || "").trim() && !NAME_INDEX);
  }
  function filtered() {
    var q = S.q.trim().toLowerCase();
    var fileMode = !!S.fileSearch;
    if (fileMode && q) nameSearchEnsure();
    var qp = (!fileMode && q) ? searchParse(q) : null;
    if (qp) searchEnsureIndex();
    var fhits = (fileMode && q) ? nameSearchCompute() : null;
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
      if (S.qmFilter.size && !S.qmFilter.has(qmOf(qmTargetOf(it)) || "none")) return false;
      if (S.alpha && firstLetter(it.name) !== S.alpha) return false;
      if (fileMode) {
        if (q) {
          if (!fhits) return false;
          if (it.kind === "pkg") { if (!fhits.pkgHits[it.id]) return false; }
          else if (!fhits.ownerHits[it.id]) return false;
        }
      } else if (qp && !searchItemMatch(it, qp)) return false;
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
        if (!ar && !br) return a.name.localeCompare(b.name, "zh-CN") || cmpId(a, b);
        if (!ar || !br) return ar ? -1 : 1;
        av = ar[0]; bv = br[0];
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

  /* ---------- 第 40 项：系统 / 品牌 / 分类封面（index/covers/*.webp；缺失或加载失败回退文字渐变） ---------- */
  var COVERS = (C.covers && typeof C.covers === "object") ? C.covers : {};
  function coverSrcForPackage(p) {
    if (!p) return "";
    var pk = COVERS.packages || {};
    if (pk[p.id]) return "covers/" + pk[p.id];
    var fam = p.os_family ? ((COVERS.families || {})[p.os_family] || "") : "";
    if (fam) return "covers/" + fam;
    var br = p.brand ? ((COVERS.brands || {})[p.brand] || "") : "";
    if (br) return "covers/" + br;
    var kinds = p.kinds || {}, best = "", bn = -1;
    Object.keys(kinds).forEach(function (k) { if (kinds[k] > bn) { bn = kinds[k]; best = k; } });
    var kd = best ? ((COVERS.kinds || {})[best] || "") : "";
    return kd ? "covers/" + kd : "";
  }
  function coverBlockHtml(p, cls) {
    if (!p) return "";
    var src = coverSrcForPackage(p), title = p.os_family || p.brand || "系统铃声档案馆";
    var fb = '<span class="card-cover-fb" aria-hidden="true">' + esc(title) + '</span>';
    if (!src) return '<div class="' + cls + ' cover-missing" aria-hidden="true">' + fb + '</div>';
    return '<div class="' + cls + '">' + fb +
      '<img class="card-cover-img" src="' + esc(src) + '" alt="' + esc(title) + ' 封面" loading="lazy" decoding="async" width="480" height="270"' +
      ' onerror="this.onerror=null;var q=this.parentNode;q.classList.add(\'cover-missing\');q.removeChild(this);">' +
      '</div>';
  }
  function coverHtmlFor(it) {
    var p = it && it.kind === "sub" ? (PKG[it.pkg] || null) : (it && it.ref ? it.ref : (PKG[it.id] || null));
    return coverBlockHtml(p, "card-cover");
  }
  function drawerCoverHtml(it, isSub) {
    var p = isSub ? (PKG[it.pkg] || null) : it;
    return coverBlockHtml(p, "drawer-cover");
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
    var qm = qmOf(qmTargetOf(it));
    var qmRow = qm ? '<div class="card-tags card-qm-row"><span class="tag qm-tag ' + QM_MARKS[qm].cls + '" title="' + esc(QM_MARKS[qm].desc) + '">质量标记：' + esc(qmLabel(qm)) + "</span></div>" : "";
    var typeLabel = it.kind === "sub" ? "子包档案" : "完整铃声包";
    var parent = it.kind === "sub" ? '<div class="card-parent"><span class="parent-label">所属档案</span>' + esc(it.pname || (PKG[it.pkg] && PKG[it.pkg].name) || it.pkg) + "</div>" : "";
    var splitInfo = it.kind === "pkg" && it.split ? '<div class="card-parent"><span class="parent-label">内容结构</span>含 ' + it.subCount + " 个子包</div>" : "";
    return '<article class="card' + (it.kind === "sub" ? " card-sub" : "") + (S.selectedId === it.id ? " selected-card" : "") + '" tabindex="0" role="button" data-id="' + esc(it.id) + '" aria-label="' + esc(it.name) + '">' +
      '<div class="card-accent" aria-hidden="true"></div>' +
      coverHtmlFor(it) +
      '<div class="card-top"><div><span class="card-type">' + typeLabel + '</span><div class="card-name">' + esc(it.name) + "</div></div>" + yb + "</div>" +
      '<div class="card-meta card-meta-primary">' + meta + "</div>" +
      (Object.keys(it.kinds || {}).length ? '<div class="card-kinds">' + kindTags(it) + "</div>" : "") +
      qmRow +
      fileHitsCardHtml(it) +
      parent + splitInfo +
      '<div class="card-divider"></div><div class="card-foot"><span class="card-stat"><b>' + fmtNum(it.audio) + '</b> 音频</span>' + (it.bytes ? '<span class="card-stat">' + fmtSize(it.bytes) + '</span>' : '') + qmSelectHtml(qmTargetOf(it), "qm-select-sm") + '<button type="button" class="play-card ghost small" data-play-package="' + esc(it.id) + '" title="直接试听该包中的第一个铃声">▶ 试听</button><span class="card-id">' + esc(it.id) + "</span></div>" +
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
    if(i>=0) list.splice(i,1); else { var p=PKG[f.p]||{}, s=f.sp&&SUB[f.sp], y=s&&s.y!==undefined?s.y:p.y; list.push({key:key,p:f.p,sp:f.sp||"",d:f.d||"",n:f.n||"",e:f.e||"",s:f.s||0,brand:p.brand||"",year:y||null,kind:f.k||"other",kindLabel:C.labels.kind[f.k||"other"]||f.k||"其他",group:"未分组",addedAt:Date.now()}); }
    localStorage.catalogFavorites=JSON.stringify(list); return i<0;
  }
  function recentPlayed(){try{var r=JSON.parse(localStorage.catalogRecent||"[]");return Array.isArray(r)?r:[];}catch(e){return [];}}
  function recordRecent(f){
    try{
      var list=recentPlayed(), key=favKey(f);
      list=list.filter(function(x){return x.key!==key;});
      var p=PKG[f.p]||{}, s=f.sp&&SUB[f.sp], y=s&&s.y!==undefined?s.y:p.y, k=f.k||f.kind||"other";
      list.unshift({key:key,p:f.p,sp:f.sp||"",d:f.d||"",n:f.n||"",e:f.e||"",s:f.s||0,brand:p.brand||"",year:y||null,kind:k,kindLabel:C.labels.kind[k]||k,at:Date.now()});
      localStorage.catalogRecent=JSON.stringify(list.slice(0,40));
    }catch(e){}
  }
  /* ---------- 第 20 项（清单）：自由标签 + 自定义收藏分组扩展 ---------- */
  /* 标签：自由文本（≤24 字），单独存 localStorage.catalogTags：
     { "pkg|sub|file key": ["标签1", ...], "__groupsOrder": { "分组名": 0, "…": 1 } }。
     收藏项上不重复写标签（避免两份数据不一致），catalogFavorites 现有字段与旧分组完全兼容。 */
  var TAG_STORE_KEY = "catalogTags";
  var TAG_MAX_PER_ITEM = 8;
  var TAG_MAX_TOTAL = 80;
  var TAG_MAX_LEN = 24;
  var TAG_SEP_RE = /[,，、;；\n]+/;
  function tagsLoad(){
    try{var o=JSON.parse(localStorage.getItem(TAG_STORE_KEY)||"{}");return (o&&typeof o==="object"&&!Array.isArray(o))?o:{};}catch(e){return {};}
  }
  function tagsSave(o){try{localStorage.setItem(TAG_STORE_KEY,JSON.stringify(o));return true;}catch(e){return false;}}
  function tagsCleanName(name){return String(name===undefined||name===null?"":name).replace(/^\s+|\s+$/g,"").slice(0,TAG_MAX_LEN);}
  function tagsParseInput(text){
    var out=[],seen={};
    String(text||"").split(TAG_SEP_RE).forEach(function(x){var n=tagsCleanName(x);if(n&&!seen[n]){seen[n]=1;out.push(n);}});
    return out;
  }
  function favoriteTags(f){
    var key=f&&f.key?f.key:"";
    if(!key)return [];
    var raw=tagsLoad()[key];
    return Array.isArray(raw)?raw.map(tagsCleanName).filter(Boolean):[];
  }
  function tagCounts(favs){
    var cnt={};
    (favs||getFavorites()).forEach(function(f){ favoriteTags(f).forEach(function(t){ cnt[t]=(cnt[t]||0)+1; }); });
    return cnt;
  }
  function allTagNames(favs){
    var cnt=tagCounts(favs),out=Object.keys(cnt);
    out.sort(function(a,b){return (cnt[b]-cnt[a])||a.localeCompare(b,"zh-Hans-CN");});
    return out;
  }
  function setFavoriteTags(key,tags){
    var o=tagsLoad();
    tags=(tags||[]).map(tagsCleanName).filter(Boolean).filter(function(t,i,a){return a.indexOf(t)===i;}).slice(0,TAG_MAX_PER_ITEM);
    if(tags.length)o[key]=tags;else delete o[key];
    return tagsSave(o);
  }
  function addFavoriteTags(key,names){
    var cur=favoriteTags({key:key}),added=[],skipped=[];
    (names||[]).forEach(function(t){t=tagsCleanName(t);if(!t)return;if(cur.indexOf(t)>=0)return;if(cur.length>=TAG_MAX_PER_ITEM){skipped.push(t);return;}cur.push(t);added.push(t);});
    if(!added.length)return {added:added,skipped:skipped};
    var o=tagsLoad(),total=0;
    Object.keys(o).forEach(function(k){if(Array.isArray(o[k])&&k!==key)total+=o[k].length;});
    if(total+cur.length>TAG_MAX_TOTAL){cur=cur.slice(0,Math.max(0,TAG_MAX_TOTAL-total));}
    setFavoriteTags(key,cur);
    return {added:added,skipped:skipped};
  }
  function removeFavoriteTag(key,name){
    var cur=favoriteTags({key:key}),next=cur.filter(function(t){return t!==name;});
    setFavoriteTags(key,next);
    return cur.length!==next.length;
  }
  function renameTagEverywhere(oldName,newName){
    var o=tagsLoad(),seen={},hit=0;
    Object.keys(o).forEach(function(k){
      if(!Array.isArray(o[k]))return;
      o[k]=o[k].map(function(t){ if(t===oldName){hit++;return newName;} return t; }).filter(function(t,i,a){return a.indexOf(t)===i;});
      if(!o[k].length)delete o[k];
    });
    if(!hit)return 0;
    tagsSave(o);
    return hit;
  }
  function deleteTagEverywhere(name){
    var o=tagsLoad(),hit=0;
    Object.keys(o).forEach(function(k){
      if(!Array.isArray(o[k]))return;
      var n=o[k].length; o[k]=o[k].filter(function(t){return t!==name;}); hit+=n-o[k].length;
      if(!o[k].length)delete o[k];
    });
    if(hit)tagsSave(o);
    return hit;
  }
  function tagChipHtml(tag,opts){
    opts=opts||{};
    var del=opts.removable?'<button type="button" class="fav-tag-x" data-fav-tag-remove="'+esc(opts.key||"")+'" data-tag="'+esc(tag)+'" title="移除标签 '+esc(tag)+'" aria-label="移除标签 '+esc(tag)+'">×</button>':"";
    return '<span class="fav-tag'+(opts.on?' on':'')+'">'+esc(tag)+del+'</span>';
  }
  function favTagListHtml(f){
    var tags=favoriteTags(f);
    return tags.length?tags.map(function(t){return tagChipHtml(t,{key:f.key,removable:true});}).join(""):'<span class="fav-tag-empty">未打标签</span>';
  }
  function favTagsInputHtml(f){
    var tags=favoriteTags(f);
    return '<span class="fav-tag-input-wrap"><input type="text" class="sel fav-tag-input" data-fav-tag-input="'+esc(f.key)+'" placeholder="加标签（回车，逗号分隔）" aria-label="给该收藏加标签" list="fav-tag-datalist" maxlength="'+(TAG_MAX_LEN*3+16)+'"><button type="button" class="ghost small fav-tag-add-btn" data-fav-tag-add="'+esc(f.key)+'" title="把输入框里的标签加到这条收藏">加</button></span>';
  }
  function refreshTagDatalist(){
    var dl=document.querySelector("#fav-tag-datalist"); if(!dl)return;
    var names=allTagNames(getFavorites()), html=names.map(function(t){return '<option value="'+esc(t)+'"></option>';}).join("");
    if(dl.innerHTML!==html)dl.innerHTML=html;
  }
  /* 分组扩展：颜色与排序单独存 localStorage.catalogFavoriteGroupMeta：
     { colors: { "分组名": "#hex" }, order: ["分组名", …] }。不写 catalogFavorites，旧数据无需迁移。 */
  var GROUP_META_KEY = "catalogFavoriteGroupMeta";
  var GROUP_COLORS = ["#2563eb","#0ea5e9","#10b981","#f59e0b","#ef4444","#8b5cf6","#ec4899","#14b8a6","#f97316","#64748b"];
  function groupMetaLoad(){
    try{
      var o=JSON.parse(localStorage.getItem(GROUP_META_KEY)||"{}");
      if(!o||typeof o!=="object"||Array.isArray(o))return {colors:{},order:[]};
      return {colors:(o.colors&&typeof o.colors==="object")?o.colors:{},order:Array.isArray(o.order)?o.order:[]};
    }catch(e){return {colors:{},order:[]};}
  }
  function groupMetaSave(m){try{localStorage.setItem(GROUP_META_KEY,JSON.stringify({colors:m.colors||{},order:m.order||[]}));}catch(e){}}
  function groupHash(s){ var h=0; s=String(s||""); for(var i=0;i<s.length;i++)h=((h<<5)-h+s.charCodeAt(i))|0; return h; }
  function groupColorOf(name){ var c=groupMetaLoad().colors[name]; return (typeof c==="string"&&/^#[0-9a-fA-F]{6}$/.test(c))?c.toLowerCase():""; }
  function groupColorShow(name){ var c=groupColorOf(name); return c||GROUP_COLORS[Math.abs(groupHash(name))%GROUP_COLORS.length]; }
  function groupColorDot(name){
    return '<i class="fav-group-dot" style="background:'+groupColorShow(name)+'" aria-hidden="true"></i>';
  }
  function setGroupColor(name,color){
    if(!name||name==="未分组")return;
    var m=groupMetaLoad();
    if(typeof color==="string"&&/^#[0-9a-fA-F]{6}$/.test(color))m.colors[name]=color.toLowerCase(); else delete m.colors[name];
    groupMetaSave(m);
  }
  function favoriteGroups(){try{var g=JSON.parse(localStorage.catalogFavoriteGroups||"[]");return Array.isArray(g)?g:[];}catch(e){return [];}}
  function saveFavoriteGroups(groups){try{localStorage.catalogFavoriteGroups=JSON.stringify(groups.slice(0,30));}catch(e){}}
  function favoriteGroupName(f){return f.group||"未分组";}
  function setFavoriteGroup(key, group){var list=getFavorites();list.forEach(function(f){if(f.key===key)f.group=group||"未分组";});localStorage.catalogFavorites=JSON.stringify(list);}
  function favGroupsOrdered(groups){
    var ord=groupMetaLoad().order, pos={};
    ord.forEach(function(g,i){ if(pos[g]===undefined)pos[g]=i; });
    return groups.slice().sort(function(a,b){
      var oa=(pos[a]===undefined?1e9:pos[a]), ob=(pos[b]===undefined?1e9:pos[b]);
      return (oa-ob)||(groups.indexOf(a)-groups.indexOf(b));
    });
  }
  function saveGroupsOrder(list){
    var m=groupMetaLoad(); m.order=list.slice(0,30); groupMetaSave(m);
    saveFavoriteGroups(list);
  }
  function groupsByDisplayOrder(){ return favGroupsOrdered(favoriteGroups()); }

  /* 第 18 项：试听口径分三档——浏览器原生可播、本地服务内置合成（MIDI / iMelody / MXMF / SMAF MMF 转 WAV）、
     本地服务经可选 ffmpeg 转码（amr / wma / aiff / ape / qcp 转 MP3）。转码档在服务端报告未检测到 ffmpeg 时自动降为不可试听。 */
  var NATIVE_FORMATS = {ogg:1, mp3:1, wav:1, m4a:1, aac:1, flac:1, opus:1, oga:1, m4r:1, '3gp':1};
  var SYNTH_FORMATS = {mid:1, midi:1, imy:1, mxmf:1, mmf:1};
  var TRANSCODE_FORMATS = {amr:1, wma:1, aiff:1, aif:1, ape:1, qcp:1};
  var SERVICE_CAP_FFMPEG = true; // 最近一次 /__status 报告的 ffmpeg 可用性（未探测前按可用乐观处理）
  var FORMAT_LABELS = {mid:'MIDI', midi:'MIDI', wma:'WMA', aif:'AIFF', aiff:'AIFF', ape:'APE', mka:'MKA', oga:'OGA', imy:'IMY', mxmf:'MXMF', mmf:'MMF', qcp:'QCP', pmd:'PMD', '3gp':'3GP', m4r:'M4R'};
  function fileExt(f){
    var ext = String(f && f.e || '').toLowerCase().replace(/^\./, '');
    if (!ext && f && f.n) { var m = String(f.n).toLowerCase().match(/\.([a-z0-9]+)$/); ext = m ? m[1] : ''; }
    return ext;
  }
  function playMode(ext){ ext = String(ext || '').toLowerCase(); if (NATIVE_FORMATS[ext]) return 'native'; if (SYNTH_FORMATS[ext]) return 'synth'; if (TRANSCODE_FORMATS[ext]) return 'transcode'; return 'none'; }
  function isPlayableExt(ext){ var m = playMode(ext); if (m === 'none') return false; return m === 'transcode' ? SERVICE_CAP_FFMPEG : true; }
  function playable(f){ return isPlayableExt(fileExt(f)); }
  function formatLabel(f){ var ext=fileExt(f); return FORMAT_LABELS[ext] || ext.toUpperCase() || '未知格式'; }
  function unsupportedReason(f){
    var ext=fileExt(f);
    if (!ext) return '未识别文件格式';
    if (ext === 'pmd') return 'PMD（高通 CMX）格式暂不支持试听';
    if (TRANSCODE_FORMATS[ext] && !SERVICE_CAP_FFMPEG) return formatLabel(f) + ' 需要 ffmpeg 转码，但本地服务未检测到 ffmpeg';
    if (SYNTH_FORMATS[ext] || TRANSCODE_FORMATS[ext]) return formatLabel(f) + ' 文件已损坏或结构异常，无法转换试听';
    return formatLabel(f) + ' 格式不受浏览器原生音频控件支持';
  }
  function currentAudio(){return document.querySelector("#audio-player");}
  /* 拖动时预览，松手或键盘确认才定位。重新绑定时丢弃上一首尚未提交的进度。 */
  function bindPlayerProgress(a, progress, time) {
    var dragging = false, pending = null;
    function ready() { return Number.isFinite(a.duration) && a.duration > 0; }
    function display(seconds) {
      var label = fmtTime(seconds) + " / " + fmtTime(a.duration);
      time.textContent = label;
      progress.setAttribute("aria-valuetext", label);
    }
    function sync() {
      progress.disabled = !ready();
      if (progress.disabled) { dragging = false; pending = null; }
      if (dragging || pending !== null) return;
      progress.value = ready() ? 100 * a.currentTime / a.duration : 0;
      display(ready() ? a.currentTime : 0);
    }
    function finish() {
      var target = pending;
      dragging = false;
      pending = null;
      if (target !== null && ready()) a.currentTime = Math.min(target, a.duration);
      sync();
    }
    progress.onpointerdown = function (event) {
      if (ready() && event.isPrimary !== false && !(event.button > 0)) dragging = true;
    };
    progress.oninput = function () {
      var percent = Number(progress.value);
      if (!ready() || !Number.isFinite(percent)) return;
      pending = Math.max(0, Math.min(100, percent)) / 100 * a.duration;
      display(pending);
    };
    // change 与 pointerup 的先后顺序随浏览器而异；同一个目标只提交一次。
    progress.onchange = function () { if (!dragging) finish(); };
    progress.onpointerup = progress.onlostpointercapture = progress.onblur = finish;
    progress.onpointercancel = function () { pending = null; finish(); };
    a.ontimeupdate = a.ondurationchange = sync;
    sync();
  }
  function ensurePlayerControls(){
    var a=currentAudio(), box=$("player-controls"); if(!a||!box)return;
    box.hidden=false; var toggle=$("player-toggle"), progress=$("player-progress"), volume=$("player-volume"), mute=$("player-mute"), time=$("player-time");
    toggle.textContent=a.paused?"播放":"暂停";
    bindPlayerProgress(a, progress, time);
    a.onplay=function(){toggle.textContent="暂停";}; a.onpause=function(){toggle.textContent="播放";};
    toggle.onclick=function(){if(a.paused)a.play().catch(function(){});else a.pause();};
    var queueBtn=$("player-queue"); if(queueBtn) queueBtn.onclick=function(){openQueueDrawer();};
    volume.oninput=function(){a.volume=parseFloat(volume.value);a.muted=false;mute.textContent="静音";};
    mute.onclick=function(){a.muted=!a.muted;mute.textContent=a.muted?"取消静音":"静音";};
    $("player-prev").onclick=function(){playPrevious();}; $("player-next").onclick=function(){playNext();};
    // 自定义播放条已就绪，关闭与进度条位置重叠的浏览器控件。缺少播放条时保留原生控件。
    a.controls = false;
  }
  function fmtTime(v){if(!isFinite(v)||v<0)return "00:00";var m=Math.floor(v/60),s=Math.floor(v%60);return String(m).padStart(2,"0")+":"+String(s).padStart(2,"0");}
  /* ---------- 第 26 步：播放队列持久化（localStorage · catalogPlayQueue） ---------- */
  var QUEUE_STORE_KEY = "catalogPlayQueue";
  function queuePick(f){ return { p: f.p || "", d: f.d || "", n: f.n || "", e: f.e || "", sp: f.sp || "", k: f.k || f.kind || "", s: f.s || 0 }; }
  function queueClean(list){
    var out = [], seen = {};
    (Array.isArray(list) ? list : []).forEach(function (f) {
      if (!f || typeof f !== "object" || !f.p) return;
      var c = queuePick(f), k = [c.p, c.d, c.n, c.e].join("|");
      if (seen[k]) return; seen[k] = 1; out.push(c);
    });
    return out.slice(0, 500);
  }
  function queueLoad(){
    S.playlist = []; S.playlistIndex = -1;
    try {
      var raw = JSON.parse(localStorage.getItem(QUEUE_STORE_KEY) || "null");
      if (raw && typeof raw === "object") {
        var list = queueClean(raw.items || raw.playlist || []);
        S.playlist = list;
        var idx = parseInt(raw.index, 10);
        if (isFinite(idx) && idx >= 0 && idx < list.length) S.playlistIndex = idx;
      }
    } catch (e) { S.playlist = []; S.playlistIndex = -1; }
  }
  function queueSave(){
    try { localStorage.setItem(QUEUE_STORE_KEY, JSON.stringify({ items: S.playlist, index: S.playlistIndex, at: Date.now() })); return true; }
    catch (e) { return false; }
  }
  function queueTrimIndex(){ if (S.playlistIndex >= S.playlist.length) S.playlistIndex = S.playlist.length - 1; if (S.playlistIndex < -1) S.playlistIndex = -1; }
  function queueRemoveAt(i){ if (i < 0 || i >= S.playlist.length) return; S.playlist.splice(i, 1); if (i <= S.playlistIndex) S.playlistIndex--; queueTrimIndex(); queueSave(); }
  function playPrevious(){if(S.playlistIndex>0){S.playlistIndex--;queueSave();playFile(S.playlist[S.playlistIndex]);}else notify("已经是队列第一首", "info", 1600);}
  function playNext(){ if(S.playlistIndex + 1 >= S.playlist.length){notify("已播放到队列末尾", "info", 1600);return;} S.playlistIndex++; queueSave(); playFile(S.playlist[S.playlistIndex]); }
  /* 第 22 项：试听失败时探测是否因素材库目录不可用（服务端 409）；是则更新状态灯/横幅并提示去服务面板设置 */
  function playbackLibraryHint(f, meta){
    if (!window.fetch) return;
    fetch(SERVICE_STATUS_BASE + "/__status", { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error("服务不可用或配对过期"); return r.json(); }).then(function (data) {
      LOCAL_SERVICE_DATA = data; SERVICE_PROBED = true; SERVICE_OFFLINE = false;
      applyServiceCaps(data); setLocalStatusFromData(data); updateOfflineBanner();
      var box = $("service-panel"); if (box && !box.hidden) renderServicePanel();
      if (!data || data.root_ok !== false) return;
      var msg = "素材库目录不可用：" + (data.root_error || "目录无效") + "，请点右上角「本地目录」服务状态设置素材库目录";
      updateNowPlaying(f, meta + " · " + msg);
      var retry = document.querySelector("[data-play-retry]"); if (retry) { retry.textContent = "设置素材库目录"; retry.onclick = function () { openServicePanel(); }; }
      notify(msg, "error", 4200);
    }).catch(function () {});
  }
  /* 第 22 项：音频 URL 带素材库版本 v=root_rev——切换素材库后 URL 变化，避免命中旧素材库缓存过的 200 响应 */
  function audioUrl(f){
    var rev = (LOCAL_SERVICE_DATA && LOCAL_SERVICE_DATA.root_rev) || "";
    return AUDIO_BASE + "/__audio?p=" + encodeURIComponent(f.p) + "&d=" + encodeURIComponent(f.d || "") + "&n=" + encodeURIComponent(f.n || "") + (rev ? "&v=" + encodeURIComponent(rev) : "");
  }
  function playbackErrorText(audio){
    var code = audio && audio.error ? audio.error.code : 0;
    if (code === 1) return '播放已取消';
    if (code === 2) return '试听服务连接失败，请确认本地服务已启动';
    if (code === 3) return '浏览器无法解码该音频（文件可能损坏或格式不受支持），可换一首重试';
    if (code === 4) return '音频格式或试听地址不可用，请检查文件与服务';
    return '播放失败，请检查试听服务、文件路径或音频格式';
  }
  function playFile(f, retryMeta, isRetry){
    var url=audioUrl(f);
    var p=PKG[f.p]||{}, s=f.sp&&SUB[f.sp], year=s ? yearText({y:s.y,r:s.r}) : yearText({y:p.y,r:p.r}), meta=[p.brand||"",s?s.name:(p.name||f.p),year !== "无" ? year : "年份未知",kindDisplay(f)].filter(Boolean).join(" · ");
    recordRecent(f);
    var a=document.querySelector("#audio-player"); if(!a){a=document.createElement("audio");a.id="audio-player";a.controls=true;a.className="audio-player";document.body.appendChild(a);}
    a.title=f.n+" · "+meta; a.setAttribute("aria-label","正在播放："+f.n+"，"+meta); a.src=url; a.dataset.file=JSON.stringify(f); ensurePlayerControls(); a.onloadedmetadata=function(){ensurePlayerControls();}; a.onended=function(){playNext();}; a.onerror=function(){ var text=playbackErrorText(a); updateNowPlaying(f,meta+" · "+text); if (a.error && a.error.code === 2) serviceHint(); if (!isRetry) { var retry=document.querySelector("[data-play-retry]"); if (retry) retry.onclick=function(){retryPlayback(f,meta);}; } if (a.error && a.error.code !== 1) playbackLibraryHint(f,meta); }; a.play().catch(function(err){ if(err && err.name === 'AbortError') return; updateNowPlaying(f,meta+" · 浏览器阻止了自动播放，请点击播放器的播放按钮"); }); updateNowPlaying(f,meta);
  }
  function updateNowPlaying(f,meta){
    var box=$("now-playing"); if(!box)return; box.hidden=false; var hasError=/失败|不可用|无法解码|未响应|取消/.test(meta); box.innerHTML='<div class="now-leading"><span class="now-pulse"></span><span class="now-label">'+(hasError?'试听状态':'正在播放')+'</span></div><div class="now-track"><b class="now-name">'+esc(f.n||"未知文件")+'</b><span class="now-meta">'+esc(meta)+'</span></div><span class="now-kind">'+esc(kindDisplay(f))+'</span>'+(hasError?'<button class="ghost small" data-play-retry="1">重试</button>':'')+'<button class="ghost small now-fav" data-now-fav="1">'+(isFavorite(f)?"已收藏":"收藏")+'</button>'; var fav=box.querySelector("[data-now-fav]"); if(fav) fav.onclick=function(){var added=toggleFavorite(f);notify(added?"已收藏铃声":"已取消收藏", "success", 1800);updateNowPlaying(f,meta);renderFavorites();};
  }
  function favTimeAgo(ts){
    if(!ts) return "";
    var diff=Date.now()-ts;
    if(diff<60000) return "刚刚";
    if(diff<3600000) return Math.floor(diff/60000)+" 分钟前";
    if(diff<86400000) return Math.floor(diff/3600000)+" 小时前";
    if(diff<2592000000) return Math.floor(diff/86400000)+" 天前";
    var d=new Date(ts); return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
  }
  function favRowHtml(f,i,groups,opts){
    opts=opts||{};
    var meta=[f.brand||"未分类",f.year||"年份未知",f.kindLabel||kindDisplay(f),f.sp?((SUB[f.sp]||{}).name||f.sp):((PKG[f.p]||{}).name||f.p)].join(" · ");
    var sub=[f.d,f.n].filter(Boolean).join("/");
    if(opts.recent){var ago=favTimeAgo(f.at||f.addedAt); if(ago) sub=ago+" · "+sub;}
    var tags=favoriteTags(f), canTag=!opts.noRemove;
    var tagsHtml='<div class="fav-tags-line">'+(tags.length?tags.map(function(t){return tagChipHtml(t,{key:f.key,removable:canTag});}).join(""):(canTag?'':'<span class="fav-tag-empty">未打标签</span>'))+(canTag?favTagsInputHtml(f):'')+'</div>';
    var groupSel=opts.noGroup?"":'<select class="sel favorite-group-select" data-fav-group="'+esc(f.key)+'" title="移动到分组"><option value="未分组">未分组</option>'+groups.map(function(g){return '<option value="'+esc(g)+'"'+(favoriteGroupName(f)===g?' selected':'')+'>'+esc(g)+'</option>';}).join("")+'</select>';
    var removeBtn=opts.noRemove?"":'<button class="ghost small" data-fav-remove="'+esc(f.key)+'">移除</button>';
    return '<div class="favorite-row favorite-item"><span class="favorite-index">'+String(i+1).padStart(2,"0")+'</span><div class="favorite-main"><b>'+esc(f.n||"未知文件")+'</b><span>'+esc(meta)+'</span><small>'+esc(sub)+'</small>'+tagsHtml+'</div><button class="primary-action small" data-fav-play="'+esc(f.key)+'">播放</button>'+groupSel+removeBtn+'</div>';
  }
  function favSectionMoveBtns(name,idx,total,attr){
    return '<button type="button" class="ghost small fav-move-btn" data-'+attr+'="'+esc(name)+'" data-dir="-1"'+(idx<=0?' disabled':'')+' title="上移" aria-label="上移">↑</button><button type="button" class="ghost small fav-move-btn" data-'+attr+'="'+esc(name)+'" data-dir="1"'+(idx>=total-1?' disabled':'')+' title="下移" aria-label="下移">↓</button>';
  }
  function renderFavorites(){
    var panel=$("file-panel"); if(!panel || !S.favoriteOnly)return;
    var favs=getFavorites(), groups=groupsByDisplayOrder();
    var view=S.favoriteView||"all";
    var list=(view==="played" ? recentPlayed() : favs).slice();
    if(view==="all"||view==="recent"){
      if(S.favoriteGroup!=="all") list=list.filter(function(f){return favoriteGroupName(f)===S.favoriteGroup;});
      if(S.favoriteTag!=="all") list=list.filter(function(f){var ts=favoriteTags(f);return S.favoriteTag==="__none"?!ts.length:ts.indexOf(S.favoriteTag)>=0;});
    }
    if(view==="recent") list.sort(function(a,b){return (b.addedAt||0)-(a.addedAt||0);});
    var tCnt=tagCounts(favs), tagNames=allTagNames(favs);
    panel.hidden=false; $("overlap-panel").hidden=true; $("stats-panel").hidden=true; $("random-panel").hidden=true; var qp0=$("quality-panel"); if(qp0) qp0.hidden=true; var ip0=$("intake-panel"); if(ip0) ip0.hidden=true; var bp0=$("backup-panel"); if(bp0) bp0.hidden=true; var chp0=$("charts-panel"); if(chp0) chp0.hidden=true; $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true; var axf=$("alpha-index"); if(axf) axf.hidden=true;
    var tabs=[["all","全部"],["recent","最近收藏"],["played","最近播放"],["group","自定义分组"],["tag","按标签"],["brand","按品牌"],["kind","按类型"],["year","按年份"]];
    var tabsHtml='<div class="fav-tabs" role="tablist" aria-label="收藏视图">'+tabs.map(function(t){return '<button type="button" role="tab" class="fav-tab'+(view===t[0]?' on':'')+'" data-fav-view="'+t[0]+'" aria-selected="'+(view===t[0]?'true':'false')+'">'+t[1]+'</button>';}).join("")+'</div>';
    var groupBar="";
    if(view==="group"){
      groupBar='<div class="favorite-groups"><input id="favorite-group-new" class="sel" placeholder="新建分组名称" maxlength="24"><button id="favorite-group-add" class="ghost small">新建分组</button><span class="d-note fav-group-tip">分组可改颜色、排序、重命名或删除；删除后组内收藏回到「未分组」。</span></div>';
    } else if(view==="tag"){
      groupBar='<div class="favorite-groups"><span class="d-note fav-tag-tip">标签在每条收藏下方的输入框里添加（支持逗号 / 顿号分隔多个）；重命名或删除标签会作用于所有收藏。</span></div>';
    } else if(view==="all"||view==="recent"){
      var filterOpts='<option value="all">全部分组</option><option value="未分组"'+(S.favoriteGroup==="未分组"?' selected':'')+'>未分组</option>'+groups.map(function(g){return '<option value="'+esc(g)+'"'+(S.favoriteGroup===g?' selected':'')+'>'+esc(g)+'</option>';}).join("");
      var tagOpts='<option value="all">全部标签</option><option value="__none"'+(S.favoriteTag==="__none"?' selected':'')+'>未打标签</option>'+tagNames.map(function(t){return '<option value="'+esc(t)+'"'+(S.favoriteTag===t?' selected':'')+'>'+esc(t)+' ('+tCnt[t]+')</option>';}).join("");
      groupBar='<div class="favorite-groups"><select id="favorite-group-filter" class="sel" title="按分组筛选">'+filterOpts+'</select><select id="favorite-tag-filter" class="sel" title="按标签筛选">'+tagOpts+'</select><input id="favorite-group-new" class="sel" placeholder="新建分组名称" maxlength="24"><button id="favorite-group-add" class="ghost small">新建分组</button></div>';
    }
    var byKind={}; list.forEach(function(f){var k=f.kindLabel||kindDisplay(f)||'其他';byKind[k]=(byKind[k]||0)+1;});
    var kindSummary=Object.keys(byKind).slice(0,5).map(function(k){return '<span class="favorite-stat"><b>'+byKind[k]+'</b>'+esc(k)+'</span>';}).join('');
    var sections=[];
    if(view==="group"){
      ["未分组"].concat(groups).forEach(function(g){
        var items=favs.filter(function(f){return favoriteGroupName(f)===g;});
        if(g!=="未分组" && !items.length) return;
        if(g==="未分组" && !items.length && !groups.length) return;
        sections.push({title:g, items:items, kind:"group"});
      });
      if(!sections.length) sections.push({title:"未分组", items:[], kind:"group"});
    } else if(view==="tag"){
      tagNames.forEach(function(t){
        var items=favs.filter(function(f){return favoriteTags(f).indexOf(t)>=0;});
        sections.push({title:t, items:items, kind:"tag"});
      });
      var untagged=favs.filter(function(f){return !favoriteTags(f).length;});
      if(untagged.length || !tagNames.length) sections.push({title:"未打标签", items:untagged, kind:"untagged"});
    } else if(view==="brand"||view==="kind"||view==="year"){
      var map={}, order=[];
      list.forEach(function(f){
        var k = view==="brand" ? (f.brand||"未分类") : view==="kind" ? (f.kindLabel||kindDisplay(f)||"其他") : (f.year?String(f.year):"年份未知");
        if(!map[k]){map[k]=[];order.push(k);} map[k].push(f);
      });
      if(view==="brand") order.sort(function(a,b){return a.localeCompare(b,"zh-Hans-CN");});
      else if(view==="year") order.sort(function(a,b){ if(a==="年份未知")return 1; if(b==="年份未知")return -1; return parseInt(b,10)-parseInt(a,10);});
      else order.sort(function(a,b){return map[b].length-map[a].length;});
      order.forEach(function(k){sections.push({title:k, items:map[k], kind:"plain"});});
    }
    var body="";
    if(!list.length){
      var favEmpty;
      if(view==="played") favEmpty={title:"还没有播放记录",text:"在文件浏览或档案卡片中播放一次铃声后，这里会记录最近听过的声音。",actions:'<button type="button" class="primary-action small" data-fav-browse="1">去浏览铃声</button>'};
      else if(view==="recent") favEmpty={title:"还没有最近收藏",text:"新收藏的铃声会按时间排在最前面。",actions:'<button type="button" class="primary-action small" data-fav-browse="1">去浏览铃声</button>'};
      else if((view==="all"||view==="recent") && (S.favoriteGroup!=="all"||S.favoriteTag!=="all")) favEmpty={title:"该筛选下暂无收藏",text:"切换分组或标签筛选，或把其他收藏改到这个分组 / 打上这个标签。",actions:'<button type="button" class="ghost small" data-fav-reset="1">查看全部收藏</button>'};
      else if(view==="tag") favEmpty={title:"还没有任何标签",text:"在「全部」视图里，每条收藏下方都有标签输入框：输入后回车即可打标签。",actions:'<button type="button" class="ghost small" data-fav-view="all">去全部收藏</button>'};
      else favEmpty={title:"还没有收藏铃声",text:"在文件浏览或播放栏中点击“收藏”，喜欢的声音会出现在这里。",actions:'<button type="button" class="primary-action small" data-fav-browse="1">去浏览铃声</button>'};
      body=stateBox({kind:"empty",title:favEmpty.title,text:favEmpty.text,actions:favEmpty.actions});
    } else if(view==="all"||view==="recent"||view==="played"){
      body='<div class="favorite-list">'+list.map(function(f,i){return favRowHtml(f,i,groups,{recent:view==="played", noGroup:view==="played", noRemove:view==="played"});}).join("")+'</div>';
    } else {
      body=sections.map(function(sec,si){
        var head;
        if(sec.kind==="group" && sec.title!=="未分组"){
          var renaming=S.favRenaming===sec.title;
          head=renaming
            ? '<div class="fav-section-head fav-section-rename"><input class="sel fav-rename-input" id="fav-rename-input" data-old="'+esc(sec.title)+'" value="'+esc(sec.title)+'" maxlength="24" aria-label="分组新名称"><button type="button" class="primary-action small" data-fav-rename-save="'+esc(sec.title)+'">保存</button><button type="button" class="ghost small" data-fav-rename-cancel="1">取消</button></div>'
            : '<div class="fav-section-head">'+groupColorDot(sec.title)+'<b>'+esc(sec.title)+'</b><span>'+sec.items.length+' 条</span><span class="fav-section-tools"><label class="fav-color-label" title="设置分组颜色"><input type="color" class="fav-color-input" data-fav-group-color="'+esc(sec.title)+'" value="'+esc(groupColorShow(sec.title))+'" aria-label="分组颜色"></label>'+favSectionMoveBtns(sec.title,si-1,Math.max(1,groups.length),"fav-group-move")+'<button type="button" class="ghost small" data-fav-rename="'+esc(sec.title)+'">重命名</button><button type="button" class="ghost small fav-danger" data-fav-group-delete="'+esc(sec.title)+'" title="删除分组，组内收藏回到「未分组」">删除</button></span></div>';
        } else if(sec.kind==="tag"){
          var renTag=S.favTagRenaming===sec.title;
          head=renTag
            ? '<div class="fav-section-head fav-section-rename"><input class="sel fav-rename-input" id="fav-tag-rename-input" data-old="'+esc(sec.title)+'" value="'+esc(sec.title)+'" maxlength="24" aria-label="标签新名称"><button type="button" class="primary-action small" data-fav-tag-rename-save="'+esc(sec.title)+'">保存</button><button type="button" class="ghost small" data-fav-tag-rename-cancel="1">取消</button></div>'
            : '<div class="fav-section-head"><span class="fav-tag-dot" aria-hidden="true">#</span><b>'+esc(sec.title)+'</b><span>'+sec.items.length+' 条</span><span class="fav-section-tools"><button type="button" class="ghost small" data-fav-tag-rename="'+esc(sec.title)+'">重命名</button><button type="button" class="ghost small fav-danger" data-fav-tag-delete="'+esc(sec.title)+'" title="删除标签（作用于所有收藏）">删除</button></span></div>';
        } else if(sec.kind==="untagged"){
          head='<div class="fav-section-head"><b>'+esc(sec.title)+'</b><span>'+sec.items.length+' 条</span><span class="d-note fav-group-tip">没有标签的收藏会列在这里，可在各行输入框里补标签。</span></div>';
        } else {
          head='<div class="fav-section-head"><b>'+esc(sec.title)+'</b><span>'+sec.items.length+' 条</span></div>';
        }
        var rows=sec.items.length?'<div class="favorite-list">'+sec.items.map(function(f,i){return favRowHtml(f,i,groups,{});}).join("")+'</div>':stateBox({kind:"empty",extra:"state-compact",text:"该分组暂无收藏"});
        return '<section class="fav-section">'+head+rows+'</section>';
      }).join("");
    }
    panel.innerHTML='<div class="panel-head favorites-head"><div><span class="panel-kicker">PERSONAL COLLECTION</span><h3>收藏铃声 <span class="d-note">· '+list.length+' 条</span></h3></div><div class="favorite-head-actions"><button class="primary-action small" id="favorites-play-all"'+(list.length?'':' disabled')+'>全部播放</button></div></div>'+tabsHtml+groupBar+'<div class="favorite-summary"><div><strong>'+list.length+'</strong><span>当前列表</span></div><div><strong>'+favs.length+'</strong><span>收藏总数</span></div><div><strong>'+groups.length+'</strong><span>自定义分组</span></div><div><strong>'+tagNames.length+'</strong><span>标签总数</span></div>'+kindSummary+'</div><datalist id="fav-tag-datalist"></datalist>'+body;
    var playAll=$('favorites-play-all'); if(playAll) playAll.onclick=function(){if(!list.length)return;S.playlist=queueClean(list);S.playlistIndex=-1;queueSave();playNext();};
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-view]"),function(btn){btn.onclick=function(){S.favoriteView=btn.getAttribute("data-fav-view");if(S.favoriteView!=="all"&&S.favoriteView!=="recent"){S.favoriteGroup="all";S.favoriteTag="all";}renderFavorites();};});
    var gf=$("favorite-group-filter"); if(gf) gf.onchange=function(){S.favoriteGroup=this.value;renderFavorites();};
    var tf=$("favorite-tag-filter"); if(tf) tf.onchange=function(){S.favoriteTag=this.value;renderFavorites();};
    var ga=$("favorite-group-add"); if(ga) ga.onclick=function(){var input=$("favorite-group-new"),name=(input.value||"").trim();if(!name)return;var next=groups;if(next.indexOf(name)<0)next.push(name);saveGroupsOrder(next);input.value="";S.favoriteView="group";S.favoriteGroup="all";S.favoriteTag="all";renderFavorites();notify("已创建分组："+name,"success",1800);};
    function groupDelete(name){
      if(!window.confirm("删除分组「"+name+"」？组内收藏会回到「未分组」，收藏本身不会删除。"))return;
      var next=groups.filter(function(g){return g!==name;});
      saveGroupsOrder(next);
      var list2=getFavorites();list2.forEach(function(f){if(f.group===name)f.group="未分组";});localStorage.catalogFavorites=JSON.stringify(list2);
      var m=groupMetaLoad(); delete m.colors[name]; m.order=(m.order||[]).filter(function(g){return g!==name;}); groupMetaSave(m);
      if(S.favoriteGroup===name)S.favoriteGroup="all";
      renderFavorites();notify("已删除分组："+name,"success",1800);
    }
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-group-delete]"),function(btn){btn.onclick=function(){groupDelete(btn.getAttribute("data-fav-group-delete"));};});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-group-move]"),function(btn){btn.onclick=function(){var name=btn.getAttribute("data-fav-group-move"),dir=parseInt(btn.getAttribute("data-dir"),10)||0,cur=groups.slice(),i=cur.indexOf(name),j=i+dir;if(i<0||j<0||j>=cur.length)return;var tmp=cur[i];cur[i]=cur[j];cur[j]=tmp;saveGroupsOrder(cur);renderFavorites();};});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-group-color]"),function(inp){inp.onchange=function(){setGroupColor(inp.getAttribute("data-fav-group-color"),inp.value);renderFavorites();};});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-rename]"),function(btn){btn.onclick=function(){S.favRenaming=btn.getAttribute("data-fav-rename");renderFavorites();var input=$("fav-rename-input");if(input){input.focus();input.select();}};});
    var favReset=panel.querySelector("[data-fav-reset]"); if(favReset) favReset.onclick=function(){S.favoriteGroup="all";S.favoriteTag="all";S.favoriteView="all";renderFavorites();};
    var favBrowse=panel.querySelector("[data-fav-browse]"); if(favBrowse) favBrowse.onclick=function(){S.favoriteOnly=false;S.favoriteView="all";S.favoriteGroup="all";S.favoriteTag="all";S.analysis="";syncArchiveNavigation("all");render();};
    var renameInput=$("fav-rename-input");
    function commitRename(oldName){
      var name=(renameInput && renameInput.value || "").trim();
      if(!name||name===oldName){S.favRenaming="";renderFavorites();return;}
      if(name==="未分组"){notify("“未分组”为保留名称","error",1800);return;}
      var groupsNow=groups;
      if(groupsNow.indexOf(name)>=0){notify("已存在同名分组："+name,"error",1800);return;}
      saveGroupsOrder(groupsNow.map(function(g){return g===oldName?name:g;}));
      var list2=getFavorites();list2.forEach(function(f){if(f.group===oldName)f.group=name;});localStorage.catalogFavorites=JSON.stringify(list2);
      var m=groupMetaLoad(); if(m.colors[oldName]){m.colors[name]=m.colors[oldName];delete m.colors[oldName];groupMetaSave(m);}
      if(S.favoriteGroup===oldName)S.favoriteGroup=name;
      S.favRenaming="";renderFavorites();notify("已重命名分组："+name,"success",1800);
    }
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-rename-save]"),function(btn){btn.onclick=function(){commitRename(btn.getAttribute("data-fav-rename-save"));};});
    var cancelRename=panel.querySelector("[data-fav-rename-cancel]"); if(cancelRename) cancelRename.onclick=function(){S.favRenaming="";renderFavorites();};
    if(renameInput){ renameInput.onkeydown=function(ev){ if(ev.key==="Enter"){ev.preventDefault();commitRename(renameInput.getAttribute("data-old")||S.favRenaming);} else if(ev.key==="Escape"){S.favRenaming="";renderFavorites();} }; }
    /* ----- 标签操作 ----- */
    function tagAddFromInput(key,input){
      if(!input)return;
      var names=tagsParseInput(input.value);
      if(!names.length)return;
      var r=addFavoriteTags(key,names);
      if(r.added.length)notify("已添加标签："+r.added.join("、")+(r.skipped.length?"（超上限未加："+r.skipped.join("、")+"）":""),"success",1800);
      else if(r.skipped.length)notify("每条收藏最多 "+TAG_MAX_PER_ITEM+" 个标签，已忽略："+r.skipped.join("、"),"info",2200);
      renderFavorites();
    }
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-add]"),function(btn){btn.onclick=function(){var key=btn.getAttribute("data-fav-tag-add"),inp=null;Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-input]"),function(x){if(x.getAttribute("data-fav-tag-input")===key)inp=x;});tagAddFromInput(key,inp);};});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-input]"),function(inp){inp.onkeydown=function(ev){ if(ev.key==="Enter"){ev.preventDefault();tagAddFromInput(inp.getAttribute("data-fav-tag-input"),inp);} };});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-remove]"),function(btn){btn.onclick=function(){var key=btn.getAttribute("data-fav-tag-remove"),tag=btn.getAttribute("data-tag");if(removeFavoriteTag(key,tag)){notify("已移除标签："+tag,"info",1400);renderFavorites();}};});
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-rename]"),function(btn){btn.onclick=function(){S.favTagRenaming=btn.getAttribute("data-fav-tag-rename");renderFavorites();var input=$("fav-tag-rename-input");if(input){input.focus();input.select();}};});
    var tagRenameInput=$("fav-tag-rename-input");
    function commitTagRename(oldName){
      var name=tagsCleanName(tagRenameInput?tagRenameInput.value:"");
      if(!name||name===oldName){S.favTagRenaming="";renderFavorites();return;}
      if(name==="未打标签"){notify("“未打标签”为保留名称","error",1800);return;}
      if(tagNames.indexOf(name)>=0){notify("已存在同名标签："+name,"error",1800);return;}
      var hit=renameTagEverywhere(oldName,name);
      if(S.favoriteTag===oldName)S.favoriteTag=name;
      S.favTagRenaming="";renderFavorites();notify("已重命名标签："+name+"（影响 "+hit+" 条收藏）","success",2000);
    }
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-rename-save]"),function(btn){btn.onclick=function(){commitTagRename(btn.getAttribute("data-fav-tag-rename-save"));};});
    var cancelTagRename=panel.querySelector("[data-fav-tag-rename-cancel]"); if(cancelTagRename) cancelTagRename.onclick=function(){S.favTagRenaming="";renderFavorites();};
    if(tagRenameInput){ tagRenameInput.onkeydown=function(ev){ if(ev.key==="Enter"){ev.preventDefault();commitTagRename(tagRenameInput.getAttribute("data-old")||S.favTagRenaming);} else if(ev.key==="Escape"){S.favTagRenaming="";renderFavorites();} }; }
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-tag-delete]"),function(btn){btn.onclick=function(){var tag=btn.getAttribute("data-fav-tag-delete");if(!window.confirm("删除标签「"+tag+"」？会从所有收藏上移除该标签，收藏本身不会删除。"))return;var hit=deleteTagEverywhere(tag);if(S.favoriteTag===tag)S.favoriteTag="all";renderFavorites();notify("已删除标签："+tag+"（影响 "+hit+" 条收藏）","success",1800);};});
    refreshTagDatalist();
    Array.prototype.forEach.call(panel.querySelectorAll("[data-fav-group]"),function(sel){sel.value=favoriteGroupName(getFavorites().find(function(f){return f.key===sel.getAttribute("data-fav-group");})||{});sel.onchange=function(){setFavoriteGroup(sel.getAttribute("data-fav-group"),sel.value);notify("已更新收藏分组","success",1400);if(S.favoriteGroup!=="all"||S.favoriteView==="group")renderFavorites();};});
  }
  function renderQueueDrawer(){
    var body=$("queue-drawer-body"); if(!body)return;
    var list=S.playlist;
    body.innerHTML='<div class="queue-intro">按加入顺序连续播放 · '+list.length+' 条</div>'+(list.length?'<div class="favorite-list queue-list">'+list.map(function(f,i){return '<div class="favorite-row queue-row"><span class="queue-index">'+String(i+1).padStart(2,"0")+'</span><div class="favorite-main"><b>'+esc(f.n||"未知文件")+'</b><span>'+esc([f.d,kindDisplay(f)].filter(Boolean).join(" · "))+'</span></div><button class="primary-action small" data-drawer-queue-play="'+i+'">播放</button><button class="ghost small" data-drawer-queue-remove="'+i+'">移除</button></div>';}).join('')+'</div><button id="drawer-queue-clear" class="ghost small">清空队列</button>':stateBox({kind:"empty",extra:"state-compact",title:"播放队列为空",text:"在文件浏览中点「队列」加入音频；队列会自动保存在本机浏览器，刷新不丢。",actions:'<button type="button" class="primary-action small" data-queue-browse="1">去文件浏览</button>'}));
  }
  function openQueueDrawer(){var dr=$("queue-drawer"),mask=$("queue-mask");if(!dr||!mask)return;renderQueueDrawer();dr.classList.add("open");mask.hidden=false;dr.setAttribute("aria-hidden","false");}
  function closeQueueDrawer(){var dr=$("queue-drawer"),mask=$("queue-mask");if(!dr||!mask)return;dr.classList.remove("open");mask.hidden=true;dr.setAttribute("aria-hidden","true");}
  function renderPlaylist(){
    var panel=$("file-panel"); if(!panel || !S.playlistOnly)return;
    panel.hidden=false; $("overlap-panel").hidden=true; $("stats-panel").hidden=true; $("random-panel").hidden=true; var qp0=$("quality-panel"); if(qp0) qp0.hidden=true; var ip0=$("intake-panel"); if(ip0) ip0.hidden=true; var bp0=$("backup-panel"); if(bp0) bp0.hidden=true; var chp0=$("charts-panel"); if(chp0) chp0.hidden=true; $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true; var axf=$("alpha-index"); if(axf) axf.hidden=true;
    panel.innerHTML='<div class="panel-head playlist-head"><div><span class="panel-kicker">PLAYBACK QUEUE</span><h3>播放队列 <span class="d-note">· '+S.playlist.length+' 条</span></h3></div>'+(S.playlist.length?'<button class="ghost small" id="queue-clear">清空队列</button>':'')+'</div>'+(S.playlist.length?'<div class="queue-intro">按加入顺序连续播放，播放结束后自动进入下一首。</div><div class="favorite-list queue-list">'+S.playlist.map(function(f,i){return '<div class="favorite-row queue-row"><span class="queue-index">'+String(i+1).padStart(2,'0')+'</span><div class="favorite-main"><b>'+esc(f.n||"未知文件")+'</b><span>'+esc([f.d,kindDisplay(f)].filter(Boolean).join(" · "))+'</span></div><button class="primary-action small" data-queue-play="'+i+'">播放</button><button class="ghost small" data-queue-remove="'+i+'">移除</button></div>';}).join('')+'</div>':stateBox({kind:"empty",title:"播放队列为空",text:"在文件浏览中点「队列」加入音频；队列会自动保存在本机浏览器，刷新不丢。",actions:'<button type="button" class="primary-action small" id="queue-empty-files">去文件浏览</button>'}));
    var clear=$('queue-clear'); if(clear) clear.onclick=function(){S.playlist=[];S.playlistIndex=-1;queueSave();renderPlaylist();};
    var qEmptyFiles=$('queue-empty-files'); if(qEmptyFiles) qEmptyFiles.onclick=function(){S.favoriteOnly=false;S.playlistOnly=false;S.detailReturn="";S.analysis="files";if(!S.filePkg)S.pendingFilePkg=firstVisiblePkg()||"";syncArchiveNavigation("files");render();window.scrollTo({top:0,behavior:"smooth"});};
  }
  function removeFavorite(key){
    var list=getFavorites().filter(function(f){return f.key!==key;});
    localStorage.catalogFavorites=JSON.stringify(list);
    var o=tagsLoad(); if(o[key]){delete o[key];tagsSave(o);}
    renderFavorites();
  }
  function downloadText(name,text,type){downloadTextFile(name,text,type);}
  function exportFavoritesJson(){
    var favs=getFavorites(), groups=groupsByDisplayOrder(), meta=groupMetaLoad(), o=tagsLoad(), tags={};
    favs.forEach(function(f){ var ts=favoriteTags(f); if(ts.length)tags[f.key]=ts; });
    var payload={app:"铃声档案馆",kind:"catalogFavorites",exported_at:statLocalIso(),count:favs.length,groups:groups,group_meta:{colors:meta.colors||{},order:meta.order||[]},tags:tags,favorites:favs};
    downloadText('catalog_favorites.json',JSON.stringify(payload,null,2),'application/json;charset=utf-8');
  }
  function exportFavoritesCsv(){
    var rows=getFavorites(), headers=['key','p','sp','d','n','e','s','brand','year','kind','kindLabel','group','tags'];
    var csv = csvRows([headers].concat(rows.map(function (r) {
      return headers.map(function (k) { return k === "tags" ? favoriteTags(r).join(";") : r[k]; });
    })));
    downloadText('catalog_favorites.csv','\ufeff'+csv,'text/csv;charset=utf-8');
  }
  function parseCsvLine(line){var out=[],cur='',quoted=false;for(var i=0;i<line.length;i++){var c=line[i];if(c==='"'&&quoted&&line[i+1]==='"'){cur+='"';i++;}else if(c==='"'){quoted=!quoted;}else if(c===','&&!quoted){out.push(cur);cur='';}else cur+=c;}out.push(cur);return out;}
  function importFavoritesText(text,name){
    var rows=[], extraTags={}, extraGroups=[], extraMeta=null;
    if(/\.json$/i.test(name)){
      var data=JSON.parse(text);
      if(Array.isArray(data)) rows=data;
      else if(data && typeof data==="object" && Array.isArray(data.favorites)){
        rows=data.favorites;
        if(data.tags && typeof data.tags==="object") extraTags=data.tags;
        if(Array.isArray(data.groups)) extraGroups=data.groups;
        if(data.group_meta && typeof data.group_meta==="object") extraMeta=data.group_meta;
      } else throw new Error('JSON 必须是收藏数组，或含 favorites 数组的备份对象');
    }
    else {var lines=text.replace(/^\ufeff/,'').split(/\r?\n/).filter(Boolean), headers=parseCsvLine(lines.shift()||'');rows=lines.map(function(line){var vals=parseCsvLine(line),r={};headers.forEach(function(h,i){r[h]=vals[i]||'';});return r;});}
    var valid=rows.filter(function(r){return r&&r.p&&r.n;}).map(function(r){r.key=r.key||favKey(r);return r;});
    var merged=getFavorites(), seen={};merged.forEach(function(r){seen[r.key]=1;});valid.forEach(function(r){if(!seen[r.key]){merged.push(r);seen[r.key]=1;}});
    var grp=groupsByDisplayOrder();
    extraGroups.forEach(function(g){ g=String(g||'').trim(); if(g&&g!=="未分组"&&grp.indexOf(g)<0)grp.push(g); });
    merged.forEach(function(r){if(r.group&&r.group!=="未分组"&&grp.indexOf(r.group)<0)grp.push(r.group);});
    saveGroupsOrder(grp);
    if(extraMeta){
      var m=groupMetaLoad(), changed=false;
      if(extraMeta.colors && typeof extraMeta.colors==="object"){Object.keys(extraMeta.colors).forEach(function(g){ if(/^#[0-9a-fA-F]{6}$/.test(extraMeta.colors[g])){m.colors[g]=String(extraMeta.colors[g]).toLowerCase();changed=true;} });}
      if(Array.isArray(extraMeta.order)){ var ord=(m.order||[]).slice(); extraMeta.order.forEach(function(g){ if(ord.indexOf(g)<0)ord.push(g); }); m.order=ord; changed=true; }
      if(changed)groupMetaSave(m);
    }
    /* 标签：合并（不覆盖已有标签，遵守每条上限） */
    var addTagCount=0;
    valid.forEach(function(r){
      var ts=[];
      if(Array.isArray(extraTags[r.key])) ts=ts.concat(extraTags[r.key]);
      if(r.tags) ts=ts.concat(String(r.tags).split(/[;,、，]+/));
      ts=ts.map(tagsCleanName).filter(Boolean);
      if(ts.length){ var res=addFavoriteTags(r.key,ts); addTagCount+=res.added.length; }
    });
    localStorage.catalogFavorites=JSON.stringify(merged);renderFavorites();
    notify('已导入 '+valid.length+' 条收藏（去重后共 '+merged.length+' 条'+(addTagCount?'，新增 '+addTagCount+' 个标签':'')+'）。','success',2600);
  }
  function firstAudio(pkgId, cb, onEmpty){ filesFor(SUB[pkgId]?SUB[pkgId].pkg:pkgId,function(rows){var f=rows.find(function(x){return playable(x) && x.n && (!SUB[pkgId] || x.sp===pkgId);}); if(f)cb(f); else { var any=rows.find(function(x){return x.e && x.n && (!SUB[pkgId] || x.sp===pkgId);}); if(onEmpty){ onEmpty(any||null); return; } if(any) updateNowPlaying(any, unsupportedReason(any)); }}); }
  function playPackage(pkgId){ firstAudio(pkgId, playFile); }
  /* ---------- 统计看板 ---------- */
  var STATS_CACHE = null;
  function statsAgg() {
    if (STATS_CACHE) return STATS_CACHE;
    var agg = {
      brandPkg: {}, brandAudio: {}, kind: {}, fmt: {}, year: {}, yearAudio: {},
      playable: 0, totalAudio: 0, conf: { high: 0, mid: 0, low: 0, none: 0 },
      withYear: 0, rangeYear: 0, noYear: 0, formatCount: 0, sizeBytes: 0
    };
    C.packages.forEach(function (p) {
      var b = p.brand || "未分类";
      agg.brandPkg[b] = (agg.brandPkg[b] || 0) + 1;
      agg.brandAudio[b] = (agg.brandAudio[b] || 0) + (p.audio || 0);
      agg.sizeBytes += p.size_bytes || 0;
      agg.conf[p.c || "none"] = (agg.conf[p.c || "none"] || 0) + 1;
      if (p.y !== null && p.y !== undefined) { agg.year[p.y] = (agg.year[p.y] || 0) + 1; agg.yearAudio[p.y] = (agg.yearAudio[p.y] || 0) + (p.audio || 0); agg.withYear++; }
      else if (p.r) { agg.rangeYear++; agg.withYear++; }
      else { agg.noYear++; }
      var fm = p.formats || {};
      Object.keys(fm).forEach(function (k) { agg.fmt[k] = (agg.fmt[k] || 0) + fm[k]; agg.totalAudio += fm[k]; if (isPlayableExt(k)) agg.playable += fm[k]; });
      var kd = p.kinds || {};
      Object.keys(kd).forEach(function (k) { agg.kind[k] = (agg.kind[k] || 0) + kd[k]; });
    });
    agg.formatCount = Object.keys(agg.fmt).length;
    agg.brandCount = Object.keys(agg.brandPkg).length;
    agg.brandList = Object.keys(agg.brandPkg).sort(function (a, b) { return agg.brandPkg[b] - agg.brandPkg[a]; });
    agg.kindList = Object.keys(agg.kind).sort(function (a, b) { return agg.kind[b] - agg.kind[a]; });
    agg.fmtList = Object.keys(agg.fmt).sort(function (a, b) { return agg.fmt[b] - agg.fmt[a]; });
    agg.years = Object.keys(agg.year).map(Number).sort(function (a, b) { return a - b; });
    STATS_CACHE = agg;
    return agg;
  }
  function statsBar(label, value, max, note, attrs, cls) {
    var pct = max > 0 ? Math.max(2, Math.round(value / max * 1000) / 10) : 0;
    return '<div class="stat-bar-row' + (cls ? " " + cls : "") + '"' + (attrs || "") + '><span class="stat-bar-label" title="' + esc(label) + '">' + esc(label) + '</span><span class="stat-bar-track"><i style="width:' + pct + '%"></i></span><span class="stat-bar-value">' + esc(note !== undefined ? note : fmtNum(value)) + '</span></div>';
  }
  /* ---- 统计看板 SVG 图表与摘要导出（第 22 步） ---- */
  var STAT_KIND_COLORS = { ringtone: "#3b82f6", notification: "#8b5cf6", alarm: "#f59e0b", ui: "#10b981", boot: "#ef4444", keytone: "#06b6d4", camera: "#ec4899", assistant: "#14b8a6", music: "#84cc16", alarm_voice: "#f97316", app_sound: "#64748b", other: "#94a3b8" };
  function statKindColor(k) { return STAT_KIND_COLORS[k] || "#64748b"; }
  function statPct(v, total) { return total > 0 ? Math.round(v / total * 1000) / 10 : 0; }
  function statTrunc(s, maxUnits) {
    s = String(s === null || s === undefined ? "" : s);
    var units = 0, out = "";
    for (var i = 0; i < s.length; i++) {
      var ch = s.charAt(i), u = ch.charCodeAt(0) > 255 ? 1 : 0.56;
      if (units + u > maxUnits) return out.slice(0, Math.max(0, out.length - 1)) + "…";
      units += u; out += ch;
    }
    return out;
  }
  function statLocalIso() {
    var d = new Date(), p = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + "T" + p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds());
  }
  function statStamp() {
    var d = new Date(), p = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + "-" + p(d.getHours()) + p(d.getMinutes());
  }
  function statSvgHBars(items, opts) {
    // 宽 520 坐标系：宽屏两列面板约 500px 时字号≈设计值；移动端等比缩小仍可读
    opts = opts || {};
    var W = 520, rowH = 34, labelW = opts.labelW || 118, valW = opts.valW || 112;
    var barX = labelW + 10, barW = W - barX - valW - 8;
    var max = 0; items.forEach(function (it) { if (it.value > max) max = it.value; });
    var H = items.length * rowH + 8;
    var rows = items.map(function (it, i) {
      var y = 4 + i * rowH, cy = y + rowH / 2;
      var w = max > 0 ? Math.max(it.value > 0 ? 2 : 0, Math.round(it.value / max * barW * 10) / 10) : 0;
      var cls = "svg-fill" + (it.muted ? " is-muted" : "");
      var fillStyle = it.color ? ' style="fill:' + it.color + '"' : "";
      var label = statTrunc(it.label, labelW / 15 - 0.8);
      var g = '<text class="svg-label" x="0" y="' + (cy + 4.6) + '">' + esc(label) + '</text>' +
        '<rect class="svg-track" x="' + barX + '" y="' + (cy - 5.5) + '" width="' + barW + '" height="11" rx="5.5"></rect>' +
        '<rect class="' + cls + '"' + fillStyle + ' x="' + barX + '" y="' + (cy - 5.5) + '" width="' + w + '" height="11" rx="5.5"></rect>' +
        '<text class="svg-value" x="' + (W - 1) + '" y="' + (cy + 4.4) + '" text-anchor="end">' + esc(it.note !== undefined ? it.note : fmtNum(it.value)) + '</text>';
      var extra = it.attrs ? it.attrs + ' role="button" tabindex="0"' : '';
      return '<g class="svg-hbar' + (it.attrs ? " is-clickable" : "") + '"' + extra + '>' + (it.title ? '<title>' + esc(it.title) + '</title>' : '') + g + '</g>';
    }).join("");
    return '<svg class="stat-svg stat-svg-hbars" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(opts.ariaLabel || "条形统计图") + '" preserveAspectRatio="xMinYMin meet">' + rows + '</svg>';
  }
  function statSvgYears(a, yMin, yMax) {
    // 坐标系按宽屏设计宽度 1040 绘制，窄屏等比缩小，保证字号与柱宽比例稳定
    var W = 1040, H = 268, padL = 6, padR = 6, top = 46, base = 222;
    var cols = [];
    for (var y = yMin; y <= yMax; y++) cols.push(y);
    var n = cols.length || 1;
    var colW = (W - padL - padR) / n;
    var max = 0; cols.forEach(function (yy) { max = Math.max(max, a.year[yy] || 0); });
    var peakY = 0, peakV = 0;
    var out = cols.map(function (yy, i) {
      var v = a.year[yy] || 0;
      if (v > peakV) { peakV = v; peakY = yy; }
      var x = padL + i * colW;
      var bh = v ? Math.max(2.4, Math.round(v / (max || 1) * (base - top) * 10) / 10) : 1;
      var bw = Math.max(8, colW - 7);
      var bx = x + (colW - bw) / 2;
      var tick = (yy === yMin || yy === yMax || (yy - yMin) % 4 === 0) ? yy : "";
      var inner = '<rect class="svg-year-hit" x="' + x.toFixed(2) + '" y="0" width="' + colW.toFixed(2) + '" height="' + base + '"></rect>' +
        '<title>' + yy + ' 年：' + fmtNum(v) + ' 个包 / ' + fmtNum(a.yearAudio[yy] || 0) + ' 个音频' + (v ? "（点击按该年份筛选）" : "") + '</title>' +
        '<rect class="svg-year-bar' + (v ? "" : " is-empty") + '" x="' + bx.toFixed(2) + '" y="' + (base - bh).toFixed(2) + '" width="' + bw.toFixed(2) + '" height="' + bh.toFixed(2) + '" rx="3"></rect>' +
        '<text class="svg-year-tick" x="' + (x + colW / 2).toFixed(2) + '" y="' + (base + 22) + '" text-anchor="middle">' + tick + '</text>';
      return '<g class="svg-year-col' + (v ? "" : " is-empty") + '" data-stat-year="' + yy + '" role="button" tabindex="' + (v ? "0" : "-1") + '" aria-label="' + yy + ' 年，' + v + ' 个包">' + inner + '</g>';
    }).join("");
    var peakText = peakV ? '<text class="svg-value svg-years-note" x="' + padL + '" y="20">峰值：' + peakY + ' 年 · ' + fmtNum(peakV) + ' 包　｜　悬停/轻点看每年包数与音频数，点击柱子按该年份筛选</text>' : "";
    return '<svg class="stat-svg stat-svg-years" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="年份分布柱状图" preserveAspectRatio="xMinYMin meet">' + peakText + out + '</svg>';
  }
  function statSvgKindDonut(items, total) {
    if (!total) return '<p class="stat-hint">暂无类型统计。</p>';
    var size = 300, c = size / 2, r = 100, sw = 40, C = 2 * Math.PI * r;
    var off = 0, gap = items.length > 1 ? 1.6 : 0;
    var segs = items.map(function (it) {
      var len = it.value / total * C;
      var dash = Math.max(len - gap, 0.6);
      var seg = '<circle class="svg-donut-seg" data-stat-kind="' + esc(it.key) + '" cx="' + c + '" cy="' + c + '" r="' + r + '" fill="none" stroke="' + it.color + '" stroke-width="' + sw + '" stroke-dasharray="' + dash.toFixed(2) + ' ' + (C - dash).toFixed(2) + '" stroke-dashoffset="' + (-off).toFixed(2) + '" transform="rotate(-90 ' + c + ' ' + c + ')"><title>' + esc(it.label) + '：' + fmtNum(it.value) + ' 个音频（' + statPct(it.value, total) + '%）</title></circle>';
      off += len;
      return seg;
    }).join("");
    return '<svg class="stat-svg stat-svg-donut" viewBox="0 0 ' + size + ' ' + size + '" role="img" aria-label="铃声类型占比环形图">' +
      '<circle class="svg-donut-bg" cx="' + c + '" cy="' + c + '" r="' + r + '" fill="none" stroke-width="' + sw + '"></circle>' + segs +
      '<text class="svg-donut-total" x="' + c + '" y="' + (c - 1) + '" text-anchor="middle">' + fmtNum(total) + '</text>' +
      '<text class="svg-donut-sub" x="' + c + '" y="' + (c + 17) + '" text-anchor="middle">个音频</text></svg>';
  }
  function statKindLegend(kindItems, total) {
    return '<div class="kind-legend">' + kindItems.map(function (it) {
      return '<button type="button" class="kind-legend-row" data-stat-kind="' + esc(it.key) + '"><i class="kind-legend-dot" style="background:' + it.color + '"></i><span class="kind-legend-name">' + esc(it.label) + '</span><span class="kind-legend-val">' + fmtNum(it.value) + '</span><span class="kind-legend-pct">' + statPct(it.value, total) + '%</span></button>';
    }).join("") + '</div>';
  }
  function statsSummaryData() {
    var st = C.stats, a = statsAgg();
    var metric = S.statBrandMetric === "audio" ? "audio" : "packages";
    var brandSorted = a.brandList.slice().sort(function (x, y) { return (metric === "audio" ? a.brandAudio[y] - a.brandAudio[x] : a.brandPkg[y] - a.brandPkg[x]); });
    var yMin = a.years.length ? a.years[0] : st.year_min, yMax = a.years.length ? a.years[a.years.length - 1] : st.year_max;
    var years = [];
    for (var y = yMin; y <= yMax; y++) years.push({ year: y, packages: a.year[y] || 0, audio: a.yearAudio[y] || 0 });
    return {
      title: "铃声档案馆 · 统计摘要",
      generated_at: C.generated_at || "",
      summary_at: statLocalIso(),
      overview: { packages: st.packages, subpackages: st.subpackages, audio: st.audio, brands: st.brands, os_families: st.os_families, year_min: st.year_min, year_max: st.year_max, with_year: a.withYear, no_year: a.noYear, range_year: a.rangeYear, playable_audio: a.playable, playable_pct: statPct(a.playable, a.totalAudio), format_count: a.formatCount, size_bytes: a.sizeBytes || st.size_bytes },
      by_src: st.by_src || {},
      by_conf: st.by_conf || {},
      brand_top: brandSorted.slice(0, 10).map(function (b) { return { brand: b, packages: a.brandPkg[b] || 0, audio: a.brandAudio[b] || 0 }; }),
      brand_metric: metric,
      year_distribution: years,
      kind_distribution: a.kindList.map(function (k) { return { kind: k, label: C.labels.kind[k] || k, audio: a.kind[k], pct: statPct(a.kind[k], a.totalAudio) }; }),
      format_distribution: a.fmtList.map(function (f) { return { format: f, audio: a.fmt[f], pct: statPct(a.fmt[f], a.totalAudio), playable: isPlayableExt(f) }; }),
      dup_groups: C.dup_groups.length, overlap_pairs: OVERLAPS.length
    };
  }
  function statsSummaryText() {
    var d = statsSummaryData(), o = d.overview, st = C.stats;
    var lines = [];
    lines.push("【铃声档案馆 · 统计摘要】");
    lines.push("数据生成：" + String(d.generated_at || "—").replace("T", " ").replace(/\.\d+.*$/, "") + "　摘要导出：" + d.summary_at.slice(0, 16).replace("T", " "));
    lines.push("");
    lines.push("── 总览 ──");
    lines.push("· 整包 " + fmtNum(o.packages) + " 个 / 子包 " + fmtNum(o.subpackages) + " 个 / 音频 " + fmtNum(o.audio) + " 个（" + fmtSize(o.size_bytes) + "）");
    lines.push("· 品牌 " + fmtNum(o.brands) + " 个 · 系统家族 " + fmtNum(o.os_families) + " 个 · 格式 " + o.format_count + " 种 · 近重复组 " + fmtNum(d.dup_groups) + " / 重叠包对 " + fmtNum(d.overlap_pairs));
    lines.push("· 年份跨度 " + o.year_min + "–" + o.year_max + " · 有年份 " + fmtNum(o.with_year) + " 包（" + statPct(o.with_year, o.packages) + "%）· 未知 " + fmtNum(o.no_year) + " 包");
    lines.push("· 可试听 " + o.playable_pct + "%（" + fmtNum(o.playable_audio) + " / " + fmtNum(o.audio) + "；含内置合成与可选 ffmpeg 转码）");
    lines.push("");
    lines.push("── 年份来源 ──");
    lines.push(Object.keys(C.labels.src).filter(function (k) { return d.by_src[k]; }).map(function (k) { return C.labels.src[k] + " " + fmtNum(d.by_src[k]); }).join(" · "));
    lines.push("── 置信度 ──");
    lines.push("高 " + fmtNum(d.by_conf.high || 0) + " · 中 " + fmtNum(d.by_conf.mid || 0) + " · 低 " + fmtNum(d.by_conf.low || 0));
    lines.push("");
    lines.push("── 品牌 Top 10（按" + (d.brand_metric === "audio" ? "音频数" : "包数") + "）──");
    d.brand_top.forEach(function (b, i) { lines.push((i + 1) + ". " + b.brand + "：" + fmtNum(b.packages) + " 包 / " + fmtNum(b.audio) + " 音频"); });
    lines.push("");
    lines.push("── 年份分布（包数）──");
    lines.push(d.year_distribution.filter(function (y) { return y.packages > 0; }).map(function (y) { return y.year + ":" + y.packages; }).join(" "));
    lines.push("── 类型分布（音频数）──");
    lines.push(d.kind_distribution.map(function (k) { return k.label + " " + fmtNum(k.audio) + "（" + k.pct + "%）"; }).join("、"));
    lines.push("── 格式分布（音频数）──");
    lines.push(d.format_distribution.map(function (f) { return f.format.toUpperCase() + " " + fmtNum(f.audio) + "（" + f.pct + "%" + (f.playable ? "" : "，暂不可试听") + "）"; }).join("、"));
    lines.push("");
    lines.push("口径：以 " + fmtNum(st.packages) + " 个整包为基数（子包已计入父包）；类型与格式按包内文件数汇总。");
    return lines.join("\n");
  }
  function copyPlainText(text, okMsg) {
    function fallback() {
      try {
        var ta = document.createElement("textarea");
        ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.left = "-9999px"; ta.style.top = "0";
        document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, text.length);
        var ok = document.execCommand("copy");
        document.body.removeChild(ta);
        notify(ok ? (okMsg || "已复制") : "复制失败，请手动选择文本复制", ok ? "success" : "error", 2000);
      } catch (e) { notify("复制失败，请手动选择文本复制", "error", 2200); }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(function () { notify(okMsg || "已复制", "success", 1800); }).catch(fallback); }
    else fallback();
  }
  function downloadTextFile(name, text, mime) {
    try {
      var blob = new Blob([text], { type: (mime || "text/plain") + ";charset=utf-8" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click(); document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 800);
      notify("已导出 " + name, "success", 2000);
    } catch (e) { notify("导出失败：" + (e && e.message ? e.message : e), "error", 2400); }
  }
  /* ---------- 第 29 步（清单第 10 项）：统计看板导出 PNG（Canvas 2D 离屏绘制） ---------- */
  var STAT_PNG_W = 1040;
  var STAT_PNG_FONT = '-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif';
  var STAT_PNG_MONO = 'ui-monospace,SFMono-Regular,Consolas,"Courier New",monospace';
  function statPngPalette() {
    var cs = getComputedStyle(document.body);
    var v = function (n, fb) { var x = (cs.getPropertyValue(n) || "").trim(); return x || fb; };
    var dark = document.body.classList.contains("dark-theme");
    var accent = v("--accent", "#2563eb");
    return {
      dark: dark,
      bg: v("--bg", dark ? "#101418" : "#f5f6f8"),
      panel: v("--panel", dark ? "#182027" : "#ffffff"),
      panel2: v("--panel-2", dark ? "#202a33" : "#fbfbfd"),
      line: v("--line", dark ? "#34414d" : "#e3e6ec"),
      text: v("--text", dark ? "#eef3f7" : "#1f2430"),
      muted: v("--muted", dark ? "#aeb9c4" : "#6b7385"),
      faint: v("--faint", dark ? "#778592" : "#9aa2b1"),
      accent: accent,
      accentSoft: v("--accent-soft", dark ? "#233b63" : "#e8efff"),
      track: dark ? "rgba(148,163,184,0.22)" : statPngAlpha(v("--line", "#e3e6ec"), 0.66)
    };
  }
  function statPngAlpha(color, alpha) {
    color = String(color || "").trim();
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(color);
    if (!m) return color;
    var h = m[1];
    if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
    var n = parseInt(h, 16);
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
  }
  function statPngRoundRect(ctx, x, y, w, h, r) {
    r = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }
  function statPngFit(ctx, text, maxW) {
    text = String(text === null || text === undefined ? "" : text);
    if (maxW <= 0 || ctx.measureText(text).width <= maxW) return text;
    while (text.length > 1 && ctx.measureText(text + "…").width > maxW) text = text.slice(0, -1);
    return text.replace(/[\s·]+$/, "") + "…";
  }
  function statPngWrap(ctx, text, size, weight, maxW) {
    ctx.font = (weight || 400) + " " + size + "px " + STAT_PNG_FONT;
    var lines = [], cur = "";
    text = String(text || "");
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      if (cur && ctx.measureText(cur + ch).width > maxW) { lines.push(cur); cur = ch === " " ? "" : ch; }
      else cur += ch;
    }
    if (cur) lines.push(cur);
    return lines;
  }
  function statPngPaint(ctx, W, pal, data) {
    var PAD = 28, a = data.a, st = C.stats;
    var inner = W - PAD * 2;
    var y = PAD;
    function font(weight, size, isMono) { ctx.font = weight + " " + size + "px " + (isMono ? STAT_PNG_MONO : STAT_PNG_FONT); }
    function measure(s, weight, size, isMono) { font(weight || 400, size || 13, isMono); return ctx.measureText(String(s)).width; }
    function txt(s, x, yy, o) {
      o = o || {};
      font(o.weight || 400, o.size || 13, o.mono);
      ctx.fillStyle = o.color || pal.text;
      ctx.textAlign = o.align || "left";
      ctx.textBaseline = o.baseline || "alphabetic";
      if (o.maxW) s = statPngFit(ctx, s, o.maxW);
      ctx.fillText(String(s), x, yy);
    }
    function panel(x, yy, w, h) {
      statPngRoundRect(ctx, x + 0.5, yy + 0.5, w - 1, h - 1, 14);
      ctx.fillStyle = pal.panel2; ctx.fill();
      ctx.strokeStyle = pal.line; ctx.lineWidth = 1; ctx.stroke();
    }
    function bar(x, yy, w, h, color) {
      if (w <= 0) return;
      statPngRoundRect(ctx, x, yy, w, h, h / 2);
      ctx.fillStyle = color; ctx.fill();
    }

    /* 头部 */
    try { ctx.letterSpacing = "1.6px"; } catch (e) {}
    txt("ARCHIVE INSIGHTS", PAD, y + 12, { size: 11, weight: 700, color: pal.accent });
    try { ctx.letterSpacing = "0px"; } catch (e) {}
    txt("档案统计看板", PAD, y + 44, { size: 24, weight: 700, color: pal.text });
    txt("· 数据随索引生成", PAD + measure("档案统计看板", 700, 24) + 10, y + 44, { size: 13, color: pal.muted });
    txt("摘要导出 " + data.summaryAt, W - PAD, y + 22, { size: 12, color: pal.muted, align: "right" });
    txt("品牌口径：按" + (data.metric === "audio" ? "音频数" : "包数") + " · 主题：" + (pal.dark ? "深色" : "浅色"), W - PAD, y + 42, { size: 12, color: pal.faint, align: "right" });
    y += 62;

    /* 概览卡片 6 张 */
    var cards = [
      ["铃声包", fmtNum(st.packages), fmtNum(st.subpackages) + " 个子包 · " + fmtNum(st.brands) + " 个品牌"],
      ["音频文件", fmtNum(st.audio), fmtSize(a.sizeBytes || st.size_bytes) + " · " + a.formatCount + " 种格式"],
      ["可试听", data.playablePct + "%", fmtNum(a.playable) + " / " + fmtNum(a.totalAudio) + " 个音频"],
      ["年份覆盖", data.yearCov + "%", fmtNum(a.withYear) + " 包有年份 · " + fmtNum(a.noYear) + " 包未知"],
      ["年份跨度", data.yMin + "–" + data.yMax, a.years.length + " 个年份有精确记录"],
      ["重复与重叠", fmtNum(C.dup_groups.length) + " / " + fmtNum(OVERLAPS.length), "近重复组 / 重叠包对"]
    ];
    var cGap = 10, cW = (inner - cGap * 5) / 6, cH = 86;
    cards.forEach(function (c, i) {
      var cx = PAD + i * (cW + cGap);
      statPngRoundRect(ctx, cx + 0.5, y + 0.5, cW - 1, cH - 1, 11);
      ctx.fillStyle = pal.panel2; ctx.fill(); ctx.strokeStyle = pal.line; ctx.lineWidth = 1; ctx.stroke();
      txt(c[0], cx + 13, y + 23, { size: 11, color: pal.muted });
      txt(c[1], cx + 13, y + 51, { size: 21, weight: 700, color: pal.text, maxW: cW - 24 });
      txt(c[2], cx + 13, y + 71, { size: 10, color: pal.faint, maxW: cW - 24 });
    });
    y += cH + 14;

    /* 年份分布（整宽） */
    var YH = 286;
    panel(PAD, y, inner, YH);
    txt("年份分布", PAD + 16, y + 27, { size: 15, weight: 700, color: pal.text });
    txt("按系统年份统计包数 · 整包口径", PAD + inner - 16, y + 27, { size: 11, color: pal.muted, align: "right" });
    var cols = [], maxV = 0, peakY = 0, peakV = 0;
    for (var yy0 = data.yMin; yy0 <= data.yMax; yy0++) {
      cols.push(yy0);
      var vv = a.year[yy0] || 0;
      if (vv > maxV) maxV = vv;
      if (vv > peakV) { peakV = vv; peakY = yy0; }
    }
    var chartX = PAD + 18, chartW = inner - 36, chartTop = y + 84, base = y + YH - 40;
    txt("峰值：" + peakY + " 年 · " + fmtNum(peakV) + " 包", chartX, y + 60, { size: 11, color: pal.muted });
    ctx.strokeStyle = statPngAlpha(pal.line, 0.9); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(chartX, base + 0.5); ctx.lineTo(chartX + chartW, base + 0.5); ctx.stroke();
    var nCols = cols.length || 1, colW = chartW / nCols, bw = Math.max(4, Math.min(26, colW - 6));
    cols.forEach(function (yr, i) {
      var v = a.year[yr] || 0;
      var cx = chartX + i * colW, bx = cx + (colW - bw) / 2;
      if (v) {
        var bh = Math.max(2.5, v / (maxV || 1) * (base - chartTop));
        statPngRoundRect(ctx, bx, base - bh, bw, bh, Math.min(4, bw / 2));
        ctx.fillStyle = pal.accent; ctx.fill();
      } else {
        ctx.fillStyle = statPngAlpha(pal.line, 0.85);
        ctx.fillRect(bx, base - 1.5, bw, 1.5);
      }
      if (yr === data.yMin || yr === data.yMax || (yr - data.yMin) % 4 === 0) txt(String(yr), cx + colW / 2, base + 19, { size: 11, color: pal.muted, align: "center" });
    });
    y += YH + 14;

    /* 两列：左 品牌 TOP15，右 类型 + 格式 */
    var colW2 = (inner - 16) / 2, leftX = PAD, rightX = PAD + colW2 + 16;
    var bList = a.brandList.slice().sort(function (x, y2) { return data.metric === "audio" ? a.brandAudio[y2] - a.brandAudio[x] : a.brandPkg[y2] - a.brandPkg[x]; }).slice(0, 15);
    var kindItems = a.kindList.map(function (k) { return { key: k, label: C.labels.kind[k] || k, value: a.kind[k], color: statKindColor(k) }; });
    var kindTotal = kindItems.reduce(function (s, it) { return s + it.value; }, 0);
    var kindMode = data.kindMode;
    var kindH = kindMode === "bars" ? 56 + kindItems.length * 26 + 10 : 56 + Math.max(178, kindItems.length * 22) + 12;
    var fmtTop = a.fmtList.slice(0, 10), fmtOther = a.fmtList.slice(10).reduce(function (s, k) { return s + a.fmt[k]; }, 0);
    var fmtRows = fmtTop.length + (fmtOther > 0 ? 1 : 0);
    var fmtH = 56 + fmtRows * 26 + 10;
    var rightH = kindH + 12 + fmtH;
    var brandRowH = Math.max(24, Math.min(36, (rightH - 66) / Math.max(1, bList.length)));
    var rowBH = Math.max(rightH, 62 + bList.length * brandRowH);

    panel(leftX, y, colW2, rowBH);
    txt("品牌分布 TOP 15", leftX + 16, y + 27, { size: 15, weight: 700, color: pal.text });
    txt(data.metric === "audio" ? "按音频数" : "按包数", leftX + colW2 - 16, y + 27, { size: 11, color: pal.muted, align: "right" });
    var bMax = 0;
    bList.forEach(function (b) { var v = data.metric === "audio" ? a.brandAudio[b] : a.brandPkg[b]; if (v > bMax) bMax = v; });
    var bLabelW = 100, bValW = 92, bBarX = leftX + 16 + bLabelW + 8, bBarW = colW2 - 32 - bLabelW - 8 - bValW - 8;
    bList.forEach(function (b, i) {
      var v = data.metric === "audio" ? a.brandAudio[b] : a.brandPkg[b];
      var ry = y + 50 + i * brandRowH, cy = ry + brandRowH / 2;
      txt(b, leftX + 16, cy + 4, { size: 12, color: pal.text, maxW: bLabelW });
      bar(bBarX, cy - 5.5, bBarW, 11, pal.track);
      bar(bBarX, cy - 5.5, Math.max(2, Math.round(v / (bMax || 1) * bBarW * 10) / 10), 11, pal.accent);
      txt(fmtNum(v) + (data.metric === "audio" ? " 音频" : " 包"), leftX + colW2 - 16, cy + 4, { size: 12, color: pal.muted, align: "right" });
    });
    txt("注：按品牌汇总整包数据，子包已计入父包。", leftX + 16, y + rowBH - 14, { size: 10.5, color: pal.faint, maxW: colW2 - 32 });

    /* 类型分布 */
    var ky = y;
    panel(rightX, ky, colW2, kindH);
    txt("铃声类型分布", rightX + 16, ky + 27, { size: 15, weight: 700, color: pal.text });
    txt(kindMode === "bars" ? "按音频数 · 条形图" : "按音频数 · 环形图", rightX + colW2 - 16, ky + 27, { size: 11, color: pal.muted, align: "right" });
    if (kindMode === "bars") {
      var kMax = 0; kindItems.forEach(function (it) { if (it.value > kMax) kMax = it.value; });
      var kLabelW = 92, kValW = 122, kBarX = rightX + 16 + kLabelW + 8, kBarW = colW2 - 32 - kLabelW - 8 - kValW - 8;
      kindItems.forEach(function (it, i) {
        var ky2 = ky + 48 + i * 26, cy = ky2 + 13;
        txt(it.label, rightX + 16, cy + 4, { size: 12, color: pal.text, maxW: kLabelW });
        bar(kBarX, cy - 5, kBarW, 10, pal.track);
        bar(kBarX, cy - 5, Math.max(2, it.value / (kMax || 1) * kBarW), 10, it.color);
        txt(fmtNum(it.value) + " · " + statPct(it.value, kindTotal) + "%", rightX + colW2 - 16, cy + 4, { size: 11, color: pal.muted, align: "right" });
      });
    } else {
      var dx = rightX + 16 + 78, dy = ky + 56 + 89, dr = 64, dsw = 24;
      var circ = 2 * Math.PI * dr, off = 0, gap = kindItems.length > 1 ? 2 : 0;
      ctx.strokeStyle = statPngAlpha(pal.line, 0.62); ctx.lineWidth = dsw;
      ctx.beginPath(); ctx.arc(dx, dy, dr, 0, Math.PI * 2); ctx.stroke();
      kindItems.forEach(function (it) {
        var len = kindTotal > 0 ? it.value / kindTotal * circ : 0;
        if (len <= 0) return;
        var dash = Math.max(len - gap, 0.6);
        ctx.strokeStyle = it.color; ctx.lineWidth = dsw;
        ctx.beginPath(); ctx.arc(dx, dy, dr, -Math.PI / 2 + off / dr, -Math.PI / 2 + (off + dash) / dr); ctx.stroke();
        off += len;
      });
      txt(fmtNum(kindTotal), dx, dy + 1, { size: 20, weight: 700, color: pal.text, align: "center" });
      txt("个音频", dx, dy + 17, { size: 10, color: pal.muted, align: "center" });
      var lx = rightX + 16 + 164, lw = colW2 - 16 - 164 - 16, ly = ky + 58;
      kindItems.forEach(function (it, i) {
        var ry = ly + i * 22, cy = ry + 11;
        ctx.fillStyle = it.color; ctx.beginPath(); ctx.arc(lx + 5, cy, 4, 0, Math.PI * 2); ctx.fill();
        txt(it.label, lx + 15, cy + 4, { size: 11.5, color: pal.text, maxW: lw - 118 });
        txt(fmtNum(it.value), lx + lw - 52, cy + 4, { size: 11, color: pal.muted, align: "right" });
        txt(statPct(it.value, kindTotal) + "%", lx + lw, cy + 4, { size: 10, color: pal.faint, align: "right" });
      });
    }

    /* 文件格式分布 */
    var fy = ky + kindH + 12;
    panel(rightX, fy, colW2, fmtH);
    txt("文件格式分布", rightX + 16, fy + 27, { size: 15, weight: 700, color: pal.text });
    txt("蓝色为可试听 · 灰色暂不可试听", rightX + colW2 - 16, fy + 27, { size: 11, color: pal.muted, align: "right" });
    var fItems = fmtTop.map(function (f) { return { label: f.toUpperCase(), value: a.fmt[f], muted: !isPlayableExt(f) }; });
    if (fmtOther > 0) fItems.push({ label: "其他 " + Math.max(0, a.fmtList.length - 10) + " 种", value: fmtOther, muted: true });
    var fMax = 0; fItems.forEach(function (it) { if (it.value > fMax) fMax = it.value; });
    var fLabelW = 74, fValW = 116, fBarX = rightX + 16 + fLabelW + 8, fBarW = colW2 - 32 - fLabelW - 8 - fValW - 8;
    fItems.forEach(function (it, i) {
      var ry = fy + 50 + i * 26, cy = ry + 13;
      txt(it.label, rightX + 16, cy + 4, { size: 12, color: pal.text, maxW: fLabelW });
      bar(fBarX, cy - 5, fBarW, 10, pal.track);
      bar(fBarX, cy - 5, Math.max(2, it.value / (fMax || 1) * fBarW), 10, it.muted ? (pal.dark ? "#64748b" : "#94a3b8") : pal.accent);
      txt(fmtNum(it.value) + " · " + statPct(it.value, a.totalAudio) + "%", rightX + colW2 - 16, cy + 4, { size: 11, color: pal.muted, align: "right" });
    });

    y += rowBH + 14;

    /* 年份来源与置信度（整宽） */
    var srcMax = 0;
    var srcKeys = Object.keys(C.labels.src).filter(function (k) { return st.by_src && st.by_src[k]; });
    srcKeys.forEach(function (k) { if (st.by_src[k] > srcMax) srcMax = st.by_src[k]; });
    var srcRows = srcKeys.length;
    var confL = [["high", "高置信度", "#16a34a"], ["mid", "中置信度", "#d97706"], ["low", "低置信度", "#64748b"], ["none", "无年份提示", "#dc2626"]];
    var CH = 56 + Math.max(srcRows * 26, 68) + 14;
    panel(PAD, y, inner, CH);
    txt("年份来源与置信度", PAD + 16, y + 27, { size: 15, weight: 700, color: pal.text });
    txt("年份提示的可靠程度", PAD + inner - 16, y + 27, { size: 11, color: pal.muted, align: "right" });
    var sLabelW = 96, sValW = 70, sBarX = PAD + 16 + sLabelW + 8, sBarW = inner / 2 - 32 - sLabelW - 8 - sValW - 8;
    srcKeys.forEach(function (k, i) {
      var v = st.by_src[k], ry = y + 44 + i * 26, cy = ry + 13;
      txt(C.labels.src[k], PAD + 16, cy + 4, { size: 12, color: pal.text, maxW: sLabelW });
      bar(sBarX, cy - 5, sBarW, 10, pal.track);
      bar(sBarX, cy - 5, Math.max(2, v / (srcMax || 1) * sBarW), 10, pal.accent);
      txt(fmtNum(v) + " 包", PAD + inner / 2 - 16, cy + 4, { size: 12, color: pal.muted, align: "right" });
    });
    var confX = PAD + inner / 2 + 16, confW = inner / 2 - 32, confTotal = st.packages || 1;
    ctx.strokeStyle = statPngAlpha(pal.line, 0.8); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(PAD + inner / 2 + 0.5, y + 46); ctx.lineTo(PAD + inner / 2 + 0.5, y + CH - 14); ctx.stroke();
    confL.forEach(function (r, i) {
      var cellW = (confW - 14) / 2, cx = confX + (i % 2) * (cellW + 14), cy = y + 52 + Math.floor(i / 2) * 32;
      ctx.fillStyle = r[2]; ctx.beginPath(); ctx.arc(cx + 5, cy, 4, 0, Math.PI * 2); ctx.fill();
      txt(r[1], cx + 16, cy + 4, { size: 12, color: pal.text });
      txt(fmtNum(a.conf[r[0]] || 0) + " 包 · " + Math.round((a.conf[r[0]] || 0) / confTotal * 100) + "%", cx + cellW, cy + 4, { size: 11, color: pal.muted, align: "right" });
    });
    y += CH + 12;

    /* 脚注 */
    var foot = "统计口径：以 " + fmtNum(st.packages) + " 个整包为基数（子包数据已计入父包）；格式与类型按包内文件数汇总；可试听按格式计：浏览器原生（ogg / mp3 / wav / m4a / aac / flac / opus / oga / m4r / 3gp）+ 内置合成（mid / imy / mxmf / mmf）+ 可选 ffmpeg 转码（amr / wma / aiff / ape / qcp）；pmd 暂不支持，个别损坏文件也可能无法转换。图表为离线渲染，配色跟随导出时的浅 / 深主题。";
    var footLines = statPngWrap(ctx, foot, 11, 400, inner);
    footLines.forEach(function (ln, i) { txt(ln, PAD, y + 14 + i * 18, { size: 11, color: pal.muted }); });
    y += 14 + footLines.length * 18 + 6;
    txt("数据生成 " + data.generatedText, PAD, y + 6, { size: 11, color: pal.faint });
    txt("系统铃声档案馆 · 统计看板", W - PAD, y + 6, { size: 11, color: pal.faint, align: "right" });
    y += 6 + PAD - 10;
    data.H = Math.ceil(y);
    return data.H;
  }
  function statPngBuildCanvas() {
    var W = STAT_PNG_W, pal = statPngPalette(), a = statsAgg(), st = C.stats;
    var d = statsSummaryData();
    var yMin = a.years.length ? a.years[0] : st.year_min, yMax = a.years.length ? a.years[a.years.length - 1] : st.year_max;
    var data = {
      a: a, pal: pal, yMin: yMin, yMax: yMax, metric: d.brand_metric,
      kindMode: S.statKindMode === "bars" ? "bars" : "donut",
      playablePct: statPct(a.playable, a.totalAudio),
      yearCov: Math.round(a.withYear / (st.packages || 1) * 100),
      summaryAt: String(d.summary_at || "").slice(0, 16).replace("T", " "),
      generatedText: String(C.generated_at || "—").replace("T", " ").replace(/\.\d+.*$/, ""),
      H: 0
    };
    var mcv = document.createElement("canvas"); mcv.width = 32; mcv.height = 32;
    var mctx = mcv.getContext("2d");
    if (!mctx) throw new Error("当前浏览器不支持 Canvas");
    statPngPaint(mctx, W, pal, data);
    var H = Math.max(200, data.H);
    var scale = Math.min(2, Math.max(1, Math.round((window.devicePixelRatio || 1) * 10) / 10));
    var cv = document.createElement("canvas");
    cv.width = Math.round(W * scale); cv.height = Math.round(H * scale);
    var ctx = cv.getContext("2d");
    if (!ctx) throw new Error("当前浏览器不支持 Canvas");
    ctx.scale(scale, scale);
    var g = ctx.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, pal.bg); g.addColorStop(0.72, pal.bg); g.addColorStop(1, pal.accentSoft);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    statPngPaint(ctx, W, pal, data);
    cv.dataset.pngDim = W + "×" + H;
    return cv;
  }
  function statPngDownload() {
    var name = "ringtone_stats_" + statStamp() + ".png";
    try {
      var cv = statPngBuildCanvas();
      var dim = cv.dataset.pngDim || "";
      var deliver = function (blob) {
        if (!blob) { notify("导出 PNG 失败：浏览器未返回图片数据", "error", 2600); return; }
        try {
          var url = URL.createObjectURL(blob);
          var a = document.createElement("a"); a.href = url; a.download = name;
          document.body.appendChild(a); a.click(); document.body.removeChild(a);
          setTimeout(function () { URL.revokeObjectURL(url); }, 1200);
          notify("已导出 " + name + "（" + dim + "）", "success", 2400);
        } catch (e) { notify("导出 PNG 失败：" + (e && e.message ? e.message : e), "error", 2600); }
      };
      if (cv.toBlob) {
        cv.toBlob(function (b) {
          if (b) { deliver(b); return; }
          try {
            var dataUrl = cv.toDataURL("image/png"), bin = atob(dataUrl.split(",")[1] || ""), arr = new Uint8Array(bin.length);
            for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
            deliver(new Blob([arr], { type: "image/png" }));
          } catch (e2) { notify("导出 PNG 失败：" + (e2 && e2.message ? e2.message : e2), "error", 2600); }
        }, "image/png");
      } else {
        var dataUrl2 = cv.toDataURL("image/png"), bin2 = atob(dataUrl2.split(",")[1] || ""), arr2 = new Uint8Array(bin2.length);
        for (var j = 0; j < bin2.length; j++) arr2[j] = bin2.charCodeAt(j);
        deliver(new Blob([arr2], { type: "image/png" }));
      }
    } catch (e) { notify("导出 PNG 失败：" + (e && e.message ? e.message : e), "error", 2600); }
  }
  function renderStats() {
    var sp = $("stats-panel"); if (!sp) return;
    var st = C.stats, a = statsAgg();
    var metric = S.statBrandMetric === "audio" ? "audio" : "packages";
    var brandSorted = a.brandList.slice().sort(function (x, y) { return (metric === "audio" ? a.brandAudio[y] - a.brandAudio[x] : a.brandPkg[y] - a.brandPkg[x]); });
    var topBrands = brandSorted.slice(0, 15);
    var fmtTop = a.fmtList.slice(0, 10), fmtOther = a.fmtList.slice(10).reduce(function (sum, k) { return sum + a.fmt[k]; }, 0);
    var yMin = a.years.length ? a.years[0] : st.year_min, yMax = a.years.length ? a.years[a.years.length - 1] : st.year_max;
    var confTotal = st.packages || 1;
    var confRows = [["high", "高置信度"], ["mid", "中置信度"], ["low", "低置信度"], ["none", "无年份提示"]].map(function (r) {
      var v = a.conf[r[0]] || 0;
      return '<div class="stat-conf-row"><span class="stat-conf-dot ' + r[0] + '"></span><b>' + esc(r[1]) + '</b><span class="stat-conf-val">' + fmtNum(v) + ' 包 · ' + Math.round(v / confTotal * 100) + '%</span></div>';
    }).join("");
    var srcRows = Object.keys(C.labels.src).map(function (k) {
      var v = st.by_src && st.by_src[k] ? st.by_src[k] : 0;
      if (!v) return "";
      return statsBar(C.labels.src[k], v, Math.max.apply(null, Object.keys(C.labels.src).map(function (x) { return (st.by_src && st.by_src[x]) || 0; })), fmtNum(v));
    }).join("");

    var brandItems = topBrands.map(function (b) {
      var v = metric === "audio" ? a.brandAudio[b] : a.brandPkg[b];
      return { label: b, value: v, note: fmtNum(v) + (metric === "audio" ? " 音频" : " 包"), attrs: ' data-stat-brand="' + esc(b) + '"', title: b + "：" + fmtNum(a.brandPkg[b]) + " 个包 / " + fmtNum(a.brandAudio[b]) + " 个音频" };
    });
    var fmtItems = fmtTop.map(function (f) {
      var pl = isPlayableExt(f), md = playMode(f);
      return { label: f.toUpperCase(), value: a.fmt[f], note: fmtNum(a.fmt[f]) + " · " + statPct(a.fmt[f], a.totalAudio) + "%", muted: !pl, title: f.toUpperCase() + "：" + fmtNum(a.fmt[f]) + " 个音频（" + (pl ? (md === "synth" ? "可试听 · 内置合成" : md === "transcode" ? "可试听 · ffmpeg 转码" : "可直接试听") : "暂不可试听") + "）" };
    });
    if (fmtOther > 0) fmtItems.push({ label: "其他 " + Math.max(0, a.fmtList.length - 10) + " 种", value: fmtOther, note: fmtNum(fmtOther) + " · " + statPct(fmtOther, a.totalAudio) + "%", muted: true, title: "其余格式合计" });
    var kindItems = a.kindList.map(function (k) { return { key: k, label: C.labels.kind[k] || k, value: a.kind[k], color: statKindColor(k) }; });
    var kindTotal = kindItems.reduce(function (s, it) { return s + it.value; }, 0);
    var kindMode = S.statKindMode === "bars" ? "bars" : "donut";
    var kindBody = kindMode === "donut"
      ? '<div class="svg-donut-wrap">' + statSvgKindDonut(kindItems, kindTotal) + '</div>' + statKindLegend(kindItems, kindTotal)
      : '<div class="stat-svg-wrap">' + statSvgHBars(kindItems.map(function (it) { return { label: it.label, value: it.value, color: it.color, note: fmtNum(it.value) + " · " + statPct(it.value, kindTotal) + "%", title: it.label + "：" + fmtNum(it.value) + " 个音频（点击筛选）", attrs: ' data-stat-kind="' + esc(it.key) + '"' }; }), { labelW: 112, valW: 126, ariaLabel: "铃声类型分布条形图" }) + '</div>';
    var playablePct = a.totalAudio ? Math.round(a.playable / a.totalAudio * 1000) / 10 : 0;

    sp.innerHTML = '<div class="panel-head"><div><span class="panel-kicker">ARCHIVE INSIGHTS</span><h3>档案统计看板 <span class="d-note">· 数据随索引生成</span></h3></div><div class="stat-tools"><button type="button" class="ghost small" id="stat-copy-summary">复制统计摘要</button><button type="button" class="ghost small" id="stat-export-md">导出摘要 .md</button><button type="button" class="ghost small" id="stat-export-json">导出 .json</button><button type="button" class="ghost small" id="stat-export-png" title="把当前统计看板导出为 PNG 图片（跟随当前主题配色）">导出 PNG</button></div></div>' +
      '<div class="stat-cards">' +
        '<div class="stat-card"><span>铃声包</span><strong>' + fmtNum(st.packages) + '</strong><small>' + fmtNum(st.subpackages) + ' 个子包 · ' + fmtNum(st.brands) + ' 个品牌</small></div>' +
        '<div class="stat-card"><span>音频文件</span><strong>' + fmtNum(st.audio) + '</strong><small>' + fmtSize(a.sizeBytes || st.size_bytes) + ' · ' + a.formatCount + ' 种格式</small></div>' +
        '<div class="stat-card"><span>可试听</span><strong>' + playablePct + '%</strong><small>' + fmtNum(a.playable) + ' / ' + fmtNum(a.totalAudio) + ' 个音频</small></div>' +
        '<div class="stat-card"><span>年份覆盖</span><strong>' + Math.round(a.withYear / (st.packages || 1) * 100) + '%</strong><small>' + fmtNum(a.withYear) + ' 包有年份 · ' + fmtNum(a.noYear) + ' 包未知</small></div>' +
        '<div class="stat-card"><span>年份跨度</span><strong>' + yMin + '–' + yMax + '</strong><small>' + a.years.length + ' 个年份有精确记录</small></div>' +
        '<div class="stat-card"><span>重复与重叠</span><strong>' + fmtNum(C.dup_groups.length) + ' / ' + fmtNum(OVERLAPS.length) + '</strong><small>近重复组 / 重叠包对</small></div>' +
      '</div>' +
      '<div class="stat-grid">' +
        '<section class="stat-panel stat-panel-wide"><div class="stat-panel-head"><h4>年份分布</h4><span>按系统年份统计包数 · 点击柱子按该年份筛选</span></div><div class="stat-svg-wrap is-years">' + statSvgYears(a, yMin, yMax) + '</div></section>' +
        '<section class="stat-panel"><div class="stat-panel-head"><h4>品牌分布 TOP 15</h4><div class="stat-toggle" role="group" aria-label="品牌统计口径"><button type="button" class="stat-toggle-btn' + (metric === "packages" ? " on" : "") + '" data-stat-metric="packages">按包数</button><button type="button" class="stat-toggle-btn' + (metric === "audio" ? " on" : "") + '" data-stat-metric="audio">按音频数</button></div></div><div class="stat-svg-wrap">' + statSvgHBars(brandItems, { labelW: 128, valW: 112, ariaLabel: "品牌分布条形图" }) + '</div><p class="stat-hint">点击品牌条可跳回全部铃声并按该品牌筛选。</p></section>' +
        '<section class="stat-panel"><div class="stat-panel-head"><h4>铃声类型分布</h4><div class="stat-toggle" role="group" aria-label="类型图表形式"><button type="button" class="stat-toggle-btn' + (kindMode === "donut" ? " on" : "") + '" data-stat-kindmode="donut">环形图</button><button type="button" class="stat-toggle-btn' + (kindMode === "bars" ? " on" : "") + '" data-stat-kindmode="bars">条形图</button></div></div>' + kindBody + '<p class="stat-hint">按音频文件数统计 · 点击类型可筛选对应条目。</p></section>' +
        '<section class="stat-panel"><div class="stat-panel-head"><h4>文件格式分布</h4><span>蓝色为可试听 · 灰色暂不可试听</span></div><div class="stat-svg-wrap">' + statSvgHBars(fmtItems, { labelW: 96, valW: 126, ariaLabel: "文件格式分布条形图" }) + '</div></section>' +
        '<section class="stat-panel"><div class="stat-panel-head"><h4>年份来源与置信度</h4><span>年份提示的可靠程度</span></div><div class="stat-bars">' + srcRows + '</div><div class="stat-conf">' + confRows + '</div></section>' +
      '</div>' +
      '<p class="stat-foot">统计口径：以 ' + fmtNum(st.packages) + ' 个整包为基数（子包数据已计入父包）；格式与类型按包内文件数汇总；可试听按格式计：浏览器原生（ogg / mp3 / wav / m4a / aac / flac / opus / oga / m4r / 3gp）+ 内置合成（mid / imy / mxmf / mmf）+ 可选 ffmpeg 转码（amr / wma / aiff / ape / qcp）；pmd 暂不支持，个别损坏文件也可能无法转换。图表为内联 SVG，离线可用，配色随浅/深主题自动适配。</p>';

    Array.prototype.forEach.call(sp.querySelectorAll("[data-stat-metric]"), function (btn) {
      btn.addEventListener("click", function () { S.statBrandMetric = btn.getAttribute("data-stat-metric"); renderStats(); });
    });
    Array.prototype.forEach.call(sp.querySelectorAll("[data-stat-kindmode]"), function (btn) {
      btn.addEventListener("click", function () { S.statKindMode = btn.getAttribute("data-stat-kindmode"); renderStats(); });
    });
    function goBrand(b) {
      clearFiltersQuiet();
      S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.brand = b; S.pendingBrand = b; initFilters(); syncArchiveNavigation("all"); render(); window.scrollTo({ top: 0, behavior: "smooth" });
    }
    Array.prototype.forEach.call(sp.querySelectorAll("[data-stat-brand]"), function (row) {
      row.addEventListener("click", function () { goBrand(row.getAttribute("data-stat-brand")); });
      row.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); goBrand(row.getAttribute("data-stat-brand")); } });
    });
    function goYear(y) {
      clearFiltersQuiet();
      S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.yFrom = y; S.yTo = y; var a1 = $("y-from"), a2 = $("y-to"); if (a1) a1.value = y; if (a2) a2.value = y; syncArchiveNavigation("all"); render(); window.scrollTo({ top: 0, behavior: "smooth" });
    }
    Array.prototype.forEach.call(sp.querySelectorAll("[data-stat-year]"), function (col) {
      if (col.classList.contains("is-empty")) return;
      col.addEventListener("click", function () { goYear(parseInt(col.getAttribute("data-stat-year"), 10)); });
      col.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); goYear(parseInt(col.getAttribute("data-stat-year"), 10)); } });
    });
    function goKind(k) {
      clearFiltersQuiet();
      S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.kind = k; initFilters(); syncArchiveNavigation("all"); render(); window.scrollTo({ top: 0, behavior: "smooth" });
    }
    Array.prototype.forEach.call(sp.querySelectorAll("[data-stat-kind]"), function (el) {
      el.addEventListener("click", function (ev) { ev.preventDefault(); goKind(el.getAttribute("data-stat-kind")); });
      if (el.tagName !== "BUTTON") el.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); goKind(el.getAttribute("data-stat-kind")); } });
    });
    var cp = $("stat-copy-summary"); if (cp) cp.addEventListener("click", function () { copyPlainText(statsSummaryText(), "统计摘要已复制到剪贴板"); });
    var em = $("stat-export-md"); if (em) em.addEventListener("click", function () { downloadTextFile("ringtone_stats_" + statStamp() + ".md", statsSummaryText() + "\n", "text/markdown"); });
    var ej = $("stat-export-json"); if (ej) ej.addEventListener("click", function () { downloadTextFile("ringtone_stats_" + statStamp() + ".json", JSON.stringify(statsSummaryData(), null, 2), "application/json"); });
    var ep = $("stat-export-png"); if (ep) ep.addEventListener("click", statPngDownload);
  }


  /* ---------- 第 23 步：随机发现铃声 ---------- */
  var RANDOM_POOL = null;
  function randomPool() {
    if (RANDOM_POOL) return RANDOM_POOL;
    var total = 0, cum = [];
    C.packages.forEach(function (p) { total += (p.audio || 0); cum.push(total); });
    RANDOM_POOL = { total: total, cum: cum };
    return RANDOM_POOL;
  }
  function randomWeightedPackage() {
    if (!C.packages.length) return null;
    var pool = randomPool();
    if (pool.total <= 0) return C.packages[Math.floor(Math.random() * C.packages.length)];
    var r = Math.random() * pool.total;
    for (var i = 0; i < pool.cum.length; i++) { if (r < pool.cum[i]) return C.packages[i]; }
    return C.packages[C.packages.length - 1];
  }
  // 随机抽文件：按包内音频数加权抽包（让每个音频被抽中的概率接近），再用 filesFor 取文件清单随机选一个
  function randomPickFile(tries, cb) {
    if (tries <= 0) { cb(null, null); return; }
    var p = randomWeightedPackage();
    if (!p) { cb(null, null); return; }
    filesFor(p.id, function (rows) {
      var cand = (rows || []).filter(function (f) {
        if (!f || !f.n || !fileExt(f)) return false;
        return S.randomPlayableOnly ? playable(f) : true;
      });
      var fresh = cand.filter(function (f) { return S.randomHistory.indexOf(favKey(f)) < 0; });
      if (fresh.length) cand = fresh;
      if (!cand.length) { randomPickFile(tries - 1, cb); return; }
      cb(cand[Math.floor(Math.random() * cand.length)], null);
    });
  }
  // 随机抽包：从整包 + 子包里等概率抽一个，用 firstAudio 取首支可试听音频
  function randomPickPkg(tries, cb) {
    if (tries <= 0) { cb(null, null); return; }
    if (!ITEMS.length) { cb(null, null); return; }
    var item = ITEMS[Math.floor(Math.random() * ITEMS.length)];
    firstAudio(item.id, function (f) {
      if (!f) { randomPickPkg(tries - 1, cb); return; }
      if (SUB[item.id]) f = Object.assign({}, f, { sp: item.id });
      if (S.randomHistory.indexOf(favKey(f)) >= 0 && tries > 2) { randomPickPkg(tries - 1, cb); return; }
      cb(f, item);
    }, function () { randomPickPkg(tries - 1, cb); });
  }
  function randomPickAndPlay() {
    if (S.randomBusy) return;
    S.randomBusy = true; S.randomBlocked = false; S.randomHint = "";
    var mode = S.randomMode === "pkg" ? "pkg" : "file";
    if (!S.randomCurrent) renderRandom();
    else { var h0 = $("random-hint"); if (h0) { h0.className = "random-hint"; h0.textContent = "正在翻档案柜，随机抽一首…"; } }
    var finish = function (f, item) {
      S.randomBusy = false;
      if (!f) {
        S.randomHint = "这次没抽到可试听的文件：可能是本地服务未启动，或文件清单加载失败。请确认服务在线后再点「再来一个」。";
        renderRandom(); return;
      }
      if (mode === "pkg" && !item) { item = PKG[f.sp || f.p] || null; }
      randomUsePick(f, item || null);
    };
    if (mode === "pkg") randomPickPkg(14, finish); else randomPickFile(14, finish);
  }
  function randomUsePick(f, item) {
    S.randomCount++;
    S.randomBlocked = false; S.randomHint = "";
    var key = favKey(f);
    S.randomHistory = [key].concat(S.randomHistory.filter(function (k) { return k !== key; })).slice(0, 40);
    var mode = S.randomMode === "pkg" ? "pkg" : "file";
    var rec = { f: f, item: item || null, mode: mode, at: Date.now() };
    S.randomRecent = [rec].concat(S.randomRecent.filter(function (r) { return favKey(r.f) !== key; })).slice(0, 8);
    S.randomCurrent = { f: f, item: item || null, mode: mode, seq: S.randomCount, at: Date.now() };
    renderRandom();
    if (playable(f)) { playFile(f); randomWatchAutoplay(); }
    else notify("抽到的 " + formatLabel(f) + " 暂无法试听（" + unsupportedReason(f) + "），可以再抽一个", "info", 2800);
  }
  function randomReplayCurrent() {
    var cur = S.randomCurrent; if (!cur || !cur.f) return;
    if (!playable(cur.f)) { notify("这个文件暂无法试听，点「再来一个」换一首。", "info", 2200); return; }
    playFile(cur.f);
    randomWatchAutoplay();
  }
  function randomToggleFav() {
    var cur = S.randomCurrent; if (!cur || !cur.f) return;
    var added = toggleFavorite(cur.f);
    notify(added ? "已收藏铃声" : "已取消收藏", "success", 1600);
    renderRandom();
  }
  function randomShowBlocked() {
    S.randomBlocked = true;
    var h = $("random-hint");
    if (h) { h.className = "random-hint"; h.innerHTML = stateBox({kind:"warn",extra:"state-compact",text:"浏览器阻止了自动播放：请点右侧按钮开始播放。",actions:'<button type="button" class="primary-action small" id="random-unblock">▶ 点此播放</button>'}); }
  }
  function randomWatchAutoplay() {
    var a = currentAudio(); if (!a) return;
    if (!a._randHooked) {
      a._randHooked = true;
      a.addEventListener("playing", function () {
        if (!S.randomBlocked) return;
        S.randomBlocked = false;
        var h = $("random-hint");
        if (h) { h.className = "random-hint"; h.innerHTML = ""; }
      });
    }
    window.setTimeout(function () {
      var cur = S.randomCurrent; if (!cur) return;
      var el = currentAudio(); if (!el) return;
      var playingNow = cur.f.n && el.dataset && el.dataset.file && el.dataset.file.indexOf(JSON.stringify(cur.f.n)) >= 0;
      if (!playingNow) return;
      // play() 会同步把 paused 置为 false；仍是 paused 且没有 error 说明被自动播放策略拦下了
      if (el.paused && !el.ended && !el.error) randomShowBlocked();
    }, 900);
  }
  function randomCardHtml() {
    var cur = S.randomCurrent;
    if (!cur) {
      return '<div class="random-intro"><strong>🎲 随机发现一首铃声</strong><span>从 ' + fmtNum(C.stats.packages) + ' 个包、' + fmtNum(C.stats.audio) + ' 个音频里随机抽一首并直接试听。浏览器只允许在用户点击后播放，所以点下面的按钮开始。</span><button type="button" class="primary-action random-go" id="random-go">🎲 开始随机</button></div>';
    }
    var f = cur.f, item = cur.item, isPkg = cur.mode === "pkg" && !!item;
    var pkg = PKG[f.p] || {};
    var sub = f.sp && SUB[f.sp] ? SUB[f.sp] : null;
    var ownerName = (sub && sub.name) || pkg.name || f.p;
    var brand = (sub && sub.brand) || pkg.brand || "未分类";
    var yt = sub ? yearText({ y: sub.y, r: sub.r }) : yearText(pkg);
    var canPlay = playable(f), fav = isFavorite(f);
    var title = isPkg ? (item.name || ownerName) : (f.n || "未知文件");
    var ownerLabel = isPkg ? (item.kind === "sub" ? "子包" : "铃声包") : (sub ? "所属子包" : "所属包");
    var metaParts = [brand, yt === "无" ? "年份未知" : yt + " 年", kindDisplay(f), formatLabel(f)];
    if (f.s) metaParts.push(fmtSize(f.s));
    return '<div class="random-card">' +
      '<div class="random-card-top"><span class="random-badge">🎲 随机抽到</span><span class="random-seq">第 ' + fmtNum(cur.seq) + ' 次 · ' + (cur.mode === "pkg" ? "随机抽包" : "随机抽文件") + '</span></div>' +
      '<div class="random-name">' + esc(title) + '</div>' +
      '<div class="random-pkg">' + esc(ownerLabel + "：" + ownerName) + '</div>' +
      (isPkg ? '<div class="random-meta">包内首支可试听音频：<b>' + esc(f.n || "—") + '</b>' + (f.d ? ' <span class="random-dir">/ ' + esc(f.d) + '</span>' : '') + '</div>' : '') +
      '<div class="random-meta">' + esc(metaParts.join(" · ")) + '</div>' +
      '<div class="random-tags">' +
        (sub ? '<span class="tag purple">子包</span>' : '') +
        (isPkg ? '<span class="tag blue">整包</span>' : '') +
        '<span class="tag ' + (canPlay ? 'green' : 'amber') + '">' + (canPlay ? '可试听' : '暂不可试听') + '</span>' +
        (isFavorite(f) ? '<span class="tag red">已收藏</span>' : '') +
      '</div>' +
      (!isPkg && f.d ? '<div class="random-path">' + esc(f.d) + '</div>' : '') +
      '<div class="random-actions">' +
        '<button type="button" class="primary-action" id="random-play"' + (canPlay ? '' : ' disabled') + '>▶ 播放这一首</button>' +
        '<button type="button" class="ghost" id="random-next">🎲 再来一个</button>' +
        '<button type="button" class="ghost random-fav-btn' + (fav ? ' fav-on' : '') + '" id="random-fav" aria-pressed="' + (fav ? 'true' : 'false') + '">' + (fav ? '★ 已收藏' : '☆ 收藏') + '</button>' +
        '<button type="button" class="ghost" data-random-open="' + esc(isPkg ? item.id : (f.sp || f.p)) + '">查看详情</button>' +
      '</div>' +
      (!canPlay ? '<div class="random-hint">' + esc(unsupportedReason(f)) + '，可以再抽一个。</div>' : '') +
      '<div class="random-hint" id="random-hint"></div>' +
      '</div>';
  }
  function renderRandom() {
    var rp = $("random-panel"); if (!rp) return;
    var mode = S.randomMode === "pkg" ? "pkg" : "file";
    var head = '<div class="panel-head random-head"><div><span class="panel-kicker">SERENDIPITY · RANDOM DISCOVERY</span><h3>随机发现 <span class="d-note">· 抽到就播，换换口味</span></h3></div>' +
      '<div class="random-tools"><div class="stat-toggle" role="group" aria-label="随机模式"><button type="button" class="stat-toggle-btn' + (mode === "file" ? " on" : "") + '" data-random-mode="file">随机抽文件</button><button type="button" class="stat-toggle-btn' + (mode === "pkg" ? " on" : "") + '" data-random-mode="pkg">随机抽包</button></div>' +
      '<label class="random-check"><input type="checkbox" id="random-playable-only"' + (S.randomPlayableOnly ? " checked" : "") + '> 只抽可试听的文件</label></div></div>';
    var stage;
    if (S.randomBusy && !S.randomCurrent) {
      stage = '<div class="random-loading"><span class="random-spinner"></span>正在翻档案柜，随机抽一首…</div>';
    } else {
      var recent = S.randomRecent || [];
      var aside = '<aside class="random-aside"><h4>最近随机</h4>' + (recent.length ?
        '<div class="random-recent">' + recent.map(function (r, i) {
          var rf = r.f, rpkg = PKG[rf.p] || {}, rsub = rf.sp && SUB[rf.sp];
          var rOwner = (rsub && rsub.name) || rpkg.name || rf.p;
          var rBrand = (rsub && rsub.brand) || rpkg.brand || "";
          return '<button type="button" class="random-recent-row" data-random-replay="' + i + '" title="再听一次：' + esc(rf.n || "") + '"><span class="random-recent-idx">' + String(i + 1).padStart(2, "0") + '</span><span class="random-recent-main"><b>' + esc(rf.n || "未知文件") + '</b><span>' + esc([rOwner, rBrand].filter(Boolean).join(" · ")) + '</span></span></button>';
        }).join("") + '</div>'
        : stateBox({kind:"empty",extra:"state-compact state-inline",text:"还没有随机记录。抽到的铃声会列在这里，方便回头再听。"})) +
        '<p class="random-aside-note">已随机 ' + fmtNum(S.randomCount) + ' 次 · 点「收藏」会进入「收藏铃声」</p></aside>';
      stage = '<div class="random-stage">' + randomCardHtml() + aside + '</div>';
    }
    rp.innerHTML = head + stage;
    if (S.randomHint && !S.randomBlocked) {
      var h = $("random-hint"); if (h) { h.className = "random-hint"; h.innerHTML = stateBox({kind:"error",extra:"state-compact",text:S.randomHint}); }
    } else if (S.randomBlocked) {
      randomShowBlocked();
    }
  }

  function fileQueryTerms(q) {
    var raw = String(q || "").trim().toLowerCase();
    return raw ? raw.split(/\s+/).filter(Boolean) : [];
  }
  // 文件名模式与全库文件名搜索共用同一口径：去首尾空白、小写、按空白拆词，全部词都须在同一文件名内。
  function fileMatchesQuery(f, q, scope) {
    var terms = fileQueryTerms(q);
    if (!terms.length) return true;
    if (scope === "name") {
      var name = String(f.n || "").toLowerCase();
      for (var i = 0; i < terms.length; i++) { if (name.indexOf(terms[i]) < 0) return false; }
      return true;
    }
    var path = [f.p, f.sp || "", f.d, f.n, f.e].join(" ").toLowerCase();
    for (var j = 0; j < terms.length; j++) { if (path.indexOf(terms[j]) < 0) return false; }
    return true;
  }
  function restoreFilePrev() {
    if (!S.filePrev) return;
    var p = S.filePrev; S.filePrev = null;
    S.filePkg = p.filePkg; S.fileQ = p.fileQ; S.fileScope = p.fileScope; S.filePage = p.filePage;
    S.fileExt = p.fileExt; S.fileQm = p.fileQm; S.fileMin = p.fileMin; S.fileMax = p.fileMax;
  }
  // 文件页按完整筛选结果分页，导出使用分页前的同一份结果。
  function getFilteredFiles() {
    var pkgId = SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg;
    return (FILE_BY_PKG[pkgId] || []).filter(function (f) {
      if (SUB[S.filePkg] && f.sp !== S.filePkg) return false;
      if (!fileMatchesQuery(f, S.fileQ, S.fileScope)) return false;
      if (S.fileExt && f.e !== S.fileExt) return false;
      if (S.fileMin !== null && f.s < S.fileMin) return false;
      if (S.fileMax !== null && f.s > S.fileMax) return false;
      if (S.fileQm) { var fmk = qmOf(qmFileTarget(f)) || "none"; if (S.fileQm === "none" ? fmk !== "none" : fmk !== S.fileQm) return false; }
      if (S.qmFilter.size) {
        var owner = (PKG[pkgId] && qmOf("pkg:" + pkgId)) || "";
        var subm = SUB[S.filePkg] ? (qmOf("sub:" + S.filePkg) || "") : "";
        if (!S.qmFilter.has(owner) && !S.qmFilter.has(subm)) return false;
      }
      return true;
    });
  }
  /* ---------- 文件浏览面板：外壳只构建一次，输入时仅刷新摘要与结果表 ---------- */
  var FILE_Q_TIMER = 0, FILE_Q_COMPOSING = false;
  function filePanelStamp(fp) { return fp && fp.getAttribute ? (fp.getAttribute("data-file-pkg") || "") : ""; }
  function clearFilePanelStamp(fp) { if (fp && fp.removeAttribute) fp.removeAttribute("data-file-pkg"); }
  function cancelFileQTimer() {
    if (FILE_Q_TIMER) { clearTimeout(FILE_Q_TIMER); FILE_Q_TIMER = 0; }
    FILE_Q_COMPOSING = false;
  }
  function scheduleFileRefresh(delay) {
    if (FILE_Q_TIMER) clearTimeout(FILE_Q_TIMER);
    FILE_Q_TIMER = setTimeout(function () { FILE_Q_TIMER = 0; refreshFileResults(); }, delay === undefined ? 80 : delay);
  }
  function fileBaseRows() {
    var pkgId = SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg;
    var all = FILE_BY_PKG[pkgId] || [];
    if (!SUB[S.filePkg]) return all;
    return all.filter(function (f) { return f.sp === S.filePkg; });
  }
  function syncFileQPlaceholder() {
    var inp = $("file-q");
    if (inp) inp.placeholder = S.fileScope === "name" ? "搜索文件名（仅文件名；多个词用空格分隔）" : "搜索文件名或目录";
  }
  function syncFileControls() {
    var q = $("file-q"), sc = $("file-scope"), ext = $("file-ext"), qm = $("file-qm"), mn = $("file-min"), mx = $("file-max");
    if (q) q.value = S.fileQ;
    if (sc) sc.value = S.fileScope === "name" ? "name" : "path";
    if (ext) ext.value = S.fileExt || "";
    if (qm) qm.value = S.fileQm || "";
    if (mn) mn.value = S.fileMin === null ? "" : String(S.fileMin);
    if (mx) mx.value = S.fileMax === null ? "" : String(S.fileMax);
    syncFileQPlaceholder();
  }
  function fileRowHtml(f) {
    var can = playable(f), ext = fileExt(f), pm = playMode(ext);
    var formatText = (f.e||'—').toUpperCase()+(pm==='synth'?' · 合成播放':pm==='transcode'?' · 转码播放':'');
    return '<tr'+(f===S.fileHighlightObj?' class="file-row-hit"':'')+'><td><span class="file-subtag">'+esc(f.sp||f.p)+'</span></td><td class="file-path"><b>'+esc(f.n||'—')+'</b>'+(f.d?'<small>'+esc(f.d)+'</small>':'')+'</td><td><span class="format-tag '+(can?'format-playable':'format-other')+'">'+esc(formatText)+'</span></td><td class="num">'+fmtSize(f.s)+'</td><td class="file-qm-cell">'+qmSelectHtml(qmFileTarget(f), "qm-select-sm")+'</td><td class="file-actions">'+(can?'<button class="primary-action small" data-play="'+esc(f.p)+'" data-dir="'+esc(f.d||'')+'" data-name="'+esc(f.n||'')+'">播放</button> <button class="ghost small" data-queue-add="'+esc(JSON.stringify(f))+'">队列</button>':'<span class="unsupported" title="'+esc(unsupportedReason(f))+'">不可试听</span>')+' <button class="ghost small fav-toggle'+(isFavorite(f)?' on':'')+'" data-fav-toggle="'+esc(JSON.stringify(f))+'" aria-pressed="'+(isFavorite(f)?'true':'false')+'" title="加入或移出收藏">'+(isFavorite(f)?'★ 已收藏':'☆ 收藏')+'</button></td></tr>';
  }
  function buildFilePanelShell(fp, target) {
    cancelFileQTimer();
    var baseRows = fileBaseRows();
    var exts = {}; baseRows.forEach(function (f) { if (f.e) exts[f.e] = 1; });
    var fileQmOpts = '<option value="">全部</option><option value="none"' + (S.fileQm === "none" ? " selected" : "") + '>未标记</option>' + QM_ORDER.map(function (m) { return '<option value="' + m + '"' + (S.fileQm === m ? " selected" : "") + '>' + esc(qmLabel(m)) + '</option>'; }).join("");
    fp.innerHTML = '<div class="panel-head file-panel-head"><div><span class="panel-kicker">FILE WORKSPACE</span><h3>文件浏览 <span class="d-note">· '+esc(target.name||S.filePkg)+'</span></h3></div><div class="file-panel-actions"><button class="ghost small" id="file-back-list" title="返回铃声列表（保留当前筛选）">← 返回列表</button>' + (S.detailReturn ? '<button class="ghost small" id="file-back-detail">返回详情</button>' : '') + '</div></div>' +
        '<div class="file-summary" id="file-summary"></div>' +
        '<div class="analysis-tools file-tools"><label><span>搜索范围</span><select id="file-scope"><option value="path"'+(S.fileScope==='name'?'':' selected')+'>文件名或目录</option><option value="name"'+(S.fileScope==='name'?' selected':'')+'>仅文件名</option></select></label><label class="tool-search"><span>⌕</span><input id="file-q" placeholder="'+(S.fileScope==='name'?'搜索文件名（仅文件名；多个词用空格分隔）':'搜索文件名或目录')+'" value="'+esc(S.fileQ)+'"></label><label><span>格式</span><select id="file-ext"><option value="">全部格式</option>' + Object.keys(exts).sort().map(function(e){return '<option value="'+esc(e)+'"'+(S.fileExt===e?' selected':'')+'>'+esc(e.toUpperCase())+'</option>';}).join('') + '</select></label>' +
        '<label><span>质量标记</span><select id="file-qm">' + fileQmOpts + '</select></label>' +
        '<label><span>大小范围</span><div class="size-range"><input id="file-min" type="number" placeholder="最小字节" value="'+(S.fileMin===null?'':S.fileMin)+'"><b>—</b><input id="file-max" type="number" placeholder="最大字节" value="'+(S.fileMax===null?'':S.fileMax)+'"></div></label></div>' +
        '<div id="file-results"></div>';
    fp.setAttribute("data-file-pkg", S.filePkg);
    var backDetail = $("file-back-detail"); if (backDetail) backDetail.onclick = function () {
      var id = S.detailReturn; S.detailReturn = ""; cancelFileQTimer();
      restoreFilePrev(); S.analysis = ""; S.fileHighlightObj = null; S.fileFocusRow = null; render(); if (id) openDrawer(id);
    };
    var backList = $("file-back-list"); if (backList) backList.onclick = function () {
      cancelFileQTimer(); restoreFilePrev(); S.analysis = ""; S.detailReturn = "";
      S.fileHighlightObj = null; S.fileFocusRow = null; syncArchiveNavigation("all"); render(); window.scrollTo({top:0,behavior:"smooth"});
    };
    $("file-scope").onchange = function () {
      cancelFileQTimer(); S.fileScope = this.value === "name" ? "name" : "path"; S.filePage = 1; S.fileFocusRow = null; S.fileHighlightObj = null;
      syncFileQPlaceholder(); refreshFileResults();
    };
    var qInput = $("file-q");
    qInput.oninput = function (e) {
      if (FILE_Q_COMPOSING || e.isComposing) return;   // 输入法合成中不刷新结果
      S.fileQ = this.value; S.filePage = 1; S.fileHighlightObj = null; scheduleFileRefresh(80);
    };
    qInput.addEventListener("compositionstart", function () {
      FILE_Q_COMPOSING = true;
      if (FILE_Q_TIMER) { clearTimeout(FILE_Q_TIMER); FILE_Q_TIMER = 0; }
    });
    qInput.addEventListener("compositionend", function () {
      FILE_Q_COMPOSING = false;
      S.fileQ = this.value; S.filePage = 1; S.fileHighlightObj = null; scheduleFileRefresh(80);
    });
    qInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault(); cancelFileQTimer();
        S.fileQ = this.value; S.filePage = 1; S.fileHighlightObj = null; refreshFileResults();
      }
    });
    $("file-ext").onchange = function () { cancelFileQTimer(); S.fileExt = this.value; S.filePage = 1; S.fileHighlightObj = null; refreshFileResults(); };
    $("file-qm").onchange = function () { cancelFileQTimer(); S.fileQm = this.value; S.filePage = 1; S.fileHighlightObj = null; refreshFileResults(); };
    $("file-min").onchange = function () { cancelFileQTimer(); S.fileMin = parseInt(this.value, 10); if (isNaN(S.fileMin)) S.fileMin = null; S.filePage = 1; S.fileHighlightObj = null; refreshFileResults(); };
    $("file-max").onchange = function () { cancelFileQTimer(); S.fileMax = parseInt(this.value, 10); if (isNaN(S.fileMax)) S.fileMax = null; S.filePage = 1; S.fileHighlightObj = null; refreshFileResults(); };
  }
  function refreshFileResults() {
    if (S.analysis !== "files") return;
    var box = $("file-results"); if (!box) return;
    var pkgId = SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg;
    var rows = getFilteredFiles();
    if (S.fileFocusRow !== null && S.fileFocusRow !== undefined) {
      var baseRows = FILE_BY_PKG[pkgId] || [];
      var focusPos = -1;
      for (var fi = 0; fi < rows.length; fi++) { if (baseRows.indexOf(rows[fi]) === S.fileFocusRow) { focusPos = fi; break; } }
      if (focusPos >= 0) { S.filePage = Math.floor(focusPos / S.filePageSize) + 1; S.fileHighlightObj = rows[focusPos]; }
      S.fileFocusRow = null;
    }
    var pages = Math.max(1, Math.ceil(rows.length / S.filePageSize));
    if (S.filePage > pages) S.filePage = pages;
    if (S.filePage < 1) S.filePage = 1;
    var pageRows = rows.slice((S.filePage - 1) * S.filePageSize, S.filePage * S.filePageSize);
    var playableCount = rows.filter(playable).length;
    var exts = {}; rows.forEach(function (f) { if (f.e) exts[f.e] = 1; });
    var formatCount = Object.keys(exts).length;
    var summary = $("file-summary");
    if (summary) summary.innerHTML = '<div><strong>'+fmtNum(rows.length)+'</strong><span>匹配文件</span></div><div><strong>'+fmtNum(playableCount)+'</strong><span>可试听</span></div><div><strong>'+fmtNum(formatCount)+'</strong><span>文件格式</span></div>';
    box.innerHTML = rows.length
      ? '<div class="file-list"><table class="analysis-table file-table"><thead><tr><th>子包</th><th>文件</th><th>格式</th><th>大小</th><th>标记</th><th>操作</th></tr></thead><tbody>' + pageRows.map(fileRowHtml).join('') + '</tbody></table></div><div class="pager file-pager"><button id="file-prev">‹</button><span>'+S.filePage+' / '+pages+'</span><button id="file-next">›</button></div>'
      : stateBox({kind:"empty",title:"没有符合条件的文件",text:"当前筛选条件下没有匹配的文件，试试放宽关键词、格式、大小范围或质量标记条件。",actions:'<button type="button" class="ghost small" id="file-clear-filters">清除文件筛选</button>'});
    var fpv = $("file-prev"); if (fpv) fpv.onclick = function () { cancelFileQTimer(); if (S.filePage > 1) { S.filePage--; refreshFileResults(); } };
    var fnx = $("file-next"); if (fnx) fnx.onclick = function () { cancelFileQTimer(); if (S.filePage < pages) { S.filePage++; refreshFileResults(); } };
    var fcf = $("file-clear-filters"); if (fcf) fcf.onclick = function () {
      cancelFileQTimer(); S.fileQ = ""; S.fileExt = ""; S.fileQm = ""; S.fileMin = null; S.fileMax = null; S.fileScope = "path";
      S.filePage = 1; S.fileFocusRow = null; S.fileHighlightObj = null; syncFileControls(); refreshFileResults();
    };
  }
  function renderAnalysis() {
    var fp = $("file-panel"), op = $("overlap-panel"), sp = $("stats-panel"), rp = $("random-panel"), qp = $("quality-panel"), ipn = $("intake-panel"), cp = $("charts-panel");
    fp.hidden = S.analysis !== "files"; op.hidden = S.analysis !== "overlap"; if (sp) sp.hidden = S.analysis !== "stats"; if (rp) rp.hidden = S.analysis !== "random"; if (qp) qp.hidden = S.analysis !== "quality"; if (ipn) ipn.hidden = S.analysis !== "intake"; if (cp) cp.hidden = S.analysis !== "charts"; var bkp = $("backup-panel"); if (bkp) bkp.hidden = S.analysis !== "backup";
    if (S.analysis !== "files") {
      cancelFileQTimer();
      clearFilePanelStamp(fp);
    }
    if (S.analysis === "intake") { renderIntake(); return; }
    if (S.analysis === "backup") { renderBackup(); return; }
    if (S.analysis === "stats") { renderStats(); return; }
    if (S.analysis === "random") { renderRandom(); return; }
    if (S.analysis === "quality") { renderQuality(); return; }
    if (S.analysis === "charts") { renderCharts(); return; }
    if (S.analysis === "files") {
      if (!S.filePkg && PKG[S.pendingFilePkg]) { S.filePkg = S.pendingFilePkg; S.pendingFilePkg = ""; }
      var needPkg = S.filePkg ? (SUB[S.filePkg] ? SUB[S.filePkg].pkg : S.filePkg) : "";
      var shellReady = !!(S.filePkg && (PKG[S.filePkg] || SUB[S.filePkg]) && needPkg && !FILE_FAILED[needPkg] && FILE_BY_PKG[needPkg]);
      if (!shellReady) { cancelFileQTimer(); clearFilePanelStamp(fp); }
      if (needPkg && FILE_FAILED[needPkg]) {
        var fileOffline = FILE_FAILED[needPkg] === "offline" || navigator.onLine === false;
        var fileBox = fileOffline
          ? stateBox({kind:"offline",title:"该包文件清单未缓存 · 离线",text:"当前处于离线状态，这个包的文件清单尚未缓存到本机。恢复联网后会自动重新加载；也可以点击下方按钮重试。",actions:'<button type="button" class="primary-action small" id="file-retry">联网后重新加载</button>'})
          : stateBox({kind:"error",title:"文件清单加载失败",text:"可能是本地服务未启动或网络波动，请稍后重试。",actions:'<button type="button" class="primary-action small" id="file-retry">重新加载</button>'});
        fp.innerHTML = '<div class="panel-head file-panel-head"><div><span class="panel-kicker">FILE WORKSPACE</span><h3>文件浏览</h3></div></div>' + fileBox;
        var retryBtn = $("file-retry");
        if (retryBtn) retryBtn.onclick = function () {
          if (navigator.onLine === false) { notify("当前仍处于离线状态，请恢复联网后再试。", "info", 2200); return; }
          delete FILE_FAILED[needPkg]; renderAnalysis();
        };
        return;
      }
      if (needPkg && !FILE_BY_PKG[needPkg]) { fp.innerHTML = '<div class="panel-head file-panel-head"><div><span class="panel-kicker">FILE WORKSPACE</span><h3>文件浏览</h3></div></div>' + stateBox({kind:"loading",title:"正在加载文件清单…",text:"该包的文件索引按需读取，请稍候。"}); filesFor(needPkg, function(){ renderAnalysis(); }); return; }
      var target = (S.filePkg && (PKG[S.filePkg] || SUB[S.filePkg])) || null;
      if (!target) { fp.innerHTML = '<div class="panel-head file-panel-head"><div><span class="panel-kicker">FILE WORKSPACE</span><h3>文件浏览</h3></div></div>' + stateBox({kind:"empty",title:"还没有选择要浏览的包",text:"请从包详情中点「打开文件浏览」，或在主列表先筛选出目标包后再进入文件浏览。",actions:'<button type="button" class="primary-action small" id="file-empty-pick">打开第一个可见包</button><button type="button" class="ghost small" id="file-empty-back">返回列表</button>'}); var fpPick=$("file-empty-pick"); if(fpPick) fpPick.onclick=function(){var id=firstVisiblePkg(); if(id){S.pendingFilePkg=id; S.filePkg=""; renderAnalysis();} else notify("当前列表没有可浏览的包，请先放宽筛选","info",2200);}; var fpBack=$("file-empty-back"); if(fpBack) fpBack.onclick=function(){S.analysis="";syncArchiveNavigation("all");render();}; return; }
      if (!(filePanelStamp(fp) === S.filePkg && $("file-results") && $("file-q"))) {
        buildFilePanelShell(fp, target);
      }
      refreshFileResults();
    } else if (S.analysis === "overlap") {
      var dupCount = 0, dupMembersAll = 0;
      (C.dup_groups || []).forEach(function (g) { dupNonPrimaryMembers(g).forEach(function (id) { dupMembersAll++; if (qmOf("pkg:" + id) === "dup") dupCount++; }); });
      var groupsHtml = (C.dup_groups || []).map(function (g) {
        var members = g.members.map(function (id) {
          var p = PKG[id] || {};
          var sm = '<a class="analysis-link" data-open="' + esc(id) + '">' + esc(p.name || id) + '</a>';
          if (p.dup_primary) sm += ' <span class="tag gray dup-role">代表包</span>';
          else sm += ' <span class="tag gray dup-role dup-merge-role" title="与代表包完全一致或高度相似：建议先迁移独有音频，再合并 / 移除（可在面板右上角导出合并清单）">建议合并</span>';
          var mk = qmOf("pkg:" + id);
          if (mk) sm += ' <span class="tag qm-tag ' + QM_MARKS[mk].cls + '" title="' + esc(QM_MARKS[mk].desc) + '">' + esc(qmLabel(mk)) + '</span>';
          return sm;
        }).join('<span class="dup-sep">、</span>');
        var np = dupNonPrimaryMembers(g);
        var marked = np.filter(function (id) { return !!qmOf("pkg:" + id); });
        var markedDup = marked.filter(function (id) { return qmOf("pkg:" + id) === "dup"; });
        var todo = np.length - marked.length;
        var opCell;
        if (!np.length) opCell = '<span class="d-note">没有非代表成员</span>';
        else if (todo > 0) opCell = '<button type="button" class="ghost small dup-mark-btn qm-dup" data-dup-group="' + esc(g.id) + '" title="把组内非代表成员标为「疑似重复」（只存本机浏览器，不覆盖已有标记）">标疑似重复 <b>' + todo + '</b></button>' + (marked.length ? '<span class="dup-marked-note">已有标记 ' + marked.length + '/' + np.length + '</span>' : "");
        else opCell = '<button type="button" class="ghost small dup-mark-btn" disabled title="组内非代表成员都已有质量标记">' + (markedDup.length === np.length ? "已标疑似重复" : "已有标记") + '</button><span class="dup-marked-note">已标 ' + markedDup.length + '/' + np.length + '</span>';
        return '<tr><td>' + esc(g.id) + '</td><td><a class="analysis-link" data-open="' + esc(g.primary) + '">' + esc((PKG[g.primary] || {}).name || g.primary) + '</a></td><td class="dup-members">' + members + '</td><td class="num">' + esc((g.min_jaccard * 100).toFixed(1)) + '%</td><td class="dup-ops">' + opCell + '</td></tr>';
      }).join("");
      var pairsRows = OVERLAPS.slice().sort(function (a, b) { return b.shared - a.shared; }).map(function (o) {
        var markCell = '<span class="d-note">—</span>';
        if (o.kind === "identical" || o.kind === "near_duplicate") {
          var did = dupNonPrimaryOfPair(o), mk = did ? qmOf("pkg:" + did) : "";
          if (did) {
            if (!mk) markCell = '<button type="button" class="ghost small dup-mark-btn qm-dup" data-dup-pkg="' + esc(did) + '" title="把 ' + esc((PKG[did] || {}).name || did) + ' 标为「疑似重复」（只存本机浏览器）">标疑似重复</button>';
            else if (mk === "dup") markCell = '<span class="tag qm-tag qm-dup">已标疑似重复</span>';
            else markCell = '<span class="tag qm-tag ' + QM_MARKS[mk].cls + '" title="' + esc(QM_MARKS[mk].desc) + '">已标：' + esc(qmLabel(mk)) + '</span>';
          }
        }
        return '<tr><td><a class="analysis-link" data-open="' + esc(o.a) + '">' + esc(o.an) + '</a></td><td><a class="analysis-link" data-open="' + esc(o.b) + '">' + esc(o.bn) + '</a></td><td class="num">' + fmtNum(o.shared) + '</td><td class="num">' + (o.jaccard * 100).toFixed(1) + '%</td><td>' + esc(o.kind) + '</td><td><button class="ghost small" data-diff-a="' + esc(o.a) + '" data-diff-b="' + esc(o.b) + '">查看文件差异</button></td><td class="dup-mark-cell">' + markCell + '</td></tr>';
      }).join("");
      var mp = mergePlanData(), ms = mp.summary;
      op.innerHTML = '<div class="panel-head dup-head"><div><span class="panel-kicker">DUPLICATE ANALYSIS</span><h3>重复 / 重叠分析 <span class="d-note">近重复组 ' + C.dup_groups.length + ' · 重叠关系 ' + OVERLAPS.length + '</span></h3></div><div class="stat-tools dup-tools"><button type="button" class="ghost small" data-merge-export="md" title="导出可读的合并清单（Markdown）：哪些包建议保留 / 合并移除、可释放多少空间">导出合并清单 .md</button><button type="button" class="ghost small" data-merge-export="json" title="导出结构化合并清单（JSON，kind: catalogMergePlan）">导出 .json</button><button type="button" class="ghost small" data-merge-export="csv" title="导出可合并 / 可移除成员表（CSV，每行一个建议合并移除的成员包）">导出 .csv</button></div></div>' +
        '<p class="d-note dup-intro">点包名打开详情；在近重复组或 <code>identical</code> / <code>near_duplicate</code> 包对里可一键把「非代表成员」标为质量标记「疑似重复」（只存本机浏览器，已有其它标记的包不会被覆盖）。当前疑似重复标记：<b>' + dupCount + '</b> / ' + dupMembersAll + ' 个非代表成员。</p>' +
        '<p class="d-note dup-merge-line">合并清单：<b>' + fmtNum(ms.dup_groups) + '</b> 个近重复组建议保留代表包、合并后移除 <b>' + fmtNum(ms.merge_candidates) + '</b> 个非代表包（其中仅成员独有的唯一音频 <b>' + fmtNum(ms.member_unique_only) + '</b> 个，移除前需迁移）；可释放 <b>' + fmtNum(ms.release_audio) + '</b> 个音频 / <b>' + fmtSize(ms.release_bytes) + '</b>。另有包含关系参考 ' + fmtNum(ms.containment_pairs) + ' 对，详见导出的合并清单。</p>' +
        dupMigBlockHtml() +
        '<h4>近重复组</h4><table class="analysis-table dup-groups-table"><thead><tr><th>组</th><th>代表包</th><th>成员</th><th>相似度</th><th>操作</th></tr></thead><tbody>' + groupsHtml + '</tbody></table>' +
        '<h4>重叠包对（按共享音频数降序）</h4><table class="analysis-table dup-pairs-table"><thead><tr><th>包 A</th><th>包 B</th><th>共享</th><th>Jaccard</th><th>关系</th><th>差异</th><th>标记</th></tr></thead><tbody>' + pairsRows + '</tbody></table>';
    }
  }

  function render() {
    syncFileHitExportUi();
    if (S.favoriteOnly) { renderFavorites(); return; }
    if (S.playlistOnly) { renderPlaylist(); return; }
    renderAnalysis();
    if (S.analysis) { $("cards").hidden=true; $("empty").hidden=true; $("pager").hidden=true; var ax=$("alpha-index"); if(ax) ax.hidden=true; var qpz=$("quality-panel"); if(qpz&&S.analysis!=="quality") qpz.hidden=true; var bpz=$("backup-panel"); if(bpz&&S.analysis!=="backup") bpz.hidden=true; var chpz=$("charts-panel"); if(chpz&&S.analysis!=="charts") chpz.hidden=true; return; }
    $("cards").hidden=false; $("pager").hidden=false; var ax2=$("alpha-index"); if(ax2) ax2.hidden=false;
    var list = filtered();
    renderNavigation(list);
    var total = list.length;
    var holdPage = fileSearchPageHold();
    var pg = pageWindow(total, S.pageSize, S.page, holdPage);
    var pages = pg.pages;
    S.page = pg.page;
    var start = pg.start;
    var pageItems = holdPage ? [] : list.slice(start, start + S.pageSize);

    var info = $("result-info");
    var scope = S.view === "all" ? "条目（整包 + 子包）" : (S.view === "pkg" ? "整包" : (S.view === "sub" ? "子包" : "整理候选"));
    info.innerHTML = "匹配 <b>" + fmtNum(total) + "</b> / " + fmtNum(ITEMS.length) + " 个" + scope + "（" +
      C.stats.packages + " 包 + " + C.subpackages.length + " 子包）" +
      (total ? "　·　第 <b>" + S.page + "</b> / " + pages + " 页（显示 " + (start + 1) + "–" + Math.min(start + S.pageSize, total) + "）" : "") +
      (S.fileSearch ? fileSearchInfoHtml(list) : searchResultHintHtml());

    $("cards").innerHTML = pageItems.map(cardHtml).join("");
    $("cards").classList.toggle("list-view", S.displayMode === "list");
    var emptyBox = $("empty");
    if (emptyBox) {
      emptyBox.hidden = total > 0;
      if (!total) {
        var hasMainFilter = !!(S.q || S.view !== "all" || S.brand || S.family || S.kind || S.src.size || S.conf.size || S.gran.size || S.yFrom !== null || S.yTo !== null || S.dupOnly || S.qmFilter.size || S.alpha);
        var hasQuery = !!S.q.trim();
        if (S.fileSearch && hasQuery && !NAME_INDEX) {
          var fsStale = NAME_INDEX_ERROR === "目录已更新，请刷新页面后继续";
          emptyBox.innerHTML = NAME_INDEX_ERROR
            ? stateBox({kind:"error",title:NAME_INDEX_ERROR,text:fsStale ? "当前页面属于旧版目录，刷新即可加载与当前目录配套的文件名索引。" : "包内文件名索引按需加载；当前离线或网络不可用时需先联网加载一次，之后浏览器缓存可离线使用。",actions:'<button type="button" class="primary-action small" id="fs-retry">重新加载</button>'})
            : stateBox({kind:"loading",extra:"state-compact",title:"正在加载文件名索引…",text:"首次使用会按需加载全库文件名索引（" + nameIndexSizeLabel() + "），加载后页面与离线缓存可重复使用。"});
        } else if (S.fileSearch && hasQuery && NAME_INDEX) {
          var fsRes = nameSearchCompute();
          var fsTerms = fsRes ? fsRes.terms : [S.q.trim().toLowerCase()];
          emptyBox.innerHTML = fsRes && fsRes.totalFiles
            ? stateBox({kind:"empty",title:"当前筛选范围内没有命中文件",text:"其他包中有匹配的文件名，试试放宽筛选条件或切换视图。"})
            : stateBox({kind:"empty",title:"没有包内文件名匹配",text:"没有包内文件名同时包含“" + esc(fsTerms.join(" + ")) + "”。试试减少关键词或检查拼写；也可以关闭「文件名」回到包名搜索。"});
        } else {
          emptyBox.innerHTML = hasMainFilter
            ? stateBox({kind:"empty",title:"没有匹配的条目",text:hasQuery ? "没有找到符合当前搜索与筛选条件的条目，试试放宽筛选或换一个关键词。" : "当前筛选条件下没有匹配的条目，试试放宽条件或清除全部筛选。",actions:'<button type="button" class="primary-action small" id="empty-clear-filters">清除全部筛选</button>'})
            : stateBox({kind:"empty",title:"暂时没有可显示的条目",text:"当前数据里没有可浏览的条目，请确认目录数据已正确生成。"});
        }
      }
    }
    var ecf = $("empty-clear-filters");
    if (ecf) ecf.onclick = function () { clearAllFilters(); };
    var fsr = $("fs-retry");
    if (fsr) fsr.onclick = function () { nameSearchRetry(); };

    renderPager(pages, total);
    if (!holdPage) writeHash();   // 索引未就绪时保留地址里的 page，等加载成功/超出末页后再校准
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
      d += '<div class="d-sec quick-play"><h4>快速试听</h4><div class="drawer-actions"><button class="primary-action small" data-play-package="' + esc(s.id) + '">▶ 试听第一个铃声</button> <button class="ghost small" data-files="' + esc(s.id) + '">打开文件浏览</button></div></div>';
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
      d += '<div class="d-sec quick-play"><h4>快速试听</h4><div class="drawer-actions"><button class="primary-action small" data-play-package="' + esc(p.id) + '">▶ 试听第一个铃声</button> <button class="ghost small" data-files="' + esc(p.id) + '">打开文件浏览</button></div></div>';
      d += '<div class="d-sec"><h4>音频与体量</h4><dl class="d-kv">' +
        "<dt>音频文件</dt><dd>" + fmtNum(p.audio) + "（去重 " + fmtNum(p.audio_unique) + "，包内重复 " + fmtNum(p.dup_intra) + "）</dd>" +
        "<dt>压缩包</dt><dd>" + fmtSize(p.size_bytes) + " · " + fmtNum(p.file_count) + " 个条目</dd>" +
        "<dt>音频类型</dt><dd>" + esc(kStr) + "</dd>" +
        "<dt>格式</dt><dd>" + esc(pFmt) + "</dd>" +
        "</dl></div>";
      if (p.special || p.dup_group || p.overlaps || p.split) {
        d += '<div class="d-sec"><h4>标记</h4><dl class="d-kv">' +
          (p.special ? "<dt>特殊包</dt><dd>是（特类/非主流机型）</dd>" : "") +
          (p.dup_group ? "<dt>近重复组</dt><dd>" + esc(p.dup_group) + (p.dup_primary ? " · 组内代表包" : "") + ' <button type="button" class="ghost small dup-jump-btn" data-goto-overlap="1" title="关闭详情并打开重复 / 重叠分析">在重复与重叠中查看</button>' + "</dd>" : "") +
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

    var summaryBrand = isSub ? (item.brand || (PKG[item.pkg] && PKG[item.pkg].brand) || "未分类") : (item.brand || "未分类");
    var summaryType = isSub ? "子包档案" : "完整铃声包";
    var summaryAudio = fmtNum(item.audio || 0) + " 个音频";
    d += '<div class="d-sec qm-drawer-sec" id="qm-drawer-sec">' + qmDrawerHtml((isSub ? "sub:" : "pkg:") + item.id) + '</div>';
    d = drawerCoverHtml(item, isSub) + d;
    d = '<div class="drawer-summary"><span class="drawer-summary-type">' + summaryType + '</span><strong>' + esc(item.name) + '</strong><div><span>' + esc(summaryBrand) + '</span><span>·</span><span>' + summaryAudio + '</span><span>·</span><span>' + esc(item.id) + '</span></div></div>' + d;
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

  /* ---------- 第 21 项（清单）：用户数据一键备份与恢复（收藏 + 标签 + 标记 + 设置 → 单个 JSON；只写本机 localStorage） ---------- */
  var BK_VERSION = 1;
  var BK_PENDING = null;        // 已校验、等待用户确认的备份 { parsed, name, size }
  var BK_KEYS = [
    { k: "catalogFavorites", g: "收藏与标签", label: "收藏列表", unit: "条收藏" },
    { k: "catalogFavoriteGroups", g: "收藏与标签", label: "自定义分组", unit: "个分组" },
    { k: "catalogTags", g: "收藏与标签", label: "自由标签", unit: "条标签映射" },
    { k: "catalogFavoriteGroupMeta", g: "收藏与标签", label: "分组颜色与排序", unit: "项设置" },
    { k: "catalogRecent", g: "播放记录", label: "最近播放", unit: "条记录" },
    { k: "catalogPlayQueue", g: "播放记录", label: "播放队列", unit: "条队列" },
    { k: "catalogChartPlays", g: "播放记录", label: "榜单试听计数", unit: "条计数" },
    { k: "catalogQualityMarks", g: "质量标记", label: "档案质量标记", unit: "条标记" },
    { k: "catalogSearchHistory", g: "搜索与筛选", label: "搜索历史", unit: "条记录" },
    { k: "catalogFilters", g: "搜索与筛选", label: "已保存筛选", unit: "条筛选" },
    { k: "catalogIntakeHistory", g: "入库向导", label: "入库记录", unit: "条记录" },
    { k: "catalogIntakeSettings", g: "入库向导", label: "入库设置", unit: "项设置" },
    { k: "catalogTheme", g: "显示与引导", label: "主题模式", unit: "项" },
    { k: "catalogDisplayMode", g: "显示与引导", label: "显示模式", unit: "项" },
    { k: "catalogPwaGuideSeen", g: "显示与引导", label: "安装指引已看过", unit: "项" }
  ];
  function bkSpec(k) { for (var i = 0; i < BK_KEYS.length; i++) if (BK_KEYS[i].k === k) return BK_KEYS[i]; return null; }
  function bkRawGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function bkUtf8(s) { s = String(s === null || s === undefined ? "" : s); try { return new Blob([s]).size; } catch (e) { return s.length; } }
  function bkIsStrKey(k) { return k === "catalogTheme" || k === "catalogDisplayMode" || k === "catalogPwaGuideSeen"; }
  function bkRawParse(k, raw) { if (raw === null || raw === undefined) return null; if (bkIsStrKey(k)) return raw; try { return JSON.parse(raw); } catch (e) { return null; } }
  function bkObj(v) { return v && typeof v === "object" && !Array.isArray(v) ? v : {}; }
  function bkArr(v) { return Array.isArray(v) ? v : []; }
  function bkEntryCount(k, v) {
    if (v === null || v === undefined || v === "") return 0;
    if (k === "catalogFavorites" || k === "catalogFavoriteGroups" || k === "catalogRecent" || k === "catalogSearchHistory" || k === "catalogFilters" || k === "catalogIntakeHistory") return Array.isArray(v) ? v.length : 0;
    if (k === "catalogPlayQueue") return (v && Array.isArray(v.items)) ? v.items.length : 0;
    if (k === "catalogTags") return (v && typeof v === "object" && !Array.isArray(v)) ? Object.keys(v).length : 0;
    if (k === "catalogQualityMarks") return (v && typeof v === "object" && !Array.isArray(v)) ? Object.keys(v).length : 0;
    if (k === "catalogChartPlays") return (v && typeof v === "object" && !Array.isArray(v)) ? Object.keys(v).length : 0;
    if (k === "catalogFavoriteGroupMeta") return (v && typeof v === "object" && !Array.isArray(v)) ? (Object.keys(bkObj(v.colors)).length + bkArr(v.order).length) : 0;
    return 1;
  }
  function bkBadReason(k, raw) {
    if (bkIsStrKey(k)) return "";
    var v; try { v = JSON.parse(raw); } catch (e) { return "不是合法的 JSON"; }
    var arrKeys = { catalogFavorites: 1, catalogFavoriteGroups: 1, catalogRecent: 1, catalogSearchHistory: 1, catalogFilters: 1, catalogIntakeHistory: 1 };
    if (arrKeys[k]) {
      if (!Array.isArray(v)) return "应为数组";
      if ((k === "catalogFavorites" || k === "catalogRecent") &&
          !v.every(function (f) { return f && typeof f.key === "string" && f.key && f.p && f.n; })) return "文件记录缺少标识、包名或文件名";
      if ((k === "catalogSearchHistory" || k === "catalogFavoriteGroups") &&
          !v.every(function (x) { return typeof x === "string"; })) return "应为字符串数组";
      return "";
    }
    if (k === "catalogPlayQueue") return (v === null || (v && Array.isArray(v.items || v.playlist))) ? "" : "缺少播放列表";
    return (v && typeof v === "object" && !Array.isArray(v)) ? "" : "应为对象";
  }
  function bkCountText(k, raw) {
    if (raw === null || raw === undefined) return "无";
    var v = bkRawParse(k, raw);
    return fmtNum(bkEntryCount(k, v)) + " " + ((bkSpec(k) || {}).unit || "项");
  }
  /* 生成备份对象：只读 localStorage 里的个人数据；不含原始索引 / 音频文件 */
  function backupBuild() {
    var data = {}, counts = {}, missing = [], now = statLocalIso();
    BK_KEYS.forEach(function (s) {
      var raw = bkRawGet(s.k);
      if (raw === null) { missing.push(s.k); counts[s.k] = 0; return; }
      data[s.k] = raw;
      counts[s.k] = bkEntryCount(s.k, bkRawParse(s.k, raw));
    });
    return {
      app: "铃声档案馆", kind: "catalogBackup", version: BK_VERSION, exported_at: now,
      index_generated_at: C.generated_at || "",
      index: { packages: (C.stats && C.stats.packages) || 0, audio: (C.stats && C.stats.audio) || 0, subpackages: (C.subpackages && C.subpackages.length) || 0 },
      key_count: Object.keys(data).length, keys: BK_KEYS.map(function (s) { return s.k; }), counts: counts, missing: missing, data: data
    };
  }
  function backupExport() {
    try {
      var payload = backupBuild();
      var name = "catalog_backup_" + statStamp() + ".json";
      downloadTextFile(name, JSON.stringify(payload, null, 2), "application/json");
    } catch (e) { notify("备份导出失败：" + (e && e.message ? e.message : e), "error", 2800); }
  }
  /* 校验备份文件：kind / version / data 结构 / 每个键的类型；不合法的键记入 skipped 不应用 */
  function backupParse(text) {
    var data; try { data = JSON.parse(text); } catch (e) { throw new Error("文件不是合法的 JSON"); }
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("备份文件格式不正确（顶层应为对象）");
    if (data.kind !== "catalogBackup") throw new Error("不是铃声档案馆的用户数据备份（kind=" + (data.kind || "缺失") + "）");
    var ver = Number(data.version || 1); if (!isFinite(ver) || ver < 1) ver = 1;
    if (ver > BK_VERSION) throw new Error("备份版本 v" + ver + " 高于当前页面支持的 v" + BK_VERSION + "，请刷新或更新页面后再恢复");
    if (!data.data || typeof data.data !== "object" || Array.isArray(data.data)) throw new Error("备份缺少 data 字段");
    var out = { exported_at: String(data.exported_at || ""), version: ver, app: String(data.app || ""), index_generated_at: String(data.index_generated_at || ""), index: bkObj(data.index), present: [], items: {}, skipped: [], unknown: [] };
    Object.keys(data.data).forEach(function (k) {
      if (!bkSpec(k)) { out.unknown.push(k); return; }
      out.present.push(k);
      var raw = data.data[k];
      if (typeof raw !== "string") { out.skipped.push({ k: k, why: "值不是字符串" }); return; }
      var why = bkBadReason(k, raw);
      if (why) { out.skipped.push({ k: k, why: why }); return; }
      out.items[k] = raw;
    });
    if (out.skipped.length) throw new Error("备份校验失败，未修改本机数据：" + out.skipped.map(function (x) { return x.k + "（" + x.why + "）"; }).join("、"));
    if (!Object.keys(out.items).length) throw new Error("备份里没有可恢复的数据");
    return out;
  }
  // 覆盖、合并共用同一套提交逻辑。先计算并校验全部写入，再清理缺失键。
  function restoreBackup(parsed, merge) {
    var before = new Map(), writes = new Map(), removals = [], applied = [];
    function read(k) { return writes.has(k) ? writes.get(k) : before.get(k); }
    function stage(k, raw) { writes.set(k, raw); return true; }
    try {
      if (parsed.skipped && parsed.skipped.length) throw new Error("备份包含校验未通过的键");
      if (!Object.keys(parsed.items).length) throw new Error("没有可恢复的数据");
      BK_KEYS.forEach(function (s) { before.set(s.k, localStorage.getItem(s.k)); });
      Object.keys(parsed.items).forEach(function (k) {
        var raw = parsed.items[k];
        if (!bkSpec(k) || typeof raw !== "string" || bkBadReason(k, raw)) throw new Error(k + " 校验失败");
      });
      var result;
      if (merge) {
        result = planBackupMerge(parsed, read, stage);
      } else {
        before.forEach(function (raw, k) {
          if (Object.prototype.hasOwnProperty.call(parsed.items, k)) stage(k, parsed.items[k]);
          else if (raw !== null) removals.push(k);
        });
        result = { n: writes.size, cleared: removals.length };
      }
      writes.forEach(function (raw, k) {
        if (bkBadReason(k, raw)) throw new Error(k + " 恢复值无效");
      });
      writes.forEach(function (raw, k) {
        if (raw === before.get(k)) return;
        localStorage.setItem(k, raw);
        applied.push(k);
      });
      removals.forEach(function (k) {
        localStorage.removeItem(k);
        applied.push(k);
      });
      result.failed = 0;
      return result;
    } catch (err) {
      var unrestored = [];
      applied.reverse().forEach(function (k) {
        try {
          if (before.get(k) === null) localStorage.removeItem(k);
          else localStorage.setItem(k, before.get(k));
        } catch (rollbackError) { unrestored.push(k); }
      });
      var state = unrestored.length ? "回滚未完成，请检查 " + unrestored.join("、") :
                  (applied.length ? "已回滚到恢复前的状态" : "本机数据未改变");
      return { failed: 1, error: "恢复失败（" + (err.message || err) + "），" + state };
    }
  }
  function backupReplace(parsed) { return restoreBackup(parsed, false); }
  function backupMerge(parsed) { return restoreBackup(parsed, true); }
  /* 合并恢复：保留本机现有数据，把备份里多出来的收藏 / 标签 / 分组 / 标记等并进来；不覆盖已有内容 */
  function planBackupMerge(parsed, read, stage) {
    var items = parsed.items, notes = [], changed = 0;
    function has(k) { return Object.prototype.hasOwnProperty.call(items, k); }
    function note(k, text, did) { notes.push(text); if (did) changed++; }
    // 收藏：按 key 去重并集（本机在前）
    if (has("catalogFavorites")) {
      var curF = bkArr(bkRawParse("catalogFavorites", read("catalogFavorites"))), remF = bkArr(bkRawParse("catalogFavorites", items.catalogFavorites)), seenF = {}, addF = 0;
      curF.forEach(function (f) { if (f && f.key) seenF[f.key] = 1; });
      remF.forEach(function (f) { if (f && f.key && !seenF[f.key]) { curF.push(f); seenF[f.key] = 1; addF++; } });
      if (addF) stage("catalogFavorites", JSON.stringify(curF));
      note("catalogFavorites", addF ? "收藏 +" + addF : "收藏 无新增", addF > 0);
    }
    // 自定义分组：并集，最多 30 个
    if (has("catalogFavoriteGroups")) {
      var curG = bkArr(bkRawParse("catalogFavoriteGroups", read("catalogFavoriteGroups"))), remG = bkArr(bkRawParse("catalogFavoriteGroups", items.catalogFavoriteGroups)), addG = 0, skipG = 0;
      remG.forEach(function (g) { g = String(g || "").trim(); if (!g || g === "未分组" || curG.indexOf(g) >= 0) return; if (curG.length >= 30) { skipG++; return; } curG.push(g); addG++; });
      if (addG) stage("catalogFavoriteGroups", JSON.stringify(curG));
      note("catalogFavoriteGroups", addG ? ("分组 +" + addG + (skipG ? "（超 30 上限略过 " + skipG + "）" : "")) : "分组 无新增", addG > 0);
    }
    // 标签：只给当前存在的收藏补标签，每条 ≤8 个、标签 ≤24 字、全套 ≤80 个；不覆盖已有
    if (has("catalogTags")) {
      var curT = bkObj(bkRawParse(TAG_STORE_KEY, read(TAG_STORE_KEY))), remT = bkObj(bkRawParse("catalogTags", items.catalogTags)), favKeys = {}, totalT = 0, addT = 0, skipT = 0;
      bkArr(bkRawParse("catalogFavorites", read("catalogFavorites"))).forEach(function (f) { if (f && f.key) favKeys[f.key] = 1; });
      Object.keys(curT).forEach(function (k) { if (Array.isArray(curT[k]) && favKeys[k]) totalT += curT[k].length; });
      Object.keys(remT).forEach(function (k) {
        if (!favKeys[k] || !Array.isArray(remT[k])) return;
        var list = Array.isArray(curT[k]) ? curT[k].map(tagsCleanName).filter(Boolean) : [];
        remT[k].forEach(function (t) {
          t = tagsCleanName(t); if (!t || list.indexOf(t) >= 0) return;
          if (list.length >= TAG_MAX_PER_ITEM || totalT >= TAG_MAX_TOTAL) { skipT++; return; }
          list.push(t); totalT++; addT++;
        });
        if (list.length) curT[k] = list;
      });
      if (addT) stage(TAG_STORE_KEY, JSON.stringify(curT));
      note("catalogTags", addT ? ("标签 +" + addT + (skipT ? "（超上限略过 " + skipT + "）" : "")) : "标签 无新增", addT > 0);
    }
    // 分组颜色与排序：颜色只补缺，排序只追加未出现过的组名
    if (has("catalogFavoriteGroupMeta")) {
      var rm = bkObj(bkRawParse("catalogFavoriteGroupMeta", items.catalogFavoriteGroupMeta)), m = bkObj(bkRawParse(GROUP_META_KEY, read(GROUP_META_KEY))), chM = 0;
      m.colors = bkObj(m.colors);
      m.order = bkArr(m.order);
      Object.keys(bkObj(rm.colors)).forEach(function (g) { var c = rm.colors[g]; if (g !== "未分组" && /^#[0-9a-fA-F]{6}$/.test(c) && !m.colors[g]) { m.colors[g] = String(c).toLowerCase(); chM++; } });
      bkArr(rm.order).forEach(function (g) { if (g && m.order.indexOf(g) < 0) { m.order.push(g); chM++; } });
      if (chM) stage(GROUP_META_KEY, JSON.stringify(m));
      note("catalogFavoriteGroupMeta", chM ? ("分组颜色/排序 +" + chM) : "分组颜色/排序 无新增", chM > 0);
    }
    // 最近播放：按 key 并集，按 at 倒序，最多 40 条
    if (has("catalogRecent")) {
      var curR = bkArr(bkRawParse("catalogRecent", read("catalogRecent"))), remR = bkArr(bkRawParse("catalogRecent", items.catalogRecent)), seenR = {}, addR = 0;
      curR.forEach(function (r) { if (r && r.key) seenR[r.key] = 1; });
      remR.forEach(function (r) { if (r && r.key && !seenR[r.key]) { curR.push(r); seenR[r.key] = 1; addR++; } });
      if (addR) { curR.sort(function (a, b) { return (Number(b.at) || 0) - (Number(a.at) || 0); }); stage("catalogRecent", JSON.stringify(curR.slice(0, 40))); }
      note("catalogRecent", addR ? "最近播放 +" + addR : "最近播放 无新增", addR > 0);
    }
    // 播放队列：本机队列为空时才采用备份里的队列
    if (has("catalogPlayQueue")) {
      var curQ = bkObj(bkRawParse("catalogPlayQueue", read("catalogPlayQueue"))), remQ = bkObj(bkRawParse("catalogPlayQueue", items.catalogPlayQueue));
      var didQ = false;
      if (!bkArr(curQ.items).length && bkArr(remQ.items).length) { didQ = stage("catalogPlayQueue", items.catalogPlayQueue); }
      note("catalogPlayQueue", didQ ? "播放队列 已采用备份（本机为空）" : "播放队列 保持本机", didQ);
    }
    // 质量标记：只补本机未标记的条目（本机已有标记优先）
    if (has("catalogQualityMarks")) {
      var curQm = bkObj(bkRawParse("catalogQualityMarks", read("catalogQualityMarks"))), remQm = bkObj(bkRawParse("catalogQualityMarks", items.catalogQualityMarks)), addQm = 0;
      Object.keys(remQm).forEach(function (t) { if (curQm[t]) return; var v = remQm[t]; var mk = (v && typeof v === "object") ? v.mark : v; if (qmValid(mk)) { curQm[t] = (v && typeof v === "object") ? { mark: mk, at: Number(v.at || 0) || 0 } : { mark: mk, at: 0 }; addQm++; } });
      if (addQm) stage("catalogQualityMarks", JSON.stringify(curQm));
      note("catalogQualityMarks", addQm ? "质量标记 +" + addQm : "质量标记 无新增", addQm > 0);
    }
    // 榜单试听计数：只补本机没有记录的条目（本机已有记录优先，不覆盖）
    if (has("catalogChartPlays")) {
      var curCp = bkObj(bkRawParse("catalogChartPlays", read("catalogChartPlays"))), remCp = bkObj(bkRawParse("catalogChartPlays", items.catalogChartPlays)), addCp = 0;
      Object.keys(remCp).forEach(function (id) {
        if (curCp[id]) return;
        var rv = remCp[id], rn = (rv && typeof rv === "object") ? (parseInt(rv.n, 10) || 0) : 0;
        if (rn > 0) { curCp[id] = { n: rn, at: Number(rv.at) || 0 }; addCp++; }
      });
      if (addCp) stage("catalogChartPlays", JSON.stringify(curCp));
      note("catalogChartPlays", addCp ? "榜单试听计数 +" + addCp : "榜单试听计数 无新增", addCp > 0);
    }
    // 搜索历史：本机在前、备份追加，最多 8 条
    if (has("catalogSearchHistory")) {
      var curS = bkArr(bkRawParse("catalogSearchHistory", read("catalogSearchHistory"))), remS = bkArr(bkRawParse("catalogSearchHistory", items.catalogSearchHistory)), addS = 0;
      remS.forEach(function (x) { x = String(x || "").trim(); if (x && curS.indexOf(x) < 0 && curS.length < 8) { curS.push(x); addS++; } });
      if (addS) stage("catalogSearchHistory", JSON.stringify(curS.slice(0, 8)));
      note("catalogSearchHistory", addS ? "搜索历史 +" + addS : "搜索历史 无新增", addS > 0);
    }
    // 已保存筛选：按 name + hash 去重追加，最多 60 条
    if (has("catalogFilters")) {
      var curFt = bkArr(bkRawParse("catalogFilters", read("catalogFilters"))), remFt = bkArr(bkRawParse("catalogFilters", items.catalogFilters)), sig = {}, addFt = 0;
      curFt.forEach(function (x) { if (x) sig[(x.name || "") + "|" + (x.hash || "")] = 1; });
      remFt.forEach(function (x) { if (x && typeof x === "object") { var k2 = (x.name || "") + "|" + (x.hash || ""); if (!sig[k2] && curFt.length < 60) { curFt.push(x); sig[k2] = 1; addFt++; } } });
      if (addFt) stage("catalogFilters", JSON.stringify(curFt));
      note("catalogFilters", addFt ? "已保存筛选 +" + addFt : "已保存筛选 无新增", addFt > 0);
    }
    // 入库记录：按内容签名去重追加，最多 60 条
    if (has("catalogIntakeHistory")) {
      var curH = bkArr(bkRawParse("catalogIntakeHistory", read("catalogIntakeHistory"))), remH = bkArr(bkRawParse("catalogIntakeHistory", items.catalogIntakeHistory)), sigH = {}, addH = 0;
      curH.forEach(function (x) { if (x) sigH[JSON.stringify(x)] = 1; });
      remH.forEach(function (x) { if (x && typeof x === "object") { var s2 = JSON.stringify(x); if (!sigH[s2] && curH.length < 60) { curH.push(x); sigH[s2] = 1; addH++; } } });
      if (addH) stage("catalogIntakeHistory", JSON.stringify(curH.slice(0, 60)));
      note("catalogIntakeHistory", addH ? "入库记录 +" + addH : "入库记录 无新增", addH > 0);
    }
    // 入库设置 / 主题 / 显示模式 / 引导标记：本机没有该键时才采用备份
    ["catalogIntakeSettings", "catalogTheme", "catalogDisplayMode", "catalogPwaGuideSeen"].forEach(function (k) {
      if (!has(k)) return;
      var did = false;
      if (read(k) === null) did = stage(k, items[k]);
      note(k, (bkSpec(k) || {}).label + (did ? " 已采用备份（本机未设置）" : " 保持本机"), did);
    });
    return { changed: changed, notes: notes };
  }
  /* 恢复后把内存状态与界面同步到最新 localStorage */
  function backupApplyState() {
    try { qmLoad(); } catch (e) {}
    try { queueLoad(); } catch (e) {}
    try { intakeLoadSettings(); } catch (e) {}
    try { intakeLoadHistory(); } catch (e) {}
    try { themeApply(themeMode(), { silent: true }); } catch (e) {}
    try {
      var dm = (localStorage.getItem("catalogDisplayMode") === "list") ? "list" : "cards";
      S.displayMode = dm;
      var cards = $("cards"); if (cards) cards.classList.toggle("list-view", dm === "list");
      var cb = $("card-view"), lb = $("list-view");
      if (cb) { cb.classList.toggle("on", dm === "cards"); cb.setAttribute("aria-pressed", dm === "cards" ? "true" : "false"); }
      if (lb) { lb.classList.toggle("on", dm === "list"); lb.setAttribute("aria-pressed", dm === "list" ? "true" : "false"); }
    } catch (e) {}
    try { if (typeof qmRenderFilterChips === "function") qmRenderFilterChips(); } catch (e) {}
    S.favoriteTag = "all"; S.favoriteGroup = "all";
    try { render(); } catch (e) {}
    if (S.analysis === "backup") { try { renderBackup(); } catch (e) {} }
  }
  function backupPreviewHtml(p, name, size) {
    var skipWhy = {};
    p.skipped.forEach(function (x) { skipWhy[x.k] = x.why; });
    var rows = BK_KEYS.map(function (s) {
      var inB = Object.prototype.hasOwnProperty.call(p.items, s.k), curRaw = bkRawGet(s.k), badB = !!skipWhy[s.k];
      var bCell = inB ? esc(bkCountText(s.k, p.items[s.k])) : (badB ? '<span class="bk-warn-inline">校验未通过</span>' : '<span class="bk-none">备份不含</span>');
      return '<tr' + ((inB || badB) ? '' : ' class="bk-absent"') + '><td><code>' + esc(s.k) + '</code><small>' + esc(s.label) + '</small></td><td class="num">' + (curRaw === null ? '<span class="bk-none">无</span>' : esc(bkCountText(s.k, curRaw))) + '</td><td class="num">' + bCell + '</td></tr>';
    }).join("");
    var skipHtml = p.skipped.length ? '<p class="bk-warn">校验未通过、不会应用的键（' + p.skipped.length + '）：' + p.skipped.map(function (x) { return '<code>' + esc(x.k) + '</code>（' + esc(x.why) + '）'; }).join("、") + '</p>' : "";
    var unkHtml = p.unknown.length ? '<p class="bk-warn">备份里本页面不认识的键（' + p.unknown.length + '，已忽略）：' + p.unknown.map(function (x) { return '<code>' + esc(x) + '</code>'; }).join("、") + '</p>' : "";
    var meta = '备份时间 <b>' + esc(p.exported_at || "未知") + '</b> · 版本 v' + esc(p.version) + ' · 文件 ' + esc(name || "—") + '（' + fmtSize(size || 0) + '）· 含 <b>' + Object.keys(p.items).length + '</b> / ' + BK_KEYS.length + ' 个键' + (p.index_generated_at ? ' · 备份时索引生成于 ' + esc(p.index_generated_at) : "");
    return '<section class="bk-preview" id="bk-preview">' +
      '<h4>备份预览 <span class="d-note">· 校验通过，确认后再写入本机</span></h4>' +
      '<p class="bk-meta">' + meta + '</p>' +
      '<div class="qm-table-wrap"><table class="qm-table bk-table"><thead><tr><th>键名 / 内容</th><th class="num">本机现有</th><th class="num">备份内容</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      skipHtml + unkHtml +
      '<div class="bk-actions"><button type="button" class="primary-action small" id="bk-apply-replace" title="写入备份后清理备份不含的个人数据">覆盖恢复</button><button type="button" class="ghost small" id="bk-apply-merge" title="保留本机现有数据，把备份里多出来的收藏 / 标签 / 分组 / 标记等合并进来">合并恢复（保留本机）</button><button type="button" class="ghost small" id="bk-cancel">取消</button></div>' +
      '<p class="bk-note">覆盖恢复：本机有而备份没有的键会被清空；备份校验失败时不会写入任何数据。合并恢复：收藏按 key 去重、标签只增不覆盖、质量标记只补未标记的条目、分组颜色只补缺。<b>两种方式恢复前都建议先点上方「导出备份 JSON」存一份当前状态。</b></p></section>';
  }
  function renderBackup() {
    var bp = $("backup-panel"); if (!bp) return;
    var rowsHtml = "", haveKeys = 0, totalSize = 0, favN = 0, markN = 0, tagN = 0;
    BK_KEYS.forEach(function (s) {
      var raw = bkRawGet(s.k), has = raw !== null, bad = false, cnt = 0, sz = 0;
      if (has) {
        haveKeys++;
        bad = !!bkBadReason(s.k, raw);
        cnt = bkEntryCount(s.k, bkRawParse(s.k, raw));
        sz = bkUtf8(raw);
        totalSize += sz;
      }
      if (s.k === "catalogFavorites") favN = cnt;
      if (s.k === "catalogQualityMarks") markN = cnt;
      if (s.k === "catalogTags") tagN = cnt;
      rowsHtml += '<tr><td><code>' + esc(s.k) + '</code><small>' + esc(s.g) + ' · ' + esc(s.label) + '</small></td><td>' + (has ? (bad ? '<span class="bk-warn-inline">内容异常</span>' : fmtNum(cnt)) : '<span class="bk-none">未设置</span>') + '</td><td class="num">' + (has ? fmtSize(sz) : '—') + '</td></tr>';
    });
    var prevHtml = BK_PENDING ? backupPreviewHtml(BK_PENDING.parsed, BK_PENDING.name, BK_PENDING.size) : stateBox({ kind: "empty", extra: "state-compact", title: "还没有选择备份文件", text: "点右上角「导出备份 JSON」把当前全部个人数据存成单个文件（文件名 catalog_backup_YYYYMMDD-HHMM.json）；换电脑或重装浏览器后，点「导入备份…」选择该文件，校验并预览后再决定覆盖恢复或合并恢复。" });
    bp.innerHTML = '<div class="panel-head bk-head"><div><span class="panel-kicker">BACKUP &amp; RESTORE</span><h3>用户数据备份与恢复 <span class="d-note">· 收藏 / 标签 / 标记 / 设置 → 单个 JSON 文件</span></h3></div><div class="stat-tools bk-tools"><button type="button" class="primary-action small" id="bk-export" title="把当前全部个人数据导出为一个备份 JSON 文件（kind: catalogBackup）">导出备份 JSON</button><button type="button" class="ghost small" id="bk-import" title="选择之前导出的 catalog_backup_*.json：先校验 + 预览，再选覆盖或合并恢复">导入备份…</button><input type="file" id="bk-import-file" accept=".json,application/json" hidden></div></div>' +
      '<div class="stat-cards qm-cards bk-cards">' +
        '<div class="stat-card"><span>本机已存键</span><strong>' + haveKeys + ' / ' + BK_KEYS.length + '</strong><small>个人数据键（不含索引）</small></div>' +
        '<div class="stat-card"><span>收藏</span><strong>' + fmtNum(favN) + '</strong><small>catalogFavorites</small></div>' +
        '<div class="stat-card"><span>标签映射</span><strong>' + fmtNum(tagN) + '</strong><small>catalogTags</small></div>' +
        '<div class="stat-card"><span>质量标记</span><strong>' + fmtNum(markN) + '</strong><small>catalogQualityMarks</small></div>' +
        '<div class="stat-card"><span>预计备份大小</span><strong>' + fmtSize(totalSize) + '</strong><small>导出文件约 ' + fmtNum(totalSize) + ' 字节</small></div>' +
        '<div class="stat-card"><span>备份版本</span><strong>v' + BK_VERSION + '</strong><small>kind: catalogBackup</small></div>' +
      '</div>' +
      '<h4>本机个人数据（即将包含在备份里的键）</h4>' +
      '<div class="qm-table-wrap"><table class="qm-table bk-table"><thead><tr><th>键名 / 内容</th><th>条数</th><th class="num">大小</th></tr></thead><tbody>' + rowsHtml + '</tbody></table></div>' +
      '<div id="bk-preview-wrap">' + prevHtml + '</div>' +
      '<p class="stat-foot">备份只包含本机浏览器 localStorage 里的个人数据（收藏 / 标签 / 分组颜色与排序 / 最近播放 / 播放队列 / 质量标记 / 搜索与筛选历史 / 入库记录与设置 / 主题与显示模式），不包含索引与音频文件（索引和素材库保持只读）。恢复只写本机 localStorage，不会写入索引，也不会修改任何原始文件；恢复后页面会自动刷新状态。</p>';
  }
  function backupAfterApply() {
    backupApplyState();
    if (S.analysis === "backup") renderBackup();
  }
  function bindBackupPanel() {
    var bp = $("backup-panel"); if (!bp) return;
    bp.addEventListener("click", function (e) {
      var t = e.target;
      if (t.closest("#bk-export")) { backupExport(); return; }
      if (t.closest("#bk-import")) { var fin = $("bk-import-file"); if (fin) { fin.value = ""; fin.click(); } return; }
      if (t.closest("#bk-cancel")) { BK_PENDING = null; renderBackup(); return; }
      if (t.closest("#bk-apply-replace")) {
        if (!BK_PENDING) return;
        var p = BK_PENDING.parsed, nApply = Object.keys(p.items).length;
        if (!window.confirm("覆盖恢复会用备份（" + (p.exported_at || "未知时间") + "）替换本机现有的这些个人数据：共写入 " + nApply + " 个键；本机有而备份没有的键会被清空。\n此操作只影响本机浏览器 localStorage，建议先导出当前状态留底。确定覆盖恢复吗？")) return;
        var rr = backupReplace(p);
        if (rr.failed) { notify(rr.error, "error", 6000); return; }
        BK_PENDING = null;
        notify("已覆盖恢复 " + rr.n + " 个键" + (rr.cleared ? "，清空 " + rr.cleared + " 个备份里没有的键" : ""), "success", 3600);
        backupAfterApply();
        return;
      }
      if (t.closest("#bk-apply-merge")) {
        if (!BK_PENDING) return;
        var pm = BK_PENDING.parsed, rm = backupMerge(pm);
        if (rm.failed) { notify(rm.error, "error", 6000); return; }
        BK_PENDING = null;
        notify("已合并恢复：更新 " + rm.changed + " 个键（" + rm.notes.join("；") + "）", "success", 4200);
        backupAfterApply();
        return;
      }
    });
    bp.addEventListener("change", function (e) {
      if (!e.target || e.target.id !== "bk-import-file") return;
      var file = e.target.files && e.target.files[0]; if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var parsed = backupParse(reader.result);
          BK_PENDING = { parsed: parsed, name: file.name, size: bkUtf8(reader.result) };
          if (S.analysis === "backup") renderBackup();
          notify("备份校验通过，请查看预览后选择恢复方式", "success", 2400);
        } catch (err) { BK_PENDING = null; notify("备份导入失败：" + (err && err.message ? err.message : err), "error", 3600); }
        e.target.value = "";
      };
      reader.onerror = function () { notify("备份导入失败：无法读取文件", "error", 2800); e.target.value = ""; };
      reader.readAsText(file, "utf-8");
    });
  }

  /* ---------- 事件绑定 ---------- */
  function debounce(fn, ms) {
    var t;
    return function () { clearTimeout(t); var a = arguments; t = setTimeout(function () { fn.apply(null, a); }, ms); };
  }

  var NAV_ACTIVE_ACTION = null;
  var LG = { targets: [], animations: new Set(), mode: "basic", motion: false, nav: null, index: 0, resize: 0, paint: 0 };
  function lgAnimate(el, frames, duration) {
    if (!el || !el.animate || !LG.motion || LG.mode !== "full" || document.hidden) return;
    if (el._lgAnimation) el._lgAnimation.cancel();
    var animation = el.animate(frames, { duration: duration, easing: "ease-out" });
    el._lgAnimation = animation;
    LG.animations.add(animation);
    animation.onfinish = animation.oncancel = function () {
      LG.animations.delete(animation);
      if (el._lgAnimation === animation) el._lgAnimation = null;
    };
  }

  function syncArchiveNavigation(action, opts) {
    var instant = !!(opts && opts.instant) || NAV_ACTIVE_ACTION === null;
    var groups = document.querySelectorAll(".archive-nav, .mobile-bottom-nav");
    Array.prototype.forEach.call(groups, function (group) {
      Array.prototype.forEach.call(group.querySelectorAll("[data-nav-action]"), function (x) {
        var on = x.getAttribute("data-nav-action") === action;
        x.classList.toggle("on", on);
        if (on) x.setAttribute("aria-current", "page"); else x.removeAttribute("aria-current");
      });
    });
    var mobile = document.querySelector(".mobile-bottom-nav");
    if (mobile) {
      var target = mobile.querySelector(".mobile-nav-item.on");
      var liquid = mobile.querySelector(".mobile-nav-liquid");
      mobile.classList.toggle("nav-no-active", !target);
      if (target && liquid) {
        // 与网格共用等分宽度，屏幕旋转时由 CSS 自动重排，不读取正在缩放的按钮尺寸。
        var next = Number(target.getAttribute("data-nav-index"));
        var delta = next - LG.index, distance = Math.abs(delta);
        var duration = Math.min(420, 250 + distance * 32);
        liquid.style.setProperty("--liquid-duration", duration + "ms");
        liquid.style.setProperty("--liquid-index", String(next));
        LG.index = next;
        if (!instant && distance && LG.nav && LG.nav.visible) {
          var gel = liquid.firstElementChild, stretch = Math.min(.22, .07 + distance * .024);
          gel.style.transformOrigin = delta > 0 ? "22% 50%" : "78% 50%";
          lgAnimate(gel, [
            {transform:"scale(1)"}, {transform:"scale(" + (1 + stretch) + ",.93)",offset:.31},
            {transform:"scale(.965,1.034)",offset:.71}, {transform:"scale(1)"}
          ], duration + 30);
        }
      }
      if (LG.nav) lgHome(LG.nav);
    }
    NAV_ACTIVE_ACTION = action;
  }

  /* 玻璃仅负责绘制，所有导航和播放动作仍由原处理器执行。 */
  function lgSvgEl(t) {
    var ns = "http://www.w3.org/2000/svg", id = "lg-fx-" + t.name;
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", "0"); svg.setAttribute("height", "0");
    svg.setAttribute("aria-hidden", "true"); svg.style.position = "absolute";
    svg.innerHTML = '<defs><filter id="' + id + '" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">' +
      '<feImage x="0" y="0" width="100%" height="100%" preserveAspectRatio="none" result="map"/>' +
      '<feDisplacementMap in="SourceGraphic" in2="map" scale="' + t.scale + '" xChannelSelector="R" yChannelSelector="G"/>' +
      '</filter></defs>';
    document.body.appendChild(svg);
    t.svg = svg;
    t.image = svg.querySelector("feImage");
    t.el.style.setProperty("--lg-map", "url(#" + id + ")");
  }

  function lgBuildMap(w, h, radii, bezel) {
    // 在 CSS 像素中求距离与法线，网格只负责采样。每张图最多约 64K 像素，跳过中间的中性区。
    var ratio = Math.min(1, Math.sqrt(65536 / (w * h)), 1280 / Math.max(w, h));
    var cw = Math.max(2, Math.floor(w * ratio)), ch = Math.max(2, Math.floor(h * ratio));
    var cv = document.createElement("canvas"); cv.width = cw; cv.height = ch;
    var ctx = cv.getContext("2d");
    if (!ctx) return "";
    var img = ctx.createImageData(cw, ch), data = img.data, pixels = new Uint32Array(data.buffer);
    data[0] = data[1] = data[2] = 128; data[3] = 255;
    pixels.fill(pixels[0]);
    var hx = w / 2, hy = h / 2, dx = w / cw, dy = h / ch;
    var edge = Math.max.apply(Math, radii) + bezel;
    var skip = Math.ceil(edge / dx);
    for (var y = 0; y < ch; y++) {
      var py = (y + .5) * dy - hy, by = hy - Math.abs(py);
      for (var x = 0; x < cw; x++) {
        if (by >= edge && x === skip && cw > 2 * skip) x = cw - skip;
        var px = (x + .5) * dx - hx, bx = hx - Math.abs(px);
        var r = radii[py < 0 ? (px < 0 ? 0 : 1) : (px < 0 ? 3 : 2)];
        var nx = 0, ny = 0, d;
        if (bx < r && by < r) {
          // 圆角沿圆心法线取样。直边（包括半径为零的矩形）沿最近边的法线取样。
          var ax = r - bx, ay = r - by, len = Math.sqrt(ax * ax + ay * ay);
          d = r - len; nx = ax / len; ny = ay / len;
        } else if (bx < by) { d = bx; nx = 1; }
        else { d = by; ny = 1; }
        if (d >= bezel) continue;
        var k = 1 - Math.max(0, d) / bezel, i = (y * cw + x) * 4;
        k = 127 * k * k;
        data[i] = 128 + (px < 0 ? nx : -nx) * k;
        data[i + 1] = 128 + (py < 0 ? ny : -ny) * k;
      }
    }
    ctx.putImageData(img, 0, 0);
    return cv.toDataURL("image/png");
  }

  function lgRelease(t) {
    t.el.classList.remove("lg-lens");
    if (t.svg) {
      t.svg.remove();
      t.el.style.removeProperty("--lg-map");
      t.image = t.svg = t.key = null;
    }
  }

  function lgRefreshTarget(t) {
    if (!t.visible || !LG.refract || !t.rect) return;
    var w = Math.round(t.rect.width), h = Math.round(t.rect.height);
    var key = [w, h, t.radii.join(",")].join("/");
    if (key !== t.key) {
      var url = lgBuildMap(w, h, t.radii, Math.min(t.bezel, h * .34, w * .34));
      if (!url) return;
      if (!t.svg) lgSvgEl(t);
      t.image.setAttribute("width", String(w)); t.image.setAttribute("height", String(h));
      t.image.setAttribute("href", url);
      t.key = key;
    }
    if (!t.el.classList.contains("lg-lens")) t.el.classList.add("lg-lens");
  }

  // 缓存位置，事件只提交最后一个样本。只移动光斑，不改父容器的渐变。
  function lgCanLight(t) {
    return LG.mode === "full" && LG.motion && !document.hidden && t.visible;
  }

  function lgFade(t) {
    if (t.frame) cancelAnimationFrame(t.frame);
    t.frame = 0;
    if (t.layer && t.layer.classList.contains("is-lit")) t.layer.classList.remove("is-lit");
  }

  function lgPoint(t, x, y, home) {
    if (!lgCanLight(t)) return;
    t.x = x; t.y = y; t.home = home;
    if (t.frame) return;
    t.frame = requestAnimationFrame(function () {
      t.frame = 0;
      if (!lgCanLight(t)) return;
      if (t.moved) { t.rect = t.el.getBoundingClientRect(); t.moved = false; }
      var r = t.rect;
      if (!r.width || !r.height) return;
      var left = Math.round(t.home ? r.width * t.x : t.x - r.left);
      var top = Math.round(t.home ? r.height * t.y : t.y - r.top);
      var scroll = t.name === "side" ? t.el.scrollTop : 0;
      if (!t.layer) {
        t.layer = document.createElement("span");
        t.layer.className = "lg-light";
        t.layer.setAttribute("aria-hidden", "true");
        t.spot = t.layer.appendChild(document.createElement("i"));
        t.el.appendChild(t.layer);
      }
      if (scroll !== t.scroll) {
        t.scroll = scroll;
        if (t.name === "side") t.layer.style.transform = "translateY(" + scroll + "px)";
      }
      if (t.left == null || Math.abs(t.left - left) + Math.abs(t.top - top) >= 2) {
        t.spot.style.setProperty("--lg-position", "translate3d(" + left + "px," + top + "px,0)");
        t.left = left; t.top = top;
      }
      if (!t.layer.classList.contains("is-lit")) t.layer.classList.add("is-lit");
    });
  }

  function lgHome(t) {
    if (t === LG.nav && lgCanLight(t) && !t.el.classList.contains("nav-no-active")) {
      lgPoint(t, (LG.index + .5) / t.count, .18, true);
    } else lgFade(t);
  }

  function lgBindLight(t) {
    var el = t.el;
    function follow(e) {
      if (!lgCanLight(t)) return;
      if (t === LG.nav) t.touched = performance.now();
      lgPoint(t, e.clientX, e.clientY, false);
    }
    function leave() { lgHome(t); }
    el.addEventListener("pointerenter", function () { t.moved = true; });
    el.addEventListener("pointermove", follow, { passive: true });
    el.addEventListener("pointerdown", follow, { passive: true });
    el.addEventListener("pointerleave", leave);
    el.addEventListener("pointercancel", leave);
    el.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") leave(); });
    if (t.name === "side") el.addEventListener("scroll", leave, { passive: true });
  }

  function lgTilt(e) {
    var t = LG.nav, a = e.accelerationIncludingGravity;
    if (!a || a.x == null || !lgCanLight(t)) return;
    // 触摸优先。只接受已授权的传感器事件，不主动请求权限。
    var now = performance.now();
    if (now - t.touched < 950 || now - t.lastTilt < 80) return;
    t.lastTilt = now;
    var x = (LG.index + .5) / t.count - a.x * .018;
    lgPoint(t, Math.max(0, Math.min(1, x)), .24 + (a.y || 0) * .02, true);
  }

  function lgWatchTilt() {
    var active = !!(LG.nav && lgCanLight(LG.nav) && window.DeviceMotionEvent);
    if (active === LG.tilting) return;
    LG.tilting = active;
    if (active) window.addEventListener("devicemotion", lgTilt, { passive: true });
    else window.removeEventListener("devicemotion", lgTilt);
  }

  function lgMeasure() {
    LG.paint = 0;
    if (document.hidden) return;
    // 先批量读尺寸，再写样式。关闭的抽屉虽有布局尺寸，也不生成贴图。
    LG.targets.forEach(function (t) {
      var el = t.el;
      var visible = !el.hidden && (t.name !== "drawer" || el.classList.contains("open"));
      var r = visible && el.getBoundingClientRect();
      t.visible = !!(r && r.width && r.height);
      if (!t.visible) return;
      t.rect = r; t.moved = false;
      if (!LG.refract) return;
      var cs = getComputedStyle(el);
      t.radii = [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius, cs.borderBottomLeftRadius]
        .map(function (v) { return Math.min(parseFloat(v) || 0, r.width / 2, r.height / 2); });
    });
    LG.targets.forEach(function (t) {
      if (t.heightVar) {
        var h = t.visible ? Math.ceil(t.rect.height) : 0;
        if (h !== t.height) {
          t.height = h;
          if (h) document.documentElement.style.setProperty(t.heightVar, h + "px");
          else document.documentElement.style.removeProperty(t.heightVar);
        }
      }
      if (!t.visible) {
        lgFade(t);
        if (t.el.classList.contains("lg-lens")) t.el.classList.remove("lg-lens");
        return;
      }
      if (t === LG.nav) {
        if (!t.el.classList.contains("nav-ready")) t.el.classList.add("nav-ready");
        lgHome(t);
      }
    });
    lgWatchTilt();
    // 拖拽窗口时只在大小稳定后更新位移图，隐藏再显示复用上一张。
    clearTimeout(LG.resize);
    if (LG.refract) LG.resize = setTimeout(function () {
      if (document.hidden) return;
      LG.targets.forEach(function (t) {
        try { lgRefreshTarget(t); }
        catch (e) { lgRelease(t); } // 无法生成单张图时继续使用 CSS 磨砂层
      });
    }, 90);
  }

  function lgSchedule() {
    if (!LG.paint && !document.hidden) LG.paint = requestAnimationFrame(lgMeasure);
  }

  function initLiquidGlass() {
    var root = document.documentElement, conn = navigator.connection || {};
    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    var reduceGlass = window.matchMedia("(prefers-reduced-transparency: reduce)");
    var forced = window.matchMedia("(forced-colors: active)");
    var supports = window.CSS && CSS.supports;
    var blur = supports && (CSS.supports("backdrop-filter", "blur(1px)") || CSS.supports("-webkit-backdrop-filter", "blur(1px)"));
    var svg = blur && window.SVGFEDisplacementMapElement && window.SVGFEImageElement &&
      CSS.supports("backdrop-filter", "blur(10px) url(#lg-fx-nav)");
    var resize = window.ResizeObserver && new ResizeObserver(lgSchedule);

    function configure() {
      var memory = navigator.deviceMemory || 8;
      var low = conn.saveData || memory <= 2 || (navigator.hardwareConcurrency <= 4 && memory <= 4);
      LG.mode = !blur || reduceGlass.matches || forced.matches ? "basic" : low ? "lite" : "full";
      LG.motion = !reduceMotion.matches && LG.mode !== "basic";
      LG.refract = svg && LG.mode === "full";
      root.classList.toggle("lg-basic", LG.mode === "basic");
      root.classList.toggle("lg-lite", LG.mode === "lite");
      root.classList.toggle("lg-still", !LG.motion);
      if (!LG.motion || LG.mode !== "full") LG.animations.forEach(function (a) { a.cancel(); });
      LG.targets.forEach(function (t) {
        if (!LG.refract) lgRelease(t);
        if (!lgCanLight(t)) lgFade(t);
      });
      lgWatchTilt();
      lgSchedule();
    }

    // 各组件独立缓存。播放条会重建内容，材质留在容器，光斑仅在交互时插入。
    function add(selector, name, scale, bezel, heightVar) {
      var el = document.querySelector(selector);
      if (!el) return;
      var t = { el: el, name: name, scale: scale, bezel: bezel, heightVar: heightVar, height: 0 };
      LG.targets.push(t);
      if (name === "nav") {
        LG.nav = t;
        t.count = el.querySelectorAll("[data-nav-index]").length;
        if (t.count) el.style.setProperty("--nav-count", String(t.count));
        t.touched = t.lastTilt = 0;
      }
      if (name !== "drawer") lgBindLight(t);
      if (resize) resize.observe(el);
      if (name === "drawer" && window.MutationObserver) {
        new MutationObserver(lgSchedule).observe(el, {attributes: true, attributeFilter: ["aria-hidden"]});
      }
      if (name === "now" && window.MutationObserver) {
        new MutationObserver(function () {
          if (t.layer && !el.contains(t.layer)) { lgFade(t); t.layer = t.spot = t.left = null; }
        }).observe(el, { childList: true });
      }
      if (!resize && window.MutationObserver && name !== "drawer") {
        new MutationObserver(lgSchedule).observe(el, {attributes: true, attributeFilter: ["hidden", "class"]});
      }
    }
    add(".mobile-bottom-nav", "nav", 24, 15);
    add(".topbar", "top", 15, 13, "--lg-header-h");
    add(".sidebar", "side", 12, 10);
    add("#drawer", "drawer", 17, 14);
    add(".now-playing", "now", 17, 11, "--lg-playing-h");
    add(".player-controls", "ctl", 14, 10, "--lg-controls-h");
    [reduceMotion, reduceGlass, forced, conn].forEach(function (source) {
      if (source.addEventListener) source.addEventListener("change", configure);
      else if (source.addListener) source.addListener(configure);
    });
    window.addEventListener("resize", lgSchedule);
    window.addEventListener("scroll", function () {
      LG.targets.forEach(function (t) { if (t.name === "side" || t.name === "top") t.moved = true; });
    }, { passive: true });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        clearTimeout(LG.resize);
        if (LG.paint) cancelAnimationFrame(LG.paint);
        LG.paint = 0;
        LG.targets.forEach(lgFade);
        LG.animations.forEach(function (a) { a.cancel(); });
        lgWatchTilt();
      } else lgSchedule();
    });
    document.addEventListener("pointerdown", function (e) {
      if (!LG.motion || LG.mode !== "full" || !e.target.closest ||
          e.target.closest("select,option,button,a,input,label")) return;
      var card = e.target.closest(".card");
      if (card) lgAnimate(card, [{transform:"scale(1)"},{transform:"scale(.985)",offset:.32},{transform:"scale(1)"}], 235);
    }, true);
    configure();
  }

  function handleArchiveNavigation(action) {
    if (!action) return;
    if (isReadonlyView() && READONLY_HIDDEN_NAV[action]) {
      notify("只读访问不提供该本地工具", "info", 2200);
      return;
    }
    if (action === "all") { S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.page = 1; }
    if (action === "favorites") { S.analysis = ""; S.playlistOnly = false; S.favoriteOnly = true; S.page = 1; }
    if (action === "playlist") { S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = true; S.page = 1; }
    if (action === "files") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "files" ? "" : "files"; if (S.analysis === "files" && !S.filePkg) { S.pendingFilePkg = firstVisiblePkg() || ""; } }
    if (action === "overlap") { S.favoriteOnly = false; S.playlistOnly = false; S.analysis = S.analysis === "overlap" ? "" : "overlap"; }
    if (action === "stats") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "stats" ? "" : "stats"; }
    if (action === "random") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "random" ? "" : "random"; }
    if (action === "quality") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "quality" ? "" : "quality"; }
    if (action === "charts") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "charts" ? "" : "charts"; }
    if (action === "intake") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "intake" ? "" : "intake"; if (S.analysis === "intake") intakeLoadHistory(); }
    if (action === "backup") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = S.analysis === "backup" ? "" : "backup"; if (S.analysis !== "backup") BK_PENDING = null; }
    var active = S.favoriteOnly ? "favorites" : (S.playlistOnly ? "playlist" : (S.analysis || "all"));
    syncArchiveNavigation(active);
    render();
    if (action === "random" && S.analysis === "random") {
      // 用户点击「随机发现」本身就是一次手势，可以直接抽一首并试听
      randomPickAndPlay();
      var rpnl = $("random-panel"); if (rpnl && rpnl.scrollIntoView) { try { rpnl.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {} }
    }
  }
  function bindArchiveNavigation(root) {
    if (!root) return;
    var isMobile = root.classList.contains("mobile-bottom-nav"), lastIcon;
    function pressEnd() { if (isMobile) root.classList.remove("is-pressing"); }
    if (isMobile) {
      root.addEventListener("pointerdown", function (e) {
        var item = e.target && e.target.closest ? e.target.closest(".mobile-nav-item") : null;
        if (!item || !root.contains(item)) return;
        root.classList.add("is-pressing");
      });
      root.addEventListener("pointerleave", pressEnd);
      window.addEventListener("pointerup", pressEnd, true);
      window.addEventListener("pointercancel", pressEnd, true);
      window.addEventListener("blur", pressEnd);
      document.addEventListener("visibilitychange", function () { if (document.hidden) pressEnd(); });
    }
    root.addEventListener("click", function (e) {
      var b = e.target.closest("[data-nav-action]");
      if (!b || !root.contains(b)) return;
      if (isMobile) {
        root.classList.remove("is-pressing");
        // 连点时只保留最新图标的回弹，以免几枚图标同时停留在放大状态。
        if (lastIcon && lastIcon._lgAnimation) lastIcon._lgAnimation.cancel();
        lastIcon = b.querySelector(".mobile-nav-icon");
        lgAnimate(lastIcon, [
          {transform:"scale(.91)"}, {transform:"translateY(-2px) scale(1.15)",offset:.48},
          {transform:"translateY(-1px) scale(1.08)"}
        ], 275);
      }
      handleArchiveNavigation(b.getAttribute("data-nav-action"));
    });
  }
  /* ---------- 搜索增强：历史键盘上下选 + 组合语法提示（第 30 步） ---------- */
  var SEARCH_SUGGEST = { rows: [], active: -1, q: "" };
  var SEARCH_FAMILY_CACHE = null;
  function searchFamilies() {
    if (SEARCH_FAMILY_CACHE) return SEARCH_FAMILY_CACHE;
    var m = {}; ITEMS.forEach(function (it) { if (it.os_family) m[it.os_family] = 1; });
    SEARCH_FAMILY_CACHE = Object.keys(m).sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    return SEARCH_FAMILY_CACHE;
  }
  function searchHistory() { try { var h=JSON.parse(localStorage.catalogSearchHistory||"[]"); return Array.isArray(h)?h:[]; } catch(e){ return []; } }
  function saveSearchHistory(q) { q=String(q||"").trim(); if(!q)return; var h=searchHistory().filter(function(x){return x!==q;}); h.unshift(q); try{localStorage.catalogSearchHistory=JSON.stringify(h.slice(0,8));}catch(e){} }
  function searchSuggestValueRows(field, prefix, val) {
    // 语法取值提示：按字段给出候选（品牌/年份/类型/家族/来源/置信度）
    var out = [], seen = {};
    function add(v, kind) { if (out.length >= 7) return; var t = prefix + SEARCH_KEY_LABELS[field] + ":" + (/\s/.test(v) ? '"' + v + '"' : v); if (seen[t]) return; seen[t] = 1; out.push({ text: t, kind: kind, icon: "⊕", mode: "submit" }); }
    if (field === "brand") {
      C.brands.forEach(function (b) { var bl = String(b).toLowerCase(), py = pyBuild(b); if (!val || bl.indexOf(val) >= 0 || searchTermInPy(py, val)) add(b, "品牌"); });
    } else if (field === "year") {
      var ys = []; for (var y = C.stats.year_max; y >= C.stats.year_min; y--) ys.push(y);
      ys.forEach(function (y) { if (!val || String(y).indexOf(val) >= 0) add(y, "年份"); });
    } else if (field === "kind") {
      Object.keys(C.labels.kind).forEach(function (k) { var lab = String(C.labels.kind[k] || k), py = pyBuild(lab); if (!val || k.indexOf(val) >= 0 || lab.indexOf(val) >= 0 || searchTermInPy(py, val)) add(lab, "类型"); });
    } else if (field === "family") {
      searchFamilies().forEach(function (f) { if (!val || f.toLowerCase().indexOf(val) >= 0) add(f, "家族"); });
    } else if (field === "src") {
      Object.keys(C.labels.src).forEach(function (k) { var lab = String(C.labels.src[k] || k); if (!val || k.indexOf(val) >= 0 || lab.indexOf(val) >= 0) add(lab, "来源"); });
    } else if (field === "conf") {
      Object.keys(C.labels.conf).forEach(function (k) { var lab = String(C.labels.conf[k] || k); if (!val || k.indexOf(val) >= 0 || lab.indexOf(val) >= 0) add(lab, "置信度"); });
    }
    return out;
  }
  function searchSuggestions(q) {
    var raw = String(q || "").trim(), ql = raw.toLowerCase();
    var out = [], seen = {};
    function push(row) { if (out.length >= 7) return; var key = row.text; if (!key || seen[key]) return; seen[key] = 1; out.push(row); }
    var toks = searchTokens(raw);
    var last = toks.length ? toks[toks.length - 1] : "";
    var prefix = toks.length > 1 ? toks.slice(0, -1).join(" ") + " " : "";
    var cm = /^([^:：]+)[:：](.*)$/.exec(last);
    if (cm) {
      // 已输入 字段:值 → 给出该字段的候选值（品牌:华为 / 年份:2015 …）
      var fld = SEARCH_KEY_ALIASES[cm[1].trim().toLowerCase()] || "";
      var val = cm[2].trim().replace(/^["'“]|["'”]$/g, "").toLowerCase();
      if (fld) {
        searchSuggestValueRows(fld, prefix, val).forEach(push);
        if (out.length) return out;
        // 没打到候选值（如年份范围 2010-2016 / 品牌生僻字）：仍给出「按此语法搜索」一项，便于回车直接执行
        if (val) { push({ text: raw, kind: "语法 · 直接搜索", icon: "↵", mode: "submit" }); return out; }
        // 刚输入 "品牌:" 且无候选：提示可输入的字段值范围
        searchSuggestValueRows(fld, prefix, "").forEach(push);
        return out;
      }
    } else if (last) {
      // 正在输入字段名 → 补全 "品牌:" 等
      SEARCH_SYNTAX_KEYS.forEach(function (k) {
        if (k.indexOf(last) === 0 && k !== last) push({ text: prefix + k + ":", kind: "语法 · 按" + k + "筛选", icon: "⊕", mode: "append" });
      });
      if (last === "年份" || last === "品牌" || last === "类型" || last === "家族" || last === "来源" || last === "置信度") push({ text: prefix + last + ":", kind: "语法 · 继续输入取值", icon: "⊕", mode: "append" });
    }
    // 搜索历史（支持拼音/首字母匹配历史词）
    searchHistory().forEach(function (x) {
      if (!ql) { push({ text: x, kind: "历史", icon: "↺", mode: "submit" }); return; }
      if (x.toLowerCase().indexOf(ql) >= 0 || searchTermInPy(pyBuild(x), ql)) push({ text: x, kind: "历史", icon: "↺", mode: "submit" });
    });
    // 条目名（名称/编号/品牌/系统/拼音全拼/首字母，支持组合语法）
    if (raw) {
      searchEnsureIndex();
      var qp = searchParse(raw);
      if (qp.terms.length || qp.conds.length) {
        ITEMS.forEach(function (it) {
          if (out.length >= 7) return;
          if (seen[it.name]) return;
          if (!qp.terms.length && !qp.conds.length) return;
          if (searchItemMatch(it, qp)) push({ text: it.name, kind: (it.kind === "pkg" ? "铃声包" : "子包") + (it.brand ? " · " + it.brand : ""), icon: "⌕", mode: "submit" });
        });
      }
    }
    return out.slice(0, 7);
  }
  function searchSuggestSetActive(i) {
    var box = $("search-suggestions"), input = $("q"), rows = SEARCH_SUGGEST.rows;
    if (!box || !input || !rows.length) return;
    SEARCH_SUGGEST.active = ((i % rows.length) + rows.length) % rows.length;
    Array.prototype.forEach.call(box.querySelectorAll(".search-suggestion"), function (b, k) {
      var on = k === SEARCH_SUGGEST.active;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
      if (on) input.setAttribute("aria-activedescendant", b.id);
    });
    var cur = box.querySelector(".search-suggestion.on");
    if (cur && cur.scrollIntoView) { try { cur.scrollIntoView({ block: "nearest" }); } catch (e) {} }
  }
  function searchSuggestClearActive() {
    var box = $("search-suggestions"), input = $("q");
    SEARCH_SUGGEST.active = -1;
    if (box) Array.prototype.forEach.call(box.querySelectorAll(".search-suggestion"), function (b) { b.classList.remove("on"); b.setAttribute("aria-selected", "false"); });
    if (input) input.removeAttribute("aria-activedescendant");
  }
  var SEARCH_Q_TIMER = 0, SEARCH_Q_COMPOSING = false;
  function cancelSearchQTimer() {
    if (SEARCH_Q_TIMER) { clearTimeout(SEARCH_Q_TIMER); SEARCH_Q_TIMER = 0; }
    SEARCH_Q_COMPOSING = false;
  }
  function applySearchQuery(value) {
    S.q = String(value || ""); S.page = 1;
    var ex = exitPanelView(); render(); if (ex) window.scrollTo({ top: 0, behavior: "smooth" });
    renderSearchSuggestions();
  }
  function scheduleSearchQ(value, delay) {
    if (SEARCH_Q_TIMER) clearTimeout(SEARCH_Q_TIMER);
    SEARCH_Q_TIMER = setTimeout(function () { SEARCH_Q_TIMER = 0; applySearchQuery(value); }, delay === undefined ? 80 : delay);
  }
  function searchSubmit() {
    cancelSearchQTimer();
    S.q = $("q").value.trim(); saveSearchHistory(S.q); S.page = 1;
    var ex = exitPanelView(); render(); if (ex) window.scrollTo({ top: 0, behavior: "smooth" });
    closeSearchSuggestions();
  }
  function searchSuggestChoose(row) {
    if (!row) return;
    var input = $("q"); if (!input) return;
    input.value = row.text;
    cancelSearchQTimer();
    if (row.mode === "append") {
      // 补全 "品牌:" 后继续选值：不立即提交
      S.q = row.text; S.page = 1; var ex = exitPanelView(); render(); if (ex) window.scrollTo({ top: 0, behavior: "smooth" });
      searchSuggestClearActive(); renderSearchSuggestions();
      return;
    }
    searchSubmit();
  }
  function searchSuggestMove(delta) {
    var rows = SEARCH_SUGGEST.rows;
    if (!rows.length) return false;
    var next = SEARCH_SUGGEST.active < 0 ? (delta > 0 ? 0 : rows.length - 1) : SEARCH_SUGGEST.active + delta;
    if (next < 0) next = rows.length - 1;
    if (next >= rows.length) next = 0;
    searchSuggestSetActive(next);
    return true;
  }
  function searchResultHintHtml() {
    // 搜索为组合语法或命中拼音时，在结果提示条追加一行说明（不影响原有计数文案）
    var raw = String(S.q || "").trim(); if (!raw) return "";
    var qp = searchParse(raw.toLowerCase());
    if (!qp.conds.length && !qp.terms.length) return "";
    var bits = qp.conds.map(function (c) { return '<span class="search-hit-chip">' + esc(c) + "</span>"; }).join("");
    var termBits = qp.terms.map(function (t) { return '<span class="search-hit-chip">关键词 ' + esc(t) + "</span>"; }).join("");
    var pyNote = "";
    if (qp.terms.length) {
      // 关键词是纯拉丁字母且不含数字时，可能走了拼音/首字母匹配 → 提示一句
      var allLatin = qp.terms.every(function (t) { return /^[a-z]+$/.test(t); });
      if (allLatin) {
        var anyHit = false;
        for (var i = 0; i < ITEMS.length; i++) { if (ITEMS[i]._py && searchItemMatch(ITEMS[i], qp)) { anyHit = true; break; } }
        if (anyHit && qp.terms.some(function (t) { return ITEMS.some((it) => it._py && (it._pyc || "").indexOf(t) >= 0); })) pyNote = '<span class="search-py-note" title="已同时匹配拼音全拼与首字母（如 sanxing→三星、sx→三星）">含拼音/首字母匹配</span>';
      }
    }
    return '　·　<span class="search-syntax-clear">' + (bits || termBits ? "搜索条件：" : "") + bits + termBits + pyNote + "</span>";
  }
  function renderSearchSuggestions() {
    var input = $("q"), box = $("search-suggestions"); if (!input || !box) return;
    if (S.fileSearch) { box.hidden = true; input.setAttribute("aria-expanded", "false"); SEARCH_SUGGEST.rows = []; SEARCH_SUGGEST.active = -1; return; }
    var q = input.value, rows = searchSuggestions(q);
    SEARCH_SUGGEST.q = q; SEARCH_SUGGEST.rows = rows; SEARCH_SUGGEST.active = -1;
    input.removeAttribute("aria-activedescendant");
    if (!rows.length) { box.hidden = true; input.setAttribute("aria-expanded", "false"); return; }
    var head = (!q && rows.length && rows[0].kind === "历史") ? "<div class=\"search-history-head\"><span>搜索历史</span><button type=\"button\" class=\"search-history-clear\" data-clear-search-history=\"1\">清除历史</button></div>" : "";
    box.innerHTML = head + rows.map(function (r, i) {
      return '<button type="button" class="search-suggestion" role="option" id="search-suggestion-' + i + '" aria-selected="false" data-suggestion="' + esc(r.text) + '" data-suggestion-mode="' + esc(r.mode || "submit") + '" data-suggestion-index="' + i + '"><span class="search-suggestion-mark">' + r.icon + '</span><span>' + esc(r.text) + '</span><span class="search-suggestion-kind">' + esc(r.kind) + '</span></button>';
    }).join("");
    box.hidden = false; input.setAttribute("aria-expanded", "true");
  }
  function closeSearchSuggestions() { var box = $("search-suggestions"), input = $("q"); if (box) box.hidden = true; if (input) { input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); } SEARCH_SUGGEST.rows = []; SEARCH_SUGGEST.active = -1; SEARCH_SUGGEST.q = ""; }
  function initEvents() {
    window.addEventListener("resize", debounce(function () {
      var active = S.favoriteOnly ? "favorites" : (S.playlistOnly ? "playlist" : (S.analysis || "all"));
      if (active !== NAV_ACTIVE_ACTION) syncArchiveNavigation(active, { instant: true });
    }, 60));
    bindArchiveNavigation(document.querySelector(".archive-nav"));
    bindArchiveNavigation(document.querySelector(".mobile-bottom-nav"));
    Array.prototype.forEach.call(document.querySelectorAll(".nav-icon, .mobile-nav-icon"), function (el) { el.setAttribute("aria-hidden", "true"); });
    syncArchiveNavigation(S.favoriteOnly ? "favorites" : (S.playlistOnly ? "playlist" : (S.analysis || "all")));
    var searchInput = $("q");
    searchInput.addEventListener("input", function (e) {
      if (SEARCH_Q_COMPOSING || e.isComposing) return;   // 中文输入法合成期间不提前搜索
      scheduleSearchQ(e.target.value, 80);
    });
    searchInput.addEventListener("compositionstart", function () {
      SEARCH_Q_COMPOSING = true;
      if (SEARCH_Q_TIMER) { clearTimeout(SEARCH_Q_TIMER); SEARCH_Q_TIMER = 0; }
    });
    searchInput.addEventListener("compositionend", function (e) {
      SEARCH_Q_COMPOSING = false;
      scheduleSearchQ(e.target.value, 80);
    });
    $("q").addEventListener("focus", renderSearchSuggestions);
    var qFileModeBtn = $("q-file-mode");
    if (qFileModeBtn) qFileModeBtn.addEventListener("click", function () { toggleFileSearch(); });
    syncFileSearchUi();
    $("search-suggestions").addEventListener("click", function(e){
      var clear=e.target.closest("[data-clear-search-history]"); if(clear){try{localStorage.removeItem("catalogSearchHistory");}catch(err){} renderSearchSuggestions(); return;}
      var b=e.target.closest("[data-suggestion]"); if(!b)return;
      var idx = parseInt(b.getAttribute("data-suggestion-index"), 10);
      var row = SEARCH_SUGGEST.rows[idx] || { text: b.getAttribute("data-suggestion"), mode: b.getAttribute("data-suggestion-mode") || "submit" };
      searchSuggestChoose(row);
    });
    // 搜索建议鼠标悬停同步高亮
    $("search-suggestions").addEventListener("mousemove", function(e){
      var b=e.target.closest(".search-suggestion"); if(!b)return;
      var idx=parseInt(b.getAttribute("data-suggestion-index"),10); if(isFinite(idx) && idx!==SEARCH_SUGGEST.active) searchSuggestSetActive(idx);
    });
    document.addEventListener("click", function(e){if(!e.target.closest(".search-wrap"))closeSearchSuggestions();});
    $("file-view").addEventListener("click", function(){ S.favoriteOnly=false; S.playlistOnly=false; S.detailReturn=""; S.analysis = S.analysis === "files" ? "" : "files"; if (S.analysis === "files" && !S.filePkg) S.pendingFilePkg = firstVisiblePkg() || ""; render(); });
    $("overlap-view").addEventListener("click", function(){ if (isReadonlyView()) { notify("只读访问不提供重复 / 重叠分析", "info", 2200); return; } S.favoriteOnly=false; S.playlistOnly=false; S.analysis = S.analysis === "overlap" ? "" : "overlap"; render(); });
    var backupViewBtn = $("backup-view"); if (backupViewBtn) backupViewBtn.addEventListener("click", function(){ if (isReadonlyView()) { notify("只读访问不提供备份与恢复", "info", 2200); return; } S.favoriteOnly=false; S.playlistOnly=false; S.detailReturn=""; S.analysis = S.analysis === "backup" ? "" : "backup"; if (S.analysis !== "backup") BK_PENDING = null; syncArchiveNavigation(S.analysis || "all"); render(); });
    $("favorites-view").addEventListener("click", function(){ S.analysis=""; S.playlistOnly=false; S.favoriteOnly=!S.favoriteOnly; render(); });
    $("favorites-export-json").addEventListener("click", exportFavoritesJson);
    $("favorites-export-csv").addEventListener("click", exportFavoritesCsv);
    $("favorites-import").addEventListener("click", function(){ $("favorites-import-file").click(); });
    $("favorites-import-file").addEventListener("change", function(e){ var file=e.target.files[0]; if(!file)return; var reader=new FileReader(); reader.onload=function(){ try{importFavoritesText(reader.result,file.name);}catch(err){alert('收藏导入失败：'+err.message);} e.target.value=''; }; reader.readAsText(file,'utf-8'); });
    $("playlist-view").addEventListener("click", function(){ S.analysis=""; S.favoriteOnly=false; S.playlistOnly=!S.playlistOnly; render(); });
    function openIntakeView() {
      if (isReadonlyView()) { notify("只读访问不提供本地入库工具", "info", 2200); return; }
      S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = "intake";
      intakeLoadHistory(); syncArchiveNavigation("intake"); render();
      var ipn = $("intake-panel"); if (ipn && ipn.scrollIntoView) { try { ipn.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {} }
    }
    var heroIntake = $("hero-intake"); if (heroIntake) heroIntake.addEventListener("click", openIntakeView);
    var intakeView = $("intake-view"); if (intakeView) intakeView.addEventListener("click", openIntakeView);
    var heroRandom = $("hero-random");
    if (heroRandom) heroRandom.addEventListener("click", function () {
      S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = "random";
      syncArchiveNavigation("random"); render(); randomPickAndPlay();
      var rpnl = $("random-panel"); if (rpnl && rpnl.scrollIntoView) { try { rpnl.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {} }
    });
    var randomPanel = $("random-panel");
    if (randomPanel) {
      randomPanel.addEventListener("click", function (e) {
        var m = e.target.closest("[data-random-mode]");
        if (m) { S.randomMode = m.getAttribute("data-random-mode") === "pkg" ? "pkg" : "file"; renderRandom(); return; }
        if (e.target.closest("#random-go") || e.target.closest("#random-next")) { randomPickAndPlay(); return; }
        if (e.target.closest("#random-play") || e.target.closest("#random-unblock")) { randomReplayCurrent(); return; }
        if (e.target.closest("#random-fav")) { randomToggleFav(); return; }
        var od = e.target.closest("[data-random-open]");
        if (od) { openDrawer(od.getAttribute("data-random-open")); return; }
        var rp2 = e.target.closest("[data-random-replay]");
        if (rp2) { var idx = parseInt(rp2.getAttribute("data-random-replay"), 10); var rec = S.randomRecent[idx]; if (rec) { S.randomMode = rec.mode === "pkg" ? "pkg" : "file"; randomUsePick(rec.f, rec.item); } return; }
      });
      randomPanel.addEventListener("change", function (e) {
        if (e.target && e.target.id === "random-playable-only") { S.randomPlayableOnly = !!e.target.checked; }
      });
    }
    bindBackupPanel();
    $("export-view").addEventListener("click", function(){ exportCurrent(); });
    $("export-md").addEventListener("click", function(){ exportMarkdown(); });
    var efhBtn = $("export-file-hits"); if (efhBtn) efhBtn.addEventListener("click", function(){ exportFileHits(); });
    $("save-filter").addEventListener("click", function(){ saveFilter(); });
    $("print-view").addEventListener("click", function(){ window.print(); });
    function setDisplayMode(mode){ S.displayMode=mode==="list"?"list":"cards"; var cards=$("cards"); if(cards)cards.classList.toggle("list-view",S.displayMode==="list"); $("card-view").classList.toggle("on",S.displayMode==="cards"); $("list-view").classList.toggle("on",S.displayMode==="list"); $("card-view").setAttribute("aria-pressed",S.displayMode==="cards"?"true":"false"); $("list-view").setAttribute("aria-pressed",S.displayMode==="list"?"true":"false"); try{localStorage.catalogDisplayMode=S.displayMode;}catch(e){} }
    $("card-view").addEventListener("click", function(){setDisplayMode("cards");});
    $("list-view").addEventListener("click", function(){setDisplayMode("list");});
    try{setDisplayMode(localStorage.catalogDisplayMode||"cards");}catch(e){setDisplayMode("cards");}
    $("theme-toggle").addEventListener("click", function(){ themeCycle(); });
    var submitSearch = function () { searchSubmit(); };
    $("q-submit").addEventListener("click", submitSearch);
    $("q").addEventListener("keydown", function (e) {
      var box = $("search-suggestions");
      var open = box && !box.hidden && SEARCH_SUGGEST.rows.length > 0;
      if (e.key === "ArrowDown" || e.key === "Down") {
        if (open) { e.preventDefault(); searchSuggestMove(1); }
        return;
      }
      if (e.key === "ArrowUp" || e.key === "Up") {
        if (open) { e.preventDefault(); searchSuggestMove(-1); }
        return;
      }
      if (e.key === "Escape") {
        if (open) { e.preventDefault(); e.stopPropagation(); closeSearchSuggestions(); }
        return;
      }
      if (e.key === "Tab" && open && SEARCH_SUGGEST.active >= 0) {
        // 有高亮建议时 Tab 取用当前建议（不离开输入框）
        e.preventDefault(); searchSuggestChoose(SEARCH_SUGGEST.rows[SEARCH_SUGGEST.active]); return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        if (open && SEARCH_SUGGEST.active >= 0) { searchSuggestChoose(SEARCH_SUGGEST.rows[SEARCH_SUGGEST.active]); return; }
        submitSearch();
      }
    });
    $("q-clear").addEventListener("click", function () {
      cancelSearchQTimer();
      $("q").value = ""; S.q = ""; S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); $("q").focus();
    });
    $("filter-chips").addEventListener("click", function(e){
      var b=e.target.closest("[data-remove-filter]"); if(b){removeFilter(b.getAttribute("data-remove-filter"), b.getAttribute("data-filter-value") || ""); return;}
      if(e.target.closest("[data-clear-filters]")) clearAllFilters();
    });
    var filterToggle=$("filter-toggle"), filterSidebar=$("filter-sidebar");
    if(filterToggle && filterSidebar){
      filterSidebar.classList.add("filter-collapsed");
      filterToggle.onclick=function(){var open=filterSidebar.classList.toggle("filter-drawer");filterSidebar.classList.toggle("filter-collapsed",!open);filterToggle.setAttribute("aria-expanded",open?"true":"false");filterToggle.textContent=open?"收起筛选":"筛选";};
    }
    document.addEventListener("keydown", function (e) {
      if (HELP_OPEN) return;
      if (e.defaultPrevented) return;
      if (e.key === "j" || e.key === "k") {
        if (["INPUT","SELECT","TEXTAREA"].indexOf(document.activeElement.tagName) >= 0) return;
        var cards = Array.prototype.slice.call(document.querySelectorAll("#cards .card")); if (!cards.length) return;
        e.preventDefault(); S.selectedIndex = Math.max(0, Math.min(cards.length-1, S.selectedIndex + (e.key === "j" ? 1 : -1))); cards[S.selectedIndex].focus(); cards[S.selectedIndex].scrollIntoView({block:"nearest"});
      }
      if (e.key === "Enter" && document.activeElement && document.activeElement.classList.contains("card")) { openDrawer(document.activeElement.getAttribute("data-id")); }
      if (e.key === "/" && document.activeElement !== $("q") && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault(); $("q").focus();
      }
      if (e.key === "Escape") { closeDrawer(); closeQueueDrawer(); }
    });

    var tabs = $("view-tabs");
    if (tabs) {
      tabs.addEventListener("click", function (e) {
        var b = e.target.closest("[data-view]");
        if (!b) return;
        S.view = b.getAttribute("data-view"); S.page = 1;
        var ex=exitPanelView(); initViewTabs(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
      });
    }

    /* ---------- 第 24 步：质量标记事件 ---------- */
    var qmFilterBox = $("filter-qm");
    if (qmFilterBox) qmFilterBox.addEventListener("click", function (e) {
      var b = e.target.closest("[data-qm-filter]"); if (!b) return;
      var mk = b.getAttribute("data-qm-filter");
      if (!qmValid(mk)) return;
      toggle(S.qmFilter, mk); S.page = 1;
      qmRenderFilterChips();
      if (S.analysis === "quality") renderQuality(); else { var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); }
    });
    var qualityPanel = $("quality-panel");
    if (qualityPanel) {
      qualityPanel.addEventListener("change", function (e) {
        if (!e.target || e.target.id !== "qm-import-file") return;
        var file = e.target.files && e.target.files[0]; if (!file) return;
        var reader = new FileReader();
        reader.onload = function () { try { importQualityText(reader.result, file.name); } catch (err) { notify("质量标记导入失败：" + (err && err.message ? err.message : err), "error", 3200); } e.target.value = ""; };
        reader.onerror = function () { notify("质量标记导入失败：无法读取文件", "error", 2800); e.target.value = ""; };
        reader.readAsText(file, "utf-8");
      });
      qualityPanel.addEventListener("click", function (e) {
        if (e.target.closest("#qm-export-json")) { qmExportJson(); return; }
        if (e.target.closest("#qm-export-csv")) { qmExportCsv(); return; }
        if (e.target.closest("#qm-import")) { var fimp = $("qm-import-file"); if (fimp) { fimp.value = ""; fimp.click(); } return; }
        if (e.target.closest("#qm-clear-all")) {
          var totalNow = Object.keys(QM).length;
          if (!totalNow) return;
          if (!window.confirm("确定清除全部 " + totalNow + " 条质量标记吗？此操作只影响本机浏览器里的标记，不影响原始数据；清除后不可恢复（建议先导出备份）。")) return;
          qmClearAll(); S.qmPanelTab = "";
          notify("已清除全部质量标记", "success", 1800);
          qmRenderFilterChips();
          if (S.analysis === "quality") renderQuality(); else render();
          return;
        }
        var sg = e.target.closest("[data-qm-suggest]");
        if (sg) { qmApplySuggest(sg.getAttribute("data-qm-suggest")); return; }
        var tb = e.target.closest("[data-qm-tab]");
        if (tb) { S.qmPanelTab = tb.getAttribute("data-qm-tab") || ""; renderQuality(); return; }
        var gt = e.target.closest("[data-qm-goto]");
        if (gt) { qmGotoFilter(gt.getAttribute("data-qm-goto")); return; }
        if (e.target.closest("[data-qm-goto-overlap]")) { qmGotoOverlap(); return; }
        var cl = e.target.closest("[data-qm-clear]");
        if (cl) { qmApply(cl.getAttribute("data-qm-clear"), "", { drawer: false }); return; }
        var op = e.target.closest("[data-qm-open]");
        if (op) { openDrawer(op.getAttribute("data-qm-open")); return; }
      });
      qualityPanel.addEventListener("change", function (e) {
        var sel = e.target.closest("select[data-qm-target]");
        if (!sel) return;
        qmApply(sel.getAttribute("data-qm-target"), sel.value, {});
      });
    }
    bindChartsPanel();
    /* ---------- 第 25 步：新包入库向导事件 ---------- */
    var intakePanel = $("intake-panel");
    if (intakePanel) {
      intakePanel.addEventListener("click", function (e) {
        var t = e.target;
        if (t.closest("#intake-pick") || t.closest("[data-intake-pick]") || (t.closest("#intake-drop") && !t.closest("button"))) { var fin = $("intake-file"); if (fin) fin.click(); return; }
        if (t.closest("#intake-clear")) { intakeClearAll(); return; }
        if (t.closest("#intake-write-dir")) { intakeWriteDir(); return; }
        if (t.closest("#intake-dl-json")) { intakeDlJson(); return; }
        if (t.closest("#intake-dl-csv")) { intakeDlCsv(); return; }
        if (t.closest("#intake-dl-md")) { intakeDlMd(); return; }
        if (t.closest("#intake-dl-ps1")) { intakeDlPs1(); return; }
        if (t.closest("#intake-copy-cmd")) { intakeCopyCmd(); return; }
        if (t.closest("#intake-history-clear")) { S.intakeHistory = []; intakeSaveHistory(); renderIntake(); notify("已清空入库记录（仅清本机记录，不影响文件）", "info", 2000); return; }
        var tg = t.closest("[data-intake-toggle]");
        if (tg) { var ti = intakeById(tg.getAttribute("data-intake-toggle")); if (ti) { ti.expanded = !ti.expanded; renderIntake(); } return; }
        var rm = t.closest("[data-intake-remove]");
        if (rm) { intakeRemove(rm.getAttribute("data-intake-remove")); return; }
        var sk = t.closest("[data-intake-skip]");
        if (sk) { var si = intakeById(sk.getAttribute("data-intake-skip")); if (si) { si.skip = !si.skip; intakeRecheckAll(); renderIntake(); } return; }
        var al = t.closest("[data-intake-alt]");
        if (al) { var ai = intakeById(al.getAttribute("data-intake-alt")); if (ai) { ai.pname = intakeAltName(ai); ai.pnameTouched = true; intakeRecheckAll(); renderIntake(); notify("已采用建议包名「" + ai.pname + "」，请确认后再生成清单", "success", 2200); intakeCheckItem(ai); } return; }
        var opn = t.closest("[data-intake-open]");
        if (opn) { e.preventDefault(); openDrawer(opn.getAttribute("data-intake-open")); return; }
        var cs = t.closest("[data-intake-copy-sha]");
        if (cs) { var ci = intakeById(cs.getAttribute("data-intake-copy-sha")); if (ci && ci.sha && ci.sha.length === 64) copyPlainText(ci.sha, "已复制 SHA-256"); return; }
      });
      intakePanel.addEventListener("change", function (e) {
        var t = e.target;
        if (!t) return;
        if (t.id === "intake-file") { var fl = Array.prototype.slice.call(t.files || []); t.value = ""; intakeAddFiles(fl); return; }
      });
      intakePanel.addEventListener("input", function (e) {
        var t = e.target; if (!t || !t.getAttribute) return;
        var bf = t.getAttribute("data-intake-brand");
        if (bf !== null && bf !== undefined) { var bi = intakeById(bf); if (bi) { bi.brand = t.value; bi.brandTouched = true; intakeRecheckAll(); intakeSyncAllRows(); } return; }
        var pf = t.getAttribute("data-intake-pname");
        if (pf !== null && pf !== undefined) { var pi = intakeById(pf); if (pi) { pi.pname = t.value; pi.pnameTouched = true; intakeRecheckAll(); intakeSyncAllRows(); } return; }
        var st = t.getAttribute("data-intake-setting");
        if (st === "staging") { S.intakeStaging = t.value; intakeTrySaveSettings(); S.intakeItems.forEach(intakeSyncRow); return; }
        if (st === "netdisk") { S.intakeNetdisk = t.value; intakeTrySaveSettings(); S.intakeItems.forEach(intakeSyncRow); return; }
      });
      intakePanel.addEventListener("focusout", function (e) {
        var t = e.target; if (!t || !t.getAttribute) return;
        var bf = t.getAttribute("data-intake-brand"), pf = t.getAttribute("data-intake-pname");
        if (bf !== null && bf !== undefined) { var bi = intakeById(bf); if (bi) { bi.brand = t.value; intakeRecheckAll(); intakeSyncAllRows(); } }
        else if (pf !== null && pf !== undefined) { var pi = intakeById(pf); if (pi) { pi.pname = t.value; intakeRecheckAll(); intakeSyncAllRows(); intakeCheckItem(pi); } }
      });
      intakePanel.addEventListener("dragover", function (e) { e.preventDefault(); if (e.dataTransfer) { try { e.dataTransfer.dropEffect = "copy"; } catch (err) {} } var dz = $("intake-drop"); if (dz) dz.classList.add("is-drag"); });
      intakePanel.addEventListener("dragleave", function (e) { if (!e.relatedTarget || !intakePanel.contains(e.relatedTarget)) { var dz = $("intake-drop"); if (dz) dz.classList.remove("is-drag"); } });
      intakePanel.addEventListener("drop", function (e) {
        e.preventDefault();
        var dz = $("intake-drop"); if (dz) dz.classList.remove("is-drag");
        var files = e.dataTransfer && e.dataTransfer.files ? e.dataTransfer.files : null;
        if (files && files.length) intakeAddFiles(files);
      });
      intakePanel.addEventListener("keydown", function (e) {
        var t = e.target;
        if (t && t.id === "intake-drop" && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); var fin = $("intake-file"); if (fin) fin.click(); }
      });
    }
    // 拖到页面其他位置时不让浏览器直接打开 zip（避免误把文件当作页面导航）
    window.addEventListener("dragover", function (e) { if (e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], "Files") >= 0) e.preventDefault(); });
    window.addEventListener("drop", function (e) {
      if (!(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length)) return;
      if (e.target && e.target.closest && e.target.closest("#intake-panel")) return;
      e.preventDefault();
      // 只读访问（局域网 / 手机 / 离线 file://）不提供本机入库向导，拖入文件也不得绕过导航守卫。
      if (isReadonlyView()) { notify("只读访问不提供本地入库工具", "info", 2200); return; }
      if (S.analysis !== "intake") { S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = ""; S.analysis = "intake"; syncArchiveNavigation("intake"); render(); }
      intakeAddFiles(e.dataTransfer.files);
    });

    $("cards").addEventListener("change", function (e) {
      var sel = e.target.closest("select[data-qm-target]");
      if (!sel) return;
      qmApply(sel.getAttribute("data-qm-target"), sel.value, {});
    });
    var qmDrawerEl = $("drawer");
    if (qmDrawerEl) {
      qmDrawerEl.addEventListener("click", function (e) {
        var qb = e.target.closest("[data-qm-set]");
        if (qb) {
          e.preventDefault(); e.stopPropagation();
          var t = qb.getAttribute("data-qm-set"), mk = qb.getAttribute("data-qm-mark") || "";
          qmApply(t, mk, { drawer: true });
          return;
        }
      });
      qmDrawerEl.addEventListener("change", function (e) {
        var sel = e.target.closest("select[data-qm-target]");
        if (!sel) return;
        qmApply(sel.getAttribute("data-qm-target"), sel.value, { drawer: true });
      });
    }
    var fileQmSel = $("file-qm");
    if (fileQmSel) fileQmSel.addEventListener("change", function () { S.fileQm = fileQmSel.value; S.filePage = 1; renderAnalysis(); });
    var filePanelEl = $("file-panel");
    if (filePanelEl) filePanelEl.addEventListener("change", function (e) {
      var sel = e.target.closest("select[data-qm-target]");
      if (!sel) return;
      qmApply(sel.getAttribute("data-qm-target"), sel.value, {});
    });

    $("y-from").addEventListener("input", debounce(function (e) {
      var v = parseInt(e.target.value, 10);
      S.yFrom = isNaN(v) ? null : v; S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
    }, 150));
    $("y-to").addEventListener("input", debounce(function (e) {
      var v = parseInt(e.target.value, 10);
      S.yTo = isNaN(v) ? null : v; S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"});
    }, 150));

    $("brand-apply").addEventListener("click", function(){
      var wasPanel = !!(S.analysis || S.favoriteOnly || S.playlistOnly);
      // 在统计看板/文件浏览/收藏等视图里确定品牌时，先退回列表，否则 render() 会停在当前面板不刷新
      S.analysis = ""; S.favoriteOnly = false; S.playlistOnly = false; S.detailReturn = "";
      S.brand = S.pendingBrand; S.page = 1; S.alpha = "";
      initFilters(); syncArchiveNavigation("all"); render();
      if (wasPanel) window.scrollTo({ top: 0, behavior: "smooth" });
      var info = $("result-info"); if (info) { info.classList.add("flash-feedback"); setTimeout(function(){ info.classList.remove("flash-feedback"); }, 900); }
    });
    $("reset").addEventListener("click", function () {
      cancelSearchQTimer();
      S.q = ""; S.view = "all"; S.src.clear(); S.conf.clear(); S.gran.clear(); S.family = ""; S.kind = ""; S.brand = ""; S.pendingBrand = ""; S.selectedId = ""; S.alpha = "";
      S.yFrom = null; S.yTo = null; S.dupOnly = false; S.qmFilter.clear(); S.page = 1;
      $("q").value = ""; $("y-from").value = ""; $("y-to").value = "";
      $("filter-family").value = "";
      qmRenderFilterChips();
      initViewTabs(); initFilters(); render();
    });

    $("sort").addEventListener("change", function (e) { S.sort = e.target.value; S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); });
    $("page-size").addEventListener("change", function (e) { S.pageSize = validPageSize(e.target.value); S.page = 1; var ex=exitPanelView(); render(); if (ex) window.scrollTo({top:0,behavior:"smooth"}); });

    $("cards").addEventListener("click", function (e) {
      var card = e.target.closest(".card");
      if (card && !e.target.closest("button") && !e.target.closest("select")) { S.selectedId = card.getAttribute("data-id"); render(); var selected = $("cards").querySelector('[data-id="' + CSS.escape(S.selectedId) + '"]'); if (selected) selected.scrollIntoView({block:"nearest"}); }
      if (e.target.closest("select")) return;
      var play = e.target.closest("[data-play-package]");
      if (play) { e.preventDefault(); e.stopPropagation(); playPackage(play.getAttribute("data-play-package")); return; }
      var fileHit = e.target.closest("[data-file-hit]");
      if (fileHit) { e.preventDefault(); e.stopPropagation(); openFileHits(fileHit.getAttribute("data-file-hit"), undefined, fileHit.getAttribute("data-file-row")); return; }
      var qmCard = e.target.closest(".card");
      if (qmCard) openDrawer(qmCard.getAttribute("data-id"));
    });
    $("cards").addEventListener("focusin", function(e){ var card=e.target.closest(".card"); if(card){ S.selectedIndex=Array.prototype.indexOf.call($("cards").querySelectorAll(".card"),card); } });
    $("breadcrumbs").addEventListener("click", function(e){ if(e.target.closest("[data-crumb]")){S.view="all";S.brand="";S.alpha="";S.page=1;initFilters();render();} });
    $("queue-mask").addEventListener("click", closeQueueDrawer); $("queue-drawer-close").addEventListener("click", closeQueueDrawer); $("queue-drawer").addEventListener("click", function(e){var p=e.target.closest("[data-drawer-queue-play]");if(p){S.playlistIndex=parseInt(p.getAttribute("data-drawer-queue-play"),10)-1;playNext();closeQueueDrawer();return;}var r=e.target.closest("[data-drawer-queue-remove]");if(r){queueRemoveAt(parseInt(r.getAttribute("data-drawer-queue-remove"),10));renderQueueDrawer();notify("已移除队列项","success",1400);return;}if(e.target.closest("#drawer-queue-clear")){S.playlist=[];S.playlistIndex=-1;queueSave();renderQueueDrawer();notify("已清空播放队列","success",1600);return;}if(e.target.closest("[data-queue-browse]")){closeQueueDrawer();S.favoriteOnly=false;S.playlistOnly=false;S.detailReturn="";S.analysis="files";if(!S.filePkg)S.pendingFilePkg=firstVisiblePkg()||"";syncArchiveNavigation("files");render();window.scrollTo({top:0,behavior:"smooth"});}});
    $("cards").addEventListener("keydown", function (e) {
      // 仅当卡片本身获得焦点时响应 Enter / 空格；卡片内的按钮、下拉框使用原生键盘激活。
      var target = e.target;
      if (!target || !target.classList || !target.classList.contains("card")) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openDrawer(target.getAttribute("data-id"));
      }
    });
    var dm = $("drawer-mask"), dc = $("drawer-close");
    if (dm) dm.addEventListener("click", closeDrawer);
    if (dc) dc.addEventListener("click", closeDrawer);

    // 抽屉内：点击父包链接 / 子包条目跳转
    var drawer = $("drawer");
    $("file-panel").addEventListener("click", function(e){var ft=e.target.closest("[data-fav-toggle]");if(ft){try{var ff=JSON.parse(ft.getAttribute("data-fav-toggle"));var added=toggleFavorite(ff);ft.classList.toggle("on",added);ft.setAttribute("aria-pressed",added?"true":"false");ft.textContent=added?"★ 已收藏":"☆ 收藏";notify(added?"已收藏铃声":"已取消收藏","success",1500);}catch(err){notify("收藏操作失败","error",2400);}return;} var qa=e.target.closest("[data-queue-add]");if(qa){try{S.playlist=queueClean(S.playlist.concat([JSON.parse(qa.getAttribute("data-queue-add"))]));queueSave();notify("已加入播放队列", "success", 1800);}catch(err){notify("加入队列失败", "error", 2600);} return;} var b=e.target.closest("[data-play]");if(b){var f={p:b.getAttribute("data-play"),d:b.getAttribute("data-dir"),n:b.getAttribute("data-name"),e:(b.getAttribute("data-name").split('.').pop()||'').toLowerCase()};playFile(f);return;} var fp=e.target.closest("[data-fav-play]");if(fp){var fk=fp.getAttribute("data-fav-play"),f=getFavorites().find(function(x){return x.key===fk;})||recentPlayed().find(function(x){return x.key===fk;});if(f)playFile(f);return;} var fr=e.target.closest("[data-fav-remove]");if(fr){removeFavorite(fr.getAttribute("data-fav-remove"));return;} var qp=e.target.closest("[data-queue-play]");if(qp){S.playlistIndex=parseInt(qp.getAttribute("data-queue-play"),10)-1;playNext();return;} var qr=e.target.closest("[data-queue-remove]");if(qr){queueRemoveAt(parseInt(qr.getAttribute("data-queue-remove"),10));renderPlaylist();}});
    $("overlap-panel").addEventListener("click", function(e){
      var a=e.target.closest("[data-open]");
      if(a){ e.preventDefault(); openDrawer(a.getAttribute("data-open")); return; }
      var b=e.target.closest("[data-diff-a]");
      if(b){ renderOverlapDiff(b.getAttribute("data-diff-a"),b.getAttribute("data-diff-b")); return; }
      var gp=e.target.closest("[data-dup-group]");
      if(gp){ var g=dupGroupById(gp.getAttribute("data-dup-group")); if(g) qmMarkDupPkgs(dupNonPrimaryMembers(g)); return; }
      var me=e.target.closest("[data-merge-export]");
      if(me){ mergePlanExport(me.getAttribute("data-merge-export")); return; }
      var mx=e.target.closest("[data-mig-export]");
      if(mx){ dupMigExport(mx.getAttribute("data-mig-export")); return; }
      var mc=e.target.closest("[data-mig-copy]");
      if(mc){ var dm0=dupMigrationPlan(); if(dm0) copyPlainText(dupMigCommands(dm0), "已复制迁移命令"); return; }
      var pp=e.target.closest("[data-dup-pkg]");
      if(pp){ qmMarkDupPkgs([pp.getAttribute("data-dup-pkg")]); return; }
    });
    if (drawer) {
      drawer.addEventListener("click", function (e) {
        var pp = e.target.closest("[data-play-package]");
        if (pp) { e.preventDefault(); e.stopPropagation(); playPackage(pp.getAttribute("data-play-package")); return; }
        var fb = e.target.closest("[data-files]");
        if (fb) { var fileTargetId = fb.getAttribute("data-files"); var drawerId = drawer.getAttribute("data-id") || fileTargetId;
          if (S.fileSearch && String(S.q || "").trim()) { fileHitTarget(fileTargetId); S.detailReturn = drawerId; }
          else { if (S.analysis !== "files") S.filePrev = { filePkg: S.filePkg, fileQ: S.fileQ, fileScope: S.fileScope, filePage: S.filePage, fileExt: S.fileExt, fileQm: S.fileQm, fileMin: S.fileMin, fileMax: S.fileMax };
            S.analysis = "files"; S.filePkg = fileTargetId; S.detailReturn = drawerId; S.fileQ = ""; S.fileScope = "path"; S.fileExt = ""; S.fileQm = ""; S.fileMin = null; S.fileMax = null; S.filePage = 1; S.fileFocusRow = null; S.fileHighlightObj = null; var fpd = $("file-panel"); if (fpd && fpd.removeAttribute) fpd.removeAttribute("data-file-pkg"); }
          render(); closeDrawer(); return; }
        var gj = e.target.closest("[data-goto-overlap]");
        if (gj) { e.preventDefault(); closeDrawer(); qmGotoOverlap(); return; }
        var a = e.target.closest("[data-open]");
        if (!a) return;
        e.preventDefault();
        openDrawer(a.getAttribute("data-open"));
      });
    }
  }

  function exportMarkdown(){
    var rows = S.analysis === "files" ? getFilteredFiles() : (S.analysis === "overlap" ? OVERLAPS : filtered());
    var md = "# 系统铃声合集导出\n\n生成时间：" + new Date().toLocaleString("zh-CN") + "\n\n";
    if (S.analysis === "files") md += "| 包 | 子包 | 目录 | 文件名 | 格式 | 字节 |\n|---|---|---|---|---|---|\n" + rows.map(function(r){return "|"+[r.p,r.sp||"",r.d,r.n,r.e||"",r.s].join("|")+"|";}).join("\n");
    else if (S.analysis === "overlap") md += "| 包 A | 包 B | 共享 | Jaccard | 类型 |\n|---|---|---:|---:|---|\n" + rows.map(function(r){return "|"+[r.an||r.a,r.bn||r.b,r.shared,(r.jaccard*100).toFixed(1)+"%",r.kind].join("|")+"|";}).join("\n");
    else md += "| 编号 | 名称 | 品牌 | 年份 | 来源 | 置信度 | 音频 |\n|---|---|---|---|---|---|---:|\n" + rows.map(function(r){return "|"+[r.id,r.name,r.brand,yearText(r),r.src||"",r.c||"",r.audio].join("|")+"|";}).join("\n");
    var a=document.createElement("a"); a.href=URL.createObjectURL(new Blob([md],{type:"text/markdown;charset=utf-8"})); a.download="catalog_export.md"; a.click();
  }
  function saveFilter(){
    flushHash();
    var name=window.prompt("给当前筛选起个名字：", "我的筛选"); if(!name)return;
    var saved; try{saved=JSON.parse(localStorage.catalogFilters||"[]");}catch(e){saved=[];}
    saved.push({name:name,hash:location.hash,at:new Date().toISOString()}); localStorage.catalogFilters=JSON.stringify(saved); alert("已保存筛选："+name);
  }
  function exportCurrent(){
    var rows = S.analysis === "files" ? getFilteredFiles() : (S.analysis === "overlap" ? OVERLAPS : filtered());
    var headers = S.analysis === "files" ? ["package","subpackage","directory","name","extension","bytes"] : (S.analysis === "overlap" ? ["package_a","package_b","shared","unique","jaccard","containment","kind"] : ["id","name","brand","year","source","confidence","audio"]);
    var vals = rows.map(function(r){ if(S.analysis === "files") return [r.p,r.sp||"",r.d,r.n,r.e,r.s]; if(S.analysis === "overlap") return [r.a,r.b,r.shared,r.unique,r.jaccard,r.containment,r.kind]; return [r.id,r.name,r.brand,yearText(r),r.src||"",r.c||"",r.audio]; });
    var csv = csvRows([headers].concat(vals));
    var blob = new Blob(["\ufeff"+csv],{type:"text/csv;charset=utf-8"}), a=document.createElement("a"); a.href=URL.createObjectURL(blob); a.download=(S.analysis||"catalog")+"_export.csv"; a.click(); setTimeout(function(){URL.revokeObjectURL(a.href);},500);
  }

  /* ---------- URL hash 状态（可收藏/分享筛选条件） ---------- */
  function validPageSize(value) {
    return ["24", "48", "96", "200"].indexOf(String(value)) >= 0 ? Number(value) : 48;
  }
  function readHash() {
    var h = (location.hash || "").replace(/^#/, "");
    if (!h) return;
    var ps = new URLSearchParams(h.startsWith("?") ? h.slice(1) : h);
    function g(k) { return ps.get(k); }
    if (g("q")) { S.q = g("q"); $("q").value = S.q; }
    if (g("view")) S.view = g("view");
    if (g("brand")) S.brand = S.pendingBrand = g("brand");
    if (g("kind")) S.kind = g("kind");
    if (g("alpha")) S.alpha = g("alpha");
    (g("qm") || "").split(",").forEach(function (v) {
      if (v === "none" || QM_ORDER.indexOf(v) >= 0) S.qmFilter.add(v);
    });
    if (g("fam")) S.family = g("fam");
    if (g("sort")) { S.sort = g("sort"); $("sort").value = S.sort; }
    if (g("page")) { var n = parseInt(g("page"), 10); if (!isNaN(n) && n > 0) S.page = n; }
    S.pageSize = validPageSize(g("size"));
    $("page-size").value = String(S.pageSize);
    if (g("yf")) { S.yFrom = parseInt(g("yf"), 10); $("y-from").value = S.yFrom; }
    if (g("yt")) { S.yTo = parseInt(g("yt"), 10); $("y-to").value = S.yTo; }
    (g("src") || "").split(",").filter(Boolean).forEach(function (x) { S.src.add(x); });
    (g("conf") || "").split(",").filter(Boolean).forEach(function (x) { S.conf.add(x); });
    (g("gran") || "").split(",").filter(Boolean).forEach(function (x) { S.gran.add(x); });
    if (g("dup") === "1") S.dupOnly = true;
    if (g("fs") === "1") S.fileSearch = true;
    if (g("detail")) S.openId = g("detail");
  }
  function writeHash() {
    var ps = new URLSearchParams();
    if (S.q) ps.set("q", S.q);
    if (S.view !== "all") ps.set("view", S.view);
    if (S.brand) ps.set("brand", S.brand);
    if (S.family) ps.set("fam", S.family);
    if (S.kind) ps.set("kind", S.kind);
    if (S.alpha) ps.set("alpha", S.alpha);
    if (S.qmFilter.size) ps.set("qm", Array.from(S.qmFilter).join(","));
    if (S.sort !== "name-asc") ps.set("sort", S.sort);
    if (S.page > 1) ps.set("page", String(S.page));
    if (S.pageSize !== 48) ps.set("size", String(S.pageSize));
    if (S.yFrom !== null) ps.set("yf", String(S.yFrom));
    if (S.yTo !== null) ps.set("yt", String(S.yTo));
    if (S.src.size) ps.set("src", Array.from(S.src).join(","));
    if (S.conf.size) ps.set("conf", Array.from(S.conf).join(","));
    if (S.gran.size) ps.set("gran", Array.from(S.gran).join(","));
    if (S.dupOnly) ps.set("dup", "1");
    if (S.fileSearch) ps.set("fs", "1");
    var dr = $("drawer");
    var sid = dr && dr.classList.contains("open") ? dr.getAttribute("data-id") : "";
    if (sid) ps.set("detail", sid);
    var str = ps.toString();
    var hash = str ? "#" + str : "";
    // 第 8 项（性能）：replaceState 延后到当前任务结束、并合并同一轮里的多次调用。
    // render() 每次都会走到这里；若在点击回调里同步写 URL，浏览器要在“卡片已换成新 DOM、但还没排版”的时刻
    // 同步结算一次文档状态（实测 Chromium 下与 content-visibility:auto 的卡片相遇时，手机 4× 节流一次翻页
    // 多出 200–350ms、桌面多出 20–35ms）；延后写入只需 2–6ms，URL 可收藏/分享的语义不变（保存筛选与启动时读取除外，
    // 见 flushHash / saveFilter）。目标 hash 与当前一致时不写。
    if (((location.hash || "") === hash) && HASH_PENDING === null) return;
    HASH_PENDING = hash;
    if (!HASH_TIMER) HASH_TIMER = window.setTimeout(flushHash, 0);
  }
  var HASH_PENDING = null, HASH_TIMER = 0;
  function flushHash() {
    if (HASH_TIMER) { clearTimeout(HASH_TIMER); HASH_TIMER = 0; }
    var h = HASH_PENDING; HASH_PENDING = null;
    if (h === null || (location.hash || "") === h) return;
    try { history.replaceState(null, "", location.pathname + location.search + h); } catch (e) { /* file:// 下个别环境不支持 */ }
  }

  /* ---------- 第 31 项：GitHub Releases 自动更新检查（页面顶部提示条；离线/失败静默） ---------- */
  var APP_UPDATE_INFO = null;
  function showAppUpdate(info) {
    if (!info || !info.ok || !info.has_update || !info.url) return;
    var seen = "";
    try { seen = localStorage.getItem("catalogUpdateDismissed") || ""; } catch (e) {}
    if (seen && seen === String(info.latest)) return;
    var box = $("app-update"), text = $("app-update-text"), link = $("app-update-link");
    if (!box || !text || !link) return;
    text.textContent = "发现新版本 v" + info.latest + "（当前 v" + info.current + "）" + (info.name ? "：" + info.name : "");
    link.href = info.url;
    box.hidden = false;
  }
  function hideAppUpdate() { var box = $("app-update"); if (box) box.hidden = true; }
  function checkAppUpdate(force) {
    if (SERVICE_OFFLINE) return;
    if (!LOCAL_ADMIN) return;
    fetch(LOCAL_SERVICE_ORIGIN + "/__update" + (force ? "?force=1" : ""), { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (info) { APP_UPDATE_INFO = info; showAppUpdate(info); })
      .catch(function () {});
  }
  function initAppUpdate() {
    var close = $("app-update-close");
    if (close) close.addEventListener("click", function () {
      var latest = APP_UPDATE_INFO && APP_UPDATE_INFO.latest ? String(APP_UPDATE_INFO.latest) : "";
      try { if (latest) localStorage.setItem("catalogUpdateDismissed", latest); } catch (e) {}
      hideAppUpdate();
    });
    // 等首次本地服务探测有结果后再查（离线 / file:// 静态打开且服务未启动时保持静默）
    window.setTimeout(function () { if (SERVICE_PROBED && !SERVICE_OFFLINE) checkAppUpdate(false); }, 1800);
    window.setInterval(function () { if (SERVICE_PROBED && !SERVICE_OFFLINE) checkAppUpdate(false); }, 1800000);
  }
  /* ---------- 启动 ---------- */
  // 第 17 项（清单）：#svc=1 直接打开本地服务面板（托盘菜单「显示手机访问二维码」用）。
  // 必须在 readHash()/render() 之前记录：render() 里的 writeHash() 会把 hash 重写掉。
  var BOOT_OPEN_SERVICE = false;
  try { BOOT_OPEN_SERVICE = new URLSearchParams((location.hash || "").replace(/^#/, "")).get("svc") === "1"; } catch (e) {}
  window.addEventListener("hashchange", function () {
    try { if (new URLSearchParams((location.hash || "").replace(/^#/, "")).get("svc") === "1") openServicePanel(); } catch (e) {}
  });
  function boot() {
    applyReadonlyView();
    readHash();
    qmLoad();
    initTheme();
    intakeLoadHistory();
    intakeLoadSettings();
    queueLoad();
    initHeader();
    initStats();
    initFilters();
    initEvents();
    initPwaUpdate();
    initOfflineState();
    initAppUpdate();
    initLiquidGlass();
    render();
    if (S.openId) { openDrawer(S.openId); S.openId = null; }
    if (BOOT_OPEN_SERVICE) window.setTimeout(function () { openServicePanel(); }, 0);
  }
  // Node 测试入口：仅当宿主提供 CommonJS module 对象时导出内部函数并跳过页面启动；浏览器页面不暴露任何全局 API。
  if (typeof module === "object" && module && module.exports) {
    playFile = capturePlay;
    notify = captureNotice;
    module.exports = {
      S, FILE_BY_PKG, filtered, readHash, writeHash, flushHash,
      filesFor, retryFailedParts, setFilePart(pid, rows) { window.CATALOG_FILES = {[pid]: rows}; },
      getFilteredFiles, renderAnalysis, ensurePlayerControls, playPackage, exportCurrent, exportMarkdown, servicePost, audioUrl,
      csvCell, mergePlanCsv, intakeManifestCsv, exportFavoritesCsv, qmExportCsv,
      setQualityMark(key) { QM[key] = {mark: "keep"}; },
      fileHitTarget, openFileHits, helpBodyHtml, fileHitRows, fileHitsCsv, exportFileHits, fileSearchInfoHtml,
      fileHitsCardHtml, fileMatchesQuery, fileQueryTerms, restoreFilePrev,
      pageWindow, fileSearchPageHold,
      nameSearchLoad, nameSearchRetry, nameSearchResult: nameSearchCompute, nameIndexNormalize,
      nameSearchStatus() { return { loaded: !!NAME_INDEX, error: NAME_INDEX_ERROR, loadMs: NAME_INDEX_MS, hits: NAME_HITS }; },
      isReadonlyView, handleArchiveNavigation, intakeAddFiles,
      backupParse, backupMerge, backupReplace, bindBackupPanel,
      intakeBuildManifest, intakeCommandsPs1, setService(data) { LOCAL_SERVICE_DATA = data; },
      setBackup(parsed) { BK_PENDING = {parsed}; }
    };
    return;
  }
  boot();
})();
