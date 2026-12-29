#!/usr/bin/env python3
"""three-sheets read · 三张表速读卡(终端呈现层;计算已迁至 compute.py)

    python3 read.py --code 300432 [--output calc.json] [--quiet]
"""
import argparse
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from fetch import CN_NAMES as FIELD_CN, fetch_all  # noqa: E402
from compute import build_calc  # noqa: E402


def fmt(v, unit="亿", nd=2):
    """终端速读卡格式化(v2.3 恢复:计算层迁移 8a17def 时丢失定义,NameError 半年)"""
    if v is None:
        return "--"
    return f"{v:,.{nd}f}{unit}"

def card_markdown(c: dict) -> str:
    m = c["meta"]
    L = c["latest"]
    b0raw = (c["raw"]["balance"][0] or {}) if c["raw"]["balance"] else {}
    stock_name = b0raw.get("name") or m.get("code")
    lines = [f"# {stock_name}({m['code']}) 三张表速读卡", ""]
    lines.append(f"数据源:东财F10({m['fetched_at']}) | 最新报告期:**{L.get('period')} {L.get('report_type','')}**(披露 {L.get('notice_date','--')}) | 单位:亿元")
    lines.append("")

    s = c["score_sheet"]
    lines += ["## 一、成绩单(利润表·近4单季)", "",
              "| 单季 | 营收 | 同比 | 毛利率 | 归母 | 同比 | 扣非 | 同比 |",
              "|---|---|---|---|---|---|---|---|"]
    gm = {g["quarter"]: g["gm_pct"] for g in s["gm_4q"]}
    ded = {d["quarter"]: d for d in s["deduct_netprofit_4q"]}
    for r, p in zip(s["revenue_4q"], s["parent_netprofit_4q"]):
        q = r["quarter"]
        lines.append(f"| {q} | {fmt(r['value'])} | {fmt(r['yoy_pct'],'%',1)} | {fmt(gm.get(q),'%',1)} | "
                     f"{fmt(p['value'])} | {fmt(p['yoy_pct'],'%',1)} | {fmt(ded.get(q,{}).get('value'))} | {fmt(ded.get(q,{}).get('yoy_pct'),'%',1)} |")
    qo = s["parent_qoq"]
    lines += ["",
              f"最新单季归母环比:**{fmt(qo.get('qoq_pct'),'%',1)}** | 扣非占比:{fmt(s['deduct_ratio_pct'],'%',1)} | "
              f"研发费用率:{fmt(s['research_ratio_pct'],'%',1)} | TTM归母:{fmt(s['ttm_parent_netprofit'])} | "
              f"简化ROE(TTM/期末权益):{fmt(s['simple_roe_pct'],'%',1)}", ""]

    k = c["cash_check"]
    lines += ["## 二、验钞机(现金流量表)", "",
              "| 单季 | 经营净额 | 销售收现 | 资本开支 |", "|---|---|---|---|"]
    for o, sa, cx in zip(k["operate_cash_net_4q"], k["sales_cash_4q"], k["capex_4q"]):
        lines.append(f"| {o['quarter']} | {fmt(o['value'])} | {fmt(sa['value'])} | {fmt(cx['value'])} |")
    lines += ["",
              f"**净现比:{fmt(k['npc_ratio'],'',2)}** | **收现比:{fmt(k['cash_ratio'],'',2)}** | "
              f"资本开支/经营净额:{fmt(k['capex_vs_ocf'],'',2)} | 汇率影响:{fmt(k['fx_effect'])}", ""]

    h = c["health"]
    if h:
        lines += ["## 三、体检报告(资产负债表)", "",
                  f"- 货币资金 **{fmt((c['raw']['balance'][0] or {}).get('monetary_funds'))}** vs 短债(短借+一年内到期) **{fmt(h['short_debt'])}** → 现金覆盖 **{fmt(h['cash_short_debt_cover'],'×',2)}**",
                  f"- 有息负债 **{fmt(h['interest_bearing_debt'])}** | 有息负债率 **{fmt(h['int_debt_ratio_pct'],'%',1)}** | 资产负债率 {fmt(h['debt_asset_ratio_pct'],'%',1)}(拆开看:高负债率≠雷,看有息占比)",
                  f"- 流动比率 {fmt(h['current_ratio'],'',2)} | 速动比率 {fmt(h['quick_ratio'],'',2)}(口径:扣存货+合同资产+预付,与同花顺对齐)",
                  f"- 合同负债 **{fmt((c['raw']['balance'][0] or {}).get('contract_liab'))}** | 合同资产 {fmt((c['raw']['balance'][0] or {}).get('contract_asset'))} | 在建工程/固定资产 {fmt(h['cip_to_fixed_pct'],'%',1)}",
                  f"- 商誉:{fmt(h['goodwill'])}", ""]

    sd = c.get("stress_decompress") or {}
    if sd.get("triggered"):
        ev = " | ".join(f"{'✅' if v else '❌'}{k.split('(')[0]}" for k, v in sd["evidence"].items())
        lines += [f"- **难看解压:{sd['kind']}**({ev})",
                  f"  - 三证齐备=为未来难看(产能弹性,投资上往往是折扣价);≤1证=为生存难看", ""]
    ph = c.get("phase") or {}
    if ph:
        lines += [f"- **分型:{ph['phase']}** | 资本开支/经营净额 {fmt(ph['capex_vs_ocf'],'×',2)} | "
                  f"增量资金去向:产能 {fmt(ph['increment_to_capacity'])} vs 应收 {fmt(ph['increment_to_receivable'])}",
                  f"  - 投入期价值=未来产能释放(验收点:转固后毛利率+订单);收获期价值=当期兑现(验证点:增速持续性)", ""]
    a = c.get("advanced") or {}
    if a:
        ccc_v = a.get("ccc_days")
        ccc_tag = "→ 负值=下游给你垫资运营(产业链统治力)" if (ccc_v is not None and ccc_v < 0) else ""
        lines += [f"- **进阶**:扣非ROE(简化) {fmt(a.get('deduct_roe_simple_pct'),'%',1)} | ROIC {fmt(a.get('roic_pct'),'%',1)} | "
                  f"**CCC {fmt(ccc_v,'天',1)}**(简化口径,看正负方向) {ccc_tag}",
                  f"  自由现金流 {fmt(a.get('fcf_yi'))} | 已获利息倍数 {fmt(a.get('interest_cover'),'×',2)}"
                  f"(FCF 投入期为负=常态,看收敛;利息倍数>3 安全)", ""]

    # ── 六、增长潜力引擎(将来时, v1.3) ──
    eng = c.get("engines") or {}
    if eng:
        def lit(k): return "✅" if eng.get(k, {}).get("lit") else "—"
        eo, ec, ep, ea, el = eng.get("order", {}), eng.get("capacity", {}), eng.get("profit", {}), eng.get("ammo", {}), eng.get("clean", {})
        lb = " ⚠低基数(去年同期营收<10亿/归母<1亿,加速度不可比)" if ep.get("low_base") else ""
        lines += ["## 六、增长潜力引擎(将来时:财报里的未来信号)", "",
            f"① 订单引擎{lit('order')}: 合同负债4季 {'→'.join(f'{v:g}' for v in eo.get('cl_seq', [])) or '--'}亿"
            f"(环比 {'→'.join(f'{d:+g}' for d in eo.get('cl_deltas', [])) or '--'}) — 未来1-3年收入能见度",
            f"② 产能引擎{lit('capacity')}: 产能弹性 **{fmt(ec.get('capacity_multiple'), '×', 2)}**((固定+在建)/固定=隐含产能倍数) — 未来2年收入天花板",
            f"③ 盈利引擎{lit('profit')}: 毛利率3季连升 {'是' if ep.get('gm_up') else '否'} | 营收加速度 **{fmt(ep.get('accel_ppt'), 'pct', 1)}**{lb} — 未来2-4季盈利斜率",
            f"④ 弹药引擎{lit('ammo')}: 资本开支/经营净额 {fmt(ea.get('capex_vs_ocf'), '×', 2)} | 现金可烧 {fmt(ea.get('cash_years'), '年', 1)}"
            f" | 近2年定增 {'有' if ea.get('placement_recent') else '无'} — 扩张续航",
            f"⑤ 排雷引擎{lit('clean')}: 净现比 {fmt(el.get('npc'), '', 2)} | 应收增量 {fmt(el.get('to_receivable'))} — 前四引擎的折扣系数(一票否决)",
            f"**→ 引擎点亮 {eng.get('lit_count', 0)}/5**" + ("(全亮=增长潜力证据齐备)" if eng.get("lit_count") == 5 else "(3-4=证据中等)" if eng.get("lit_count", 0) >= 3 else "(<3=证据不足)") + " | 第四问:未来会更大吗——Claude 按验收点判读(投入期看转固后毛利率+接单,收获期看增速持续性)",
            ""]

    t = c["techniques"]
    if t["placement_events"]:
        lines += ["## 四·A 定增/股权融资探测", ""]
        for e in t["placement_events"]:
            lines.append(f"- {e['period']}:募资约 **{fmt(e['raise_yi'])}**,新增 {e['new_shares_yi']:.4f} 亿股,"
                         f"发行价≈**{e['issue_price']} 元/股**,溢价(对每股净资产)**{e['premium_to_nav']}×**")
        lines.append("")
    inc_a = t["incremental"]
    if inc_a.get("delta_assets") is not None:
        lines += ["## 四·B 增量资产负债表拆解(最新期 vs %s)" % inc_a["from_period"], "",
                  f"资产 **{inc_a['delta_assets']:+,.1f}** = 负债 **{inc_a['delta_liabilities']:+,.1f}** + 权益 **{inc_a['delta_equity']:+,.1f}**",
                  "",
                  "- 资产端增量Top:" + " | ".join(f"{FIELD_CN.get(k, k)} {v:+,.1f}" for k, v in inc_a["asset_side_top"].items()),
                  "- 负债端增量Top:" + " | ".join(f"{FIELD_CN.get(k, k)} {v:+,.1f}" for k, v in inc_a["liab_side_top"].items()),
                  f"- 负债增量中有息占比:**{fmt(inc_a['liab_increment_int_debt_pct'],'%',1)}**(低=主要靠产业链无息占款,扩张质量高)",
                  f"- 权益增量:利润与储备 {inc_a['equity_side']['利润与储备']:+,.1f} | 资本公积 {inc_a['equity_side']['资本公积']:+,.1f} | 股本 {inc_a['equity_side']['股本']:+,.2f}",
                  ""]

    lines += ["## 五、五步动线数据(Claude 按 SKILL.md 尺度判读 ✅⚠️❌)", "",
              f"① 赚钱:最新单季归母 {fmt(qo.get('value'))},环比 {fmt(qo.get('qoq_pct'),'%',1)}(4季形态由上表判:连续同向/拐点/锯齿)",
              f"② 真钱:净现比 {fmt(k['npc_ratio'],'',2)},收现比 {fmt(k['cash_ratio'],'',2)}",
              f"③ 会死吗:现金覆盖短债 {fmt(h.get('cash_short_debt_cover'),'×',2) if h else '--'}(月均经营净额 {fmt((k['operate_cash_net_4q'][0]['value'] or 0)/3 if k['operate_cash_net_4q'] else None)})",
              f"④ 藏雷:应收 {fmt(b0raw.get('accounts_rece'))} | 存货 {fmt(b0raw.get('inventory'))}(增速对比营收增速,由Claude判)",
              f"⑤ 前瞻:合同负债 {fmt(b0raw.get('contract_liab'))} | 在建工程/固定资产 {fmt(h.get('cip_to_fixed_pct'),'%',1) if h else '--'}",
              "", "> 非投资建议 | three-sheets v1 · 数据:东方财富 Choice F10", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True)
    ap.add_argument("--output", help="完整计算 JSON 落盘路径")
    ap.add_argument("--quiet", action="store_true", help="不打印速读卡")
    args = ap.parse_args()

    doc = fetch_all(args.code)
    if not any(doc.get(k) for k in ("balance", "income", "cashflow")):
        print(json.dumps({"ok": False, "errors": doc["meta"]["errors"]}, ensure_ascii=False), file=sys.stderr)
        return 1

    calc = build_calc(doc)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(calc, f, ensure_ascii=False, indent=2)
        print(f"✓ 计算结果 -> {args.output}", file=sys.stderr)
    if not args.quiet:
        print(card_markdown(calc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
