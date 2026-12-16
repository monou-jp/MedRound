# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""スモークテスト：python -m pytest tests  または  python tests/test_smoke.py

一時ディレクトリにデモデータを作り、主要画面の表示・ラウンド送信・改善報告〜承認・CSV・バックアップを確認する。
"""
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import zipfile

TMP = tempfile.mkdtemp(prefix="medround_test_")
os.environ["MEDROUND_DATA_DIR"] = TMP
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from webtest import TestApp, Upload  # noqa: E402

from medround.app import setup_app  # noqa: E402
from medround.services import demo  # noqa: E402

app = setup_app()
demo.seed()
T = TestApp(app)


def login(uid, pw="demo1234"):
    T.reset()
    r = T.post("/login", {"login_id": uid, "password": pw})
    assert r.status_int == 302, r
    return T.get("/").follow() if T.get("/").status_int == 302 else T.get("/")


def csrf():
    html = T.get("/").text
    return re.search(r'name="csrf" content="([^"]+)"', html).group(1)


def test_pages_admin():
    login("admin")
    for url in ["/", "/plans", "/plans/year", "/plans/missed", "/plans/bulk", "/plans/new", "/rounds", "/findings",
                "/findings?overdue=1", "/findings/repeat", "/findings/new", "/reports", "/reports/items",
                "/reports/matrix", "/reports/committee", "/reports/audit", "/checklists", "/masters/departments",
                "/masters/locations", "/masters/round-types", "/masters/users", "/masters/users/new",
                "/admin/settings", "/admin/csv", "/admin/backup", "/admin/audit", "/notifications", "/scan", "/outbox",
                "/rounds/start", "/help", "/masters/locations/labels", "/api/v1/committee-report", "/reports?preset=lastfy"]:
        r = T.get(url)
        assert r.status_int == 200, url
    from medround.models import Checklist, Finding, Round, Plan
    cl = Checklist.select().first()
    assert T.get(f"/checklists/{cl.id}").status_int == 200
    v = cl.current_version()
    assert T.get(f"/checklists/{cl.id}/v/{v.id}/print").status_int == 200
    r = Round.select().first()
    assert T.get(f"/rounds/{r.id}").status_int == 200
    assert T.get(f"/rounds/{r.id}/feedback").status_int == 200
    f = Finding.select().first()
    assert T.get(f"/findings/{f.id}").status_int == 200
    p = Plan.select().first()
    assert T.get(f"/plans/{p.id}").status_int == 200
    assert T.get("/masters/locations/1/qr.svg").content_type == "image/svg+xml"


def test_round_submit_and_improvement_flow():
    from medround.models import Checklist, Department, Finding, Round, Answer
    login("ict")
    cl = Checklist.select().join(Checklist.round_type.rel_model).where(Checklist.round_type.rel_model.code == "ICT").first()
    v = cl.current_version()
    dep = Department.get(Department.code == "W3")
    assert T.get(f"/rounds/new?checklist={cl.id}&department={dep.id}").status_int == 200
    answers = {}
    items = v.ordered_items()
    ng_item = None
    for it in items:
        if it.eval_type == "yesno":
            if ng_item is None and it.photo_required == "on_ng":
                answers[str(it.id)] = {"value": "ng", "comment": "テスト不適合", "finding": {"create": True, "severity": "high"}}
                ng_item = it
            else:
                answers[str(it.id)] = {"value": "ok"}
        elif it.eval_type == "scale":
            answers[str(it.id)] = {"value": str(it.scale_max)}
        elif it.eval_type == "number":
            answers[str(it.id)] = {"value": "5"}
        else:
            answers[str(it.id)] = {"value": "メモ", "good": True, "comment": "良い取り組み"}
    payload = {"uuid": "testuuid0001", "version_id": v.id, "department_id": dep.id,
               "conducted_on": dt.date.today().isoformat(), "answers": answers, "summary": "テスト"}
    tok = csrf()
    # 写真なし → 422（不適合時の写真必須）
    r = T.post("/api/rounds", {"payload": json.dumps(payload)}, headers={"X-CSRF-Token": tok}, expect_errors=True)
    assert r.status_int == 422, r.text
    png = demo._png(40, 30, (200, 0, 0), (0, 0, 200))
    r = T.post("/api/rounds", [("payload", json.dumps(payload))],
               upload_files=[(f"photo_{ng_item.id}", "a.png", png)], headers={"X-CSRF-Token": tok})
    assert r.json["ok"], r.text
    rid = r.json["id"]
    # 再送しても二重登録されない
    r2 = T.post("/api/rounds", [("payload", json.dumps(payload))],
                upload_files=[(f"photo_{ng_item.id}", "a.png", png)], headers={"X-CSRF-Token": tok})
    assert r2.json["duplicate"] and r2.json["id"] == rid
    rnd = Round.get_by_id(rid)
    assert rnd.ng_count == 1 and rnd.compliance is not None
    f = Finding.get(Finding.round == rnd)
    assert f.severity == "high" and f.status == "open"
    # CSRF なしは拒否
    r = T.post("/api/rounds", {"payload": json.dumps(payload)}, expect_errors=True)
    assert r.status_int == 403
    # 部署責任者が改善報告
    login("w3")
    assert T.get(f"/findings/{f.id}").status_int == 200
    T.post(f"/findings/{f.id}/report", {"_csrf": csrf(), "content": "改善しました", "completed_on": dt.date.today().isoformat()},
           upload_files=[("photos", "b.png", png)])
    assert Finding.get_by_id(f.id).status == "reported"
    # 他部署の部署責任者は見られない
    login("w4")
    assert T.get(f"/findings/{f.id}", expect_errors=True).status_int == 403
    assert T.get(f"/rounds/{rid}", expect_errors=True).status_int == 403
    # ICT が差戻し → 再報告 → 承認
    login("ict")
    T.post(f"/findings/{f.id}/review", {"_csrf": csrf(), "decision": "return", "comment": "写真不足"})
    assert Finding.get_by_id(f.id).status == "returned"
    login("w3")
    T.post(f"/findings/{f.id}/report", {"_csrf": csrf(), "content": "再対応", "completed_on": dt.date.today().isoformat()})
    login("ict")
    T.post(f"/findings/{f.id}/review", {"_csrf": csrf(), "decision": "approve", "comment": ""})
    assert Finding.get_by_id(f.id).status == "closed"
    # 閲覧ログが残っている
    from medround.models import AuditLog
    assert AuditLog.select().where(AuditLog.action == "view", AuditLog.target_type == "finding").exists()


def test_checklist_versioning():
    from medround.models import Checklist, ChecklistVersion, Round
    login("anzen")
    cl = Checklist.select().join(Checklist.round_type.rel_model).where(Checklist.round_type.rel_model.code == "ANZEN").first()
    old = cl.current_version()
    old_rounds = Round.select().where(Round.checklist_version == old).count()
    T.post(f"/checklists/{cl.id}/revise", {"_csrf": csrf()})
    d = cl.draft_version()
    assert d and d.items.count() == old.items.count()
    T.post(f"/checklists/{cl.id}/draft/item", {"_csrf": csrf(), "text": "新しい確認項目", "eval_type": "yesno",
                                               "item_code": "ANZ-50", "photo_required": "none", "allow_na": "1"})
    T.post(f"/checklists/{cl.id}/draft/publish", {"_csrf": csrf(), "valid_from": (dt.date.today() + dt.timedelta(days=1)).isoformat()})
    d = ChecklistVersion.get_by_id(d.id)
    assert d.status == "published"
    assert cl.current_version().id == old.id  # 明日から切替
    assert cl.current_version(dt.date.today() + dt.timedelta(days=1)).id == d.id
    assert Round.select().where(Round.checklist_version == old).count() == old_rounds


def test_csv_and_backup():
    login("admin")
    r = T.get("/admin/csv/export/locations")
    assert r.body.startswith(b"\xef\xbb\xbf")
    # MedEquip 風の Shift_JIS 機器台帳を取り込み
    csvdata = "管理番号,機器名,設置部署\nME-9001,輸液ポンプ 1号機,3階病棟（急性期）\nME-9002,除細動器,ER\n".encode("cp932")
    T.post("/admin/csv/import/locations", {"_csrf": csrf(), "default_kind": "equipment"},
           upload_files=[("file", "equip.csv", csvdata)])
    from medround.models import Location
    loc = Location.get(Location.code == "ME-9001")
    assert loc.kind == "equipment" and loc.department.code == "W3"
    for kind in ("rounds", "answers", "findings", "plans", "users", "departments"):
        assert T.get(f"/admin/csv/export/{kind}").status_int == 200
    z = T.get("/reports/audit.zip")
    names = zipfile.ZipFile(io.BytesIO(z.body)).namelist()
    assert "rounds.csv" in names and "reports.csv" in names
    T.post("/admin/backup/create", {"_csrf": csrf(), "note": "test"})
    from medround.services import backup
    items = backup.list_backups()
    assert items
    backup.validate(backup.safe_path(items[0]["name"]))


def test_sample_csv_import():
    login("admin")
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data")
    for kind, fn in [("departments", "departments.csv"), ("locations", "locations.csv"),
                     ("locations", "equipment_from_medequip.csv"), ("users", "users.csv"), ("plans", "plans.csv")]:
        data = open(os.path.join(base, fn), "rb").read()
        r = T.post(f"/admin/csv/import/{kind}", {"_csrf": csrf()}, upload_files=[("file", fn, data)])
        if kind == "users":  # 仮パスワードは Cookie に載せず結果画面に表示する
            assert r.status_int == 200 and "仮パスワード" in r.text
            assert "Mr-" not in (T.cookies.get("mr_flash") or "")
        else:
            assert r.status_int == 302
    from medround.models import Checklist, Location, User, ChecklistItem
    assert Location.get(Location.code == "ME-0201").department.code == "OPD"
    assert User.get(User.login_id == "w3head").role == "dept"
    cl = Checklist.select().first()
    data = open(os.path.join(base, "checklist_items.csv"), "rb").read()
    T.post("/admin/csv/import/items", {"_csrf": csrf(), "checklist": cl.id, "mode": "replace"},
           upload_files=[("file", "items.csv", data)])
    d = cl.draft_version()
    its = d.ordered_items()
    assert len(its) == 4 and its[2].num_max == 8 and its[1].pass_value == 4


def test_permissions():
    login("viewer")
    assert T.get("/reports").status_int == 200
    assert T.get("/rounds/start", expect_errors=True).status_int == 403
    assert T.get("/masters/users", expect_errors=True).status_int == 403
    login("w3")
    assert T.get("/reports", expect_errors=True).status_int == 403
    T.reset()
    assert T.get("/api/v1/findings", expect_errors=True).status_int == 401
    assert T.get("/rounds").status_int == 302


def test_security_headers_and_sw():
    T.reset()
    r = T.get("/login")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    sw = T.get("/sw.js")
    assert "__VERSION__" not in sw.text and "medround-" in sw.text


def test_open_redirects_blocked():
    login("admin")
    for bad in ("//evil.example/", "https://evil.example/x", "/\\evil.example", "javascript:alert(1)"):
        r = T.post("/notifications/read", {"_csrf": csrf(), "link": bad})
        assert r.status_int == 302 and "evil" not in r.headers["Location"] and "javascript" not in r.headers["Location"], bad
    r = T.post("/notifications/read", {"_csrf": csrf(), "link": "/findings?x=1"})
    assert r.headers["Location"].endswith("/findings?x=1")
    r = T.post("/findings/remind", {"_csrf": csrf()}, headers={"Referer": "https://evil.example/"})
    assert "evil" not in r.headers["Location"]
    r = T.get("/login?next=//evil.example/")
    assert 'value="/"' in r.text


def test_csv_formula_injection_escaped():
    from medround.services import csvio
    out = csvio.to_csv_bytes(["a", "b", "c"], [["=HYPERLINK(\"x\")", "+1", -5]]).decode("utf-8-sig")
    assert "'=HYPERLINK" in out and "'+1" in out and ",-5" in out


def test_finding_state_rules_and_photo_scope():
    from medround import settings
    from medround.models import Finding, Photo, User
    login("admin")
    x = Finding.select().where(Finding.status == "open").first()
    r = T.post(f"/findings/{x.id}/review", {"_csrf": csrf(), "decision": "return", "comment": "test"})
    assert Finding.get_by_id(x.id).status == "open"  # 確認待ちでない指摘は差し戻せない
    r = T.post(f"/findings/{x.id}/reopen", {"_csrf": csrf()})
    assert Finding.get_by_id(x.id).status == "open"
    # 部署責任者は「他部署のラウンド結果を見られる」設定でも他部署の指摘写真は見られない
    w3 = User.get(User.login_id == "w3")
    p = (Photo.select().join(Finding, on=(Photo.finding == Finding.id))
         .where(Finding.department != w3.department_id).first())
    if p:
        settings.set("dept_can_view_all_rounds", "1")
        try:
            login("w3")
            assert T.get(f"/photo/{p.uuid}", expect_errors=True).status_int == 404
        finally:
            settings.set("dept_can_view_all_rounds", "0")


def test_settings_range_validation():
    from medround import settings
    login("admin")
    form = {"_csrf": csrf()}
    for it in settings.all_items():
        if it["kind"] != "password":
            form[it["key"]] = it["value"]
    form["fiscal_start_month"] = "13"
    T.post("/admin/settings", form)
    assert settings.get_int("fiscal_start_month") == 4
    assert T.get("/plans/year").status_int == 200


def test_password_change_revokes_other_sessions():
    from medround.models import Session, User
    from medround import config
    if config.DEMO_MODE:
        return
    login("viewer")
    u = User.get(User.login_id == "viewer")
    other = Session.create(token="other-device-token", user=u, csrf="x", expires_at=dt.datetime.now() + dt.timedelta(hours=1))
    T.post("/account/password", {"_csrf": csrf(), "current": "demo1234", "new": "newpass123", "new2": "newpass123"})
    assert not Session.select().where(Session.token == other.token).exists()
    from medround import auth
    u = User.get_by_id(u.id)
    u.password_hash = auth.hash_password("demo1234")
    u.save()


def test_migrate_adds_missing_column():
    import sqlite3
    from medround.models import db, migrate_add_columns, Notification
    if sqlite3.sqlite_version_info < (3, 35, 0):  # DROP COLUMN 非対応の SQLite
        return
    db.connect(reuse_if_open=True)
    db.execute_sql('ALTER TABLE "notification" DROP COLUMN "kind"')
    assert "kind" not in {c.name for c in db.get_columns("notification")}
    migrate_add_columns(db.obj)
    assert "kind" in {c.name for c in db.get_columns("notification")}
    assert Notification.select().count() >= 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("all passed. data:", TMP)
