#!/usr/bin/env python3
"""finsight compute · 计算层(纯函数,零网络零LLM)

v2 分层:fetch 管取数,compute 管一切计算,render/read 管呈现。
本文件由 read.py 计算函数整体迁移(行为不变)+ v2 新增矩阵/衍生/估值模块。

    from compute import build_report   # fetch JSON -> 报告 JSON(供 render/read)
    from compute import build_calc     # 旧速读卡计算(兼容入口)
"""
from fetch import CN_NAMES, MAPPING  # noqa: F401  (render 层共用)

# 流量字段(累计披露,需差分成单季) —— 旧 build_calc 口径,保持行为不变
FLOW_FIELDS = [
    "revenue", "operate_cost", "parent_netprofit", "deduct_netprofit", "netprofit",
    "sales_cash", "operate_cash_net", "capex_cash", "research_expense",
]
# 时点字段(资产负债表,永不差分) —— 旧 build_calc 口径
SNAPSHOT_FIELDS = [
    "monetary_funds", "short_loan", "noncurrent_liab_1y", "long_loan", "accounts_rece",
    "inventory", "contract_liab", "contract_asset", "cip", "fixed_asset",
    "notes_accounts_payable", "note_payable", "unassign_profit", "capital_reserve",
    "share_capital", "total_assets", "total_liabilities", "parent_equity",
    "total_current_assets", "total_current_liab", "goodwill",
]
# 现金流量表内的时点行(期末=本期报告原值,期初=上季末)——v2.2 起永不差分
CCE_SNAPSHOT_KEYS = {"begin_cce", "end_cce"}


def q_label(period: str) -> str:
    """'2026-09-30' -> '2026Q3'"""
    y, m = period.split("-")[0], int(period.split("-")[1])
    return f"{y}Q{(m - 1) // 3 + 1}"


def sub(a, b):
    return round(a - b, 4) if a is not None and b is not None else None


def ratio(a, b, pct=False):
    if a is None or b in (None, 0):
        return None
    v = a / b
    return round(v * 100, 2) if pct else round(v, 4)


def diff_single_quarters(rows: list, fields: list) -> dict:
    """累计口径差分成单季。rows 按 REPORT_DATE 倒序(最新在前)。"""
    rows = [r for r in rows if r.get("period")]
    quarters = {}  # qlabel -> {field: 单季值}
    for i, r in enumerate(rows):
        m = int(r["period"].split("-")[1])
        if m == 3:  # Q1 累计即单季
            quarters[q_label(r["period"])] = {f: r.get(f) for f in fields}
        elif i + 1 < len(rows):
            prev = rows[i + 1]
            quarters[q_label(r["period"])] = {
                f: sub(r.get(f), prev.get(f)) for f in fields
            }
    return quarters


def yoy_series(quarters: dict, field: str, n=4) -> list:
    """近 n 个单季的值与同比(需去年同季存在)。"""
    labels = sorted(quarters.keys(), reverse=True)[:n]
    out = []
    for lb in labels:
        y, q = lb[:4], lb[-1]
        prev_lb = f"{int(y) - 1}Q{q}"
        cur, prev = quarters[lb].get(field), quarters.get(prev_lb, {}).get(field)
        out.append({
            "quarter": lb,
            "value": cur,
            "yoy_pct": ratio(sub(cur, prev), abs(prev), pct=True) if cur is not None and prev not in (None, 0) else None,
        })
    return out


def qoq_pct(quarters: dict, field: str) -> dict:
    """最新单季环比(相对上一单季)。"""
    labels = sorted(quarters.keys(), reverse=True)
    if len(labels) < 2:
        return {}
    cur, prev = quarters[labels[0]].get(field), quarters[labels[1]].get(field)
    return {"quarter": labels[0], "value": cur, "prev": prev,
            "qoq_pct": ratio(sub(cur, prev), abs(prev), pct=True) if cur is not None and prev not in (None, 0) else None}


def gm_series(quarters: dict, n=4) -> list:
    """单季毛利率序列(必须单季差分后算,累计口径会失真)。"""
    out = []
    for item in yoy_series(quarters, "revenue", n):
        q = quarters[item["quarter"]]
        gm = ratio(sub(q.get("revenue"), q.get("operate_cost")), q.get("revenue"), pct=True)
        out.append({"quarter": item["quarter"], "gm_pct": gm})
    return out


def balance_deriv(bal_rows: list) -> dict:
    """资产负债表衍生比率(最新期)。"""
    if not bal_rows:
        return {}
    b = bal_rows[0]
    short_debt = (b.get("short_loan") or 0) + (b.get("noncurrent_liab_1y") or 0) or None
    int_debt = (short_debt or 0) + (b.get("long_loan") or 0) or None
    return {
        "period": b["period"],
        "short_debt": round(short_debt, 4) if short_debt else None,
        "interest_bearing_debt": round(int_debt, 4) if int_debt else None,
        "cash_short_debt_cover": ratio(b.get("monetary_funds"), short_debt),
        "int_debt_ratio_pct": ratio(int_debt, b.get("total_assets"), pct=True),
        "debt_asset_ratio_pct": ratio(b.get("total_liabilities"), b.get("total_assets"), pct=True),
        "current_ratio": ratio(b.get("total_current_assets"), b.get("total_current_liab")),
        # 速动口径与同花顺 F10 对齐:流动资产 - 存货 - 合同资产 - 预付款(造船/工程类后两项是锁死资产)
        "quick_ratio": ratio(
            sub(sub(sub(b.get("total_current_assets"), b.get("inventory")),
                    b.get("contract_asset")), b.get("prepayment")),
            b.get("total_current_liab")),
        "goodwill": b.get("goodwill"),
        "cip_to_fixed_pct": ratio(b.get("cip"), b.get("fixed_asset"), pct=True),
    }


def incremental_analysis(bal_rows: list) -> dict:
    """增量资产负债表拆解:最新期 vs 最近年报期(12-31,即"年初");无年报期则退化用最老期。"""
    if len(bal_rows) < 2:
        return {}
    new = bal_rows[0]
    annual = [r for r in bal_rows[1:] if r["period"].endswith("-12-31")]
    old = annual[0] if annual else bal_rows[-1]
    fields = [f for f in SNAPSHOT_FIELDS if f not in ("total_assets", "total_liabilities", "parent_equity")]
    asset_side, liab_side = {}, {}
    for f in fields:
        d = sub(new.get(f), old.get(f))
        if d is None:
            continue
        if f in ("unassign_profit", "capital_reserve", "share_capital"):
            continue  # 权益侧单独算
        (liab_side if f in ("short_loan", "noncurrent_liab_1y", "long_loan", "notes_accounts_payable",
                            "note_payable", "other_payable", "contract_liab", "lease_liab",
                            "total_current_liab") else asset_side)[f] = d
    d_assets = sub(new.get("total_assets"), old.get("total_assets"))
    d_liab = sub(new.get("total_liabilities"), old.get("total_liabilities"))
    d_equity = sub(new.get("parent_equity"), old.get("parent_equity"))
    d_int = sub(sub((new.get("short_loan") or 0) + (new.get("noncurrent_liab_1y") or 0) + (new.get("long_loan") or 0),
                    (old.get("short_loan") or 0) + (old.get("noncurrent_liab_1y") or 0) + (old.get("long_loan") or 0)), 0)
    top = lambda d, n=6: dict(sorted(d.items(), key=lambda kv: abs(kv[1] or 0), reverse=True)[:n])
    return {
        "from_period": old["period"], "to_period": new["period"],
        "delta_assets": d_assets, "delta_liabilities": d_liab, "delta_equity": d_equity,
        "asset_side_top": top(asset_side), "liab_side_top": top(liab_side),
        # v2.2:全量增量两侧(分型/排雷引擎用;top6截断曾把小应收截成"0.00/--"伪值)
        "asset_side": asset_side, "liab_side": liab_side,
        "equity_side": {"利润与储备": sub(new.get("unassign_profit"), old.get("unassign_profit")),
                        "资本公积": sub(new.get("capital_reserve"), old.get("capital_reserve")),
                        "股本": sub(new.get("share_capital"), old.get("share_capital"))},
        "liab_increment_int_debt_pct": ratio(d_int, d_liab, pct=True) if d_liab and d_liab > 0 else None,
    }


def placement_detect(bal_rows: list) -> list:
    """定增/股权融资探测:逐期 Δ资本公积 与 Δ股本(techniques.md 手法三)。"""
    events = []
    for i in range(len(bal_rows) - 1):
        new, old = bal_rows[i], bal_rows[i + 1]
        d_res, d_cap = sub(new.get("capital_reserve"), old.get("capital_reserve")), sub(new.get("share_capital"), old.get("share_capital"))
        if d_res and d_res > 0.5 and d_cap and d_cap > 0:  # 阈值:公积增>0.5亿且股本增
            price = round((d_res + d_cap) / d_cap, 2)  # 元/股(亿元/亿股)
            nav = ratio(new.get("parent_equity"), new.get("share_capital")) or 0
            events.append({"period": new["period"], "raise_yi": round(d_res + d_cap, 2),
                           "new_shares_yi": round(d_cap, 4), "issue_price": price,
                           "premium_to_nav": round(price / nav, 1) if nav else None})
    return events


def stress_decompress(bal: list, npc_ratio, operate_net, incremental: dict) -> dict:
    """难看解压器:现金覆盖<1×或资产负债率>70%时,用三证据判定难看性质(SKILL.md §四)。
    e1 造血=累计经营净额>0且净现比>1;e2 需求拉动=合同负债年内上升;e3 产业链输血=负债增量有息占比<50%。"""
    if not bal:
        return {}
    b0 = bal[0]
    cover = ratio(b0.get("monetary_funds"),
                  (b0.get("short_loan") or 0) + (b0.get("noncurrent_liab_1y") or 0) or None)
    dar = ratio(b0.get("total_liabilities"), b0.get("total_assets"), pct=True)
    triggered = (cover is not None and cover < 1) or (dar is not None and dar > 70)
    if not triggered:
        return {"triggered": False}
    annual = [r for r in bal[1:] if r["period"].endswith("-12-31")]
    old = annual[0] if annual else bal[-1]
    cl_delta = sub(b0.get("contract_liab"), old.get("contract_liab"))
    int_pct = incremental.get("liab_increment_int_debt_pct") if (incremental.get("delta_liabilities") or 0) > 0 else None
    e1 = (operate_net is not None and operate_net > 0) and (npc_ratio is not None and npc_ratio > 1)
    e2 = cl_delta is not None and cl_delta > 0
    e3 = int_pct is not None and int_pct < 50
    n_ok = sum([e1, e2, e3])
    kind = "扩张性难看" if n_ok == 3 else ("衰退性难看" if n_ok <= 1 else "混合/待证")
    return {
        "triggered": True, "kind": kind, "evidence": {
            "造血(经营净额>0且净现比>1)": e1,
            "需求拉动(合同负债年内上升)": e2,
            "产业链输血(负债增量有息占比<50%)": e3,
        }, "contract_liab_delta": cl_delta, "verdict_note":
        "三证齐备=为未来难看(产能弹性);≤1证=为生存难看" if triggered else "",
    }


def phase_typing(capex_vs_ocf, incremental: dict) -> dict:
    """投入期/收获期分型:资本开支/经营净额 × 钱去哪了(增量资产:产能 vs 应收)。
    v2.2:取全量增量侧(asset_side),不再用 top6 截断版——小应收被截断会伪装成 0.00。"""
    a = incremental.get("asset_side") or incremental.get("asset_side_top") or {}
    to_capacity = round((a.get("cip") or 0) + (a.get("fixed_asset") or 0), 2)
    to_rece = round((a.get("accounts_rece") or 0), 2)
    if capex_vs_ocf is not None and capex_vs_ocf > 1:
        phase = "投入期(钱→产能)" if to_capacity > to_rece else "垫资续命期(钱→应收)"
    elif capex_vs_ocf is not None and capex_vs_ocf > 0.5:
        phase = "收获期+中期扩产"
    else:
        phase = "收获期(当期兑现)"
    return {
        "phase": phase, "capex_vs_ocf": capex_vs_ocf,
        "increment_to_capacity": to_capacity, "increment_to_receivable": to_rece,
    }


def build_calc(doc: dict) -> dict:
    inc_q = diff_single_quarters(doc.get("income", []), FLOW_FIELDS)
    cf_q = diff_single_quarters(doc.get("cashflow", []), FLOW_FIELDS)
    bal = doc.get("balance", [])
    latest_inc = doc["income"][0] if doc.get("income") else {}
    latest_cf = doc["cashflow"][0] if doc.get("cashflow") else {}

    # TTM 归母与简化 ROE
    labels = sorted(inc_q.keys(), reverse=True)[:4]
    ttm_parent = round(sum(inc_q[lb]["parent_netprofit"] or 0 for lb in labels), 2) if labels else None
    b0 = bal[0] if bal else {}
    roe = ratio(ttm_parent, b0.get("parent_equity"), pct=True) if ttm_parent is not None else None

    # 应收/存货增速 vs 营收增速(最新期同比,用第二新期作基线近似:F10 明细自带 _YOY 但我们按自算口径)
    inc_a = incremental_analysis(bal)
    npc_r = ratio(latest_cf.get("operate_cash_net"), latest_inc.get("netprofit"))
    capex_r = ratio(latest_cf.get("capex_cash"), latest_cf.get("operate_cash_net"))

    # ── 进阶五指标(2026-12-03 吸收自同花顺综合能力表;简化口径,零额外调用) ──
    labels4 = sorted(inc_q.keys(), reverse=True)[:4]
    ttm_rev = round(sum(inc_q[lb]["revenue"] or 0 for lb in labels4), 2)
    ttm_cost = round(sum(inc_q[lb]["operate_cost"] or 0 for lb in labels4), 2)
    ttm_deduct = round(sum(inc_q[lb]["deduct_netprofit"] or 0 for lb in labels4), 2)
    b0 = bal[0]
    days = lambda bal_val, base: round(360 * bal_val / base, 1) if bal_val and base else None
    inv_days = days(b0.get("inventory"), ttm_cost)
    rece_days = days(b0.get("accounts_rece"), ttm_rev)
    pay_days = days(b0.get("notes_accounts_payable"), ttm_cost)
    ccc = round(inv_days + rece_days - pay_days, 1) if None not in (inv_days, rece_days, pay_days) else None
    total_profit, fin_exp = latest_inc.get("total_profit"), latest_inc.get("finance_expense")
    ebit = round((total_profit or 0) + (fin_exp or 0), 2)
    tax_rate = ratio(latest_inc.get("income_tax"), total_profit)
    int_debt_now = round(((b0.get("short_loan") or 0) + (b0.get("noncurrent_liab_1y") or 0) + (b0.get("long_loan") or 0)), 2)
    capital_base = round(int_debt_now + (b0.get("parent_equity") or 0), 2) or None
    advanced = {
        "deduct_roe_simple_pct": ratio(ttm_deduct, b0.get("parent_equity"), pct=True),  # 扣非ROE(期末权益简化口径)
        "roic_pct": ratio(round(ebit * (1 - (tax_rate / 100 if tax_rate else 0)), 2), capital_base, pct=True) if capital_base else None,
        "ccc_days": ccc,  # 简化CCC=存货+应收-应付周转天数(TTM口径);负值=下游垫资运营
        "fcf_yi": sub(latest_cf.get("operate_cash_net"), latest_cf.get("capex_cash")),  # 自由现金流=经营净额-资本开支
        "interest_cover": round(ebit / fin_exp, 2) if fin_exp else None,  # 已获利息倍数=EBIT/财务费用
        "_note": "CCC/ROIC/扣非ROE 为简化口径,与同花顺综合能力表存在加权/平均余额口径差",
    }

    # ── 增长潜力五引擎(v1.3,将来时;全部由已拉8期数据自算,零额外调用) ──
    ph_t = phase_typing(capex_r, inc_a)  # 提前算分型:排雷引擎的应收维度联动它
    # ① 订单引擎: 合同负债近4季序列(时间正序)+环比,连续≥2季净增=亮
    cl_seq = [round(r["contract_liab"], 2) for r in bal[:4][::-1] if r.get("contract_liab") is not None]
    cl_deltas = [round(cl_seq[i] - cl_seq[i - 1], 2) for i in range(1, len(cl_seq))]
    e_order = len(cl_deltas) >= 2 and all(d > 0 for d in cl_deltas[-2:]) and cl_seq[-1] >= 0.5
    # ② 产能引擎: 产能弹性=(固定+在建)/固定 = 隐含产能倍数, >1.5×=亮
    fa_v, cip_v = b0.get("fixed_asset"), b0.get("cip")
    cap_mult = round((fa_v + cip_v) / fa_v, 2) if fa_v and cip_v is not None else None
    e_capacity = (cap_mult or 0) > 1.5
    # ③ 盈利引擎: 毛利率3季连升 + 营收增速加速度(Q3同比−Q2同比), 低基数标注
    gm_now = [g["gm_pct"] for g in gm_series(inc_q)]  # 倒序: 最新在前
    gm_up = len(gm_now) >= 3 and (gm_now[0] or 0) > (gm_now[1] or 0) > (gm_now[2] or 0)
    rev4y = yoy_series(inc_q, "revenue", 3)
    accel = None
    low_base = False
    if len(rev4y) >= 2 and rev4y[0]["yoy_pct"] is not None and rev4y[1]["yoy_pct"] is not None:
        accel = round(rev4y[0]["yoy_pct"] - rev4y[1]["yoy_pct"], 1)
        # 低基数判定: 去年同期单季营收<10亿 或 归母<1亿(增速数字不可比,只标不加)
        py_q = inc_q.get(f"{rev4y[0]['quarter'][:4] and int(rev4y[0]['quarter'][:4]) - 1}Q{rev4y[0]['quarter'][-1]}") or {}
        if (py_q.get("revenue") or 99) < 10 or (py_q.get("parent_netprofit") or 99) < 1:
            low_base = True
    e_profit = gm_up and (accel is None or accel > -20)
    # ④ 弹药引擎: 三源任一可持续(造血=资本开支/经营净额<1 / 定增近2年有 / 现金够烧3年)
    cash_years = round((b0.get("monetary_funds") or 0) / max(sum(y["value"] or 0 for y in yoy_series(cf_q, "capex_cash")) / 4, 0.01), 1) if yoy_series(cf_q, "capex_cash") else None
    e_ammo = (capex_r is not None and capex_r < 1) or bool(placement_detect(bal)) or (cash_years or 0) > 3
    # ⑤ 排雷引擎: 净现比≥0.5 且 应收维度联动分型(垫资续命期=灭;投入期容忍应收<15%营收)
    # v2.2:应收增量取全量 asset_side(top6 截断版会把小应收变成 None→显示"--")
    to_rec = (inc_a.get("asset_side") or inc_a.get("asset_side_top") or {}).get("accounts_rece")
    if to_rec is None or to_rec < 10:
        recv_ok = True
    elif ph_t.get("phase") == "垫资续命期(钱→应收)":
        recv_ok = False
    else:
        recv_ok = to_rec < 0.15 * (ttm_rev or 1)
    e_clean = (npc_r is not None and npc_r >= 0.5) and recv_ok
    _placements = placement_detect(bal)
    engines = {
        "order": {"lit": e_order, "cl_seq": cl_seq, "cl_deltas": cl_deltas},
        "capacity": {"lit": e_capacity, "capacity_multiple": cap_mult},
        "profit": {"lit": e_profit, "gm_up": gm_up, "accel_ppt": accel, "low_base": low_base},
        "ammo": {"lit": e_ammo, "capex_vs_ocf": capex_r, "cash_years": cash_years,
                 "placement_recent": bool(_placements),
                 "placement_events": _placements},  # v2.2:定增证据上卡(点亮归因)
        "clean": {"lit": e_clean, "npc": npc_r, "to_receivable": to_rec},
    }
    engines["lit_count"] = sum(1 for k in ("order", "capacity", "profit", "ammo", "clean") if engines[k]["lit"])
    return {
        "meta": doc["meta"],
        "latest": {
            "period": b0.get("period") or latest_inc.get("period"),
            "report_type": b0.get("report_type") or latest_inc.get("report_type"),
            "notice_date": b0.get("notice_date") or latest_inc.get("notice_date"),
        },
        "score_sheet": {  # 成绩单(利润表)
            "revenue_4q": yoy_series(inc_q, "revenue"),
            "parent_netprofit_4q": yoy_series(inc_q, "parent_netprofit"),
            "deduct_netprofit_4q": yoy_series(inc_q, "deduct_netprofit"),
            "gm_4q": gm_series(inc_q),
            "parent_qoq": qoq_pct(inc_q, "parent_netprofit"),
            "deduct_ratio_pct": ratio(latest_inc.get("deduct_netprofit"), latest_inc.get("parent_netprofit"), pct=True),
            "research_ratio_pct": ratio(latest_inc.get("research_expense"), latest_inc.get("revenue"), pct=True),
            "ttm_parent_netprofit": ttm_parent,
            "simple_roe_pct": roe,
        },
        "cash_check": {  # 验钞机(现金流量表)
            "operate_cash_net_4q": yoy_series(cf_q, "operate_cash_net"),
            "sales_cash_4q": yoy_series(cf_q, "sales_cash"),
            "capex_4q": yoy_series(cf_q, "capex_cash"),
            "npc_ratio": npc_r,
            "cash_ratio": ratio(latest_cf.get("sales_cash"), latest_inc.get("revenue")),
            "capex_vs_ocf": capex_r,
            "fx_effect": latest_cf.get("fx_effect"),
        },
        "health": balance_deriv(bal),  # 体检报告(资产负债表)
        "techniques": {  # 衍生手法
            "incremental": inc_a,
            "placement_events": placement_detect(bal),
        },
        "advanced": advanced,
        "engines": engines,
        "stress_decompress": stress_decompress(
            bal, npc_r, latest_cf.get("operate_cash_net"), inc_a),
        "phase": ph_t,
        "snapshot_3p": {  # 资产负债表三时点快照(最新/上季/最老期)
            f["period"] if f.get("period") else f"t{i}": {
                k: f.get(k) for k in SNAPSHOT_FIELDS
            } for i, f in enumerate(bal[:3]) if f
        },
        "raw": {k: doc.get(k, []) for k in ("balance", "income", "cashflow")},  # 全字段原样保留供深挖
    }


# ══════════════════════════ v2 模块:原始科目×季度矩阵 ══════════════════════════

EPS_KEYS = {"basic_eps", "diluted_eps"}  # 每股指标在衍生层用 归母/股本 算(股本变动时直接差分失真)

# direction: 1=越高越好(改善红) -1=越低越好(下降才是改善) 0=中性(不染色);未列默认 0
DIRECTION = {
    # 利润表: 收入利润类
    "revenue": 1, "operate_profit": 1, "total_profit": 1, "netprofit": 1,
    "parent_netprofit": 1, "deduct_netprofit": 1, "invest_income": 1,
    "other_income": 1, "interest_income": 1, "asset_disposal_income": 1,
    "nonbusiness_income": 1,
    # 成本费用类(染色在 render 层按"增速 vs 营收增速"相对判据,不走绝对方向)
    "operate_cost": -1, "total_operate_cost": -1, "operate_tax_add": -1,
    "research_expense": -1, "sale_expense": -1, "manage_expense": -1,
    "finance_expense": -1, "interest_expense": -1,
    # 信用减值损失:东财为负值口径(损失以-填列),direction 染色方向易反(v2.3.5 转中性)
    "credit_impairment": 0,
    "nonbusiness_expense": -1, "income_tax": -1,
    # 现金流量表: 验钞核心
    "sales_cash": 1, "operate_cash_net": 1, "tax_refund_cash": 1,
    "total_operate_inflow": 1,
    # 资产负债表原始科目一律 0 中性(升贬本身无好坏,方向判断归衍生比率)
}

_Q_END = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def period_of(qlabel: str) -> str:
    """'2026Q3' -> '2026-09-30'(季度末时点)"""
    return f"{qlabel[:4]}-{_Q_END[int(qlabel[-1])]}"


def prev_qlabel(qlabel: str) -> str:
    """上一单季 qlabel"""
    y, q = int(qlabel[:4]), int(qlabel[-1])
    return f"{y - 1}Q4" if q == 1 else f"{y}Q{q - 1}"


def _yoy(cur, prev):
    """同比/环比helper。|基期|<0.01亿(百万级)视为噪声基数:算出的百分比是天文数字
    (实测+9934150.0%),抑制为 None 显示"--"(2026-12-29 v2.2)。"""
    if cur is None or prev is None or abs(prev) < 0.01:
        return None
    return ratio(sub(cur, prev), abs(prev), pct=True)


def build_matrix(doc: dict, n_quarters: int = 4) -> dict:
    """A层:原始科目×季度矩阵。行 schema:
    {key, name, unit, direction, values[n], yoy[n], qoq[n]}
    利润/现金流量表=累计差分成单季;资产负债表=时点数(同比=vs 去年同季末,环比=vs 上季末)。
    例外(v2.2):期初/期末现金及等价物为时点行,永不差分;现金附注科目不入原始矩阵(半年频,归v21组)。"""
    note_keys = {k for k, _ in NOTE_FIELDS}
    inc_fields = [f for f in MAPPING["income"]["fields"] if f not in EPS_KEYS]
    cf_fields = [f for f in MAPPING["cashflow"]["fields"]
                 if f not in EPS_KEYS and f not in note_keys and f not in CCE_SNAPSHOT_KEYS]
    inc_q = diff_single_quarters(doc.get("income", []), inc_fields)
    cf_q = diff_single_quarters(doc.get("cashflow", []), cf_fields)
    qlabels = sorted(inc_q.keys(), reverse=True)[:n_quarters]
    bal_idx = {r["period"]: r for r in doc.get("balance", []) if r.get("period")}

    def flow_row(key, qd):
        vals, yoy, qoq = [], [], []
        for lb in qlabels:
            cur = qd[lb].get(key)
            vals.append(cur)
            yoy.append(_yoy(cur, qd.get(f"{int(lb[:4]) - 1}Q{lb[-1]}", {}).get(key)))
            qoq.append(_yoy(cur, qd.get(prev_qlabel(lb), {}).get(key)))
        # v2.5 ①区YTD口径:今年已披露各单季之和 + 去年同期(截至同月)累计同比(流量科目专属)
        n_ytd = (int(qlabels[0][-1]) if qlabels else 0) or 4      # 最新期是第几季=今年已有几个单季
        y_this = [qd.get(lb, {}).get(key) for lb in
                  [f"{qlabels[0][:4]}Q{i}" for i in range(n_ytd, 0, -1)]]
        y_prev = [qd.get(f"{int(qlabels[0][:4]) - 1}Q{i}", {}).get(key) for i in
                  [f"{qlabels[0][:4]}Q{i}"[-1] for i in range(n_ytd, 0, -1)]]
        ytd = round(sum(v for v in y_this if v is not None), 4) if any(v is not None for v in y_this) else None
        p_sum = sum(v for v in y_prev if v is not None) if any(v is not None for v in y_prev) else None
        return {"key": key, "name": CN_NAMES.get(key, key), "unit": "亿",
                "direction": DIRECTION.get(key, 0), "values": vals, "yoy": yoy, "qoq": qoq,
                "ytd": ytd, "ytd_yoy": _yoy(ytd, p_sum) if p_sum not in (None, 0) else None}

    def snapshot_row(key):
        vals, yoy, qoq = [], [], []
        for lb in qlabels:
            cur = (bal_idx.get(period_of(lb)) or {}).get(key)
            vals.append(cur)
            yoy.append(_yoy(cur, (bal_idx.get(period_of(f"{int(lb[:4]) - 1}Q{lb[-1]}")) or {}).get(key)))
            qoq.append(_yoy(cur, (bal_idx.get(period_of(prev_qlabel(lb))) or {}).get(key)))
        return {"key": key, "name": CN_NAMES.get(key, key), "unit": "亿",
                "direction": DIRECTION.get(key, 0), "values": vals, "yoy": yoy, "qoq": qoq}

    def cce_row(key):
        """期初/期末现金及等价物=时点行(v2.2 修复:此前误按流量差分,期末现金被显示成单季净增量,
        与资产负债表货币资金打架)。期末=本期报告原值;期初=上季末现金,上季报告不在窗口时退回
        本期报告 BEGIN_CCE(如 Q1 的年初)。恒等式 期末=期初+净增加额 逐季成立。"""
        cf_idx = {r["period"]: r for r in doc.get("cashflow", []) if r.get("period")}

        def end_of(lb):
            return (cf_idx.get(period_of(lb)) or {}).get("end_cce")

        def begin_of(lb):
            v = end_of(prev_qlabel(lb))
            return v if v is not None else (cf_idx.get(period_of(lb)) or {}).get("begin_cce")

        vals, yoy, qoq = [], [], []
        for lb in qlabels:
            cur = end_of(lb) if key == "end_cce" else begin_of(lb)
            prev_same = (end_of if key == "end_cce" else begin_of)(f"{int(lb[:4]) - 1}Q{lb[-1]}")
            prev_q = (end_of if key == "end_cce" else begin_of)(prev_qlabel(lb))
            vals.append(cur)
            yoy.append(_yoy(cur, prev_same))
            qoq.append(_yoy(cur, prev_q))
        return {"key": key, "name": CN_NAMES.get(key, key), "unit": "亿",
                "direction": DIRECTION.get(key, 0), "values": vals, "yoy": yoy, "qoq": qoq}

    cf_rows = ([cce_row(k) for k in ("end_cce", "begin_cce")]
               + [flow_row(k, cf_q) for k in cf_fields])
    cf_order = {k: i for i, k in enumerate(
        [f for f in MAPPING["cashflow"]["fields"] if f in CCE_SNAPSHOT_KEYS or f in cf_fields])}
    cf_rows.sort(key=lambda r: cf_order.get(r["key"], 99))

    return {
        "quarters": qlabels,
        "income": [flow_row(k, inc_q) for k in inc_fields],
        "balance": [snapshot_row(k) for k in MAPPING["balance"]["fields"]],
        "cashflow": cf_rows,
    }


# ══════════════════════════ v2 模块:衍生指标七组 ══════════════════════════

def _series_rows(qlabels, full_labels, getter, is_pct=False):
    """通用衍生行构建:getter(qlabel)->值。yoy: pct类=百分点差,数值类=百分比变化。
    返回值统一 round 2 位(呈现层精度)。"""
    _r2 = lambda x: round(x, 2) if isinstance(x, float) else x
    vals = [_r2(getter(lb)) for lb in qlabels]

    def yoy_of(lb):
        cur, prev = getter(lb), getter(f"{int(lb[:4]) - 1}Q{lb[-1]}")
        if cur is None or prev in (None, 0):
            return None
        return round(cur - prev, 2) if is_pct else ratio(sub(cur, prev), abs(prev), pct=True)

    def qoq_of(lb):
        cur, prev = getter(lb), getter(prev_qlabel(lb))
        if cur is None or prev in (None, 0):
            return None
        return round(cur - prev, 2) if is_pct else ratio(sub(cur, prev), abs(prev), pct=True)

    return vals, [yoy_of(lb) for lb in qlabels], [qoq_of(lb) for lb in qlabels]


def build_derived(doc: dict, n: int = 4) -> dict:
    """B层:衍生指标七组,行 schema 同矩阵行。口径规则:
    ① 利润表类比率=单季分子/单季分母(累计口径会失真)
    ② 资产负债表比率=时点数
    ③ 周转天数=滚动TTM(截至该季近4个单季的流量)
    ④ 净现比分母=净利润(含少数股东,与同花顺口径对齐)
    ⑤ 股本取 quote.total_shares,缺则用 share_capital(面值1元近似),页脚标注口径
    """
    inc_fields = [f for f in MAPPING["income"]["fields"] if f not in EPS_KEYS]
    cf_fields = [f for f in MAPPING["cashflow"]["fields"] if f not in EPS_KEYS]
    inc_q = diff_single_quarters(doc.get("income", []), inc_fields + ["netprofit"])
    cf_q = diff_single_quarters(doc.get("cashflow", []), cf_fields)
    qlabels = sorted(inc_q.keys(), reverse=True)[:n]
    bal_idx = {r["period"]: r for r in doc.get("balance", []) if r.get("period")}
    q = (doc.get("meta", {}).get("quote") or {})
    b0 = bal_idx.get(period_of(qlabels[0])) if qlabels else None
    total_shares = None
    if b0 and b0.get("share_capital"):
        total_shares = b0["share_capital"]  # 亿股(面值1元近似)

    def bal(lb, key):
        return (bal_idx.get(period_of(lb)) or {}).get(key)

    def inc(lb, key):
        return inc_q.get(lb, {}).get(key)

    def cf(lb, key):
        return cf_q.get(lb, {}).get(key)

    def ttm(lb, key, qd):
        """截至 lb 的近4个单季流量合计"""
        window = [lb] + [prev_qlabel(x) for x in [lb]]
        # 逐季回溯4个
        cur, out = lb, []
        for _ in range(4):
            v = qd.get(cur, {}).get(key)
            out.append(v or 0)
            cur = prev_qlabel(cur)
        return round(sum(out), 4) if out else None

    def mkrow(key, name, unit, direction, vals, yoy, qoq):
        return {"key": key, "name": name, "unit": unit, "direction": direction,
                "values": vals, "yoy": yoy, "qoq": qoq}

    rows = {}

    # ── 每股组(元) ──
    group = []
    if total_shares:
        for key, name, src in (
            ("eps", "EPS(单季)", lambda lb: ratio(inc(lb, "parent_netprofit"), total_shares)),
            ("bps", "BPS(每股净资产)", lambda lb: ratio(bal(lb, "parent_equity"), total_shares)),
            ("ocf_ps", "每股经营现金流(单季)", lambda lb: ratio(cf(lb, "operate_cash_net"), total_shares)),
        ):
            v, y, q_ = _series_rows(qlabels, None, src)
            group.append(mkrow(key, name, "元", 1, v, y, q_))
    rows["每股"] = group

    # ── 盈利能力 ──
    group = []
    for key, name, src in (
        ("gross_margin", "毛利率(单季)", lambda lb: ratio(sub(inc(lb, "revenue"), inc(lb, "operate_cost")), inc(lb, "revenue"), pct=True)),
        ("net_margin", "净利率(归母/单季)", lambda lb: ratio(inc(lb, "parent_netprofit"), inc(lb, "revenue"), pct=True)),
        ("deduct_ratio", "扣非占比(单季)", lambda lb: ratio(inc(lb, "deduct_netprofit"), inc(lb, "parent_netprofit"), pct=True)),
        ("roe_annualized", "ROE(单季年化)", lambda lb: ratio((inc(lb, "parent_netprofit") or 0) * 4 if inc(lb, "parent_netprofit") is not None else None, bal(lb, "parent_equity"), pct=True)),
        ("rota", "有形资产回报率ROTA(TTM)", lambda lb: ratio(
            ttm(lb, "parent_netprofit", inc_q),
            round((bal(lb, "total_assets") or 0) - (bal(lb, "intangible_asset") or 0) - (bal(lb, "goodwill") or 0), 4) or None,
            pct=True)),
    ):
        v, y, q_ = _series_rows(qlabels, None, src, is_pct=True)
        group.append(mkrow(key, name, "%", 1, v, y, q_))
    rows["盈利能力"] = group

    # ── 成长能力(值即同比/环比增速;yoy/qoq=增速的加速度,v2.3.1 起正常算不再留空) ──
    group = []
    for key, name, src in (
        ("revenue_yoy", "营收同比", lambda lb: _yoy(inc(lb, "revenue"), inc(f"{int(lb[:4]) - 1}Q{lb[-1]}", "revenue"))),
        ("parent_yoy", "归母同比", lambda lb: _yoy(inc(lb, "parent_netprofit"), inc(f"{int(lb[:4]) - 1}Q{lb[-1]}", "parent_netprofit"))),
        ("deduct_yoy", "扣非同比", lambda lb: _yoy(inc(lb, "deduct_netprofit"), inc(f"{int(lb[:4]) - 1}Q{lb[-1]}", "deduct_netprofit"))),
        ("revenue_qoq", "营收环比", lambda lb: _yoy(inc(lb, "revenue"), inc(prev_qlabel(lb), "revenue"))),
    ):
        v, y, q = _series_rows(qlabels, None, src, is_pct=True)
        group.append(mkrow(key, name, "%", 1, v, y, q))
    rows["成长能力"] = group

    # ── 偿债能力(时点) ──
    def short_debt(lb):
        s = (bal(lb, "short_loan") or 0) + (bal(lb, "noncurrent_liab_1y") or 0)
        return round(s, 4) if s else None

    def int_debt(lb):
        s = (short_debt(lb) or 0) + (bal(lb, "long_loan") or 0)
        return round(s, 4) if s else None

    group = []
    for key, name, unit, direction, src, is_p in (
        ("debt_asset_ratio", "资产负债率", "%", -1, lambda lb: ratio(bal(lb, "total_liabilities"), bal(lb, "total_assets"), pct=True), True),
        ("int_debt_ratio", "有息负债率", "%", -1, lambda lb: ratio(int_debt(lb), bal(lb, "total_assets"), pct=True), True),
        ("current_ratio", "流动比率", "×", 1, lambda lb: ratio(bal(lb, "total_current_assets"), bal(lb, "total_current_liab")), False),
        ("quick_ratio", "速动比率", "×", 1, lambda lb: ratio(sub(sub(sub(bal(lb, "total_current_assets"), bal(lb, "inventory")), bal(lb, "contract_asset")), bal(lb, "prepayment")), bal(lb, "total_current_liab")), False),
        ("cash_cover_short_debt", "现金覆盖短债", "×", 1, lambda lb: ratio(bal(lb, "monetary_funds"), short_debt(lb)), False),
    ):
        v, y, q_ = _series_rows(qlabels, None, src, is_pct=is_p)
        group.append(mkrow(key, name, unit, direction, v, y, q_))
    rows["偿债能力"] = group

    # ── 营运效率(滚动TTM) ──
    def inv_days(lb):
        return ratio(360 * (bal(lb, "inventory") or 0), ttm(lb, "operate_cost", inc_q) or 0, pct=False) if bal(lb, "inventory") else None

    def rece_days(lb):
        return ratio(360 * (bal(lb, "accounts_rece") or 0), ttm(lb, "revenue", inc_q) or 0) if bal(lb, "accounts_rece") else None

    def pay_days(lb):
        return ratio(360 * (bal(lb, "notes_accounts_payable") or 0), ttm(lb, "operate_cost", inc_q) or 0) if bal(lb, "notes_accounts_payable") else None

    def ccc(lb):
        a, b, c = inv_days(lb), rece_days(lb), pay_days(lb)
        return round(a + b - c, 2) if None not in (a, b, c) else None

    def tat(lb):
        return ratio(ttm(lb, "revenue", inc_q), bal(lb, "total_assets"))

    # v2.4 周转天数家族补全(同花顺全量指标对标):期末余额×360÷TTM流量,与存货天数同款简化口径
    def _days_of(lb, key, base):
        v = bal(lb, key)
        return ratio(360 * (v or 0), base or 0, pct=False) if v else None

    def contract_asset_days(lb):
        return _days_of(lb, "contract_asset", ttm(lb, "revenue", inc_q))

    def contract_liab_days(lb):
        return _days_of(lb, "contract_liab", ttm(lb, "revenue", inc_q))   # 预收性质,分母用营收

    def note_rece_days(lb):
        return _days_of(lb, "note_rece", ttm(lb, "revenue", inc_q))

    def finance_rece_days(lb):
        return _days_of(lb, "finance_rece", ttm(lb, "revenue", inc_q))

    def note_payable_days(lb):
        return _days_of(lb, "note_payable", ttm(lb, "operate_cost", inc_q))

    def equity_turnover_days(lb):
        return _days_of(lb, "parent_equity", ttm(lb, "revenue", inc_q))

    def curasset_days(lb):
        return _days_of(lb, "total_current_assets", ttm(lb, "revenue", inc_q))

    group = []
    for key, name, unit, direction, src in (
        ("inventory_days", "存货周转天数(TTM)", "天", -1, inv_days),
        ("rece_days", "应收周转天数(TTM)", "天", -1, rece_days),
        ("pay_days", "应付周转天数(TTM)", "天", 1, pay_days),
        ("ccc", "CCC现金循环周期(TTM)", "天", -1, ccc),
        ("total_asset_turnover", "总资产周转率(TTM)", "×", 1, tat),
        ("contract_asset_days", "合同资产周转天数(TTM)", "天", -1, contract_asset_days),
        ("contract_liab_days", "合同负债周转天数(TTM)", "天", -1, contract_liab_days),
        ("note_rece_days", "应收票据周转天数(TTM)", "天", -1, note_rece_days),
        ("finance_rece_days", "应收款项融资周转天数(TTM)", "天", -1, finance_rece_days),
        ("note_payable_days", "应付票据周转天数(TTM)", "天", 1, note_payable_days),
        ("equity_turnover_days", "股东权益周转天数(TTM)", "天", -1, equity_turnover_days),
        ("curasset_days", "流动资产周转天数(TTM)", "天", -1, curasset_days),
    ):
        v, y, q_ = _series_rows(qlabels, None, src)
        group.append(mkrow(key, name, unit, direction, v, y, q_))
    rows["营运效率"] = group

    # ── 现金流质量(单季) ──
    group = []
    for key, name, unit, direction, src in (
        ("npc_ratio", "净现比(单季)", "×", 1, lambda lb: ratio(cf(lb, "operate_cash_net"), inc(lb, "netprofit"))),
        ("cash_ratio", "收现比(单季)", "×", 1, lambda lb: ratio(cf(lb, "sales_cash"), inc(lb, "revenue"))),
        ("fcf", "自由现金流(单季)", "亿", 1, lambda lb: sub(cf(lb, "operate_cash_net"), cf(lb, "capex_cash"))),
    ):
        v, y, q_ = _series_rows(qlabels, None, src)
        group.append(mkrow(key, name, unit, direction, v, y, q_))
    rows["现金流质量"] = group

    # ── 费用结构(单季) ──
    def fee(lb, field):
        return ratio(inc(lb, field), inc(lb, "revenue"), pct=True)

    def three_fee_sum(lb):
        parts = [x for x in (inc(lb, "sale_expense"), inc(lb, "manage_expense"), inc(lb, "finance_expense")) if x is not None]
        return round(sum(parts), 4) if parts else None

    group = []
    for key, name, src in (
        ("three_fee_ratio", "三费率(销售+管理+财务)", lambda lb: ratio(three_fee_sum(lb), inc(lb, "revenue"), pct=True)),
        ("research_ratio", "研发费用率", lambda lb: fee(lb, "research_expense")),
        ("sale_fee_ratio", "销售费用率", lambda lb: fee(lb, "sale_expense")),
        ("manage_fee_ratio", "管理费用率", lambda lb: fee(lb, "manage_expense")),
        ("finance_fee_ratio", "财务费用率", lambda lb: fee(lb, "finance_expense")),
    ):
        v, y, q_ = _series_rows(qlabels, None, src, is_pct=True)
        group.append(mkrow(key, name, "%", -1, v, y, q_))
    rows["费用结构"] = group

    return rows


# ══════════════════════════ v2 模块:手把手专项 ══════════════════════════

def build_shoubashou(doc: dict) -> list:
    """《手把手教你读财报》专项:四组对照指标。行 schema 同矩阵行 + verdict_hint(提示语,判读归 Claude)。
    v2.3.1:四组全部扩为4季序列(内部8期窗口),yoy/qoq 现算——下钻表格不再单值/全'--'。"""
    inc_fields = [f for f in MAPPING["income"]["fields"] if f not in EPS_KEYS]
    inc_q = diff_single_quarters(doc.get("income", []), inc_fields)
    qlabels = sorted(inc_q.keys(), reverse=True)
    qs8 = qlabels[:4] + [f"{int(lb[:4]) - 1}Q{lb[-1]}" for lb in qlabels[:4]]
    bal_idx = {r["period"]: r for r in doc.get("balance", []) if r.get("period")}
    out = []

    def bal(lb, key):
        return (bal_idx.get(period_of(lb)) or {}).get(key)

    def _chg(vals8, unit="亿", n=4):
        """yoy(=vs去年同期)/qoq(=vs上季)现算:%类=百分点差,数值类=变化率(两期同正防负基数失真)。
        长度<2n(单值/源缺)诚实返回 None,不造数。"""
        if len(vals8) < 2 * n:
            k = min(n, len(vals8))
            return [None] * k, [None] * k

        def one(a, b):
            if a is None or b is None:
                return None
            if unit == "%":
                return round(a - b, 2)
            return round((a / b - 1) * 100, 2) if a > 0 and b > 0 else None
        return ([one(vals8[i], vals8[i + n]) for i in range(n)],
                [one(vals8[i], vals8[i + 1]) for i in range(n)])

    # ① 货币资金 vs 有息负债(富余=货币-有息, 正=安全垫)
    def cash_slack(lb):
        int_d = (bal(lb, "short_loan") or 0) + (bal(lb, "noncurrent_liab_1y") or 0) + (bal(lb, "long_loan") or 0)
        m = bal(lb, "monetary_funds")
        return round(m - int_d, 2) if m is not None and int_d else None

    vals8 = [cash_slack(lb) for lb in qs8]
    yoy, qoq = _chg(vals8)
    slack = vals8[0] if vals8 else None
    out.append({"key": "cash_vs_int_debt", "name": "货币资金−有息负债(富余)", "unit": "亿", "direction": 1,
                "values": vals8[:4], "yoy": yoy, "qoq": qoq,
                "verdict_hint": "正=现金覆盖全部有息负债(安全垫)" if (slack or 0) > 0 else
                                "负=有息负债超过现金(依赖续贷/造血)"})

    # ② 商誉/归母净资产(4季序列;无商誉公司全期None,诚实缺省)
    gw_v = [ratio(bal(lb, "goodwill"), bal(lb, "parent_equity"), pct=True) for lb in qs8]
    yoy, qoq = _chg(gw_v, "%")
    gw = gw_v[0] if gw_v else None
    out.append({"key": "goodwill_over_equity", "name": "商誉/归母净资产", "unit": "%", "direction": -1,
                "values": gw_v[:4], "yoy": yoy, "qoq": qoq,
                "verdict_hint": ">20%商誉减值风险需排查;≈0无此雷" if (gw or 0) > 20 else "占比低,商誉雷概率小"})

    # ③④ 应收/存货增速 vs 营收增速(增速4季序列,同比列=增速的加速度)
    def snap_growth(key, lb):
        return _yoy(bal(lb, key), bal(f"{int(lb[:4]) - 1}Q{lb[-1]}", key))

    def rev_growth(lb):
        return _yoy(inc_q.get(lb, {}).get("revenue"),
                    inc_q.get(f"{int(lb[:4]) - 1}Q{lb[-1]}", {}).get("revenue"))

    for key, rkey, name, warn in (
        ("accounts_rece", "rece_vs_revenue", "应收增速 vs 营收增速", "赊销冲业绩嫌疑,排查"),
        ("inventory", "inventory_vs_revenue", "存货增速 vs 营收增速", "滞销警报(lynch关键数字⑦)"),
    ):
        g = [snap_growth(key, lb) for lb in qs8]
        yoy, qoq = _chg(g, "%")
        cur, rv = (g[0] if g else None), (rev_growth(qs8[0]) if qs8 else None)
        if cur is not None and rv is not None:
            out.append({"key": rkey, "name": name, "unit": "%", "direction": 0,
                        "values": g[:4], "yoy": yoy, "qoq": qoq,
                        "verdict_hint": f"最新季 {cur:.1f}%{'快于' if cur > rv else '慢于'}营收{rv:.1f}%"
                                        + (f"→ {warn}" if cur > rv else "→ 与营收匹配")})
    return out


# ══════════════════════════ v2 模块:估值四法 ══════════════════════════

# 三档预设参数(JS 滑杆初值;前端重算公式与本文件同式)
DEFAULT_PARAMS = {
    "pessimistic": {"r": 0.12, "g1": 0.05, "g2": 0.01, "target_pe": 12, "liq_scale": 0.8},
    "neutral":     {"r": 0.09, "g1": 0.15, "g2": 0.025, "target_pe": 20, "liq_scale": 1.0},
    "optimistic":  {"r": 0.07, "g1": 0.25, "g2": 0.04, "target_pe": 30, "liq_scale": 1.1},
}

# 清算折扣率(逐资产类别;scale 为整体乘子,滑杆可调)
# 注意只取 note_accounts_rece(应收票据及账款,含应收账款)——两者同时计入会重复
LIQ_DISCOUNT = {
    "monetary_funds": 1.0, "trade_finasset": 1.0, "note_accounts_rece": 0.8,
    "prepayment": 0.6, "inventory": 0.5, "contract_asset": 0.5, "fixed_asset": 0.4,
    "cip": 0.4, "intangible_asset": 0.3, "goodwill": 0.0, "useright_asset": 0.3,
}


def dcf(fcf0: float, g1: float, years: int, g2: float, r: float) -> dict:
    """两段式自由现金流折现(简化口径):显性增长期 years 年(增速g1) + 永续(g2), 折现率 r。
    返回企业价值 EV;股权价值由调用方减净债务(公式前后端一致,JS 同式)。"""
    if not all(isinstance(x, (int, float)) for x in (fcf0, g1, g2, r)) or r <= g2 or fcf0 is None:
        return {"ev": None, "pv_explicit": None, "pv_terminal": None}
    pv_explicit = sum(fcf0 * (1 + g1) ** t / (1 + r) ** t for t in range(1, years + 1))
    terminal = fcf0 * (1 + g1) ** years * (1 + g2) / (r - g2)
    pv_terminal = terminal / (1 + r) ** years
    return {"ev": round(pv_explicit + pv_terminal, 2),
            "pv_explicit": round(pv_explicit, 2), "pv_terminal": round(pv_terminal, 2)}


def liquidation(bal_row: dict, total_shares: float = None, scale: float = 1.0, doc: dict = None) -> dict:
    """清算价值:逐资产折扣变现 − 全部负债(scale=折扣整体乘子)。per_share 需总股本。"""
    if not bal_row:
        return {}
    details, gross = {}, 0.0
    for key, disc in LIQ_DISCOUNT.items():
        v = bal_row.get(key)
        if v is None:
            continue
        eff = round(max(0.0, min(1.0, disc * scale)), 4)
        got = round(v * eff, 2)
        details[key] = got
        gross += got
    liab = bal_row.get("total_liabilities") or 0
    val = round(gross - liab, 2)
    shares = total_shares
    if shares is None and doc:
        shares = ((doc.get("balance") or [{}])[0] or {}).get("share_capital")
    return {"liquidation_value": val, "gross": round(gross, 2), "liabilities": liab, "details": details,
            "per_share": round(val / shares, 4) if shares else None}


def build_valuation(doc: dict) -> dict:
    """C层:估值四法 × 三档。周期警示=近4季经营净额变异系数>0.8(强周期 FCF 基数失真,DCF仅供参考)。"""
    inc_fields = [f for f in MAPPING["income"]["fields"] if f not in EPS_KEYS]
    _nk = {k for k, _ in NOTE_FIELDS}
    cf_fields = [f for f in MAPPING["cashflow"]["fields"] if f not in EPS_KEYS and f not in _nk]
    inc_q = diff_single_quarters(doc.get("income", []), inc_fields)
    cf_q = diff_single_quarters(doc.get("cashflow", []), cf_fields)
    qlabels = sorted(inc_q.keys(), reverse=True)
    q = (doc.get("meta", {}).get("quote") or {})
    bal_rows = doc.get("balance", [])
    b0 = bal_rows[0] if bal_rows else {}

    def window_sum(qd, key, n=4):
        cur, out = qlabels[0], []
        for _ in range(n):
            out.append(qd.get(cur, {}).get(key) or 0)
            cur = prev_qlabel(cur)
        return round(sum(out), 4)

    ttm_parent = window_sum(inc_q, "parent_netprofit")
    ttm_fcf = round(window_sum(cf_q, "operate_cash_net") - window_sum(cf_q, "capex_cash"), 4)
    total_shares = b0.get("share_capital")
    int_debt = (b0.get("short_loan") or 0) + (b0.get("noncurrent_liab_1y") or 0) + (b0.get("long_loan") or 0)
    ocf = [cf_q.get(lb, {}).get("operate_cash_net") for lb in qlabels[:4]]
    ocf_v = [x for x in ocf if x is not None]
    mean = sum(ocf_v) / len(ocf_v) if ocf_v else 0
    std = (sum((x - mean) ** 2 for x in ocf_v) / len(ocf_v)) ** 0.5 if len(ocf_v) > 1 else 0
    cyclic = bool(mean and std / abs(mean) > 0.8)
    market_cap = q.get("market_cap") or (total_shares and q.get("price") and round(total_shares * q["price"], 2))

    # v2.6 DCF 敏感性矩阵(WACC×永续g,研报式;前端滑杆移动=矩阵高亮格移动)
    SENS_WACC = [0.0723, 0.0773, 0.0823, 0.0873, 0.0923]
    SENS_G2 = [0.01, 0.015, 0.02, 0.025, 0.03, 0.035]

    dcf_res = {}
    dcf_note = "两段式:5年显性+永续;股权价值=EV−有息负债+货币资金(简化)"
    if ttm_fcf is not None and ttm_fcf > 0:
        for tier, p in DEFAULT_PARAMS.items():
            d = dcf(ttm_fcf, p["g1"], 5, p["g2"], p["r"])
            d["equity"] = round(d["ev"] - int_debt + (b0.get("monetary_funds") or 0), 2) if d["ev"] is not None else None
            d["per_share"] = round(d["equity"] / total_shares, 4) if d["equity"] is not None and total_shares else None
            dcf_res[tier] = d
    else:
        # 《手把手》:DCF 只适合能持续产生自由现金流的稳定企业;FCF≤0(重资产扩张/预收模式)硬算会得荒谬值
        fcf_txt = f"{ttm_fcf:.1f}" if isinstance(ttm_fcf, (int, float)) else "--"
        dcf_note = f"TTM FCF={fcf_txt}亿≤0(扩张期/重资产/预收模式),DCF 不适用——《手把手》:DCF 只适合稳定自由现金流企业,请参考清算/股市价值法"
    dcf_matrix = None
    if ttm_fcf is not None and ttm_fcf > 0:
        cells = []
        for g2 in SENS_G2:
            row = []
            for r_ in SENS_WACC:
                dd = dcf(ttm_fcf, DEFAULT_PARAMS["neutral"]["g1"], 5, g2, r_)
                eq = (dd["ev"] or 0) - int_debt + (b0.get("monetary_funds") or 0)
                row.append(round(eq / total_shares, 2) if total_shares and dd["ev"] is not None else None)
            cells.append(row)
        dcf_matrix = {"wacc": SENS_WACC, "g2": SENS_G2, "cells": cells,
                      "note": "每股价值=两段式DCF(中性档g₁);WACC×永续g,滑杆移动即在此表定位"}
    liq_res = {tier: liquidation(b0, total_shares, p["liq_scale"]) for tier, p in DEFAULT_PARAMS.items()}
    ttm_eps = round(ttm_parent / total_shares, 4) if total_shares and ttm_parent is not None else None

    return {
        "inputs": {
            "ttm_parent": ttm_parent, "ttm_fcf": ttm_fcf, "total_shares": total_shares,
            "price": q.get("price"), "market_cap": market_cap,
            "pe_ttm_calc": ratio(market_cap, ttm_parent) if market_cap and ttm_parent else None,
            "pe_ttm_quote": q.get("pe_ttm"), "pb_quote": q.get("pb"),
            "int_debt": round(int_debt, 2) if int_debt else None,
            "monetary_funds": b0.get("monetary_funds"),
            "cyclic_warning": cyclic, "_note": "ROE/股本口径:面值1元近似",
        },
        "methods": {
            "eps_pe": {"ttm_eps": ttm_eps,
                       "targets": {t: round(ttm_eps * p["target_pe"], 2) if ttm_eps is not None else None
                                   for t, p in DEFAULT_PARAMS.items()},
                       "note": "参考价=TTM EPS×目标PE;当前价对照"},
            "dcf": {"results": dcf_res, "note": dcf_note},
            "liquidation": {"results": liq_res, "note": "逐资产折扣变现−全部负债;商誉按0计"},
            "market_value": {
                "targets": {t: round(ttm_parent * p["target_pe"], 2) if ttm_parent is not None else None
                            for t, p in DEFAULT_PARAMS.items()},
                # v2.6 合并卡:EPS×PE 并入(参考价=目标市值/股本,同源消除两卡口径差)
                "price_targets": {t: round(ttm_parent * p["target_pe"] / total_shares, 2)
                                  if ttm_parent is not None and total_shares else None
                                  for t, p in DEFAULT_PARAMS.items()},
                "peers": (doc.get("peers") or {}).get("peers") or [],
                "peer_self": (doc.get("peers") or {}).get("self"),
                # v2.6.1 平均PE含本标的(用户定规):(Σ可比+自身)/(N+1),同源同口径;
                # v2.7.2 防污染:漏网微利(如21483x,穿透fetch层剔亏筛)不入平均,自身微利同滤
                "peer_avg_pe": (lambda pv: round(sum(pv) / len(pv), 2) if pv else None)(
                    [x["pe"] for x in ((doc.get("peers") or {}).get("peers") or [])
                     if isinstance(x.get("pe"), (int, float)) and 0 < x["pe"] <= 300]
                    + ([((doc.get("peers") or {}).get("self") or {}).get("pe")]
                       if isinstance(((doc.get("peers") or {}).get("self") or {}).get("pe"), (int, float))
                       and 0 < ((doc.get("peers") or {}).get("self") or {})["pe"] <= 300 else [])),
                "note": "目标市值=TTM归母×目标PE;参考价=目标市值/股本(原EPS×PE并入);可比=同申万三级行业市值前三"},
        },
        "default_params": DEFAULT_PARAMS,
        "dcf_matrix": dcf_matrix,      # v2.6 敏感性矩阵(WACC×永续g;FCF≤0 为 None)
        "liq_discount": LIQ_DISCOUNT,  # JS 清算滑杆重算用(与 Python 同表)
    }


# ══════════════════════════ v2 模块:报告组装 ══════════════════════════

def build_report(doc: dict) -> dict:
    """v2 完整报告 JSON(render.py 的唯一输入)。"""
    from glossary import GLOSSARY
    calc = build_calc(doc)
    matrix = build_matrix(doc)
    name = (doc.get("meta", {}).get("quote") or {}).get("name") \
        or (doc.get("balance") or [{}])[0].get("name") \
        or doc.get("meta", {}).get("code")
    return {
        "meta": {
            "code": doc["meta"]["code"], "name": name,
            "quote": doc["meta"].get("quote") or {},
            "latest_period": calc["latest"].get("period"),
            "latest_report_type": calc["latest"].get("report_type"),
            "notice_date": calc["latest"].get("notice_date"),
            "fetched_at": doc["meta"].get("fetched_at"),
            "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        },
        "quarters": matrix["quarters"],
        "raw_matrix": matrix,
        "derived": build_derived(doc),
        "v21": build_v21(doc, matrix),
        "mainind_raw": doc.get("mainind", [])[:2],
        "dividend_raw": doc.get("dividend", [])[:8],
        "shoubashou": build_shoubashou(doc),
        "valuation": build_valuation(doc),
        "glossary": GLOSSARY,   # v3.0 学习模式:字段词典(渲染层释义卡用)
        "health_card": {
            "score_sheet": calc["score_sheet"],
            "cash_check": calc["cash_check"],
            "health": calc["health"],
            "advanced": calc["advanced"],
            "engines": calc["engines"],
            "stress_decompress": calc["stress_decompress"],
            "phase": calc["phase"],
            "techniques": calc["techniques"],
        },
    }


# ══════════════════════════ v2.1 模块:理杏仁对标补充 ══════════════════════════

V21_DIRECTION = {"core_profit": 1, "core_profit_margin": 1, "ebit": 1, "operate_profit_margin": 1,
                 "effective_tax_rate": -1, "four_fee_ratio": -1, "rd_over_profit": 0,
                 "nwc": 1, "cash_ratio2": 1, "cur_asset_ratio": 0, "cash_asset_ratio": 0,
                 "noncur_asset_ratio": 0, "heavy_asset_ratio": 0, "equity_ratio": 1, "cur_liab_ratio": -1,
                 "ps_ttm": -1, "pe_deduct_ttm": -1, "pb_ex_goodwill": -1, "dividend_yield": 1, "payout_ratio": 0,
                 # v2.4 自算周转家族+ROTA+员工人均
                 "contract_asset_days": -1, "contract_liab_days": -1, "note_rece_days": -1,
                 "finance_rece_days": -1, "note_payable_days": 1, "equity_turnover_days": -1,
                 "curasset_days": -1, "rota": 1, "emp_num": 0, "rev_per_capita": 1,
                 "np_per_capita": 1, "salary_per_capita": 0}

# 官方综合组字段配置: (源字段, 行key, 名称, unit, direction, scale)
MAININD_FIELDS = [
    ("ROEJQ", "w_roe", "加权ROE(官方)", "%", 1, 1), ("ROEKCJQ", "w_roe_deduct", "加权扣非ROE(官方)", "%", 1, 1),
    ("ROIC", "w_roic", "ROIC(官方)", "%", 1, 1), ("ZZCJLL", "w_roa", "ROA(官方)", "%", 1, 1),
    ("QYCS", "w_leverage", "权益乘数(官方)", "×", 0, 1), ("XSMLL", "w_gm", "毛利率(官方,累计)", "%", 1, 1),
    ("XSJLL", "w_nm", "净利率(官方,累计)", "%", 1, 1), ("LD", "w_current", "流动比率(官方)", "×", 1, 1),
    ("SD", "w_quick", "速动比率(官方,仅扣存货)", "×", 1, 1), ("XJLLB", "w_cash", "现金比率(官方)", "×", 1, 1),
    ("GUARD_SPEED_RATIO", "w_guard_quick", "保守速动比率(官方)", "×", 1, 1),
    ("CHZZTS", "w_inv_days", "存货周转天数(官方)", "天", -1, 1), ("YSZKZZTS", "w_rece_days", "应收周转天数(官方)", "天", -1, 1),
    ("PAYABLE_TDAYS", "w_pay_days", "应付周转天数(官方)", "天", 1, 1), ("ZZCZZTS", "w_ta_days", "总资产周转天数(官方)", "天", -1, 1),
    ("OPERATE_CYCLE", "w_cycle", "营业周期(官方)", "天", -1, 1), ("LIQUIDATION_RATIO", "w_liq_ratio", "清算价值比率(官方)", "%", 1, 1),
    ("INTEREST_DEBT_RATIO", "w_intdebt", "有息负债率(官方)", "%", -1, 1), ("FC_LIABILITIES", "w_cash_curliab", "货币资金/流动负债(官方)", "%", 1, 1),
    ("CL_TL", "w_curliab_pct", "流动负债占总负债(官方)", "%", -1, 1),
    ("FCFF_FORWARD", "w_fcff", "FCFF企业自由现金流(官方)", "亿", 1, 1e-8), ("FCFF_BACK", "w_fcfe", "FCFE股权自由现金流(官方)", "亿", 1, 1e-8),
    ("INTSTCOVRATE", "w_int_cover", "利息保障倍数(官方)", "×", 1, 1),
    ("DJD_TOI_QOQ", "w_rev_qoq", "单季营收环比(官方)", "%", 1, 1), ("DJD_DPNP_QOQ", "w_np_qoq", "单季归母环比(官方)", "%", 1, 1),
    ("MGZBGJ", "w_ps_capital", "每股资本公积(官方)", "元", 0, 1), ("MGWFPLR", "w_ps_undist", "每股未分配利润(官方)", "元", 1, 1),
    ("MGJYXJJE", "w_ps_ocf", "每股经营现金流(官方,累计)", "元", 1, 1),
    # v2.4 同花顺全量指标对标补齐(2026-12-30 用户清单;官方接口直出)
    ("PREPAID_ACCOUNTS_TDAYS", "w_prepay_days", "预付账款周转天数(官方)", "天", -1, 1),
    ("FIXED_ASSET_TR", "w_fixed_tr", "固定资产周转率(官方)", "×", 1, 1),
    ("CURRENT_ASSET_TR", "w_curasset_tr", "流动资产周转率(官方)", "×", 1, 1),
    ("NCO_OP", "w_nco_op", "经营净额/营业利润(官方)", "×", 1, 1),
    ("NCO_FIXED", "w_nco_fixed", "经营净额/固定资产(官方)", "×", 1, 1),
    ("SS_TA", "w_ss_ta", "销售收现/总资产(官方)", "×", 1, 1),
    ("SS_OI", "w_ss_oi", "收现比(官方,累计)", "×", 1, 1),
    ("NCO_NETPROFIT", "w_nco_np", "净现比(官方,累计)", "×", 1, 1),
    ("BPS", "w_bps", "每股净资产BPS(官方)", "元", 1, 1),
    ("TA_YOYRATIO_PK", "w_ta_yoy", "总资产同比(官方)", "%", 1, 1),
    ("EQUITY_YOYRATIO_PK", "w_equity_yoy", "净资产同比(官方)", "%", 1, 1),
    ("OI_YOYRATIO_PK", "w_oi_yoy", "营收累计同比(官方)", "%", 1, 1),
    ("MLR", "w_gross_profit", "毛利润额(官方)", "亿", 1, 1e-8),
    ("PER_EBIT", "w_per_ebit", "市现率市值/EBIT(官方)", "×", -1, 1),
]

NOTE_FIELDS = [("fa_depr", "固定资产折旧"), ("ir_depr", "投资性房地产折旧"), ("oilgas_depr", "油气折耗/生物资产折旧"),
               ("ia_amortize", "无形资产摊销"), ("lpe_amortize", "长期待摊费用摊销"), ("useright_amortize", "使用权资产折旧"),
               ("defer_income_amortize", "递延收益摊销"), ("asset_impairment_res", "资产减值准备"),
               ("inventory_reduce", "存货的减少"), ("operate_rece_reduce", "经营性应收项目的减少"), ("operate_payable_add", "经营性应付项目的增加")]


def build_v21(doc: dict, matrix: dict) -> dict:
    """v2.1 理杏仁对标补充组。口径注意: 衍生补充/附注/官方组均为**报告期累计或时点口径**
    (与矩阵单季口径互补, 理杏仁同款); 附注仅半年报/年报有值(半年频,诚实缺省)。
    v2.3: 内部窗口扩至 8 季(展示4季+去年同期),yoy 由 i vs i+4 现算——下钻弹窗同比列不再恒 '--'。"""
    qs = matrix["quarters"]
    # v2.3:内部窗口扩至 8 季(展示4季+各自去年同期),同比由 i vs i+4 现算——不再恒 '--'
    qs8 = qs + [f"{int(q[:4]) - 1}Q{q[-1]}" for q in qs]
    inc_rows = {r["period"][:7]: r for r in doc.get("income", []) if r.get("period")}
    bal_rows = {r["period"][:7]: r for r in doc.get("balance", []) if r.get("period")}
    cf_rows = {r["period"][:7]: r for r in doc.get("cashflow", []) if r.get("period")}

    def _qoq_series(vals, unit):
        """由自身4季序列现算环比(新→旧,vals[i+1]=上季):%类=百分点差,其余=变化率(两期同正防负基数失真);
        最老一季无基数=None。2026-12-29 用户口径:②区矩阵/下钻统一环比"""
        out = []
        for i, v in enumerate(vals):
            p = vals[i + 1] if i + 1 < len(vals) else None
            if v is None or p is None:
                out.append(None)
            elif unit == "%":
                out.append(round(v - p, 2))
            else:
                out.append(round((v / p - 1) * 100, 2) if v > 0 and p > 0 else None)
        return out

    def _yoy_series8(vals8, unit):
        """v2.3:由8期序列(今年4+去年4)现算同比——前 n 期 vs 第 i+n 期(去年同期)。
        口径对齐 _qoq_series:%类=百分点差,数值类=变化率(两期同正防负基数失真)。
        长度≤4(单值行/被剔除行)诚实返回 None,不造数。"""
        n = len(vals8) - 4
        if n <= 0:
            return [None] * len(vals8)
        out = []
        for i in range(n):
            v, p = vals8[i], vals8[i + n]
            if v is None or p is None:
                out.append(None)
            elif unit == "%":
                out.append(round(v - p, 2))
            else:
                out.append(round((v / p - 1) * 100, 2) if v > 0 and p > 0 else None)
        return out

    def row(key, name, unit, vals8):
        """v2.3:vals8=展示期+去年同期(8期)或单值行(≤4期)。values 取展示期,yoy 由 8 期现算。
        v2.3.1:qoq 也用 8 期全长算(展示序列与去年同期序列恰好首尾相接,最老展示季的环比=vs 去年展示窗前一季)。"""
        n = max(len(vals8) - 4, 0)
        vals = vals8[:n] if n else vals8
        qoq = _qoq_series(vals8, unit)[:n] if n else _qoq_series(vals, unit)
        return {"key": key, "name": name, "unit": unit, "direction": V21_DIRECTION.get(key, 0),
                "values": vals, "yoy": _yoy_series8(vals8, unit), "qoq": qoq}

    # quarters 元素形如 '2026Q3', period_of→'2026-09-30', [:7]='2026-09';qs8=今年4季+去年4季
    inc = [inc_rows.get(period_of(q)[:7], {}) for q in qs8]
    bal = [bal_rows.get(period_of(q)[:7], {}) for q in qs8]
    cf = [cf_rows.get(period_of(q)[:7], {}) for q in qs8]

    def _r2(x):
        return round(x, 2) if isinstance(x, (int, float)) else None

    # ── 盈利能力·补充(累计) ──
    def core_profit(i):
        r, tc = inc[i].get("revenue"), inc[i].get("total_operate_cost")
        if r is None or tc is None:
            return None
        return round(r - tc + (inc[i].get("other_income") or 0) - abs(inc[i].get("asset_impairment_loss") or 0), 2)
    def ebit(i):
        tp, fe = inc[i].get("total_profit"), inc[i].get("finance_expense")
        return round(tp + fe, 2) if tp is not None and fe is not None else None
    def four_fee(i):
        parts = [x for x in (inc[i].get("sale_expense"), inc[i].get("manage_expense"),
                             inc[i].get("finance_expense"), inc[i].get("research_expense")) if x is not None]
        return round(sum(parts), 4) if parts else None
    core = [core_profit(i) for i in range(8)]
    profit_comp = [
        row("core_profit", "核心利润(累计)", "亿", core),
        row("core_profit_margin", "核心利润率", "%", [_r2((core[i] or 0) * 100 / inc[i]["revenue"]) if core[i] is not None and inc[i].get("revenue") else None for i in range(8)]),
        row("ebit", "EBIT息税前利润(累计)", "亿", [ebit(i) for i in range(8)]),
        row("operate_profit_margin", "营业利润率", "%", [ratio(inc[i].get("operate_profit"), inc[i].get("revenue"), pct=True) for i in range(8)]),
        row("effective_tax_rate", "有效税率", "%", [ratio(inc[i].get("income_tax"), inc[i].get("total_profit"), pct=True) for i in range(8)]),
        row("four_fee_ratio", "总营业费用率(四费)", "%", [ratio(four_fee(i), inc[i].get("revenue"), pct=True) for i in range(8)]),
        row("rd_over_profit", "研发费占利润总额", "%", [ratio(inc[i].get("research_expense"), inc[i].get("total_profit"), pct=True) for i in range(8)]),
    ]

    # ── 偿债·补充(时点) ──
    debt_comp = [
        row("nwc", "净营运资本(流动-流动负债)", "亿", [_r2((bal[i].get("total_current_assets") or 0) - (bal[i].get("total_current_liab") or 0)) if bal[i].get("total_current_assets") is not None else None for i in range(8)]),
        row("cash_ratio2", "现金比率(货币/流动负债)", "×", [ratio(bal[i].get("monetary_funds"), bal[i].get("total_current_liab")) for i in range(8)]),
    ]

    # ── 结构占比(时点) ──
    struct = [
        row("cur_asset_ratio", "流动资产/总资产", "%", [ratio(bal[i].get("total_current_assets"), bal[i].get("total_assets"), pct=True) for i in range(8)]),
        row("cash_asset_ratio", "货币资金/总资产", "%", [ratio(bal[i].get("monetary_funds"), bal[i].get("total_assets"), pct=True) for i in range(8)]),
        row("noncur_asset_ratio", "非流动资产/总资产", "%", [ratio(bal[i].get("total_noncurrent_assets"), bal[i].get("total_assets"), pct=True) for i in range(8)]),
        row("heavy_asset_ratio", "重资产占比(固定+在建)", "%", [ratio(round((bal[i].get("fixed_asset") or 0) + (bal[i].get("cip") or 0), 2) if bal[i].get("fixed_asset") is not None else None, bal[i].get("total_assets"), pct=True) for i in range(8)]),
        row("equity_ratio", "股东权益/总资产", "%", [ratio(bal[i].get("total_equity"), bal[i].get("total_assets"), pct=True) for i in range(8)]),
        row("cur_liab_ratio", "流动负债/总负债", "%", [ratio(bal[i].get("total_current_liab"), bal[i].get("total_liabilities"), pct=True) for i in range(8)]),
    ]

    # ── 估值补充 ──
    val = build_valuation(doc)["inputs"]
    q = (doc.get("meta", {}).get("quote") or {})
    cap = val.get("market_cap")
    def _ttm(key):
        r = next((x for x in matrix["income"] if x["key"] == key), None)
        return round(sum(v or 0 for v in r["values"]), 2) if r else None
    ttm_rev = _ttm("revenue")
    ttm_deduct = _ttm("deduct_netprofit")
    b0 = bal[0]
    bv_ex_gw = round((b0.get("parent_equity") or 0) - (b0.get("goodwill") or 0), 2) if b0.get("parent_equity") is not None else None
    # 股息率: 近12月派息/现价; 分红率: 近12月派息总额/TTM归母
    div_yield = div_payout = None
    dv = doc.get("dividend") or []
    if dv and q.get("price"):
        from datetime import datetime, timedelta
        now = datetime.now()
        for d in dv:
            try:
                rd = datetime.strptime((d.get("REPORT_DATE") or "")[:10], "%Y-%m-%d")
            except ValueError:
                continue
            if now - rd <= timedelta(days=365):
                per_share = (d.get("PRETAX_BONUS_RMB") or 0) / 10
                div_yield = round(per_share / q["price"] * 100, 2)
                if val.get("ttm_parent"):
                    total = per_share * (val.get("total_shares") or 0)
                    div_payout = round(total / val["ttm_parent"] * 100, 2)
                break
    val_comp = [
        row("ps_ttm", "PS(市值/TTM营收)", "×", [ratio(cap, ttm_rev) if cap and ttm_rev else None]),
        row("pe_deduct_ttm", "PE-TTM(扣非)", "×", [ratio(cap, ttm_deduct) if cap and ttm_deduct else None]),
        row("pb_ex_goodwill", "PB(不含商誉)", "×", [ratio(cap, bv_ex_gw) if cap and bv_ex_gw else None]),
        row("dividend_yield", "股息率(近12月)", "%", [div_yield]),
        row("payout_ratio", "分红率(近12月/TTM归母)", "%", [div_payout]),
    ]

    # ── 现金附注(半年频, 累计口径) + EBITDA ──
    # v2.2 源端同值回填防护:东财曾把合并行"固定资产折旧、油气折耗、生产性生物资产折旧"的值
    # 同时回填进 FA_IR_DEPR 与 OILGAS_BIOLOGY_DEPR(恒力重工 2026 中报实测逐期同值),
    # 直接求和会重复计入折旧、EBITDA 虚高。三条折旧行 4 期序列完全相同 → 只保留首条,其余置"--"。
    def _seq_of(k):
        return tuple(round(cf[i][k], 6) if isinstance(cf[i].get(k), (int, float)) else None for i in range(8))
    _seen_seqs, depr_dup = [], set()
    for _k in ("fa_depr", "ir_depr", "oilgas_depr"):
        _s = _seq_of(_k)
        if not any(v is not None for v in _s):
            continue
        if _s in _seen_seqs:
            depr_dup.add(_k)
        else:
            _seen_seqs.append(_s)
    note_rows = []
    for key, name in NOTE_FIELDS:
        if key in depr_dup:
            note_rows.append(row(key, f"{name}(附注·源端同值重复,已剔除)", "亿", [None] * 4))
            continue
        vals = [_r2(cf[i].get(key)) if isinstance(cf[i].get(key), (int, float)) else (round(cf[i][key] / 1e8, 2) if cf[i].get(key) and abs(cf[i][key]) > 1e6 else cf[i].get(key)) for i in range(8)]
        note_rows.append(row(key, f"{name}(附注)", "亿", vals))
    def da_total(i):
        parts = [cf[i].get(k) for k in ("fa_depr", "ir_depr", "oilgas_depr", "ia_amortize", "lpe_amortize", "useright_amortize") if k not in depr_dup]
        return round(sum(p for p in parts if p is not None), 2) if any(p is not None for p in parts) else None
    da = [da_total(i) for i in range(8)]
    eb = [ebit(i) for i in range(8)]
    note_rows += [
        row("da_total", "折旧摊销合计(附注)", "亿", da),
        row("ebitda", "EBITDA(EBIT+折旧摊销)", "亿", [round(eb[i] + da[i], 2) if eb[i] is not None and da[i] is not None else None for i in range(8)]),
        row("ebitda_margin", "EBITDA利润率", "%", [ratio(round(eb[i] + da[i], 2) if eb[i] is not None and da[i] is not None else None, inc[i].get("revenue"), pct=True) for i in range(8)]),
    ]

    # ── 综合能力(官方口径, mainind 8期窗口对齐) ──
    mi_map = {m.get("period", "")[:7]: m for m in doc.get("mainind") or []}
    # v2.3.1:ROE 加权系官方个别期缺失(恒力 2025-03-31 ROEJQ/ROEKCJQ 源空,借壳重组期未覆盖)
    # → 同比基数回退自算"单季年化ROE"(单季归母×4/期末归母权益,口径差=加权vs期末,组注说明)
    _inc_sorted = sorted((r for r in doc.get("income", []) if r.get("period")),
                         key=lambda r: r["period"], reverse=True)
    _np_q = {}
    for i, r in enumerate(_inc_sorted):
        if int(r["period"][5:7]) == 3:
            _np_q[q_label(r["period"])] = r
        elif i + 1 < len(_inc_sorted):
            p = _inc_sorted[i + 1]
            _np_q[q_label(r["period"])] = {k: sub(r.get(k), p.get(k))
                                           for k in ("parent_netprofit", "deduct_netprofit")}

    def _self_roe(qt, deduct=False):
        q = _np_q.get(qt) or {}
        b = bal_rows.get(period_of(qt)[:7]) or {}
        npf = q.get("deduct_netprofit" if deduct else "parent_netprofit")
        # 微权益/负权益(|eq|<1亿,借壳壳资源)年化ROE是天文数字(实测松发2025Q1权益-0.19亿→-5250%),
        # 诚实返回None(同v2.2低基数抑制精神)
        if npf is None or not b.get("parent_equity") or abs(b["parent_equity"]) < 1:
            return None
        return round(npf * 4 / b["parent_equity"] * 100, 2)

    _MI_FALLBACK = {"w_roe": lambda qt: _self_roe(qt), "w_roe_deduct": lambda qt: _self_roe(qt, True)}
    mi_rows = []
    for src, key, name, unit, direction, scale in MAININD_FIELDS:
        vals8 = []
        for qt in qs8:
            m = mi_map.get(period_of(qt)[:7]) or {}
            v = m.get(src)
            vals8.append(round(v * scale, 2) if isinstance(v, (int, float)) else None)  # scale=乘数(元→亿=1e-8)
        r = row(key, name, unit, vals8)
        r["direction"] = direction
        # 同比: 官方值优先;ROE 加权系缺失时回退自算(值列保持官方原样,仅基数回填)
        yoy = []
        for i in range(max(len(vals8) - 4, 0)):
            v, vy = vals8[i], vals8[i + 4] if i + 4 < len(vals8) else None
            if vy is None and key in _MI_FALLBACK and isinstance(v, (int, float)):
                vy = _MI_FALLBACK[key](qs8[i + 4])
            if isinstance(v, (int, float)) and isinstance(vy, (int, float)):
                if unit == "%":
                    # %类 pct 差;单期 |v|或|vy|>500pct 系壳→资产注入式暴增基数,pct差是天文数字,抑制(v2.2低基数精神)
                    yoy.append(round(v - vy, 2) if abs(v) <= 500 and abs(vy) <= 500 else None)
                else:
                    yoy.append(round((v / vy - 1) * 100, 2) if v > 0 and vy > 0 else None)
            else:
                yoy.append(None)
        r["yoy"] = yoy if yoy else [None] * len(r["values"])
        mi_rows.append(r)

    # ── 员工与人均(最新披露口径;v2.4 东财公司概况接口 EMP_NUM,人数随年报更新)──
    emp_comp = []
    emp = (doc.get("orginfo") or {}).get("emp_num")

    def _ttm_of(section, key):
        r = next((x for x in matrix[section] if x["key"] == key), None)
        return round(sum(v or 0 for v in (r or {}).get("values", [])), 4) if r else None

    if emp:
        ttm_rev_p = _ttm_of("income", "revenue")
        ttm_np_p = _ttm_of("income", "parent_netprofit")
        ttm_salary = _ttm_of("cashflow", "pay_staff_cash")
        emp_comp = [
            row("emp_num", "员工人数(最新披露)", "人", [emp]),
            row("rev_per_capita", "人均营收(TTM)", "万元/人", [round(ttm_rev_p * 1e8 / emp / 1e4, 1) if ttm_rev_p else None]),
            row("np_per_capita", "人均归母净利(TTM)", "万元/人", [round(ttm_np_p * 1e8 / emp / 1e4, 1) if ttm_np_p else None]),
            row("salary_per_capita", "人均薪酬(TTM支付职工现金口径)", "万元/人", [round(ttm_salary * 1e8 / emp / 1e4, 1) if ttm_salary else None]),
        ]

    return {"盈利能力·补充": profit_comp, "偿债·补充": debt_comp, "结构占比": struct,
            "估值补充": val_comp, "现金附注(半年频)": note_rows, "综合能力(官方口径)": mi_rows,
            "员工与人均(最新披露)": emp_comp}
