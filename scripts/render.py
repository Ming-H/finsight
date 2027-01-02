#!/usr/bin/env python3
"""finsight render · v2 单文件 HTML 交互速读卡(零外部依赖,ECharts 内嵌离线可开)

    from render import render_html
    html = render_html(report_json)   # str, 双击即开
"""
import json
from pathlib import Path

from glossary import GLOSSARY

ASSETS = Path(__file__).parent / "assets"

# ══════════════ CSS ══════════════
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;background:#f5f6f8;color:#1d2129;font-size:14px;line-height:1.6}
.wrap{max-width:1120px;margin:0 auto;padding:16px}
.card{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.08);padding:18px 20px;margin-bottom:14px}
h1{font-size:20px;margin-bottom:4px} h2{font-size:16px;margin-bottom:10px;color:#0f2440}
h2 .sub{font-weight:normal;font-size:12px;color:#86909c}
.muted{color:#86909c;font-size:12px}
.headrow{display:flex;flex-wrap:wrap;gap:18px;align-items:baseline;margin:6px 0 2px}
.kpi{background:#f7f8fa;border-radius:8px;padding:6px 14px;font-size:13px}
.kpi b{font-size:16px}
.red{color:#e02e2e} .green{color:#0a8f4e} .gray{color:#86909c} .warn{color:#ad6800}
/* Tab */
.tabs{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tab{padding:5px 14px;border-radius:6px;cursor:pointer;background:#f2f3f5;color:#4e5969;font-size:13px}
.tab.on{background:#1651bb;color:#fff}
/* 表格:border-collapse:collapse 会让 Chrome 下 sticky 表头丢边框,改 separate+零间距(渲染不变) */
table{border-collapse:separate;border-spacing:0;width:100%;font-size:13px}
th,td{padding:4px 6px;text-align:right;border-bottom:1px solid #f0f1f3;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{color:#4e5969;font-weight:600;background:#fafbfc;position:sticky;top:0}
td .v{font-weight:600} td .y{font-size:11px;display:block;color:#86909c}
/* ①区单值列表例外:内联小字,列窄 */
#panes td .y{display:inline;margin-left:4px}
/* ①区三列紧凑列表(无表头,科目|值自明),斑马纹助扫读 */
.cols3{display:grid;grid-template-columns:repeat(3,1fr);gap:0 16px;align-items:start}
.cols3 tr:nth-child(even){background:#f7f8fa}
@media(max-width:900px){.cols3{grid-template-columns:1fr 1fr}}
@media(max-width:600px){.cols3{grid-template-columns:1fr}}
/* ①区无数据科目折叠块(4季全空,默认收起) */
.emptyfold summary{font-size:12px;color:#86909c;font-weight:normal;background:transparent;padding:4px 8px}
/* 波动色块: 红=改善 绿=恶化(A股惯例), 强度1-3 */
.u1{background:rgba(224,46,46,.08)} .u2{background:rgba(224,46,46,.18)} .u3{background:rgba(224,46,46,.30)}
.d1{background:rgba(10,143,78,.08)} .d2{background:rgba(10,143,78,.18)} .d3{background:rgba(10,143,78,.30)}
td.clickable{cursor:pointer} td.clickable:hover{outline:2px solid #1651bb;outline-offset:-2px}
/* details 分组 */
details{margin:4px 0}
details summary{cursor:pointer;font-weight:600;padding:6px 8px;background:#f7f8fa;border-radius:6px;font-size:13px}
details[open] summary{border-left:3px solid #1651bb}
/* 矩阵混合布局:≤8项小组转置矮卡自动双列,大组占整行 */
.mgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:10px;align-items:start}
.mgrid details.big{grid-column:1/-1}
.ttable th.tname{white-space:normal;max-width:132px;font-weight:500;font-size:11.5px;line-height:1.3}
.ttable th.qname{white-space:nowrap}
.cnt{font-weight:normal;font-size:11px;margin-left:6px}
/* 宽表拆左右两半并排(①区三表/矩阵大组):行数减半,宽度填满 */
.half2{display:grid;grid-template-columns:1fr 1fr;gap:0 22px;align-items:start}
@media(max-width:900px){.half2{grid-template-columns:1fr}}
/* 体检卡 */
.verdict{display:inline-block;width:20px;text-align:center}
.steps td:first-child{white-space:nowrap}
.steps td:not(:first-child){white-space:normal}
/* 估值 */
.valgrid{display:grid;grid-template-columns:1fr;gap:12px}   /* v2.6.1 三卡各占一行 */
.vsplit{display:grid;grid-template-columns:5fr 6fr;gap:14px;align-items:start}
@media(max-width:760px){.vsplit{grid-template-columns:1fr}}
.valcard{border:1px solid #e5e6eb;border-radius:8px;padding:12px}
/* 方法不适用态(FCF≤0时DCF):置灰+控件不可点 */
.valcard.na{opacity:.55}
.valcard.na input[type=range],.valcard.na .btn{pointer-events:none}
.valcard h3{font-size:14px;margin-bottom:6px}
.slider{display:flex;align-items:center;gap:8px;font-size:12px;margin:6px 0}
.slider input{flex:1}
.btns{display:flex;gap:6px;margin:6px 0}
.btn{padding:2px 10px;border:1px solid #d0d3d9;border-radius:5px;background:#fff;cursor:pointer;font-size:12px}
.btn.on{background:#1651bb;color:#fff;border-color:#1651bb}
.ruler{position:relative;height:64px;margin:14px 6px 4px;background:linear-gradient(to right,#f2f3f5,#fff);border:1px solid #e5e6eb;border-radius:6px}
.marker{position:absolute;top:0;bottom:0;width:2px;background:#1d2129}
.marker .tag{position:absolute;top:2px;left:50%;transform:translateX(-50%);font-size:11px;white-space:nowrap;background:#1d2129;color:#fff;padding:0 6px;border-radius:3px}
.pt{position:absolute;top:44px;width:10px;height:10px;border-radius:50%;transform:translateX(-50%)}
.pt .ptag{position:absolute;bottom:12px;left:50%;transform:translateX(-50%);font-size:10px;white-space:nowrap;color:#4e5969}
.bigval{font-size:22px;font-weight:700;color:#1651bb}
.warnbar{background:#fff7e8;border:1px solid #ffd591;color:#ad6800;padding:8px 12px;border-radius:6px;font-size:13px;margin-bottom:10px}
/* modal */
#modal{position:fixed;inset:0;background:rgba(0,0,0,.35);display:none;align-items:center;justify-content:center;z-index:99}
#modal .box{background:#fff;border-radius:10px;padding:18px;max-width:560px;width:92%;max-height:86vh;overflow:auto}
#chart{width:100%;height:240px}
footer{color:#86909c;font-size:12px;text-align:center;padding:10px 0 24px}
/* v2.6 DCF敏感性矩阵 + 可比表 */
.sens{width:100%;font-size:11.5px;margin-top:8px}
.sens th,.sens td{padding:2px 3px}
.sens td.on{background:#1651bb;color:#fff;font-weight:700}
.peers{width:100%;font-size:12px;margin-top:6px}
.peers tr:nth-child(even){background:#f7f8fa}
/* v3.0 学习模式:字段名释义 */
.gl{border-bottom:1px dotted #86909c;cursor:help}
.gl:hover{color:#1651bb;border-bottom-color:#1651bb}
#gmodal{position:fixed;inset:0;background:rgba(0,0,0,.35);display:none;align-items:center;justify-content:center;z-index:120}
#gmodal .box{background:#fff;border-radius:10px;padding:16px 18px;max-width:480px;width:88%;box-shadow:0 4px 20px rgba(0,0,0,.18)}
#gmodal h3{font-size:15px;margin:0 0 8px;color:#0f2440}
#gmodal .gd{font-size:13px;margin:4px 0}
#gmodal .gv{margin-top:10px;padding:8px 10px;background:#f0f5ff;border-radius:6px;font-size:13px}
"""


def gname(row):
    """字段名包裹为可点击释义入口(有词典才可点,v3.0学习模式);与点数值下钻分离"""
    k = row.get("key", "")
    if k in GLOSSARY:
        return f'<span class="gl" onclick="gloss(\'{k}\')">{row["name"]}</span>'
    return row["name"]


def _f(v, nd=2):
    if v is None:
        return '<span class="muted">--</span>'
    return f"{v:,.{nd}f}"


def _yoy_html(y, unit):
    """同比小字: %类指标显示 pct 变化(百分点), 比率类(×)不显示(对比率求变化率是二阶导数,易误读), 其他显示 %"""
    if y is None or unit == "×":
        return ""
    if unit == "%":
        return f"{'+' if y >= 0 else ''}{y:.1f}pct"
    return f"{'+' if y >= 0 else ''}{y:.1f}%"


def _g(lst, i):
    return lst[i] if lst and i < len(lst) else None


# 成本费用流量科目(v2.3.5):染色走"增速 vs 营收增速"相对判据——扩张期成本随收入同步涨是
# 健康的(营收+181%/成本+161%=毛利率改善),绝对方向染色会把成本大增速误标"恶化"
COST_KEYS = {
    "operate_cost", "total_operate_cost", "operate_tax_add", "research_expense",
    "sale_expense", "manage_expense", "finance_expense", "interest_expense",
    "nonbusiness_expense", "income_tax",
}
_REV_YOY = []     # 各列营收同比基准(%;render_html 渲染前注入,单进程单卡安全)
_REV_YOY_YTD = []  # ①区用:营收年初至今累计同比基准(v2.5,render_html 注入)


def _cell(row, col):
    """矩阵格子: 值 + 变化小字 + 波动色块(手把手专项行长度可<4季,安全取值)
    色块类并入 class 属性(曾因生成重复 class 属性被浏览器忽略,2026-12-29 修复)。
    小字与染色统一同比口径(v2.3.4,2026-12-30 用户定:同比改善的指标不应标绿恶化——
    环比口径下单季节奏噪声会造成"同比+181%却标绿"的误导;环比完整保留在下钻弹窗表格列)。
    v2.3.5:成本费用类(COST_KEYS)染色改相对判据=增速 vs 营收增速(慢于营收=红/快于=绿,
    阈值|差|≥2pct);比率/占比类仍绝对方向。同比缺失→ 小字空、不染色,诚实缺省"""
    v, u, d = _g(row["values"], col), row["unit"], row["direction"]
    chg = _g(row.get("yoy"), col)
    cls = ""
    if row["key"] in COST_KEYS:
        ref = _g(_REV_YOY, col)
        if chg is not None and ref is not None and abs(chg - ref) >= 2:
            improve = chg < ref   # 成本增速慢于营收=改善
            mag = min(3, 1 + int(abs(chg - ref) // 15))
            cls = f" {'u' if improve else 'd'}{mag}"
    elif chg is not None and d != 0 and abs(chg) >= 2:
        improve = (chg > 0) if d == 1 else (chg < 0)   # direction=1 增为改善; -1 减为改善
        mag = min(3, 1 + int(abs(chg) // 15))
        cls = f" {'u' if improve else 'd'}{mag}"
    val = _f(v)
    if u == "%" and v is not None:
        val = f"{v:.1f}%"
    elif u == "×" and v is not None:
        val = f"{v:.2f}×"
    elif u == "元" and v is not None:
        val = f"{v:.2f}"
    ytxt = _yoy_html(chg, u)
    return (f'<td class="clickable{cls}" onclick="drill(\'{row["key"]}\',{col})">'
            f'<span class="v">{val}</span><span class="y">{ytxt}</span></td>')


def _cell_ytd(row):
    """①区YTD格子(v2.5): 值=今年年初至今累计流量, 小字与染色=累计同比(vs 去年同期截至同月);
    成本费用类相对"营收YTD同比"判据(同②区相对逻辑的累计版)。
    行无 ytd 字段(资产负债表/cce 时点行)→ 退回单季 _cell(row,0) 时点呈现。"""
    if "ytd" not in row:
        return _cell(row, 0)
    v, u, d = row.get("ytd"), row["unit"], row.get("direction", 0)
    chg = row.get("ytd_yoy")
    cls = ""
    if row["key"] in COST_KEYS:
        ref = _REV_YOY_YTD[0] if _REV_YOY_YTD else None
        if chg is not None and ref is not None and abs(chg - ref) >= 2:
            improve = chg < ref
            mag = min(3, 1 + int(abs(chg - ref) // 15))
            cls = f" {'u' if improve else 'd'}{mag}"
    elif chg is not None and d != 0 and abs(chg) >= 2:
        improve = (chg > 0) if d == 1 else (chg < 0)
        mag = min(3, 1 + int(abs(chg) // 15))
        cls = f" {'u' if improve else 'd'}{mag}"
    val = _f(v)
    if u == "%" and v is not None:
        val = f"{v:.1f}%"
    elif u == "×" and v is not None:
        val = f"{v:.2f}×"
    elif u == "元" and v is not None:
        val = f"{v:.2f}"
    return (f'<td class="clickable{cls}" onclick="drill(\'{row["key"]}\',0)">'
            f'<span class="v">{val}</span><span class="y">{_yoy_html(chg, u)}</span></td>')


def _matrix_table(rows, quarters):
    head = "".join(f"<th>{q}</th>" for q in quarters)
    body = []
    for r in rows:
        cells = "".join(_cell(r, i) for i in range(len(quarters)))
        body.append(f'<tr><td>{gname(r)}<span class="muted"> {r["unit"]}</span></td>{cells}</tr>')
    return f"<table><tr><th>指标</th>{head}</tr>{''.join(body)}</table>"


def _matrix_table_t(rows, quarters):
    """转置矩阵:行=季度(最新在上),列=指标。≤8项小组专用,复用 _cell 保色块/下钻/同比小字不变"""
    head = "".join(f'<th class="tname">{gname(r)}</th>' for r in rows)
    body = []
    for qi, q in enumerate(quarters):
        cells = "".join(_cell(r, qi) for r in rows)
        body.append(f'<tr><th class="qname">{q}</th>{cells}</tr>')
    return f'<table class="ttable"><tr><th>季度＼指标</th>{head}</tr>{"".join(body)}</table>'


def _matrix_table_2col(rows, quarters):
    """大组(>TRANSPOSE_MAX项)行式表拆左右两半并排:行数减半,1280px 宽度填满"""
    half = (len(rows) + 1) // 2
    return (f'<div class="half2">{_matrix_table(rows[:half], quarters)}'
            f'{_matrix_table(rows[half:], quarters)}</div>')


# 官方口径组阅读动线排序:盈利→成长→偿债/资本结构→营运→现金流→每股(接口原始顺序杂乱)
_OFFICIAL_ORDER = [
    # 盈利
    "w_roe", "w_roe_deduct", "w_roic", "w_roa", "w_gm", "w_nm",
    # 成长(单季环比)
    "w_rev_qoq", "w_np_qoq",
    # 偿债与资本结构:流动性阶梯→杠杆→结构→安全垫
    "w_current", "w_quick", "w_guard_quick", "w_cash",
    "w_leverage", "w_intdebt", "w_curliab_pct",
    "w_cash_curliab", "w_liq_ratio", "w_int_cover",
    # 营运(周转天数)
    "w_inv_days", "w_rece_days", "w_pay_days", "w_cycle", "w_ta_days",
    # 现金流
    "w_fcff", "w_fcfe",
    # 每股
    "w_ps_undist", "w_ps_capital", "w_ps_ocf", "w_bps",
    # v2.4 官方新增:成长同比→盈利额→营运→现金流比率→估值
    "w_oi_yoy", "w_ta_yoy", "w_equity_yoy", "w_gross_profit",
    "w_prepay_days", "w_fixed_tr", "w_curasset_tr",
    "w_nco_op", "w_nco_np", "w_ss_oi", "w_ss_ta", "w_nco_fixed",
    "w_per_ebit",
]


def _reorder_rows(rows, order):
    """按给定 key 顺序重排,未收录的 key 保持原序附尾(防接口加字段丢行)"""
    idx = {k: i for i, k in enumerate(order)}
    known = sorted((r for r in rows if r["key"] in idx), key=lambda r: idx[r["key"]])
    return known + [r for r in rows if r["key"] not in idx]


def _detail_tab(tbl_rows, title):
    """①区报表 Tab:科目+当季值(含变化小字)三列并排的无表头紧凑列表(斑马纹)。
    环比/走势不占列——点击格子下钻弹窗里有完整同比/环比表与柱线组合图。
    4季全空的科目(半年频附注/未披露)折叠为"无数据科目"收起块,不占扫读视线"""

    def _col(sub):
        body = [f'<tr><td>{gname(r)}</td>{_cell_ytd(r)}</tr>' for r in sub]
        return f'<table>{"".join(body)}</table>'

    has_data = [r for r in tbl_rows if any(v is not None for v in r["values"])]
    empty = [r for r in tbl_rows if not any(v is not None for v in r["values"])]
    n = 3
    size = (len(has_data) + n - 1) // n
    cols = [has_data[i * size:(i + 1) * size] for i in range(n)]
    fold = ""
    if empty:
        names = "、".join(r["name"] for r in empty)
        fold = (f'<details class="emptyfold"><summary>无数据科目({len(empty)}项,近4季均未披露,点击展开名单)</summary>'
                f'<div class="muted" style="padding:2px 10px">{names}</div></details>')
    return (f'<div class="tabpane" id="pane-{title}"><div class="cols3">'
            + "".join(_col(c) for c in cols) + '</div>' + fold + '</div>')


def _fmt_big(v, nd=1, unit="亿"):
    return f"{v:,.{nd}f}{unit}" if v is not None else "--"


def _hints_block(rows):
    """矩阵组内 verdict_hint 直出(手把手判读提示原先只在下钻弹窗可见,扫读者无从得知)"""
    items = [(r["name"], r["verdict_hint"]) for r in rows if r.get("verdict_hint")]
    if not items:
        return ""
    lis = "".join(f'<div style="padding:1px 0">· <b>{n}</b>: {h}</div>' for n, h in items)
    return f'<div class="muted" style="padding:4px 8px">{lis}</div>'


def render_html(report: dict) -> str:
    m = report["meta"]
    q = m.get("quote") or {}
    qs = report["quarters"]
    mx = report["raw_matrix"]
    global _REV_YOY, _REV_YOY_YTD   # 成本费用类染色基准:②区单季/①区YTD(v2.5)
    _rev_row = next((r for r in mx["income"] if r["key"] == "revenue"), None)
    _REV_YOY = (_rev_row.get("yoy") or []) if _rev_row else []
    _REV_YOY_YTD = [(_rev_row or {}).get("ytd_yoy")] if _rev_row else []
    dv = report["derived"]
    val = report["valuation"]
    hc = report["health_card"]
    inp = val["inputs"]

    # ── ECharts 内嵌(缺失降级 CDN) ──
    ec_path = ASSETS / "echarts.min.js"
    if ec_path.exists():
        ec_tag = f"<script>{ec_path.read_text(encoding='utf-8')}</script>"
        cdn_note = ""
    else:
        ec_tag = '<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>'
        cdn_note = '<div class="warnbar">本机无内嵌 ECharts,已降级 CDN(需联网);跑 scripts/fetch_assets.sh 可固化</div>'

    # ── 页头 ──
    pe = inp.get("pe_ttm_calc") or q.get("pe_ttm")
    gen = (m.get("generated_at") or "").replace("T", " ")[:16]  # 2026-12-29T20:36:10 → 2026-12-29 20:36
    qwarn = ('<div class="warnbar">⚠ 行情取数失败(push2/腾讯均不可达):现价/市值/PE/PB 缺失,估值对照不可用;'
             '财报数据完整,可稍后重跑 report.py 刷新行情</div>' if not q.get("price") else "")
    fcf_cls = "warn" if (inp.get("ttm_fcf") is not None and inp["ttm_fcf"] < 0) else ""
    head = f"""<h1>{m['name']}({m['code']}) · 三张表速读</h1>
<div class="muted">最新报告期 <b>{m['latest_period']} {m.get('latest_report_type','')}</b>(披露 {m.get('notice_date','--')}) · 单位:亿元(每股指标为元) · 数据:东方财富F10/push2 · 生成 {gen}</div>
<div class="headrow">
<span class="kpi" onclick="gloss('kpi_price')">现价 <b class="red">{_f(q.get('price'))}</b></span>
<span class="kpi" onclick="gloss('kpi_mcap')">总市值 <b>{_fmt_big(inp.get('market_cap'))}</b></span>
<span class="kpi" onclick="gloss('kpi_pe')">PE(TTM) <b>{_f(pe,1)}</b></span>
<span class="kpi" onclick="gloss('kpi_pb')">PB <b>{_f(q.get('pb'),1)}</b></span>
<span class="kpi" onclick="gloss('kpi_ttm_parent')">TTM归母 <b>{_fmt_big(inp.get('ttm_parent'))}</b></span>
<span class="kpi" onclick="gloss('kpi_ttm_fcf')">TTM自由现金流 <b class="{fcf_cls}">{_fmt_big(inp.get('ttm_fcf'))}</b></span>
</div>{qwarn}"""

    # ── ① 当季详读 Tab ──
    tabs = "".join(f'<div class="tab{" on" if i==0 else ""}" onclick="sw(this,{i})" data-i="{i}">{t}</div>'
                   for i, t in enumerate(["利润表", "资产负债表", "现金流量表"]))
    panes = (_detail_tab(mx["income"], "inc")
             + _detail_tab(mx["balance"], "bal")
             + _detail_tab(mx["cashflow"], "cf"))
    sec1 = f"""<div class="card"><h2>① 年内累计详读 <span class="sub">年初至今累计YTD口径(2026年前三季;资产负债表/现金两端为时点数) · 格内小字与染色=累计同比(vs 去年同期截至同月) · <b style="color:#e02e2e">红=同比改善</b> <b style="color:#0a8f4e">绿=同比恶化</b>(A股惯例) · 成本费用类染色=累计增速vs营收累计 · 点格子看单季明细(值/同比/环比+柱图单季值·折线同比)</span></h2>
<div class="tabs">{tabs}</div><div id="panes">{panes}</div></div>"""

    # ── ② 体检卡(现有框架) ──
    sc, cc, hh = hc["score_sheet"], hc["cash_check"], hc["health"]
    qo = sc.get("parent_qoq") or {}
    npc, cr = cc.get("npc_ratio"), cc.get("cash_ratio")
    cover = (hh or {}).get("cash_short_debt_cover")
    b0 = (mx["balance"] or [])
    def bv(key):
        r = next((x for x in b0 if x["key"] == key), None)
        return r["values"][0] if r else None

    def light(ok, warn):
        return "✅" if ok else ("⚠️" if warn else "❌")

    sd = hc.get("stress_decompress") or {}       # 提前:step3 难看解压要用
    eng = hc.get("engines") or {}                # 提前:step5 订单引擎要用
    n_ev = sum(1 for v in (sd.get("evidence") or {}).values() if v)

    step1 = light((qo.get("qoq_pct") or 0) > 0, (qo.get("qoq_pct") or 0) > -10)
    step2 = light(npc is not None and npc >= 1, npc is not None and npc >= 0.5)
    # ③ SKILL.md§四:禁止对覆盖<1×孤立标❌。难看解压:3证=扩张性难看→⚠️;2证=混合/待证→⚠️;≤1证=衰退性难看→❌
    if cover is None:
        step3 = '<span class="muted">--</span>'
    elif cover >= 1.5:
        step3 = "✅"
    elif sd.get("triggered") and n_ev >= 2:
        step3 = "⚠️"
    elif cover >= 1:
        step3 = "⚠️"
    else:
        step3 = "❌"
    tag3 = ("(扩张性难看·三证齐备)" if n_ev == 3 else "(混合难看·%d/3证,下季待证)" % n_ev) \
        if step3 == "⚠️" and sd.get("triggered") else ""
    # ④ 应收增速 vs 营收增速(SKILL.md明文判据;"远超"量化为差≥30pct)
    ar_row = next((x for x in b0 if x["key"] == "accounts_rece"), None)
    ar_yoy = ar_row["yoy"][0] if ar_row and ar_row.get("yoy") else None
    rev_yoy = (sc.get("revenue_4q") or [{}])[0].get("yoy_pct")
    if ar_yoy is None or rev_yoy is None:
        step4 = "—"
    elif ar_yoy <= rev_yoy:
        step4 = "✅"
    elif ar_yoy - rev_yoy < 30:
        step4 = "⚠️"
    else:
        step4 = "❌"
    # ⑤ 前瞻:复用订单引擎判定(合同负债连续≥2季净增)
    step5 = "✅" if eng.get("order", {}).get("lit") else "—"
    steps = f"""<table class="steps">
<tr><td>{step1} ① 赚钱吗</td><td>最新单季归母 <b>{_f(qo.get('value'))}</b> 环比 <b class="{'red' if (qo.get('qoq_pct') or 0)>0 else 'green'}">{_yoy_html(qo.get('qoq_pct'), '亿')}</b></td></tr>
<tr><td>{step2} ② 真钱吗</td><td>净现比(累计) <b>{_f(npc)}</b> | 收现比(累计) <b>{_f(cr)}</b></td></tr>
<tr><td>{step3} ③ 会死吗</td><td>现金 <b>{_f(bv('monetary_funds'))}</b> vs 短债 <b>{_f((hh or {}).get('short_debt'))}</b> → 覆盖 <b>{_f(cover)}×</b> {tag3}</td></tr>
<tr><td>{step4} ④ 藏雷吗</td><td>应收 <b>{_f(bv('accounts_rece'))}</b>(增速 {_yoy_html(ar_yoy, '亿') or '--'} vs 营收 {_yoy_html(rev_yoy, '亿') or '--'}) 存货 <b>{_f(bv('inventory'))}</b> 商誉 <b>{_f(bv('goodwill')) if bv('goodwill') is not None else '无'}</b></td></tr>
<tr><td>{step5} ⑤ 前瞻</td><td>合同负债 <b>{_f(bv('contract_liab'))}</b> 在建/固定 <b>{_f((hh or {}).get('cip_to_fixed_pct'),1)}%</b></td></tr>
</table><div class="muted">信号灯为 SKILL.md 明文阈值的确定性判定;形态判读(连升/拐点/锯齿)与行业豁免归 Claude。</div>"""

    sd_html = ""
    if sd.get("triggered"):
        ev = " ".join(f"{'✅' if v else '❌'}{k.split('(')[0]}" for k, v in sd.get("evidence", {}).items())
        sd_html = f'<div class="warnbar"><b>难看解压:{sd.get("kind")}</b> {ev}</div>'
    ph = hc.get("phase") or {}
    ph_html = f'<p class="muted">分型:<b>{ph.get("phase")}</b> · 资本开支/经营净额 {_f(ph.get("capex_vs_ocf"))}× · 增量资金去向 产能{_f(ph.get("increment_to_capacity"))} vs 应收{_f(ph.get("increment_to_receivable"))}</p>' if ph else ""

    def lit(k):
        return "✅" if eng.get(k, {}).get("lit") else "—"

    eo, ec_, ep, ea, el = (eng.get("order", {}), eng.get("capacity", {}), eng.get("profit", {}),
                           eng.get("ammo", {}), eng.get("clean", {}))
    # v2.2:弹药引擎点亮归因——造血/定增/现金三源哪源点亮必须可读(定增取最新事件,列表按新→旧)
    pev = (ea.get("placement_events") or [{}])[0]
    ammo_src = []
    if (ea.get("capex_vs_ocf") is not None and ea.get("capex_vs_ocf") < 1):
        ammo_src.append("造血")
    if pev.get("raise_yi"):
        ammo_src.append(f"定增{pev['raise_yi']:g}亿@{pev.get('issue_price', 0):g}元")
    if (ea.get("cash_years") or 0) > 3:
        ammo_src.append(f"现金{ea.get('cash_years'):g}年")
    ammo_html = " | ".join([f"资本开支/经营净额 {_f(ea.get('capex_vs_ocf'))}×", f"现金可烧 {_f(ea.get('cash_years'),1)}年"]
                           + ([f"点亮源:{'/'.join(ammo_src)}"] if ammo_src else []))
    eng_html = f"""<table class="steps"><!-- steps:内容格允许换行(引擎④带定增归因后为最长行,窄屏nowrap会溢出) -->
<tr><td>{lit('order')} ①订单</td><td>合同负债4季 {'→'.join(f'{v:g}' for v in eo.get('cl_seq', [])) or '--'}亿</td></tr>
<tr><td>{lit('capacity')} ②产能</td><td>产能弹性 {_f(ec_.get('capacity_multiple'))}×</td></tr>
<tr><td>{lit('profit')} ③盈利</td><td>毛利率3季连升 {'✅' if ep.get('gm_up') else '—'} | 加速度 {_f(ep.get('accel_ppt'),1)}pct{' ⚠低基数' if ep.get('low_base') else ''}</td></tr>
<tr><td>{lit('ammo')} ④弹药</td><td>{ammo_html}</td></tr>
<tr><td>{lit('clean')} ⑤排雷</td><td>净现比(累计) {_f(el.get('npc'))} | 应收增量 {_f(el.get('to_receivable'))}</td></tr>
</table><p><b>引擎点亮 {eng.get('lit_count',0)}/5</b></p>"""
    adv = hc.get("advanced") or {}
    adv_html = f"""<p class="muted">进阶:扣非ROE {_f(adv.get('deduct_roe_simple_pct'),1)}% | ROIC {_f(adv.get('roic_pct'),1)}% |
CCC {_f(adv.get('ccc_days'),1)}天 | FCF(前三季累计) {_f(adv.get('fcf_yi'))} | 利息倍数(累计) {_f(adv.get('interest_cover'))}×</p>""" if adv else ""
    sec2 = f"""<div class="card"><h2>③ 体检卡 <span class="sub">五步动线 + 难看解压 + 增长五引擎</span></h2>
{sd_html}{steps}{ph_html}{eng_html}{adv_html}</div>"""

    # ── ③ 估值区(v2.6:标尺置顶/合并PE卡带可比/DCF敏感性矩阵/清算垫后) ──
    cyc = inp.get("cyclic_warning")
    warn = '<div class="warnbar">⚠ 强周期标的:经营现金流波动大,TTM FCF 基数失真,DCF 仅供参考(《手把手》:DCF 只适合稳定自由现金流企业)</div>' if cyc else ""
    dp = val["default_params"]
    dres = val["methods"]["dcf"]["results"] or {}   # FCF≤0 时为空(不适用)
    dcn = val["methods"]["dcf"]["note"]
    d_n = dres.get("neutral") or {}
    lres = val["methods"]["liquidation"]["results"]
    mkt_m = val["methods"]["market_value"]
    mkt = mkt_m["targets"]
    pt = mkt_m.get("price_targets") or {}
    peers = mkt_m.get("peers") or []
    peer_self = mkt_m.get("peer_self")
    avg_pe = mkt_m.get("peer_avg_pe")
    cap = inp.get("market_cap")
    legend_skip = []
    if not dres:
        legend_skip.append("DCF 不适用(FCF≤0)不出点")
    if (lres["neutral"].get("liquidation_value") or 0) <= 0:
        legend_skip.append("清算价值为负不出点")
    legend_note = f'<span class="muted">(本标的:{"、".join(legend_skip)})</span>' if legend_skip else ""

    def dev_html(v):
        if v is None or not cap:
            return "--"
        pct = (cap / v - 1) * 100
        return (f'当前市值 <b>{_f(cap, 0)}亿</b> → '
                f'<b class="{"green" if pct < 0 else "red"}">{"低估" if pct < 0 else "高估"} {abs(pct):.0f}%</b>')

    peer_rows = "".join(
        f'<tr><td>{x["name"]}({x["code"]})</td><td>{_f(x.get("price"))}</td><td>{_f(x.get("pe"),1)}</td><td>{_f(x.get("mcap"),0)}</td></tr>'
        for x in peers)
    self_row = (f'<tr><td><b>{peer_self["name"]}({peer_self["code"]})</b></td><td>{_f(peer_self.get("price"))}</td>'
                f'<td><b>{_f(peer_self.get("pe"),1)}</b></td><td>{_f(peer_self.get("mcap"),0)}</td></tr>') if peer_self else ""
    peers_html = (f'<table class="peers"><tr><th>可比公司(同申万三级·盈利市值Top3)</th><th>现价</th><th>PE</th><th>市值(亿)</th></tr>{peer_rows}{self_row}'
                  f'<tr><td><b>平均 PE(含本标的)</b></td><td colspan="3"><b>{_f(avg_pe,1)}x</b> <span class="muted">(目标PE滑杆的市场锚)</span></td></tr></table>'
                  if peers else '<div class="muted" style="padding:6px 0">可比公司数据不可得(行情源窗口期),下次重跑恢复;目标PE可参考卡头 PE(TTM) 自行设定</div>')

    _np0 = inp.get("ttm_parent") or 0.0
    np0 = round(_np0, 1)
    # v2.6.5 用户定规:起点=TTM向下取整到10的倍数(如66.73→60),终点=起点×5(60~300)
    _np_min = max(int(_np0 // 10) * 10, 1) if _np0 else 1
    np_min = _np_min
    np_max = _np_min * 5
    np_step = 10 if _np_min >= 200 else (5 if _np_min >= 50 else 1)

    na = not dres
    d_dis = " disabled" if na else ""
    d_out = lambda v: ("不适用" if na else _f(v))
    sec3 = f"""<div class="card"><h2>④ 估值 <span class="sub">《手把手教你读财报》· 标尺置顶 · 滑杆实时重算(前后端同公式)</span></h2>
{warn}<div class="ruler" id="ruler"></div>
<div class="muted" style="margin-bottom:10px">图例:<b>■黑竖线=当前市值(市场事实,不随滑杆变)</b> | <span style="color:#e02e2e">●PE目标</span> <span style="color:#1651bb">●DCF</span> <span style="color:#0a8f4e">●清算</span>(彩点=当前假设下的价值,随滑杆/档位移动) | 黑线在彩点右侧=高估,左侧=低估;估值是区间不是点,假设敏感性比单值重要。{legend_note}</div>
<div class="valgrid">
<div class="valcard"><h3>股市价值(可比PE)<span class="muted"> · 合并EPS×PE</span></h3>
  <div class="vsplit">
  <div class="vleft">
  <div class="slider"><span class="gl" onclick="gloss('v_np')">归母净利润</span> <input type="range" id="v_np" min="{np_min}" max="{np_max}" step="{np_step}" value="{np0:.1f}" oninput="recalcValuation()"> <span id="v_np_v">{np0:.1f}亿</span> <span class="muted">({np_min}~{np_max}亿)</span></div>
  <div class="slider"><span class="gl" onclick="gloss('v_target_pe')">目标PE</span> <input type="range" id="v_pe" min="5" max="60" step="1" value="{dp['neutral']['target_pe']}" oninput="recalcValuation()"> <span id="v_pe_v">{dp['neutral']['target_pe']}x</span></div>
  <div>目标市值 <span class="bigval" id="mv_v">{_f(mkt['neutral'], 0)}</span> 亿 <span class="muted">(归母 <span id="mv_np">{np0:.1f}</span>亿 × <span id="mv_pe">{dp['neutral']['target_pe']}</span>x)</span></div>
  <div>参考价 <b id="mv_ps">{_f(pt.get('neutral'))}</b> 元</div>
  <div><span id="mv_dev">{dev_html(mkt['neutral'])}</span></div>
  <p class="muted">可比=同申万三级行业、剔除自身/亏损(PE≤0)/微利(PE>300)后的市值前三,加本标的共4家平均;口径为TTM实际,非研报的2026E预测</p>
  </div>
  <div class="vright">{peers_html}</div>
  </div></div>
<div class="valcard{' na' if na else ''}"><h3>DCF 现金流折现{'(不适用)' if na else ''}<span class="muted"> · 含敏感性矩阵</span></h3>
  <div class="slider"><span class="gl" onclick="gloss('v_wacc')">折现率WACC</span> <input type="range" id="v_r" min="5" max="15" step="0.1" value="{dp['neutral']['r']*100}" oninput="recalcValuation()"{d_dis}> <span id="v_r_v">{dp['neutral']['r']*100:.1f}%</span></div>
  <div class="slider"><span class="gl" onclick="gloss('v_g2')">永续增长</span> <input type="range" id="v_g2" min="0" max="5" step="0.1" value="{dp['neutral']['g2']*100}" oninput="recalcValuation()"{d_dis}> <span id="v_g2_v">{dp['neutral']['g2']*100:.1f}%</span></div>
  <div class="btns"><button class="btn" onclick="setTier('pessimistic',this)"{d_dis}>悲观</button><button class="btn on" onclick="setTier('neutral',this)"{d_dis}>中性</button><button class="btn" onclick="setTier('optimistic',this)"{d_dis}>乐观</button></div>
  <div>EV <b id="dcf_ev">{d_out(d_n.get('ev'))}</b> → 股权 <b id="dcf_eq">{d_out(d_n.get('equity'))}</b> → 每股 <b id="dcf_ps">{d_out(d_n.get('per_share'))}</b>元<br>对市值: <span id="dcf_dev">{"—" if na else dev_html(d_n.get('equity'))}</span></div>
  <div id="sens"></div>
  <p class="muted">{dcn}</p></div>
<div class="valcard"><h3>清算价值</h3>
  <div class="slider"><span class="gl" onclick="gloss('v_liq')">折扣缩放</span> <input type="range" id="v_liq" min="50" max="120" step="5" value="100" oninput="recalcValuation()"> <span id="v_liq_v">100%</span></div>
  <div>变现合计 <b id="liq_g">{_f(lres['neutral']['gross'])}</b> − 负债 {_f(lres['neutral']['liabilities'])} → <b id="liq_v">{_f(lres['neutral']['liquidation_value'])}</b> → 每股 <b id="liq_ps">{_f(lres['neutral']['per_share'])}</b>元</div>
  <p class="muted">折扣表:货币100% 应收80% 存货50% 固定/在建40% 无形30% 商誉0%;地板价,对照市值看安全垫</p></div>
</div></div>"""


    # ── ④ 纵向对比矩阵 ──
    v21 = report.get("v21") or {}
    solvency = (dv.get("偿债能力", []) or []) + (v21.get("偿债·补充", []) or [])
    # 全部默认展开(2026-12-29 用户偏好:整页不折叠);details 保留,可手动收起
    groups = [
        ("综合指标(官方口径 · 报告期累计)", _reorder_rows(v21.get("综合能力(官方口径)", []), _OFFICIAL_ORDER)),
        ("盈利能力(单季口径)", dv.get("盈利能力", [])),
        ("盈利能力(累计口径补充)", v21.get("盈利能力·补充", [])),
        ("成长能力(单季同比/环比)", dv.get("成长能力", [])),
        ("现金流质量(单季口径)", dv.get("现金流质量", [])),
        ("折旧摊销与非现金项目(报表附注 · 半年频)", v21.get("现金附注(半年频)", [])),
        ("偿债能力与资本结构", solvency),
        ("营运效率(TTM周转)", dv.get("营运效率", [])),
        ("每股指标", dv.get("每股", [])),
        ("资产结构占比", v21.get("结构占比", [])),
        ("费用结构(单季口径)", dv.get("费用结构", [])),
        ("估值水平(补充)", v21.get("估值补充", [])),
        ("员工与人均(最新披露)", v21.get("员工与人均(最新披露)", [])),
        ("财务风险排查(应收/存货/商誉/现金安全垫)", report.get("shoubashou", [])),
    ]
    TRANSPOSE_MAX = 4   # ≤4项小组转置为矮卡(季度做行,列数=指标数,多了必溢出);5-8项中组单表入网格;>8项大组拆两半占整行
    GROUP_NOTES = {
        "综合指标(官方口径 · 报告期累计)": "报告期累计口径,环比=本期vs上期累计(窗口长度不同,看趋势方向为主);同比由官方12期指标现算,ROE加权系官方个别期缺失时(如借壳重组期)同比基数以自算单季年化ROE回填(口径差=加权vs期末)",
        "营运效率(TTM周转)": "自算周转天数=期末余额×360÷TTM流量(v2.4起含合同资产/负债等7项家族);官方组为平均余额年化口径,绝对值系统性偏低(如合同负债 116 vs 官方口径 74),跨源比较只看趋势方向",
    }

    def _count_moves(rows):
        """本季(第0列)改善/恶化计数,判据与 _cell 染色完全同源(v2.3.4 同比口径;
        v2.3.5 成本费用类按"增速 vs 营收增速"相对判据)"""
        imp = wor = 0
        for r in rows:
            chg, d = _g(r.get("yoy"), 0), r.get("direction", 0)
            if chg is None:
                continue
            if r["key"] in COST_KEYS:
                ref = _g(_REV_YOY, 0)
                if ref is None or abs(chg - ref) < 2:
                    continue
                improve = chg < ref
            else:
                if d == 0 or abs(chg) < 2:
                    continue
                improve = (chg > 0) if d == 1 else (chg < 0)
            imp, wor = (imp + 1, wor) if improve else (imp, wor + 1)
        return imp, wor

    secs = []
    for name, rows in groups:
        if not rows:
            continue
        imp, wor = _count_moves(rows)
        trans = len(rows) <= TRANSPOSE_MAX
        hint = " · 手把手行含判读提示" if "手把手" in name else ""
        note = GROUP_NOTES.get(name, "")
        if trans:
            tbl = _matrix_table_t(rows, qs)
        elif len(rows) > 8:
            tbl = _matrix_table_2col(rows, qs)     # 大组:占整行,左右两半
        else:
            tbl = _matrix_table(rows, qs)          # 中组(5-8项):单表放入网格单元
        cls = "" if (trans or len(rows) <= 8) else ' class="big"'
        note_html = f'<div class="muted" style="padding:2px 8px">⚠ {note}</div>' if note else ""
        cnt_html = (f'<span class="cnt">最新季 <b class="red">↑{imp}</b>/<b class="green">↓{wor}</b></span>'
                    if imp + wor else "")
        secs.append(f'<details open{cls}><summary>{name}({len(rows)}项) {cnt_html}</summary>'
                    f'<div class="muted" style="padding:2px 8px">红=同比改善 绿=同比恶化(A股惯例;成本费用类=增速vs营收,慢于营收为改善) 深浅=幅度{hint}</div>{note_html}'
                    f'{tbl}{_hints_block(rows)}</details>')
    sec4 = f"""<div class="card"><h2>② 财务指标(近{len(qs)}季) <span class="sub">{" / ".join(qs)} · 红改善/绿恶化 · 点格子下钻走势与形态</span></h2><div class="mgrid">{''.join(secs)}</div></div>"""

    # ── ⑤ 页脚 ──
    foot = f"""<footer>数据来源:东方财富 F10(三大报表全科目) + push2 行情 | 生成于 {gen} |
简化口径:ROE/周转/ROIC 与同花顺存在加权差异;股本按面值1元近似 | <b>非投资建议</b></footer>"""

    # ── JS ──
    js = """
let CUR={drill:null,chart:null};
const D=JSON.parse(document.getElementById('DATA').textContent);
function sw(el,i){document.querySelectorAll('.tab').forEach(t=>t.classList.remove('on'));el.classList.add('on');
document.querySelectorAll('.tabpane').forEach((p,j)=>p.style.display=j===i?'':'none');}
document.querySelectorAll('.tabpane').forEach((p,j)=>p.style.display=j===0?'':'none');
/* v2.2:findRow 搜索顺序 derived→v21→raw(附注类真值在v21半年频组,raw里是差分残骸) */
function findRow(key){for(const g of [D.derived,D.v21,D.raw_matrix]){for(const k in g){const r=(g[k]||[]).find? (g[k]||[]).find(x=>x.key===key):null;if(r)return r;}}
for(const r of (D.shoubashou||[]))if(r.key===key)return r;return null;}
function autoAttribution(v){const s=v.filter(x=>x!==null&&x!==undefined);if(s.length<3)return '数据不足';
const d=s.slice(1).map((x,i)=>x-s[i]);const up=d.filter(x=>x>0).length;
if(up===d.length)return '连续上升(趋势成立)';if(up===0)return '连续下降(趋势成立)';
const last2=d.slice(-2);if(last2[0]*last2[1]<0)return '近两季方向反转(拐点信号,最高权重)';
return '锯齿波动(降权,看均值)';}
function drill(key,col){const r=findRow(key);if(!r)return;
const qs=D.quarters.slice().reverse(),vs=r.values.slice().reverse();
document.getElementById('m-title').textContent=r.name+' ('+r.unit+')';
const tbl=document.getElementById('m-tbl');tbl.innerHTML='<tr><th>季度</th><th>值</th><th>同比</th><th>环比</th></tr>'+
qs.map((q,i)=>{let y=r.yoy?[...(r.yoy)].reverse()[i]:null,p=r.qoq?[...(r.qoq)].reverse()[i]:null;
if(p===null||p===undefined){const a=vs[i],b=vs[i-1];if(a!=null&&b!=null)p=(r.unit==='%'?a-b:((a>0&&b>=0.01)?(a/b-1)*100:null));}
const fm=x=>x===null||x===undefined?'--':(r.unit==='%'?x.toFixed(1)+'%':x.toFixed(2));
return '<tr><td>'+q+'</td><td>'+fm(vs[i])+'</td><td>'+(y===null||y===undefined?'--':(r.unit==='%'?(y>0?'+':'')+y.toFixed(1)+'pct':(y>0?'+':'')+y.toFixed(1)+'%'))+'</td><td>'+(p===null||p===undefined?'--':(p>0?'+':'')+p.toFixed(1)+'%')+'</td></tr>';}).join('');
const single=(r.values||[]).length<=2?' | 单值行(时点/估值类,依赖现价市值,无历史序列)':'';
document.getElementById('m-attr').textContent='形态: '+autoAttribution(vs)+single+(r.verdict_hint?(' | '+r.verdict_hint):'');
document.getElementById('modal').style.display='flex';
if(CUR.chart)CUR.chart.dispose();
CUR.chart=echarts.init(document.getElementById('chart'));
/* v2.5 用户定:图固定"柱=各季数值,折线=同比";不再回退环比(yoy全缺则不画线) */
let ys=(r.yoy||[]).slice().reverse(),yname='同比';
const hasY=ys.some(x=>x!==null&&x!==undefined);
const series=[{type:'bar',name:'数值',data:vs,itemStyle:{color:'#1651bb'},barMaxWidth:30}];
const yAx=[{type:'value',scale:true}];
if(hasY){series.push({type:'line',name:yname,yAxisIndex:1,data:ys,symbolSize:6,
lineStyle:{width:2,color:'#e02e2e'},itemStyle:{color:'#e02e2e'}});
yAx.push({type:'value',scale:true,axisLabel:{formatter:'{value}%'}});}
CUR.chart.setOption({grid:{left:56,right:hasY?52:16,top:30,bottom:28},
xAxis:{type:'category',data:qs},yAxis:yAx,series,
legend:{top:0,itemWidth:14,itemHeight:9},tooltip:{trigger:'axis'}});}
document.getElementById('modal').onclick=e=>{if(e.target.id==='modal'){e.target.style.display='none';if(CUR.chart){CUR.chart.dispose();CUR.chart=null;}}};
/* v3.0 学习模式:字段释义卡(点字段名=学含义,点数值格=看走势,两不干扰) */
function gloss(k){const g=(D.glossary||{})[k];if(!g)return;
const row=findRow(k);
let cur='';
if(row){const v=row.values&&row.values[0];const u=row.unit||'';
cur='本标的当前值: '+(v===null||v===undefined?'--':(u==='%'?v+'%':(u==='×'?v+'×':v)))+(row.name?' ('+row.name+')':'');}
document.getElementById('g-title').textContent=(row&&row.name)?row.name:k;
document.getElementById('g-def').innerHTML='<b>是什么</b> '+(g.d||'');
document.getElementById('g-read').innerHTML='<b>怎么读</b> '+(g.r||'');
document.getElementById('g-val').innerHTML=cur||'页头指标(全卡通用)';
document.getElementById('gmodal').style.display='flex';}
document.getElementById('gmodal').onclick=e=>{if(e.target.id==='gmodal')e.target.style.display='none';};
/* ── 估值重算(与 compute.py 同公式) ── */
const P=D.valuation,IN=P.inputs,DP=P.default_params;
function dcfJS(fcf0,g1,years,g2,r){if(!(fcf0>0)||r<=g2)return null;
let pv=0;for(let t=1;t<=years;t++)pv+=fcf0*Math.pow(1+g1,t)/Math.pow(1+r,t);
const tv=fcf0*Math.pow(1+g1,years)*(1+g2)/(r-g2);const pvt=tv/Math.pow(1+r,years);
return{ev:pv+pvt,pv,tv:pvt};}
function liqJS(scale){let gross=0;const b={};D.raw_matrix.balance.forEach(r=>{b[r.key]=r.values[0];});
for(const[k,d]of Object.entries(P.liq_discount||{})){const v=b[k];if(v==null)continue;
const eff=Math.max(0,Math.min(1,d*scale));gross+=v*eff;}
/* 清算=变现−总负债(《手把手》口径) */
return{gross:gross,val:gross-(b.total_liabilities||0)};}
/* v2.2:档位联动 g₁(后端 DEFAULT_PARAMS 分档 5%/15%/25%,此前前端恒用中性档,前后端不同公式) */
let TIER='neutral';
function setTier(t,btn){TIER=t;const p=DP[t];document.getElementById('v_r').value=p.r*100;
document.getElementById('v_g2').value=p.g2*100;document.getElementById('v_pe').value=p.target_pe;
document.getElementById('v_liq').value=Math.round(p.liq_scale*100);recalcValuation();
document.querySelectorAll('.btns .btn').forEach(b=>b.classList.remove('on'));
const bi={pessimistic:0,neutral:1,optimistic:2}[t]??1;(btn||document.querySelectorAll('.btns .btn')[bi]).classList.add('on');}
function recalcValuation(){const r=(+document.getElementById('v_r').value)/100,g2=(+document.getElementById('v_g2').value)/100,
pe=+document.getElementById('v_pe').value,sc=(+document.getElementById('v_liq').value)/100;
document.getElementById('v_r_v').textContent=(r*100).toFixed(1)+'%';   // v2.6.3: r已/100,显示须×回(旧版恒显0.1%/0.0%)
document.getElementById('v_g2_v').textContent=(g2*100).toFixed(1)+'%';
document.getElementById('v_pe_v').textContent=pe+'x';
document.getElementById('v_liq_v').textContent=Math.round(sc*100)+'%';
const fm=x=>x==null?'--':x.toFixed(1);
/* DCF(g₁随档位,与后端 dcf() 同参) */
const d=dcfJS(IN.ttm_fcf,DP[TIER].g1,5,g2,r);
if(d){const eq=d.ev-(IN.int_debt||0)+(IN.monetary_funds||0);
document.getElementById('dcf_ev').textContent=fm(d.ev);
document.getElementById('dcf_eq').textContent=fm(eq);
document.getElementById('dcf_ps').textContent=IN.total_shares?(eq/IN.total_shares).toFixed(2):'--';
const dev=IN.market_cap?(IN.market_cap/eq-1)*100:null;
document.getElementById('dcf_dev').innerHTML=dev==null?'--':(dev<0?'<b class="green">低估 '+Math.abs(dev).toFixed(0)+'%</b>':'<b class="red">高估 '+dev.toFixed(0)+'%</b>');}
/* 清算 */
const L=liqJS(sc);document.getElementById('liq_g').textContent=fm(L.gross);
document.getElementById('liq_v').textContent=fm(L.val);
document.getElementById('liq_ps').textContent=IN.total_shares?(L.val/IN.total_shares).toFixed(2):'--';
/* 股市价值(合并卡):归母滑杆(默认TTM,可假设)×目标PE → 目标市值+参考价(=市值/股本) */
const np=(+document.getElementById('v_np').value);                  // v2.6.4 归母假设
document.getElementById('v_np_v').textContent=np.toFixed(1)+'亿';
document.getElementById('mv_np').textContent=np.toFixed(1);
const mv=np*pe;document.getElementById('mv_pe').textContent=pe;
document.getElementById('mv_v').textContent=fm(mv);
const md=IN.market_cap?(IN.market_cap/mv-1)*100:null;
document.getElementById('mv_dev').innerHTML=md==null?'--':(md<0?'<b class="green">低估 '+Math.abs(md).toFixed(0)+'%</b>':'<b class="red">高估 '+md.toFixed(0)+'%</b>');
const mps=IN.total_shares?mv/IN.total_shares:null;   // 参考价(市值/股本,与原EPS×PE同源)
document.getElementById('mv_ps').textContent=mps==null?'--':mps.toFixed(2);
renderSens();
drawRuler(mv,L.val,d?d.ev-(IN.int_debt||0)+(IN.monetary_funds||0):null);}
/* v2.6 DCF敏感性矩阵(WACC×永续g,研报式):每格实时按当前档位g₁重算,滑杆r/g2=高亮格定位 */
function renderSens(){const el=document.getElementById('sens');const M=D.valuation.dcf_matrix;
if(!el)return;
if(!M){el.innerHTML='<div class="muted" style="padding:4px 0">敏感性矩阵:FCF≤0 不适用</div>';return;}
const r=(+document.getElementById('v_r').value)/100,g2=(+document.getElementById('v_g2').value)/100;
const cells=M.g2.map(g=>M.wacc.map(w=>{const d0=dcfJS(IN.ttm_fcf,DP[TIER].g1,5,g,w);
return (d0&&IN.total_shares)?(d0.ev-(IN.int_debt||0)+(IN.monetary_funds||0))/IN.total_shares:null;}));
let bi=-1,bj=-1,bd=1e9;
M.g2.forEach((g,i)=>M.wacc.forEach((w,j)=>{const d0=Math.abs(g-g2)+Math.abs(w-r);if(d0<bd){bd=d0;bi=i;bj=j;}}));
let h='<table class="sens"><tr><th>每股(元) WACC→</th>'+M.wacc.map(w=>'<th>'+(w*100).toFixed(2)+'%</th>').join('')+'</tr>';
M.g2.forEach((g,i)=>{h+='<tr><th>永续'+(g*100).toFixed(1)+'%</th>'+cells[i].map((c,j)=>'<td class="'+((i===bi&&j===bj)?'on':'')+'">'+((c==null||!isFinite(c))?'--':c.toFixed(1))+'</td>').join('')+'</tr>';});
h+='</table>';el.innerHTML=h;}
function drawRuler(mv,liq,dcfEq){const el=document.getElementById('ruler');const vals=[mv,liq,dcfEq,IN.market_cap].filter(x=>x&&x>0);
if(!vals.length){el.innerHTML='';return;}const lo=Math.min(...vals)*0.9,hi=Math.max(...vals)*1.1;
const pos=x=>((x-lo)/(hi-lo)*100).toFixed(1);let h='';
if(IN.market_cap)h+='<div class="marker" style="left:'+pos(IN.market_cap)+'%"><span class="tag">当前市值 '+fmB(IN.market_cap)+'</span></div>';
const pts=[[liq,'#0a8f4e','清算'],[dcfEq,'#1651bb','DCF'],[mv,'#e02e2e','PE目标']];
for(const[v,c,n]of pts)if(v&&v>0)h+='<div class="pt" style="left:'+pos(v)+'%;background:'+c+'"><span class="ptag">'+n+' '+fmB(v)+'</span></div>';
el.innerHTML=h;}
function fmB(x){return x==null?'--':(Math.abs(x)>=1?x.toFixed(0)+'亿':x.toFixed(1)+'亿');}
recalcValuation();
"""

    data_json = json.dumps(report, ensure_ascii=False)
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{m['name']}({m['code']}) 三张表速读 · {qs[0] if qs else ''}</title>
<style>{CSS}</style></head><body><div class="wrap">
{cdn_note}{head}{sec1}{sec4}{sec2}{sec3}{foot}
</div>
<div id="gmodal"><div class="box"><h3 id="g-title"></h3><div class="gd" id="g-def"></div><div class="gd" id="g-read"></div><div class="gv" id="g-val"></div></div></div>
<div id="modal"><div class="box"><h2 id="m-title"></h2><div id="chart"></div>
<table id="m-tbl"></table><p class="muted" id="m-attr"></p></div></div>
<script id="DATA" type="application/json">{data_json}</script>
{ec_tag}<script>{js}</script></body></html>"""
