"""Pure presentation functions for the two desktop modes."""
import json

from .cases import AIR, RULES

SCENES = dict(zip((f"AIR-{i:02d}" for i in range(1, 9)), (
    "完整小时", "部分缺失", "无记录", "未填站点", "未填小时", "最早小时", "最晚小时", "超出时段")))
RESULT = {"pass": "通过", "fail": "失败", "error": "异常", "cancelled": "取消", "skipped": "跳过"}
REASONS = {"no_contract": "接口未绑定合同", "contract_pending": "请先批准合同",
           "case_pending": "请核对后逐条确认", "unknown_expectation": "缺少预期，需修订合同",
           "incomplete_observations": "样本信息缺失", None: "可执行"}
ERRORS = {"draft_first": "请先从接口目录创建审核单", "import_first": "请重新导入样本后创建审核单",
          "approve_contract_first": "请先阅读并批准合同", "no_reviewed_cases": "请先逐条确认用例",
          "blocked_case": "此条不可执行，请检查绑定和预期", "preview_first": "请先选择一条用例预览",
          "rejected_entries": "批次含拒绝记录，请改用空气站样本", "stale_sheet": "审核单已变化，请重新导入",
          "increase_contract_version": "已使用第二版，请重新导入再选择其他修订",
          "fixture_changed": "内置样本已变化，请核对源码"}
FIELDS = {"total": "记录数 total", "data": "数据", "missing": "有缺失", "code": "提示码",
          "stationId": "站点", "hour": "小时", "http_status": "HTTP 状态"}
VALUES = {"integer": "整数", "array": "列表", "boolean": "布尔值", "string": "文本",
          "MISSING_STATION": "缺少站点", "MISSING_HOUR": "缺少小时", "INVALID_HOUR": "小时无效",
          "missing": "未返回", "null": "空值"}
DIMS = {"query": "查询参数", "request_body": "请求内容", "observed_status": "状态码", "response": "返回结构"}


def pretty(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def value(item):
    if item is None:
        return "未知"
    if isinstance(item, bool):
        return "是" if item else "否"
    if isinstance(item, dict):
        if "value" in item:
            return value(item["value"]) if item["value"] is not None else "空值"
        if "length" in item:
            return f"列表（{item['length']} 项）"
        return value(item.get("type"))
    if isinstance(item, list):
        return f"列表（{len(item)} 项）"
    return VALUES.get(item, str(item))


def pairs(fields):
    return "，".join(f"{FIELDS.get(k, k)}={value(v)}" for k, v in fields.items()) if fields else "未提供"


def expected(row):
    spec = row.get("expected")
    if not spec:
        return "未定义"
    kind = "字段类型" if row.get("assertion_kind") == "status_types" else "字段值"
    return f"HTTP {value(spec.get('status'))}，{kind} {pairs(spec.get('fields'))}"


def scene(key):
    return SCENES.get(key, "未绑定接口")


def counts(data, pro):
    return "   ".join(f"{k if pro else RESULT[k]} {value(data['counts'].get(k))}" for k in RESULT)


def imports(data):
    c = data["imports"][0]["counts"]
    line = "    ".join(f"{label} {value(c.get(k))}" for k, label in (
        ("total", "记录"), ("accepted", "成功"), ("incomplete", "缺失"), ("rejected", "拒绝")))
    return line + ("。请改用空气站样本。" if data["rejected"] else "。请到接口目录创建审核单。")


def directory(data):
    rows = []
    for item in data["endpoints"]:
        conflicts = "、".join(DIMS.get(k, k) for k in item["conflicts"]) or "无"
        missing = sum(o["state"] == "incomplete" for v in item["variants"] for o in v["observations"])
        state = "未绑定" if item["endpoint_id"] != AIR else ("信息缺失" if missing else "可用")
        rows.append((item["endpoint_id"], item["count"], missing, state, conflicts))
    reasons = {"missing_request": "缺少请求", "missing_url": "缺少地址"}
    details = [reasons.get(r["reason"], "记录不完整") for r in data["rejected"]]
    return ("接口", "记录", "缺失", "合同绑定", "冲突项"), rows, (
        "拒绝原因   " + "、".join(details) if details else "未绑定的接口只能查看。冲突表示样本中同一接口的结构或状态不一致。")


def status(case):
    return {"reviewed": "已确认", "draft": "待确认", "blocked": "不可执行"}[case["review_status"]]


def review(view, selected):
    contract = view["contract"]
    rows, details = [], []
    for case in view["cases"]:
        key = case["case_id"]
        rows.append((key, scene(key), status(case), REASONS[case["blocked_by"]]))
        if not selected or key == selected:
            details.append(f"{key}  {scene(key)}   ·   {case['endpoint_id']}\n"
                           f"输入   {pairs(case['inputs'])}\n预期   {expected(case)}")
    state = "已批准" if view["contract_status"] == "approved" else "待审核"
    info = (f"合同 V{contract['version']}  {state}    {contract['method']} {contract['route']}    "
            f"站点 {contract['stationId']}    小时范围 {contract['hours'][0]} 至 {contract['hours'][1]}")
    return ("用例编号", "场景", "状态", "原因或下一步"), rows, info + "\n\n" + "\n\n".join(details)


def suggestions(data):
    source = "建议被拒绝，已回退到原有规则" if data["rejected"] else "来源为本机模拟提供者"
    rows = [(scene(RULES[c["rule"]][0]),
             "、".join(FIELDS.get(k, k) for k in c["fields"])) for c in data["candidates"]]
    return ("建议场景", "建议检查的字段"), rows, source + "。仅供参考，请返回合同逐条审核。"


def comparison(row):
    checks = row.get("checks") or []
    actual = pairs({c["field"]: c.get("actual") for c in checks}) if checks else "无观测结果"
    reasons = {"pass": "检查通过", "error": "执行异常，请检查本地环境后重试",
               "cancelled": "已取消，可手动重试", "skipped": "前序取消，本条未执行"}
    if row["outcome"] == "fail":
        spec = row["expected"]
        wanted = {"http_status": spec["status"], **spec["fields"]}
        differences = [f"{FIELDS.get(c['field'], c['field'])} 预期 {value(wanted.get(c['field']))}，"
                       f"实际 {value(c.get('actual'))}" for c in checks if c["passed"] is False]
        reason = ("；".join(differences) or "断言不一致") + "。请核对合同预期"
    else:
        reason = reasons[row["outcome"]]
    if row.get("cleanup_unconfirmed"):
        reason += "。资源清理未确认"
    return expected(row), actual, reason


def report(data):
    rows, details = [], []
    for row in data["results"]:
        key = row["case_id"]
        result = RESULT[row["outcome"]]
        wanted, actual, reason = comparison(row)
        rows.append((key, scene(key), result, reason))
        details.append((row["outcome"] == "pass",
                        f"{key}  {scene(key)}   ·   {result}\n预期   {wanted}\n实际   {actual}\n说明   {reason}"))
    return ("用例编号", "场景", "结果", "说明与下一步"), rows, "\n\n".join(
        text for _, text in sorted(details, key=lambda item: item[0]))
