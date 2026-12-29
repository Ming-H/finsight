"""compute.py 差分/同比/环比(从 read.py 迁移, 行为不变)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import diff_single_quarters, yoy_series, qoq_pct

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))


def test_diff_q3():
    q = diff_single_quarters(DOC["income"], ["revenue"])
    assert q["2026Q3"]["revenue"] == 50.0    # 120-70
    assert q["2026Q2"]["revenue"] == 40.0    # 70-30
    assert q["2026Q1"]["revenue"] == 30.0    # Q1 累计即单季
    assert q["2025Q4"]["revenue"] == 10.0    # FY100 - Q3累计90
    assert q["2025Q3"]["revenue"] == 40.0    # 90-50


def test_yoy():
    q = diff_single_quarters(DOC["income"], ["revenue"])
    s = yoy_series(q, "revenue", 4)
    assert s[0]["quarter"] == "2026Q3"
    assert s[0]["yoy_pct"] == 25.0           # (50-40)/40


def test_qoq():
    q = diff_single_quarters(DOC["income"], ["revenue"])
    assert qoq_pct(q, "revenue")["qoq_pct"] == 25.0  # (50-40)/40
