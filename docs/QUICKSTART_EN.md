# wmshare — Quick Start (English)

A Python SDK for China A-share / Hong Kong / US market data, BSD-3-Clause licensed.
Requires Python ≥ 3.11.

## Why it exists

Most market-data libraries hand you raw OHLCV rows and leave the analytics to you.
Want the 10-year PE percentile of a stock? You download history, pick a
percentile algorithm, handle corporate actions and calendar alignment — and
everyone's number differs slightly.

wmshare moves that computation **to the server**: 3,109 precomputed indicator codes
(percentile ranks, multi-window averages, industry-relative ranks, TTM yields, …),
each with a documented definition, one call each. A "data guardian" layer validates
plausibility and unit contracts before values reach your code — implausible values
raise `DataError` instead of silently polluting your model.

It also ships an MCP server and `llms.txt` / `SKILL.md`, so AI agents (Cursor,
Claude, …) can query the market without a human writing glue code.

## Install

```bash
pip install wmshare
```

> ⚠️ **Check your version before pulling data.** Clients older than **4.9.0**
> splice multi-symbol requests into per-ticker calls, so cost scales linearly
> with the number of symbols — and the server now rejects such spliced calls
> outright (real case: a 1.19.0 client turned 500 `kline.snapshot` tickers into
> per-ticker calls; an estimated 5.12M EC was blocked before billing). Check
> with `python -c "import wmshare; print(wmshare.__version__)"` and upgrade with
> `pip install -U wmshare`. Newer clients warn proactively when they fall behind
> — but an old client cannot see that warning, which is exactly why this note
> is here.

## First call — no sign-up, 3 lines

No registration needed: `Client.from_env()` falls back to free guest access
(a shared public pool, metered by EC) when no credentials are configured —
real data, network required:

```python
import wmshare

cli = wmshare.Client.from_env()                        # guest access, no sign-up
print(f"{cli.dividend.yield_ttm('600519'):.2%}")       # 3.96%
print(cli.screener.index_breadth_summary()["total"])   # 5685
```

Unknown symbols raise an explicit error instead of returning made-up values.

## Standing quota

For your own stable quota, get an AppId / API Key from
[open.winmale.com](https://open.winmale.com), then:

Recommended (single API Key v2 — create one under "My Applications → API Keys"):

```bash
export WMSHARE_API_KEY=<API Key>
```

Or save it (mode 0600, not echoed) to the shared credentials file:

```bash
wmshare-mcp setup --api-key-stdin --market cn   # paste the API Key on stdin
wmshare-mcp doctor
```

Or the legacy pair (still fully supported; `WMSHARE_API_KEY` takes precedence when both are set):

```bash
export WMSHARE_CLIENT_ID=<AppId> WMSHARE_CLIENT_SECRET=<API Key>
# legacy setup equivalent: wmshare-mcp setup --client-id <AppId> --client-secret-stdin --market cn
```

Never pass both `api_key` and `client_id`/`client_secret`: single-key and legacy-pair
credentials are mutually exclusive. Credentials are written only to
`~/.wmshare/credentials.env` (override with `WMSHARE_CREDENTIALS`).

```python
import wmshare

cli = wmshare.Client.from_env()
p = cli.indicator.get("600519", "$PCT_PE_TTM_10Y_LAST")
print(p)   # 10-year PE percentile, e.g. 0.2115 = 21st percentile; moves daily
```

Two separate meters apply. **Rate limiting** counts requests (tier-dependent; current price & quota snapshot: free tier available, Base ¥8.88/month, Pro ¥12.88/month — live values at https://open.winmale.com/benefits and `GET https://api.winmale.com/v1/public/pricing`) — that is what batching fixes. **Billing** is measured in EC by the server
per materialized row, **not per request**: batching cuts request count and latency,
but it does not cut EC. Estimate before you pull with
`cli.cost_estimate(name, **params)` (offline, no request), and read the actual charge
back from `cli.last_ec_cost` / `BatchResult.ec_cost`.

## Whole market in a dozen requests

Looping over stocks one by one is the fastest way to hit rate limits. The batch
helpers split the whole A-share market (~5,400 symbols) into paged requests —
roughly a dozen for full coverage (the example prints the exact count). See
`examples/07_stocks_industry_batch.py` and the README section on batch fetching.

## Find an indicator code

- Browse the built-in interface catalog: `cat.search("dividend")` / `cat.metric(code)` after
  `cat = cli.catalog` — codes are verified before use (`cat.metric` returns
  `None` for unknown codes; the screener raises with a `cat.search` hint).
- Full navigation: [docs/INDICATORS.md](INDICATORS.md) (Chinese) — all 3,109 codes
  grouped by data type, with naming grammar and a dead-code warning chapter.

## Unit contract

One rule set across every endpoint: **ratios/returns are decimals** (0.01 = 1%),
**money/prices/market cap are yuan** (statement original currency), **volume is
shares**. Upstream quirks (lot counts, percent-as-number) are normalized; `_raw=True` /
`_units="native"` / `Client(validate=False)` opt out when you need source fidelity.

## Daily K-line depth

Individual stocks and ETFs have daily bars since their first listing day
(earliest date per each interface's `coverage_start` in the API docs); a single
range query is capped at 5 years, 500 bars per call
by default (`Client(max_limit=...)` to adjust).

## Use it from AI agents

- Local MCP server (stdio): `pip install "wmshare[mcp]"` provides the
  `wmshare-mcp` command (published on the official MCP registry). Set up and
  verify with `wmshare-mcp setup --api-key-stdin --market cn` and
  `wmshare-mcp doctor`; `wmshare-mcp --check` verifies the 29-tool registry.
  See [MCP_EN.md](MCP_EN.md) for client configuration and troubleshooting.
- Hosted Streamable HTTP endpoint: `https://api.winmale.com/v1/mcp`; works
  anonymously through the shared public pool (same rules as anonymous
  SDK/SkillHub: shared quota, per-visitor-IP limits, heavy calls may be
  rejected), or add `Authorization: Bearer <MCP Token>` for your own app quota
  (generate in the console MCP page; 90-day default TTL, revoked by rotating
  the API Key or deleting the app).
- Skill + `llms.txt` / `llms-full.txt` are generated from the docs for
  LLM-friendly context. See [docs/AI.md](AI.md).

## Where to go next

English guides: [README.en.md](../README.en.md) ·
[MCP_EN.md](MCP_EN.md) (MCP setup, hosted endpoint, env vars, troubleshooting) ·
[ERRORS_EN.md](ERRORS_EN.md) (error codes, quota/rate-limit handling, single-key auth).

The in-depth documentation is in Chinese:
[GUIDE.md](GUIDE.md) (task recipes, batching, troubleshooting) ·
[INDICATORS.md](INDICATORS.md) (indicator catalog) ·
[API.md](API.md) (286 core endpoints) ·
[examples/](../examples/README.md) (64 runnable numbered examples: guest access
by default, 4 fully offline) ·
[AGENTS.md](../AGENTS.md) and
[SKILL.md](../src/wmshare/skills/wmshare/SKILL.md) for agent integration.

## Shell first: the `wmshare` CLI

No Python needed for the job verbs — each one writes a finished file via
`--out` (`.md`/`.csv`/`.xlsx`; `call --json` prints instead); falls back to
guest access when no credentials are set:

```bash
wmshare screen --where "$ROE_TTM_LAST > 0.15" --out roe.xlsx
wmshare income --top-n 20 --out ./income/
wmshare index trend --keys index.hs300,index.csi500 --out trend.md
wmshare cbond daily --out ./cb/
wmshare call kline.query_bars sym=600519 limit=30 --json   # pass-through for all catalog functions
```

## Disclaimer & license

Data is provided for research reference only and does **not** constitute
investment advice. Code is [BSD-3-Clause](../LICENSE); the cloud data service
requires an open.winmale.com account.
