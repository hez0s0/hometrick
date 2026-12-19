# Scaleway Serverless Functions OAuth 1.0a Signing Proxy — Deployment & Debugging

HomeTrick includes a minimal, stateless TypeScript proxy in `proxy/` designed for **Scaleway Serverless Functions** (France / EU, permanent free tier of 1M requests and 400,000 GB-s/month) so HACS and CLI users can authorise Hattrick access via OAuth PIN without ever needing the developer's `CHPP_CONSUMER_KEY` or `CHPP_CONSUMER_SECRET`.

## Architecture & Privacy

- **Stateless in-memory signing:** The function holds only the developer's `CHPP_CONSUMER_KEY` and `CHPP_CONSUMER_SECRET` as Scaleway Function Secrets.
- **No token storage or caching:** User access tokens (`X-CHPP-Token` / `X-CHPP-Token-Secret`) transit the function strictly in memory to compute the OAuth 1.0a HMAC-SHA1 signature and are never persisted or logged. Every response returns `Cache-Control: no-store`.
- **Read-only scope:** `POST /oauth/request_token` always enforces `oauth_callback=oob` and `scope=""` (strictly read-only CHPP access).
- **Structured logs:** Each request emits one JSON line: `{"file","action","client","status","ms"}` where `client` is the first 8 hex characters of `SHA-256(access_token)`. Raw tokens, secrets, PINs, and `Authorization` headers are never logged.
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

## 4. Wire the Proxy URL into HomeTrick

- **As the integration default:** Set `DEFAULT_PROXY_URL` in `custom_components/hometrick/const.py` to your deployed `*.functions.fnc.<region>.scw.cloud` URL before cutting a release.
- **Per-environment override (HA or CLI):** Set the `HOMETRICK_PROXY_URL` environment variable (in Home Assistant or `.env`) to point at your function without editing code.

## 5. Verification & Debugging

- **Smoke-check `request_token`:**
  ```powershell
  curl.exe -i -X POST https://<namespace-id>-hometrick-proxy.functions.fnc.fr-par.scw.cloud/oauth/request_token
  ```
  You should receive HTTP `200` with JSON containing `url`, `request_token`, and `request_token_secret`.
- **Live logs:** In the Scaleway Console, open your function -> **Logs** (Cockpit) to inspect the structured JSON lines (`file`, `action`, `client`, `status`, `ms`).
