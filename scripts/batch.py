#!/usr/bin/env python3
"""three-sheets batch · 全市场筛选标的的批量三表分型

东财 datacenter 支持 SECUCODE in (...) 多标的过滤 → 每批一次调用,
总调用量 ~19 次处理 400+ 只(对比逐只 F10 的 1200+ 次)。
口径与 read.py 完全一致(难看解压三证据 + 投入期/收获期/垫资续命分型)。

    python3 batch.py [--yoy 40] [--top 500] [--output batch.json]
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime

BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
Q3, LAST_YEAR_END = "2026-09-30", "2025-12-31"
INC_DATES = ['2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31', '2025-09-30']
BATCH = 90  # 每批标的数(URL 长度安全)


def api(params: dict) -> list:
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return ((json.loads(resp.read().decode("utf-8")) or {}).get("result") or {}).get("data") or []


def y(suffix_code: str) -> float:
    return round(suffix_code / 1e8, 2) if isinstance(suffix_code, (int, float)) else None


def sub(a, b):
    return round(a - b, 2) if a is not None and b is not None else None


def ratio(a, b, pct=False):
    if a is None or b in (None, 0):
        return None
    return round(a / b * 100, 1) if pct else round(a / b, 2)


def screen(min_yoy: int, top: int):
    """① 双闸门筛选:营收与归母 YTD 同比均 > min_yoy,按归母规模排序。1 次调用。"""
    rows = api({
        "reportName": "RPT_LICO_FN_CPD", "columns": "ALL",
        "filter": f"(REPORTDATE='{Q3}')(YSTZ>{min_yoy})(SJLTZ>{min_yoy})",
        "sortColumns": "PARENT_NETPROFIT", "sortTypes": -1,
        "pageSize": top, "pageNumber": 1,
    })
    out = []
    for r in rows:
        out.append({
            "code": r["SECURITY_CODE"], "secucode": r["SECUCODE"], "name": r["SECURITY_NAME_ABBR"],
            "board": r.get("BOARD_NAME") or "",
            "rev_yi": y(r["TOTAL_OPERATE_INCOME"]), "rev_yoy": round(r["YSTZ"], 1),
            "np_yi": y(r["PARENT_NETPROFIT"]), "np_yoy": round(r["SJLTZ"], 1),
            "gm_pct": round(r["XSMLL"], 1) if r.get("XSMLL") else None,  # 累计毛利率
            "is_finance": any(k in (r.get("BOARD_NAME") or "") + r["SECURITY_NAME_ABBR"]
                              for k in ("证券", "银行", "保险", "金融")),
        })
    return out


def pull_batches(secucodes: list, report_name: str, columns: str, dates: list) -> dict:
    """分批拉取,返回 {secucode: {date: {field: 亿}}}。in 过滤 + 多日期,每批一次调用。"""
    by_date = ",".join(f"'{d}'" for d in dates)
    merged = {}
    for i in range(0, len(secucodes), BATCH):
        chunk = secucodes[i:i + BATCH]
        codes = ",".join(f'"{c}"' for c in chunk)
        rows = api({
            "reportName": report_name, "columns": columns,
            "filter": f"(SECUCODE in ({codes}))(REPORT_DATE in ({by_date}))",
            "pageSize": BATCH * len(dates) + 10, "pageNumber": 1,
        })
        for r in rows:
            d = (r.get("REPORT_DATE") or "")[:10]
            merged.setdefault(r["SECUCODE"], {})[d] = {
                k: y(v) for k, v in r.items()
                if k not in ("SECUCODE", "REPORT_DATE") and isinstance(v, (int, float))}
        time.sleep(0.3)
    return merged


BAL_COLS = "SECUCODE,REPORT_DATE,MONETARYFUNDS,SHORT_LOAN,NONCURRENT_LIAB_1YEAR,LONG_LOAN,ACCOUNTS_RECE,INVENTORY,CONTRACT_LIAB,CIP,FIXED_ASSET,CAPITAL_RESERVE,SHARE_CAPITAL,TOTAL_ASSETS,TOTAL_LIABILITIES,TOTAL_PARENT_EQUITY"
INC_COLS = "SECUCODE,REPORT_DATE,NOTICE_DATE,TOTAL_OPERATE_INCOME,OPERATE_COST,PARENT_NETPROFIT,DEDUCT_PARENT_NETPROFIT,NETPROFIT"
CF_COLS = "SECUCODE,REPORT_DATE,SALES_SERVICES,NETCASH_OPERATE,CONSTRUCT_LONG_ASSET"


def _sq(rows, keys):
    """5期累计→近2单季+去年同季(口径同 read.py 差分)。"""
    order = ['2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30']
    out = {}
    prev_map = {'2026-09-30': '2026-06-30', '2026-06-30': '2026-03-31', '2026-03-31': '2025-12-31'}
    for d in order[1:]:
        p = prev_map[d]
        if d in rows and p in rows:
            out[d[5:7]] = {k: y(rows[d].get(k)) - y(rows[p].get(k)) if rows[d].get(k) is not None and rows[p].get(k) is not None else None for k in keys}
    if '2025-09-30' in rows and '2025-06-30' not in rows:
        pass
    return out


def classify(one: dict) -> dict:
    """单标的解压+分型+引擎(口径同 read.py)。"""
    b, b0, inc, cf = one.get("bal_q3", {}), one.get("bal_ye", {}), one.get("inc_q3", {}), one.get("cf_q3", {})
    short_debt = round((b.get("SHORT_LOAN") or 0) + (b.get("NONCURRENT_LIAB_1YEAR") or 0), 2) or None
    int_debt = round((short_debt or 0) + (b.get("LONG_LOAN") or 0), 2) or None
    cover = ratio(b.get("MONETARYFUNDS"), short_debt)
    dar = ratio(b.get("TOTAL_LIABILITIES"), b.get("TOTAL_ASSETS"), pct=True)
    npc = ratio(cf.get("NETCASH_OPERATE"), inc.get("NETPROFIT"))
    c2s = ratio(cf.get("SALES_SERVICES"), inc.get("TOTAL_OPERATE_INCOME"))
    capex_ocf = ratio(cf.get("CONSTRUCT_LONG_ASSET"), cf.get("NETCASH_OPERATE"))

    cl_delta = sub(b.get("CONTRACT_LIAB"), b0.get("CONTRACT_LIAB"))
    d_liab = sub(b.get("TOTAL_LIABILITIES"), b0.get("TOTAL_LIABILITIES"))
    d_int = sub(int_debt, round((b0.get("SHORT_LOAN") or 0) + (b0.get("NONCURRENT_LIAB_1YEAR") or 0) + (b0.get("LONG_LOAN") or 0), 2))
    int_pct = ratio(d_int, d_liab, pct=True) if d_liab and d_liab > 0 else None
    to_capacity = round((sub(b.get("CIP"), b0.get("CIP")) or 0) + (sub(b.get("FIXED_ASSET"), b0.get("FIXED_ASSET")) or 0), 2)
    to_rece = sub(b.get("ACCOUNTS_RECE"), b0.get("ACCOUNTS_RECE"))

    # 难看解压
    stress = None
    if (cover is not None and cover < 1) or (dar is not None and dar > 70):
        e1 = (cf.get("NETCASH_OPERATE") or 0) > 0 and npc is not None and npc > 1
        e2 = cl_delta is not None and cl_delta > 0
        e3 = int_pct is not None and int_pct < 50
        n = sum([e1, e2, e3])
        stress = "扩张性难看" if n == 3 else ("衰退性难看" if n <= 1 else "混合/待证")
    # 分型
    if capex_ocf is not None and capex_ocf > 1:
        phase = "投入期" if (to_capacity or 0) > (to_rece or 0) else "垫资续命期"
    elif capex_ocf is not None and capex_ocf > 0.5:
        phase = "收获期+中期扩产"
    else:
        phase = "收获期"
    # ── 增长潜力引擎(batch 近似版, v1.3) ──
    sq = one.get("sq", {})
    q3s, q2s = sq.get("09", {}), sq.get("06", {})
    py = one.get("py_q3", {})
    gm3 = None
    rev_yoy_acc = None
    low_base = (py.get("TOTAL_OPERATE_INCOME") or 99) < 10 or (py.get("PARENT_NETPROFIT") or 99) < 1 if py else False
    if q3s.get("TOTAL_OPERATE_INCOME") and q3s.get("OPERATE_COST") is not None:
        gm3 = round((1 - q3s["OPERATE_COST"] / q3s["TOTAL_OPERATE_INCOME"]) * 100, 1)
    e_order = cl_delta is not None and cl_delta > 0
    fa_b, cip_b = b.get("FIXED_ASSET"), b.get("CIP")
    cap_mult = round((fa_b + cip_b) / fa_b, 2) if fa_b and cip_b is not None else None
    e_capacity = (cap_mult or 0) > 1.5
    d_raise = ((b.get("CAPITAL_RESERVE") or 0) - (b0.get("CAPITAL_RESERVE") or 0)) + ((b.get("SHARE_CAPITAL") or 0) - (b0.get("SHARE_CAPITAL") or 0))
    e_ammo = (capex_ocf is not None and capex_ocf < 1) or (cover is not None and cover > 3) or d_raise > 0.5
    e_clean = npc is not None and npc >= 0.5 and phase != "垫资续命期"
    engines = {"e_order": e_order, "e_capacity": e_capacity, "e_ammo": e_ammo, "e_clean": e_clean,
               "cap_mult": cap_mult, "gm3": gm3, "low_base": low_base,
               "engines_lit": sum([e_order, e_capacity, e_ammo, e_clean])}
    return {"cover": cover, "npc": npc, "c2s": c2s, "capex_ocf": capex_ocf, "dar": dar,
            **engines,
            "cl_delta": cl_delta, "cl_pct": ratio(cl_delta, b0.get("CONTRACT_LIAB"), pct=True),
            "int_debt_ratio": ratio(int_debt, b.get("TOTAL_ASSETS"), pct=True),
            "to_capacity": to_capacity, "to_rece": to_rece,
            "stress": stress, "phase": phase}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yoy", type=int, default=40)
    ap.add_argument("--top", type=int, default=500)
    ap.add_argument("--output", default="-")
    args = ap.parse_args()

    stocks = screen(args.yoy, args.top)
    print(f"① 筛选: 营收&归母 YTD 同比>{args.yoy}% 共 {len(stocks)} 只(1 次调用)", file=sys.stderr)

    codes = [s["secucode"] for s in stocks if not s["is_finance"]]
    n_fin = sum(1 for s in stocks if s["is_finance"])
    n_batches = (len(codes) + BATCH - 1) // BATCH
    print(f"② 批量拉三表: 非金融 {len(codes)} 只 ÷{BATCH}/批 = {n_batches}批×3接口(GBALANCE带两期) ≈ {n_batches*3} 次调用", file=sys.stderr)

    bal = pull_batches(codes, "RPT_F10_FINANCE_GBALANCE", BAL_COLS, [Q3, LAST_YEAR_END])
    inc = pull_batches(codes, "RPT_F10_FINANCE_GINCOME", INC_COLS, INC_DATES)
    cf = pull_batches(codes, "RPT_F10_FINANCE_GCASHFLOW", CF_COLS, [Q3])

    results = []
    for s in stocks:
        if s["is_finance"]:
            results.append({**s, "phase": "金融·不适用", "stress": None})
            continue
        sc = s["secucode"]
        inc_rows = inc.get(sc, {})
        # 2025同季(Q3'25)的上一期是 H1'25 — pull 未含, 用净利差额近似去年单季不可得时跳过
        one = {"bal_q3": bal.get(sc, {}).get(Q3, {}), "bal_ye": bal.get(sc, {}).get(LAST_YEAR_END, {}),
               "inc_q3": inc_rows.get(Q3, {}), "cf_q3": cf.get(sc, {}).get(Q3, {}),
               "sq": {d[5:7]: {k: ((inc_rows[d].get(k) or 0) - (inc_rows[p].get(k) or 0))
                          for k in ("TOTAL_OPERATE_INCOME", "OPERATE_COST", "PARENT_NETPROFIT")}
                      for d, p in (("2026-09-30", "2026-06-30"), ("2026-06-30", "2026-03-31")) if d in inc_rows and p in inc_rows},
               "py_q3": inc_rows.get("2025-09-30", {})}
        if not one["bal_q3"]:
            results.append({**s, "phase": "数据缺失", "stress": None})
            continue
        results.append({**s, **classify(one)})

    doc = {"meta": {"fetched_at": datetime.now().isoformat(timespec="seconds"), "unit": "亿元",
                    "criteria": f"2026Q3 YTD 营收&归母同比>{args.yoy}%", "count": len(results),
                    "api_calls": 1 + n_batches * 3},
           "items": results}
    payload = json.dumps(doc, ensure_ascii=False, indent=1)
    if args.output == "-":
        print(payload)
    else:
        open(args.output, "w", encoding="utf-8").write(payload)
        print(f"✓ {len(results)} 只 -> {args.output}(总调用 {1 + n_batches * 3} 次)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
