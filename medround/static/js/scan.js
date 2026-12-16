/* SPDX-License-Identifier: AGPL-3.0-or-later
   Copyright (c) 2026 門王（monou.jp）and MedRound contributors */
/* QRコード読み取り：BarcodeDetector（対応端末）→ 同梱 jsQR の順に使う。カメラ映像は端末内で処理し外部へ送らない */
(function () {
  "use strict";
  var video = document.getElementById("scan-video"), msg = document.getElementById("scan-msg");
  var canvas = document.createElement("canvas"), ctx = canvas.getContext("2d", { willReadFrequently: true });
  var detector = null, stream = null, done = false;

  function go(text) {
    if (done) return;
    var m = /\/s\/([A-Za-z0-9]+)/.exec(text);
    if (!m) { msg.textContent = "MedRound のQRコードではありません: " + text.slice(0, 60); return; }
    done = true;
    msg.textContent = "読み取りました。移動します…";
    if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
    location.href = "/s/" + m[1];
  }
  function tick() {
    if (done) return;
    if (video.readyState === video.HAVE_ENOUGH_DATA) {
      if (detector) {
        detector.detect(video).then(function (codes) { if (codes.length) go(codes[0].rawValue); }).catch(function () {});
      } else if (window.jsQR) {
        var w = video.videoWidth, h = video.videoHeight, s = Math.min(1, 640 / Math.max(w, h));
        canvas.width = Math.round(w * s); canvas.height = Math.round(h * s);
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        var img = ctx.getImageData(0, 0, canvas.width, canvas.height);
        var code = window.jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
        if (code && code.data) go(code.data);
      }
    }
    setTimeout(function () { requestAnimationFrame(tick); }, 120);
  }
  function start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      msg.textContent = "このブラウザではカメラを使えません（http接続ではカメラが使えない端末があります）。スマホ標準のカメラアプリでQRを読むか、下の一覧から選んでください。";
      return;
    }
    if ("BarcodeDetector" in window) {
      try { detector = new window.BarcodeDetector({ formats: ["qr_code"] }); } catch (e) { detector = null; }
    }
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false }).then(function (s) {
      stream = s; video.srcObject = s; video.setAttribute("playsinline", ""); video.play();
      msg.textContent = "QRコードを枠の中に写してください";
      tick();
    }).catch(function (e) {
      msg.textContent = "カメラを起動できません（" + e.name + "）。スマホ標準のカメラアプリでQRを読むか、下の一覧から選んでください。";
    });
  }
  document.getElementById("scan-start").addEventListener("click", function () { this.classList.add("hidden"); start(); });
  var manual = document.getElementById("scan-manual");
  if (manual) manual.addEventListener("submit", function (e) { e.preventDefault(); go(manual.querySelector("input").value); });
})();
