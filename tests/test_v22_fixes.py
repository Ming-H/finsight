"""v2.2 复查修复回归(2026-12-29):

1. 期初/期末现金及等价物改时点口径(此前误按流量差分,期末现金显示成单季净增量)
2. 现金附注科目移出原始矩阵(下钻路由修复+折叠名单不再出现假"无数据")
3. 折旧三行源端同值去重(东财合并行回填陷阱,EBITDA 不再虚高)
4. 低基数(|基|<0.01亿)同比/环比抑制
5. 增量拆表全量侧(分型/排雷的应收增量不再被 top6 截断成伪值)
6. 弹药引擎携带定增事件(点亮归因上卡)
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import (NOTE_FIELDS, _yoy, build_calc, build_matrix, build_v21,
                     incremental_analysis, phase_typing)

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))


def _cf(doc):
    return {r["period"]: r for r in doc["cashflow"]}


# ── 1. CCE 时点口径 ──

def test_end_cce_is_snapshot():
    # 期末现金=各报告期原值(不差分):fixture 8期期末现金 52/45/42/40/38/35/33/32
    M = build_matrix(DOC)
    end = next(r for r in M["cashflow"] if r["key"] == "end_cce")
    assert end["values"] == [52, 45, 42, 40]


def test_begin_cce_is_prev_quarter_end():
    # 期初现金=上季末现金:Q3期初=Q2末45, Q2期初=Q1末42, Q1期初=2025Q4末40, 2025Q4期初=2025Q3末38
    M = build_matrix(DOC)
    beg = next(r for r in M["cashflow"] if r["key"] == "begin_cce")
    assert beg["values"] == [45, 42, 40, 38]


def test_begin_cce_fallback_to_report_begin():
    # 上季末不可得(上季报告缺 end_cce 字段)时退回本期报告 BEGIN_CCE(Q1 的年初语义)
    doc = copy.deepcopy(DOC)
    cf = _cf(doc)
    cf["2026-09-30"]["begin_cce"] = 45.0   # 本期报告的期初
    del cf["2026-06-30"]["end_cce"]        # 上季末取不到 → 触发回退
    M = build_matrix(doc)
    beg = next(r for r in M["cashflow"] if r["key"] == "begin_cce")
    assert beg["values"][0] == 45.0


def test_cce_identity_holds():
    # 恒等式:期末 = 期初 + 净增加额(净增加额=差分后单季值,与两端时点自洽)
    # 累计 cce_add 按真实报告口径构造:各年报告的累计净增 = 期末 − 本年年报期初
    doc = copy.deepcopy(DOC)
    ends = {r["period"]: r["end_cce"] for r in doc["cashflow"]}
    ystart = lambda p: ends.get(f"{int(p[:4]) - 1}-12-31")
    for r in doc["cashflow"]:
        ys = ystart(r["period"])
        if ys is not None:
            r["cce_add"] = round(r["end_cce"] - ys, 4)
    M = build_matrix(doc)
    rows = {r["key"]: r for r in M["cashflow"]}
    en, be, ad = rows["end_cce"]["values"], rows["begin_cce"]["values"], rows["cce_add"]["values"]
    for i in range(4):
        assert en[i] is not None and be[i] is not None and ad[i] is not None
        assert abs(en[i] - be[i] - ad[i]) < 0.02, f"第{i}季 期末{en[i]} ≠ 期初{be[i]}+净增{ad[i]}"


def test_cce_yoy_meaningful():
    # 期末现金同比=对去年同季末(52 vs 38 → +36.84%),不再是"净增加额的同义词"
    M = build_matrix(DOC)
    end = next(r for r in M["cashflow"] if r["key"] == "end_cce")
    assert abs(end["yoy"][0] - 36.84) < 0.01


# ── 2. 附注科目移出原始矩阵 ──

def test_note_fields_not_in_raw_matrix():
    M = build_matrix(DOC)
    note_keys = {k for k, _ in NOTE_FIELDS}
    assert not any(r["key"] in note_keys for r in M["cashflow"])


def test_note_rows_alive_in_v21():
    # 真值仍完整保留在 v21 半年频组
    doc = copy.deepcopy(DOC)
    cf = _cf(doc)
    cf["2026-06-30"]["fa_depr"] = 4.32
    cf["2025-12-31"]["fa_depr"] = 3.96
    v21 = build_v21(doc, build_matrix(doc))
    row = next(r for r in v21["现金附注(半年频)"] if r["key"] == "fa_depr")
    assert row["values"][1] == 4.32 and row["values"][3] == 3.96


# ── 3. 折旧同值去重 ──

def _doc_with_dedup_case():
    doc = copy.deepcopy(DOC)
    cf = _cf(doc)
    for p in ("2026-06-30", "2025-12-31"):
        cf[p]["fa_depr"] = 4.32 if p.startswith("2026") else 3.96
        cf[p]["oilgas_depr"] = cf[p]["fa_depr"]        # 东财同值回填陷阱
        cf[p]["ia_amortize"] = 0.32 if p.startswith("2026") else 0.45
        cf[p]["lpe_amortize"] = 1.39 if p.startswith("2026") else 0.25
    return doc


def test_depr_dedup_drops_duplicate_row():
    v21 = build_v21(_doc_with_dedup_case(), build_matrix(_doc_with_dedup_case()))
    rows = {r["key"]: r for r in v21["现金附注(半年频)"]}
    assert rows["fa_depr"]["values"][1] == 4.32                     # 首行保留
    assert rows["oilgas_depr"]["values"] == [None] * 4              # 同值行剔除
    assert "已剔除" in rows["oilgas_depr"]["name"]                   # 剔除原因上卡


def test_da_total_excludes_duplicate():
    v21 = build_v21(_doc_with_dedup_case(), build_matrix(_doc_with_dedup_case()))
    da = next(r for r in v21["现金附注(半年频)"] if r["key"] == "da_total")
    # H1 = 4.32(固定)+0.32(无形)+1.39(长待摊) = 6.03,不含油气折耗重复的 4.32
    assert da["values"][1] == 6.03
    # FY25 = 3.96+0.45+0.25 = 4.66
    assert da["values"][3] == 4.66


def test_da_total_normal_when_no_dup():
    doc = copy.deepcopy(DOC)
    cf = _cf(doc)
    cf["2026-06-30"]["fa_depr"] = 4.32
    cf["2026-06-30"]["oilgas_depr"] = 0.5   # 不同值 → 都保留
    v21 = build_v21(doc, build_matrix(doc))
    da = next(r for r in v21["现金附注(半年频)"] if r["key"] == "da_total")
    assert da["values"][1] == 4.82
    og = next(r for r in v21["现金附注(半年频)"] if r["key"] == "oilgas_depr")
    assert og["values"][1] == 0.5 and "已剔除" not in og["name"]


# ── 4. 低基数抑制 ──

def test_yoy_tiny_base_suppressed():
    assert _yoy(31.65, 0.0003) is None      # 此前算出 +9934150.0%
    assert _yoy(31.65, 0.005) is None
    assert _yoy(52, 38) is not None
    assert abs(_yoy(52, 38) - 36.84) < 0.01


def test_matrix_balance_yoy_tiny_base():
    doc = copy.deepcopy(DOC)
    # 造一个"长期应付款式"行:去年同季末 0.0003 亿 → 同比必须显示 '--'
    for r in doc["balance"]:
        r.setdefault("long_payable", None)
    b = {r["period"]: r for r in doc["balance"]}
    b["2026-09-30"]["long_payable"] = 31.65
    b["2025-09-30"]["long_payable"] = 0.0003
    M = build_matrix(doc)
    row = next(r for r in M["balance"] if r["key"] == "long_payable")
    assert row["values"][0] == 31.65
    assert row["yoy"][0] is None


# ── 5. 增量全量侧(去 top6 截断伪值) ──

def test_incremental_full_side_keeps_small_receivable():
    doc = copy.deepcopy(DOC)
    for r in doc["balance"]:
        r.setdefault("accounts_rece", None)
        r.setdefault("cip", None)
        r.setdefault("fixed_asset", None)
        r.setdefault("contract_asset", None)
        r.setdefault("prepayment", None)
        r.setdefault("monetary_funds", r.get("monetary_funds"))
    b = {r["period"]: r for r in doc["balance"]}
    # 造 7 个比应收大的增量 + 小应收增量 1.91(此前被 top6 截断成 None→显示 0.00)
    big = {"cip": 184.79, "fixed_asset": 94.11, "monetary_funds": 49.78, "contract_asset": 54.84,
           "inventory": 29.96, "prepayment": 49.33}
    for k, v in big.items():
        b["2026-09-30"][k] = (b["2025-12-31"].get(k) or 0) + v
    b["2026-09-30"]["accounts_rece"] = (b["2025-12-31"].get("accounts_rece") or 0) + 1.91
    inc = incremental_analysis(doc["balance"])
    assert "accounts_rece" in inc["asset_side"]                       # 全量侧有
    assert inc["asset_side"]["accounts_rece"] == 1.91
    pt = phase_typing(1.66, inc)
    assert pt["increment_to_receivable"] == 1.91                      # 分型不再伪装 0.00


# ── 6. 弹药引擎定增事件 ──

def test_engines_ammo_carries_placement_events():
    calc = build_calc(DOC)
    ammo = calc["engines"]["ammo"]
    assert "placement_events" in ammo and isinstance(ammo["placement_events"], list)

    doc = copy.deepcopy(DOC)
    for r in doc["balance"]:
        r.setdefault("capital_reserve", None)
        r.setdefault("share_capital", None)
    b = {r["period"]: r for r in doc["balance"]}
    b["2026-09-30"]["capital_reserve"] = 128.13
    b["2026-06-30"]["capital_reserve"] = 59.19
    b["2026-09-30"]["share_capital"] = 10.19
    b["2026-06-30"]["share_capital"] = 9.71
    calc2 = build_calc(doc)
    events = calc2["engines"]["ammo"]["placement_events"]
    assert events and events[0]["period"] == "2026-09-30"
    assert abs(events[0]["raise_yi"] - 69.42) < 0.01                  # 68.94公积+0.48股本
    assert abs(events[0]["issue_price"] - 144.63) < 0.01              # 69.42/0.48
