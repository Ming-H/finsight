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


# ── v2.3.2 飞书归档(mock,零网络) ──

def test_upload_feishu_parse_and_token_passthrough(monkeypatch, tmp_path):
    import report as rp
    html = tmp_path / "report.html"
    html.write_text("<html></html>", encoding="utf-8")
    calls = {}

    def fake_run(args, cwd=None, capture_output=None, text=None, timeout=None):
        calls["args"] = args
        calls["cwd"] = cwd

        class R:
            returncode = 0
            stdout = ('Uploading: x\n{"ok": true, "data": {"url": "https://f.cn/file/TOK1", '
                      '"file_token": "TOK1"}}')
            stderr = ""
        return R()

    monkeypatch.setattr(rp.subprocess, "run", fake_run)
    url, tok = rp.upload_to_feishu(html, "测试.html")
    assert (url, tok) == ("https://f.cn/file/TOK1", "TOK1")
    assert calls["args"][:4] == ["lark-cli", "drive", "+upload", "--file"]
    assert calls["args"][4] == "report.html"          # 相对路径(lark-cli 硬规则)
    assert calls["cwd"] == str(tmp_path)               # cwd 切到文件所在目录
    # 覆盖模式:file_token 透传
    url2, tok2 = rp.upload_to_feishu(html, "测试.html", "TOK0")
    assert "--file-token" in calls["args"] and "TOK0" in calls["args"]
    assert (url2, tok2) == ("https://f.cn/file/TOK1", "TOK1")


def test_upload_feishu_failure_returns_none(monkeypatch, tmp_path):
    import report as rp
    html = tmp_path / "report.html"
    html.write_text("<html></html>", encoding="utf-8")

    class R:
        returncode = 1
        stdout = "some error"
        stderr = "boom"

    monkeypatch.setattr(rp.subprocess, "run", lambda *a, **k: R())
    assert rp.upload_to_feishu(html, "x.html") == (None, None)
    # ok:false 也必须判失败
    class R2(R):
        returncode = 0
        stdout = '{"ok": false, "error": {"message": "x"}}'

    monkeypatch.setattr(rp.subprocess, "run", lambda *a, **k: R2())
    assert rp.upload_to_feishu(html, "x.html") == (None, None)


def test_feishu_cache_roundtrip(monkeypatch, tmp_path):
    import report as rp
    monkeypatch.setattr(rp, "FEISHU_CACHE", tmp_path / ".feishu_uploads.json")
    rp._save_cache({"603268": {"file_token": "T1", "name": "n"}})
    assert rp._load_cache()["603268"]["file_token"] == "T1"
    assert rp.FEISHU_CACHE == tmp_path / ".feishu_uploads.json"  # monkeypatch 生效中


def test_upload_feishu_folder_token_passed(monkeypatch, tmp_path):
    import report as rp
    html = tmp_path / "report.html"
    html.write_text("<html></html>", encoding="utf-8")
    calls = {}

    def fake_run(args, cwd=None, capture_output=None, text=None, timeout=None):
        calls["args"] = args

        class R:
            returncode = 0
            stdout = '{"ok": true, "data": {"url": "https://f.cn/file/T2", "file_token": "T2"}}'
            stderr = ""
        return R()

    monkeypatch.setattr(rp.subprocess, "run", fake_run)
    url, tok = rp.upload_to_feishu(html, "x.html", folder_token="FLD1")
    assert (url, tok) == ("https://f.cn/file/T2", "T2")
    assert "--folder-token" in calls["args"] and "FLD1" in calls["args"]


def test_resolve_feishu_folder_search_and_cache(monkeypatch, tmp_path):
    import report as rp
    monkeypatch.setattr(rp, "FEISHU_CACHE", tmp_path / ".feishu_uploads.json")
    search_args = {}

    def fake_cli(args, cwd=None, timeout=120):
        search_args["args"] = args

        class D(dict):
            pass
        d = D(ok=True, data={"results": [{
            "title_highlighted": "<h>财报详读</h>",
            "result_meta": {"doc_types": "FOLDER", "token": "FLD_X"}}]})
        return d

    monkeypatch.setattr(rp, "_run_larkcli", fake_cli)
    cache = {}
    assert rp.resolve_feishu_folder(cache) == "FLD_X"
    assert search_args["args"][1:4] == ["drive", "+search", "--query"]
    assert cache["_folder"]["token"] == "FLD_X"              # 回填缓存
    assert rp.resolve_feishu_folder(cache) == "FLD_X"        # 二次走缓存(不再搜索)


def test_resolve_feishu_folder_not_found(monkeypatch):
    import report as rp
    monkeypatch.setattr(rp, "_run_larkcli", lambda *a, **k: {"ok": True, "data": {"results": []}})
    assert rp.resolve_feishu_folder({}) is None
