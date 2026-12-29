"""compute.build_shoubashou: 手把手教你读财报专项指标"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_shoubashou

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
S = build_shoubashou(DOC)


def _row(key):
    return next(r for r in S if r["key"] == key)


def test_cash_vs_int_debt():
    r = _row("cash_vs_int_debt")
    # Q3: 50-35=15 | Q2: 45-36=9 | Q1: 44-36=8 | Q4: 42-37=5
    assert r["values"] == [15.0, 9.0, 8.0, 5.0]
    assert r["verdict_hint"]


def test_goodwill_ratio():
    r = _row("goodwill_over_equity")
    assert r["values"] == [5.56, 5.68, 5.75, 5.81]      # 5/90, 5/88, 5/87, 5/86(v2.3.1 扩4季)


def test_rece_vs_revenue_growth():
    # 应收增速(8 vs 2025Q3末6)=33.33 > 营收增速25.0 → 提示赊销倾向
    r = _row("rece_vs_revenue")
    assert abs(r["values"][0] - 33.33) < 0.01
    assert "快于" in r["verdict_hint"]


def test_inventory_vs_revenue_growth():
    # 存货增速(12 vs 10)=20.0 < 营收25.0
    r = _row("inventory_vs_revenue")
    assert r["values"][0] == 20.0
