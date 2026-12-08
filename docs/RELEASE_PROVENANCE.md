# 发布溯源（Release Provenance）

本文件记录「线上产物 ↔ 已推送 commit」的对应规则与历史基线，供审计与回滚核对。
维护者发布时按本文执行；普通使用者无需阅读。

## 1. 远端与角色

| 远端 | 地址 | 角色 |
|---|---|---|
| `origin` | `git@gitee.com:open-winmale/wmshare.git` | 主仓（Gitee），CI 与发布流水线读取 |
| `github` | `https://github.com/open-winmale/wmshare.git` | 镜像仓（只读同步） |

发布以 **已推送到远端** 的 commit 为准，本地未推送的改动不得作为发布基线。

## 2. 版本声明的唯一事实源

`__version__` 定义在 `src/wmshare/__init__.py`。其余五处声明（`pyproject.toml` 动态版本读取、
`server.json`、`SECURITY.md` 表头、`CHANGELOG.md` 最新条目、`docs/changelog.xml`）由
`tools/gen_server.py` / `tools/gen_changelog_feed.py` 生成或由 `tools/check_version.py --check`
互校。任何一处不一致都会被门禁拦下。

## 3. 发布步骤（MUST）

```bash
git fetch origin
git rev-list --left-right --count HEAD...origin/main   # 必须 0  0（不落后、不领先未推）
python tools/check_version.py --check                  # 六处声明一致
python tools/gen_server.py --check                     # server.json 与 __version__ 同步
pytest -q --cov=wmshare --cov-branch --cov-fail-under=85
git tag vX.Y.Z
git push origin main
git push origin vX.Y.Z
```

`release.yml` 在 tag 推送后依次执行：门禁 → GitHub Release → PyPI 发布。
tag 必须指向一个已在远端存在的 commit；产物与 commit 对不上即视为未闭环。

## 4. 历史基线

- 本仓库的公开历史自 2026-11 起重建（压缩了更早的开发过程），因此「最早提交日期」
  晚于项目实际起始时间属预期。提交数与 tag 数以现场命令为准，不在本文件写死：
  `git rev-list --count HEAD` / `git tag | wc -l`。
- tag 采用 `vMAJOR.MINOR.PATCH`，与 `__version__` 一一对应；预发布不使用 tag。
- 历史 tag 与 commit 的映射以 `git rev-list -n1 <tag>` 现场查询为准，不在本文件静态抄录
  （抄录必然过期）。

## 5. 回滚

- 代码回滚：`git revert <commit>` 后走正常发布步骤；禁止 `git push --force`。
- 已发布版本回滚：重新打一个更高的 patch tag（例如 `vX.Y.Z+1`）承载回滚内容，
  不删除既有 tag——已发布到 PyPI 的版本不可覆盖。