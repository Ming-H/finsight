#!/usr/bin/env python3
"""three-sheets report · 一键 HTML 交互速读卡(产出到飞书)

    python3 report.py --code 603268             # 取数→计算→渲染→上传飞书→打印链接→删本地html
    python3 report.py --code 603268 --no-open   # 不打开浏览器
    python3 report.py --code 603268 --no-upload # 不上传,保留本地html(v2.3.2 前的旧行为)

v2.3.2 产物归档改飞书(用户定规):HTML 上传飞书云空间根目录,上传成功即删本地;
同标的重复产出走 file_token 原地覆盖(outputs/.feishu_uploads.json 缓存)→ 链接稳定可分享。
上传失败自动降级保留本地并 open 本地文件。飞书不支持 html 在线预览(1060006),
下载后浏览器离线可开(ECharts 内嵌零依赖)。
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
FEISHU_CACHE = OUTROOT / ".feishu_uploads.json"   # {code: {...}, "_folder": {token, name}}
FEISHU_FOLDER_NAME = "财报详读"                    # v2.3.3 用户定规:速读卡统一归档此文件夹


def _load_cache() -> dict:
    if FEISHU_CACHE.exists():
        try:
            return json.loads(FEISHU_CACHE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    try:
        OUTROOT.mkdir(parents=True, exist_ok=True)
        FEISHU_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # 缓存失败不影响主流程(下次新建文件而已)
        print(f"⚠ 飞书缓存写入失败({e}),下次上传将新建文件", file=sys.stderr)


def _run_larkcli(args: list, cwd: str = None, timeout: int = 120):
    """跑 lark-cli 返回解析后的 JSON dict;失败返回 None。"""
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        print("⚠ 未安装 lark-cli", file=sys.stderr)
        return None
    except subprocess.TimeoutExpired:
        print(f"⚠ lark-cli 超时({timeout}s)", file=sys.stderr)
        return None
    i = r.stdout.find("{")
    if i < 0:
        print(f"⚠ lark-cli 异常(rc={r.returncode}):{(r.stdout or '')[:200]}{(r.stderr or '')[:200]}", file=sys.stderr)
        return None
    try:
        return json.loads(r.stdout[i:])
    except json.JSONDecodeError:
        print(f"⚠ lark-cli 输出解析失败:{r.stdout[:200]}", file=sys.stderr)
        return None


def resolve_feishu_folder(cache: dict):
    """定位「财报详读」文件夹 token:缓存优先,否则按标题精确搜索一次并回填缓存。"""
    tok = (cache.get("_folder") or {}).get("token")
    if tok:
        return tok
    d = _run_larkcli(["lark-cli", "drive", "+search", "--query", FEISHU_FOLDER_NAME,
                      "--doc-types", "folder", "--only-title"])
    if not (d or {}).get("ok"):
        return None
    for it in ((d.get("data") or {}).get("results") or []):
        meta = it.get("result_meta") or {}
        if meta.get("doc_types") == "FOLDER" and FEISHU_FOLDER_NAME in (it.get("title_highlighted") or ""):
            cache["_folder"] = {"token": meta.get("token"), "name": FEISHU_FOLDER_NAME}
            _save_cache(cache)
            return meta.get("token")
    return None


def upload_to_feishu(html: Path, name: str, file_token: str = None, folder_token: str = None):
    """lark-cli drive +upload 上传到「财报详读」文件夹;返回 (url, file_token),失败 (None, None)。
    lark-cli 路径参数只接受 cwd 相对路径 → subprocess cwd 切到 html 所在目录传文件名。"""
    args = ["lark-cli", "drive", "+upload", "--file", html.name, "--name", name]
    if folder_token:
        args += ["--folder-token", folder_token]
    if file_token:
        args += ["--file-token", file_token]
    d = _run_larkcli(args, cwd=str(html.parent), timeout=180)
    if d and d.get("ok"):
        data = d.get("data") or {}
        if data.get("url") and data.get("file_token"):
            return data["url"], data["file_token"]
    print(f"⚠ 上传失败:{json.dumps(d, ensure_ascii=False)[:300] if d else '无输出'}", file=sys.stderr)
    return None, None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, help="6 位股票代码")
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--no-upload", action="store_true", help="不上传飞书,保留本地 html")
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

    def _open_local():
        if not args.no_open:
            try:
                subprocess.run(["open", str(out)], check=False)
            except FileNotFoundError:
                pass  # 非 macOS

    # ── 飞书归档(v2.3.3:统一进「财报详读」文件夹) ──
    if not args.no_upload:
        fname = f"{report['meta']['name']}({args.code})三张表速读卡 {datetime.now():%Y-%m-%d}.html"
        cache = _load_cache()
        folder_tok = resolve_feishu_folder(cache)
        url = token = prev_token = None
        if not folder_tok:
            print(f"⚠ 未找到飞书文件夹「{FEISHU_FOLDER_NAME}」,保留本地 {out}", file=sys.stderr)
        else:
            prev_token = (cache.get(args.code) or {}).get("file_token")
            url, token = upload_to_feishu(out, fname, prev_token, folder_tok)
        if url:
            cache[args.code] = {"file_token": token, "name": fname, "url": url,
                                "uploaded_at": datetime.now().isoformat(timespec="seconds")}
            _save_cache(cache)
            try:
                out.unlink()  # 上传成功删本地 html(json 留档)
            except OSError as e:
                print(f"⚠ 本地删除失败({e})", file=sys.stderr)
            print(f"✓ {fname} -> 飞书 {url}({'原地覆盖' if prev_token == token else '新建'};本地html已删,报告json留档)",
                  file=sys.stderr)
            if not args.no_open:
                try:
                    subprocess.run(["open", url], check=False)
                except FileNotFoundError:
                    pass
            return 0
        print(f"⚠ 上传未成功,本地保留 {out}", file=sys.stderr)

    print(f"✓ {report['meta']['name']}({args.code}) {report['meta']['latest_period']} "
          f"-> {out} ({len(html) // 1024}KB)", file=sys.stderr)
    _open_local()
    return 0


if __name__ == "__main__":
    sys.exit(main())
