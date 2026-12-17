"""返回形态契约与兼容层。

职责：
  - ``CompatDataFrame``：2.0 的 DataFrame 返回值，同时兼容旧代码常用的行访问
    ``rows[0]`` / ``rows[-1]`` / ``rows[0]["field"]``；其余行为保持标准 pandas
    DataFrame。列表遍历/拼接/整体相等/直接 json.dumps 不做伪装，迁移到
    ``.to_dict("records")`` / ``.iloc`` / wire 序列化。
  - 行表/信封路径识别的公共名单（MCP/export/CLI 共享，避免各自写死）。

本模块只依赖标准库与延迟导入的 pandas/numpy（pandas 是可选依赖）。
"""
from __future__ import annotations

import numbers
from dataclasses import dataclass
from typing import Any

# 公开信封/组合面里常见的“行表”键。消费层（MCP 截断、export 解包）共享此名单，
# 避免 data.rows / data.items / data.series 等只在一处被识别。
ROW_TABLE_KEYS: tuple[str, ...] = (
    "rows", "items", "events", "series", "points", "deals", "holdings",
    "positions", "members", "bars", "div", "blocks",
)


@dataclass(frozen=True)
class SurfaceContract:
    """公开面（friendly / composite / generated）的返回契约声明。"""

    kind: str                      # envelope | map | table | legacy
    row_paths: tuple[str, ...] = ()  # 以点分隔的行表路径（含嵌套）
    passthrough_non_map: bool = False


# 已知路径级契约：优先覆盖已有信封/嵌套行表；生成层旧 raw 面保持 legacy
# （不强制改类型），由测试按契约核对。后续新面必须在此登记（见 test_contract）。
SURFACES: dict[str, SurfaceContract] = {
    "dividend.rating": SurfaceContract("envelope", ("data.rows",)),
    "dividend.rating_all": SurfaceContract("map", ("rows",)),
    "dividend.calendar": SurfaceContract("envelope", ("data.events",)),
    "dividend.diagnose": SurfaceContract("envelope", ("data.items",)),
    "dividend.decomp": SurfaceContract("envelope", ("data.items",)),
    "etf.card": SurfaceContract("envelope", ("data.div", "data.portfolio.holdings")),
    "etf.nav": SurfaceContract("envelope", ("data.series",)),
    "etf.share": SurfaceContract("envelope", ("data.series",)),
    "etf.div": SurfaceContract("envelope", ("data.rows",)),
    "etf.portfolio": SurfaceContract("envelope", ("data.holdings",)),
    "etf.profile": SurfaceContract("envelope"),
    "etf.premium": SurfaceContract("envelope", ("data.series",)),
    "etf.asset": SurfaceContract("envelope", ("data.series",)),
    "etf.rank": SurfaceContract("envelope"),
    "index.members_history": SurfaceContract("envelope", ("data",)),
    "index.valuation": SurfaceContract("envelope", ("data.series",)),
    "index.trend": SurfaceContract("envelope", ("data.points", "data.med")),
    "macro.query": SurfaceContract("envelope", ("data.series",)),
    "valuation.daily_basic": SurfaceContract("envelope", ("data",)),
    "valuation.daily_basic_multi": SurfaceContract("envelope", ("data",)),
    "valuation.daily_basic_coverage": SurfaceContract("envelope"),
    "valuation.hist_stats": SurfaceContract("envelope", ("data.series",)),
    "board.highlow": SurfaceContract("envelope", ("data.rows",)),
    "workout.board": SurfaceContract("envelope", ("data.deals",)),
    "screener.query": SurfaceContract("legacy", passthrough_non_map=True),
}


def surface_contract(surface: str) -> SurfaceContract | None:
    return SURFACES.get(surface)


def empty_failure(as_of: str = "", **meta: Any) -> dict[str, Any]:
    """统一失败信封：``ok=False, data={}``；保留调用方给定 meta。"""
    return {"ok": False, "as_of": str(as_of or ""), "data": {}, "meta": dict(meta)}


def _get_path(obj: Any, path: str) -> tuple[bool, Any]:
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def _set_path(obj: Any, path: str, value: Any) -> None:
    parts = path.split(".")
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            return
        cur = nxt
    cur[parts[-1]] = value


def finalize_surface(surface: str, value: Any, *, raw: bool = False) -> Any:
    """按公开面契约做路径级收口（不改变 legacy 面的既有类型）。

    - ``envelope``：非 dict → 失败信封；``ok=False`` → ``data={}``；
      声明的行表路径上 list → CompatDataFrame（空 list → 空 DF）。
    - ``map``：只转换声明路径上的行表。
    - ``legacy``/未登记：原样返回（由契约测试单独锁定类型，不改运行时形状）。
    """
    if raw:
        return value
    contract = surface_contract(surface)
    if contract is None or contract.kind not in ("envelope", "map"):
        return value
    if contract.kind == "envelope":
        if not isinstance(value, dict):
            if contract.passthrough_non_map:
                return value
            return empty_failure(note="上游返回非 MAP")
        if value.get("ok") is False:
            out = dict(value)
            out["data"] = {}
            out.setdefault("as_of", "")
            if not isinstance(out.get("meta"), dict):
                out["meta"] = {}
            return out
    for path in contract.row_paths:
        found, current = _get_path(value, path)
        if not found:
            continue
        if isinstance(current, list):
            _set_path(value, path, to_output_frame(current))
        elif current is None:
            # 空行表也给出空 DataFrame（声明为行表的路径）
            _set_path(value, path, to_output_frame([]))
    return value

_COMPAT_FRAME_CLS: Any = None


def _compat_frame_cls() -> Any:
    global _COMPAT_FRAME_CLS
    if _COMPAT_FRAME_CLS is not None:
        return _COMPAT_FRAME_CLS
    try:
        import pandas as pd
    except ImportError as e:  # pragma: no cover - 环境缺 pandas
        from wmshare.errors import UsageError
        raise UsageError(
            "DataFrame 返回需要 pandas：pip install pandas", code="pandas") from e

    class CompatDataFrame(pd.DataFrame):
        """兼容旧 ``rows[0]`` 行访问的 pandas DataFrame 子类（内部实现）。

        整数键且不是真实列名时返回该行 ``dict``；列名存在时遵循 pandas 原生
        语义。``_constructor`` 保持子类，pandas 切片/运算后兼容性不丢失。
        """

        @property
        def _constructor(self):  # noqa: N802 - pandas 约定
            return CompatDataFrame

        def __getitem__(self, key: Any) -> Any:
            if (isinstance(key, numbers.Integral)
                    and not isinstance(key, bool)
                    and key not in self.columns):
                return self.iloc[int(key)].to_dict()
            return super().__getitem__(key)

    _COMPAT_FRAME_CLS = CompatDataFrame
    return CompatDataFrame


def dataframe_from_records(result: Any) -> Any:
    """行数组/dict → ``CompatDataFrame``；其它类型抛 ``UsageError(code="dataframe")``。"""
    from wmshare.errors import UsageError

    cls = _compat_frame_cls()
    if isinstance(result, list):
        return cls(result)
    if isinstance(result, dict):
        return cls([result])
    raise UsageError(
        f"结果类型 {type(result).__name__} 无法转 DataFrame", code="dataframe")


def to_output_frame(value: Any) -> Any:
    """2.0 门面返回形态收口：行数组默认转兼容 DataFrame，其余原样。

    与 ``wmshare.client.to_output_frame`` 同一语义；该函数保留作既有导入面。
    """
    if isinstance(value, list):
        frame = dataframe_from_records(value)
        if value == [] and frame.attrs is not None:
            frame.attrs["empty_reason"] = "no_data"
        return frame
    return value
