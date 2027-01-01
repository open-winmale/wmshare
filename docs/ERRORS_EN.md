# Errors, Quotas, and Authentication (English)

This page is a practical English guide to runtime errors, quota/rate-limit handling, and
single API Key authentication. The exhaustive generated Chinese error-code reference is
[docs/ERRORS.md](ERRORS.md); exception definitions live in
[`src/wmshare/errors.py`](../src/wmshare/errors.py).

## Exception hierarchy

All SDK exceptions inherit `WmshareError` (`RuntimeError`) and expose `code` and usually
`status`. `CatalogError` also inherits `KeyError`.

| Exception | Parent | Typical trigger | Retry? |
|---|---|---|---|
| `WmshareError` | `RuntimeError` | Base class for all SDK errors (`code`/`status`) | — |
| `AuthError` | `WmshareError` | Missing/invalid/rejected credentials (OAuth 400/401/403, guest 401/403/429, `ip_banned`) | No |
| `UsageError` | `WmshareError` | Invalid call shape/parameters/options | No |
| `LimitError` | `WmshareError` | Request size/window limits; HTTP 429 rate limits | Depends on `code` (`rate_limited` yes) |
| `QuotaError` | `LimitError` | Persistent quota exhaustion (wallet/daily/insight credits) | **No** |
| `TransportError` | `WmshareError` | Connection/timeout after retries | Yes |
| `ServerError` | `WmshareError` | Server 5xx | Yes |
| `ApiError` | `WmshareError` | Business error (`success=false` or other 4xx) | Depends on `status` |
| `DataError` | `WmshareError` | Unit/magnitude or relationship invariant guard failed | No |
| `StreamResetError` | `WmshareError` | Notice-stream progress older than retention | No (reset progress) |
| `CatalogError` | `WmshareError`, `KeyError` | Unknown function/metric/domain/contract | No |

Programmatic classification should use `err.code` (and `err.status` when relevant).
`QuotaError` is a subclass of `LimitError`, so `except LimitError` catches both; use
`except QuotaError` first when you must not retry.

## Single API Key authentication errors

The SDK supports **single API Key v2** (`api_key=` / `WMSHARE_API_KEY`, recommended) and
the **legacy pair** (`client_id` + `client_secret` / `WMSHARE_CLIENT_ID` +
`WMSHARE_CLIENT_SECRET`). They are mutually exclusive: passing both raises
`UsageError(code="config")` with a message to choose one. A partial legacy pair raises
`AuthError(code="config")` requiring both values.

Resolution order in `Client.from_env()`: explicit arguments > environment variables
(single key wins over the pair) > credentials file (`WMSHARE_CREDENTIALS`, default
`~/.wmshare/credentials.env`). Guest fallback happens only when all credentials are
absent and `WMSHARE_DISABLE_ANON` is not truthy.

| `code` | Meaning | What to do |
|---|---|---|
| `config` | Missing/malformed credentials or client configuration (including mixed single key + legacy pair) | Follow the message guidance; configure one credential mode only. |
| `credential_required` | MCP boundary rejected a request without usable credentials | Run `wmshare-mcp setup --api-key-stdin --market cn` or configure env/file credentials. |
| `invalid_api_key` (service code, status 401) | The single API Key was rejected (revoked, expired, or rotated) | Create/rotate a key under open.winmale.com **My Applications → API Keys**, update `WMSHARE_API_KEY` or rerun setup, then `wmshare-mcp doctor`. |
| `oauth_denied` | OAuth token request was denied (typically invalid legacy pair) | Verify `client_id`/`client_secret` or the API key; check the application status. |
| `denied` | HTTP 401/403 fallback code | Verify credentials and app permissions. |
| `policy_denied` | App/interface permission scope restriction (e.g. `POLICY_DENIED`) | Check permissions at open.winmale.com; changing AppID alone does not solve it; avoid retrying. |
| `ip_banned` | Guest access banned for the source network | Configure your own credentials. |
| `credential_mode` | Credentials file is readable by group/other and `WMSHARE_STRICT_CRED_MODE=1` | `chmod 600 ~/.wmshare/credentials.env`. |
| `visitor_ip_missing` | Anonymous hosted MCP request without the gateway-signed visitor identity | Access the `/v1/mcp` endpoint or use an MCP Token. |

Every auth/quota/rate-limit message includes actionable guidance (console URL,
environment variables, and credential file location). API keys and secrets are redacted
from upstream error details before they enter exception messages or MCP error envelopes.

## Quota vs rate limits

Two separate meters apply:

- **Rate limiting** counts HTTP requests (HTTP 429 `rate_limited`). Retrying after the
  window/backoff works; batching reduces request count.
- **Billing (EC)** is measured per materialized row on the server. Batching saves
  requests, not EC; use `cli.cost_estimate(...)` before large calls and read actual usage
  from `cli.last_ec_cost` / `BatchResult.ec_cost`.

### Persistent quota exhaustion — `QuotaError` (do not retry)

Server-side codes (passed through in `err.code`):

| `code` | Meaning |
|---|---|
| `EC_BALANCE_EXHAUSTED` | Weekly EC wallet balance exhausted |
| `DAILY_EC_CAP_EXCEEDED` | Daily EC consumption cap reached |
| `INSIGHT_CREDIT_EXHAUSTED` | Insight credits exhausted |
| `DAILY_INSIGHT_CREDIT_CAP_EXCEEDED` | Daily insight credit cap reached |

Recovery options:

- Switch to the platform default app credentials (it still receives a weekly quota,
  refilled every Monday);
- Self-built extra apps have a one-time quota and do not participate in weekly refills;
- Upgrade membership or recharge EC at open.winmale.com.

Guest access (`Client.from_env()` with no credentials) shares a public quota across all
guest users: retrying does not help, and there is no default app to switch to or weekly
refill. Retry later or sign up for a free account and configure credentials.

The SDK suppresses automatic retries for these terminal codes; `batch_all` /
`batch_iter` stop and report the completed count plus a resume slice such as
`codes[start:]` (and `batch_all(name, codes[start:])` guidance).

### Rate limits — `LimitError` (retryable)

| `code` / status | Meaning | Handling |
|---|---|---|
| `rate_limited` (HTTP 429) | Request-count rate limit; transient (`RATE_LIMITED`) | Back off using `retry_after` / `Retry-After`; reduce request count with `batch_all`, `batch_iter`, or native batch routes. In MCP, `wmshare_batch` returns `partial=true`, `completed`, `resume_start`, `resume_symbols`, and `retry_after_seconds`. |
| `ip_rate_limited` (HTTP 429, `IP_RATE_LIMITED`) | Guest access: source-network request limit reached | Retry later; batch; configure own credentials for stability. |
| `pool_unavailable` (HTTP 429, `APP_SUSPENDED`) | Guest access: server suspended the guest quota | Retry later; configure own credentials. |
| `limit` / `range` / `window` | Client-side request size/date/window pre-check (`LimitError` / `UsageError`) | Narrow ranges or raise `Client(max_limit=...)`; split batches. |
| `ec_budget` | MCP per-call EC cap (`WMSHARE_MCP_MAX_EC`) exceeded after the call | Narrow the request, use `output=summary/count`, or raise the deployment cap. |

### Other common codes

| `code` | Meaning / action |
|---|---|
| `params` | Invalid parameter name/type/value. Fix per message or check `wmshare_contract`. |
| `config` | Invalid client option or credential configuration. |
| `catalog` / `function` / `metric` | Unknown catalog entry or metric code; search with `cat.search` / `wmshare_search` first. |
| `batch_missing` | Batch response omitted requested symbols; verify symbols/status or use `truncated`. |
| `batch` | Batch response was not a MAP / malformed. |
| `gateway_policy` | MCP gateway blocked a side-effecting route (`cbond.figures`, `cbond.article`); use the local Python SDK. |
| `network` | Network failure after retries; check connectivity/proxy (`HTTPS_PROXY`) and retry. |
| `server` / `http` / `response` | Server/HTTP/response error; retry transient errors, report persistent ones. |
| `index_not_found` | Query index snapshot missing (server 500); omit `idx` to use the latest index or re-fetch `INDEX_KEYS()`. |
| `invariant` / `units` / `unit` | Data-guard or unit-contract failure; verify units/definitions; diagnostic escape hatches: `_raw=True`, `_units="native"`, `Client(validate=False)`. |
| `pandas` / `extra` | Optional dependency missing (`pandas`, Excel/figure extras); install as directed in the message. |

## Handling patterns

```python
import time

from wmshare import DataError, LimitError, QuotaError
from wmshare.errors import ServerError, TransportError

try:
    rows = cli.kline.bars("600519", n=120)
except QuotaError:
    ...                       # persistent: switch app / wait for refill / upgrade; do not retry
except LimitError as e:       # 429 rate limit: wait and back off
    time.sleep(getattr(e, "retry_after", None) or 1.0)
except (TransportError, ServerError):
    ...                       # transient network/server failure: retry with backoff
except DataError:
    ...                       # data guard: check units/definitions before switching endpoints
```

For batch calls, prefer `batch_all(..., on_batch_error="skip")` and resume from the
reported failure position rather than retrying completed symbols. In MCP, follow
`error.fix` and `meta.next_action` in the error envelope.

## Notes for maintainers

`docs/ERRORS.md` is generated by `tools/gen_errors.py` from `code="..."` literals in
`src/wmshare/**/*.py` plus the quota-code registry; do not hand-edit it. This English
page is maintained alongside the runtime guidance and should stay consistent with the
exception classes and error codes above.
