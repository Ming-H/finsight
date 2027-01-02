"""v2.3 同比补全回归(2026-12-29):

1. 取数窗口 8→12 期:近4季的单季同比基数全覆盖,矩阵最老展示季 yoy 不再恒 None
2. v2.1 补充组内部窗口扩至 8 季(展示4季+去年同期):盈利/偿债/结构/附注/EBITDA 组
   yoy 由 i vs i+4 现算,不再恒 None
3. 单值行(估值补充)与被剔除折旧行:长度≤4,诚实返回 yoy=None 不造数
4. 下钻折线改同比:render.py JS 里 yoy 优先(r.yoy → r.qoq → values 现算)
5. read.py fmt/FIELD_CN 恢复:终端速读卡可渲染(迁移 8a17def 时丢失定义)
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compute import build_matrix, build_v21  # noqa: E402
from .test_v21 import DOC  # noqa: E402  (fixture + 测试模块就地补的 total_operate_cost)


def _doc12():
    """fixture 8 期 + 由 2025 四期造 2024 四期(值×0.5)→ 12 期(income+balance)。
    必须造"2025→2024"(而不是 2024→2023):2024Q4 单季 = 2024FY−2024Q3累计,两期都齐才是
    真口径基数;只加 2023FY 会让 2024FY−2023FY 被差分成伪"2024Q4"(全年净增冒充单季)。"""
    doc = copy.deepcopy(DOC)
    for tbl in ("income", "balance"):
        prior = []
        for r in [x for x in doc[tbl] if x["period"].startswith("2025")]:
            nr = dict(r)
            nr["period"] = str(int(r["period"][:4]) - 1) + r["period"][4:]
            for k, v in nr.items():
                if isinstance(v, (int, float)):
                    nr[k] = round(v * 0.5, 4)
            prior.append(nr)
        doc[tbl] = doc[tbl] + prior
    # fixture balance 仅5期(缺2025H1/Q1),补齐两期支撑自算ROE回退路径(真实取数12期全齐)
    _have = {r["period"] for r in doc["balance"]}
    _b0 = next(r for r in doc["balance"] if r["period"] == "2026-09-30")
    for _p, _eq in (("2025-06-30", 84.0), ("2025-03-31", 83.0)):
        if _p not in _have:
            doc["balance"].append({**_b0, "period": _p, "parent_equity": _eq})
    # 每期补齐核心利润原料(模拟真实全字段披露)
    for r in doc["income"]:
        r.setdefault("total_operate_cost", round(r["revenue"] * 0.85, 2))
        r.setdefault("asset_impairment_loss", -0.1)
    return doc


# ── 1. 矩阵最老展示季同比 ──

def test_matrix_oldest_quarter_yoy_present():
    M = build_matrix(_doc12())
    row = next(r for r in M["income"] if r["key"] == "revenue")
    assert row["yoy"][3] is not None  # 2025Q4 有 2024Q4 基数(8期窗口时恒 None)


# ── 2. v21 补充组 yoy 现算 ──

def test_v21_groups_yoy_computed():
    doc = _doc12()
    V = build_v21(doc, build_matrix(doc))
    core = next(x for x in V["盈利能力·补充"] if x["key"] == "core_profit")
    assert core["yoy"][0] is not None and core["yoy"][3] is not None
    # yoy[3]=2025Q4 vs 造出的2024Q4(×0.5) → ≈+100%(fixture 值经 round,容差2pct)
    assert abs(core["yoy"][3] - 100.0) < 2
    nwc = next(x for x in V["偿债·补充"] if x["key"] == "nwc")
    assert nwc["yoy"][3] is not None
    om = next(x for x in V["盈利能力·补充"] if x["key"] == "operate_profit_margin")
    assert om["yoy"] == [None] * 4 or isinstance(om["yoy"][0], (int, float))  # schema 稳定


def test_v21_pct_rows_yoy_is_pct_diff():
    doc = _doc12()
    V = build_v21(doc, build_matrix(doc))
    # % 类行(重资产占比)分子分母同比×0.5 → 比率不变:yoy=百分点差≈0(若误算变化率会是-50%)
    r = next(x for x in V["结构占比"] if x["key"] == "heavy_asset_ratio")
    assert r["yoy"][3] is not None
    assert abs(r["yoy"][3]) < 0.5


# ── 3. 短行诚实缺省 ──

def test_v21_single_value_rows_yoy_none():
    doc = _doc12()
    V = build_v21(doc, build_matrix(doc))
    ps = next(x for x in V["估值补充"] if x["key"] == "ps_ttm")
    assert len(ps["values"]) == 1 and ps["yoy"] == [None]


def test_v21_dup_depr_row_yoy_none():
    doc = _doc12()
    cf = {r["period"]: r for r in doc["cashflow"]}
    for p in ("2026-06-30", "2025-12-31", "2025-06-30", "2024-12-31"):
        cf[p]["fa_depr"] = 4.32
        cf[p]["oilgas_depr"] = 4.32  # 同值回填陷阱
    V = build_v21(doc, build_matrix(doc))
    og = next(r for r in V["现金附注(半年频)"] if r["key"] == "oilgas_depr")
    assert og["values"] == [None] * 4 and og["yoy"] == [None] * 4


# ── 4. 下钻折线同比优先 ──

def test_drill_chart_yoy_first():
    js = Path(__file__).resolve().parents[1].joinpath("scripts/render.py").read_text(encoding="utf-8")
    i_yoy, i_qoq = js.find("let ys=(r.yoy||[])"), js.find("let ys=(r.qoq||[])")
    assert i_yoy != -1, "折线必须 yoy 优先"
    assert i_qoq == -1 or i_yoy < js.find("if(!ys.some")  # yoy 分支在最前


# ── 5. read.py fmt 恢复 ──

def test_read_fmt_defined():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import read
    assert hasattr(read, "fmt") and read.fmt(None) == "--"
    assert read.fmt(3.14159, "", 2) == "3.14"


# ── 6. v2.3.1 补全(用户:下钻表4季三列不要有缺失) ──

def test_v21_row_qoq_oldest_quarter():
    doc = _doc12()
    V = build_v21(doc, build_matrix(doc))
    # 最老展示季(2025Q4)的环比=vs 2025Q3——vals8 展示序列与去年序列首尾相接
    core = next(x for x in V["盈利能力·补充"] if x["key"] == "core_profit")
    assert core["qoq"][3] is not None


def test_official_roe_fallback_and_qoq():
    from compute import build_derived, build_shoubashou
    doc = _doc12()
    # 官方 mainind:ROEJQ 全期 20.0,唯 2025-03-31 置 None(模拟借壳重组期接口源缺)
    doc["mainind"] = [{"period": r["period"],
                       "ROEJQ": None if r["period"] == "2025-03-31" else 20.0}
                      for r in doc["income"]]
    V = build_v21(doc, build_matrix(doc))
    roe = next(x for x in V["综合能力(官方口径)"] if x["key"] == "w_roe")
    assert roe["yoy"][0] == 0.0                     # 20 vs 20 官方基数
    assert roe["yoy"][2] is not None                # 2026Q1 基数回退自算年化ROE
    assert roe["values"][2] == 20.0                 # 值列保持官方,不被自算污染
    assert roe["qoq"][3] is not None                # 2025Q4 环比=vs 2025Q3(8期窗口)
    # 成长组二阶(增速的加速度)不再写死 None
    dv = build_derived(doc)
    ry = next(x for x in dv["成长能力"] if x["key"] == "revenue_yoy")
    assert any(v is not None for v in ry["yoy"]) and any(v is not None for v in ry["qoq"])
    # 手把手组全部 4 期序列 + 环比现算
    S = build_shoubashou(doc)
    gw = next(r for r in S if r["key"] == "goodwill_over_equity")
    assert len(gw["values"]) == 4
    cs = next(r for r in S if r["key"] == "cash_vs_int_debt")
    assert len(cs["values"]) == 4 and cs["qoq"][3] is not None


# ── 7. v2.3.4 格子小字与染色统一同比口径 ──

def test_cell_color_uses_yoy_not_qoq():
    import render
    # 营收类(direction=1):同比+181%改善=红,即使环比-2.4%(v2.3.4 前会被标绿)
    row = {"key": "revenue", "name": "营收", "unit": "亿", "direction": 1,
           "values": [142.7], "yoy": [180.97], "qoq": [-2.37]}
    html = render._cell(row, 0)
    assert 'class="clickable u3"' in html        # 同比改善→红(最深档)
    assert "+181.0%" in html                      # 小字显示同比
    # 成本类(direction=-1):同比大涨=恶化=绿(需注入营收基准——v2.3.5起相对判据)
    row2 = {"key": "operate_cost", "name": "成本", "unit": "亿", "direction": -1,
            "values": [100.0], "yoy": [150.0], "qoq": [5.0]}
    render._REV_YOY = [50.0]   # 营收+50%,成本+150%远超营收→绿
    assert 'class="clickable d3"' in render._cell(row2, 0)
    render._REV_YOY = []
    # 同比缺失(源缺)→不染色、小字'--';环比有值也不再用作判据
    row3 = {"key": "x", "name": "x", "unit": "亿", "direction": 1,
            "values": [10.0], "yoy": [None], "qoq": [50.0]}
    html3 = render._cell(row3, 0)
    assert html3.count("clickable u") == 0 and html3.count("clickable d") == 0
    assert '<span class="y"></span>' in html3   # 同比缺失小字为空(不造数)


def test_count_moves_uses_yoy():
    import importlib
    import render as rp
    rows = [
        {"direction": 1, "yoy": [180.0], "qoq": [-2.0]},   # 同比改善
        {"direction": -1, "yoy": [-30.0], "qoq": [10.0]},  # 成本降=改善
        {"direction": 1, "yoy": [None], "qoq": [80.0]},    # 同比缺→不计(环比不再回退)
        {"direction": 0, "yoy": [500.0], "qoq": [None]},   # 中性不染
    ]
    # _count_moves 是 render_html 内嵌函数,以源码断言口径同源替代
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert "_g(r.get(\"yoy\"), 0)" in src and "_qoq_chg" not in src


# ── 8. v2.3.5 成本费用类染色=增速 vs 营收增速 ──

def test_cell_cost_color_relative_to_revenue():
    import render
    render._REV_YOY = [181.0]
    # 营收+181%背景下成本+161.5%(慢于营收20pct=毛利率改善)→ 必须标红,v2.3.4 前会被标绿
    row = {"key": "operate_cost", "name": "营业成本", "unit": "亿", "direction": -1,
           "values": [102.2], "yoy": [161.5]}
    assert 'class="clickable u2"' in render._cell(row, 0)
    # 成本增速快于营收(200% vs 181%,差19pct→2档)→ 绿
    row2 = {"key": "manage_expense", "name": "管理费用", "unit": "亿", "direction": -1,
            "values": [2.8], "yoy": [200.0]}
    assert 'class="clickable d2"' in render._cell(row2, 0)
    # 差<2pct → 不染色
    row3 = {"key": "operate_cost", "name": "营业成本", "unit": "亿", "direction": -1,
            "values": [100.0], "yoy": [180.5]}
    assert 'class="clickable u' not in render._cell(row3, 0) and 'class="clickable d' not in render._cell(row3, 0)
    # 非成本类比率仍走绝对方向:流动比率同比降→绿(真恶化不能被营收增速"洗白")
    row4 = {"key": "current_ratio", "name": "流动比率", "unit": "×", "direction": 1,
            "values": [0.76], "yoy": [-22.4]}
    assert 'class="clickable d2"' in render._cell(row4, 0)
    render._REV_YOY = []


def test_credit_impairment_neutral():
    from compute import DIRECTION
    assert DIRECTION.get("credit_impairment") == 0   # 负值口径转中性(v2.3.5)


# ── 9. v2.4 同花顺全量指标对标补齐 ──

def test_v24_official_new_rows():
    doc = _doc12()
    doc["mainind"] = [{"period": r["period"], "PREPAID_ACCOUNTS_TDAYS": 50.0, "FIXED_ASSET_TR": 1.5,
                       "NCO_OP": 1.2, "BPS": 10.0, "MLR": 5e8, "TA_YOYRATIO_PK": 30.0}
                      for r in doc["income"]]
    V = build_v21(doc, build_matrix(doc))
    mi = {r["key"]: r for r in V["综合能力(官方口径)"]}
    for k in ("w_prepay_days", "w_fixed_tr", "w_curasset_tr", "w_nco_op", "w_nco_fixed", "w_ss_ta",
              "w_ss_oi", "w_nco_np", "w_bps", "w_ta_yoy", "w_equity_yoy", "w_oi_yoy",
              "w_gross_profit", "w_per_ebit"):
        assert k in mi, f"缺官方新行 {k}"
    assert mi["w_prepay_days"]["values"][0] == 50.0
    assert mi["w_gross_profit"]["values"][0] == 5.0      # MLR 5亿(元→亿 scale 1e-8)


def test_v24_extreme_pct_yoy_suppressed():
    doc = _doc12()
    doc["mainind"] = [{"period": r["period"], "TA_YOYRATIO_PK": (30.0 if r["period"] >= "2025" else 7800.0)}
                      for r in doc["income"]]
    V = build_v21(doc, build_matrix(doc))
    ta = next(r for r in V["综合能力(官方口径)"] if r["key"] == "w_ta_yoy")
    assert ta["yoy"][0] == 0.0 and ta["yoy"][3] is None  # 同档(30 vs 30)正常;跨壳期(30 vs 7800)抑制


def test_v24_rota_survives_no_goodwill():
    dv = __import__("compute").build_derived(_doc12())
    rota = next(r for r in dv["盈利能力"] if r["key"] == "rota")
    assert rota["values"][0] is not None                 # 无商誉(fixture goodwill=None)分母不塌


def test_v24_days_family():
    dv = __import__("compute").build_derived(_doc12())
    op = {r["key"]: r for r in dv["营运效率"]}
    for k in ("contract_asset_days", "contract_liab_days", "note_rece_days", "finance_rece_days",
              "note_payable_days", "equity_turnover_days", "curasset_days"):
        assert k in op, f"缺自算周转 {k}"


def test_v24_emp_per_capita():
    doc = _doc12()
    doc["orginfo"] = {"emp_num": 100}
    V = build_v21(doc, build_matrix(doc))
    grp = {r["key"]: r for r in V["员工与人均(最新披露)"]}
    assert grp["emp_num"]["values"] == [100]
    M = build_matrix(doc)
    ttm_rev = sum(next(r for r in M["income"] if r["key"] == "revenue")["values"])
    assert abs(grp["rev_per_capita"]["values"][0] - ttm_rev * 1e8 / 100 / 1e4) < 0.01  # 公式接线正确


# ── 10. v2.5 ①区YTD口径 ──

def test_v25_flow_rows_have_ytd():
    M = build_matrix(json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json")))
    rev = next(r for r in M["income"] if r["key"] == "revenue")
    assert rev["ytd"] == 50 + 40 + 30          # fixture 今年 Q1-Q3 单季和
    assert abs(rev["ytd_yoy"] - 33.33) < 0.5   # 120 vs 去年Q1-Q3单季和(25+25+40=90)
    # 时点行不得有 ytd
    assert all("ytd" not in r for r in M["balance"])
    assert "ytd" not in next(r for r in M["cashflow"] if r["key"] == "end_cce")


def test_v25_cell_ytd_and_drill_line_fixed():
    import render as rp
    row = {"key": "revenue", "name": "营收", "unit": "亿", "direction": 1,
           "values": [50.0], "yoy": [111.7], "ytd": 120.0, "ytd_yoy": 111.7}
    html = rp._cell_ytd(row)
    assert "120.00" in html and "+111.7%" in html
    # 无 ytd 的时点行退回单季
    row2 = {"key": "monetary_funds", "name": "货币资金", "unit": "亿", "direction": 0,
            "values": [50.0], "yoy": [25.0]}
    assert "50.00" in rp._cell_ytd(row2)
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert "yname='环比'" not in src          # drill 折线固定同比,不再回退环比


def test_v25_detail_tab_uses_ytd_call_site():
    # v2.5.1 事故回归:_cell_ytd 已定义但 _detail_tab 调用点替换静默失败,①区仍渲染单季
    # ——调用点级断言,防"函数存在但没接上"再次漏网
    import render as rp
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert "_cell_ytd(r)}</tr>" in src and "_cell(r, 0)}</tr>" not in src
    rows = [{"key": "revenue", "name": "营收", "unit": "亿", "direction": 1,
             "values": [50.0], "yoy": [111.7], "ytd": 120.0, "ytd_yoy": 111.7}]
    html = rp._detail_tab(rows, "inc")
    assert "120.00" in html and "50.00" not in html      # 呈现YTD而非单季


# ── 11. v2.6 估值区改版 ──

def test_v26_market_value_merged_with_peers_and_price():
    from compute import build_valuation
    doc = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
    doc["peers"] = {"peers": [{"code": "000001", "name": "可比A", "price": 10.0, "pe": 20.0, "mcap": 100.0},
                              {"code": "000002", "name": "可比B", "price": 5.0, "pe": 30.0, "mcap": 50.0},
                              {"code": "000003", "name": "可比C", "price": 8.0, "pe": 40.0, "mcap": 30.0}],
                    "self": {"code": "999999", "name": "测试股份", "price": 10.0, "pe": 10.0, "mcap": 200.0}}
    v = build_valuation(doc)["methods"]["market_value"]
    assert v["peer_avg_pe"] == 25.0          # (20+30+40+10)/4 —— v2.6.1 平均含本标的
    # 参考价=目标市值/股本(与EPS×PE同源): fixture TTM归母25.27×20/10=50.5(中性档)
    assert abs(v["price_targets"]["neutral"] - v["targets"]["neutral"] / 10.0) < 0.01


def test_v26_dcf_sens_matrix():
    from compute import build_valuation
    doc = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
    m = build_valuation(doc).get("dcf_matrix")
    assert m and len(m["g2"]) == 6 and len(m["wacc"]) == 5
    assert all(len(r) == 5 for r in m["cells"])
    # 中心格(2.5%, 8.23%)应与手算 dcf 一致量级(FCF=10.55,中性g1)
    assert m["cells"][3][2] > 0


def test_v26_render_layout():
    import render as rp
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert 'id="ruler"></div>' in src and src.index('id="ruler"') < src.index('<div class="valgrid')
    assert "EPS × PE</h3>" not in src                     # 独立卡已并入
    assert "renderSens" in src and "mv_ps_dev" not in src # 矩阵渲染+偏离去冗余(v2.6.2单行)


def test_v272_peer_filter_tiny_profit():
    # v2.7.2 微利剔除:PE>300 穿透"剔亏损"筛子污染平均(实测中国海防 21483x)
    from compute import build_valuation
    doc = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
    doc["peers"] = {"peers": [{"code": "000001", "name": "正常A", "pe": 20.0, "price": 10.0, "mcap": 100.0},
                              {"code": "000002", "name": "微利B", "pe": 21483.6, "price": 15.0, "mcap": 108.0},
                              {"code": "000003", "name": "正常C", "pe": 27.6, "price": 5.0, "mcap": 89.0}],
                    "self": {"code": "999999", "name": "自身", "pe": 22.5, "price": 10.0, "mcap": 200.0}}
    v = build_valuation(doc)["methods"]["market_value"]
    assert v["peer_avg_pe"] == round((20.0 + 27.6 + 22.5) / 3, 2)   # 微利B被fetch层剔除,不入平均


# ── 12. v3.0 学习模式:字段释义 ──

def test_v30_glossary_coverage_1q():
    """①区三表全科目:词典覆盖的字段才可点击;核心科目必须覆盖"""
    import render as rp
    from glossary import GLOSSARY
    M = build_matrix(json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json")))
    must = {"revenue", "operate_cost", "parent_netprofit", "deduct_netprofit",
            "monetary_funds", "short_loan", "inventory", "contract_liab", "cip", "fixed_asset",
            "sales_cash", "operate_cash_net", "capex_cash"}
    for sec in ("income", "balance", "cashflow"):
        for r in M[sec]:
            html = rp.gname(r)
            if r["key"] in GLOSSARY:
                assert 'onclick="gloss(' in html, f'{r["key"]} 应可点击'
    assert must <= set(GLOSSARY), f"核心科目缺词典: {must - set(GLOSSARY)}"


def test_v30_gloss_render():
    import render as rp
    src = Path(rp.__file__).read_text(encoding="utf-8")
    assert "function gloss(" in src and "id='gmodal'" in src or 'id="gmodal"' in src  # 弹卡+JS(gmodal在f-string中)
    assert "gloss('kpi_pe')" in src and "gloss('v_wacc')" in src # KPI+估值术语接入
    # report.json 注入词典
    import compute
    doc = json.load(open(Path(__file__).parent / "fixtures" / "minimal_doc.json"))
    rep = compute.build_report(doc)
    assert "glossary" in rep and "revenue" in rep["glossary"]
