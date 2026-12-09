"""文档代码块门禁：用户会照抄的 python 块必须语法正确，标注可运行的必须真能跑。

为什么单独成文件：``test_docs.py`` 的引用门禁（``_assert_doc_references``）只校验
``cli.ns.method`` / ``$指标码`` / ``cat.*`` 是否存在，**不执行也不解析语法**。历史上
GUIDE 因此攒下两处「抄了就错、CI 全绿」的实例（``stocks.list()`` 返回 DataFrame 却按
dict 下标取值）。README 虽有整块 exec（``test_docs.py::test_readme_python_blocks_execute``），
但它的桩把 ``screener.query`` 的 ``data.rows`` 返回成 list——桩与真实形态不一致，错例
照旧焊绿（该文件 :540-542 的注释记录过同类事故）。

两道闸：
  1. **语法闸（全覆盖）**：所有面向用户的 markdown 里每个 ```python 块都过
     ``ast.parse(feature_version=(3, 11))``。零成本，抓得到缩进/引号/语法笔误。
  2. **执行闸（默认开，白名单豁免）**：每块都尝试用离线回放夹具 exec；跑不了的
     必须在块首行写 ``# noexec: <理由>`` 显式豁免。**不是「标注才执行」而是
     「默认执行、豁免要点名」**——后者会退化成「谁都没标 → 谁都没验」，实测
     ``rows[0]`` 这种语法合法、语义取错列的写法，只有真跑才抓得到。

豁免理由必须是可复核的（依赖真实凭证 / 教学伪代码 / 需要交互式会话），不能写
「懒得修」。执行闸用的是 ``tests/fake_client.py`` 的离线回放夹具，其返回形态由
``test_replay_signatures_cover_live_facade_params`` 逐对守护，比手写桩可靠——手写桩
曾两次把 README 的错示例焊绿（``test_docs.py`` 该处注释有记录）。
"""
from __future__ import annotations

import ast
import re
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

# 面向用户的 markdown：README + docs 下会被用户直接照抄的几篇。
# docs/API.md 由生成器产出且有独立的逐接口示例门禁（test_docs.py::test_api_md_examples_execute），
# docs/INDICATORS.md 是纯索引页，均不在此列。
_DOCS = {
    "README.md": REPO / "README.md",
    "docs/GUIDE.md": REPO / "docs" / "GUIDE.md",
    "docs/SOLUTIONS.md": REPO / "docs" / "SOLUTIONS.md",
    "docs/QUICKSTART_EN.md": REPO / "docs" / "QUICKSTART_EN.md",
    "docs/AI.md": REPO / "docs" / "AI.md",
}

_PY_BLOCK = re.compile(r"```python\n(.*?)```", re.S)
_NOEXEC = re.compile(r"^#\s*noexec:\s*(\S.*)$", re.M)


def _blocks(path: Path) -> list[tuple[int, str]]:
    """(块起始行号, 块内容)。行号用于报错时指到文档位置而不是块序号。"""
    text = path.read_text(encoding="utf-8")
    out: list[tuple[int, str]] = []
    for m in _PY_BLOCK.finditer(text):
        line_no = text.count("\n", 0, m.start()) + 1
        out.append((line_no, m.group(1)))
    return out


def _all_blocks() -> list[tuple[str, int, str]]:
    return [(name, line_no, body)
            for name, path in _DOCS.items()
            for line_no, body in _blocks(path)]


def test_every_doc_has_python_blocks():
    """防「文件改名/移动」导致门禁静默空转——每篇都必须抽到块。"""
    empty = [name for name, path in _DOCS.items() if not _blocks(path)]
    # AI.md 当前只有 bash/json/toml 围栏，允许为 0；其余必须有块可守。
    assert not [n for n in empty if n != "docs/AI.md"], f"以下文档抽不到 python 块（路径失效？）：{empty}"


@pytest.mark.parametrize("doc,line_no,body", _all_blocks(),
                         ids=lambda v: v if isinstance(v, str) else str(v))
def test_doc_code_block_parses(doc: str, line_no: int, body: str) -> None:
    """语法闸：块必须是合法 Python（按 3.11 语法，与 requires-python 一致）。

    示例块常有「注释里写预期输出」的写法，那是合法注释；真正会红的是缩进、引号、
    半截表达式这类笔误——用户照抄直接 SyntaxError。
    """
    try:
        ast.parse(textwrap.dedent(body), filename=f"{doc}:{line_no}",
                  feature_version=(3, 11))
    except SyntaxError as exc:
        raise AssertionError(
            f"{doc}:{line_no} 的 python 块语法错误：{exc.msg}"
            f"（块内第 {exc.lineno} 行）\n--- 块内容 ---\n{body}"
        ) from exc


def _executable_blocks() -> list[tuple[str, int, str]]:
    """语法合法且未标 ``# noexec`` 的块——执行闸的实际覆盖面。"""
    out = []
    for doc, line_no, body in _all_blocks():
        try:
            ast.parse(textwrap.dedent(body), feature_version=(3, 11))
        except SyntaxError:
            continue          # 语法闸专门负责，执行闸不重复报同一个错
        if _NOEXEC.search(body):
            continue
        out.append((doc, line_no, body))
    return out


def test_noexec_reasons_are_substantive():
    """豁免必须写清理由（≥8 字），防止「# noexec: 修不动」这类敷衍豁免。"""
    thin = []
    for doc, path in _DOCS.items():
        text = path.read_text(encoding="utf-8")
        for m in _NOEXEC.finditer(text):
            reason = m.group(1).strip()
            if len(reason) < 8:
                line_no = text.count("\n", 0, m.start()) + 1
                thin.append(f"{doc}:{line_no} 豁免理由过短：{reason!r}")
    assert not thin, "\n".join(thin)


def test_execution_gate_covers_enough_blocks():
    """执行闸覆盖率的看门：可执行块不能太少（全标 noexec = 闸空转）。"""
    total = len([1 for _, _, b in _all_blocks() if _NOEXEC.search(b) is None])
    exempt = len([1 for _, _, b in _all_blocks() if _NOEXEC.search(b)])
    assert total >= 20, (
        f"只有 {total} 个块未豁免（{exempt} 个标了 noexec）——执行闸覆盖面太小。"
        "请为能跑的示例补齐可运行性，而不是大面积豁免。")
    assert exempt <= total, "豁免数不应超过未豁免数（大面积豁免 = 门禁失效）"


def _run_block(body: str, name: str) -> None:
    """用离线回放夹具执行一条文档块。

    **必须把 ``wmshare.Client`` 也换成回放替身**：文档示例普遍写
    ``wmshare.Client.from_env()``，只注入 ``cli`` 会让它们构造出真实客户端
    直接联网——2026-12-09 实测把免费档每小时配额打爆（HTTP 429），
    测试绝不允许联网。
    """
    from fake_client import fake_client

    import wmshare
    from wmshare.client import Client

    cli = fake_client()
    namespace = {"__name__": name, "cli": cli, "wmshare": wmshare}
    original = Client.from_env
    Client.from_env = classmethod(lambda cls, *a, **k: cli)
    try:
        exec(compile(body, name, "exec"), namespace)
    finally:
        Client.from_env = original


@pytest.mark.parametrize("doc,line_no,body", _executable_blocks(),
                         ids=lambda v: v if isinstance(v, str) else str(v))
def test_doc_block_executes(doc: str, line_no: int, body: str) -> None:
    """执行闸：默认执行，跑不通必须显式 ``# noexec: 理由`` 豁免。

    夹具返回形态与真实门面同构（DataFrame/信封），所以「按 dict 下标取 DataFrame」
    这类语法合法、语义取错列的写法在这里会红——这正是引用门禁抓不到、README 的
    手写桩也抓不到的那一类（桩曾两次把同类错示例焊绿）。
    """
    code = textwrap.dedent(body)
    name = f"{doc}:{line_no}"
    try:
        _run_block(code, name)
    except NameError as exc:
        # 依赖上文块定义的局部变量（如上一块的 cli/df）——单块执行拿不到，
        # 属教学连贯性而非示例错误。这类块须标 noexec 说明，不能靠异常静默放过。
        raise AssertionError(
            f"{name} 依赖上一块定义的变量（{exc}），无法独立执行；"
            f"要么让块自包含，要么标 `# noexec: 依赖上一块的 <变量名>`\n"
            f"--- 块内容 ---\n{body}"
        ) from None
    except Exception as exc:  # noqa: BLE001 - 报错要带文档位置，不能只抛原始栈
        if _fixture_gap(exc):
            # 回放夹具没拍过这个门面方法/该参数组合——是夹具覆盖缺口，不是示例错。
            # 不静默放过：登记到 test_fixture_gap_blocks_are_ratcheted 的清单里，
            # 数量只降不增（guard 见下），推动夹具补齐。
            pytest.skip(f"回放夹具未覆盖（{type(exc).__name__}）：{str(exc)[:120]}")
        raise AssertionError(
            f"{name} 执行失败（如属教学伪代码请标 `# noexec: 理由`）："
            f"{type(exc).__name__}: {exc}\n--- 块内容 ---\n{body}"
        ) from exc


# 回放夹具（tests/fixtures/replay_data.json 当前只拍 25 个函数）覆盖不到的
# 报错特征。命中这些 = 夹具缺覆盖，不判示例错；数量由下一条测试棘轮看住。
_FIXTURE_GAP_SIGNS = (
    "回放快照不提供",          # replay_client 对未拍方法的统一报错
    "回放快照只回放",          # 同方法不同参数组合未拍（如 futures.snapshot(freq="m")）
    "回放快照只覆盖",          # 标的/参数范围外（如 kline.bars n>120、非回放宇宙标的）
    "回放快照只有",            # 数据窗口限制（如仅近 120 根不复权日 K）
    "回放快照只支持",          # 参数枚举限制（如复权档）
    "回放快照未拍摄",          # 该功能整体未拍（如收息榜、period="both"）
    "未拍摄回放快照",          # 同上的另一种措辞（"period='both' 未拍摄回放快照"）
    "回放快照不含",            # 数据面缺失（如全市场索引）
)


def _fixture_gap(exc: BaseException) -> bool:
    msg = str(exc)
    return any(sign in msg for sign in _FIXTURE_GAP_SIGNS)


def _block_key(doc: str, body: str) -> str:
    """块的稳定标识 = 文档 + 内容首行 + 内容指纹。

    行号会随文档编辑漂移，baseline 用行号会每隔几天就「凭空新增 + 凭空消失」，
    维护成本高到没人愿意修。首行单独不够（各文档首个块常都是 ``import wmshare``），
    故附 8 位内容指纹：块被**改写**时该条目自动失效、被**挪位置**时保持稳定。
    """
    import hashlib

    head = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    digest = hashlib.sha256(body.strip().encode()).hexdigest()[:8]
    return f"{doc}::{head} [{digest}]"


def _fixture_gap_blocks() -> list[str]:
    """跑一遍执行闸，收集因夹具缺覆盖而跳过的块（稳定标识）。"""
    out: list[str] = []
    for doc, _line_no, body in _executable_blocks():
        try:
            _run_block(textwrap.dedent(body), doc)
        except Exception as exc:  # noqa: BLE001
            if _fixture_gap(exc):
                out.append(_block_key(doc, body))
    return out


def test_fixture_gap_blocks_are_ratcheted():
    """夹具缺口块的棘轮：清单只降不增，防止「夹具没拍就不验」无限扩散。

    新增文档示例时若撞到夹具缺口，正确做法是给 replay 夹具补拍该方法
    （tests/replay_client.py + fixtures/replay_data.json），而不是把数字调大。
    """
    # 每项 = 夹具缺什么（补拍对应方法后从这里删掉）。
    baseline = {
        # 全市场索引类：screener.query 需服务端索引，回放夹具只有 10 只票的固定快照
        "README.md::import wmshare [f8451bf5]",
        # 单票菜谱大块：混了 kline.bars(n>120)、AAPL 港股/美股标的——回放宇宙只有 A 股 10 只
        "docs/GUIDE.md::import wmshare [50e5e178]",
        "docs/GUIDE.md::cli = wmshare.Client.from_env() [8aea100c]",
        # 港美多市场块：回放宇宙无 00700/AAPL
        "docs/GUIDE.md::hk = wmshare.Client.from_env(market=\"hk\") [271abc39]",
        # 以下四个域整体未进回放夹具（25 个已拍函数里没有它们）
        "docs/GUIDE.md::cli.futures.snapshot(\"RB.SHF\")                       # 最新日频 11 字段 + date [2234213d]",
        "docs/GUIDE.md::cli.fx.rate(\"USD\")                     # {'ccy','date','middle','buy','cash_buy'} [d5c9552b]",
        "docs/GUIDE.md::cli.macro.reserves()                   # 清单：kind/label/available/value [0015070b]",
        "docs/GUIDE.md::cli.us_macro.topics()                        # 11 主题及其序列清单（零取数成本） [7d616e44]",
        "docs/SOLUTIONS.md::import wmshare [026fb855]",
        "docs/SOLUTIONS.md::import wmshare [ff321f4e]",
        "docs/SOLUTIONS.md::ind = cli.statements.indicators(\"600519\", years=10)   # ROE / EPS / 毛利率等披露原文列 [552b2e10]",
        "docs/SOLUTIONS.md::payload = cli.cbond.daily(top_n=20)      # 事实包：facts / gates / states / top / calendar [ed56f09a]",
        "docs/SOLUTIONS.md::rows   = cli.cbond.board()               # 全市场面板（含已退出合约档案行，判在市看 bondPrice/premiumRatio） [ea241e51]",
    }
    current = set(_fixture_gap_blocks())
    added = current - baseline
    assert not added, (
        "以下块因回放夹具未覆盖而跳过（夹具缺覆盖，不是示例错）：\n"
        + "\n".join(f"  {k}" for k in sorted(added))
        + "\n→ 给 replay 夹具补拍对应方法后从 baseline 移除；不要新增豁免。")
    # 只降不增的另一半：夹具补齐后要同步收账（避免 baseline 长期漂移）。
    stale = baseline - current
    assert not stale, (
        "以下条目已不再命中夹具缺口，请从 test_fixture_gap_blocks_are_ratcheted 的 "
        "baseline 中删除：\n" + "\n".join(f"  {k}" for k in sorted(stale)))


