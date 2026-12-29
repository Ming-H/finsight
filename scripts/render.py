#!/usr/bin/env python3
"""three-sheets render · v2 单文件 HTML 交互速读卡(零外部依赖,ECharts 内嵌离线可开)

    from render import render_html
    html = render_html(report_json)   # str, 双击即开
"""
import json
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"

# ══════════════ CSS ══════════════
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;background:#f5f6f8;color:#1d2129;font-size:14px;line-height:1.6}
.wrap{max-width:1280px;margin:0 auto;padding:16px}
.card{background:#fff;border-radius:10px;box-shadow:0 1px 3px rgba(0,0,0,.08);padding:18px 20px;margin-bottom:14px}
h1{font-size:20px;margin-bottom:4px} h2{font-size:16px;margin-bottom:10px;color:#0f2440}
h2 .sub{font-weight:normal;font-size:12px;color:#86909c}
.muted{color:#86909c;font-size:12px}
.headrow{display:flex;flex-wrap:wrap;gap:18px;align-items:baseline;margin:6px 0 2px}
.kpi{background:#f7f8fa;border-radius:8px;padding:6px 14px;font-size:13px}
.kpi b{font-size:16px}
.red{color:#e02e2e} .green{color:#0a8f4e} .gray{color:#86909c}
/* Tab */
.tabs{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tab{padding:5px 14px;border-radius:6px;cursor:pointer;background:#f2f3f5;color:#4e5969;font-size:13px}
.tab.on{background:#1651bb;color:#fff}
/* 表格 */
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:5px 10px;text-align:right;border-bottom:1px solid #f0f1f3;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{color:#4e5969;font-weight:600;background:#fafbfc;position:sticky;top:0}
td .v{font-weight:600} td .y{font-size:11px;display:block;color:#86909c}
/* 波动色块: 红=改善 绿=恶化(A股惯例), 强度1-3 */
.u1{background:rgba(224,46,46,.08)} .u2{background:rgba(224,46,46,.18)} .u3{background:rgba(224,46,46,.30)}
.d1{background:rgba(10,143,78,.08)} .d2{background:rgba(10,143,78,.18)} .d3{background:rgba(10,143,78,.30)}
td.clickable{cursor:pointer} td.clickable:hover{outline:2px solid #1651bb;outline-offset:-2px}
/* details 分组 */
details{margin:4px 0}
details summary{cursor:pointer;font-weight:600;padding:6px 8px;background:#f7f8fa;border-radius:6px;font-size:13px}
details[open] summary{border-left:3px solid #1651bb}
/* 迷你条 */
.spark{display:inline-block;height:8px;border-radius:2px;background:#4080ff;vertical-align:middle;margin-left:6px;opacity:.75}
/* 体检卡 */
.verdict{display:inline-block;width:20px;text-align:center}
.steps td:first-child{white-space:nowrap}
/* 估值 */
.valgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.valcard{border:1px solid #e5e6eb;border-radius:8px;padding:12px}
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
"""


def _f(v, nd=2):
    if v is None:
        return '<span class="muted">--</span>'
    return f"{v:,.{nd}f}"


def _yoy_html(y, unit):
    """同比小字: %类指标显示 pct 变化(百分点), 其他显示 %"""
    if y is None:
        return ""
    if unit == "%":
        return f"{'+' if y >= 0 else ''}{y:.1f}pct"
    return f"{'+' if y >= 0 else ''}{y:.1f}%"


def _g(lst, i):
    return lst[i] if lst and i < len(lst) else None


def _cell(row, col):
    """矩阵格子: 值 + 同比 + 波动色块(手把手专项行长度可<4季,安全取值)
    色块类并入 class 属性(曾因生成重复 class 属性被浏览器忽略,2026-12-29 修复)"""
    v, y, u, d = _g(row["values"], col), _g(row["yoy"], col), row["unit"], row["direction"]
    cls = ""
    if y is not None and d != 0 and abs(y) >= 2:
        improve = (y > 0) if d == 1 else (y < 0)   # direction=1 增为改善; -1 减为改善
        mag = min(3, 1 + int(abs(y) // 15))
        cls = f" {'u' if improve else 'd'}{mag}"
    val = _f(v)
    if u == "%" and v is not None:
        val = f"{v:.1f}%"
    elif u == "×" and v is not None:
        val = f"{v:.2f}×"
    elif u == "元" and v is not None:
        val = f"{v:.2f}"
    return (f'<td class="clickable{cls}" onclick="drill(\'{row["key"]}\',{col})">'
            f'<span class="v">{val}</span><span class="y">{_yoy_html(y, u)}</span></td>')


def _matrix_table(rows, quarters):
    head = "".join(f"<th>{q}</th>" for q in quarters)
    body = []
    for r in rows:
        cells = "".join(_cell(r, i) for i in range(len(quarters)))
        body.append(f'<tr><td>{r["name"]}<span class="muted"> {r["unit"]}</span></td>{cells}</tr>')
    return f"<table><tr><th>指标</th>{head}</tr>{''.join(body)}</table>"


def _detail_tab(tbl_rows, quarters, title):
    mx = max((abs(x) for r in tbl_rows for x in r["values"] if x is not None), default=1) or 1
    body = []
    for r in tbl_rows:
        tds = _cell(r, 0) + f'<td class="muted">{_yoy_html(r["yoy"][0], r["unit"]) or "--"}</td>' \
                 f'<td class="muted">{_yoy_html(r["qoq"][0], r["unit"]) or "--"}</td>'
        w = 0
        if r["values"][0] is not None:
            w = max(2, int(abs(r["values"][0]) / mx * 60))
        body.append(f'<tr><td>{r["name"]}</td>{tds}<td><span class="spark" style="width:{w}px"></span></td></tr>')
    return f"""<div class="tabpane" id="pane-{title}">
<table><tr><th>科目</th><th>当季值(亿)</th><th>同比</th><th>环比</th><th>4季位置</th></tr>{''.join(body)}</table></div>"""


def _fmt_big(v, nd=1, unit="亿"):
    return f"{v:,.{nd}f}{unit}" if v is not None else "--"


def render_html(report: dict) -> str:
    m = report["meta"]
    q = m.get("quote") or {}
    qs = report["quarters"]
    mx = report["raw_matrix"]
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
    qwarn = ('<div class="warnbar">⚠ 行情取数失败(push2/腾讯均不可达):现价/市值/PE/PB 缺失,估值对照不可用;'
             '财报数据完整,可稍后重跑 report.py 刷新行情</div>' if not q.get("price") else "")
    head = f"""<h1>{m['name']}({m['code']}) · 三张表速读</h1>
<div class="muted">最新报告期 <b>{m['latest_period']} {m.get('latest_report_type','')}</b>(披露 {m.get('notice_date','--')}) · 单位:亿元(每股指标为元) · 数据:东方财富F10/push2 · 生成 {m.get('generated_at','')}</div>
<div class="headrow">
<span class="kpi">现价 <b class="red">{_f(q.get('price'))}</b></span>
<span class="kpi">总市值 <b>{_fmt_big(inp.get('market_cap'))}</b></span>
<span class="kpi">PE(TTM) <b>{_f(pe,1)}</b></span>
<span class="kpi">PB <b>{_f(q.get('pb'),1)}</b></span>
<span class="kpi">TTM归母 <b>{_fmt_big(inp.get('ttm_parent'))}</b></span>
<span class="kpi">TTM自由现金流 <b>{_fmt_big(inp.get('ttm_fcf'))}</b></span>
</div>{qwarn}"""

    # ── ① 当季详读 Tab ──
    tabs = "".join(f'<div class="tab{" on" if i==0 else ""}" onclick="sw(this,{i})" data-i="{i}">{t}</div>'
                   for i, t in enumerate(["利润表", "资产负债表", "现金流量表"]))
    panes = (_detail_tab(mx["income"], qs, "inc")
             + _detail_tab(mx["balance"], qs, "bal")
             + _detail_tab(mx["cashflow"], qs, "cf"))
    sec1 = f"""<div class="card"><h2>① 当季详读 <span class="sub">单季口径(资产负债表为时点数) · 点任一格子看4季走势</span></h2>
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

    step1 = light((qo.get("qoq_pct") or 0) > 0, (qo.get("qoq_pct") or 0) > -10)
    step2 = light(npc is not None and npc >= 1, npc is not None and npc >= 0.5)
    step3 = light(cover is not None and cover >= 1.5, cover is not None and cover >= 1)
    steps = f"""<table class="steps">
<tr><td>{step1} ① 赚钱吗</td><td>最新单季归母 <b>{_f(qo.get('value'))}</b> 环比 <b class="{'red' if (qo.get('qoq_pct') or 0)>0 else 'green'}">{_yoy_html(qo.get('qoq_pct'), '亿')}</b></td></tr>
<tr><td>{step2} ② 真钱吗</td><td>净现比 <b>{_f(npc)}</b> | 收现比 <b>{_f(cr)}</b></td></tr>
<tr><td>{step3} ③ 会死吗</td><td>现金 <b>{_f(bv('monetary_funds'))}</b> vs 短债 <b>{_f((hh or {}).get('short_debt'))}</b> → 覆盖 <b>{_f(cover)}×</b></td></tr>
<tr><td>④ 藏雷吗</td><td>应收 <b>{_f(bv('accounts_rece'))}</b> 存货 <b>{_f(bv('inventory'))}</b> 商誉 <b>{_f(bv('goodwill'))}</b></td></tr>
<tr><td>⑤ 前瞻</td><td>合同负债 <b>{_f(bv('contract_liab'))}</b> 在建/固定 <b>{_f((hh or {}).get('cip_to_fixed_pct'),1)}%</b></td></tr>
</table><div class="muted">信号灯为 SKILL.md 明文阈值的确定性判定;形态判读(连升/拐点/锯齿)与行业豁免归 Claude。</div>"""

    sd = hc.get("stress_decompress") or {}
    sd_html = ""
    if sd.get("triggered"):
        ev = " ".join(f"{'✅' if v else '❌'}{k.split('(')[0]}" for k, v in sd.get("evidence", {}).items())
        sd_html = f'<div class="warnbar"><b>难看解压:{sd.get("kind")}</b> {ev}</div>'
    ph = hc.get("phase") or {}
    ph_html = f'<p class="muted">分型:<b>{ph.get("phase")}</b> · 资本开支/经营净额 {_f(ph.get("capex_vs_ocf"))}× · 增量资金去向 产能{_f(ph.get("increment_to_capacity"))} vs 应收{_f(ph.get("increment_to_receivable"))}</p>' if ph else ""
    eng = hc.get("engines") or {}

    def lit(k):
        return "✅" if eng.get(k, {}).get("lit") else "—"

    eo, ec_, ep, ea, el = (eng.get("order", {}), eng.get("capacity", {}), eng.get("profit", {}),
                           eng.get("ammo", {}), eng.get("clean", {}))
    eng_html = f"""<table>
<tr><td>{lit('order')} ①订单</td><td>合同负债4季 {'→'.join(f'{v:g}' for v in eo.get('cl_seq', [])) or '--'}亿</td></tr>
<tr><td>{lit('capacity')} ②产能</td><td>产能弹性 {_f(ec_.get('capacity_multiple'))}×</td></tr>
<tr><td>{lit('profit')} ③盈利</td><td>毛利率3季连升 {'是' if ep.get('gm_up') else '否'} | 加速度 {_f(ep.get('accel_ppt'),1)}pct{' ⚠低基数' if ep.get('low_base') else ''}</td></tr>
<tr><td>{lit('ammo')} ④弹药</td><td>资本开支/经营净额 {_f(ea.get('capex_vs_ocf'))}× | 现金可烧 {_f(ea.get('cash_years'),1)}年</td></tr>
<tr><td>{lit('clean')} ⑤排雷</td><td>净现比 {_f(el.get('npc'))} | 应收增量 {_f(el.get('to_receivable'))}</td></tr>
</table><p><b>引擎点亮 {eng.get('lit_count',0)}/5</b></p>"""
    adv = hc.get("advanced") or {}
    adv_html = f"""<p class="muted">进阶:扣非ROE {_f(adv.get('deduct_roe_simple_pct'),1)}% | ROIC {_f(adv.get('roic_pct'),1)}% |
CCC {_f(adv.get('ccc_days'),1)}天 | FCF {_f(adv.get('fcf_yi'))} | 利息倍数 {_f(adv.get('interest_cover'))}×</p>""" if adv else ""
    sec2 = f"""<div class="card"><h2>② 体检卡 <span class="sub">五步动线 + 难看解压 + 五引擎(现有框架)</span></h2>
{sd_html}{steps}{ph_html}{eng_html}{adv_html}</div>"""

    # ── ③ 估值区 ──
    cyc = inp.get("cyclic_warning")
    warn = '<div class="warnbar">⚠ 强周期标的:经营现金流波动大,TTM FCF 基数失真,DCF 仅供参考(《手把手》:DCF 只适合稳定自由现金流企业)</div>' if cyc else ""
    dp = val["default_params"]
    dres = val["methods"]["dcf"]["results"] or {}   # FCF≤0 时为空(不适用)
    dcn = val["methods"]["dcf"]["note"]
    d_n = dres.get("neutral") or {}
    lres = val["methods"]["liquidation"]["results"]
    mkt = val["methods"]["market_value"]["targets"]
    ep = val["methods"]["eps_pe"]
    cap = inp.get("market_cap")

    def dev_html(v):
        if v is None or not cap:
            return "--"
        pct = (cap / v - 1) * 100
        return (f'当前市值 <b>{_f(cap, 0)}亿</b> → '
                f'<b class="{"green" if pct < 0 else "red"}">{"低估" if pct < 0 else "高估"} {abs(pct):.0f}%</b>')

    sec3 = f"""<div class="card"><h2>③ 估值 <span class="sub">《手把手教你读财报》四法 · 滑杆实时重算(前后端同公式)</span></h2>
{warn}<div class="valgrid">
<div class="valcard"><h3>DCF 现金流折现</h3>
  <div class="slider">折现率 <input type="range" id="v_r" min="5" max="15" step="0.5" value="{dp['neutral']['r']*100}" oninput="recalcValuation()"> <span id="v_r_v">{dp['neutral']['r']*100:.1f}%</span></div>
  <div class="slider">永续增长 <input type="range" id="v_g2" min="0" max="5" step="0.5" value="{dp['neutral']['g2']*100}" oninput="recalcValuation()"> <span id="v_g2_v">{dp['neutral']['g2']*100:.1f}%</span></div>
  <div class="btns"><button class="btn" onclick="setTier('pessimistic',this)">悲观</button><button class="btn on" onclick="setTier('neutral',this)">中性</button><button class="btn" onclick="setTier('optimistic',this)">乐观</button></div>
  <div>EV <b id="dcf_ev">{_f(d_n.get('ev'))}</b> → 股权 <b id="dcf_eq">{_f(d_n.get('equity'))}</b> → 每股 <b id="dcf_ps">{_f(d_n.get('per_share'))}</b>元<br>对市值: <span id="dcf_dev">{dev_html(d_n.get('equity'))}</span></div>
  <p class="muted">{dcn}</p></div>
<div class="valcard"><h3>清算价值</h3>
  <div class="slider">折扣缩放 <input type="range" id="v_liq" min="50" max="120" step="5" value="100" oninput="recalcValuation()"> <span id="v_liq_v">100%</span></div>
  <div>变现合计 <b id="liq_g">{_f(lres['neutral']['gross'])}</b> − 负债 {_f(lres['neutral']['liabilities'])} → <b id="liq_v">{_f(lres['neutral']['liquidation_value'])}</b> → 每股 <b id="liq_ps">{_f(lres['neutral']['per_share'])}</b>元</div>
  <p class="muted">折扣表:货币100% 应收80% 存货50% 固定/在建40% 无形30% 商誉0%</p></div>
<div class="valcard"><h3>股市价值(可比PE)</h3>
  <div class="slider">目标PE <input type="range" id="v_pe" min="5" max="60" step="1" value="{dp['neutral']['target_pe']}" oninput="recalcValuation()"> <span id="v_pe_v">{dp['neutral']['target_pe']}x</span></div>
  <div>目标市值 <span class="bigval" id="mv_v">{_f(mkt['neutral'], 0)}</span> 亿 <span class="muted">(= TTM归母{_fmt_big(inp.get('ttm_parent'), 0)} × <span id="mv_pe">{dp['neutral']['target_pe']}</span>x,随滑杆变)</span><br>
  <span id="mv_dev">{dev_html(mkt['neutral'])}</span></div></div>
<div class="valcard"><h3>EPS × PE</h3>
  <div>TTM EPS <b>{_f(ep.get('ttm_eps'))}</b>元 × 目标PE(联动左卡) = 参考价 <b id="epp_v">{_f(ep['targets']['neutral'])}</b>元 vs 现价 {_f(q.get('price'))}元</div>
  <p class="muted">股价=EPS×PE;参考价高于现价=市场给价低于该PE档</p></div>
</div>
<div class="ruler" id="ruler"></div>
<div class="muted">图例:<b>■黑竖线=当前市值(市场事实,不随滑杆变)</b> | <span style="color:#e02e2e">●PE目标</span> <span style="color:#1651bb">●DCF</span> <span style="color:#0a8f4e">●清算</span>(彩点=当前假设下的价值,随滑杆/档位移动) | 黑线在彩点右侧=高估,左侧=低估;估值是区间不是点,假设敏感性比单值重要。</div></div>"""

    # ── ④ 纵向对比矩阵 ──
    v21 = report.get("v21") or {}
    groups = [
        ("综合能力 · 官方口径(报告期累计,东财主要指标)", v21.get("综合能力(官方口径)", []), True),
        ("衍生 · 盈利能力", dv.get("盈利能力", []), True),
        ("衍生 · 成长能力", dv.get("成长能力", []), True),
        ("衍生 · 现金流质量", dv.get("现金流质量", []), True),
        ("衍生 · 每股指标", dv.get("每股", []), False),
        ("衍生 · 偿债能力", dv.get("偿债能力", []), False),
        ("衍生 · 营运效率", dv.get("营运效率", []), False),
        ("衍生 · 费用结构", dv.get("费用结构", []), False),
        ("盈利能力 · 补充(报告期累计)", v21.get("盈利能力·补充", []), False),
        ("偿债 · 补充", v21.get("偿债·补充", []), False),
        ("结构占比", v21.get("结构占比", []), False),
        ("估值补充", v21.get("估值补充", []), False),
        ("现金附注(半年频,仅中报/年报有值)", v21.get("现金附注(半年频)", []), False),
        ("手把手专项", report.get("shoubashou", []), False),
        ("原始 · 利润表(单季)", mx["income"], False),
        ("原始 · 现金流量表(单季)", mx["cashflow"], False),
        ("原始 · 资产负债表(时点)", mx["balance"], False),
    ]
    secs = []
    for name, rows, open_ in groups:
        if not rows:
            continue
        hint = " · 手把手行含判读提示" if "手把手" in name else ""
        secs.append(f'<details{" open" if open_ else ""}><summary>{name}({len(rows)}项)</summary>'
                    f'<div class="muted" style="padding:2px 8px">红=同比改善 绿=恶化(A股惯例) 深浅=幅度{hint}</div>'
                    f'{_matrix_table(rows, qs)}</details>')
    sec4 = f"""<div class="card"><h2>④ 纵向对比矩阵 <span class="sub">近{len(qs)}季 · {" / ".join(qs)} · 点格子下钻</span></h2>{''.join(secs)}</div>"""

    # ── ⑤ 页脚 ──
    foot = f"""<footer>数据来源:东方财富 F10(三大报表全科目) + push2 行情 | 生成于 {m.get('generated_at','')} |
简化口径:ROE/周转/ROIC 与同花顺存在加权差异;股本按面值1元近似 | <b>非投资建议</b></footer>"""

    # ── JS ──
    js = """
let CUR={drill:null,chart:null};
const D=JSON.parse(document.getElementById('DATA').textContent);
function sw(el,i){document.querySelectorAll('.tab').forEach(t=>t.classList.remove('on'));el.classList.add('on');
document.querySelectorAll('.tabpane').forEach((p,j)=>p.style.display=j===i?'':'none');}
document.querySelectorAll('.tabpane').forEach((p,j)=>p.style.display=j===0?'':'none');
function findRow(key){for(const g of [D.derived,D.raw_matrix]){for(const k in g){const r=(g[k]||[]).find? (g[k]||[]).find(x=>x.key===key):null;if(r)return r;}}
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
qs.map((q,i)=>{const y=r.yoy?[...(r.yoy)].reverse()[i]:null,p=r.qoq?[...(r.qoq)].reverse()[i]:null;
const fm=x=>x===null||x===undefined?'--':(r.unit==='%'?x.toFixed(1)+'%':x.toFixed(2));
return '<tr><td>'+q+'</td><td>'+fm(vs[i])+'</td><td>'+(y===null||y===undefined?'--':(r.unit==='%'?(y>0?'+':'')+y.toFixed(1)+'pct':(y>0?'+':'')+y.toFixed(1)+'%'))+'</td><td>'+(p===null||p===undefined?'--':(p>0?'+':'')+p.toFixed(1)+'%')+'</td></tr>';}).join('');
document.getElementById('m-attr').textContent='形态: '+autoAttribution(vs)+(r.verdict_hint?(' | '+r.verdict_hint):'');
document.getElementById('modal').style.display='flex';
if(CUR.chart)CUR.chart.dispose();
CUR.chart=echarts.init(document.getElementById('chart'));
CUR.chart.setOption({grid:{left:50,right:16,top:24,bottom:28},
xAxis:{type:'category',data:qs},yAxis:{type:'value',scale:true},
series:[{type:'line',data:vs,symbolSize:8,lineStyle:{width:2.5,color:'#1651bb'},itemStyle:{color:'#1651bb'},
areaStyle:{color:'rgba(22,81,187,.08)'}}],tooltip:{trigger:'axis'}});}
document.getElementById('modal').onclick=e=>{if(e.target.id==='modal'){e.target.style.display='none';if(CUR.chart){CUR.chart.dispose();CUR.chart=null;}}};
/* ── 估值重算(与 compute.py 同公式) ── */
const P=D.valuation,IN=P.inputs,DP=P.default_params;
function dcfJS(fcf0,g1,years,g2,r){if(!(fcf0>0)||r<=g2)return null;
let pv=0;for(let t=1;t<=years;t++)pv+=fcf0*Math.pow(1+g1,t)/Math.pow(1+r,t);
const tv=fcf0*Math.pow(1+g1,years)*(1+g2)/(r-g2);const pvt=tv/Math.pow(1+r,years);
return{ev:pv+pvt,pv,tv:pvt};}
function liqJS(scale){let gross=0;const b={};D.raw_matrix.balance.forEach(r=>{b[r.key]=r.values[0];});
for(const[k,d]of Object.entries(P.liq_discount||{})){const v=b[k];if(v==null)continue;
const eff=Math.max(0,Math.min(1,d*scale));gross+=v*eff;}
return{gross:gross,val:gross-(IN.int_debt!=null?0:0)-((b.total_liabilities||0))};}
function setTier(t,btn){const p=DP[t];document.getElementById('v_r').value=p.r*100;
document.getElementById('v_g2').value=p.g2*100;document.getElementById('v_pe').value=p.target_pe;
document.getElementById('v_liq').value=Math.round(p.liq_scale*100);recalcValuation();
document.querySelectorAll('.btns .btn').forEach(b=>b.classList.remove('on'));
const bi={pessimistic:0,neutral:1,optimistic:2}[t]??1;(btn||document.querySelectorAll('.btns .btn')[bi]).classList.add('on');}
function recalcValuation(){const r=(+document.getElementById('v_r').value)/100,g2=(+document.getElementById('v_g2').value)/100,
pe=+document.getElementById('v_pe').value,sc=(+document.getElementById('v_liq').value)/100;
document.getElementById('v_r_v').textContent=r.toFixed(1)+'%';
document.getElementById('v_g2_v').textContent=g2.toFixed(1)+'%';
document.getElementById('v_pe_v').textContent=pe+'x';
document.getElementById('v_liq_v').textContent=Math.round(sc*100)+'%';
const fm=x=>x==null?'--':x.toFixed(1);
/* DCF */
const d=dcfJS(IN.ttm_fcf,DP.neutral.g1,5,g2,r);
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
/* 股市价值 */
const mv=IN.ttm_parent*pe;document.getElementById('mv_pe').textContent=pe;
document.getElementById('mv_v').textContent=fm(mv);
const md=IN.market_cap?(IN.market_cap/mv-1)*100:null;
document.getElementById('mv_dev').innerHTML=md==null?'--':(md<0?'<b class="green">低估 '+Math.abs(md).toFixed(0)+'%</b>':'<b class="red">高估 '+md.toFixed(0)+'%</b>');
/* EPS×PE */
document.getElementById('epp_v').textContent=IN.total_shares?((IN.ttm_parent/IN.total_shares)*pe).toFixed(2):'--';
drawRuler(mv,L.val,d?d.ev-(IN.int_debt||0)+(IN.monetary_funds||0):null);}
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
{cdn_note}{head}{sec1}{sec2}{sec3}{sec4}{foot}
</div>
<div id="modal"><div class="box"><h2 id="m-title"></h2><div id="chart"></div>
<table id="m-tbl"></table><p class="muted" id="m-attr"></p></div></div>
<script id="DATA" type="application/json">{data_json}</script>
{ec_tag}<script>{js}</script></body></html>"""
