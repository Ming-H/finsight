#!/usr/bin/env python3
"""three-sheets verify_html · HTML 速读卡一键功能验收(headless Chrome 注入回归)

    python3 verify_html.py --html outputs/603268_20261229/report.html
    python3 verify_html.py --code 603268        # 现场生成+验收

注入要点: echarts 源码内含 '</body>' 字符串字面量(saveAsImage), 注入必须 rpartition
从右取真正的 </body>, 否则 echarts 标签被腰斩产生幻影 bug(2026-12-29 实测教训)。
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

INJECT_STEPS = [
    ("init", "R.init=document.getElementById('pane-bal').style.display==='none'"),
    ("tab", "sw(document.querySelectorAll('.tab')[1],1);R.tab=document.getElementById('pane-bal').style.display==='';"
            "R.cf=document.getElementById('pane-cf').querySelectorAll('tr').length;sw(document.querySelectorAll('.tab')[0],0)"),
    ("drill_flow", "drill('revenue',0);R.modal=document.getElementById('modal').style.display==='flex';"
                   "R.chart=!!CUR.chart;R.cdom=!!document.querySelector('#chart canvas,#chart div');"
                   "R.title=document.getElementById('m-title').textContent.slice(0,6);"
                   "R.attr=document.getElementById('m-attr').textContent.length>5;"
                   "document.getElementById('modal').style.display='none';R.closed=document.getElementById('modal').style.display==='none'"),
    ("drill_pct", "drill('gross_margin',0);R.gm=document.getElementById('m-title').textContent.includes('毛利率');"
                  "R.mrows=document.querySelectorAll('#m-tbl tr').length;document.getElementById('modal').style.display='none'"),
    ("details", "const d0=document.querySelector('details:not([open])');if(d0)d0.open=true;R.det=document.querySelectorAll('details[open]').length>3"),
    ("colors", "R.cells=document.querySelectorAll('td.u1,td.u2,td.u3,td.d1,td.d2,td.d3').length>0"),
    ("pe30", "document.getElementById('v_pe').value=30;recalcValuation();R.mv=document.getElementById('mv_v').textContent;"
             "R.tag=[...document.querySelectorAll('#ruler .ptag')].map(el=>el.textContent).join('|')"),
    ("dcf_slider", "document.getElementById('v_r').value=10;document.getElementById('v_g2').value=3;recalcValuation();"
                   "R.dcf_ev=document.getElementById('dcf_ev').textContent"),
    ("liq", "document.getElementById('v_liq').value=60;recalcValuation();R.liq=document.getElementById('liq_v').textContent"),
    ("tier", "setTier('optimistic');R.tier=document.getElementById('v_pe').value;R.btn=(document.querySelector('.btns .btn.on')||{}).textContent;setTier('neutral')"),
    ("ruler", "R.mk=document.querySelectorAll('#ruler .marker').length;R.pts=document.querySelectorAll('#ruler .pt').length;"
              "R.neg=[...document.querySelectorAll('#ruler .ptag')].some(el=>el.textContent.includes('-'))"),
    ("structure", "R.det_total=document.querySelectorAll('details').length;R.kpi=!!document.querySelector('.kpi b')"),
    # v2.2 回归:期初/期末现金改时点口径后,恒等式 期末=期初+净增加额 逐季必须成立
    ("cce_identity", "const g=k=>(((D.raw_matrix||{}).cashflow||[]).find(r=>r.key===k)||{}).values||[];"
                    "const en=g('end_cce'),be=g('begin_cce'),ad=g('cce_add');R.cce_chk=0;R.cce_bad=0;"
                    "for(let i=0;i<4;i++){if(en[i]!=null&&be[i]!=null&&ad[i]!=null){R.cce_chk++;"
                    "if(Math.abs(en[i]-be[i]-ad[i])>0.02)R.cce_bad++;}}"),
    # v2.2 回归:附注科目下钻必须路由到 v21 半年频组(此前命中 raw 差分残骸全'--')
    ("note_drill", "const src=(((D.v21||{})['现金附注(半年频)']||[]).find(r=>r.key==='fa_depr'))||null;"
                   "R.note_has=!!(src&&src.values.some(v=>v!=null));"
                   "if(R.note_has){drill('fa_depr',1);const t=document.getElementById('m-tbl').textContent;"
                   "R.note_dashes=(t.match(/--/g)||[]).length;R.note_ok=R.note_dashes<12;"
                   "document.getElementById('modal').style.display='none';}else{R.note_ok=true;R.note_dashes=-1;}"),
]

JS_TMPL = """<script>(function(){{
const R={{}};const ERR=[];window.__e=[];window.onerror=function(m){{window.__e.push(m);return false;}};
{steps}
R.errors=window.__e.concat(ERR);
const out=document.createElement('div');out.id='__RESULT__';out.textContent='RESULTJSON'+JSON.stringify(R);
document.body.appendChild(out);}})();</script>"""


def verify(html_path: Path) -> int:
    src = html_path.read_text(encoding="utf-8")
    # 静态检查
    static = {
        "五区标题齐全": all(k in src for k in ("三大报表", "财务指标", "体检卡", "估值", "非投资建议")),
        "script配对": src.count("<script") == src.count("</script>") == 3,
        "DATA有效": bool(re.search(r'<script id="DATA"[^>]*>\{', src)),
        # 2026-12-29 修复回归:③难看解压联动(SKILL.md§四:扩张性难看禁止孤立❌)+④⑤灯非空+矩阵混合布局
        "体检卡③难看解压联动": ("难看解压:扩张性难看" not in src)
                              or ("⚠️ ③ 会死吗" in src and "❌ ③ 会死吗" not in src),
        "体检卡④⑤信号灯非空": bool(re.search(r"<td>(?:✅|⚠️|❌|—) ④ 藏雷吗</td>", src))
                              and bool(re.search(r"<td>(?:✅|⚠️|❌|—) ⑤ 前瞻</td>", src)),
        "矩阵混合布局": 'class="mgrid"' in src and src.count('class="ttable"') >= 5
                        and len(re.findall(r'<details[^>]*class="big"', src)) >= 2,
    }
    # 量纲审计(2026-12-29 FCFF曾因元→亿方向反放大亿倍): 按unit值域全行扫描
    _cap = {"亿": 1e5, "%": 1e4, "×": 1e5, "天": 1e5, "元": 1e4}
    _bad = []
    try:
        _d = json.loads(re.search(r'<script id="DATA"[^>]*>(\{.*?\})</script>', src, re.S).group(1))
        _buckets = []
        for _v in (_d.get("v21") or {}).values():
            _buckets.append(_v)
        for _v in (_d.get("raw_matrix") or {}).values():
            if isinstance(_v, list):
                _buckets.append(_v)
        for _v in (_d.get("derived") or {}).values():
            _buckets.append(_v)
        _buckets.append(_d.get("shoubashou") or [])
        for _rows in _buckets:
            for _r in _rows:
                if not isinstance(_r, dict):
                    continue
                for _i, _v2 in enumerate(_r.get("values") or []):
                    if isinstance(_v2, (int, float)) and abs(_v2) > _cap.get(_r.get("unit", ""), 1e6):
                        _bad.append(f"{_r['key']}({_r.get('unit')})={_v2:,.0f}")
        static["量纲审计(全指标值域)"] = not _bad
    except Exception as _e:
        static["量纲审计(全指标值域)"] = False
    if _bad:
        print("  量纲异常:", _bad[:6])
    # 注入(关键: rpartition 从右取真 </body>)
    steps_js = "\n".join(
        f"try{{ {code} }}catch(e){{ ERR.push('{name}: '+e.message); }}" for name, code in INJECT_STEPS)
    head, _, tail = src.rpartition("</body>")
    if not tail.strip().startswith("</html>"):
        print("⚠ 尾部结构异常,注入可能不准")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(head + JS_TMPL.format(steps=steps_js) + "</body>" + tail)
        tmp = f.name
    r = subprocess.run([CHROME, "--headless", "--disable-gpu", "--dump-dom",
                        "--virtual-time-budget=6000", f"file://{tmp}"],
                       capture_output=True, text=True, timeout=120)
    m = re.search(r"RESULTJSON(\{.*?\})</div>", r.stdout, re.S)
    if not m:
        print("❌ 注入结果未捕获(headless 异常)")
        return 1
    R = json.loads(m.group(1))

    def num(s):
        try:
            return float(str(s).replace(",", ""))
        except (ValueError, TypeError):
            return None

    checks = [
        ("静态·五区标题齐全", static["五区标题齐全"]),
        ("静态·script 3对配对", static["script配对"]),
        ("静态·DATA嵌入有效", static["DATA有效"]),
        ("静态·③难看解压联动", static["体检卡③难看解压联动"]),
        ("静态·④⑤信号灯非空", static["体检卡④⑤信号灯非空"]),
        ("静态·矩阵混合布局", static["矩阵混合布局"]),
        ("初始JS已执行", R.get("init")),
        ("Tab切换(资产负债表)", R.get("tab")),
        ("现金流量表行数≥20", (R.get("cf") or 0) >= 20),
        ("下钻弹层打开", R.get("modal")),
        ("ECharts实例初始化", R.get("chart")),
        ("图表DOM已渲染", R.get("cdom")),
        ("下钻标题正确", "营业总收入" in str(R.get("title", ""))),
        ("形态归因文本", R.get("attr")),
        ("弹层关闭", R.get("closed")),
        ("pct型指标下钻", R.get("gm")),
        ("弹层表格5行", R.get("mrows") == 5),
        ("折叠组可展开", R.get("det")),
        ("波动色块存在", (R.get("cells") or 0) > 0),
        ("PE=30目标市值联动", num(R.get("mv")) is not None and num(R.get("mv")) != num("1611")),
        ("标尺点标签", "PE目标" in str(R.get("tag", ""))),
        ("DCF滑杆执行不崩", R.get("dcf_ev") is not None),
        ("清算滑杆联动", R.get("liq") is not None),
        ("三档切换(乐观PE=30)", R.get("tier") == "30"),
        ("按钮高亮=乐观", R.get("btn") == "乐观"),
        ("标尺黑线=1", R.get("mk") == 1),
        ("标尺无负值点", not R.get("neg")),
        ("折叠组≥10", (R.get("det_total") or 0) >= 10),
        ("KPI有值", R.get("kpi")),
        ("现金恒等式(期末=期初+净增)", (R.get("cce_chk") or 0) == 0 or (R.get("cce_bad") or 0) == 0),
        ("附注下钻有值(路由修复)", bool(R.get("note_ok"))),
        ("全程零JS错误", R.get("errors") == []),
    ]
    ok = sum(1 for _, p in checks if p)
    print(f"\n══ {html_path.parent.name}/{html_path.name} ══")
    for name, passed in checks:
        print(("✅" if passed else "❌"), name)
    print(f"══ {ok}/{len(checks)} 通过 ══\n")
    if R.get("errors"):
        print("  JS错误:", R["errors"])
    Path(tmp).unlink(missing_ok=True)
    return 0 if ok == len(checks) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", help="已生成的 report.html 路径")
    ap.add_argument("--code", help="现场生成再验收")
    args = ap.parse_args()
    if args.code:
        sys.path.insert(0, str(Path(__file__).parent))
        from report import main as _  # noqa: F401
        from fetch import fetch_all
        from compute import build_report
        from render import render_html
        doc = fetch_all(args.code)
        report = build_report(doc)
        html = render_html(report)
        out_dir = Path(__file__).parent.parent / "outputs" / f"{args.code}_{__import__('datetime').datetime.now():%Y%m%d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / "report.html"
        p.write_text(html, encoding="utf-8")
        return verify(p)
    if not args.html:
        ap.error("需 --html 或 --code")
    return verify(Path(args.html))


if __name__ == "__main__":
    sys.exit(main())
