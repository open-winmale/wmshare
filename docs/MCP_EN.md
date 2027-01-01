# wmshare MCP — English Guide

`wmshare` ships a local MCP server (`wmshare-mcp`) and an official hosted Streamable
HTTP endpoint. Both expose the same **29 task tools**, offline discovery tools
(`wmshare_search`, `wmshare_contract`), the generic gateway
`wmshare_call(mode='catalog'|'api'|'cost')`, and `wmshare_batch`.

Requires Python >= 3.11. Install with MCP extras:

```bash
pip install "wmshare[mcp]"
```

## Local stdio setup

The local server uses **stdio** (the MCP client starts `wmshare-mcp` as a subprocess; no
port is opened).

### 1. Configure credentials (optional)

Real data works without credentials through free guest access (shared public pool,
rate-limited by source network). For an independent quota, configure your own
credentials.

Single API Key v2 (recommended):

```bash
wmshare-mcp setup --api-key-stdin --market cn
# paste the API Key on stdin (it is not echoed and does not enter shell history)
```

Legacy client_id / client_secret pair (still supported):

```bash
wmshare-mcp setup --client-id <AppId> --client-secret-stdin --market cn
```

`setup` writes `~/.wmshare/credentials.env` atomically with mode `0600`, removes the
other credential mode when switching, and preserves unrelated settings/comments in the
file. Use `--credentials-path PATH` to target another file. Avoid `--api-key` /
`--client-secret` inline flags unless necessary: they can leak into shell history or
process listings.

You can also skip the CLI and configure environment variables or the credentials file:

```bash
export WMSHARE_API_KEY=<API Key>          # single API Key v2 (wins over legacy pair)
# or legacy pair:
export WMSHARE_CLIENT_ID=<AppId>
export WMSHARE_CLIENT_SECRET=<API Key>
export WMSHARE_MARKET=cn                  # default market: cn | hk | us
```

### 2. Add the MCP client configuration

JSON-style clients:

```json
{"mcpServers":{"wmshare":{"command":"wmshare-mcp","args":[]}}}
```

TOML-style clients:

```toml
[mcp_servers.wmshare]
command = "wmshare-mcp"
args = []
```

Do not put secrets in client configuration files; use environment variables, the
credentials file, or `--api-key-stdin`.

### 3. Verify: doctor and self-check

```bash
wmshare-mcp doctor     # JSON: credentials, catalog, client construction; exit 0 only when ok
wmshare-mcp --check    # JSON: install + tool registry matches the 29-tool contract
```

`doctor` returns fields such as:

- `ok`, `version`, `python`, `market`
- `credentials`: `has_api_key`, `has_client_id`, `has_client_secret`, `configured`,
  `credential_mode` (`api_key` / `client_pair` / empty), `api_key_hint` (masked tail only)
- `credential_path`, `catalog`, `client_constructed`, `client_error`

A successful doctor shows `ok=true`, `credentials.configured=true`, and
`client_constructed=true`. `api_key_hint` never reveals the full key.

## Hosted Streamable HTTP endpoint

No local install needed:

- Production: `https://api.winmale.com/v1/mcp`
- Test: `https://test-api.winmale.com/v1/mcp`

Two access modes:

1. **Anonymous (public pool).** Send no `Authorization` header. The gateway signs and
   forwards the visitor identity (`X-WM-MCP-Client-IP`), and the sidecar uses the same
   guest public pool as anonymous SDK/SkillHub access: shared quota, rate limits by source
   IP, and heavy/large requests may be rejected. Anonymous traffic must enter through the
   `/v1/mcp` gateway; direct sidecar requests without a visitor identity return
   `visitor_ip_missing` instead of falling into the public pool.
2. **MCP Token (own app quota).** Sign in at
   [open.winmale.com/mcp](https://open.winmale.com/mcp) and generate an MCP Token (shown
   once; default 90-day TTL; rotating the API Key or deleting the app revokes it). Send it
   as a Bearer token:

```json
{"mcpServers":{"wmshare":{"url":"https://api.winmale.com/v1/mcp","headers":{"Authorization":"Bearer <MCP Token>"}}}}
```

The hosted gateway validates the token and injects it per request; the sidecar forwards
it to the data API as an access token without storing it to disk or logs. `wmshare_status`
reports the per-request credential mode in hosted mode, never the server's environment
credentials.

Health probe: `GET https://api.winmale.com/healthz` returns process/version/market
metadata without touching upstream data.

## Environment variables

| Variable | Purpose |
|---|---|
| `WMSHARE_API_KEY` | Single API Key v2 (recommended; takes precedence over the legacy pair) |
| `WMSHARE_CLIENT_ID` / `WMSHARE_CLIENT_SECRET` | Legacy credential pair; both required together |
| `WMSHARE_MARKET` | Default market: `cn` (default), `hk`, `us` |
| `WMSHARE_CREDENTIALS` | Path to credentials file (default `~/.wmshare/credentials.env`) |
| `WMSHARE_BASE_URL` / `OPEN_PLATFORM_BASE_URL` | Override API base URL (host allowlist enforced; custom hosts need opt-in) |
| `WMSHARE_DISABLE_ANON` | Truthy value disables guest fallback, restoring the missing-credentials error |
| `WMSHARE_STRICT_CRED_MODE` | `1` makes the SDK reject credentials files readable by group/other |
| `WMSHARE_MCP_MAX_EC` | Per-call EC cap in MCP (default `200000`); exceeding it raises `ec_budget` |
| `WMSHARE_MCP_STALE_DAYS` | Freshness window in days for `meta.data_freshness` (default 7) |

## Tools and response envelope

- Task tools: `wmshare_status`, `wmshare_search`, `wmshare_contract`,
  `wmshare_symbols`, `wmshare_quote`, `wmshare_history`, `wmshare_metrics`,
  `wmshare_company`, `wmshare_screen`, `wmshare_disclosures`, `wmshare_statement`,
  `wmshare_segments`, `wmshare_dividend`, `wmshare_income`, `wmshare_estimates`,
  `wmshare_corporate`, `wmshare_market`, `wmshare_valuation`, `wmshare_etf`,
  `wmshare_backtest`, `wmshare_macro`, `wmshare_fx`, `wmshare_toplist`,
  `wmshare_futures`, `wmshare_pdf`, `wmshare_intl`, `wmshare_notice`,
  `wmshare_batch`, `wmshare_call`.
- Away from task tools: search/contract offline first, then call. For multiple symbols
  use `wmshare_batch`; for long-tail endpoints use `wmshare_call(mode='api')` or
  `mode='catalog'`; estimate cost with `mode='cost'`.
- Successful envelopes carry `ok`, `as_of`, `data`, `meta` (units, row counts,
  truncation, `next_action`, freshness, `guards_off` when applicable), and `links`.
  Errors carry `ok=false`, `error.kind`, `error.code`, `error.message`, and `error.fix`.
- Single MCP outputs are capped at `max_rows` (hard cap 200). Time series over the cap keep
  the latest segments; other lists keep the head. Use `output=summary` or `output=count`
  to inspect large results.
- `raw=true` / `units=native` disable SDK unit normalization/guards for diagnostics; the
  envelope reports `meta.guards_off=true`. Do not use such output for numeric conclusions.

## Troubleshooting

| Symptom / `code` | Meaning and fix |
|---|---|
| `credential_required` | The MCP call needs credentials. Run `wmshare-mcp setup --api-key-stdin --market cn` (or configure legacy pair / env / credentials file), then `wmshare-mcp doctor`. |
| `auth` / `invalid_api_key` | The API Key or legacy pair was rejected. Recreate/rotate the API Key under **My Applications → API Keys**, or verify the legacy pair, then rerun `wmshare-mcp doctor`. |
| `oauth_denied` / `denied` | OAuth or permission was rejected. Check credentials and app permissions at open.winmale.com. |
| `policy_denied` | App/interface permission scope restriction; changing AppID alone will not help. Check application permissions or use another endpoint. |
| `visitor_ip_missing` | Anonymous hosted request reached the sidecar without the gateway-signed visitor identity. Use the `/v1/mcp` endpoint or a valid MCP Token. |
| `rate_limited` | HTTP 429 by request count. Wait for the window, retry with backoff, batch requests, or use a higher tier. `wmshare_batch` returns `partial=true`, `resume_start`, `resume_symbols`, and `retry_after_seconds`. |
| `ip_rate_limited` | Guest access: source-network request limit reached. Retry later, batch requests, or configure your own credentials. |
| `pool_unavailable` | Guest access temporarily suspended by the server. Retry later or configure credentials. |
| `ip_banned` | Source network banned from guest access. Configure your own credentials. |
| Quota codes (`EC_BALANCE_EXHAUSTED`, `DAILY_EC_CAP_EXCEEDED`, `INSIGHT_CREDIT_EXHAUSTED`, `DAILY_INSIGHT_CREDIT_CAP_EXCEEDED`) | Persistent quota exhaustion; retrying does not help. Switch to the platform default app credentials, wait for the weekly refill, or upgrade/recharge. |
| `ec_budget` | A single call exceeded `WMSHARE_MCP_MAX_EC`. Narrow the request, use `output=summary/count`, or raise the deployment cap. |
| `gateway_policy` | Route is blocked by the MCP gateway (for example `cbond.figures` / `cbond.article` write files). Use the local Python SDK directly with your own output directory. |
| `credential_mode` | Credentials file is readable by group/other and `WMSHARE_STRICT_CRED_MODE=1`. Run `chmod 600` on the file. |
| `index_not_found` | Query index snapshot missing (server 500). Omit `idx` to use the current market's latest index, or re-fetch `INDEX_KEYS()` instead of hardcoding an index key. |
| `DataError` | Data guard detected a unit/magnitude or invariant violation. Do not ignore or silently retry; verify units/definitions or use the documented diagnostic escape hatches. |
| `Unsupported action` / parameter errors | Invalid enum/range/date or missing required argument. Check `wmshare_contract` or the tool parameter schema and retry. |

Hosted endpoint note: when testing locally with a client, `Host` headers such as
`localhost` without a port can be rejected by DNS-rebinding protection; use the real
hosted URL or include an explicit port (`127.0.0.1:8765`) for local ASGI tests.

More: [README.en.md](../README.en.md) · [QUICKSTART_EN.md](QUICKSTART_EN.md) ·
[ERRORS_EN.md](ERRORS_EN.md).
