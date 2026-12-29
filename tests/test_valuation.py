"""compute 估值四法:DCF/清算价值/股市价值/EPS×PE(手算到分)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import dcf, liquidation, build_valuation

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))


def test_dcf():
    # fcf0=10, g1=10%, 5年, g2=2%, r=10%:
    # 显性PV = Σ 10*1.1^t/1.1^t = 50.0
    # TV = 10*1.1^5*1.02/(0.10-0.02) = 16.1051*1.02/0.08 = 205.34
    # PV(TV) = 205.34/1.1^5 = 127.52 ; EV = 177.52
    v = dcf(fcf0=10.0, g1=0.10, years=5, g2=0.02, r=0.10)
    assert abs(v["pv_explicit"] - 50.0) < 0.01
    assert abs(v["pv_terminal"] - 127.52) < 0.3
    assert abs(v["ev"] - 177.52) < 0.3


def test_liquidation():
    # Q3末: 50×1.0 + 5(交易金融)×1.0 + 8×0.8 + 2×0.6 + 12×0.5 + 3(合同资产)×0.5
    #        + 40×0.4 + 15×0.4 + 4×0.3 + 5(商誉)×0 + 1×0.3 = 93.6 → 减总负债100 = -6.4
    v = liquidation(DOC["balance"][0], total_shares=10.0, scale=1.0)
    assert abs(v["liquidation_value"] - (-6.4)) < 0.01
    assert v["per_share"] == round(-6.4 / 10, 4)   # 总股本10亿股


def test_build_valuation():
    V = build_valuation(DOC)
    # TTM归母=9+6+3+2=20; TTM FCF=5+3+1+1.5=10.5; 股本10亿股; 市值100亿
    assert V["inputs"]["ttm_parent"] == 20.0
    assert V["inputs"]["ttm_fcf"] == 10.5
    assert V["inputs"]["market_cap"] == 100.0
    assert abs(V["inputs"]["pe_ttm_calc"] - 5.0) < 0.01
    # 股市价值(中性 target_pe=20): 20×20=400亿
    assert V["methods"]["market_value"]["targets"]["neutral"] == 400.0
    # EPS×PE(中性): TTM EPS=2.0×20=40元
    assert V["methods"]["eps_pe"]["ttm_eps"] == 2.0
    assert V["methods"]["eps_pe"]["targets"]["neutral"] == 40.0
    # DCF中性: EV(10.5,15%,5y,2.5%,9%) 与三档单调
    d = V["methods"]["dcf"]["results"]
    assert d["optimistic"]["equity"] > d["neutral"]["equity"] > d["pessimistic"]["equity"]
    # fixture 经营净额[7,5,3,2] 波动率0.45 → 非强周期警示
    assert V["inputs"]["cyclic_warning"] is False
