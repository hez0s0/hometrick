# Scaleway Serverless Functions OAuth 1.0a Signing Proxy — Deployment & Debugging

HomeTrick includes a minimal, stateless TypeScript proxy in `proxy/` designed for **Scaleway Serverless Functions** (France / EU, permanent free tier of 1M requests and 400,000 GB-s/month) so HACS and CLI users can authorise Hattrick access via OAuth PIN without ever needing the developer's `CHPP_CONSUMER_KEY` or `CHPP_CONSUMER_SECRET`.

## Architecture & Privacy

- **Stateless in-memory signing:** The function holds only the developer's `CHPP_CONSUMER_KEY` and `CHPP_CONSUMER_SECRET` as Scaleway Function Secrets.
- **No token storage or caching:** User access tokens (`X-CHPP-Token` / `X-CHPP-Token-Secret`) transit the function strictly in memory to compute the OAuth 1.0a HMAC-SHA1 signature and are never persisted or logged. Every response returns `Cache-Control: no-store`.
- **Read-only scope & endpoint allowlist:** `POST /oauth/request_token` always enforces `oauth_callback=oob` and `scope=""` (strictly read-only CHPP access). `GET /chpp` only forwards the 18 read-only CHPP `file` endpoints HomeTrick uses.
- **Client guard & blocklist:** Every route requires `X-HomeTrick-Client: hometrick/<version> (ha|cli)`, `X-HomeTrick-Timestamp` (within ±5 minutes), and an HMAC-SHA256 `X-HomeTrick-Signature` to deter casual crawlers and replay. An optional `BLOCKED_CLIENTS` environment variable (comma-separated 8-char `client` hashes from the logs) blocks abusive tokens immediately without redeploying.
- **Structured logs:** Each request emits one JSON line: `{"file","action","client","client_app","status","ms","version"}` where `client` is the first 8 hex characters of `SHA-256(access_token)`, `client_app` is the `X-HomeTrick-Client` value, and `version` is `<UTC-date>-<short-git-sha>` stamped during CI deployment (`"dev"` locally). Raw tokens, secrets, PINs, and `Authorization` headers are never logged.
- **Runtime-agnostic core:** `proxy/src/index.ts` and `proxy/src/oauth.ts` use only standard Web APIs (`Request`, `Response`, `fetch`, `crypto.subtle`) with zero runtime dependencies; `proxy/src/scaleway.ts` adapts Scaleway's `{ path, httpMethod, headers, queryStringParameters, body }` event to `handleRequest`.

## Endpoints

| Method & Path | Purpose |
| :--- | :--- |
| `POST /oauth/request_token` | Signs Hattrick `request_token` (`oauth_callback=oob`, `scope=""`) and returns `{ url, request_token, request_token_secret }`. |
| `POST /oauth/access_token` | Accepts `{ request_token, request_token_secret, pin }`, exchanges via Hattrick `access_token`, and returns `{ access_token, access_token_secret }`. |
| `GET /chpp?<query>` | Reads `X-CHPP-Token` and `X-CHPP-Token-Secret` headers, signs `https://chpp.hattrick.org/chppxml.ashx?<query>`, and streams the raw XML back. |

## 1. Run Unit Tests Locally

From the repository root (Node.js 24+ built-in test runner, zero runtime dependencies):

```bash
node --test proxy/test/proxy.test.ts
```

## 2. Build the Deployment Archive

Compile TypeScript to plain ES Module JavaScript in `proxy/dist/` and zip `package.json` + `dist/`:

**Windows (PowerShell):**
```powershell
cd proxy
npm install
npm run build
Compress-Archive -Path package.json, dist -DestinationPath hometrick-proxy.zip -Force
```

**Linux / macOS:**
```bash
cd proxy
npm install
npm run build
zip -r hometrick-proxy.zip package.json dist
```

## 3. Deploy to Scaleway Serverless Functions (EU)

1. Sign in to the [Scaleway Console](https://console.scaleway.com/) and open **Serverless -> Functions**.
2. Create a **Namespace** in an EU region (e.g. `fr-par` Paris or `nl-ams` Amsterdam), e.g. `hometrick`.
3. Inside the namespace, click **Create Function**:
   - **Runtime:** `Node 22` (or latest Node.js runtime available)
   - **Code entry:** **Upload a ZIP** -> select `proxy/hometrick-proxy.zip`
   - **Handler:** `dist/scaleway.handle`
   - **Name:** `hometrick-proxy`
   - **Privacy:** **Public** (clients authenticate per request with their own Hattrick OAuth tokens)
   - **Resources:** `128 MB` RAM, Min scale `0`, Max scale `1`–`5`
4. Under **Secrets** (encrypted environment variables), add:
   - `CHPP_CONSUMER_KEY`
   - `CHPP_CONSUMER_SECRET`
5. Click **Create Function** and wait for status **Ready**.
6. Copy the generated HTTPS endpoint URL, for example:
   ```text
   https://<namespace-id>-hometrick-proxy.functions.fnc.fr-par.scw.cloud
   ```

## 4. Automated Deployment (GitHub Actions)

A workflow at `.github/workflows/deploy-proxy.yml` runs on pushes to `main` touching `proxy/**` and on manual `workflow_dispatch`. It runs `node --test proxy/test/proxy.test.ts`, installs TypeScript in `proxy/` with `npm ci`, builds `dist/`, zips `package.json` and `dist/`, and uploads/deploys the archive to your existing Scaleway function using `scaleway/action-scw`.

### Least-Privilege Scaleway IAM Setup

1. In the [Scaleway Console](https://console.scaleway.com/), open **IAM -> Applications** and create a dedicated application (e.g. `hometrick-proxy-deploy`).
2. Attach an IAM **Policy** scoped **only to the target Project** (not the whole organisation) with:
   - `FunctionsFullAccess` (required to request an upload URL and deploy the function)
   - `ContainerRegistryFullAccess` (required behind the scenes because Scaleway builds and pushes the function container image during deployment)
3. Under that application, generate an **API key** and store the `access_key` and `secret_key` safely (never commit them to git).

### GitHub Actions Secrets

Add these repository secrets under **Settings -> Secrets and variables -> Actions**:

| Secret | Value |
| :--- | :--- |
| `SCW_ACCESS_KEY` | Access key of the dedicated IAM application |
| `SCW_SECRET_KEY` | Secret key of the dedicated IAM application |
| `SCW_DEFAULT_ORGANIZATION_ID` | UUID of the Scaleway Organisation (required by `scw` CLI) |
| `SCW_DEFAULT_PROJECT_ID` | UUID of the Scaleway Project hosting the function namespace |
| `SCW_REGION` | Region of the namespace, e.g. `fr-par` or `nl-ams` |
| `SCW_FUNCTION_ID` | UUID of the existing `hometrick-proxy` function |

The existing function **Secrets** (`CHPP_CONSUMER_KEY` and `CHPP_CONSUMER_SECRET`) are preserved across code-archive deployments.

## 5. Wire the Proxy URL into HomeTrick

- **As the integration default:** Set `DEFAULT_PROXY_URL` in `custom_components/hometrick/const.py` to your deployed `*.functions.fnc.<region>.scw.cloud` URL before cutting a release.
- **Per-environment override (HA or CLI):** Set the `HOMETRICK_PROXY_URL` environment variable (in Home Assistant or `.env`) to point at your function without editing code.

## 6. Verification & Debugging

- **Smoke-check `request_token`:**
  ```powershell
  python -c "from custom_components.hometrick.auth import get_auth_url; print(get_auth_url(proxy_url='https://<namespace-id>-hometrick-proxy.functions.fnc.fr-par.scw.cloud'))"
  ```
  You should receive a dict containing `url`, `request_token`, and `request_token_secret`.
- **Live logs:** In the Scaleway Console, open your function -> **Logs** (Cockpit) to inspect the structured JSON lines (`file`, `action`, `client`, `client_app`, `status`, `ms`, `version`). To ban a noisy token, add its `client` hash to the function's `BLOCKED_CLIENTS` environment variable.
