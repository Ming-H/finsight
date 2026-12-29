"""fetch.py 全科目映射与中文名完整性"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch import MAPPING, CN_NAMES


def test_coverage():
    assert len(MAPPING["balance"]["fields"]) >= 40
    assert len(MAPPING["income"]["fields"]) >= 25
    assert len(MAPPING["cashflow"]["fields"]) >= 18


def test_cn_names_complete():
    # 每个映射字段必须有中文名(HTML呈现用)
    for tbl in MAPPING.values():
        for std in tbl["fields"]:
            assert std in CN_NAMES, f"{std} 缺中文名"


def test_key_fields_present():
    # v2 关键新增字段
    for std in ("total_operate_cost", "operate_tax_add", "fairvalue_change",
                "nonbusiness_income", "diluted_eps"):
        assert std in MAPPING["income"]["fields"]
    for std in ("note_accounts_rece", "tax_payable", "surplus_reserve",
                "other_current_asset", "total_noncurrent_assets"):
        assert std in MAPPING["balance"]["fields"]
    for std in ("total_operate_inflow", "pay_staff_cash", "pay_all_tax",
                "cce_add", "begin_cce", "disposal_long_asset"):
        assert std in MAPPING["cashflow"]["fields"]
