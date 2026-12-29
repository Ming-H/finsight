"""compute.build_report: v2 报告组装"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_report

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
R = build_report(DOC)


def test_top_keys():
    for k in ("meta", "quarters", "raw_matrix", "derived", "shoubashou", "valuation", "health_card"):
        assert k in R, f"缺 {k}"


def test_meta():
    assert R["meta"]["code"] == "999999"
    assert R["meta"]["name"] == "测试股份"
    assert R["meta"]["quote"]["price"] == 10.0
    assert R["meta"]["latest_period"] == "2026-09-30"


def test_health_card_kept():
    # 现有框架保留: 五步动线数据/进阶五指标/五引擎/难看解压/分型
    h = R["health_card"]
    for k in ("score_sheet", "cash_check", "health", "advanced", "engines",
              "stress_decompress", "phase", "techniques"):
        assert k in h, f"health_card 缺 {k}"
    assert h["engines"]["lit_count"] >= 0


def test_quarters_consistent():
    assert R["quarters"] == R["raw_matrix"]["quarters"] == ["2026Q3", "2026Q2", "2026Q1", "2025Q4"]
