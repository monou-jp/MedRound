# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""MedRound データモデル（peewee / SQLite）"""
import datetime as dt
import uuid

from peewee import (
    BooleanField, CharField, DatabaseProxy, DateField, DateTimeField, FloatField,
    ForeignKeyField, IntegerField, Model, SqliteDatabase, TextField,
)

db = DatabaseProxy()


def now():
    return dt.datetime.now().replace(microsecond=0)


def new_uuid():
    return uuid.uuid4().hex


class Base(Model):
    class Meta:
        database = db


# ---------------------------------------------------------------- 設定・マスタ
class Setting(Base):
    key = CharField(primary_key=True)
    value = TextField(default="")


class Department(Base):
    code = CharField(unique=True)
    name = CharField()
    category = CharField(default="")  # 病棟 / 外来 / 中央部門 / 事務 など自由
    sort = IntegerField(default=0)
    active = BooleanField(default=True)

    def __str__(self):
        return self.name


LOCATION_KINDS = {"area": "場所", "room": "部屋", "equipment": "設備"}


class Location(Base):
    code = CharField(unique=True)
    name = CharField()
    department = ForeignKeyField(Department, null=True, backref="locations", on_delete="SET NULL")
    kind = CharField(default="area")
    floor = CharField(default="")
    note = TextField(default="")
    qr_token = CharField(unique=True, default=lambda: uuid.uuid4().hex[:12])
    external_ref = CharField(default="")  # 医療機器点検管理システム等の管理番号
    active = BooleanField(default=True)

    @property
    def kind_label(self):
        return LOCATION_KINDS.get(self.kind, self.kind)


class RoundType(Base):
    code = CharField(unique=True)
    name = CharField()
    team_name = CharField(default="")
    color = CharField(default="#2f6f8f")
    description = TextField(default="")
    contains_personal_info = BooleanField(default=False)
    sort = IntegerField(default=0)
    active = BooleanField(default=True)


class User(Base):
    login_id = CharField(unique=True)
    name = CharField()
    password_hash = CharField()
    role = CharField(default="viewer")
    department = ForeignKeyField(Department, null=True, backref="users", on_delete="SET NULL")
    email = CharField(default="")
    active = BooleanField(default=True)
    must_change_pw = BooleanField(default=False)
    failed_count = IntegerField(default=0)
    locked_until = DateTimeField(null=True)
    last_login = DateTimeField(null=True)
    created_at = DateTimeField(default=now)


class UserTeam(Base):
    """ユーザーが所属するラウンドチーム（ラウンド種別）"""
    user = ForeignKeyField(User, backref="teams", on_delete="CASCADE")
    round_type = ForeignKeyField(RoundType, backref="team_members", on_delete="CASCADE")

    class Meta:
        indexes = ((("user", "round_type"), True),)


class Session(Base):
    token = CharField(primary_key=True)
    user = ForeignKeyField(User, backref="sessions", on_delete="CASCADE")
    csrf = CharField()
    created_at = DateTimeField(default=now)
    expires_at = DateTimeField()
    ip = CharField(default="")


# ---------------------------------------------------------------- チェックリスト
class Checklist(Base):
    round_type = ForeignKeyField(RoundType, backref="checklists", on_delete="CASCADE")
    name = CharField()
    description = TextField(default="")
    is_sample = BooleanField(default=False)
    active = BooleanField(default=True)
    created_at = DateTimeField(default=now)

    def current_version(self, on=None):
        on = on or dt.date.today()
        q = (ChecklistVersion.select()
             .where(ChecklistVersion.checklist == self, ChecklistVersion.status.in_(["published", "retired"]),
                    ChecklistVersion.valid_from <= on)
             .order_by(ChecklistVersion.version_no.desc()))
        for v in q:
            if v.valid_to is None or v.valid_to >= on:
                return v
        return None

    def draft_version(self):
        return (ChecklistVersion.select()
                .where(ChecklistVersion.checklist == self, ChecklistVersion.status == "draft")
                .order_by(ChecklistVersion.version_no.desc()).first())


VERSION_STATUS = {"draft": "下書き", "published": "公開中", "retired": "旧版"}


class ChecklistVersion(Base):
    checklist = ForeignKeyField(Checklist, backref="versions", on_delete="CASCADE")
    version_no = IntegerField()
    status = CharField(default="draft")
    valid_from = DateField(null=True)
    valid_to = DateField(null=True)
    revision_note = TextField(default="")
    basis = TextField(default="")  # 根拠・参照資料（院内マニュアル・指針・通知の版など）
    created_by = ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = DateTimeField(default=now)
    published_at = DateTimeField(null=True)

    @property
    def status_label(self):
        return VERSION_STATUS.get(self.status, self.status)

    def ordered_items(self):
        return list(self.items.order_by(ChecklistItem.seq, ChecklistItem.id))


EVAL_TYPES = {"yesno": "可否（適・否）", "scale": "段階評価", "number": "数値", "text": "自由記述"}


class ChecklistItem(Base):
    version = ForeignKeyField(ChecklistVersion, backref="items", on_delete="CASCADE")
    seq = IntegerField(default=0)
    section = CharField(default="")
    item_code = CharField(default="")  # 版をまたいで同じ項目を追跡するためのコード
    text = TextField()
    eval_type = CharField(default="yesno")
    scale_max = IntegerField(default=5)
    pass_value = IntegerField(null=True)  # 段階評価でこの値以上を適合とみなす
    num_min = FloatField(null=True)
    num_max = FloatField(null=True)
    unit = CharField(default="")
    photo_required = CharField(default="none")  # none / always / on_ng
    allow_na = BooleanField(default=True)
    guidance = TextField(default="")  # 判定基準・確認ポイント
    basis = CharField(default="")  # 根拠

    @property
    def eval_label(self):
        return EVAL_TYPES.get(self.eval_type, self.eval_type)


ASSIGN_TYPES = {"all": "全部署・全場所", "department": "部署", "location": "場所・設備", "kind": "場所の種類"}


class Assignment(Base):
    checklist = ForeignKeyField(Checklist, backref="assignments", on_delete="CASCADE")
    target_type = CharField(default="department")
    department = ForeignKeyField(Department, null=True, on_delete="CASCADE")
    location = ForeignKeyField(Location, null=True, on_delete="CASCADE")
    kind = CharField(default="")

    @property
    def target_label(self):
        if self.target_type == "all":
            return "全部署・全場所"
        if self.target_type == "department" and self.department:
            return f"部署：{self.department.name}"
        if self.target_type == "location" and self.location:
            return f"場所：{self.location.name}"
        if self.target_type == "kind":
            return f"種類：{LOCATION_KINDS.get(self.kind, self.kind)}"
        return "-"


# ---------------------------------------------------------------- 計画
PLAN_STATUS = {"planned": "予定", "done": "実施済", "cancelled": "中止"}


class Plan(Base):
    round_type = ForeignKeyField(RoundType, backref="plans", on_delete="CASCADE")
    checklist = ForeignKeyField(Checklist, null=True, backref="plans", on_delete="SET NULL")
    department = ForeignKeyField(Department, null=True, on_delete="SET NULL")
    location = ForeignKeyField(Location, null=True, on_delete="SET NULL")
    planned_date = DateField()
    leader = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="led_plans")
    status = CharField(default="planned")
    note = TextField(default="")
    cancel_reason = TextField(default="")
    created_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    created_at = DateTimeField(default=now)

    @property
    def status_label(self):
        return PLAN_STATUS.get(self.status, self.status)

    @property
    def target_label(self):
        parts = []
        if self.department:
            parts.append(self.department.name)
        if self.location:
            parts.append(self.location.name)
        return " / ".join(parts) or "（対象未指定）"

    @property
    def is_missed(self):
        return self.status == "planned" and self.planned_date < dt.date.today()


class PlanMember(Base):
    plan = ForeignKeyField(Plan, backref="members", on_delete="CASCADE")
    user = ForeignKeyField(User, on_delete="CASCADE")


# ---------------------------------------------------------------- ラウンド実施
class Round(Base):
    uuid = CharField(unique=True, default=new_uuid)  # 端末側で採番し、再送時の二重登録を防ぐ
    plan = ForeignKeyField(Plan, null=True, backref="rounds", on_delete="SET NULL")
    checklist_version = ForeignKeyField(ChecklistVersion, backref="rounds")
    round_type = ForeignKeyField(RoundType, backref="rounds")
    department = ForeignKeyField(Department, null=True, on_delete="SET NULL")
    location = ForeignKeyField(Location, null=True, on_delete="SET NULL")
    conducted_on = DateField()
    started_at = DateTimeField(null=True)
    submitted_at = DateTimeField(null=True)
    leader = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    members_text = CharField(default="")
    summary = TextField(default="")
    good_summary = TextField(default="")
    ok_count = IntegerField(default=0)
    ng_count = IntegerField(default=0)
    na_count = IntegerField(default=0)
    compliance = FloatField(null=True)  # 遵守率（%）
    score_avg = FloatField(null=True)  # 段階評価の平均得点（100点換算）
    created_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    created_at = DateTimeField(default=now)

    @property
    def target_label(self):
        parts = []
        if self.department:
            parts.append(self.department.name)
        if self.location:
            parts.append(self.location.name)
        return " / ".join(parts) or "-"


class RoundMember(Base):
    round = ForeignKeyField(Round, backref="member_links", on_delete="CASCADE")
    user = ForeignKeyField(User, on_delete="CASCADE")


RESULT_LABELS = {"ok": "適", "ng": "否", "na": "対象外", "info": "記録", "none": "未回答"}


class Answer(Base):
    round = ForeignKeyField(Round, backref="answers", on_delete="CASCADE")
    item = ForeignKeyField(ChecklistItem, backref="answers")
    value_text = TextField(default="")
    value_num = FloatField(null=True)
    result = CharField(default="none")
    comment = TextField(default="")
    good = BooleanField(default=False)

    @property
    def result_label(self):
        return RESULT_LABELS.get(self.result, self.result)


class GoodPractice(Base):
    round = ForeignKeyField(Round, backref="goods", on_delete="CASCADE")
    answer = ForeignKeyField(Answer, null=True, on_delete="SET NULL")
    department = ForeignKeyField(Department, null=True, on_delete="SET NULL")
    text = TextField()
    shared = BooleanField(default=False)  # 院内共有（委員会レポートに掲載）
    created_at = DateTimeField(default=now)


# ---------------------------------------------------------------- 指摘と改善
FINDING_STATUS = {
    "open": "改善依頼中", "reported": "確認待ち", "returned": "差戻し",
    "closed": "完了", "cancelled": "取消",
}
SEVERITY = {"high": "重大", "mid": "中", "low": "軽微"}


class Finding(Base):
    no = CharField(unique=True)
    round = ForeignKeyField(Round, null=True, backref="findings", on_delete="SET NULL")
    answer = ForeignKeyField(Answer, null=True, on_delete="SET NULL")
    item_code = CharField(default="")
    item_text = TextField(default="")
    round_type = ForeignKeyField(RoundType, backref="findings")
    department = ForeignKeyField(Department, null=True, backref="findings", on_delete="SET NULL")
    location = ForeignKeyField(Location, null=True, on_delete="SET NULL")
    title = CharField()
    detail = TextField(default="")
    severity = CharField(default="mid")
    due_date = DateField(null=True)
    status = CharField(default="open")
    created_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    created_at = DateTimeField(default=now)
    closed_at = DateTimeField(null=True)
    closed_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")

    @property
    def status_label(self):
        return FINDING_STATUS.get(self.status, self.status)

    @property
    def severity_label(self):
        return SEVERITY.get(self.severity, self.severity)

    @property
    def is_overdue(self):
        return (self.status in ("open", "returned", "reported") and self.due_date is not None
                and self.due_date < dt.date.today())


class FindingReport(Base):
    finding = ForeignKeyField(Finding, backref="reports", on_delete="CASCADE")
    content = TextField()
    completed_on = DateField(null=True)
    reported_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    reported_at = DateTimeField(default=now)
    review = CharField(default="pending")  # pending / approved / returned
    review_comment = TextField(default="")
    reviewed_by = ForeignKeyField(User, null=True, on_delete="SET NULL", backref="+")
    reviewed_at = DateTimeField(null=True)


class FindingEvent(Base):
    finding = ForeignKeyField(Finding, backref="events", on_delete="CASCADE")
    at = DateTimeField(default=now)
    user = ForeignKeyField(User, null=True, on_delete="SET NULL")
    action = CharField()
    comment = TextField(default="")


class Photo(Base):
    uuid = CharField(unique=True, default=new_uuid)
    round = ForeignKeyField(Round, null=True, backref="photos", on_delete="CASCADE")
    answer = ForeignKeyField(Answer, null=True, backref="photos", on_delete="CASCADE")
    finding = ForeignKeyField(Finding, null=True, backref="photos", on_delete="CASCADE")
    report = ForeignKeyField(FindingReport, null=True, backref="photos", on_delete="CASCADE")
    filename = CharField()
    mime = CharField(default="image/jpeg")
    size = IntegerField(default=0)
    uploaded_by = ForeignKeyField(User, null=True, on_delete="SET NULL")
    uploaded_at = DateTimeField(default=now)


# ---------------------------------------------------------------- 通知・ログ
class Notification(Base):
    user = ForeignKeyField(User, backref="notifications", on_delete="CASCADE")
    kind = CharField(default="info")
    message = TextField()
    link = CharField(default="")
    dedupe_key = CharField(null=True, unique=True)
    created_at = DateTimeField(default=now)
    read_at = DateTimeField(null=True)


class AuditLog(Base):
    at = DateTimeField(default=now, index=True)
    user = ForeignKeyField(User, null=True, on_delete="SET NULL")
    user_name = CharField(default="")
    action = CharField(index=True)  # view / create / update / delete / login / export ...
    target_type = CharField(default="")
    target_id = CharField(default="")
    detail = TextField(default="")
    ip = CharField(default="")


ALL_MODELS = [
    Setting, Department, Location, RoundType, User, UserTeam, Session,
    Checklist, ChecklistVersion, ChecklistItem, Assignment,
    Plan, PlanMember, Round, RoundMember, Answer, GoodPractice,
    Finding, FindingReport, FindingEvent, Photo, Notification, AuditLog,
]


def init_db(path):
    database = SqliteDatabase(str(path), pragmas={
        "journal_mode": "wal", "foreign_keys": 1, "busy_timeout": 5000,
        "cache_size": -8000, "synchronous": 1,
    }, check_same_thread=False)
    db.initialize(database)
    db.connect(reuse_if_open=True)
    db.create_tables(ALL_MODELS, safe=True)
    migrate_add_columns(database)
    return database


def migrate_add_columns(database):
    """簡易マイグレーション：モデルに追加されたカラムが既存の DB に無ければ追加する。

    バージョンアップで新しい項目（カラム）を増やしても、既存の DB・古いバックアップから復元した DB で
    そのまま動くようにするためのもの。新しく追加するフィールドには必ず null=True か default を付けること。
    カラムの削除・型変更は行わない。
    """
    from playhouse.migrate import SqliteMigrator, migrate
    migrator = SqliteMigrator(database)
    ops = []
    for model in ALL_MODELS:
        table = model._meta.table_name
        existing = {c.name for c in database.get_columns(table)}
        for field in model._meta.sorted_fields:
            if field.column_name in existing:
                continue
            if not field.null and field.default is None:
                print(f"[MedRound] migrate: {table}.{field.column_name} に既定値が無いため追加できません")
                continue
            ops.append(migrator.add_column(table, field.column_name, field))
    if ops:
        with database.atomic():
            migrate(*ops)
        print(f"[MedRound] migrate: {len(ops)} 個のカラムを追加しました")
