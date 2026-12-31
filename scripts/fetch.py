#!/usr/bin/env python3
"""finsight fetch · 东财 F10 三接口取数(免费/无鉴权/无额度)

一次拉近 12 个报告期(v2.3:8→12,近4季的单季同比基数全覆盖,最老一季不再'--'),输出统一 JSON(单位:亿元)。
字段映射契约见 ../references/field-checklist.md(字段名 2026-12-03 多标的实测核对)。

    python3 fetch.py --code 300432 [--output out.json]
"""
import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime

BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

# 统一 schema:标准名 -> F10 字段名。v2 全科目(字段名 2026-12-29 恒力重工实测非空核对;
# 拿不准/恒为空的字段不进——宁缺勿错)。
MAPPING = {
    "balance": {
        "reportName": "RPT_F10_FINANCE_GBALANCE",
        "fields": {
            # --- 核心体检字段 ---
            "monetary_funds": "MONETARYFUNDS",
            "short_loan": "SHORT_LOAN",
            "noncurrent_liab_1y": "NONCURRENT_LIAB_1YEAR",
            "long_loan": "LONG_LOAN",
            "accounts_rece": "ACCOUNTS_RECE",
            "inventory": "INVENTORY",
            "contract_liab": "CONTRACT_LIAB",
            # --- 扩展字段(增量拆表/行业定制/雷探测) ---
            "contract_asset": "CONTRACT_ASSET",
            "cip": "CIP",                              # 在建工程
            "fixed_asset": "FIXED_ASSET",
            "intangible_asset": "INTANGIBLE_ASSET",
            "goodwill": "GOODWILL",                    # 可能为 None
            "prepayment": "PREPAYMENT",
            "note_payable": "NOTE_PAYABLE",            # 应付票据(刚性兑付)
            "accounts_payable": "ACCOUNTS_PAYABLE",
            "notes_accounts_payable": "NOTE_ACCOUNTS_PAYABLE",
            "other_payable": "TOTAL_OTHER_PAYABLE",
            "lease_liab": "LEASE_LIAB",
            "useright_asset": "USERIGHT_ASSET",
            "trade_finasset": "TRADE_FINASSET_NOTFVTPL",
            "defer_income": "DEFER_INCOME",
            "unassign_profit": "UNASSIGN_RPOFIT",
            "capital_reserve": "CAPITAL_RESERVE",
            "share_capital": "SHARE_CAPITAL",
            "total_current_assets": "TOTAL_CURRENT_ASSETS",
            "total_current_liab": "TOTAL_CURRENT_LIAB",
            "total_noncurrent_liab": "TOTAL_NONCURRENT_LIAB",
            "total_assets": "TOTAL_ASSETS",
            "total_liabilities": "TOTAL_LIABILITIES",
            "total_equity": "TOTAL_EQUITY",
            "parent_equity": "TOTAL_PARENT_EQUITY",
            # --- v2 全科目补充(2026-12-29 实测) ---
            "note_accounts_rece": "NOTE_ACCOUNTS_RECE",        # 应收票据及账款
            "other_rece": "TOTAL_OTHER_RECE",                  # 其他应收款
            "other_current_asset": "OTHER_CURRENT_ASSET",      # 其他流动资产
            "other_noncurrent_asset": "OTHER_NONCURRENT_ASSET",
            "total_noncurrent_assets": "TOTAL_NONCURRENT_ASSETS",
            "other_current_liab": "OTHER_CURRENT_LIAB",
            "long_payable": "LONG_PAYABLE",                    # 长期应付款
            "predict_liab": "PREDICT_LIAB",                    # 预计负债
            "tax_payable": "TAX_PAYABLE",                      # 应交税费
            "staff_salary_payable": "STAFF_SALARY_PAYABLE",
            "surplus_reserve": "SURPLUS_RESERVE",              # 盈余公积
            "special_reserve": "SPECIAL_RESERVE",              # 专项储备
            # --- v2.1 全科目补充 ---
            "note_rece": "NOTE_RECE",                              # 应收票据(单列)
            "finance_rece": "FINANCE_RECE",                        # 应收款项融资
            "interest_rece": "INTEREST_RECE",                      # 应收利息
            "dividend_rece": "DIVIDEND_RECE",                      # 应收股利
            "noncurrent_asset_1y": "NONCURRENT_ASSET_1YEAR",       # 一年内到期的非流动资产
            "long_equity_invest": "LONG_EQUITY_INVEST",            # 长期股权投资
            "other_equity_invest": "OTHER_EQUITY_INVEST",          # 其他权益工具投资
            "defer_tax_asset": "DEFER_TAX_ASSET",                  # 递延所得税资产
            "defer_tax_liab": "DEFER_TAX_LIAB",                    # 递延所得税负债
            "long_prepaid": "LONG_PREPAID_EXPENSE",                # 长期待摊费用
            "minority_equity": "MINORITY_EQUITY",                  # 少数股东权益
            "other_equity_tool": "OTHER_EQUITY_TOOL",              # 其他权益工具
            "trade_finliab": "TRADE_FINLIAB",                      # 交易性金融负债
            "other_noncurrent_liab": "OTHER_NONCURRENT_LIAB",      # 其他非流动负债
        },
    },
    "income": {
        "reportName": "RPT_F10_FINANCE_GINCOME",
        "fields": {
            # --- 核心成绩单字段 ---
            "revenue": "TOTAL_OPERATE_INCOME",
            "operate_cost": "OPERATE_COST",
            "parent_netprofit": "PARENT_NETPROFIT",
            "deduct_netprofit": "DEDUCT_PARENT_NETPROFIT",
            "netprofit": "NETPROFIT",
            # --- 扩展字段 ---
            "operate_profit": "OPERATE_PROFIT",
            "total_profit": "TOTAL_PROFIT",
            "income_tax": "INCOME_TAX",
            "research_expense": "RESEARCH_EXPENSE",
            "sale_expense": "SALE_EXPENSE",
            "manage_expense": "MANAGE_EXPENSE",
            "finance_expense": "FINANCE_EXPENSE",
            "invest_income": "INVEST_INCOME",
            "other_income": "OTHER_INCOME",            # 政府补助常在此
            "basic_eps": "BASIC_EPS",
            # --- v2 全科目补充 ---
            "total_operate_cost": "TOTAL_OPERATE_COST",        # 营业总成本
            "operate_tax_add": "OPERATE_TAX_ADD",              # 税金及附加
            "interest_expense": "FE_INTEREST_EXPENSE",         # 利息费用(财务费用明细)
            "interest_income": "FE_INTEREST_INCOME",           # 利息收入
            "fairvalue_change": "FAIRVALUE_CHANGE_INCOME",     # 公允价值变动
            "asset_disposal_income": "ASSET_DISPOSAL_INCOME",  # 资产处置收益
            "credit_impairment": "CREDIT_IMPAIRMENT_INCOME",   # 信用减值损失
            "nonbusiness_income": "NONBUSINESS_INCOME",        # 营业外收入
            "nonbusiness_expense": "NONBUSINESS_EXPENSE",      # 营业外支出
            "diluted_eps": "DILUTED_EPS",
            # --- v2.1 全科目补充(2026-12-29 全字段实测) ---
            "asset_impairment_loss": "ASSET_IMPAIRMENT_LOSS",      # 资产减值损失
            "minority_interest": "MINORITY_INTEREST",              # 少数股东损益
            "continued_netprofit": "CONTINUED_NETPROFIT",          # 持续经营净利润
            "discontinued_netprofit": "DISCONTINUED_NETPROFIT",    # 终止经营净利润
            "total_compre_income": "TOTAL_COMPRE_INCOME",          # 综合收益总额
            "parent_tci": "PARENT_TCI",                            # 归母综合收益
            "other_compre_income": "OTHER_COMPRE_INCOME",          # 其他综合收益
        },
    },
    "cashflow": {
        "reportName": "RPT_F10_FINANCE_GCASHFLOW",
        "fields": {
            # --- 核心验钞机字段 ---
            "sales_cash": "SALES_SERVICES",            # 不是 SALE_GOODS_SERVICES(恒空)
            "operate_cash_net": "NETCASH_OPERATE",
            "capex_cash": "CONSTRUCT_LONG_ASSET",
            # --- 扩展字段 ---
            "invest_cash_net": "NETCASH_INVEST",
            "finance_cash_net": "NETCASH_FINANCE",
            "buy_services_cash": "BUY_SERVICES",
            "tax_refund_cash": "RECEIVE_TAX_REFUND",
            "receive_loan": "RECEIVE_LOAN_CASH",
            "pay_debt": "PAY_DEBT_CASH",
            "accept_invest": "ACCEPT_INVEST_CASH",
            "dividend_interest_paid": "ASSIGN_DIVIDEND_PORFIT",
            "fx_effect": "RATE_CHANGE_EFFECT",
            "end_cce": "END_CCE",
            # --- v2 全科目补充 ---
            "total_operate_inflow": "TOTAL_OPERATE_INFLOW",    # 经营流入合计
            "total_operate_outflow": "TOTAL_OPERATE_OUTFLOW",
            "receive_other_operate": "RECEIVE_OTHER_OPERATE",
            "pay_staff_cash": "PAY_STAFF_CASH",                # 支付职工现金
            "pay_all_tax": "PAY_ALL_TAX",                      # 支付各项税费
            "pay_other_operate": "PAY_OTHER_OPERATE",
            "withdraw_invest": "WITHDRAW_INVEST",              # 收回投资现金
            "disposal_long_asset": "DISPOSAL_LONG_ASSET",      # 处置长期资产(资产变卖探测)
            "invest_pay_cash": "INVEST_PAY_CASH",
            "receive_other_finance": "RECEIVE_OTHER_FINANCE",
            "pay_other_finance": "PAY_OTHER_FINANCE",
            "cce_add": "CCE_ADD",                              # 现金净增加额
            "begin_cce": "BEGIN_CCE",                          # 期初现金
            # --- v2.1 全科目补充 + 附注(间接法) ---
            "receive_other_invest": "RECEIVE_OTHER_INVEST",        # 收到其他与投资活动有关现金
            "pay_other_invest": "PAY_OTHER_INVEST",                # 支付其他与投资活动有关现金
            "disposal_sub": "DISPOSAL_SUBSIDIARY_OTHER",          # 处置子公司收到的现金净额
            "obtain_sub": "OBTAIN_SUBSIDIARY_OTHER",              # 取得子公司支付的现金净额
            # 附注: 折旧摊销与营运资本变动(EBITDA与间接法调节原料)
            "fa_depr": "FA_IR_DEPR",                              # 固定资产折旧(附注)
            "ir_depr": "IR_DEPR",                                 # 投资性房地产折旧(附注)
            "oilgas_depr": "OILGAS_BIOLOGY_DEPR",                 # 油气折耗/生物资产折旧(附注)
            "ia_amortize": "IA_AMORTIZE",                         # 无形资产摊销(附注)
            "lpe_amortize": "LPE_AMORTIZE",                       # 长期待摊费用摊销(附注)
            "useright_amortize": "USERIGHT_ASSET_AMORTIZE",       # 使用权资产折旧(附注)
            "defer_income_amortize": "DEFER_INCOME_AMORTIZE",     # 递延收益摊销(附注)
            "asset_impairment_res": "ASSET_IMPAIRMENT",           # 资产减值准备(附注)
            "inventory_reduce": "INVENTORY_REDUCE",               # 存货的减少(附注)
            "operate_rece_reduce": "OPERATE_RECE_REDUCE",         # 经营性应收项目的减少(附注)
            "operate_payable_add": "OPERATE_PAYABLE_ADD",         # 经营性应付项目的增加(附注)
        },
    },
}

# 字段 -> 中文名(v2 HTML 呈现用;与 MAPPING 保持同步,tests/test_fetch_mapping.py 校验齐全)
CN_NAMES = {
    # 利润表
    "revenue": "营业总收入", "operate_cost": "营业成本", "parent_netprofit": "归母净利润",
    "deduct_netprofit": "扣非归母净利润", "netprofit": "净利润", "operate_profit": "营业利润",
    "total_profit": "利润总额", "income_tax": "所得税费用", "research_expense": "研发费用",
    "sale_expense": "销售费用", "manage_expense": "管理费用", "finance_expense": "财务费用",
    "invest_income": "投资收益", "other_income": "其他收益", "basic_eps": "基本EPS(元)",
    "total_operate_cost": "营业总成本", "operate_tax_add": "税金及附加",
    "interest_expense": "利息费用", "interest_income": "利息收入",
    "fairvalue_change": "公允价值变动", "asset_disposal_income": "资产处置收益",
    "credit_impairment": "信用减值损失", "nonbusiness_income": "营业外收入",
    "nonbusiness_expense": "营业外支出", "diluted_eps": "稀释EPS(元)",
    # 资产负债表
    "monetary_funds": "货币资金", "short_loan": "短期借款", "noncurrent_liab_1y": "一年内到期非流动负债",
    "long_loan": "长期借款", "accounts_rece": "应收账款", "inventory": "存货",
    "contract_liab": "合同负债", "contract_asset": "合同资产", "cip": "在建工程",
    "fixed_asset": "固定资产", "intangible_asset": "无形资产", "goodwill": "商誉",
    "prepayment": "预付款项", "note_payable": "应付票据", "accounts_payable": "应付账款",
    "notes_accounts_payable": "应付票据及账款", "other_payable": "其他应付款",
    "lease_liab": "租赁负债", "useright_asset": "使用权资产", "trade_finasset": "交易性金融资产",
    "defer_income": "递延收益", "unassign_profit": "未分配利润", "capital_reserve": "资本公积",
    "share_capital": "股本", "total_current_assets": "流动资产合计", "total_current_liab": "流动负债合计",
    "total_noncurrent_liab": "非流动负债合计", "total_assets": "资产总计",
    "total_liabilities": "负债合计", "total_equity": "所有者权益合计", "parent_equity": "归母股东权益",
    "note_accounts_rece": "应收票据及账款", "other_rece": "其他应收款",
    "other_current_asset": "其他流动资产", "other_noncurrent_asset": "其他非流动资产",
    "total_noncurrent_assets": "非流动资产合计", "other_current_liab": "其他流动负债",
    "long_payable": "长期应付款", "predict_liab": "预计负债", "tax_payable": "应交税费",
    "staff_salary_payable": "应付职工薪酬", "surplus_reserve": "盈余公积", "special_reserve": "专项储备",
    # 现金流量表
    "sales_cash": "销售商品提供劳务收到的现金", "operate_cash_net": "经营活动现金流净额",
    "capex_cash": "购建固定资产等资本开支", "invest_cash_net": "投资活动现金流净额",
    "finance_cash_net": "筹资活动现金流净额", "buy_services_cash": "购买商品接受劳务支付的现金",
    "tax_refund_cash": "收到的税费返还", "receive_loan": "取得借款收到的现金",
    "pay_debt": "偿还债务支付的现金", "accept_invest": "吸收投资收到的现金",
    "dividend_interest_paid": "分配股利利润或偿付利息", "fx_effect": "汇率变动对现金的影响",
    "end_cce": "期末现金及等价物", "total_operate_inflow": "经营活动现金流入小计",
    "total_operate_outflow": "经营活动现金流出小计", "receive_other_operate": "收到其他与经营活动有关现金",
    "pay_staff_cash": "支付给职工以及为职工支付的现金", "pay_all_tax": "支付的各项税费",
    "pay_other_operate": "支付其他与经营活动有关现金", "withdraw_invest": "收回投资收到的现金",
    "disposal_long_asset": "处置固定资产无形资产长期资产收到的现金", "invest_pay_cash": "投资支付的现金",
    "receive_other_finance": "收到其他与筹资活动有关现金", "pay_other_finance": "支付其他与筹资活动有关现金",
    "cce_add": "现金及等价物净增加额", "begin_cce": "期初现金及等价物",
    # v2.1 补充
    "asset_impairment_loss": "资产减值损失", "minority_interest": "少数股东损益",
    "continued_netprofit": "持续经营净利润", "discontinued_netprofit": "终止经营净利润",
    "total_compre_income": "综合收益总额", "parent_tci": "归母综合收益总额", "other_compre_income": "其他综合收益",
    "note_rece": "应收票据", "finance_rece": "应收款项融资", "interest_rece": "应收利息",
    "dividend_rece": "应收股利", "noncurrent_asset_1y": "一年内到期的非流动资产",
    "long_equity_invest": "长期股权投资", "other_equity_invest": "其他权益工具投资",
    "defer_tax_asset": "递延所得税资产", "defer_tax_liab": "递延所得税负债", "long_prepaid": "长期待摊费用",
    "minority_equity": "少数股东权益", "other_equity_tool": "其他权益工具",
    "trade_finliab": "交易性金融负债", "other_noncurrent_liab": "其他非流动负债",
    "receive_other_invest": "收到其他与投资活动有关现金", "pay_other_invest": "支付其他与投资活动有关现金",
    "disposal_sub": "处置子公司收到的现金净额", "obtain_sub": "取得子公司支付的现金净额",
    "fa_depr": "固定资产折旧(附注)", "ir_depr": "投资性房地产折旧(附注)", "oilgas_depr": "油气折耗/生物资产折旧(附注)",
    "ia_amortize": "无形资产摊销(附注)", "lpe_amortize": "长期待摊摊销(附注)", "useright_amortize": "使用权资产折旧(附注)",
    "defer_income_amortize": "递延收益摊销(附注)", "asset_impairment_res": "资产减值准备(附注)",
    "inventory_reduce": "存货的减少(附注)", "operate_rece_reduce": "经营性应收项目的减少(附注)",
    "operate_payable_add": "经营性应付项目的增加(附注)",
}


def suffix(code: str) -> str:
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    if code.startswith(("0", "2", "3")):
        return f"{code}.SZ"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return code


def secid_of(code: str) -> str:
    """push2 secid: 1=沪 0=深/北。"""
    return f"1.{code}" if code.startswith(("6", "9")) else f"0.{code}"


def fetch_mainindicators(code: str) -> list:
    """东财 F10 主要指标(RPT_F10_FINANCE_MAINFINADATA, 免费一次调用白得官方口径指标):
    加权ROE/加权扣非ROE/ROIC/ROA/周转率与天数全家/清算价值比率/FCFF/FCFE/利息保障倍数/
    单季环比/每股家族。报告期累计口径(与矩阵单季口径区分, 渲染层标注)。失败返回 []。"""
    secucode = suffix(code.strip())
    q = urllib.parse.urlencode({
        "source": "HSF10", "client": "PC", "reportName": "RPT_F10_FINANCE_MAINFINADATA",
        "columns": "ALL", "filter": f'(SECUCODE="{secucode}")',
        "pageNumber": 1, "pageSize": 12, "sortColumns": "REPORT_DATE", "sortTypes": -1,
    }, quote_via=urllib.parse.quote)
    try:
        req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            rows = ((json.loads(resp.read().decode("utf-8")) or {}).get("result") or {}).get("data") or []
        return [dict(r, period=(r.get("REPORT_DATE") or "")[:10]) for r in rows]
    except Exception:
        return []


def fetch_orginfo(code: str) -> dict:
    """东财 F10 公司概况(RPT_F10_BASIC_ORGINFO): 员工人数(EMP_NUM,最新披露口径=年报)。
    人均指标原料。失败返回 {}。"""
    q = urllib.parse.urlencode({
        "reportName": "RPT_F10_BASIC_ORGINFO", "columns": "ALL",
        "filter": f'(SECUCODE="{suffix(code.strip())}")',
        "pageNumber": 1, "pageSize": 1,
    }, quote_via=urllib.parse.quote)
    try:
        req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            rows = ((json.loads(resp.read().decode("utf-8")) or {}).get("result") or {}).get("data") or []
        r = rows[0] if rows else {}
        emp = r.get("EMP_NUM")
        return {"emp_num": emp if isinstance(emp, (int, float)) else None,
                "board_level": r.get("BOARD_NAME_LEVEL") or None}   # 申万三级(可比公司选择口径)
    except Exception:
        return {}


def _http_json(url: str, timeout: int = 12):
    """push2 系通用 GET:主机镜像轮询(91.push2/push2delay 同路径,族内成熟方案)×https/http,
    末级 curl 兜底;push2 对 urllib 有指纹级间歇拒绝且存在全节点窗口期,失败 None。"""
    import subprocess
    mirrors = []
    for host in ("push2", "91.push2", "push2delay"):
        mirrors.append(url.replace("push2.eastmoney.com", f"{host}.eastmoney.com"))
    tried = []
    for u in mirrors:
        for scheme in ("https", "http"):
            cu = u.replace("https://", scheme + "://", 1) if u.startswith("https://") else u.replace("http://", scheme + "://", 1)
            if cu in tried:
                continue
            tried.append(cu)
            try:
                req = urllib.request.Request(cu, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except Exception:
                continue
    for cu in tried[:6]:
        try:
            raw = subprocess.check_output(["curl", "-s", "-m", "10", cu],
                                          stderr=subprocess.DEVNULL, timeout=15).decode("utf-8", "ignore")
            return json.loads(raw)
        except Exception:
            continue
    return None


def fetch_peers(code: str, board_level: str, top_n: int = 3) -> list:
    """可比公司:同申万三级行业(BOARD_NAME_LEVEL)成分,排除自身/剔除亏损(动态PE≤0),
    按总市值取 TopN;ulist 批量一次拉行情(f2现价/f9动态PE/f20总市值,均×100缩放)。
    返回 [{code,name,price,pe,mcap}](仅TopN可比,不含自身);失败返回 []。"""
    if not board_level:
        return {"peers": [], "self": None}
    try:
        q = urllib.parse.urlencode({
            "reportName": "RPT_F10_BASIC_ORGINFO",
            "columns": "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR",
            "filter": f'(BOARD_NAME_LEVEL="{board_level}")',
            "pageNumber": 1, "pageSize": 100,
        }, quote_via=urllib.parse.quote)
        req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as r:
            rows = ((json.loads(r.read().decode("utf-8")) or {}).get("result") or {}).get("data") or []
    except Exception:
        return []
    me = code.strip()
    rows = [x for x in rows if x.get("SECURITY_CODE") and x["SECURITY_CODE"] != me]
    if not rows:
        return {"peers": [], "self": None}
    secids = ",".join(("1." if x["SECURITY_CODE"].startswith(("6", "9")) else "0.") + x["SECURITY_CODE"]
                      for x in rows)
    peers, self_rec = [], None
    d = _http_json(f"https://push2.eastmoney.com/api/qt/ulist.np/get?secids={secids}"
                   f"&fields=f12,f14,f2,f9,f20") or {}
    diff = (d.get("data") or {}).get("diff") or []
    if isinstance(diff, dict):
        diff = list(diff.values())
    for x in diff:
        pe, mcap = x.get("f9"), x.get("f20")
        if not isinstance(pe, (int, float)) or not isinstance(mcap, (int, float)):
            continue
        rec = {"code": str(x.get("f12")), "name": x.get("f14"),
               "price": round((x.get("f2") or 0) / 100, 2),
               "pe": round(pe / 100, 2), "mcap": round(mcap / 1e8, 1)}
        if str(x.get("f12")) == me:
            self_rec = rec                                 # 自身(同源同口径)
        elif 0 < pe <= 300:                                # 可比剔亏损与微利(PE>300 无估值意义,v2.7.2)
            peers.append(rec)
    if not peers:
        # push2 窗口期兜底:腾讯逐股(复用 fetch_quote 第四级;PE为TTM口径,与ulist动态PE微差)
        for x in rows:
            tq = _quote_tx(x["SECURITY_CODE"])
            if not tq or not tq.get("pe_ttm") or not (0 < (tq["pe_ttm"] or 0) <= 300):
                continue
            peers.append({"code": x["SECURITY_CODE"], "name": tq.get("name") or x["SECURITY_NAME_ABBR"],
                          "price": tq.get("price"), "pe": tq.get("pe_ttm"),
                          "mcap": tq.get("market_cap")})
        if self_rec is None:
            tq = _quote_tx(me)
            if tq and tq.get("pe_ttm"):
                self_rec = {"code": me, "name": tq.get("name"), "price": tq.get("price"),
                            "pe": tq.get("pe_ttm"), "mcap": tq.get("market_cap")}
    peers.sort(key=lambda x: -(x["mcap"] or 0))
    return {"peers": peers[:top_n], "self": self_rec}


def fetch_dividend(code: str) -> list:
    """东财分红明细(RPT_SHAREBONUS_DET, datacenter源): 近8次分红方案。
    供股息率(近12月派息/现价)与分红率(派息/归母)计算。失败返回 []。"""
    q = urllib.parse.urlencode({
        "reportName": "RPT_SHAREBONUS_DET", "columns": "ALL",
        "filter": f'(SECUCODE="{suffix(code.strip())}")',
        "pageNumber": 1, "pageSize": 8, "sortColumns": "REPORT_DATE", "sortTypes": -1,
    }, quote_via=urllib.parse.quote)
    try:
        req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            rows = ((json.loads(resp.read().decode("utf-8")) or {}).get("result") or {}).get("data") or []
        return rows
    except Exception:
        return []


def _quote_tx(code: str) -> dict:
    """腾讯行情兜底(第四级):qt.gtimg.cn 批量URL。市值单位已是亿;返回 schema 与 push2 版一致。"""
    sym = ("sh" if code.startswith(("6", "9")) else "sz") + code.strip()
    try:
        req = urllib.request.Request(f"https://qt.gtimg.cn/q={sym}", headers=HEADERS)
        raw = urllib.request.urlopen(req, timeout=10).read().decode("gbk", "ignore")
        p = raw.split('"')[1].split("~")
        if len(p) < 47 or not p[3]:
            return {}

        def _f(i):
            try:
                return float(p[i]) if p[i] else None
            except ValueError:
                return None
        return {"name": p[1], "price": _f(3), "market_cap": _f(45), "float_cap": _f(44),
                "pe_ttm": _f(39), "pb": _f(46)}
    except Exception:
        return {}


def fetch_quote(code: str) -> dict:
    """push2 行情:名称/现价/总市值(亿)/流通市值(亿)/PE_TTM/PB。免费无鉴权,失败返回 {} 不阻塞。

    注意 push2 字段返回整数缩放:价格×100(f43), PE×100(f162), PB×100(f167);市值单位元(f116/f117)。
    push2 对 Python urllib 有指纹级间歇拒绝(2026-12-29 实测 https RemoteDisconnected/http 502,
    同 URL curl 全通) → 四级降级: urllib https → urllib http → subprocess curl → 腾讯。
    (2026-12-29 12:2x 实测存在 push2+curl 同时挂的网络窗口,腾讯可用)
    """
    secid = secid_of(code.strip())
    path = (f"/api/qt/stock/get?secid={secid}&fields=f43,f58,f116,f117,f162,f167")
    payloads = []
    # ① urllib https ② urllib http ③ subprocess curl
    for base in (f"https://push2.eastmoney.com{path}", f"http://push2.eastmoney.com{path}"):
        try:
            req = urllib.request.Request(base, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                payloads.append(json.loads(resp.read().decode("utf-8")))
                break
        except Exception:
            continue
    if not payloads:
        try:
            import subprocess
            raw = subprocess.check_output(
                ["curl", "-s", "-m", "10", f"https://push2.eastmoney.com{path}"],
                stderr=subprocess.DEVNULL, timeout=15).decode("utf-8", "ignore")
            payloads.append(json.loads(raw))
        except Exception:
            payloads = []
    if payloads:
        d = (payloads[0] or {}).get("data") or {}
        if d:
            return {
                "name": d.get("f58"),
                "price": d.get("f43") / 100 if isinstance(d.get("f43"), (int, float)) else None,
                "market_cap": d.get("f116") / 1e8 if isinstance(d.get("f116"), (int, float)) else None,
                "float_cap": d.get("f117") / 1e8 if isinstance(d.get("f117"), (int, float)) else None,
                "pe_ttm": d.get("f162") / 100 if isinstance(d.get("f162"), (int, float)) else None,
                "pb": d.get("f167") / 100 if isinstance(d.get("f167"), (int, float)) else None,
            }
    # ④ 腾讯兜底
    return _quote_tx(code)


def fetch_table(secucode: str, report_name: str, fields: dict, page_size: int = 12) -> list:
    """拉一张表,返回按 REPORT_DATE 倒序的标准行列表(单位亿元)。"""
    q = urllib.parse.urlencode(
        {
            "reportName": report_name,
            "columns": "ALL",
            "filter": f'(SECUCODE="{secucode}")',
            "pageNumber": 1,
            "pageSize": page_size,
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "source": "HSF10",
            "client": "PC",
        },
        quote_via=urllib.parse.quote,
    )
    req = urllib.request.Request(f"{BASE}?{q}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    rows = ((payload or {}).get("result") or {}).get("data") or []
    out = []
    for row in rows:
        item = {
            "period": (row.get("REPORT_DATE") or "")[:10],
            "report_type": row.get("REPORT_TYPE") or "",
            "notice_date": (row.get("NOTICE_DATE") or "")[:10],
            "name": row.get("SECURITY_NAME_ABBR") or "",
        }
        for std, f10 in fields.items():
            v = row.get(f10)
            item[std] = round(v / 1e8, 4) if isinstance(v, (int, float)) else None
        out.append(item)
    return out


def fetch_all(code: str) -> dict:
    """三表全取,单表失败降级不阻塞。"""
    secucode = suffix(code.strip())
    doc = {
        "meta": {
            "code": code.strip(),
            "secucode": secucode,
            "source": "eastmoney-f10",
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "unit": "亿元",
        }
    }
    errors = []
    for key, cfg in MAPPING.items():
        try:
            doc[key] = fetch_table(secucode, cfg["reportName"], cfg["fields"])
        except Exception as e:
            doc[key] = []
            errors.append(f"{key}: {e}")
    doc["meta"]["quote"] = fetch_quote(code)  # 行情失败返回{},不进 errors
    doc["mainind"] = fetch_mainindicators(code)  # 主要指标(官方口径现成值)
    doc["dividend"] = fetch_dividend(code)        # 分红明细(股息率/分红率原料)
    doc["orginfo"] = fetch_orginfo(code)          # 公司概况(员工人数/申万三级行业)
    doc["peers"] = fetch_peers(code, (doc["orginfo"] or {}).get("board_level") or "")  # 可比公司(同行业市值Top3)
    doc["meta"]["errors"] = errors
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", required=True, help="6 位股票代码")
    ap.add_argument("--output", default="-", help="输出 JSON 路径,默认 stdout")
    args = ap.parse_args()

    doc = fetch_all(args.code)
    if not any(doc.get(k) for k in ("balance", "income", "cashflow")):
        print(json.dumps({"ok": False, "errors": doc["meta"]["errors"]}, ensure_ascii=False), file=sys.stderr)
        return 1

    payload = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.output == "-":
        print(payload)
    else:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(payload)
        print(f"✓ {args.code}: balance={len(doc['balance'])}期 income={len(doc['income'])}期 "
              f"cashflow={len(doc['cashflow'])}期 -> {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
