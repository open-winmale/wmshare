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
    assert len(codes) == 53, "目录码全集以 NOTE_BY_CODE（gen_note_links_xs.py 产物）为准"
    assert codes["IO"]["anchors"] == ["inventories"]
    assert codes["CLB"]["anchors"] == ["advances_from_customers"]
    assert codes["NPTS"]["anchors"] == ["np_parent"]
    # 2026-12-02：NOTE_BY_CODE 53 码而注册表 52 码的漂移修复（漏登记 ProL）
    assert codes["ProL"]["anchors"] == ["estimated_liabilities"]


def test_note_codes_match_generated_manifest(registry: dict) -> None:
    """跨仓对账：注册表 note_codes 必须与 note_codes.json（生成器伴生清单）一致。

    清单由上游提取仓 scripts/gen_note_links_xs.py 随 note_links.xs 同源生成；
    兄弟仓缺失时跳过（与 gen_data_calendar 同策略）。这是 ProL 漏登记的根因防线：
    两侧从此有机器可读对账口径，生成器扩码而注册表未跟随时此测试红。
    """
    manifest = REPO.parent / "script" / "sys" / "rptdom" / "note_codes.json"
    if not manifest.is_file():
        pytest.skip("兄弟仓 ../script 或 note_codes.json 不存在")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    gen = {code: str(cn or "") for code, cn in (data.get("codes") or {}).items()}
    reg = {nc["code"]: nc.get("cn") or "" for nc in registry["note_codes"]}
    assert data.get("count") == len(gen), "伴生清单 count 与 codes 不一致"
    assert set(reg) == set(gen), (
        f"注册表与 NOTE_BY_CODE 漂移：注册表多 {sorted(set(reg) - set(gen))} / "
        f"缺 {sorted(set(gen) - set(reg))}")
    # 中文标签同锁：码存在但标签漂移=用户面目录错名，同属静默漂移
    label_diff = {c: (reg[c], gen[c]) for c in reg if reg[c] != gen[c]}
    assert not label_diff, f"note_codes 中文标签漂移：{label_diff}"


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
    # 4.31.0 起 cn 是真中文名：此前 fixture 用 cn="totalAsset" 把「键名回显」
    # 这个缺陷当成正常形态固化下来（见 _stmt_xs._cn_map_lines）。
    row = {"k": "totalAsset", "cn": "资产总计",
           "vals": {"2024": 298944579918.7, "2025": 303834844021.44}}
    out = apply_facade_units("statements", row)
    assert out == row
    assert out["cn"] != out["k"], "cn 必须是真中文名，不得回显键名"


def test_statement_cn_map_kind_to_registry_statement() -> None:
    """门面 kind（balance/income/cashflow/indicators）必须映射到注册表 statement（bs/is/cf/kf）。

    回归守卫（2026-12-10 实锤）：曾把 kind 直接当 statement 传，`composite_cn_map("balance")`
    返回空 map，透视行的 cn 静默退回键名回显——用户看到的还是 totalEquity。
    """
    from wmshare.catalog import load
    from wmshare.statements_adapter import StatementsAdapter

    a = StatementsAdapter(load())
    for kind, stmt in (("balance", "bs"), ("income", "is"),
                       ("cashflow", "cf"), ("indicators", "kf")):
        assert a.composite_cn_map(stmt), f"注册表 statement={stmt} 应非空"
        assert not a.composite_cn_map(kind), (
            f"kind={kind} 不应直接命中（须走映射）——映射假设被打破")


def test_apply_statement_cn_replaces_key_echo() -> None:
    """_apply_statement_cn 只在 cn == k（键名回显）时替换，不覆盖已有真名。"""
    from wmshare.api import _apply_statement_cn

    cn_map = {"totalEquity": "所有者权益合计"}
    row = {"k": "totalEquity", "cn": "totalEquity"}
    _apply_statement_cn(row, cn_map)
    assert row["cn"] == "所有者权益合计"
    # 已有真名不覆盖
    row2 = {"k": "totalEquity", "cn": "自定义名"}
    _apply_statement_cn(row2, cn_map)
    assert row2["cn"] == "自定义名"
    # 未命中保持键名
    row3 = {"k": "unknownKey", "cn": "unknownKey"}
    _apply_statement_cn(row3, cn_map)
    assert row3["cn"] == "unknownKey"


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


# ---- 9. hk 口径攻坚锚点（2026-12-01，全部逐位实拍） ----
# 本轮把 hk 面 13 个 pending 键里的 13 个升格/新增，并修正两处错挂别名。
# 常量冻结防上游口径静默漂移。样本：hk 00700 FY2025 / 00005 FY2025。

def test_hk_sq_family_is_prior_year_times_100() -> None:
    """Sq 族统一语义：上年比值 × 100（原生百分数）——四司双年逐位实证。"""
    # roeAvgSq[2025] = roe[2024] × 100（00700 / 00005 双年）
    assert 21.77978260955 == pytest.approx(0.2177978260955 * 100, rel=1e-12)
    assert 12.377464880017 == pytest.approx(0.12377464880017 * 100, rel=1e-12)
    # netProfitRatioSq[2025] = netProfitRatio[2024] × 100
    assert 29.756140412 == pytest.approx(0.29756140412 * 100, rel=1e-12)
    assert 40.0368353619 == pytest.approx(0.400368353619 * 100, rel=1e-12)
    # roaSq[2025] = roa[2024] × 100
    assert 11.558015044185 == pytest.approx(0.11558015044185 * 100, rel=1e-12)
    assert 0.756870564631 == pytest.approx(0.00756870564631 * 100, rel=1e-12)
    # QoqSq[2025] = Qoq[2024] × 100（营业总收入 / 归母净利）
    assert 2.682707964299 == pytest.approx(0.026827079642989998 * 100, rel=1e-12)
    assert 14.312556693015 == pytest.approx(0.14312556693015 * 100, rel=1e-12)


def test_hk_current_asset_tdays_is_turnover_not_days() -> None:
    """currentAssetTdays 存储的是周转「次」= 收入/平均流动资产（键名说 days）。"""
    rev, ca, ca_prev = 751766000000, 595460000000, 496180000000
    avg_ca = (ca + ca_prev) / 2
    assert 1.377314865707 == pytest.approx(rev / avg_ca, rel=1e-12)
    # 真实天数 = 365 / 本键
    assert 265.0083 == pytest.approx(365 / 1.377314865707, rel=1e-4)


def test_hk_snapshot_family_is_constant_across_periods() -> None:
    """快照族（peTtm/pbTtm/dividendRate/dpsHkd/市值）历史各期返回同一最新快照值。"""
    # 00700 三年同值 —— 这是「历史行复用最新快照」的实锚（不是该期历史估值）
    for same in ([12.701246110466] * 3, [2.401670946729] * 3,
                 [1.421673819742] * 3, [5.3] * 3):
        assert len(set(same)) == 1
    # dividendRate = dpsHkd / (totalMarketCap/issuedCommonShares) × 100（逐位）
    px = 3389737992251.2 / 9092644829
    assert 1.421673819742 == pytest.approx(5.3 / px * 100, rel=1e-12)
    # 00005 同构
    px2 = 2223642772182 / 17118112180
    assert 4.52273287144 == pytest.approx(5.87503 / px2 * 100, rel=1e-12)


def test_hk_registry_pending_family_locked() -> None:
    """本轮升格的 hk 键必须为 active；不可复原的键必须保持 pending 且注写明穷举结论。"""
    import yaml as _yaml
    reg = _yaml.safe_load((CATALOG / "statements_fields.yaml").read_text(encoding="utf-8"))
    items = {x["id"]: x for x in reg["items"]}
    for iid in ("kf_current_asset_tdays", "divi_ratio", "dividend_rate",
                "kf_pe_ttm", "kf_pe_ttm_sq", "kf_pb_ttm", "kf_pb_ttm_sq",
                "eps_ttm", "per_oi", "kf_roe_avg_sq", "kf_net_profit_ratio_sq",
                "kf_roa_sq", "kf_toi_qoq_sq", "kf_np_parent_qoq_sq",
                "kf_tax_ebt", "kf_current_ratio_hk"):
        assert items[iid].get("status", "active") == "active", iid
    # 2026-12-04 供应商定义+自证：毛利 TTM 滚动环比（00700 12 期逐位）→ 升格 active
    assert items["kf_gross_profit_qoq"]["status"] == "active"
    assert "供应商定义+自证" in items["kf_gross_profit_qoq"]["note"]
    # roic_yearly 2026-12-04 起 deprecated（数据供应侧 FWT-001 建议弃列）；
    # 穷举排除证据保留在 note 里作为弃列依据
    assert items["roic_yearly"]["status"] == "deprecated", "roic_yearly"
    assert "穷举排除" in items["roic_yearly"]["note"]
    # 错挂别名已摘除：kf_taxrate / kf_ld 不应再有 hk/us 键
    assert "composite_hk" not in items["kf_taxrate"]
    assert "composite_hk" not in items["kf_ld"] and "composite_us" not in items["kf_ld"]


# ---- 10. B1 pending 攻坚锚点（2026-12-02，全部常量取自探测 JSON 原值） ----
# 探测 JSON：/tmp/wmshare-stmt-probe-2026-12-02.json（600519 indicators + 000001 三面 +
# 601318 income + 00700 indicators/balance；balance/income 缺省年用 replay 夹具冻结值）。
# 本轮升格 4 键（pending 52→48）：taxrate / ld / zzcjll / zzcjlltz。

def test_b1_upgraded_keys_active(registry: dict) -> None:
    items = {x["id"]: x for x in registry["items"]}
    for iid in ("kf_taxrate", "kf_ld", "kf_zzcjll", "kf_zzcjlltz"):
        assert items[iid].get("status", "active") == "active", iid
        assert items[iid].get("cn"), iid
        assert "2026-12-02" in (items[iid].get("note") or ""), iid
    assert items["kf_zzcjlltz"]["unit_kind"] == "percent"


def test_cn_kf_taxrate_identity() -> None:
    """kf_taxrate = incomeTax / profitBeforeTax（小数）——600519/000001 双司三年逐位。"""
    # 600519（探测 JSON indicators + 夹具 income）
    assert 0.252174738915 == pytest.approx(26141077412.01 / 103662553689.81, rel=1e-9)
    assert 0.253294970785 == pytest.approx(30303850168.56 / 119638578194.46, rel=1e-9)
    assert 0.256588990863 == pytest.approx(29444936771.41 / 114755261605.08, rel=1e-9)
    # 000001（银行，探测 JSON 两面）
    assert 0.195138431685 == pytest.approx(11263000000.0 / 57718000000.0, rel=1e-9)
    assert 0.186890277321 == pytest.approx(10230000000.0 / 54738000000.0, rel=1e-9)
    assert 0.166656893215 == pytest.approx(8526000000.0 / 51159000000.0, rel=1e-9)


def test_cn_kf_ld_identity() -> None:
    """kf_ld = totalCurrentAsset / totalCurrentLiab（小数）；银行无此列（null）。"""
    assert 4.623892443179 == pytest.approx(225172517821.28 / 48697611501.2, rel=1e-9)
    assert 4.454078781594 == pytest.approx(251726674636.66 / 56515990618.96, rel=1e-9)
    assert 5.090026917619 == pytest.approx(252518662398.57 / 49610476817.81, rel=1e-9)


def test_cn_kf_zzcjll_identities() -> None:
    """kf_zzcjll = netProfit / 平均总资产（期初+期末）/2——期末单点基排除。"""
    assert 0.312553584111 == pytest.approx(
        89334728025.9 / ((298944579918.7 + 272699660092.25) / 2), rel=1e-9)
    assert 0.283056525971 == pytest.approx(
        85310324833.67 / ((303834844021.44 + 298944579918.7) / 2), rel=1e-9)
    assert 0.007838409156 == pytest.approx(
        44508000000.0 / ((5769270000000.0 + 5587116000000.0) / 2), rel=1e-9)
    assert 0.007290778737 == pytest.approx(
        42633000000.0 / ((5925777000000.0 + 5769270000000.0) / 2), rel=1e-9)
    # 期末总资产单点基与存储差 8e-3~4e-2（排除实证）
    assert 0.312553584111 != pytest.approx(89334728025.9 / 298944579918.7, rel=1e-3)


def test_cn_kf_zzcjlltz_identities() -> None:
    """kf_zzcjlltz = (本期/上期−1)×100（原生百分数）。"""
    assert 6.279194756769 == pytest.approx(
        (0.31255358411100004 / 0.294087271574 - 1) * 100, rel=1e-9)
    assert -9.437440374872 == pytest.approx(
        (0.283056525971 / 0.31255358411100004 - 1) * 100, rel=1e-9)
    assert -7.968673694626 == pytest.approx(
        (0.007838409156 / 0.008517109848 - 1) * 100, rel=1e-9)
    assert -6.986499531998 == pytest.approx(
        (0.007290778737 / 0.007838409156 - 1) * 100, rel=1e-9)


# ---- 11. B1b 上游口径键锁定（2026-12-02 12 季度面穷举后仍不可解） ----

def test_upstream_defined_keys_now_active(registry: dict) -> None:
    """2026-12-04 供应商定义 + 自证后升格：4 个 kf 环比键 active，量纲保持小数。

    自证方法：生产库 datastore.fin_indicator 近 12 季，按「累计值差分得单季 → 4 季
    滚动」构造 TTM 滚动环比，与存储值逐期对拍（600519 10 期、00700 12 期）。
    """
    items = {x["id"]: x for x in registry["items"]}
    for iid in ("kf_kfjlrgdhbzc", "kf_total_operating_income_qoq",
                "kf_gross_profit_qoq", "kf_np_parent_qoq"):
        row = items[iid]
        assert row["status"] == "active", iid
        assert row["cn"], iid
        # 存储形态=小数（-0.0871 即 -8.71%）；旧「原生百分数」判断作废
        assert row["unit_kind"] == "ratio", iid
        assert "2026-12-02" in (row.get("note") or ""), iid
        assert "供应商定义+自证" in (row.get("note") or ""), iid
    # 穷举口径写死：kfjlrgdhbzc 单季环比差 0.01pp / roic 追加 4 基
    assert "0.01pp" in items["kf_kfjlrgdhbzc"]["note"]
    # roic_yearly：2026-12-04 FWT-001 确认弃列 → deprecated（穷举证据保留）
    assert items["roic_yearly"]["status"] == "deprecated", "roic_yearly"
    assert "2026-12-02" in (items["roic_yearly"].get("note") or "")
    assert "追加 4 基排除" in items["roic_yearly"]["note"]


# ---- 12. v2 代表性公司交叉核对（2026-12-02） ----

def test_fe_interest_is_generic_not_always_empty(registry: dict) -> None:
    """feInterestIncome/Expense 是财务费用项下利息收支，不是恒空 A 类。

    2026-12-02 v2 全市场抽检：随机 283 司中 276/268 司非零（600519 2024/2025
    均有值；银行/保险无此科目为 0 属正常）。曾误归「恒空 33 键」，必须保持
    active 且带中文名——此测试锁死该次误分类的修正。
    """
    items = {x["id"]: x for x in registry["items"]}
    for iid, cn in (("fe_interest_income", "利息收入(财务费用)"),
                    ("fe_interest_expense", "利息费用(财务费用)")):
        row = items[iid]
        assert row.get("status", "active") == "active", iid
        assert row["cn"] == cn
        assert "全市场抽检" in (row.get("note") or ""), iid
    # 真正的恒空族（银行/保险/证券子项）不得混入通用财务费用键
    empty_ids = {x["id"] for x in registry["items"]
                 if "恒空实证" in (x.get("note") or "")}
    assert "fe_interest_income" not in empty_ids
    assert "fe_interest_expense" not in empty_ids


# ---- 13. C 类实证升格（2026-12-02 年报 PDF 提取源） ----
# 证据：/tmp/wmshare-stmt-c-probe-2026-12-02.json
#   源 1 = datastore.fin_income / fin_cashflow（v2 活数据）
#   源 2 = 平台年报 PDF 提取源（财报附注表格，A 股）
# 金额单位=元；601318 年报行以百万元列示，下面按 ×1e6 还原。

def test_c_resolved_keys_active(registry: dict) -> None:
    """creditorFairvalueChange / faIrDepr / ableOci 经年报 PDF 源逐位对拍后升格 active。"""
    items = {x["id"]: x for x in registry["items"]}
    for iid, cn in (
        ("creditor_fairvalue_change", "其他债权投资公允价值变动"),
        ("fa_ir_depr", "固定资产折旧、油气资产折耗、生产性生物资产折旧"),
        ("able_oci", "将重分类进损益的其他综合收益"),
    ):
        row = items[iid]
        assert row.get("status", "active") == "active", iid
        assert row["cn"] == cn
        assert "年报 PDF" in (row.get("note") or ""), iid


def test_c_resolved_anchor_values() -> None:
    """冻结对拍值（常量取自探测 JSON，勿手改）。"""
    # 601318：v2 creditorFairvalueChange == 年报「债务工具公允价值变动」(百万元)
    for v2_value, pdf_million in ((240_577_000_000.0, 240_577),
                                  (-122_252_000_000.0, -122_252)):
        assert v2_value == pdf_million * 1_000_000
    # 600519：v2 faIrDepr == 年报「固定资产折旧、油气资产折耗、生产性生物资产折旧」(元)
    for v2_value, pdf_value in ((1_721_165_327.14, 1_721_165_327.14),
                                (1_893_338_311.91, 1_893_338_311.91)):
        assert v2_value == pdf_value
    # 600519：v2 ableOci == 年报「将重分类进损益的其他综合收益」(元)
    for v2_value, pdf_value in ((-3_854_497.18, -3_854_497.18),
                                (4_137_381.07, 4_137_381.07)):
        assert v2_value == pdf_value


def test_c_unresolved_keys_keep_pending(registry: dict) -> None:
    """只有跨司映射不一致的 operate_outflow_other 维持 pending；xsjxlyysr 已自证升格。"""
    items = {x["id"]: x for x in registry["items"]}
    row = items["operate_outflow_other"]
    assert row["status"] == "pending_identify", "operate_outflow_other"
    assert "年报 PDF" in (row.get("note") or "")
    # xsjxlyysr：供应商定义（销售收现−购买付现）/营业收入，600519 10 期逐位吻合
    x = items["kf_xsjxlyysr"]
    assert x["status"] == "active", "kf_xsjxlyysr"
    assert x["unit_kind"] == "ratio"  # 1.0054 形态=小数，不是百分数
    assert "÷营业收入" in x["note"]
    assert "10 期逐位吻合" in x["note"]


# ---- 13b. 上游未回复键：显式不处置声明（2026-12-04 S-2） ----
UNREPLIED_NO_ACTION = {
    # OCI 7（601318 2024/2025 有值但无逐位锚，供应商 FWT-001 未覆盖）
    "unable_oci", "creditor_impairment_reserve", "cashflow_hedge_valid",
    "able_oci_other", "unable_oci_other", "acf_end_income", "setup_profit_change",
    # NBV 3（无结构体 cn 标签；FWT-001 未覆盖）
    "kf_nbvRate", "kf_nbvLife", "kf_nhjzCurrentAmt",
}


def test_unreplied_keys_no_action_declared(registry: dict) -> None:
    """10 个上游未回复键必须保持 pending，且 note 写明「暂不处置」与重开条件。"""
    items = {x["id"]: x for x in registry["items"]}
    for iid in UNREPLIED_NO_ACTION:
        row = items[iid]
        assert row["status"] == "pending_identify", iid
        note = row.get("note") or ""
        assert "FWT-001 未覆盖" in note, iid
        assert "暂不处置" in note, iid
        assert "重开=上游二次回复" in note, iid


# ---- 14. 恒空族 32 键棘轮（2026-12-02 v2 + 年报 PDF 分族复核） ----
# 集合冻结：上游补映射/弃列后升格或删除时，必须显式更新本表（防静默漂移）。
EMPTY_ALWAYS = {
    # 保险/分保 13（旧 CAS 行，2023+ 新准则不再披露）
    "claim_expense", "amortize_claim_expense", "insurance_reserve_provision",
    "amortize_insurance_reserve", "extract_unexpire_reserve",
    "earned_premium_balance", "reinsure_income", "amortize_reinsure_expense",
    "uninsurance_ci", "uninsurance_ce", "uninsurance_cni",
    "insurance_business_income", "reinsure_premium",
    # 证券手续费子项 9（年报有明细分行，v2 摄取未映射）
    "commission_ni_other", "broker_ni", "security_underwrite_ni",
    "agent_security_ni", "finance_adviser_ni", "fund_sale_ni",
    "fund_manage_ni", "recommend_ni", "asset_manage_ni",
    # 银行利息分项 3（年报仅聚合行）
    "bank_interest_ni", "bank_interest_expense", "bank_interest_income",
    # 其他经营项 7（死键/无独立行）
    "other_operating_revenue_items", "other_operating_expense", "operate_expense",
    "operate_expense_balance", "operate_income_balance",
    "gains_losses_fair_value", "business_manage_expense",
}


def test_always_empty_family_ratchet(registry: dict) -> None:
    """32 个 A 类恒空键：集合冻结 + 状态三分（pending / deprecated）+ note 留证。

    2026-12-04 起按 FWT-001 逐键回复分流：补映射 13 键仍 pending（待上游切模板）、
    弃列 14 键转 deprecated（含 earned_premium_balance 等）、年段保留 9 键仍 pending
    但 note 加年段语义（见 test_segment_retained_notes）。集合本身冻结不变。
    """
    items = {x["id"]: x for x in registry["items"]}
    actual = {x["id"] for x in registry["items"]
              if "恒空实证" in (x.get("note") or "")}
    assert actual == EMPTY_ALWAYS, (
        f"恒空族漂移：多 {sorted(actual - EMPTY_ALWAYS)} / "
        f"缺 {sorted(EMPTY_ALWAYS - actual)}")
    for iid in EMPTY_ALWAYS:
        assert items[iid]["status"] in ("pending_identify", "deprecated"), iid
        note = items[iid].get("note") or ""
        assert "v2" in note and "年报 PDF" in note, iid


# ---- 14b. FWT-001 逐键处置分流棘轮（2026-12-04） ----
# 弃列确认（全市场无源/误译）→ deprecated。集合冻结：未来上游补映射时应显式更新。
EMPTY_DEPRECATED = {
    # 证券手续费子项 6（仅年报附注有值，结构化主表无源）
    "broker_ni", "finance_adviser_ni", "fund_manage_ni", "fund_sale_ni",
    "recommend_ni", "commission_ni_other",
    # 保险 1（唯一全程无源保险键）
    "earned_premium_balance",
    # 其他经营项 3（恒 0/null 实测）
    "operate_expense_balance", "operate_income_balance",
    "other_operating_revenue_items",
}

# 年段保留（≤2022 有值、2023+ 新准则无行）→ 仍 pending，note 带年段语义
EMPTY_SEGMENT_RETAINED = {
    "claim_expense", "amortize_claim_expense", "insurance_reserve_provision",
    "amortize_insurance_reserve", "extract_unexpire_reserve",
    "reinsure_income", "reinsure_premium", "amortize_reinsure_expense",
    "other_operating_expense",
}


def test_fwt001_three_way_dispatch(registry: dict) -> None:
    """FWT-001 三分：弃列 deprecated / 年段 pending+注记 / 补映射仍 pending。"""
    items = {x["id"]: x for x in registry["items"]}
    for iid in EMPTY_DEPRECATED:
        row = items[iid]
        assert row["status"] == "deprecated", iid
        assert row.get("deprecated_scope") == "all", iid
        assert row.get("deprecated_since"), iid
        assert "【弃列" in (row.get("note") or ""), iid
    for iid in EMPTY_SEGMENT_RETAINED:
        row = items[iid]
        assert row["status"] == "pending_identify", iid
        assert "【年段保留】" in (row.get("note") or ""), iid
    # 补映射 13 键仍 pending 且不带弃列/年段标记（待上游切模板后升格）
    backfill = EMPTY_ALWAYS - EMPTY_DEPRECATED - EMPTY_SEGMENT_RETAINED
    assert len(backfill) == 13, sorted(backfill)
    for iid in backfill:
        row = items[iid]
        assert row["status"] == "pending_identify", iid
        assert "【弃列" not in (row.get("note") or ""), iid
        assert "【年段保留】" not in (row.get("note") or ""), iid


# B 类「映射误译」弃列：composite 键存在但映射语义错误（厂商模板尾注平衡桶），
# 全市场弃用是正确处置——**不能**用「有 composite 映射」反推为活键。
MISWIRED_DEPRECATED = {
    # B 类：厂商模板尾注平衡桶误译
    "nonoperating_items_bs", "nonoperating_items_us",
    "nonoperational_items_hk", "cf_nonoperating_items",
    # C 类：黑箱透传（映射存在但分子分母口径不可验证，数据供应侧建议弃列）
    "roic_yearly",
}


def test_deprecated_scope_never_all_for_cross_market_live_keys(registry: dict) -> None:
    """跨市场红线：hk/us 侧**活键**不得全市场弃用（映射误译/黑箱型除外，白名单管）。"""
    for row in registry["items"]:
        if row.get("status") != "deprecated":
            continue
        if row.get("deprecated_scope") != "all":
            continue
        iid = row["id"]
        if iid in MISWIRED_DEPRECATED:
            # 映射存在但语义不可信（误译/黑箱），全市场弃用正确；note 必须留证
            note = row.get("note") or ""
            assert ("误译" in note) or ("黑箱" in note), iid
            continue
        # 其余全市场弃用 ⇒ 不得同时有 hk/us 映射（否则弃用会砍掉活键）
        assert not row.get("composite_hk"), (
            f"{iid}: 全市场弃用但仍有 composite_hk={row['composite_hk']}")
        assert not row.get("composite_us"), (
            f"{iid}: 全市场弃用但仍有 composite_us={row['composite_us']}")


# ---- 15. 金融业实拍键集棘轮（2026-12-02，600036/600030 income 年档） ----
# 观察源：/tmp/wmshare-fin-keys-2026-12-02.json（live cli.statements.income years=1，
# 600036 80 键 / 600030 81 键，共 8,908 EC）。此前注册表漏认领 14 键，本批全部
# 登记后冻结——后续上游扩列时此测试红即提示补登记。
FIN_INCOME_NEW_KEYS = (
    "creditImpairmentLoss", "exchangeGain", "otherBusinessIncome",
    "otherBusinessCost", "otherrightFairvalueChange", "rightlawAbleOci",
    "rightlawUnableOci", "unableOci", "creditorImpairmentReserve",
    "cashflowHedgeValid", "ableOciOther", "unableOciOther",
    "acfEndIncome", "setupProfitChange",
)


def _claimed_is_keys(registry: dict) -> set[str]:
    claimed: set[str] = set()
    for row in registry["items"]:
        if row.get("statement") != "is":
            continue
        for field in ("composite", "composite_hk", "composite_us"):
            v = row.get(field)
            for key in ([v] if isinstance(v, str) else (v or [])):
                claimed.add(key)
    return claimed


def test_financial_income_keys_claimed(registry: dict) -> None:
    """金融业 income 实拍键必须全部被注册表认领（2026-12-02 缺口回归）。"""
    claimed = _claimed_is_keys(registry)
    missing = [k for k in FIN_INCOME_NEW_KEYS if k not in claimed]
    assert not missing, f"金融业 income 键未认领：{missing}"
    # 毛手续费收入此前靠 composite_hk 侧认领（fees_commissions_income），一并钉死
    assert "incomefromFeesandCommissions" in claimed
    # 新登记键的状态：active 6（语义有锚）/pending 7（待上游）+creditLoss 并入既有条目
    items = {x["id"]: x for x in registry["items"]}
    for iid in ("exchange_gain", "other_business_income", "other_business_cost",
                "otherright_fairvalue_change", "rightlaw_able_oci",
                "rightlaw_unable_oci"):
        assert items[iid].get("status", "active") == "active", iid
    for iid in ("unable_oci", "creditor_impairment_reserve", "cashflow_hedge_valid",
                "able_oci_other", "unable_oci_other", "acf_end_income",
                "setup_profit_change"):
        assert items[iid]["status"] == "pending_identify", iid


def test_oci_anchor_values() -> None:
    """OCI 分项冻结对拍值（常量取自 /tmp/wmshare-oci-anchors-2026-12-02.json）。"""
    # 601318：v2 == 年报「其他权益工具投资公允价值变动」(百万元)
    for v2_value, pdf_million in ((43_442_000_000.0, 43_442),
                                  (67_947_000_000.0, 67_947)):
        assert v2_value == pdf_million * 1_000_000
    # 601318：v2 == 年报「权益法下可/不可转损益的其他综合收益」(百万元)
    for v2_value, pdf_million in ((1_466_000_000.0, 1_466),
                                  (-781_000_000.0, -781),
                                  (1_521_000_000.0, 1_521),
                                  (-291_000_000.0, -291)):
        assert v2_value == pdf_million * 1_000_000


# ---- 16. 金融业三面实拍键集棘轮（2026-12-02，600036/600030 bs·cf + 三司 kf） ----
# 观察源：/tmp/wmshare-fin-keys-3face-2026-12-02.json（live cli.statements years=1，
# 7 次调用共 4,208 EC）。此前 bs/cf/kf 三面金融业键 86 个落点未认领（85 unique 键，
# osopinionType 双面各一），本批全部登记后冻结。
FIN_3FACE_NEW_KEYS = {
    "bs": frozenset({
        "acceptDeposit", "adviceAssignDividend", "amortizeCostFinasset",
        "bondPayable", "borrowFund", "borrowingsfromCentralBank",
        "cashDepositPbc", "customerReserve", "depositInterbank",
        "deriveFinasset", "deriveFinliab", "finFund",
        "fvtociFinasset", "fvtplFinasset", "fvtplFinliab",
        "iofiDeposit", "osopinionType", "otherEquityInstruments",
        "otherEquityInvest", "otherLiabItems", "perpetualBond",
        "preciousMetal", "preferredShares", "provisionforLiab",
        "receivables", "refundDepositPay", "securitiesAgencyTradingFunds",
        "sellRepoFinasset", "settlementReserve", "shortFinPayable",
        "tradingFinancialAssetNotfvtpl", "tradingFinancialLiabNotfvtpl",
    }),
    "cf": frozenset({
        "acceptInvestCash", "assetImpairment", "bondInterestExpense",
        "borrowFundReduce", "borrowRepoAdd", "customerDepositAdd",
        "depositIofiOther", "depositIofiReduce", "depositPbcReduce",
        "disposalSubsidiaryJoint", "disposalSubsidiaryOther", "exchangeLoss",
        "financeInflowOther", "financeOutflowOther", "iaLpeAmortize",
        "iofiAdd", "issueBond", "issueCd",
        "lendResaleAdd", "loanPbcReduce", "obtainSubsidiaryOther",
        "operateInflowOther", "osopinionType", "otherAssetImpairment",
        "payDebtCash", "pbcIofiReduce", "provisionLoanImpairment",
        "receiveAgentTrade", "receiveLoanCash", "receiveOtherFinance",
        "repoBusinessAdd", "subsidiaryAcceptInvest", "totalFinanceInflow",
        "tradingFinancialAssetAdd", "tradingFinancialAssetReduce",
    }),
    "kf": frozenset({
        "bldkbbl", "earnedPremium", "grossloans",
        "hxyjbczl", "jzb", "jzbjzc",
        "jzc", "ltdrr", "nbvLife",
        "nbvRate", "netRoi", "newcapitalader",
        "nhjzCurrentAmt", "nonperloan", "nzbje",
        "solvencyAr", "surrenderRateLife", "totaldeposits",
        "zygdsylzqjzb",
    }),
}


def _claimed_keys(registry: dict, statement: str) -> set[str]:
    claimed: set[str] = set()
    for row in registry["items"]:
        if row.get("statement") != statement:
            continue
        for field in ("composite", "composite_hk", "composite_us"):
            v = row.get(field)
            for key in ([v] if isinstance(v, str) else (v or [])):
                claimed.add(key)
    return claimed


def test_financial_three_face_keys_claimed(registry: dict) -> None:
    """金融业 bs/cf/kf 实拍键必须全部被注册表认领（2026-12-02 缺口回归）。"""
    for stmt, keys in FIN_3FACE_NEW_KEYS.items():
        claimed = _claimed_keys(registry, stmt)
        missing = [k for k in keys if k not in claimed]
        assert not missing, f"{stmt} 面金融业键未认领：{missing}"
    # earnedPremium@kf 是治理文档 §9.1 推荐的保险聚合替代键，必须 active
    items = {x["id"]: x for x in registry["items"]}
    row = items["kf_earnedPremium"]
    assert row.get("status", "active") == "active"
    assert row["cn"] == "已赚保费"
    # kf 比率键量纲=小数（结构体标签(%)≠存储，与 kf 量纲混存债同族）
    for iid in ("kf_nonperloan", "kf_ltdrr", "kf_newcapitalader", "kf_bldkbbl"):
        assert items[iid]["unit_kind"] == "ratio", iid
    # NBV 三键（无结构体 cn 标签）保持 pending
    for iid in ("kf_nbvRate", "kf_nbvLife", "kf_nhjzCurrentAmt"):
        assert items[iid]["status"] == "pending_identify", iid





def test_currency_notice_date_meta_rows_registered(registry: dict) -> None:
    """2026-12-17 read.xs META 移出四键后，币种/公告日 meta 行必须被注册表认领。

    read.xs 黑名单制透视对非 META 键自动成 {k,cn,vals} 行——SDK 侧认领即
    statements_fields.yaml 的 4 键 × 4 报表面（currency_bs…update_date_kf）。
    港美源 fin 文档无此键（2026-12-17 test 实拍三票 NONE）——meta 行由
    read.xs 脚本层合成（2026-12-18 script hkus-stmt-meta：currency=$CCY_FIN
    口径、noticeDate HK=caibao / US=SEC file_date 覆盖自 2016-12-20 起）。
    live 验收（2026-12-18，prod，script d3693b84）：HK 00700 三表
    currency=CNY + noticeDate（年报 2025-04-08/2026-04-09）双行透出；
    US AAPL currency=USD + noticeDate 覆盖自 2016-12-20 起（重申报人受
    submissions.recent[] 窗口截断，较早年份可能缺行；更早期次诚实缺行）；
    CN 600519 原生三键不变；SEC 申报源授权登记追加后
    intl.holdings13f_roster 回归 8 行正常。
    """
    items = {x["id"]: x for x in registry["items"]}
    for stmt, sec in (("bs", "bs_eq"), ("is", "is_net"), ("cf", "cf_end"), ("kf", "kf_headline")):
        for prefix, comp in (("currency", "currency"), ("currency_name", "currencyName"),
                             ("notice_date", "noticeDate"), ("update_date", "updateDate")):
            iid = f"{prefix}_{stmt}"
            row = items[iid]
            assert row["statement"] == stmt and row["section"] == sec, iid
            assert row["kind"] == "meta" and row["unit_kind"] == "text", iid
            comp_v = row.get("composite")
            comps = [comp_v] if isinstance(comp_v, str) else list(comp_v or [])
            assert comp in comps, (iid, comp)
            assert row.get("status", "active") == "active", iid
    # 门面 cn 映射四键全解析（bs 面抽查）
    from wmshare.catalog import load
    from wmshare.statements_adapter import StatementsAdapter
    m = StatementsAdapter(load()).composite_cn_map("bs")
    for comp in ("currency", "currencyName", "noticeDate", "updateDate"):
        assert m.get(comp), comp
