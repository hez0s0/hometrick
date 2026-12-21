/**
 * Stateless OAuth 1.0a signing proxy handler for HomeTrick.
 *
 * Signs Hattrick CHPP requests in memory using server environment secrets
 * (`CHPP_CONSUMER_KEY`, `CHPP_CONSUMER_SECRET`) without storing user tokens.
 */

import {
  buildOAuthHeader,
  sha256Prefix,
  signHmacSha256Hex,
  timingSafeEqual,
} from "./oauth.ts";
import { PROXY_VERSION } from "./version.ts";

export interface Env {
  CHPP_CONSUMER_KEY: string;
  CHPP_CONSUMER_SECRET: string;
  BLOCKED_CLIENTS?: string;
}

export interface ProxyDependencies {
  fetchImpl?: typeof fetch;
  log?: (line: string) => void;
  nowMs?: () => number;
}

const HATTRICK_REQUEST_TOKEN_URL = "https://chpp.hattrick.org/oauth/request_token.ashx";
const HATTRICK_AUTHORIZE_URL = "https://chpp.hattrick.org/oauth/authorize.aspx";
const HATTRICK_ACCESS_TOKEN_URL = "https://chpp.hattrick.org/oauth/access_token.ashx";
const HATTRICK_CHPP_URL = "https://chpp.hattrick.org/chppxml.ashx";

const ROUTE_REQUEST_TOKEN = "/oauth/request_token";
const ROUTE_ACCESS_TOKEN = "/oauth/access_token";
const ROUTE_CHPP = "/chpp";
const ROOT_PATH = "/";
const ROOT_LOG_LABEL = "root";

const METHOD_GET = "GET";
const METHOD_POST = "POST";

const HEADER_AUTHORIZATION = "Authorization";
const HEADER_CONTENT_TYPE = "Content-Type";
const HEADER_CACHE_CONTROL = "Cache-Control";
const HEADER_CHPP_TOKEN = "X-CHPP-Token";
const HEADER_CHPP_TOKEN_SECRET = "X-CHPP-Token-Secret";
const HEADER_CLIENT = "X-HomeTrick-Client";
const HEADER_TIMESTAMP = "X-HomeTrick-Timestamp";
const HEADER_SIGNATURE = "X-HomeTrick-Signature";
const HEADER_REAL_IP = "X-Real-IP";
const HEADER_FORWARDED_FOR = "X-Forwarded-For";
const HEADER_RETRY_AFTER = "Retry-After";

// Public HMAC salt deters casual probes and replay, not a secret against repo readers.
const PROXY_CLIENT_SALT = "hometrick-proxy-v1";
const CLIENT_ID_PATTERN = /^hometrick\/[\w.-]+ \((ha|cli)\)$/;
const TIMESTAMP_PATTERN = /^\d+$/;
const MAX_TIMESTAMP_SKEW_SECONDS = 300;
const OAUTH_RATE_LIMIT_MAX = 10;
const OAUTH_RATE_LIMIT_WINDOW_MS = 60_000;
const OAUTH_RATE_LIMIT_MAX_BUCKETS = 1000;

interface RateBucket {
  count: number;
  resetAtMs: number;
}

// shortcut: in-memory per-instance counter resets on cold starts; move to Edge Services or Redis if spam outgrows max_scale.
const oauthRateBuckets = new Map<string, RateBucket>();

const ALLOWED_CHPP_FILES = new Set([
  "arenadetails",
  "economy",
  "fans",
  "leaguedetails",
  "leaguefixtures",
  "live",
  "matchdetails",
  "matches",
  "matchlineup",
  "matchorders",
  "players",
  "stafflist",
  "teamdetails",
  "training",
  "transfersteam",
  "translations",
  "youthplayerlist",
  "youthteamdetails",
]);

const CONTENT_TYPE_JSON = "application/json; charset=utf-8";
const CONTENT_TYPE_XML = "text/xml; charset=utf-8";
const CACHE_CONTROL_NO_STORE = "no-store";

const OAUTH_CALLBACK_OOB = "oob";
const PARAM_OAUTH_TOKEN = "oauth_token";
const PARAM_OAUTH_TOKEN_SECRET = "oauth_token_secret";
const PARAM_SCOPE = "scope";
const PARAM_FILE = "file";
const PARAM_ACTION_TYPE = "actionType";
const PARAM_ACTION = "action";

const CLIENT_HASH_PREFIX_LENGTH = 8;
const READ_ONLY_SCOPE = "";

/** Build a JSON response with `Cache-Control: no-store` so auth payloads are never cached. */
function jsonResponse(
  payload: Record<string, unknown>,
  status = 200,
  extraHeaders?: Record<string, string>,
): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      [HEADER_CONTENT_TYPE]: CONTENT_TYPE_JSON,
      [HEADER_CACHE_CONTROL]: CACHE_CONTROL_NO_STORE,
      ...extraHeaders,
    },
  });
}

function extractClientIp(request: Request): string {
  const realIp = (request.headers.get(HEADER_REAL_IP) ?? "").trim();
  if (realIp) {
    return realIp;
  }
  const forwarded = (request.headers.get(HEADER_FORWARDED_FOR) ?? "")
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  return forwarded.at(-1) ?? "unknown";
}

/** Return `Retry-After` seconds when an IP exceeds the OAuth rate limit, or `null` if allowed. */
function checkOAuthRateLimit(clientIp: string, nowMs: number): number | null {
  const existing = oauthRateBuckets.get(clientIp);
  if (existing && nowMs < existing.resetAtMs) {
    if (existing.count >= OAUTH_RATE_LIMIT_MAX) {
      return Math.max(1, Math.ceil((existing.resetAtMs - nowMs) / 1000));
    }
    existing.count += 1;
    return null;
  }

  if (oauthRateBuckets.size >= OAUTH_RATE_LIMIT_MAX_BUCKETS) {
    for (const [key, bucket] of oauthRateBuckets) {
      if (nowMs >= bucket.resetAtMs) {
        oauthRateBuckets.delete(key);
      }
    }
    if (oauthRateBuckets.size >= OAUTH_RATE_LIMIT_MAX_BUCKETS) {
      const oldestKey = oauthRateBuckets.keys().next().value;
      if (oldestKey !== undefined) {
        oauthRateBuckets.delete(oldestKey);
      }
    }
  }

  oauthRateBuckets.set(clientIp, { count: 1, resetAtMs: nowMs + OAUTH_RATE_LIMIT_WINDOW_MS });
  return null;
}

/** Start OAuth 1.0a PIN flow (`oauth_callback=oob`) and enforce strictly read-only `scope=""`. */
async function handleRequestToken(env: Env, fetchImpl: typeof fetch): Promise<Response> {
  const authorization = await buildOAuthHeader({
    method: METHOD_POST,
    url: HATTRICK_REQUEST_TOKEN_URL,
    consumerKey: env.CHPP_CONSUMER_KEY,
    consumerSecret: env.CHPP_CONSUMER_SECRET,
    extraOAuthParams: { oauth_callback: OAUTH_CALLBACK_OOB },
  });

  const upstream = await fetchImpl(HATTRICK_REQUEST_TOKEN_URL, {
    method: METHOD_POST,
    headers: { [HEADER_AUTHORIZATION]: authorization },
  });
  if (!upstream.ok) {
    return jsonResponse({ error: "Upstream request_token failed" }, upstream.status);
  }

  const parsed = new URLSearchParams(await upstream.text());
  const requestToken = parsed.get(PARAM_OAUTH_TOKEN) ?? "";
  const requestTokenSecret = parsed.get(PARAM_OAUTH_TOKEN_SECRET) ?? "";
  if (!requestToken || !requestTokenSecret) {
    return jsonResponse({ error: "Incomplete request_token response from Hattrick" }, 502);
  }

  const authorizeUrl = new URL(HATTRICK_AUTHORIZE_URL);
  authorizeUrl.searchParams.set(PARAM_OAUTH_TOKEN, requestToken);
  authorizeUrl.searchParams.set(PARAM_SCOPE, READ_ONLY_SCOPE);

  return jsonResponse({
    url: authorizeUrl.toString(),
    request_token: requestToken,
    request_token_secret: requestTokenSecret,
  });
}

/** Exchange a user's OAuth 1.0a request token pair and verifier PIN for permanent access tokens. */
async function handleAccessToken(
  request: Request,
  env: Env,
  fetchImpl: typeof fetch,
): Promise<Response> {
  let body: Record<string, unknown>;
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return jsonResponse({ error: "Invalid JSON body" }, 400);
  }

  const requestToken = typeof body.request_token === "string" ? body.request_token.trim() : "";
  const requestTokenSecret =
    typeof body.request_token_secret === "string" ? body.request_token_secret.trim() : "";
  const pin = typeof body.pin === "string" ? body.pin.trim() : "";
  if (!requestToken || !requestTokenSecret || !pin) {
    return jsonResponse(
      { error: "request_token, request_token_secret, and pin are required" },
      400,
    );
  }

  const authorization = await buildOAuthHeader({
    method: METHOD_POST,
    url: HATTRICK_ACCESS_TOKEN_URL,
    consumerKey: env.CHPP_CONSUMER_KEY,
    consumerSecret: env.CHPP_CONSUMER_SECRET,
    token: requestToken,
    tokenSecret: requestTokenSecret,
    extraOAuthParams: { oauth_verifier: pin },
  });

  const upstream = await fetchImpl(HATTRICK_ACCESS_TOKEN_URL, {
    method: METHOD_POST,
    headers: { [HEADER_AUTHORIZATION]: authorization },
  });
  if (!upstream.ok) {
    return jsonResponse({ error: "Upstream access_token failed" }, upstream.status);
  }

  const parsed = new URLSearchParams(await upstream.text());
  const accessToken = parsed.get(PARAM_OAUTH_TOKEN) ?? "";
  const accessTokenSecret = parsed.get(PARAM_OAUTH_TOKEN_SECRET) ?? "";
  if (!accessToken || !accessTokenSecret) {
    return jsonResponse({ error: "Incomplete access_token response from Hattrick" }, 502);
  }

  return jsonResponse({
    access_token: accessToken,
    access_token_secret: accessTokenSecret,
  });
}

/** Parse comma-separated blocked client token hashes from environment configuration. */
function parseBlockedClients(raw?: string): Set<string> {
  if (!raw) {
    return new Set();
  }
  return new Set(
    raw
      .split(",")
      .map((entry) => entry.trim().toLowerCase())
      .filter((entry) => entry.length > 0),
  );
}

/** Verify HomeTrick client header format, timestamp freshness, and HMAC-SHA256 signature. */
async function verifyClientRequest(
  request: Request,
  path: string,
  nowMs: number,
): Promise<boolean> {
  const clientHeader = (request.headers.get(HEADER_CLIENT) ?? "").trim();
  const timestampRaw = (request.headers.get(HEADER_TIMESTAMP) ?? "").trim();
  const signature = (request.headers.get(HEADER_SIGNATURE) ?? "").trim().toLowerCase();
  if (
    !CLIENT_ID_PATTERN.test(clientHeader) ||
    !TIMESTAMP_PATTERN.test(timestampRaw) ||
    !signature
  ) {
    return false;
  }

  const timestampSeconds = Number(timestampRaw);
  const nowSeconds = Math.floor(nowMs / 1000);
  if (Math.abs(nowSeconds - timestampSeconds) > MAX_TIMESTAMP_SKEW_SECONDS) {
    return false;
  }

  const payload = `${timestampRaw}:${request.method.toUpperCase()}:${path}:${clientHeader}`;
  const expected = await signHmacSha256Hex(payload, PROXY_CLIENT_SALT);
  return timingSafeEqual(signature, expected);
}

/** Sign and stream a single `GET /chpp` request to Hattrick without persisting user tokens. */
async function handleChppProxy(
  request: Request,
  url: URL,
  env: Env,
  fetchImpl: typeof fetch,
  clientHash: string,
): Promise<Response> {
  const chppFile = (url.searchParams.get(PARAM_FILE) ?? "").trim().toLowerCase();
  if (!ALLOWED_CHPP_FILES.has(chppFile)) {
    return jsonResponse({ error: "CHPP file not allowed" }, 403);
  }

  const token = (request.headers.get(HEADER_CHPP_TOKEN) ?? "").trim();
  const tokenSecret = (request.headers.get(HEADER_CHPP_TOKEN_SECRET) ?? "").trim();
  if (!token || !tokenSecret) {
    return jsonResponse({ error: "Missing X-CHPP-Token or X-CHPP-Token-Secret header" }, 401);
  }

  if (parseBlockedClients(env.BLOCKED_CLIENTS).has(clientHash)) {
    return jsonResponse({ error: "Forbidden" }, 403);
  }

  const queryEntries = Array.from(url.searchParams.entries());
  const upstreamUrl = url.search ? `${HATTRICK_CHPP_URL}${url.search}` : HATTRICK_CHPP_URL;
  const authorization = await buildOAuthHeader({
    method: METHOD_GET,
    url: HATTRICK_CHPP_URL,
    consumerKey: env.CHPP_CONSUMER_KEY,
    consumerSecret: env.CHPP_CONSUMER_SECRET,
    token,
    tokenSecret,
    queryParams: queryEntries,
  });

  const upstream = await fetchImpl(upstreamUrl, {
    method: METHOD_GET,
    headers: { [HEADER_AUTHORIZATION]: authorization },
  });

  const contentType = upstream.headers.get(HEADER_CONTENT_TYPE) ?? CONTENT_TYPE_XML;
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      [HEADER_CONTENT_TYPE]: contentType,
      [HEADER_CACHE_CONTROL]: CACHE_CONTROL_NO_STORE,
    },
  });
}

/**
 * Main request router with structured per-request JSON logging.
 * Accepts injectable `deps` so unit tests run directly in Node or Deno without network I/O.
 */
export async function handleRequest(
  request: Request,
  env: Env,
  deps: ProxyDependencies = {},
): Promise<Response> {
  const nowFn = deps.nowMs ?? Date.now;
  const startMs = nowFn();
  const fetchImpl = deps.fetchImpl ?? fetch;
  const log = deps.log ?? ((line: string) => console.log(line));

  const url = new URL(request.url);
  let pathEnd = url.pathname.length;
  while (pathEnd > 0 && url.pathname[pathEnd - 1] === "/") {
    pathEnd -= 1;
  }
  const path = url.pathname.slice(0, pathEnd) || ROOT_PATH;
  const tokenHeader = (request.headers.get(HEADER_CHPP_TOKEN) ?? "").trim();
  const clientApp = (request.headers.get(HEADER_CLIENT) ?? "").trim();
  // Hash once for both optional blocklist checks and anonymous log correlation.
  const clientHash = await sha256Prefix(tokenHeader, CLIENT_HASH_PREFIX_LENGTH);

  let fileLabel = path.replace(/^\//, "") || ROOT_LOG_LABEL;
  let actionLabel = "";
  let response: Response = jsonResponse({ error: "Not found" }, 404);

  try {
    if (!env.CHPP_CONSUMER_KEY || !env.CHPP_CONSUMER_SECRET) {
      response = jsonResponse({ error: "Proxy consumer secrets are not configured" }, 500);
      return response;
    }

    if (!(await verifyClientRequest(request, path, startMs))) {
      response = jsonResponse({ error: "Forbidden" }, 403);
      return response;
    }

    if (path === ROUTE_REQUEST_TOKEN || path === ROUTE_ACCESS_TOKEN) {
      if (request.method !== METHOD_POST) {
        response = jsonResponse({ error: "Method not allowed" }, 405);
        return response;
      }
      const retryAfter = checkOAuthRateLimit(extractClientIp(request), startMs);
      if (retryAfter !== null) {
        response = jsonResponse(
          { error: "Too many requests" },
          429,
          { [HEADER_RETRY_AFTER]: String(retryAfter) },
        );
        return response;
      }
      response =
        path === ROUTE_REQUEST_TOKEN
          ? await handleRequestToken(env, fetchImpl)
          : await handleAccessToken(request, env, fetchImpl);
      return response;
    }

    if (path === ROUTE_CHPP) {
      fileLabel = url.searchParams.get(PARAM_FILE) ?? "";
      actionLabel =
        url.searchParams.get(PARAM_ACTION_TYPE) ?? url.searchParams.get(PARAM_ACTION) ?? "";
      if (request.method !== METHOD_GET) {
        response = jsonResponse({ error: "Method not allowed" }, 405);
        return response;
      }
      response = await handleChppProxy(request, url, env, fetchImpl, clientHash);
      return response;
    }

    return response;
  } finally {
    log(
      JSON.stringify({
        file: fileLabel,
        action: actionLabel,
        client: clientHash,
        client_app: clientApp,
        status: response.status,
        ms: nowFn() - startMs,
        version: PROXY_VERSION,
      }),
    );
  }
}
