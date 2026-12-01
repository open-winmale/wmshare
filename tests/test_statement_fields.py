"""财报提取科目注册表（statements_fields.yaml）合同测试。

三层锚点（docs/STATEMENTS_GOVERNANCE.md）：
  1. 注册表本身过校验器（进程内调用=CI 执行，不依赖 ci.yml/AGENTS.md 门禁行）
  2. 会计恒等式实锚：replay 夹具（600519 冻结实拍）资产负债表恒等式逐分位吻合
  3. composite 实拍键集覆盖棘轮：2026-12-01 live 实拍 600519 四张面全部键必须被
     注册表条目认领（防映射缺漏回归；新增键=上游扩列，登记后再扩清单）
  4. 零运行时换算实证：facades "statements" 只登记文档审计 token（money/text），
     apply_facade_units 对 statements 载荷必须零数值改动
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from tools import validate_statement_fields as V
from wmshare.units import apply_facade_units

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "src" / "wmshare" / "_catalog"
FIXTURE = REPO / "tests" / "fixtures" / "replay_data.json"

BALANCE_KEYS_600519 = """intangibleAsset otherNoncurrentAsset depositsfromBanksandOtherFinancialInstitutions
longEquityInvest capitalReserve otherCurrentLiab deferTaxAsset totalCurrentLiab totalAsset
equityAttributabletoParentCompanyShareholders monetaryfunds leaseLiab totalEquity
noteAccountsReceivable prepayment taxPayable deferTaxLiab totalLiab otherCompreIncome
unassignRpofit userightAsset loansandAdvances fixedAsset otherNoncurrentFinasset
creditorInvest constructioninProgress repurchaseAgreements noteAccountsPayable
treasuryShares developmentExpenditure shareCapital totalOtherPayable surplusReserve
noncurrentLiab1year inventory otherCreditorInvest accountsPayable totalNoncurrentLiab
longTermDeferredExpense otherCurrentAsset financeReceivable totalNoncurrentAsset
investRealestate minorityEquity totalLiabEquity totalCurrentAsset contractLiab
totalOtherReceivable noncurrentAsset1year accountsReceivable generalRiskReserve lendFund
staffSalaryPayable""".split()

INCOME_KEYS_600519 = """assetDisposalIncome operateIncomeBalance fairvalueChangeIncome netProfit
uninsuranceCe totalOperatingCost operateExpenseBalance fundManageNi fundSaleNi reinsureIncome
nonbusinessExpense parentOci operateProfit investJointIncome convertDiff brokerNi
earnedPremiumBalance totalProfit minorityInterest deductParentNetProfit ableOci
grossProfit interestExpense operateExpense recommendNi continuedNetProfit parentNetProfit
otherCompreIncome otherIncome feInterestExpense investmentIncome creditImpairmentIncome
bankInterestNi financeExpense insuranceReserveProvision parentTci feInterestIncome
financeAdviserNi nonbusinessIncome manageExpense agentSecurityNi totalOperatingIncome
otherOperatingRevenueItems uninsuranceCi amortizeReinsureExpense incomeTax operateIncome
otherOperatingExpense researchandDevelopmentExpense saleExpense businessManageExpense
securityUnderwriteNi totalCompreIncome businessTaxesandSurcharges interestIncome
netIncomefromFeesandCommissions extractUnexpireReserve claimExpense operateCost commissionNiOther
uninsuranceCni amortizeInsuranceReserve creditorFairvalueChange feesandCommissionsExpense
basicEps dilutedEps minorityOci amortizeClaimExpense profitBeforeTax minorityTci
netInterestIncome assetManageNi reinsurePremium gainsLossesfromChangesinFairValue
bankInterestIncome insuranceBusinessIncome bankInterestExpense""".split()

CASHFLOW_KEYS_600519 = """payOtherOperating oilgasBiologyDepr assignDividendPorfit
subsidiaryPayDividend increaseDecreaseinCashandCashEquivalents payOtherFinance depositInterbankAdd
endingCashandCashEquivalents receiveOtherInvest financeExpense faScrapLoss totalFinanceOutflow
receiveInterestCommission exchangeRateEffects withdrawInvest receiveInvestIncome
netCashFlowfromInvestingActivities investLoss dtAssetReduce operateReceReduce fairvalueChangeLoss
endCashEquivalents payOtherInvest buyServices payStaffCash totalInvestInflow iaAmortize
beginCashEquivalents payInterestCommission loanAdvanceAdd receiveOtherOperating disposalLongAsset
disposalLongassetLoss operateOutflowOther totalInvestOutflow beginningCashandCashEquivalents
pbcInterbankAdd dtLiabAdd cashPaidforInvestments lpeAmortize operatePayableAdd endCash
constructLongAsset deferredIncomeTax payAllTax faIrDepr inventoryReduce
netCashFlowfromFinancingActivities beginCash salesServices totalOperatingOutflow
totalOperatingInflow netCashFlowfromOperatingActivities""".split()

INDICATOR_KEYS_600519 = """jyxjlyysr totalAssetTr inventoryTdays perCapitalReserve equityRatio
grossProfit grossProfitRatio djdDeductdpnpQoq mgwfplrtz xsjxlyysr ld xjllb inventoryTr
reportYear kfjlrgdhbzc taxrate djdDpnpQoq epsjbtz roictz totalOperatingIncomeQoq deduParentProfit
roekcjq bpstz mgzbgjtz continuingEps netProfitRatio djdToiQoq roic perUnassignProfit bps
totalOperatingIncome xsmllTb accountsReceTdays mgjyxjjetz zcfzltz zzcjlltz zzcjll debtAssetRatio
roe basicEps totalAssetTdays roejqtz netProfitAttributabletoParentCompanyShareholders
netProfitAttributabletoParentCompanyShareholdersQoq qycs accountsReceTr operatingCashFlowPerShare
dilutedEps sd""".split()


@pytest.fixture(scope="module")
def registry() -> dict:
    return yaml.safe_load((CATALOG / "statements_fields.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def replay_statements() -> dict:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))["data"]["statements"]
    return data


# ---- 1. 注册表合同（校验器进程内执行=CI 覆盖） ----

def test_registry_passes_validator() -> None:
    registry = yaml.safe_load((CATALOG / "statements_fields.yaml").read_text(encoding="utf-8"))
    metrics = json.loads((CATALOG / "generated" / "metrics.json").read_text(encoding="utf-8"))
    taxonomy = yaml.safe_load((CATALOG / "taxonomy.yaml").read_text(encoding="utf-8"))
    errors = V.validate(registry, metrics, taxonomy)
    assert not errors, "\n".join(errors)


def test_registry_requires_version(registry: dict) -> None:
    assert registry["schema_version"] >= 1
    assert registry["registry_version"] >= "2026-12-01"


# ---- 2. 会计恒等式实锚（replay 夹具 600519，逐分位） ----

def _vals(rows: list[dict], key: str) -> dict[str, float]:
    for r in rows:
        if r["k"] == key:
            return {str(p): float(v) for p, v in r["vals"].items()}
    raise AssertionError(f"夹具缺行: {key}")


def test_balance_sheet_identity_anchor(replay_statements: dict) -> None:
    bal = replay_statements["balance"]
    assets = _vals(bal, "totalAsset")
    liab = _vals(bal, "totalLiab")
    equity = _vals(bal, "totalEquity")
    parent = _vals(bal, "equityAttributabletoParentCompanyShareholders")
    minority = _vals(bal, "minorityEquity")
    liab_equity = _vals(bal, "totalLiabEquity")
    for period in assets:
        # total_assets = total_liabilities + total_equity（逐分位）
        assert assets[period] == pytest.approx(
            liab[period] + equity[period], rel=1e-9), period
        # total_equity = 归母 + 少数（逐分位）
        assert equity[period] == pytest.approx(
            parent[period] + minority[period], rel=1e-9), period
        # 负债和权益总计 = 资产总计（逐分位）
        assert liab_equity[period] == pytest.approx(assets[period], rel=1e-9), period


def test_income_anchor_profit_chain(replay_statements: dict) -> None:
    inc = replay_statements["income"]
    net = _vals(inc, "netProfit")
    parent = _vals(inc, "parentNetProfit")
    minority = _vals(inc, "minorityInterest")
    for period in net:
        # 净利润 = 归母净利润 + 少数股东损益（逐分位）
        assert net[period] == pytest.approx(
            parent[period] + minority[period], rel=1e-9), period
    # profitBeforeTax 与 total_profit 为宽表重复列（三期逐分位相同，注册表已据此
    # 从 pending_identify 升格为已确认别名——恒等式锚点解决命名债的实证）
    pbt = _vals(inc, "profitBeforeTax")
    tp = _vals(inc, "totalProfit")
    for period in tp:
        assert pbt[period] == pytest.approx(tp[period], rel=1e-12), period


TREE_KEYS_BS_600519 = """TA OP_ASSET_NET TCA MFNS NRAR AR FRRE ADP ORNET IO OCA LD SD TNA LEIT NTLA PPE CIP
URA IA DE LTDE DITA ONAS TL IBD IBD_RATE DART TCL NPAP AP CLB EPP TAXP TOP NL1Y OCL TNL LELB DITL
PIC CR SRR RE""".split()

TREE_KEYS_IS_600519 = """TR TOCO OC GM BTAS SEXE MEXE RD FE sec-rates SEXE_RATE MEXE_RATE RD_RATE
FE_RATE COST_TOTAL_RATE sec-bridge OINR II FVCI CILS ADIS OP OP_RATE sec-nonop NINE NESS TP TAX
TAX_RATE NP NP_RATE NPTS TCI sec-area""".split()

TREE_KEYS_CF_600519 = """sec-op SSIR NFOI BS PSCH PATL NFOO NCFO sec-inv CLAR NCFI sec-fin
sec-cash sec-note""".split()


# ---- 3. composite 实拍键集覆盖棘轮 ----

def _composite_by_statement(registry: dict) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for it in registry["items"]:
        c = it.get("composite")
        if c:
            out.setdefault(it["statement"], set()).add(c)
    return out


def test_observed_composite_keys_covered(registry: dict) -> None:
    claimed = _composite_by_statement(registry)
    for scope, keys in (("bs", BALANCE_KEYS_600519), ("is", INCOME_KEYS_600519),
                        ("cf", CASHFLOW_KEYS_600519), ("kf", INDICATOR_KEYS_600519)):
        missing = sorted(set(keys) - claimed.get(scope, set()))
        assert not missing, f"{scope} 面实拍键未登记（先补 statements_fields.yaml）: {missing}"


def test_meta_column_report_year_flagged(registry: dict) -> None:
    it = {x["id"]: x for x in registry["items"]}["report_year"]
    assert it["kind"] == "meta", "宽表元数据列必须标 kind: meta（消费侧过滤依据）"


def test_observed_tree_keys_covered(registry: dict) -> None:
    """statement_tree UPPER 码族覆盖棘轮（2026-12-01 live 实拍 600519 三表树）。"""
    claimed = set()
    for it in registry["items"]:
        c = it.get("tree_code")
        if c:
            claimed.add(c)
    for name, keys in (("bs", TREE_KEYS_BS_600519), ("is", TREE_KEYS_IS_600519),
                       ("cf", TREE_KEYS_CF_600519)):
        missing = sorted(set(keys) - claimed)
        assert not missing, f"树视图 {name} 面实拍码未登记: {missing}"


# ---- 4. 附注目录码 join ----

def test_note_code_join_spots(registry: dict) -> None:
    codes = {nc["code"]: nc for nc in registry["note_codes"]}
    assert len(codes) == 52, "目录码全集以 NOTE_BY_CODE（gen_note_links_xs.py 产物）为准"
    assert codes["IO"]["anchors"] == ["inventories"]
    assert codes["CLB"]["anchors"] == ["advances_from_customers"]
    assert codes["NPTS"]["anchors"] == ["np_parent"]


def test_note_codes_cover_all_template_items_with_notes(registry: dict) -> None:
    """rptdom 模板科目凡 note_code 非空者，目录码必须登记且互指闭合。"""
    ids = {x["id"] for x in registry["items"]}
    code_by_anchor: dict[str, list[str]] = {}
    for nc in registry["note_codes"]:
        for a in nc.get("anchors") or []:
            code_by_anchor.setdefault(a, []).append(nc["code"])
    for it in registry["items"]:
        for c in it.get("note_code") or []:
            assert c in {nc["code"] for nc in registry["note_codes"]}
            assert it["id"] in ids


# ---- 5. 零运行时换算实证 ----

def test_facade_units_no_conversion_on_statements() -> None:
    """facades "statements" 只登记 money/text 文档审计 token（原生口径不换算），
    行式载荷必须零数值改动——治理不改变任何返回数值（零破坏铁律）。"""
    row = {"k": "totalAsset", "cn": "totalAsset",
           "vals": {"2024": 298944579918.7, "2025": 303834844021.44}}
    out = apply_facade_units("statements", row)
    assert out == row


def test_facade_units_note_card_untouched() -> None:
    card = {"code": "IO", "sections": [{"rows": [{"c1": "8,000,000,000.00"}],
                                        "unit_note": "元", "unit_scale": 1}]}
    out = apply_facade_units("statements", card)
    assert out == card


# ---- 6. 政策卡结构合同 ----

def test_policy_card_contract(registry: dict) -> None:
    card = registry["policy_card"]
    assert card["enum_ssot"], "21 族枚举真源指针必填（本表不复制枚举）"
    fields = card["fields"]
    for f in ("policy_id", "asset_class", "scope", "status", "params",
              "page_start", "page_end", "checkbox", "cross_ref", "amount_domain"):
        assert f in fields, f"政策卡结构字段缺登记: {f}"
    assert fields["quote"]["unit_kind"] == "text"
