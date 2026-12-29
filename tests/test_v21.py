"""v2.1 新增: 核心利润/净营运资本/占比/估值补充/官方综合组"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_v21, build_matrix

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
# fixture 补 v2.1 原料(就地加,不动fixture文件): 核心利润需要 total_operate_cost
DOC["income"][0]["total_operate_cost"] = 103.0
DOC["income"][0]["asset_impairment_loss"] = -0.2
M = build_matrix(DOC)
V = build_v21(DOC, M)


def test_core_profit():
    r = next(x for x in V["盈利能力·补充"] if x["key"] == "core_profit")
    # 营收120 - 总成本103 + 其他收益0.8 - 资产减值0.2(fixture: asset_impairment_loss在income第0期=-0.2)
    assert abs(r["values"][0] - (120 - 103 + 0.8 - 0.2)) < 0.01


def test_nwc():
    r = next(x for x in V["偿债·补充"] if x["key"] == "nwc")
    assert r["values"][0] == 100 - 60  # 流动资产-流动负债=40


def test_ratios():
    r = next(x for x in V["结构占比"] if x["key"] == "cur_asset_ratio")
    assert r["values"][0] == 50.0  # 100/200
    r2 = next(x for x in V["结构占比"] if x["key"] == "heavy_asset_ratio")
    assert abs(r2["values"][0] - 27.5) < 0.01  # (固定40+在建15)/200


def test_valuation_ext():
    r = next(x for x in V["估值补充"] if x["key"] == "ps_ttm")
    # 市值100 / TTM营收130 = 0.77
    assert abs(r["values"][0] - 0.77) < 0.01
    r2 = next(x for x in V["估值补充"] if x["key"] == "pe_deduct_ttm")
    assert abs(r2["values"][0] - 5.88) < 0.02  # 100/TTM扣非17(7+5.5+2.5+2)
