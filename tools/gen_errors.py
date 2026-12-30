#!/usr/bin/env python3
"""生成 docs/ERRORS.md：异常层级 + 错误码字典（源码扫描驱动，防手写漂移）。

来源：
- 异常类层级：`wmshare/errors.py` 的类定义与 docstring 首行；
- 客户端 code：扫描 `src/wmshare/**/*.py` 的 ``code="..."`` 字面量；
- 服务端配额码：`wmshare.errors.QUOTA_CODES`；
- 保留码：`RESERVED`（源码已不存在、不再触发，为兼容旧程序保留登记）。

每个 code 必须在 `MEANINGS` 中有登记（含义/可重试/处理建议）；源码新增 code 而未
登记时生成器直接失败——迫使文档与实现同批更新。`MEANINGS` 里登记了源码中已不
存在的 code 同样失败：要么是手滑，要么该功能已下线——后者改登记到 `RESERVED`。

Usage:
  python3 tools/gen_errors.py          # write docs/ERRORS.md
  python3 tools/gen_errors.py --check  # exit 1 on drift
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src" / "wmshare"
OUT = REPO / "docs" / "ERRORS.md"

sys.path.insert(0, str(REPO / "src"))
from wmshare.errors import QUOTA_CODES  # noqa: E402

CATEGORIES: list[tuple[str, str]] = [
    ("params", "参数与调用"),
    ("catalog", "目录与契约"),
    ("data", "数据与守护"),
    ("env", "环境与凭证"),
    ("quota", "配额与限流"),
    ("batch", "批量"),
    ("stream", "订阅"),
]

# code -> (category, 含义, 可重试, 处理建议)
MEANINGS: dict[str, tuple[str, str, str, str]] = {
    # 参数与调用
    "params": ("params", "参数名/类型/取值不合法（含 `_fields` 未知字段）", "否",
               "按消息修正参数；`_fields` 可用字段见报错列表"),
    "range": ("params", "日期/条数超出允许区间（如区间上限 5 年）", "否",
              "缩小窗口或分批；起止日期需成对提供"),
    "limit": ("params", "客户端 `max_limit` 或单次请求体积超限", "否",
              "用 `batch_all()` 分批，或 `Client(max_limit=None)` 显式放开"),
    "window": ("params", "窗口参数不合法（如 `window`/`n` 越界）", "否", "按文档取值域修正"),
    "freq": ("params", "频率参数不被该数据面支持（如指数周/月 K）", "否",
             "改用日频后自行重采样"),
    "symbol": ("params", "标的代码不合法或无法归一", "否", "检查代码格式与市场"),
    "symbols": ("params", "批量标的集合不合法（空集/重复/跨市场混批）", "否",
                "同市场分批调用"),
    "market": ("params", "市场参数不合法（只支持 cn/hk/us）", "否", "按市场分别建 Client"),
    "metric": ("params", "指标码不存在或不可用", "否",
               "`cat.search` / `cat.function` 先查目录"),
    "metric_not_materialized": ("params",
                                "指标码在目录内但未物化进选股索引（发出会全市场扫描照计费且恒 count=0）",
                                "否",
                                "逐票 `indicator.get`、换对应域接口，或走维护者物化流程"),
    "scope_index": ("params", "index 会话码在股票会话不可调用（服务端 undefine 400）", "否",
                    "经指数门面（`cli.index.trend` 等）消费，或换个股口径码"),
    "scope_syms": ("params", "syms 会话码（行业聚合公式引用 syms 游标）在股票会话不可调用（服务端 undefine 400）", "否",
                   "经行业面消费（`cli.sw.valuation`，pe/pb/ps/pcf 口径 dict 含 median；限 CN），或换个股口径码"),
    "units": ("params", "单位选项不合法（只支持 base/native）", "否", "改用默认 base 或 native"),
    "unit": ("params", "单位声明与台账不一致", "否", "按 `units.yaml` 修正声明"),
    "function": ("params", "目录函数不存在或签名不匹配", "否", "用 `cat.function` 核对"),
    # 重叠收缩移除指引桩（COMPATIBILITY §3.5）：接口在 MINOR 直接移除后，
    # 同名门面方法保留「移除指引桩」，调用即抛本码并给出替代写法
    "removed": ("params", "接口已移除（重叠收缩，消息带替代写法）", "否",
                "按报错消息改用替代写法（迁移表见 docs/COMPATIBILITY.md §4）"),
    "domain": ("params", "数据域不存在", "否", "用 `cat.domains` 核对"),
    "check": ("params", "目录 `checks` 声明非法（未注册的检查器）", "否", "登记检查器后再声明"),
    "schema": ("params", "目录 schema 校验失败", "否", "按 `validate_catalog` 报错修正"),
    "shape": ("params", "返回形状声明与 inventory 不一致", "否", "重跑 extractor 生成 inventory"),
    "taxonomy": ("params", "指标分类 sidecar 与 metrics.json 不一致", "否",
                 "重跑 `extract_metric_taxonomy.py`"),
    "group": ("params", "参数分组不合法", "否", "按函数签名传参"),
    "eval": ("params", "XS 求值表达式构造失败", "否", "检查参数名/字面量转义"),
    "dataframe": ("params", "结果形态无法转 DataFrame", "否", "改用 `_raw=True` 取原始行"),
    "ec_budget": ("quota", "本地 EC 预算保护触发（未发请求）", "否",
                  "调大预算或缩小请求；先 `cli.cost_estimate` 估算"),
    "rate_limited": ("quota", "服务端限流（HTTP 429，按请求次数）", "是",
                     "按 `retry_after`/`Retry-After` 退避；减少请求次数（batch_all/批量原生）"),
    # 免注册访问（Client.from_env 未配置凭证）的终态拒绝：SDK 不重试
    "ip_rate_limited": ("quota", "免注册访问：来源网络的请求次数到顶（HTTP 429，IP_RATE_LIMITED）",
                        "是", "按小时计，稍后重试；批量取数减少请求次数；需要稳定频次请配置凭证"),
    "pool_unavailable": ("quota", "免注册访问：服务端暂停了免注册额度（HTTP 429，APP_SUSPENDED）",
                         "是", "稍后重试；需要稳定额度请配置凭证"),
    # 目录与契约
    "catalog_dir": ("catalog", "随包目录缺失或不可读", "否", "重装 wheel / 检查安装完整性"),
    # 数据与守护
    "invariant": ("data", "关系不变量校验失败（量价/单位量级疑似漂移）", "否",
                  "核对换算声明；逃生口 `_raw=True` / `_units=\"native\"`"),
    "response": ("data", "上游响应形态异常（非预期 JSON/结构）", "是",
                 "重试一次；持续失败贴原始响应反馈"),
    "statements": ("data", "平台 statements 封装返回错误（参数或数据不可用）", "否",
                    "检查 symbol/期数与市场；按返回 error 修正"),
    # 环境与凭证
    "config": ("env", "客户端构造参数或凭证配置错误", "否", "按消息修正配置"),
    "credential_mode": ("env", "凭证文件权限过宽且开启严格模式", "否", "`chmod 600` 后重试"),
    "oauth": ("env", "OAuth 取 token 失败", "是", "检查 client_id/secret；瞬时失败可重试"),
    "oauth_response": ("env", "OAuth 响应结构异常", "是", "重试；持续失败检查网关版本"),
    "endpoint_unavailable": ("env", "端点不可达或非官方主机未放行", "否",
                             "用官方端点；自定义主机需 `allow_custom_host=True`"),
    "ip_banned": ("env", "免注册访问：来源网络被禁止免注册访问（HTTP 403，IP_BANNED）", "否",
                  "配置自有应用凭证后不受此限制"),
    "network": ("env", "网络层失败（重试耗尽）", "是", "检查网络/代理后重试"),
    "index_not_found": ("env", "查询索引找不到（服务端 500；idx 或 INDEX_* 首参指向的 cache_key 不存在）", "否",
                        "删掉 idx 参数即用当前市场最新索引；换市场用 Client(market=...)；"
                        "确需指定须取 INDEX_KEYS() 返回值，勿手写 aStock/cnall/index.hs300 等短名"),
    "pandas": ("env", "缺少 pandas（DataFrame 默认路径依赖）", "否",
               "`pip install pandas`（>=1.5）"),
    # 成品出口（wmshare.export）
    "extra": ("env", "导出格式需要可选依赖（xlsx/png）", "否",
              "按消息安装：`pip install \"wmshare[excel]\"` 或 `\"wmshare[figures]\"`"),
    # 批量
    "batch": ("batch", "批量返回不是 MAP 或结构异常", "否", "小样本逐票排障定位（仅少量代码；勿大规模逐票重放）"),
    "batch_missing": ("batch", "批量返回缺少部分标的（服务端无对应行）", "否",
                      "核对代码有效性/停牌；准全市场捷径用 `truncated` 判断"),
    # 订阅
    "stream_reset": ("stream", "订阅进度超出服务端保留期", "否",
                     "`seek_oldest(market)` 后继续消费"),
    "stream_event": ("stream", "订阅事件结构异常", "是", "跳过并记录；持续失败反馈"),
    # MCP 网关专属（B2-4 登记：此前字面量扫描盲区——self.code 赋值与运行时兜底）
    "gateway_policy": ("params", "MCP 网关策略拒绝（低层方法/文件副作用路由）", "否",
                       "改用 wmshare_call(mode='api'/'catalog') 或 wmshare_batch；文件类路由用本地 SDK"),
    "credential_required": ("env", "缺少凭证（MCP 边界拒绝无凭证取数）", "否",
                            "wmshare-mcp setup 配置凭证，或设置 WMSHARE_CLIENT_ID/SECRET 后重试"),
    "visitor_ip_missing": ("env", "匿名 MCP 请求缺少网关注入的访客标识（不裸落公共池）", "否",
                           "从 /v1/mcp 入口访问，或登录 open.winmale.com/mcp 生成 MCP Token"),
    "auth": ("env", "凭证被服务端拒绝", "否",
             "核对 client_id/client_secret；wmshare_status 自检凭证状态"),
    "catalog": ("catalog", "目录函数不存在或合同缺失（MCP 错误信封回落码）", "否",
                "wmshare_search 查函数名；wmshare_contract 查参数合同"),
    "tool": ("params", "工具内部未预期错误（MCP 兜底码）", "否",
             "wmshare_status 检查配置后缩小请求范围重试；持续复现请附 target 与参数"),
    # client.py HTTP 错误映射兜底（B2-4 补登：`code=code or "x"` 关键字形态此前漏扫）
    "denied": ("env", "请求被拒（HTTP 401/403 兜底码，服务端未给细分码）", "否",
               "核对凭证有效性；应用被平台停用时到控制台核查"),
    "http": ("env", "HTTP 非 2xx（服务端未给细分码的兜底）", "是",
             "按 message 里的 status 退避重试；持续失败附状态码反馈"),
    "oauth_denied": ("env", "OAuth 授权被拒", "否",
                     "重新走授权流程；核对应用密钥与授权范围"),
    "policy_denied": ("env", "平台策略拒绝（应用停用/权限不足）", "否",
                      "开放平台控制台核对应用状态与权限；详情见 message"),
    "server": ("env", "服务端内部错误（5xx 兜底码）", "是",
               "稍后重试；持续失败附 request_id 反馈"),
}

# 服务端配额码（与网关 error registry 对齐；见 errors.QUOTA_CODES）
QUOTA_MEANINGS: dict[str, str] = {
    "EC_BALANCE_EXHAUSTED": "EC 钱包余额耗尽（周额度已空）",
    "DAILY_EC_CAP_EXCEEDED": "当日 EC 消耗到顶",
    "INSIGHT_CREDIT_EXHAUSTED": "洞察点数额度耗尽",
    "DAILY_INSIGHT_CREDIT_CAP_EXCEEDED": "当日洞察点数到顶",
}

# 保留码：源码里已不存在、不会再触发，但按兼容政策（docs/COMPATIBILITY.md §1，
# code 取值属公开面，移除只能在 MAJOR）在下一次 MAJOR 之前保留登记——旧程序里的
# `e.code == "anon_quota"` 分支不因文档先消失而失去依据。新增保留码须经 owner 拍板。
# code -> (起保留版本, 旧含义, 处理建议)
RESERVED: dict[str, tuple[str, str, str]] = {
    "anon_unavailable": ("3.3.0", "服务端未开放匿名试用（端点 404）",
                         "免注册入口改为 `Client.from_env()`（不再申领凭据）；长期使用请配置凭证"),
    "anon_quota": ("3.3.0", "匿名试用今日名额已满或本网络领取次数超限",
                   "免注册访问无发放名额；被拒时看 `ip_rate_limited` / `pool_unavailable`"),
    "anon_failed": ("3.3.0", "匿名凭据申领失败（其他 HTTP 错误）",
                    "免注册访问不申领凭据；取数失败按新 code 处理"),
    "anon_bad_response": ("3.3.0", "匿名凭据响应缺少 client_id/client_secret",
                          "免注册访问不申领凭据；取数失败按新 code 处理"),
    "credentials_missing": ("4.44.0", "托管 MCP 已支持匿名公共池；该凭据缺失错误不再触发",
                            "匿名直连 /v1/mcp 走公共池，需自有额度时携带 MCP Token"),
}

# 两段扫描（2026-11-27 B2-4 扩展；此前 self.code 赋值与 code or 兜底全漏登 ERRORS.md）：
#   CODE_RE     —— 传参/赋值形态 ``code="x"`` 与 ``self.code = "x"``（含空格赋值）。
#   FALLBACK_RE —— 运行时兜底形态 ``code or "x"``（\b 挡掉 ``error_code or`` 误报）。
# 两段都只认双引号：server.py docstring 里的 ``code='forex'`` 是 action 参数说明
# 而非错误码，放宽到单引号会误收。
CODE_RE = re.compile(r'\b(?:self\.)?code\s*=\s*"([a-z][a-z0-9_]*)"')
FALLBACK_RE = re.compile(r'\bcode\s+or\s+"([a-z][a-z0-9_]*)"')


def collect_codes() -> set[str]:
    codes: set[str] = set()
    for p in sorted(SRC.rglob("*.py")):
        text = p.read_text(encoding="utf-8", errors="ignore")
        codes.update(CODE_RE.findall(text))
        codes.update(FALLBACK_RE.findall(text))
    return codes


def build() -> str:
    codes = collect_codes()
    unknown = sorted(codes - set(MEANINGS) - set(RESERVED))
    stale = sorted(set(MEANINGS) - codes)
    if unknown:
        raise SystemExit(
            "gen_errors: 源码出现未登记的错误码，请补 MEANINGS：" + ", ".join(unknown))
    if stale:
        raise SystemExit(
            "gen_errors: MEANINGS 登记了源码中不存在的错误码，请清理：" + ", ".join(stale))
    revived = sorted(set(RESERVED) & codes)
    if revived:
        raise SystemExit(
            "gen_errors: 保留码重新出现在源码里，请从 RESERVED 移除并改回 MEANINGS：" + ", ".join(revived))

    out = [
        "# 错误码与异常处理",
        "",
        "本页由 `tools/gen_errors.py` 从源码扫描生成（禁止手改）：客户端 "
        "`code=\"...\"` 字面量 + 服务端配额码 + 保留码。异常层级见 "
        "[`src/wmshare/errors.py`](../src/wmshare/errors.py)。",
        "",
        "## 1. 异常层级",
        "",
        "| 异常 | 父类 | 典型触发 | 可重试 |",
        "|---|---|---|---|",
        "| `WmshareError` | `RuntimeError` | 全部 SDK 异常的基类（带 `code`/`status`） | — |",
        "| `AuthError` | `WmshareError` | 凭证缺失/无效/被拒（400/401/403） | 否 |",
        "| `UsageError` | `WmshareError` | 调用方式/参数错误 | 否 |",
        "| `LimitError` | `WmshareError` | 体积/窗口超限；服务端限流 429 | 视 `code`（`rate_limited` 可重试） |",
        "| `QuotaError` | `LimitError` | 配额耗尽（周钱包/当日额度/洞察点数） | **否**（重试无效） |",
        "| `TransportError` | `WmshareError` | 连接/超时（重试耗尽） | 是 |",
        "| `ServerError` | `WmshareError` | 服务端 5xx | 是 |",
        "| `ApiError` | `WmshareError` | 业务错误（success=false / 其他 4xx） | 视 `status` |",
        "| `DataError` | `WmshareError` | 单位量级/关系不变量校验失败 | 否 |",
        "| `StreamResetError` | `WmshareError` | 订阅进度超出保留期 | 否（需重置进度） |",
        "| `CatalogError` | `WmshareError`, `KeyError` | 目录中不存在该函数/指标 | 否 |",
        "",
        "## 2. 错误码字典",
        "",
    ]
    for cat, title in CATEGORIES:
        rows = [(code, MEANINGS[code]) for code in sorted(MEANINGS)
                if MEANINGS[code][0] == cat]
        if not rows:
            continue
        out += [f"### {title}", "",
                "| `code` | 含义 | 可重试 | 处理建议 |", "|---|---|---|---|"]
        for code, (_cat, meaning, retry, action) in rows:
            out.append(f"| `{code}` | {meaning} | {retry} | {action} |")
        out.append("")

    out += [
        "## 3. 服务端配额码（`QuotaError.code`）",
        "",
        "| `code` | 含义 | 可重试 | 处理建议 |",
        "|---|---|---|---|",
    ]
    for code in sorted(QUOTA_CODES):
        meaning = QUOTA_MEANINGS.get(code, "配额类错误")
        out.append(f"| `{code}` | {meaning} | 否 | 换平台默认应用凭证 / 等周补 / 升级或充值 |")
    out += [
        "",
        "免注册访问（`Client.from_env()` 未配置凭证）下同样的码表示**共享的免注册额度**用完："
        "没有默认应用可换、也不参与周补，稍后再试或注册免费账号并配置凭证"
        "（看 `Client.auth_mode` 区分两种情况）。",
        "",
        "## 4. 处理范式",
        "",
        "```python",
        "import time",
        "",
        "from wmshare import DataError, LimitError, QuotaError",
        "from wmshare.errors import ServerError, TransportError",
        "",
        "try:",
        "    rows = cli.kline.bars(\"600519\", n=120)",
        "except QuotaError:            # 配额耗尽：重试无意义",
        "    ...",
        "except LimitError as e:       # 429 限流：按 retry_after 退避",
        "    time.sleep(getattr(e, \"retry_after\", 1.0) or 1.0)",
        "except (TransportError, ServerError):  # 瞬时故障：可重试",
        "    ...",
        "except DataError:             # 数据守护：先核对口径，勿盲目重试",
        "    ...",
        "```",
        "",
        "程序化分类优先看 `err.code`；`err.status` 仅作辅助（429/5xx 与重试策略相关）。",
        "",
    ]
    if RESERVED:
        out += [
            "## 5. 保留码（不再触发）",
            "",
            "以下 `code` 已不会触发（含义为其退役前的口径），仅为兼容旧程序的分支判断而"
            "保留登记；将在 5.0.0 移除（4.0.0 为历史基线重置，未含移除）。",
            "",
            "| `code` | 含义 | 起保留 | 处理建议 |",
            "|---|---|---|---|",
        ]
        for code in sorted(RESERVED):
            since, meaning, action = RESERVED[code]
            out.append(f"| `{code}` | {meaning} | {since} | {action} |")
        out.append("")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    body = build()
    if args.check:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != body:
            print("gen_errors drift: docs/ERRORS.md", file=sys.stderr)
            return 1
        print("gen_errors ok")
        return 0
    OUT.write_text(body, encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)} ({len(body)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
