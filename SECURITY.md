# Security Policy

**License**：BSD-3-Clause（详见 [LICENSE](LICENSE)；代码许可与云端数据服务约束分离，见 CONTRIBUTING.md「许可政策」）。

## Supported versions

| Version | Supported |
|---------|-----------|
| 4.66.x  | ✅（当前 minor 线） |
| 4.65.x  | ✅（上一 minor 线） |
| 4.64.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.61.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.60.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.59.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.56.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.55.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.54.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.52.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.51.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.50.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.48.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.47.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.46.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.45.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.44.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.43.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.42.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.41.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.40.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.39.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.38.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.37.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.36.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.35.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.34.x  | ✅（更早，安全修复仅关键项） |
| 4.33.x  | ❌（更早 minor 线，请升级到当前线） |

| 4.31.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.27.x  | ❌（更早 minor 线，请升级到当前线） |
| 4.21.x 及更早 | ❌（更早 minor 线，请升级到当前线） |
| 4.15.x 及更早 | ❌（旧版本，不接收安全修复，请升级到当前线） |
| 其余旧版本 | ❌（不接收安全修复，请升级到当前线） |

Last reviewed: 2027-01-01（as_of `4.66.0`）。策略为「仅当前 minor 线 +
上一 minor 线」，发版时必须同步本表；`tools/check_version.py --check` 会把
六处版本声明（pyproject / `__version__` / `server.json`×2 / `openapi.info.version` /
CHANGELOG 顶部 release 段）与表头、`as_of` 一并互校，防止再次腐化。

**Response target**：确认后 5 个工作日内给出初步判断，高危问题优先；修复
随最近一次 minor 发布，必要时单独发 patch。

## Reporting a vulnerability

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, report them privately via [GitHub Security Advisories]
(https://github.com/open-winmale/wmshare/security/advisories/new)
("Report a vulnerability"), or contact the maintainers directly.

Please include:

- A description of the issue and its impact;
- Steps to reproduce or a proof of concept;
- Affected version(s) and environment, including the SDK version and the values
  of `WMSHARE_HOST_POLICY`, `WMSHARE_ALLOW_CUSTOM_HOST`,
  `WMSHARE_ALLOW_CUSTOM_CATALOG`, `WMSHARE_MCP_MAX_EC` (state "default" when unset).

## Scope notes

- **Endpoint policy**: by default the SDK only sends credentials to
  `api.winmale.com` / `test-api.winmale.com` (plus loopback HTTP for a local
  gateway). This is enforced in `src/wmshare/_endpoints.py`; a non-allowlisted
  HTTPS host is rejected even though HTTPS itself is valid. Loosening requires
  an explicit `allow_custom_host=True`, `WMSHARE_ALLOW_CUSTOM_HOST=1`, or the
  emergency `WMSHARE_HOST_POLICY=legacy` fallback. OAuth token calls disable
  automatic redirects, because 307/308 would replay the POST body containing
  `client_secret` to a new host.
- **Catalog policy**: `WMSHARE_CATALOG_DIR` alone is no longer enough — it also
  requires `WMSHARE_ALLOW_CUSTOM_CATALOG=1` and a complete `generated/` tree.
  Domain YAML contributes `normalize_with` / `xs.require` to server-side XS
  scripts, so replacing the catalog root is a script-injection surface, not a
  configuration toggle.
- **Low-level escape hatch**: `Client.eval()` sends its string to the server
  unchanged. It is not exposed through the MCP gateway; never pass LLM-produced
  or otherwise untrusted text to it. Report any path that lets an Agent reach it.
- **MCP gateway**: `cbond.figures` / `cbond.article` can write to arbitrary
  paths and are refused at the gateway (the local Python SDK still supports
  them). Per-call EC is capped by `WMSHARE_MCP_MAX_EC`; error envelopes carry
  `retrieved_at` / `data_freshness` provenance (three-state `live`/`stale`/
  `unknown`, judged from the data's explicit as-of date with a configurable
  staleness window — not a hard-coded SLA) plus a prescriptive `error.fix`, so
  stale answers are marked `stale` (with `data_as_of`/`data_age_days`) instead
  of masquerading as live data; results without an as-of key stay `unknown`
  rather than claiming freshness they cannot prove.
- **Raw-store isolation**: the platform's original ingestion databases are
  not reachable from user-submitted XS. They are readable only by
  whitelisted server-side scripts (a server-held manifest maps each database
  to the scripts that implement its access; database and collection names are
  internal and not part of the public contract). A user eval has no script
  path, so it is always denied; requiring a platform module borrows an
  already-reviewed implementation file, and the grant is keyed to that file,
  not to the caller. All store-read entry points are gated; `xs.read` /
  `xs.cat` refuse to return platform script sources
  to user context (they contain collection names). The denial message is
  deliberately generic ("该数据需通过对应接口获取") and never names a database,
  collection, or script. Clean stores (`alt.*`, `mkt.*`, the V2 catalogs) are
  unaffected.
- **Credentials** (`client_id` / `client_secret`) are read from environment
  variables, `~/.wmshare/credentials.env`, or explicit constructor arguments.
  A credential file readable by group/other triggers a warning; set
  `WMSHARE_STRICT_CRED_MODE=1` to refuse it. Never commit credentials to this
  repository — `tools/check_leak.py` and CI scan for secret-looking literals,
  but you are responsible for your own keys. Error messages redact known
  credential values and Bearer tokens before truncation.
- **Hosted MCP**: `POST /v1/mcp` accepts either a per-app Bearer MCP Token or
  an anonymous public-pool request. Tokens (scope `analysis:xs:eval`, default
  90-day TTL) are minted only through an authenticated console/internal-admin
  flow, returned once with `Cache-Control: no-store`, stored statelessly (no
  plaintext token storage); invalid tokens are rejected (`INVALID_TOKEN`) and
  auth-epoch rotation (`rotate-secret`, delete, revoke) invalidates them
  immediately. Anonymous requests never receive a token: the gateway signs the
  visitor IP with the server HMAC secret into `X-WM-MCP-Client-IP`, the MCP
  sidecar forwards that signed value only to the data API, and the data API
  verifies it before applying the existing public-pool rules (per-visitor-IP
  rate limits, EC metering, bans, policy profiles, call-log audit). A sidecar
  request without a gateway-signed visitor marker fails closed
  (`visitor_ip_missing`) instead of collapsing anonymous traffic onto the
  server egress IP.

## What is in scope

- Credential leakage or unintended network endpoints in the SDK, including
  redirect-based replay of the OAuth body.
- Injection/unsafe deserialization in catalog or response handling; arbitrary
  XS execution paths.
- MCP gateway side effects (filesystem writes, unbounded EC spend) and
  misleading data provenance.
- The leak gate / drift gates themselves failing to catch an obvious violation.
- Supply-chain issues: unpinned Actions, release artifacts without provenance,
  malicious dependencies.
