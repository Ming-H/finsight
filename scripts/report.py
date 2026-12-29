#!/usr/bin/env python3
"""three-sheets report · 一键 HTML 交互速读卡

    python3 report.py --code 603268            # 取数→计算→渲染→自动打开浏览器
    python3 report.py --code 603268 --no-open  # 不打开
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fetch import fetch_all          # noqa: E402
from compute import build_report     # noqa: E402
from render import render_html       # noqa: E402

OUTROOT = Path(__file__).parent.parent / "outputs"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, help="6 位股票代码")
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = ap.parse_args()

    doc = fetch_all(args.code)
    if not any(doc.get(k) for k in ("balance", "income", "cashflow")):
        print(json.dumps({"ok": False, "errors": doc["meta"]["errors"]}, ensure_ascii=False), file=sys.stderr)
        return 1

    report = build_report(doc)
    html = render_html(report)

    out_dir = OUTROOT / f"{args.code}_{datetime.now():%Y%m%d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "report.html"
    out.write_text(html, encoding="utf-8")
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"✓ {report['meta']['name']}({args.code}) {report['meta']['latest_period']} "
          f"-> {out} ({len(html) // 1024}KB)", file=sys.stderr)
    if not args.no_open:
        try:
            subprocess.run(["open", str(out)], check=False)
        except FileNotFoundError:
            pass  # 非 macOS
    return 0


if __name__ == "__main__":
    sys.exit(main())
