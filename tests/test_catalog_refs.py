"""目录用户面文案里的 ``cli.*`` 交叉引用必须真实可达（2026-12-04 质量批）。

背景：M 批的 ``when_to_use``/``boundary`` 曾写出 ``cli.notice.by_symbol``——
该方法不存在，但单测全绿、站点也照常上线，因为此前没有任何门禁校验
「文案里提到的门面方法是否真的存在」。本测试把这条机器化：

1. 扫描全部域函数的 notes / boundary / when_to_use；
2. 按 ``cli.<ns>.<method>`` 提取引用；
3. 逐个对 ``Client`` 的属性树做可达性断言。

只做属性检查，不联网、不读凭证（Client 构造只校验 base_url）。
"""
from __future__ import annotations

import re

import pytest

import wmshare
from wmshare.client import Client

CLI_RE = re.compile(r"cli\.([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)")


@pytest.fixture(scope="module")
def client() -> Client:
    return Client(base_url="https://api.winmale.com", client_id="i", client_secret="s")


def _texts(fn: dict) -> list[str]:
    out: list[str] = []
    for key in ("notes", "boundary", "when_to_use"):
        val = fn.get(key)
        if isinstance(val, str):
            out.append(val)
        elif isinstance(val, list):
            out.extend(x for x in val if isinstance(x, str))
    return out


def test_cli_references_resolve(client: Client) -> None:
    cat = wmshare.load()
    broken: list[str] = []
    checked = 0
    for domain_id, domain in cat.domains.items():
        for fn in domain.get("functions") or []:
            name = fn.get("name")
            for text in _texts(fn):
                for ns, method in CLI_RE.findall(text):
                    checked += 1
                    obj = getattr(client, ns, None)
                    if obj is None or not hasattr(obj, method):
                        broken.append(f"{name}: cli.{ns}.{method} 不可达（{domain_id}）")
    assert checked > 20, f"引用扫描面异常小（{checked}），检查提取逻辑"
    assert not broken, "目录文案引用了不存在的门面方法：\n" + "\n".join(sorted(set(broken)))
