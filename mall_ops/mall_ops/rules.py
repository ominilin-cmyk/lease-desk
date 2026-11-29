"""Date and rule validation. This module does not post invoices or calculate rent."""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation


class RuleError(ValueError):
    pass


def as_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def number(value):
    try:
        result = Decimal(str(value or 0))
    except InvalidOperation:
        raise RuleError("金额、面积和比例必须是有效数字")
    if not result.is_finite():
        raise RuleError("数字不能为无穷大或空值")
    return result


def shift_months(day, months):
    value = day.year * 12 + day.month - 1 + int(months)
    year, month = divmod(value, 12)
    month += 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def overlap(a, b, c, d):
    return a <= d and c <= b


def reduction_window(row, lease):
    """Inclusive dates. Missing event is unresolved, never treated as zero rent."""
    kind = row.get("start_basis") or "固定日期"
    if kind == "固定日期":
        start, end = as_date(row.get("start_date")), as_date(row.get("end_date"))
        if not start or not end:
            raise RuleError("固定日期减免必须填写开始日和结束日")
    else:
        key = {"实际交付日": "handover_date", "实际开业日": "opening_date", "租期开始日": "lease_start"}.get(kind)
        if not key:
            raise RuleError("不支持的减免起算方式")
        duration = int(row.get("duration") or 0)
        if duration <= 0:
            raise RuleError("事件起算的减免时长必须大于零")
        unit = row.get("duration_unit")
        if unit not in ("天", "日历月"):
            raise RuleError("请选择减免时长单位：天或日历月")
        event = as_date(lease.get(key))
        if not event:
            return None, None
        start = event + timedelta(days=0 if int(row.get("include_event_day", 1)) else 1)
        if unit == "天":
            end = start + timedelta(days=duration - 1)
        else:
            end = shift_months(start, duration) - timedelta(days=1)
    if end < start:
        raise RuleError("减免结束日不能早于开始日")
    return start, end


def first_payment(row, lease):
    anchor = as_date(row.get("cycle_anchor"))
    if not anchor:
        raise RuleError("交租规则必须填写首个付款周期开始日")
    months = {"月付": 1, "双月付": 2, "季付": 3, "半年付": 6, "年付": 12}.get(row.get("payment_cycle"))
    if not months:
        raise RuleError("请选择付款周期")
    period_end = shift_months(anchor, months) - timedelta(days=1)
    if lease.get("lease_end"):
        period_end = min(period_end, as_date(lease["lease_end"]))
    mode = row.get("due_basis")
    days = int(row.get("due_days") or 0)
    if days < 0:
        raise RuleError("提前或延后天数不能小于零")
    if mode == "期初前N天":
        due = anchor - timedelta(days=days)
    elif mode == "期末后N天":
        due = period_end + timedelta(days=days)
    elif mode == "指定月份固定日":
        day = int(row.get("due_day") or 0)
        if not 1 <= day <= 31:
            raise RuleError("固定交租日必须在1至31之间")
        target = shift_months(anchor.replace(day=1), int(row.get("due_month_offset") or 0))
        last = monthrange(target.year, target.month)[1]
        if day > last and row.get("short_month_policy") == "报错等待确认":
            raise RuleError("本期月份不存在该交租日，请修改规则或选择取当月最后一天")
        due = target.replace(day=min(day, last))
    else:
        raise RuleError("请选择付款截止日算法")
    if row.get("first_due_override"):
        due = as_date(row["first_due_override"])
    elif row.get("first_due_terms"):
        return period_end, None, None
    notice_days = int(row.get("notice_days") or 0)
    if notice_days < 0:
        raise RuleError("通知提前天数不能小于零")
    return period_end, due, due - timedelta(days=notice_days)


def validate_lease(data, submitting=False):
    start, end = as_date(data.get("lease_start")), as_date(data.get("lease_end"))
    if not start or not end or end < start:
        raise RuleError("请填写有效租期，结束日不能早于开始日")
    warnings = []
    units = data.get("units") or []
    if not units:
        raise RuleError("请至少添加一个铺位")
    seen = set()
    for row in units:
        if row.get("unit") in seen:
            raise RuleError("同一合同中不能重复添加相同铺位")
        seen.add(row.get("unit"))
        if number(row.get("leased_area")) <= 0:
            raise RuleError("每个铺位的合同计租面积必须大于零")
    data["total_area"] = float(sum(number(r.get("leased_area")) for r in units))
    if number(data.get("deposit_amount")) < 0:
        raise RuleError("约定押金不能小于零")
    charges = data.get("charge_rules") or []
    if not charges:
        raise RuleError("请至少添加一条收费标准")
    intervals = {}
    for row in charges:
        label = row.get("charge_label")
        if not label:
            raise RuleError("收费标准必须填写费用名称")
        a, b = as_date(row.get("effective_from")), as_date(row.get("effective_to"))
        if not a or not b or b < a or a < start or b > end:
            raise RuleError(f"{label}：收费起止日必须在合同租期内且顺序正确")
        if number(row.get("rate")) < 0 or (not number(row.get("rate")) and not row.get("explicit_zero")):
            raise RuleError(f"{label}：价格必须大于零；免租请在减免规则中录入")
        if row.get("pricing_basis") != "固定月额" and number(row.get("charge_area")) <= 0:
            raise RuleError(f"{label}：按面积计价必须填写大于零的计费面积")
        if row.get("pricing_basis") not in ("固定月额", "元/平方米/月", "元/平方米/日"):
            raise RuleError(f"{label}：请选择计价方式")
        if not row.get("proration"):
            raise RuleError(f"{label}：请选择不足期折算口径")
        if row.get("period_mode") == "合同锚定月" and not 1 <= int(row.get("period_day") or 0) <= 31:
            raise RuleError(f"{label}：合同锚定月需要填写1至31之间的起始日")
        for x, y in intervals.setdefault(label, []):
            if overlap(a, b, x, y):
                raise RuleError(f"{label}：收费阶段日期重叠，请调整为不重叠区间")
        intervals[label].append((a, b))
    for label, windows in intervals.items():
        windows.sort()
        if windows[0][0] > start or windows[-1][1] < end:
            warnings.append(f"{label}未覆盖完整租期，请确认是否为约定的收费起止日")
        if any(windows[i][0] > windows[i-1][1] + timedelta(days=1) for i in range(1, len(windows))):
            warnings.append(f"{label}的收费阶段之间存在空档，请核对")
    reductions = {}
    conditional_labels = set()
    unresolved = False
    for row in data.get("concessions") or []:
        label = row.get("charge_label")
        if label not in intervals:
            raise RuleError("减免适用费用必须与收费标准中的费用名称完全一致")
        kind = row.get("reduction_type")
        if kind == "按比例减免" and not 0 < number(row.get("reduction_percent")) <= 100:
            raise RuleError("减免比例须大于0且不超过100；减半填50")
        if kind == "定额减免" and number(row.get("reduction_amount")) <= 0:
            raise RuleError("定额减免金额必须大于零")
        if kind not in ("全免", "按比例减免", "定额减免"):
            raise RuleError("请选择减免方式")
        if row.get("start_basis") == "当期项目开业率":
            if (kind != "全免" or row.get("condition_operator") not in ("<","≤") or
                    not 0 < number(row.get("condition_threshold")) <= 100):
                raise RuleError("按当期开业率全免时须核对比较符和百分比阈值")
            if label in conditional_labels:
                raise RuleError(f"{label}有多条开业率约定，请先核对适用范围")
            conditional_labels.add(label)
            row.update(resolved_from=None,resolved_to=None,resolution_status="按合同执行，有确认文件按文件核定")
            continue
        if kind == "定额减免" and row.get("amount_basis") not in ("每收费期", "整个减免区间合计"):
            raise RuleError("定额减免需要明确金额是每期还是整个区间合计")
        a, b = reduction_window(row, data)
        row["resolved_from"], row["resolved_to"] = a, b
        row["resolution_status"] = "已计算" if a else "等待事件日期"
        if a is None:
            unresolved = True
            warnings.append(f"{label}减免等待{row.get('start_basis')}，不会自动生效")
            continue
        if a < start or b > end:
            raise RuleError(f"{label}：减免区间超出租期，请确认日期或时长")
        before_charging = kind=="全免" and b < min(x for x,y in intervals[label])
        if not before_charging and not any(overlap(a, b, x, y) for x, y in intervals[label]):
            raise RuleError(f"{label}：减免区间没有对应收费期间")
        for x, y in reductions.setdefault(label, []):
            if overlap(a, b, x, y):
                raise RuleError(f"{label}：减免区间重叠，第一版须拆分为无重叠规则")
        reductions[label].append((a, b))
    paid = set()
    for row in data.get("payment_rules") or []:
        label = row.get("charge_label")
        if label not in intervals:
            raise RuleError("交租规则的费用名称必须与收费标准一致")
        if label in paid:
            raise RuleError(f"{label}只能有一条交租规则，避免重复出单")
        paid.add(label)
        anchor = as_date(row.get("cycle_anchor"))
        if not anchor or not start <= anchor <= end:
            raise RuleError(f"{label}：首个付款周期开始日必须在租期内")
        if anchor != intervals[label][0][0]:
            raise RuleError(f"{label}：首个付款周期开始日须等于该费用最早收费日，避免漏收")
        last, due, notice = first_payment(row, data)
        if not due and submitting:
            raise RuleError(f"{label}首期付款有特殊约定，请核定并填写首期特殊付款日期")
        row["first_period_end"], row["first_due_date"], row["first_notice_date"] = last, due, notice
    missing = set(intervals) - paid
    if missing:
        warnings.append("尚未配置交租规则：" + "、".join(sorted(missing)))
    if submitting:
        if missing:
            raise RuleError("提交前必须为每种费用配置交租规则")
        if unresolved:
            raise RuleError("提交前必须确认用于减免计算的事件日期；可先保存草稿")
        if not data.get("contract_file"):
            raise RuleError("提交前请上传合同原件")
        if not int(data.get("terms_confirmed") or 0):
            raise RuleError("提交前请勾选已核对合同原文与计费规则")
    data["rule_check"] = "\n".join(warnings) if warnings else "日期与规则校验通过；合同确认后可生成待核对应付计划。"
    return data
