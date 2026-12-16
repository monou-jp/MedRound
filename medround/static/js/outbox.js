/* SPDX-License-Identifier: AGPL-3.0-or-later
   Copyright (c) 2026 門王（monou.jp）and MedRound contributors */
/* 端末内の入力途中・送信待ちの一覧 */
(function () {
  "use strict";
  var MR = window.MR, box = document.getElementById("outbox-list");
  function fmt(s) { if (!s) return ""; var d = new Date(s); return (d.getMonth() + 1) + "/" + d.getDate() + " " + d.getHours() + ":" + ("0" + d.getMinutes()).slice(-2); }
  function render() {
    MR.store.all().then(function (items) {
      box.innerHTML = "";
      if (!items.length) { box.innerHTML = '<p class="empty">この端末に保存されている入力はありません。</p>'; return; }
      items.sort(function (a, b) { return (b.updated || "").localeCompare(a.updated || ""); });
      items.forEach(function (d) {
        var np = 0; Object.keys(d.photos || {}).forEach(function (k) { np += (d.photos[k] || []).length; });
        var answered = Object.keys(d.answers || {}).filter(function (k) { var a = d.answers[k]; return a.na || (a.value !== "" && a.value !== null); }).length;
        var li = document.createElement("li");
        var st = d.status === "outbox" ? '<span class="badge b-warn">送信待ち</span>' : '<span class="badge b-info">入力途中</span>';
        li.innerHTML = st + '<span class="grow"><b></b><br><small></small></span>';
        li.querySelector("b").textContent = d.title || d.def.checklist_name;
        li.querySelector("small").textContent = "実施日 " + (d.meta.conducted_on || "") + "・回答 " + answered + "/" + d.def.items.length + "・写真 " + np + "枚・最終保存 " + fmt(d.updated) + (d.error ? "・⚠ " + d.error : "");
        var act = document.createElement("span"); act.className = "actions";
        var open = document.createElement("a"); open.className = "btn sm sec"; open.textContent = "開く"; open.href = d.url || "#"; act.appendChild(open);
        var mine = MR.isMine(d);
        if (!mine) li.querySelector("small").textContent += "・別のユーザーの入力（その人がログインすると自動送信されます）";
        if (d.status === "outbox" && mine) {
          var sb = document.createElement("button"); sb.className = "btn sm"; sb.textContent = "今すぐ送信";
          sb.onclick = function () { sb.disabled = true; MR.send(d).then(function (r) { if (r.ok) { MR.toast("送信しました"); render(); } else { alert(r.error); sb.disabled = false; if (r.kind === "invalid") { d.status = "draft"; d.error = r.error; MR.store.put(d).then(render); } } }); };
          act.appendChild(sb);
        }
        var del = document.createElement("button"); del.className = "btn sm danger"; del.textContent = "破棄";
        del.onclick = function () { if (confirm("この端末から削除します（送信されていない内容は失われます）。よろしいですか？")) MR.store.del(d.uuid).then(function () { MR.refreshOutbox(); render(); }); };
        act.appendChild(del);
        li.appendChild(act);
        box.appendChild(li);
      });
    }).catch(function (e) { box.innerHTML = '<p class="flash err"></p>'; box.firstChild.textContent = e.message; });
  }
  document.getElementById("send-all").addEventListener("click", function () { MR.flushOutbox().then(render); });
  render();
})();
