/* SPDX-License-Identifier: AGPL-3.0-or-later
   Copyright (c) 2026 門王（monou.jp）and MedRound contributors */
/* ラウンド入力画面：入力のたびに端末内（IndexedDB）へ保存し、電波がなくても入力を失わない */
(function () {
  "use strict";
  var MR = window.MR;
  var pageDef = JSON.parse(document.getElementById("round-def").textContent);
  var root = document.getElementById("items");
  var params = new URLSearchParams(location.search);
  var draft = null, saveTimer = null;

  function el(tag, attrs, kids) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "class") e.className = attrs[k];
      else if (k === "text") e.textContent = attrs[k];
      else if (k.indexOf("on") === 0) e.addEventListener(k.slice(2), attrs[k]);
      else e.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return e;
  }
  function today() { var d = new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  function addDays(s, n) { var d = new Date(s + "T00:00:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }
  function ans(id) { return draft.answers[id] || (draft.answers[id] = { value: "", na: false, comment: "", good: false, finding: { create: true, severity: "mid", title: "", due: "" } }); }

  function judge(it, a) {
    if (a.na) return "na";
    var v = a.value;
    if (v === "" || v === null || v === undefined) return "none";
    if (it.type === "yesno") return v;
    if (it.type === "scale") return parseInt(v, 10) >= it.pass_value ? "ok" : "ng";
    if (it.type === "number") {
      var n = parseFloat(v); if (isNaN(n)) return "none";
      if (it.num_min === null && it.num_max === null) return "info";
      return ((it.num_min === null || n >= it.num_min) && (it.num_max === null || n <= it.num_max)) ? "ok" : "ng";
    }
    return "info";
  }

  // ---------------------------------------------------------------- 保存
  function setState(t) { var s = document.getElementById("save-state"); if (s) s.textContent = t; }
  function save() {
    clearTimeout(saveTimer);
    setState("保存中…");
    saveTimer = setTimeout(function () {
      readMeta();
      MR.store.put(draft).then(function () {
        var d = new Date(); setState("端末に保存済み " + d.getHours() + ":" + ("0" + d.getMinutes()).slice(-2)); MR.refreshOutbox();
      }).catch(function (e) { setState("⚠ 端末に保存できません: " + e.message); });
    }, 300);
    progress();
  }
  function readMeta() {
    ["conducted_on", "members_text", "summary", "good_summary", "department_id"].forEach(function (k) {
      var f = document.getElementById("m_" + k); if (f) draft.meta[k] = f.value;
    });
  }
  function writeMeta() {
    ["conducted_on", "members_text", "summary", "good_summary", "department_id"].forEach(function (k) {
      var f = document.getElementById("m_" + k); if (f && draft.meta[k] !== undefined && draft.meta[k] !== null) f.value = draft.meta[k];
    });
  }

  function progress() {
    var def = draft.def, total = 0, done = 0, ng = 0;
    def.items.forEach(function (it) {
      if (it.type === "text") return;
      total++;
      var r = judge(it, ans(it.id));
      if (r !== "none") done++;
      if (r === "ng") ng++;
    });
    var p = document.querySelector(".progress .bar i"); if (p) p.style.width = (total ? done / total * 100 : 100) + "%";
    var t = document.getElementById("progress-text"); if (t) t.textContent = done + " / " + total + (ng ? "（否 " + ng + "）" : "");
  }

  // ---------------------------------------------------------------- 写真
  function renderThumbs(key, box) {
    box.innerHTML = "";
    (draft.photos[key] || []).forEach(function (b, i) {
      var u = URL.createObjectURL(b);
      box.appendChild(el("span", { class: "th" }, [el("img", { src: u, alt: "" }),
        el("button", { type: "button", title: "削除", text: "×", onclick: function () {
          draft.photos[key].splice(i, 1); renderThumbs(key, box); refreshItem(key); save();
        } })]));
    });
  }
  function cameraButton(key, box) {
    var inp = el("input", { type: "file", accept: "image/*", capture: "environment", multiple: "multiple" });
    inp.addEventListener("change", function () {
      var files = Array.prototype.slice.call(inp.files);
      setState("写真を縮小中…");
      Promise.all(files.map(function (f) { return MR.compress(f, draft.def.photo_max_px); })).then(function (blobs) {
        draft.photos[key] = (draft.photos[key] || []).concat(blobs);
        inp.value = ""; renderThumbs(key, box); refreshItem(key); save();
      });
    });
    return el("label", { class: "cam-label" }, ["📷 写真", inp]);
  }

  // ---------------------------------------------------------------- 項目
  var cards = {};
  function refreshItem(id) {
    var c = cards[id]; if (!c) return;
    var it = c.it, a = ans(id), r = judge(it, a);
    c.card.classList.toggle("is-ng", r === "ng");
    c.card.classList.toggle("is-ok", r === "ok");
    c.card.classList.remove("is-missing");
    c.buttons.forEach(function (b) {
      b.className = b.classList.contains("na") ? "na" : "";
      if (b.dataset.v === "__na") { if (a.na) b.classList.add("sel-na"); return; }
      if (a.na || String(a.value) !== b.dataset.v) return;
      if (it.type === "yesno") b.classList.add(a.value === "ok" ? "sel-ok" : "sel-ng");
      else b.classList.add(r === "ng" ? "sel-ng" : "sel");
    });
    if (c.numInput) c.numInput.disabled = !!a.na;
    if (c.judgeEl) c.judgeEl.textContent = r === "ok" ? "適" : r === "ng" ? "否（基準外）" : "";
    c.findBox.classList.toggle("hidden", r !== "ng");
    var need = (it.photo === "always" && r !== "na") || (it.photo === "on_ng" && r === "ng");
    c.reqPhoto.classList.toggle("hidden", !need || (draft.photos[id] || []).length > 0);
  }

  function build() {
    root.innerHTML = "";
    cards = {};
    var def = draft.def, sec = null;
    var prevNg = def.prev_ng || [];
    def.items.forEach(function (it) {
      if (it.section !== sec) { root.appendChild(el("div", { class: "sec-title", text: it.section || "" })); sec = it.section; }
      var a = ans(it.id);
      var card = el("div", { class: "item", id: "it-" + it.id });
      var wasNg = prevNg.indexOf(it.code || it.text) >= 0;
      card.appendChild(el("div", { class: "q" }, [el("span", { text: it.text }), it.code ? el("span", { class: "code", text: it.code }) : null]));
      if (wasNg) card.appendChild(el("span", { class: "prevng", text: "前回「否」" }));
      if (it.guidance) card.appendChild(el("div", { class: "guide", text: it.guidance }));
      var buttons = [], numInput = null, judgeEl = null;
      var choice = el("div", { class: "choice" });
      function pick(v) {
        return function () {
          if (v === "__na") { a.na = !a.na; if (a.na) a.value = ""; }
          else { a.na = false; a.value = (String(a.value) === v ? "" : v); }
          refreshItem(it.id); save();
        };
      }
      if (it.type === "yesno") {
        [["ok", "適"], ["ng", "否"]].forEach(function (p) { var b = el("button", { type: "button", "data-v": p[0], text: p[1], onclick: pick(p[0]) }); buttons.push(b); choice.appendChild(b); });
      } else if (it.type === "scale") {
        for (var i = 1; i <= it.scale_max; i++) { var b = el("button", { type: "button", "data-v": String(i), text: String(i), onclick: pick(String(i)) }); buttons.push(b); choice.appendChild(b); }
      } else if (it.type === "number") {
        numInput = el("input", { type: "number", step: "any", inputmode: "decimal", value: a.value || "", placeholder: "数値" + (it.unit ? "（" + it.unit + "）" : "") });
        numInput.style.maxWidth = "12rem";
        numInput.addEventListener("input", function () { a.value = numInput.value; a.na = false; refreshItem(it.id); save(); });
        choice.appendChild(numInput);
        var rng = (it.num_min !== null || it.num_max !== null) ? "基準 " + (it.num_min !== null ? it.num_min : "") + "〜" + (it.num_max !== null ? it.num_max : "") + (it.unit || "") : "";
        judgeEl = el("span", { class: "muted" });
        choice.appendChild(el("span", { class: "muted", text: rng }));
        choice.appendChild(judgeEl);
      } else {
        var ta = el("textarea", { rows: "3", placeholder: "記述" });
        ta.value = a.value || "";
        ta.addEventListener("input", function () { a.value = ta.value; save(); });
        choice.appendChild(ta);
      }
      if (it.allow_na && it.type !== "text") { var nb = el("button", { type: "button", class: "na", "data-v": "__na", text: "対象外", onclick: pick("__na") }); buttons.push(nb); choice.appendChild(nb); }
      card.appendChild(choice);
      if (it.type === "scale") card.appendChild(el("div", { class: "help", text: it.pass_value + " 以上で「適」" }));

      // コメント・写真・良好事例
      var thumbs = el("div", { class: "thumbs" });
      var cmt = el("input", { type: "text", placeholder: "コメント（状況・場所など）", value: a.comment || "" });
      cmt.addEventListener("input", function () { a.comment = cmt.value; save(); });
      var reqPhoto = el("span", { class: "req-photo hidden", text: "写真が必要です" });
      var good = el("input", { type: "checkbox" }); good.checked = !!a.good;
      good.addEventListener("change", function () { a.good = good.checked; save(); });
      if (it.type !== "text") card.appendChild(cmt);
      card.appendChild(el("div", { class: "item-tools" }, [cameraButton(String(it.id), thumbs), reqPhoto,
        el("label", { class: "inline good-toggle" }, [good, "良好事例として記録"])]));
      card.appendChild(thumbs);
      renderThumbs(String(it.id), thumbs);

      // 不適合 → 指摘（改善依頼）
      var fd = a.finding || (a.finding = { create: true, severity: "mid", title: "", due: "" });
      var fcreate = el("input", { type: "checkbox" }); fcreate.checked = fd.create !== false;
      var fsev = el("select", {}, [["high", "重大"], ["mid", "中"], ["low", "軽微"]].map(function (s) { var o = el("option", { value: s[0], text: s[1] }); if (fd.severity === s[0]) o.selected = true; return o; }));
      var fdue = el("input", { type: "date", value: fd.due || "" });
      var ftitle = el("input", { type: "text", placeholder: "指摘内容（空欄なら項目名）", value: fd.title || "" });
      function syncDue() { if (!fd.due) fdue.placeholder = ""; }
      fcreate.addEventListener("change", function () { fd.create = fcreate.checked; save(); });
      fsev.addEventListener("change", function () { fd.severity = fsev.value; if (!fd.dueTouched) { fd.due = ""; fdue.value = addDays(document.getElementById("m_conducted_on").value || today(), def.due_days[fd.severity] || 14); } save(); });
      fdue.addEventListener("change", function () { fd.due = fdue.value; fd.dueTouched = true; save(); });
      ftitle.addEventListener("input", function () { fd.title = ftitle.value; save(); });
      if (!fd.due) fdue.value = addDays((draft.meta.conducted_on || today()), def.due_days[fd.severity] || 14);
      syncDue();
      var findBox = el("div", { class: "finding-box hidden" }, [
        el("label", { class: "inline" }, [fcreate, "部署へ改善依頼（指摘）を出す"]),
        el("div", { class: "form-row" }, [
          el("div", {}, [el("label", { text: "重要度" }), fsev]),
          el("div", {}, [el("label", { text: "改善期限" }), fdue])
        ]),
        el("label", { text: "指摘内容" }), ftitle
      ]);
      card.appendChild(findBox);
      root.appendChild(card);
      cards[it.id] = { it: it, card: card, buttons: buttons, numInput: numInput, judgeEl: judgeEl, findBox: findBox, reqPhoto: reqPhoto };
      refreshItem(it.id);
    });
    var gthumbs = document.getElementById("general-thumbs");
    var gslot = document.getElementById("general-cam");
    if (gslot) { gslot.innerHTML = ""; gslot.appendChild(cameraButton("general", gthumbs)); renderThumbs("general", gthumbs); }
    progress();
  }

  // ---------------------------------------------------------------- 送信
  function validate() {
    var miss = [], first = null, def = draft.def;
    readMeta();
    if (!draft.meta.department_id && !def.department_id && !def.location_id) miss.push("対象部署を選んでください");
    def.items.forEach(function (it) {
      var a = ans(it.id), r = judge(it, a), c = cards[it.id];
      var bad = false;
      if (it.type !== "text" && r === "none") { bad = true; miss.push("未回答: " + it.text.slice(0, 24)); }
      var np = (draft.photos[String(it.id)] || []).length;
      if (((it.photo === "always" && r !== "na") || (it.photo === "on_ng" && r === "ng")) && np === 0) { bad = true; miss.push("写真が必要: " + it.text.slice(0, 24)); }
      if (bad && c) { c.card.classList.add("is-missing"); if (!first) first = c.card; }
    });
    if (first) first.scrollIntoView({ behavior: "smooth", block: "center" });
    return miss;
  }

  function submit() {
    var miss = validate(), msg = document.getElementById("submit-msg");
    if (miss.length) { msg.className = "flash err"; msg.textContent = miss.slice(0, 6).join(" / ") + (miss.length > 6 ? " ほか" + (miss.length - 6) + "件" : ""); return; }
    var btn = document.getElementById("btn-submit"); btn.disabled = true;
    draft.status = "outbox"; draft.error = "";
    MR.store.put(draft).then(function () {
      msg.className = "flash warn"; msg.textContent = "送信中…";
      return MR.send(draft);
    }).then(function (r) {
      if (r.ok) { msg.className = "flash ok"; msg.textContent = "送信しました"; location.href = r.url; return; }
      btn.disabled = false;
      if (r.kind === "invalid") { draft.status = "draft"; MR.store.put(draft); msg.className = "flash err"; msg.textContent = r.error; return; }
      msg.className = "flash warn";
      msg.innerHTML = "";
      msg.appendChild(document.createTextNode(r.error + " "));
      if (r.kind === "login") msg.appendChild(el("a", { href: "/login?next=/outbox", text: "ログインして送信" }));
      else msg.appendChild(el("a", { href: "/outbox", text: "送信待ち一覧へ" }));
      MR.refreshOutbox();
    }).catch(function (e) { btn.disabled = false; msg.className = "flash err"; msg.textContent = "保存に失敗しました: " + e.message; });
  }

  function discard() {
    if (!confirm("この入力内容を破棄します。よろしいですか？")) return;
    MR.store.del(draft.uuid).then(function () { location.href = "/rounds/start"; });
  }

  // ---------------------------------------------------------------- 初期化
  function init(existing) {
    if (existing) {
      draft = existing;
      if (existing.status === "outbox") { draft.status = "draft"; }
    } else {
      draft = {
        uuid: params.get("draft") || MR.uuid(), status: "draft", def: pageDef, answers: {}, photos: {}, owner: MR.uid(),
        meta: { conducted_on: today(), started_at: new Date().toISOString().slice(0, 19), members_text: document.getElementById("m_members_text").value,
                summary: "", good_summary: "", department_id: pageDef.department_id || "" },
        title: pageDef.checklist_name + "（" + (pageDef.location_name || pageDef.department_name || "対象未選択") + "）",
        url: location.pathname + location.search
      };
    }
    if (!params.get("draft")) {
      params.set("draft", draft.uuid);
      history.replaceState(null, "", location.pathname + "?" + params.toString());
      draft.url = location.pathname + "?" + params.toString();
    }
    if (draft.def.version_id !== pageDef.version_id) {
      var n = document.getElementById("ver-note");
      if (n) { n.classList.remove("hidden"); n.textContent = "この下書きは第" + draft.def.version_no + "版で入力を始めたため、同じ版のまま記録します。"; }
    }
    writeMeta();
    if (draft.error) { var m = document.getElementById("submit-msg"); m.className = "flash err"; m.textContent = draft.error; }
    build();
    ["conducted_on", "members_text", "summary", "good_summary", "department_id"].forEach(function (k) {
      var f = document.getElementById("m_" + k); if (f) f.addEventListener("input", save);
    });
    document.getElementById("btn-submit").addEventListener("click", submit);
    document.getElementById("btn-discard").addEventListener("click", discard);
    MR.store.put(draft).then(function () { setState("端末に保存済み"); MR.refreshOutbox(); }).catch(function (e) { setState("⚠ 一時保存不可: " + e.message); });
  }

  var id = params.get("draft");
  (id ? MR.store.get(id) : Promise.resolve(null)).then(init, function () { init(null); });
})();
