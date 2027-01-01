# wmshare

English overview of the `wmshare` Python SDK and MCP server. For the full Chinese
documentation (guides, generated API reference, indicator catalog), see
[README.md](README.md) and [docs/](docs/README.md).

> **Governed data is an asset; ungoverned data is noise.** wmshare turns first-hand
> disclosure and market data for A-shares, Hong Kong, and US markets into a governed,
> queryable asset: normalized units, validated values, server-computed indicators.

## What it is

`wmshare` is the official Python SDK for [WinMale](https://open.winmale.com), a personal
financial database for individual investors. It gives you one client for:

- **41 data domains · 494 underlying functions · 3,109 metric codes** in the bundled
  offline catalog (the public open-platform catalog follows the current live snapshot at
  open.winmale.com);
- **286 core friendly endpoints** (+ 24 composite endpoints = 310 standardized endpoints),
  plus typed and generic catalog access;
- **Data guards and unit contracts** — ratios are decimals, amounts are in yuan, volume
  is in shares; implausible values raise `DataError` instead of silently passing through;
- **Batching and cost transparency** — `batch_all` / `batch_iter` page whole-market
  requests, and `cost_estimate` estimates EC (compute credits) before you pull;
- **An MCP server** with 29 task tools, local stdio and hosted Streamable HTTP.

License: BSD-3-Clause. Requires Python >= 3.11.

## Install

```bash
pip install wmshare
# MCP extras (server dependencies):
pip install "wmshare[mcp]"
```

Check the installed version before pulling data:

```bash
python -c "import wmshare; print(wmshare.__version__)"
```

Clients older than **4.9.0** scale EC linearly per symbol on multi-symbol requests and
are rejected by the server. Upgrade with `pip install -U wmshare`.

## Credentials: single API key and legacy pair

No sign-up is required to try the SDK: `Client.from_env()` falls back to free guest
access (a shared public pool, metered by EC and rate-limited by source network) when no
credentials are configured.

For an independent, stable quota, get credentials from
[open.winmale.com](https://open.winmale.com):

**Recommended — single API Key v2.** Create or rotate a key under
**My Applications → API Keys** (shown only once), then:

```bash
export WMSHARE_API_KEY=<API Key>
```

Or write it safely (mode 0600) with the CLI, without leaking it into shell history:

```bash
wmshare-mcp setup --api-key-stdin --market cn
# paste the key on stdin, then:
wmshare-mcp doctor
```

**Legacy pair (still supported).** Both values are required and remain available when
`WMSHARE_API_KEY` is not set:

```bash
export WMSHARE_CLIENT_ID=<AppId>
export WMSHARE_CLIENT_SECRET=<API Key>
```

Credentials can also live in `~/.wmshare/credentials.env` (override the path with
`WMSHARE_CREDENTIALS`). Resolution order for `Client.from_env()` is explicit arguments >
environment variables (`WMSHARE_API_KEY` wins over the pair) > credentials file. Do not
mix `api_key` with `client_id`/`client_secret`; the SDK rejects mixed input at
construction time. Use `WMSHARE_DISABLE_ANON=1` to disable the guest fallback.

## Quickstart

```python
import wmshare

cli = wmshare.Client.from_env()                     # configured credentials or guest access
price = cli.kline.last("600519")                    # latest snapshot row (DataFrame/records)
yield_df = cli.dividend.history("600519", limit=5)  # normalized rows
pct = cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST")
print(price, yield_df, pct)
```

Find metric codes and endpoints offline before calling:

```python
import wmshare

cat = wmshare.load()
print(cat.search("dividend"))
```

Estimate cost before a large request, then read the actual EC charge:

```python
import wmshare

cli = wmshare.Client.from_env()
print(cli.cost_estimate("kline.snapshot", symbols=["600519", "000001"]))
result = cli.kline.snapshot(["600519", "000001"])
print(cli.last_ec_cost, result.ec_cost)
```

`batch_all` / `batch_iter` reduce the **number of requests**; they do not reduce EC
billing, which is measured per materialized row on the server. On HTTP 429, batching
stops with a resume position (`resume_start` / `resume_symbols` in MCP, or `codes[start:]`
guidance in the SDK) instead of retrying blindly.

Full quickstart: [docs/QUICKSTART_EN.md](docs/QUICKSTART_EN.md).

## MCP server

Local stdio (no listening port):

```bash
pip install "wmshare[mcp]"
wmshare-mcp setup --api-key-stdin --market cn   # single API Key v2 (recommended)
# legacy pair: wmshare-mcp setup --client-id <AppId> --client-secret-stdin --market cn
wmshare-mcp doctor                              # check credentials, catalog, client
wmshare-mcp --check                             # verify install and 29 tool registrations
```

Minimal MCP client configuration (no secrets in the config file):

```json
{"mcpServers":{"wmshare":{"command":"wmshare-mcp","args":[]}}}
```

**Hosted Streamable HTTP endpoint (no local install):**
`https://api.winmale.com/v1/mcp` (test: `https://test-api.winmale.com/v1/mcp`).

- **Anonymous:** connect without an `Authorization` header; requests use the shared
  public pool (per-visitor-IP limits, heavy calls may be rejected). Anonymous requests
  must enter through `/v1/mcp` so the gateway can inject the signed visitor identity;
  direct sidecar calls without it return `visitor_ip_missing`.
- **MCP Token (own app quota):** sign in at [open.winmale.com/mcp](https://open.winmale.com/mcp)
  and generate a token (shown once, default 90-day TTL; rotating the API Key or deleting
  the app revokes it), then send `Authorization: Bearer <MCP Token>`.

Both local and hosted MCP expose the same 29 task tools, offline discovery
(`wmshare_search`, `wmshare_contract`), generic `wmshare_call(mode='catalog'|'api'|'cost')`,
and `wmshare_batch`. Returned data is JSON-safe row arrays plus an envelope
(`ok`, `as_of`, `data`/`error`, `meta`, `links`); time series over `max_rows` keep the
latest segment.

Full MCP guide: [docs/MCP_EN.md](docs/MCP_EN.md).

## Units and escape hatches

- Ratios, returns, percentiles, and share percentages are **decimals** (`0.0396` = 3.96%).
- Amounts, prices, and market cap are in **yuan**; share counts and volume are in **shares**.
- `_raw=True`, `_units="native"`, and `Client(validate=False)` bypass normalization and/or
  data guards for diagnostic use only; MCP marks those results with `meta.guards_off=true`.

## Errors and handling

All SDK exceptions inherit `WmshareError` and carry `code` (and usually `status`).
Common families: `AuthError` (missing/invalid/rejected credentials, including single-key
`invalid_api_key`), `LimitError` (client limits and HTTP 429 rate limits),
`QuotaError` (persistent quota exhaustion — do not retry), `DataError` (unit/invariant
guard), `UsageError`, `TransportError`, `ServerError`, `ApiError`, `CatalogError`, and
`StreamResetError`.

See [docs/ERRORS_EN.md](docs/ERRORS_EN.md) for error codes, quota/rate-limit handling,
and single-key auth troubleshooting. The generated Chinese error-code reference is
[docs/ERRORS.md](docs/ERRORS.md).

## Documentation and links

- [docs/QUICKSTART_EN.md](docs/QUICKSTART_EN.md) — English quickstart
- [docs/MCP_EN.md](docs/MCP_EN.md) — MCP setup, hosted endpoint, environment variables, troubleshooting
- [docs/ERRORS_EN.md](docs/ERRORS_EN.md) — error codes and handling
- [docs/API.md](docs/API.md) — generated endpoint reference (Chinese)
- [docs/GUIDE.md](docs/GUIDE.md) — guides, batching, troubleshooting (Chinese)
- [docs/INDICATORS.md](docs/INDICATORS.md) — full indicator catalog (Chinese)
- [docs/AI.md](docs/AI.md) — agent and MCP integration notes (Chinese)
- [examples/](examples/README.md) — runnable examples
- [CHANGELOG.md](CHANGELOG.md) · [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md)

## Disclaimer and license

Data is provided for research reference only and does not constitute investment advice.
Code is [BSD-3-Clause](LICENSE); the cloud data service requires an open.winmale.com
account for your own quota.
