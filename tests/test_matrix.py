"""compute.build_matrix: 原始科目×季度矩阵(手算 fixture 断言)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_matrix

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
M = build_matrix(DOC)


def test_quarters():
    assert M["quarters"] == ["2026Q3", "2026Q2", "2026Q1", "2025Q4"]


def test_income_row():
    # 营收单季: Q3=120-70=50, Q2=70-30=40, Q1=30, Q4=100-90=10
    row = next(r for r in M["income"] if r["key"] == "revenue")
    assert row["values"] == [50.0, 40.0, 30.0, 10.0]
    # 同比: Q3 vs 2025Q3(90-50=40)=25.0; Q2 vs 2025Q2(50-25=25)=60.0; Q1 vs 25=20.0; Q4缺2024Q3=None
    assert row["yoy"] == [25.0, 60.0, 20.0, None]
    # 环比: Q3 vs Q2=25.0; Q2 vs Q1=33.33; Q1 vs 2025Q4(10)=200.0; Q4 vs 2025Q3(40)=-75.0
    assert row["qoq"][0] == 25.0
    assert abs(row["qoq"][1] - 33.33) < 0.01
    assert row["qoq"][2] == 200.0
    assert row["qoq"][3] == -75.0
    assert row["direction"] == 1 and row["unit"] == "亿"


def test_balance_row_snapshot():
    # 资产负债表=时点数: monetary_funds 2026Q3末=50, Q2末=45, Q1末=44, 2025Q4末=42
    row = next(r for r in M["balance"] if r["key"] == "monetary_funds")
    assert row["values"] == [50, 45, 44, 42]
    # 同比: Q3末 vs 2025Q3末(40)=+25.0; 其余期缺去年同期末=None
    assert row["yoy"][0] == 25.0
    assert row["yoy"][1] is None
    # 环比: Q3 vs Q2末 = (50-45)/45=11.11
    assert abs(row["qoq"][0] - 11.11) < 0.01


def test_cashflow_row():
    # 经营净额单季: Q3=15-8=7, Q2=8-3=5, Q1=3, Q4=12-10=2
    row = next(r for r in M["cashflow"] if r["key"] == "operate_cash_net")
    assert row["values"] == [7.0, 5.0, 3.0, 2.0]


def test_eps_excluded_and_names():
    # EPS 属每股衍生层(股本变动时直接差分失真),不进原始矩阵
    assert not any(r["key"] in ("basic_eps", "diluted_eps") for r in M["income"])
    # 中文名齐全
    row = next(r for r in M["income"] if r["key"] == "revenue")
    assert row["name"] == "营业总收入"


def test_sparse_row_honest():
    # fixture 未造 total_operate_cost → 行存在但全期 None(诚实缺省,不崩不造数)
    row = next(r for r in M["income"] if r["key"] == "total_operate_cost")
    assert row["values"] == [None, None, None, None]
    assert row["yoy"] == [None, None, None, None]
