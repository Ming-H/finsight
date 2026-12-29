"""compute.build_derived: 衍生指标七组(手算 fixture 断言)

fixture 手算基础(股本10亿股):
营收单季 [50,40,30,10] 成本单季 [35,30,25,5] 归母单季 [9,6,3,2] 扣非单季 [7,5.5,2.5,2]
经营净额单季 [7,5,3,2] 销售收现单季 [45,37,28,13] 资本开支单季 [2,2,0.5,0.5]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_derived

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
D = build_derived(DOC)


def _row(group, key):
    return next(r for r in D[group] if r["key"] == key)


def test_per_share():
    eps = _row("每股", "eps")
    assert eps["values"] == [0.9, 0.6, 0.3, 0.2]
    assert eps["unit"] == "元"
    bps = _row("每股", "bps")
    assert bps["values"] == [9.0, 8.8, 8.7, 8.6]


def test_profitability():
    gm = _row("盈利能力", "gross_margin")
    assert gm["values"] == [30.0, 25.0, 16.67, 50.0]
    # pct类指标 yoy=百分点变化: 2025Q3毛利率=(40-33)/40=17.5 → 30-17.5=+12.5pct
    assert gm["yoy"][0] == 12.5
    nm = _row("盈利能力", "net_margin")
    assert nm["values"] == [18.0, 15.0, 10.0, 20.0]
    roe = _row("盈利能力", "roe_annualized")
    assert roe["values"][0] == 40.0    # 9*4/90
    assert roe["direction"] == 1


def test_growth():
    r = _row("成长能力", "revenue_yoy")
    assert r["values"] == [25.0, 60.0, 20.0, None]
    p = _row("成长能力", "parent_yoy")
    assert p["values"] == [80.0, 100.0, 50.0, None]


def test_solvency():
    dar = _row("偿债能力", "debt_asset_ratio")
    assert dar["values"] == [50.0, 50.77, 51.04, 51.05]
    assert dar["direction"] == -1          # 越低越好
    idr = _row("偿债能力", "int_debt_ratio")
    assert idr["values"][0] == 17.5        # (10+5+20)/200
    cover = _row("偿债能力", "cash_cover_short_debt")
    assert abs(cover["values"][0] - 3.33) < 0.01   # 50/15


def test_turnover():
    # TTM(至Q3)成本=95 营收=130 → 存货天数=360*12/95=45.47
    inv = _row("营运效率", "inventory_days")
    assert abs(inv["values"][0] - 45.47) < 0.1
    ccc = _row("营运效率", "ccc")
    # 45.47 + 360*8/130(22.15) - 360*25/95(94.74) = -27.11
    assert abs(ccc["values"][0] - (-27.11)) < 0.15
    assert ccc["direction"] == -1


def test_cashflow_q():
    npc = _row("现金流质量", "npc_ratio")
    # 净现比口径=经营净额/净利润(含少数股东, 同花顺对齐); 净利润单季[10,6.5,3.5,2]
    assert npc["values"] == [0.7, 0.77, 0.86, 1.0]
    cr = _row("现金流质量", "cash_ratio")
    assert cr["values"][0] == 0.9         # 45/50
    fcf = _row("现金流质量", "fcf")
    assert fcf["values"] == [5.0, 3.0, 1.0, 1.5]   # 7-2, 5-2, 3-2(Q1累计即单季), 2-0.5


def test_expense():
    fee = _row("费用结构", "three_fee_ratio")
    # Q3三费单季=(0.4+1.5+0.5)/50=4.8%
    assert abs(fee["values"][0] - 4.8) < 0.01
    assert fee["direction"] == -1
    rd = _row("费用结构", "research_ratio")
    assert rd["values"][0] == 2.0


def test_group_order_and_schema():
    assert list(D.keys()) == ["每股", "盈利能力", "成长能力", "偿债能力", "营运效率", "现金流质量", "费用结构"]
    for group, rows in D.items():
        for r in rows:
            assert set(r) >= {"key", "name", "unit", "direction", "values", "yoy", "qoq"}, (group, r["key"])
