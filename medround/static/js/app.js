/* SPDX-License-Identifier: AGPL-3.0-or-later
   Copyright (c) 2026 門王（monou.jp）and MedRound contributors */
/* MedRound 共通スクリプト（外部ライブラリ不使用） */
(function () {
  "use strict";
  var MR = window.MR = window.MR || {};

  MR.csrf = function () {
    var m = document.querySelector('meta[name="csrf"]');
    return m ? m.content : "";
  };
  // ログイン中のユーザー ID（共用端末で他人の入力を自分の名前で送信しないために使う）
  MR.uid = function () {
    var m = document.querySelector('meta[name="uid"]');
    return m ? m.content : "";
  };
  MR.isMine = function (d) { return !d.owner || d.owner === MR.uid(); };

  // ---------------------------------------------------------------- IndexedDB（端末内の一時保存）
  var DB_NAME = "medround", STORE = "drafts", dbp = null;
  MR.db = function () {
    if (dbp) return dbp;
    dbp = new Promise(function (resolve, reject) {
      if (!window.indexedDB) { reject(new Error("この端末では一時保存が使えません")); return; }
      var req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = function () {
        var d = req.result;
        if (!d.objectStoreNames.contains(STORE)) d.createObjectStore(STORE, { keyPath: "uuid" });
      };
      req.onsuccess = function () { resolve(req.result); };
      req.onerror = function () { reject(req.error); };
    });
    return dbp;
  };
  function tx(mode, fn) {
    return MR.db().then(function (d) {
      return new Promise(function (resolve, reject) {
        var t = d.transaction(STORE, mode), st = t.objectStore(STORE), out;
        var r = fn(st);
        if (r) r.onsuccess = function () { out = r.result; };
        t.oncomplete = function () { resolve(out); };
        t.onerror = function () { reject(t.error); };
        t.onabort = function () { reject(t.error || new Error("保存に失敗しました（端末の空き容量を確認してください）")); };
      });
    });
  }
  MR.store = {
    put: function (d) { d.updated = new Date().toISOString(); return tx("readwrite", function (s) { return s.put(d); }); },
    get: function (id) { return tx("readonly", function (s) { return s.get(id); }); },
    del: function (id) { return tx("readwrite", function (s) { return s.delete(id); }); },
    all: function () { return tx("readonly", function (s) { return s.getAll(); }).then(function (x) { return x || []; }); }
  };

  MR.uuid = function () {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "");
    var s = ""; for (var i = 0; i < 32; i++) s += Math.floor(Math.random() * 16).toString(16); return s;
  };

  // ---------------------------------------------------------------- 送信
  MR.buildForm = function (d) {
    var fd = new FormData();
    var payload = {
      uuid: d.uuid, version_id: d.def.version_id, plan_id: d.def.plan_id,
      department_id: d.meta.department_id || d.def.department_id, location_id: d.def.location_id,
      conducted_on: d.meta.conducted_on, started_at: d.meta.started_at, members_text: d.meta.members_text,
      summary: d.meta.summary, good_summary: d.meta.good_summary, answers: d.answers
    };
    fd.append("payload", JSON.stringify(payload));
    Object.keys(d.photos || {}).forEach(function (key) {
      (d.photos[key] || []).forEach(function (blob, i) {
        var name = (key === "general" ? "photo_general" : "photo_" + key);
        fd.append(name, blob, name + "_" + i + ".jpg");
      });
    });
    return fd;
  };

  MR.send = function (d) {
    return fetch("/api/rounds", {
      method: "POST", body: MR.buildForm(d), credentials: "same-origin",
      headers: { "X-CSRF-Token": MR.csrf() }
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (j) {
        if (res.ok && j.ok) return MR.store.del(d.uuid).then(function () { MR.refreshOutbox(); return { ok: true, url: j.url }; });
        if (res.status === 401) return { ok: false, kind: "login", error: "ログインの有効期限が切れています。ログイン後に送信してください。" };
        if (res.status === 403) return { ok: false, kind: "csrf", error: j.error || "画面を再読み込みしてから送信してください" };
        return { ok: false, kind: "invalid", error: j.error || ("送信エラー (" + res.status + ")") };
      });
    }, function () {
      return { ok: false, kind: "network", error: "通信できませんでした。端末に保存済みです。電波の良い場所で自動送信します。" };
    });
  };

  var sending = false;
  MR.flushOutbox = function () {
    if (sending || !navigator.onLine || !MR.csrf()) return Promise.resolve(0);
    sending = true;
    return MR.store.all().then(function (items) {
      var q = items.filter(function (x) { return x.status === "outbox" && MR.isMine(x); });
      var n = 0;
      return q.reduce(function (p, d) {
        return p.then(function () {
          return MR.send(d).then(function (r) {
            if (r.ok) n++;
            else if (r.kind === "invalid") { d.status = "draft"; d.error = r.error; return MR.store.put(d); }
          });
        });
      }, Promise.resolve()).then(function () { return n; });
    }).catch(function () { return 0; }).then(function (n) {
      sending = false; MR.refreshOutbox();
      if (n > 0) MR.toast(n + "件のラウンド記録を送信しました");
      return n;
    });
  };

  MR.refreshOutbox = function () {
    var el = document.getElementById("outbox-pill");
    if (!el) return;
    MR.store.all().then(function (items) {
      var ob = items.filter(function (x) { return x.status === "outbox"; }).length;
      var dr = items.filter(function (x) { return x.status === "draft"; }).length;
      if (ob + dr === 0) { el.classList.add("hidden"); return; }
      el.classList.remove("hidden");
      el.textContent = (ob ? "送信待ち " + ob : "") + (ob && dr ? " / " : "") + (dr ? "入力途中 " + dr : "");
    }).catch(function () {});
  };

  MR.toast = function (msg) {
    var t = document.createElement("div");
    t.className = "flash ok";
    t.style.cssText = "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:99;box-shadow:0 2px 12px rgba(0,0,0,.2);max-width:90vw";
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 4000);
  };

  // ---------------------------------------------------------------- 画像の縮小（端末側）
  MR.compress = function (file, maxPx) {
    maxPx = maxPx || 1600;
    return new Promise(function (resolve) {
      if (!file.type || file.type.indexOf("image/") !== 0) { resolve(file); return; }
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        var w = img.naturalWidth, h = img.naturalHeight, sc = Math.min(1, maxPx / Math.max(w, h));
        var c = document.createElement("canvas");
        c.width = Math.round(w * sc); c.height = Math.round(h * sc);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob(function (b) { resolve(b || file); }, "image/jpeg", 0.82);
      };
      img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  };

  // ---------------------------------------------------------------- 画面共通
  document.addEventListener("DOMContentLoaded", function () {
    var tg = document.querySelector(".menu-toggle");
    if (tg) tg.addEventListener("click", function () { document.querySelector(".nav").classList.toggle("open"); });

    document.querySelectorAll("form[data-confirm]").forEach(function (f) {
      f.addEventListener("submit", function (e) { if (!window.confirm(f.dataset.confirm)) e.preventDefault(); });
    });
    document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
      el.addEventListener("change", function () { el.form.submit(); });
    });
    document.querySelectorAll("[data-checkall]").forEach(function (el) {
      el.addEventListener("change", function () {
        document.querySelectorAll('input[name="' + el.dataset.checkall + '"]').forEach(function (c) { c.checked = el.checked; });
      });
    });
    // 一般のファイル添付（改善報告など）も端末側で縮小してから送る
    document.querySelectorAll("input[type=file][data-compress]").forEach(function (inp) {
      inp.addEventListener("change", function () {
        if (!window.DataTransfer) return;
        var max = parseInt(inp.dataset.compress, 10) || 1600;
        Promise.all(Array.prototype.map.call(inp.files, function (f) { return MR.compress(f, max); })).then(function (blobs) {
          var dt = new DataTransfer();
          blobs.forEach(function (b, i) { dt.items.add(new File([b], "photo_" + i + ".jpg", { type: b.type || "image/jpeg" })); });
          inp.files = dt.files;
          var pv = document.getElementById(inp.dataset.preview);
          if (pv) {
            pv.innerHTML = "";
            blobs.forEach(function (b) { var a = document.createElement("span"); a.className = "th"; var im = document.createElement("img"); im.src = URL.createObjectURL(b); a.appendChild(im); pv.appendChild(a); });
          }
        });
      });
    });

    // ログイン画面では、前の利用者が開いた入力画面のキャッシュを消す（端末内の未送信データは残す）
    if (location.pathname === "/login" && window.caches) {
      caches.keys().then(function (keys) {
        keys.forEach(function (k) {
          caches.open(k).then(function (c) {
            c.keys().then(function (reqs) {
              reqs.forEach(function (r) { if (new URL(r.url).pathname.indexOf("/static/") !== 0) c.delete(r); });
            });
          });
        });
      }).catch(function () {});
    }

    var nb = document.getElementById("net-banner");
    function net() { if (nb) nb.classList.toggle("hidden", navigator.onLine); if (navigator.onLine) MR.flushOutbox(); }
    window.addEventListener("online", net);
    window.addEventListener("offline", net);
    net();
    MR.refreshOutbox();
    setInterval(function () { if (navigator.onLine) MR.flushOutbox(); }, 60000);

    if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    }
  });
})();
