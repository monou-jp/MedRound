# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""回答の判定と、ラウンド単位の遵守率・評価点の算出

- 遵守率 = 適 ÷ (適 + 否) × 100。「対象外」「記録（自由記述等）」は分母に含めない
- 評価点 = 段階評価項目の (評価値 ÷ 最大値 × 100) の平均
"""
import math

from .. import settings


def scale_pass_value(item):
    if item.pass_value:
        return item.pass_value
    ratio = settings.get_int("scale_pass_ratio", 60)
    return max(1, math.ceil(item.scale_max * ratio / 100))


def evaluate(item, value, na=False):
    """value は文字列。戻り値: (result, value_num, value_text)"""
    value = "" if value is None else str(value).strip()
    if na:
        return "na", None, value
    t = item.eval_type
    if t == "yesno":
        if value in ("ok", "1", "適", "yes", "true", "○"):
            return "ok", 1.0, ""
        if value in ("ng", "0", "否", "no", "false", "×"):
            return "ng", 0.0, ""
        return "none", None, ""
    if t == "scale":
        try:
            v = int(float(value))
        except ValueError:
            return "none", None, ""
        v = max(1, min(item.scale_max, v))
        return ("ok" if v >= scale_pass_value(item) else "ng"), float(v), ""
    if t == "number":
        try:
            v = float(value)
        except ValueError:
            return "none", None, ""
        if item.num_min is None and item.num_max is None:
            return "info", v, ""
        ok = (item.num_min is None or v >= item.num_min) and (item.num_max is None or v <= item.num_max)
        return ("ok" if ok else "ng"), v, ""
    # text
    return ("info" if value else "none"), None, value


def round_stats(answers):
    ok = sum(1 for a in answers if a.result == "ok")
    ng = sum(1 for a in answers if a.result == "ng")
    na = sum(1 for a in answers if a.result == "na")
    compliance = round(ok / (ok + ng) * 100, 1) if (ok + ng) else None
    scores = [a.value_num / a.item.scale_max * 100 for a in answers
              if a.item.eval_type == "scale" and a.value_num is not None and a.result != "na"]
    score = round(sum(scores) / len(scores), 1) if scores else None
    return ok, ng, na, compliance, score


def display_value(answer):
    item = answer.item
    if answer.result == "na":
        return "対象外"
    if item.eval_type == "yesno":
        return {"ok": "適", "ng": "否"}.get(answer.result, "")
    if item.eval_type == "scale":
        return f"{int(answer.value_num)} / {item.scale_max}" if answer.value_num is not None else ""
    if item.eval_type == "number":
        if answer.value_num is None:
            return ""
        v = answer.value_num
        s = str(int(v)) if v == int(v) else f"{v:g}"
        return s + (item.unit or "")
    return answer.value_text
