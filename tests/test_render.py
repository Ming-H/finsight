"""render.py: HTML 壳烟测"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_report
from render import render_html

DOC = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
R = build_report(DOC)
HTML = render_html(R)


def test_sections_present():
    for key in ("三大报表", "财务指标", "体检卡", "估值", "财务风险排查", "非投资建议"):
        assert key in HTML, f"缺区块 {key}"


def test_data_embedded():
    assert 'id="DATA"' in HTML and "999999" in HTML
    assert "2026Q3" in HTML


def test_interactive_bits():
    assert "recalcValuation" in HTML       # 估值滑杆重算函数
    assert "drill(" in HTML                # 矩阵下钻函数
    assert "echarts" in HTML.lower()       # 图表库(内嵌或CDN)


def test_writable_and_sized(tmp_path):
    out = tmp_path / "r.html"
    out.write_text(HTML)
    assert len(HTML) > 100000              # 含内嵌 echarts(~1MB)
