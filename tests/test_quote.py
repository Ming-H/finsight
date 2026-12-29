"""fetch.py push2 行情与代码后缀"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch import suffix, secid_of


def test_suffix():
    assert suffix("603268") == "603268.SH"
    assert suffix("300432") == "300432.SZ"
    assert suffix("830799") == "830799.BJ"


def test_secid_of():
    assert secid_of("603268") == "1.603268"
    assert secid_of("300432") == "0.300432"
    assert secid_of("830799") == "0.830799"
