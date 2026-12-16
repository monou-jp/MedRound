# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""病院ごとの運用設定（DBの Setting テーブルに保存）

数値の初期値はあくまでサンプル。各病院の規程・委員会決定に合わせて設定画面で変更する。
"""
from .models import Setting

# key: (初期値, ラベル, 説明, 種別, サンプル値か)
DEFAULTS = {
    "hospital_name": ("サンプル病院", "病院名", "帳票の見出しに表示します", "text", False),
    "base_url": ("", "院内サーバのURL",
                 "QRコードに埋め込むURL（例: http://192.168.1.10:8080）。空欄のときはアクセス中のURLを使います", "text", False),
    "fiscal_start_month": ("4", "年度開始月", "年間計画・集計の年度の区切り", "int", False),
    "due_days_high": ("7", "改善期限の目安（重大）", "指摘作成時の期限の初期値（日数）", "int", True),
    "due_days_mid": ("14", "改善期限の目安（中）", "同上", "int", True),
    "due_days_low": ("30", "改善期限の目安（軽微）", "同上", "int", True),
    "remind_days_before": ("3", "リマインド（何日前）", "ラウンド予定日・改善期限の何日前に通知するか", "int", False),
    "compliance_target": ("90", "目標遵守率（%）", "グラフ・帳票に目標線として表示します", "int", True),
    "scale_pass_ratio": ("60", "段階評価の合格ライン（%）",
                         "項目で合格値を指定しない場合、最大値に対するこの割合以上を「適」とみなします", "int", True),
    "repeat_threshold": ("3", "繰り返し指摘の判定回数", "同じ部署・同じ項目でこの回数以上の不適合を「繰り返し」とします", "int", True),
    "repeat_window_months": ("12", "繰り返し判定の対象期間（月）", "直近何か月を対象に数えるか", "int", True),
    "photo_max_px": ("1600", "写真の最大辺（px）", "端末側で縮小してから送信します（通信量と容量の節約）", "int", False),
    "dept_can_view_all_rounds": ("0", "部署責任者が他部署のラウンド結果を見られる",
                                 "1=見られる / 0=自部署のみ", "bool", False),
    "auto_backup": ("1", "自動バックアップ", "1=1日1回、起動中のサーバが自動でバックアップを作成", "bool", False),
    "backup_keep": ("14", "バックアップ保持世代数", "これより古い自動バックアップは削除します", "int", False),
    "smtp_enabled": ("0", "メール通知（院内SMTP）", "1=有効。院内のメールサーバに限って使用してください", "bool", False),
    "smtp_host": ("", "SMTPサーバ", "", "text", False),
    "smtp_port": ("25", "SMTPポート", "", "int", False),
    "smtp_from": ("", "送信元アドレス", "", "text", False),
    "smtp_user": ("", "SMTPユーザー（任意）", "", "text", False),
    "smtp_password": ("", "SMTPパスワード（任意）", "", "password", False),
    "smtp_starttls": ("0", "STARTTLSを使う", "", "bool", False),
    "api_key": ("", "連携APIキー",
                "委員会運営システム等から /api/v1/ を呼ぶときの X-API-Key。空欄なら無効（ログイン中の閲覧権限者のみ）", "password", False),
    "feedback_footer": ("ご協力ありがとうございました。改善報告は期限までにシステムから登録してください。",
                        "フィードバック票の結び文", "部署向けフィードバック票の末尾に印字します", "textarea", False),
}

# 整数設定の許容範囲（範囲外の値は保存しない。年度開始月などが壊れると全画面が表示できなくなるため）
INT_RANGES = {
    "fiscal_start_month": (1, 12),
    "due_days_high": (0, 3650), "due_days_mid": (0, 3650), "due_days_low": (0, 3650),
    "remind_days_before": (0, 365),
    "compliance_target": (0, 100), "scale_pass_ratio": (0, 100),
    "repeat_threshold": (1, 1000), "repeat_window_months": (1, 120),
    "photo_max_px": (320, 8000), "backup_keep": (1, 3650), "smtp_port": (1, 65535),
}

# 公開デモ（MEDROUND_DEMO=1）では変更させない設定
DEMO_LOCKED = {"base_url", "smtp_enabled", "smtp_host", "smtp_port", "smtp_from", "smtp_user", "smtp_password",
               "smtp_starttls", "api_key", "auto_backup", "backup_keep"}

_cache = {}


def get(key, default=None):
    if key in _cache:
        return _cache[key]
    row = Setting.get_or_none(Setting.key == key)
    if row is not None:
        val = row.value
    elif key in DEFAULTS:
        val = DEFAULTS[key][0]
    else:
        val = default
    _cache[key] = val
    return val


def get_int(key, default=0):
    try:
        return int(get(key, default))
    except (TypeError, ValueError):
        return default


def get_bool(key):
    return str(get(key, "0")) in ("1", "true", "on", "yes")


def set(key, value):  # noqa: A001
    Setting.insert(key=key, value=str(value)).on_conflict_replace().execute()
    _cache.pop(key, None)


def clear_cache():
    _cache.clear()


def all_items():
    out = []
    for key, (default, label, desc, kind, sample) in DEFAULTS.items():
        out.append({"key": key, "value": get(key), "default": default, "label": label,
                    "desc": desc, "kind": kind, "sample": sample})
    return out
