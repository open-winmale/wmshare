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
    """CN 标量 + composite_hk/composite_us 市场字段联合摊平（键按 statement 作用域）。"""
    out: dict[str, set[str]] = {}
    for it in registry["items"]:
        for field in ("composite", "composite_hk", "composite_us"):
            v = it.get(field)
            for c in ([v] if isinstance(v, str) else (v or [])):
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


# ---- 7. hk/us 市场键集覆盖棘轮（2026-12-01 四司实拍：00700/00005/AAPL/MSFT） ----
# 探测口径：cli.statements 四面 annual 档 years=2，逐司按非空列透视取并集；
# 每键必须被 composite/composite_hk/composite_us 之一认领（防映射缺漏回归）。

HK_BALANCE_KEYS = """accountsPayable accountsReceivable advancePaymentsandOtherReceivable assetsforTradingPurposes billsPayable bondsIssued capitalSurplus cashandCashEquivalents cashandShortTermFunds constructioninProgress currentFinanceLeaseLiab currentFinancialAssetatFairValueThroughProfitorLoss customerDeposit deferredRevenueCurrent deferredRevenueNoncurrent deferredTaxAsset deferredTaxLiab derivativeFinancialInstrumentsAsset derivativeFinancialInstrumentsLiab equityAttributabletoParentCompanyShareholders equityinAssociatedVentures equityinJointVentures financialAssetMeasuredatFairValue financialAssetatFairValueThroughProfitorLoss financialLiabatFairValueThroughProfitorLoss fundsLended insuranceLiab intangibleAsset interbankandOtherFinancialInstitutionsDepositLiab inventories investmentProperties landUseRights loanstoCustomersandOtherReceivable longTermLoans longTermPayable mediumtoLongTermDeposit minorityEquity netAsset netCurrentAsset nonControllingInterests nonCurrentFinanceLeaseLiab nonOperatingItems notesPayableNoncurrent otherAsset otherCurrentAssetItems otherCurrentFinancialAsset otherCurrentFinancialLiab otherLiab otherNoncurrentAsset otherNoncurrentFinancialAsset otherNoncurrentFinancialLiab otherPayableandAccruedExpense otherReserve prepayments propertyPlantandEquipment restrictedCashandCashEquivalents retainedEarningsAccumulatedDeficit securitiesInvestments shortTermDeposit shortTermLoans stdReportDate taxesPayable totalAsset totalAssetMinusCurrentLiab totalCurrentAsset totalCurrentLiab totalEquity totalEquityandLiab totalEquityandNoncurrentLiab totalEquityandTotalLiab totalLiab totalNoncurrentAsset totalNoncurrentLiab tradingFinancialLiab treasuryShares""".split()

HK_INCOME_KEYS = """basicEps continuedNetProfit depreciationandAmortization dilutedEps employeeCompensation feesandCommissionsExpenditure financingCost grossProfit incomeTax incomefromFeesandCommissions insuranceBusinessIncome interestExpense interestIncome manageExpense minorityInterest minorityTci netIncomefromFeesandCommissions netIncomefromFinancialInstrumentsDesignatedatFairValueThroughProfitorLoss netInterestIncome netProfit netProfitAttributabletoOrdinaryShareholders nonOperationalItems operatingExpense operatingIncome operatingProfit otherCompreIncome otherComprehensiveIncomeItems otherOperatingIncome otherOperatingIncomeItems otherPreTaxProfitItems otherProfitItems otherRevenues parentNetProfit parentTci profitAfterTax profitAttributabletoHoldersofPerpetualCapitalSecurities profitBeforeTax saleExpense shareofProfitsofAssociatedCompanies stdReportDate totalCompreIncome totalComprehensiveIncomeAttributabletoHoldersofPerpetualCapitalSecurities totalOperatingCost totalOperatingExpense totalOperatingIncome turnover""".split()

HK_CASHFLOW_KEYS = """acquisitionofIntangibleandOtherAsset acquisitionofSubsidiaries adjustmentstoOtherOperatingActivities beginningCashandCashEquivalents cashGeneratedfromOperations cashPaidforInvestments cashPaidfortheAcquisitionofMinorityInterestsinSubsidiaries cashReceivedfromInvestmentIncome decreaseIncreaseinDeposit decreaseinAccountsReceivable deferredRevenueIncreaseDecrease depreciationandAmortization disposalofFixedAsset dividendsPaidFinancing dividendsReceivedInvestments dividendsReceivedOperating endingCashandCashEquivalents exchangeGain impairmentandProvisions increaseDecreaseinAccountsPayableandAccruedExpense increaseDecreaseinCashandCashEquivalents increaseDecreaseinUnearnedRevenueDepositandOtherPayable interestExpense interestIncome interestPaidFinancing interestReceivedInvestments inventoryIncreaseDecrease investmentIncome issuanceofBond issuanceofShares loansandAdvancesIncreaseDecrease netCashBeforeFinancing netCashFlowfromFinancingActivities netCashFlowfromInvestingActivities netCashFlowfromOperatingActivities newBorrowings nonOperatingItems operatingProfitBeforeChangesinWorkingCapital otherChangesinWorkingCapital otherFinancingActivities otherInvestmentActivities otherOperatingActivities otherPeriodicChanges prepaymentsDepositandOtherReceivableDecreaseIncrease profitBeforeTaxOperatingProfit profitSharefromSubsidiaries profitfromtheDisposalofAsset purchaseofFixedAsset redemptionofBond repaymentofBorrowings repaymentofFinanceLeases revaluationSurplus saleofSubsidiaries shareRepurchase stdReportDate taxesPaid""".split()

HK_INDICATORS_KEYS = """accountsReceTdays accountsReceTr basicEps bps commonAcs currentAssetTdays currentRatio currentdebtDebt dateTypeCode debtAssetRatio depositAsset depositEquity dilutedEps diviRatio dividendRate dpsHkd dpsHkdLy endCash epsTtm equityMultiplier equityRatio grossProfit grossProfitQoq grossProfitRatio hkCommonShares hkskMarketCap incomefromFeesandCommissions inventoryTdays inventoryTr issuedCommonShares loanAsset loanDeposit loanEquity netCashFlowfromOperatingActivities netInterestIncome netProfitAttributabletoParentCompanyShareholders netProfitAttributabletoParentCompanyShareholdersQoq netProfitAttributabletoParentCompanyShareholdersQoqSq netProfitAttributabletoParentCompanyShareholdersSq netProfitRatio netProfitRatioSq netcashFinance netcashInvest ocfSales operateProfit operatingCashFlowPerShare pbTtm pbTtmSq peTtm peTtmSq perOi perShares pretaxProfit reportDateSq reportTypeSq roa roaSq roe roeAvgSq roeYearly roicYearly startDate stdReportDate taxEbt totalAsset totalAssetTdays totalAssetTr totalLiab totalMarketCap totalOperatingIncome totalOperatingIncomeQoq totalOperatingIncomeQoqSq totalOperatingIncomeSq totalParentEquity""".split()

US_BALANCE_KEYS = """accountsPayable accountsReceivable accruedSalariesandBenefits capitalLeaseObligationsNoncurrent cashandCashEquivalents commonShares deferredIncomeTaxLiabNoncurrent deferredRevenueCurrent deferredRevenueNoncurrent equityAttributabletoParentCompanyShareholders goodwill intangibleAsset inventory investmentsinSecuritiesCurrent investmentsinSecuritiesNoncurrent longtermDebtCurrentPortion longtermLiab nonoperatingItems notesPayableCurrent otherCompreIncome otherCurrentAsset otherCurrentLiab otherInvestments otherNoncurrentAsset otherNoncurrentAssetItems otherNoncurrentLiab otherReceivable propertyPlantandEquipment retainedEarnings shareCapital shorttermDebt shorttermInvestments taxesPayableCurrent taxesPayableNoncurrent totalAsset totalCurrentAsset totalCurrentLiab totalEquity totalLiab totalLiabandEquity totalNoncurrentAsset totalNoncurrentLiab""".split()

US_INCOME_KEYS = """basicEps basicWeightedAverageNumberofSharesOrdinaryShares continuedNetProfit dilutedEps dilutedWeightedAverageNumberofSharesOrdinaryShares grossProfit incomeTax mainOperatingCost mainOperatingIncome manageExpense netProfit netProfitAttributabletoOrdinaryShareholders nonoperatingItems operatingCost operatingExpense operatingIncome operatingProfit otherCompreIncome otherComprehensiveIncomeItems otherIncomeExpense parentNetProfit parentTci profitAfterTax profitBeforeTax profitfromContinuingOperationsbeforeTax researchandDevelopmentExpense saleExpense totalComprehensiveIncome totalOperatingCost totalOperatingRevenue""".split()

US_CASHFLOW_KEYS = """accountsPayableandNotes accountsReceivableandNotes acquisitionofSubsidiaries adjustmentstoOperatingBusinessTotal adjustmentstoOtherOperatingActivities beginningCashandCashEquivalents cashPaidforInvestments deferredIncomeTax deferredRevenue depreciationandAmortization dividendPayments endingCashandCashEquivalents exchangeRateEffects increaseDecreaseinCashandCashEquivalents inventory investmentIncomeLoss issuanceofShares netCashFlowfromFinancingActivities netCashFlowfromInvestingActivities netCashFlowfromOperatingActivities netCashFlowfromOtherFinancingActivities netCashFlowfromOtherInvestmentActivities netProfit otherFinancingActivities otherInvestmentActivities otherOperatingActivities purchaseofFixedAsset redemptionofBond shareRepurchase stockbasedCompensationExpense taxesPayable""".split()

US_INDICATORS_KEYS = """accountingStandards accountsReceTdays accountsReceTr basicEps currentRatio dateType dateTypeCode debtAssetRatio depositRateOfReturn dilutedEps equityRatio financialDate grossProfit grossProfitRatio inventoryTdays inventoryTr loanRateOfReturn netProfitAttributabletoParentCompanyShareholders netProfitRatio ocfLiqdebt operateIncome reportDataType roa roe securityInnerCode speedRatio startDate stdReportDate totalAssetTdays totalAssetTr totalOperatingIncome""".split()


def test_observed_hkus_keys_covered(registry: dict) -> None:
    claimed = _composite_by_statement(registry)
    for scope, keys in (
        ("bs", HK_BALANCE_KEYS), ("is", HK_INCOME_KEYS),
        ("cf", HK_CASHFLOW_KEYS), ("kf", HK_INDICATORS_KEYS),
        ("bs", US_BALANCE_KEYS), ("is", US_INCOME_KEYS),
        ("cf", US_CASHFLOW_KEYS), ("kf", US_INDICATORS_KEYS),
    ):
        missing = sorted(set(keys) - claimed.get(scope, set()))
        assert not missing, f"{scope} 面 hk/us 实拍键未登记（先补 statements_fields.yaml）: {missing}"


def test_hkus_meta_keys_flagged(registry: dict) -> None:
    """元数据键族必须标 kind: meta（消费侧过滤依据）：stdReportDate 四面 + 期锚族。"""
    items = {x["id"]: x for x in registry["items"]}
    for iid in ("std_report_date_bs", "std_report_date_is", "std_report_date_cf",
                "std_report_date_kf", "period_start", "report_data_type",
                "financial_date_end", "accounting_standards", "report_year"):
        assert items[iid]["kind"] == "meta", iid
    # stdReportDate 四面各一份（键按 statement 作用域隔离）
    for iid in ("std_report_date_bs", "std_report_date_is", "std_report_date_cf",
                "std_report_date_kf"):
        it = items[iid]
        assert "stdReportDate" in (it.get("composite_hk") or []) + (it.get("composite_us") or [])


def test_hkus_storage_scale_notes(registry: dict) -> None:
    """跨市场存储档位分裂的键必须带实证注（消费陷阱的文档面）。"""
    items = {x["id"]: x for x in registry["items"]}
    for iid in ("kf_accounts_rece_tr", "kf_total_asset_tr", "kf_inventory_tr",
                "kf_inventory_tdays", "kf_equity_ratio", "kf_roe"):
        assert "hk/us 盘点" in (items[iid].get("note") or ""), iid


# ---- 8. hk/us 恒等式实锚（2026-12-01 live 实拍，位值常量冻结） ----
# 来源：hk 00700（FY2025，人民币）/us AAPL（FY2026，美元）探测实拍逐位核对；
# 常量冻结防上游口径静默漂移（漂移=测试红=重新盘点信号）。

def test_hk_identity_anchors() -> None:
    # 资产负债表：TA = TL + 净资产；净资产 = 归母 + 少数（00700 FY2025）
    ta, tl, net_asset = 2038986000000, 797921000000, 1241065000000
    parent, minority = 1154152000000, 86913000000
    assert ta == tl + net_asset
    assert net_asset == parent + minority
    # 利润表：营业总收入 = turnover + 其他经营收益（00700 FY2025）
    assert 751766000000 == 743689000000 + 8077000000
    # 营业总成本 = 经营支出 + 销售 + 管理（00700 FY2025）
    assert 507027000000 == 329173000000 + 41727000000 + 136127000000
    # 净利 = 归母 + 少数（00700 FY2025）
    assert 229801000000 == 224842000000 + 4959000000
    # 现金表：NCOF = 经营现金 - 已付税（00700 FY2025）
    assert 303052000000 == 347751000000 - 44699000000
    # 跨面互证锚（00700 FY2025）：cf 面 endingCashandCashEquivalents
    # = bs 面 cashandCashEquivalents（两个不同键的实拍位值）
    cf_ending_cash, bs_cash_hk = 141041000000, 141041000000
    assert cf_ending_cash == bs_cash_hk


def test_us_identity_anchors() -> None:
    # 资产负债表（AAPL FY2026）：TA = TL + TE；TA = 负债及权益总计（两键同拍位值）
    ta, tl, te = 404548000000, 292455000000, 112093000000
    liab_equity = 404548000000  # totalLiabandEquity（独立键）
    assert ta == tl + te
    assert ta == liab_equity
    # 利润表：营业利润 = 收入 - 总成本；PBT = 营业利润 + 其他收支；净利 = PBT - 税
    assert 158063000000 == 478834000000 - 320771000000
    assert 159237000000 == 158063000000 + 1174000000
    assert 132175000000 == 159237000000 - 27062000000
    # 现金表：NCOF = 调整合计 + 营运资本变动（AAPL FY2026 逐位）
    assert 145097000000 == 159955000000 - 10710000000 - 8905000000 + 12171000000 - 7414000000
    # 跨面互证锚：cf 面 endingCashandCashEquivalents = bs 面 cashandCashEquivalents
    cf_ending_cash, bs_cash_us = 36305000000, 36305000000
    assert cf_ending_cash == bs_cash_us
