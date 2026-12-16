/* SPDX-License-Identifier: AGPL-3.0-or-later
   Copyright (c) 2026 門王（monou.jp）and MedRound contributors */
/* MedRound Service Worker（HTTPS または localhost で有効）
   同梱の CSS/JS をキャッシュし、電波が途切れても入力画面を開き直せるようにする
   __VERSION__ はサーバ（/sw.js）がアプリのバージョンに置き換える。バージョンが変わると古いキャッシュは破棄される */
var CACHE = "medround-__VERSION__";
var V = "?v=__VERSION__";
var ASSETS = ["/static/css/app.css" + V, "/static/js/app.js" + V, "/static/js/round.js" + V, "/static/js/outbox.js" + V,
              "/static/js/scan.js" + V, "/static/vendor/jsQR.js"];
self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(ASSETS); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});
self.addEventListener("fetch", function (e) {
  var req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.indexOf("/static/") === 0) {
    e.respondWith(caches.match(req).then(function (r) {
      return r || fetch(req).then(function (res) {
        if (res.ok) { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put(req, copy); }); }
        return res;
      });
    }));
    return;
  }
  // 入力画面と送信待ち一覧はネットワーク優先・失敗時はキャッシュ
  if (url.pathname === "/rounds/new" || url.pathname === "/outbox") {
    var key = url.pathname === "/outbox" ? req : stripDraft(url);
    e.respondWith(fetch(req).then(function (res) {
      // ログイン切れでログイン画面へ転送された応答はキャッシュしない
      if (res.ok && !res.redirected) { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put(key, copy); }); }
      return res;
    }).catch(function () {
      return caches.match(key).then(function (r) {
        return r || new Response("<h1>オフラインです</h1><p>電波の良い場所で再度開いてください。入力済みの内容は端末に保存されています。</p>",
          { headers: { "Content-Type": "text/html; charset=utf-8" } });
      });
    }));
  }
});
function stripDraft(url) { var u = new URL(url); u.searchParams.delete("draft"); return u.toString(); }
