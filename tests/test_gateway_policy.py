"""P0-B：MCP 网关策略、schema 可达性、数据溯源信封回归测试。"""
from __future__ import annotations

import ast
import asyncio
import re
from itertools import chain
from pathlib import Path
from typing import get_args

import pytest

pytest.importorskip("mcp")

from fake_client import fake_runtime  # noqa: E402

from wmshare.api import COMPOSITE_METHODS, FRIENDLY_INDEX  # noqa: E402
from wmshare.errors import LimitError  # noqa: E402
from wmshare.mcp import apis, core, tools  # noqa: E402
from wmshare.mcp.constants import MARKET_ACTIONS, TOOL_NAMES  # noqa: E402
from wmshare.mcp.core import MCPRuntime  # noqa: E402
from wmshare.mcp.server import MarketAction, build_server  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
_ALL_MARKET_ACTIONS = set(chain.from_iterable(MARKET_ACTIONS.values()))


# ---- B1：枚举可达性 ----

def test_market_action_literal_covers_every_registry_action():
    assert set(get_args(MarketAction)) == _ALL_MARKET_ACTIONS, (
        "MarketAction 与 MARKET_ACTIONS 漂移；补 Literal 只是修法之一，"
        "必须靠这条等量断言锁死")


@pytest.mark.parametrize("action", sorted(_ALL_MARKET_ACTIONS))
def test_every_registry_action_is_schema_reachable(action):
    from pydantic import TypeAdapter

    assert TypeAdapter(MarketAction).validate_python(action) == action


def test_tool_schema_enum_matches_registry():
    server = build_server(fake_runtime())

    async def schemas():
        listed = await server.list_tools()
        return {t.name: t.inputSchema for t in listed}

    facts = asyncio.run(schemas())
    assert set(facts["wmshare_market"]["properties"]["action"]["enum"]) == \
        _ALL_MARKET_ACTIONS


# ---- B2：LLM 直接读到的计数 ----

def test_no_stale_friendly_api_count_in_ai_surface():
    """正则锚定 route_count()，替代已失效的 stale 黑名单。"""
    total = apis.route_count()
    scanned = [
        REPO / "README.md", REPO / "docs/AI.md", REPO / "llms.txt",
        REPO / "llms-full.txt",
        REPO / "src/wmshare/skills/wmshare/SKILL.md",
        REPO / "src/wmshare/mcp/server.py",
    ]
    seen = 0
    for path in scanned:
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"(\d+) 个 (?:SDK )?friendly API", text):
            seen += 1
            assert int(m.group(1)) == total, (
                f"{path.relative_to(REPO)} 写了 {m.group(1)} 个 friendly API，"
                f"实际 {total}")
    assert seen >= 2, "扫描面失效：至少 README/AI.md 应出现该口径"


def test_search_kind_description_uses_runtime_count():
    server = build_server(fake_runtime())

    async def schemas():
        listed = await server.list_tools()
        return {t.name: t.inputSchema for t in listed}

    desc = asyncio.run(schemas())["wmshare_search"]["properties"]["kind"]["description"]
    assert f"api searches all {apis.route_count()} SDK friendly APIs" in desc
    assert "127 个" not in desc


# ---- B3：副作用路由与 EC 预算 ----

@pytest.mark.parametrize("target", ["cbond.figures", "cbond.article"])
def test_filesystem_routes_rejected_by_gateway(target, tmp_path):
    out = tmp_path / "should_not_exist"
    with pytest.raises(apis.GatewayPolicyError, match="not exposed by the MCP gateway"):
        apis.invoke_api(object(), target, {"out_dir": str(out)},
                        market="cn", raw=False, units="base")
    assert not out.exists(), "被拒的路由不允许产生任何文件"


def test_gateway_policy_error_has_prescriptive_fix():
    envelope = core.error(
        apis.GatewayPolicyError("cbond.figures writes to arbitrary paths"),
        MCPRuntime(),
    )
    assert envelope["error"]["code"] == "gateway_policy"
    assert any("local Python SDK" in line for line in envelope["error"]["fix"])


def test_denied_routes_do_not_shrink_registry():
    """只拒调用、不缩清单：SDK 层公开 API 与 OpenAPI paths 不变。"""
    composite_count = sum(len(methods) for methods in COMPOSITE_METHODS.values())
    assert apis.route_count() == len(FRIENDLY_INDEX) + composite_count
    assert {r.target for r in apis.api_routes()} >= {"cbond.figures", "cbond.article"}


@pytest.mark.parametrize("method", sorted(apis.DENIED_CLIENT_METHODS))
def test_low_level_client_methods_not_routable(method):
    with pytest.raises(ValueError, match="Low-level Client methods"):
        apis.find_route(method)


class _Bars:
    @staticmethod
    def bars(**kw):
        return [{"close": 1.0}]


class _FakeCli:
    kline = _Bars()

    def __init__(self, ec):
        self.last_ec_cost = ec


def test_ec_budget_blocks_overspend(monkeypatch):
    rt = MCPRuntime(max_ec_per_call=5)
    monkeypatch.setattr(MCPRuntime, "client", lambda self, market=None: _FakeCli(999))
    with pytest.raises(LimitError, match="exceeding the MCP per-call cap"):
        tools.call(rt, "kline.bars", mode="api")


def test_ec_cost_is_exposed_in_envelope(monkeypatch):
    rt = MCPRuntime()
    monkeypatch.setattr(MCPRuntime, "client", lambda self, market=None: _FakeCli(10))
    result = tools.call(rt, "kline.bars", mode="api")
    assert result["ok"] is True
    assert result["meta"]["ec_cost"] == 10


def test_mcp_max_ec_env_override(monkeypatch):
    monkeypatch.setenv("WMSHARE_MCP_MAX_EC", "1234")
    assert MCPRuntime().max_ec_per_call == 1234
    monkeypatch.setenv("WMSHARE_MCP_MAX_EC", "not-a-number")
    assert MCPRuntime().max_ec_per_call == 200_000


# ---- B4：数据溯源信封 ----

_OLD_META_KEYS = ("market", "source", "units", "row_count", "rows_total",
                  "truncated", "next_action")
_NEW_META_KEYS = ("retrieved_at", "data_freshness", "source_rev")


def test_source_rev_is_packaged_upstream_rev():
    """meta.source_rev 锚定随包目录的 upstream_rev，且 source 常量值不变。"""
    import wmshare

    expected = wmshare.load().stats().get("upstream_rev")
    assert expected, "目录应锚定 upstream_rev"
    ok_meta = core.success(MCPRuntime(), [1, 2])["meta"]
    err_meta = core.error(ValueError("x"), MCPRuntime())["meta"]
    assert ok_meta["source_rev"] == expected
    assert err_meta["source_rev"] == expected
    assert ok_meta["source"] == err_meta["source"] == "wmshare MCP"


def test_success_envelope_carries_provenance():
    meta = core.success(MCPRuntime(), [1, 2])["meta"]
    for key in _OLD_META_KEYS + _NEW_META_KEYS:
        assert key in meta
    assert meta["data_freshness"] == "live"
    assert "demo" not in meta and "as_of" not in meta, "demo/as_of 溯源键已随 3.0.0 移除"
    # 纯增量：无截止日的结果不新增 data_as_of 等键，保持旧信封字节兼容
    assert not {"data_as_of", "data_age_days", "freshness_window_days"} & set(meta)


def test_envelope_top_level_as_of_aligns_with_sdk_facade():
    """4.9.5：MCP 顶层 as_of 与 SDK 门面同层同义；meta 内仍无 as_of。"""
    # 有截止日：顶层 as_of == meta.data_as_of
    dated = core.success(MCPRuntime(), {"as_of": "2026-11-20", "rows": [{"v": 1}]})
    assert dated["as_of"] == "2026-11-20"
    assert dated["meta"]["data_as_of"] == "2026-11-20"
    assert "as_of" not in dated["meta"]
    # 无截止日：空串（与门面 str(as_of or "") 一致）
    assert core.success(MCPRuntime(), [1, 2])["as_of"] == ""
    # 错误信封：空串
    assert core.error(ValueError("x"), MCPRuntime())["as_of"] == ""


def test_success_envelope_marks_stale_when_data_as_of_is_old():
    import datetime as _dt

    old = (_dt.date.today() - _dt.timedelta(days=30)).isoformat()
    meta = core.success(MCPRuntime(), {"as_of": old, "rows": [{"v": 1}]})["meta"]
    assert meta["data_freshness"] == "stale"
    assert meta["data_as_of"] == old
    assert meta["data_age_days"] == 30
    assert meta["freshness_window_days"] == core.STALE_AFTER_DAYS


def test_success_envelope_marks_live_when_data_as_of_is_recent():
    import datetime as _dt

    today = _dt.date.today().isoformat()
    meta = core.success(MCPRuntime(), {"data": {"rows": [{"updated_at": today}]}})["meta"]
    assert meta["data_freshness"] == "live"
    assert meta["data_as_of"] == today
    assert meta["data_age_days"] == 0


def test_provenance_uses_single_clock_snapshot_in_local_date(monkeypatch):
    """data_age_days 与 retrieved_at 共享同一 now 快照，按本地自然日计算不与 date.today() 偏移。"""
    import datetime as _dt

    cst = _dt.timezone(_dt.timedelta(hours=8))

    class _FakeDateTime(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            base = cls(2026, 12, 2, 17, 0, 0, tzinfo=_dt.timezone.utc)  # CST 2026-12-03 01:00
            return base if tz is _dt.timezone.utc else base.astimezone(cst)

        def astimezone(self, tz=None):
            return super().astimezone(cst if tz is None else tz)

    monkeypatch.setattr(core, "datetime", _FakeDateTime)
    meta = core.success(MCPRuntime(), {"as_of": "2026-12-03"})["meta"]
    assert meta["retrieved_at"] == "2026-12-02T17:00:00+00:00"
    assert meta["data_age_days"] == 0
    assert meta["data_freshness"] == "live"
    meta_yest = core.success(MCPRuntime(), {"as_of": "2026-12-02"})["meta"]
    assert meta_yest["data_age_days"] == 1
    assert meta_yest["data_freshness"] == "live"


def test_data_freshness_ignores_plain_date_column_on_series():
    # 升序时间序列首行是最旧点（AGENTS.md 防坑 3）：date 列不是"数据截止日"，
    # 不能拿它把整个结果误标 stale。只认 as_of/asof/updated_at 等显式截止键。
    series = [{"date": "2016-11-16", "close": 1.0}, {"date": "2026-11-09", "close": 2.0}]
    meta = core.success(MCPRuntime(), series)["meta"]
    assert meta["data_freshness"] == "live"
    assert "data_as_of" not in meta


def test_data_freshness_honors_stale_window_override(monkeypatch):
    import datetime as _dt

    as_of = (_dt.date.today() - _dt.timedelta(days=10)).isoformat()
    monkeypatch.setenv("WMSHARE_MCP_STALE_DAYS", "30")
    assert core.success(MCPRuntime(), {"as_of": as_of})["meta"]["data_freshness"] == "live"
    monkeypatch.setenv("WMSHARE_MCP_STALE_DAYS", "3")
    stale = core.success(MCPRuntime(), {"as_of": as_of})["meta"]
    assert stale["data_freshness"] == "stale"
    assert stale["freshness_window_days"] == 3


def test_error_envelope_carries_provenance_and_tolerates_missing_runtime():
    with_runtime = core.error(ValueError("x"), MCPRuntime())
    without_runtime = core.error(ValueError("x"))
    for envelope in (with_runtime, without_runtime):
        for key in _NEW_META_KEYS:
            assert key in envelope["meta"]
    assert with_runtime["meta"]["data_freshness"] == "live"
    assert without_runtime["meta"]["data_freshness"] == "unknown"


def test_status_tool_envelope_carries_provenance():
    envelope = tools.status(fake_runtime())
    assert envelope["ok"] is True
    for key in _NEW_META_KEYS:
        assert key in envelope["meta"]
    assert "demo" not in envelope["data"], "status 的 demo 键组已随 3.0.0 移除"


# ---- S8：公开面手写计数锚定运行时 ----

_SURFACE_FILES = (
    "README.md",
    "docs/AI.md",
    "docs/README.md",
    "docs/GUIDE.md",
    "docs/API.md",
    "docs/QUICKSTART_EN.md",   # 英文首屏：2026-11-19 前不在扫描面，2,752 长期留存
    "server.json",             # MCP Registry 机器可读描述，外部直接消费
    "llms.txt",
    "llms-full.txt",
    "src/wmshare/skills/wmshare/SKILL.md",
    "src/wmshare/mcp/server.py",
)


def _count_facts() -> dict[str, int]:
    """计数真值只从运行时对象取，不在测试里重复写死。"""
    import wmshare

    stats = wmshare.load().stats()
    return {
        "core": len(FRIENDLY_INDEX),
        "composite": sum(len(methods) for methods in COMPOSITE_METHODS.values()),
        "functions": stats["functions"],
        "metrics": stats["metric_catalog_total"],
        "tools": len(TOOL_NAMES),
        "domains": stats["domains"],
        "friendly": apis.route_count(),
    }


# (口径, 正则, 至少命中处数)：命中下限用来防止扫描面被悄悄改没。
# 逐行扫描而非全文扫描，避免跨行的历史口径（如 CONTRIBUTING.md 的「44 个 / 核心接口」）误命中。
_COUNT_PATTERNS = (
    ("core", r"([\d,]+)\s*个\s*(?:SDK\s*)?核心接口", 3),
    ("composite", r"([\d,]+)\s*个\s*组合接口", 8),
    ("functions", r"([\d,]+)\s*个\s*底层函数", 2),
    ("metrics", r"([\d,]+)\s*个\s*指标(?:码|代码)", 3),
    ("tools", r"([\d,]+)\s*个\s*task\s*tools", 2),
    ("domains", r"([\d,]+)\s*个\s*数据域", 2),
    ("friendly", r"([\d,]+)\s*个\s*(?:SDK\s*)?friendly API", 2),
    # 英文面（QUICKSTART_EN / server.json）：英文计数不写「个」，需要独立 pattern
    ("metrics", r"([\d,]+)\s+(?:server-)?precomputed\s+(?:indicator\s+)?(?:A-share|metrics|indicator)", 1),
    ("metrics", r"all\s+([\d,]+)\s+codes", 1),
)


@pytest.mark.parametrize("kind,pattern,min_hits", _COUNT_PATTERNS)
def test_handwritten_counts_match_runtime(kind, pattern, min_hits):
    """README / AI 面 / llms / SKILL.md 里的手写计数必须与运行时真值一致。"""
    expected = _count_facts()[kind]
    hits = 0
    for rel in _SURFACE_FILES:
        path = REPO / rel
        if not path.is_file():
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in re.finditer(pattern, line):
                value = int(match.group(1).replace(",", ""))
                hits += 1
                assert value == expected, (
                    f"{rel}:{lineno} 写了 {value} 个 {kind}，运行时真值 {expected}；"
                    "改了目录或接口请同步文档或改生成器")
    assert hits >= min_hits, (
        f"{kind} 扫描面失效：只命中 {hits} 处（需 ≥{min_hits}）")


def _attr_chain(node):
    if isinstance(node, ast.Attribute):
        parent = _attr_chain(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def test_skill_frontmatter_and_examples_are_real():
    """SKILL.md 的 frontmatter 约束与 cli.* 示例不能是编造的。"""
    text = (REPO / "src/wmshare/skills/wmshare/SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n"), "SKILL.md 缺 frontmatter"
    front = text.split("---", 2)[1]
    assert re.search(r"^name:\s*\S+", front, re.M)
    description = re.search(r"^description:\s*(.+)$", front, re.M)
    assert description and len(description.group(1)) > 40
    assert "禁止臆造" in description.group(1), "防幻觉约束不能从 description 消失"

    blocks = [block for lang, block in
              re.findall(r"```(\w*)\n(.*?)```", text, re.S) if lang == "python"]
    assert len(blocks) >= 2
    calls = []
    for block in blocks:
        for node in ast.walk(ast.parse(block)):
            if not isinstance(node, ast.Call):
                continue
            chain_name = _attr_chain(node.func)
            if chain_name and chain_name.startswith("cli."):
                calls.append(chain_name[4:])
    assert len(calls) >= 5, f"SKILL.md 的 cli.* 示例过少：{len(calls)}"
    routes = {route.target for route in apis.api_routes()}
    unknown = sorted({name for name in calls if name not in routes})
    assert not unknown, f"SKILL.md 示例引用了不存在的接口：{unknown}"
