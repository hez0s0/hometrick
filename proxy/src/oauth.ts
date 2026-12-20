/**
 * Pure Web Crypto OAuth 1.0a (HMAC-SHA1) signing helpers (Web Standards / Node.js).
 */

export interface OAuthHeaderOptions {
  method: string;
  url: string;
  consumerKey: string;
  consumerSecret: string;
  token?: string;
  tokenSecret?: string;
  extraOAuthParams?: Record<string, string>;
  queryParams?: Array<[string, string]>;
  nonce?: string;
  timestamp?: string;
}

const TEXT_ENCODER = new TextEncoder();

const OAUTH_SIGNATURE_METHOD = "HMAC-SHA1";
const OAUTH_VERSION = "1.0";
const OAUTH_HEADER_PREFIX = "OAuth ";
const HMAC_ALGORITHM = "HMAC";
const HMAC_HASH = "SHA-1";
const SHA256_ALGORITHM = "SHA-256";
const DEFAULT_NONCE_BYTES = 16;
const DEFAULT_HASH_PREFIX_LENGTH = 8;
const HTTP_PROTOCOL = "http:";
const HTTPS_PROTOCOL = "https:";
const HTTP_DEFAULT_PORT = "80";
const HTTPS_DEFAULT_PORT = "443";

/** RFC 3986 percent-encoding required by OAuth 1.0a (RFC 5849 Section 3.6). */
export function percentEncode(value: string): string {
  return encodeURIComponent(value).replace(
    /[!'()*]/g,
    (character) => `%${(character.codePointAt(0) ?? 0).toString(16).toUpperCase()}`,
  );
}

/** Generate a cryptographically random hex nonce. */
export function generateNonce(): string {
  const bytes = new Uint8Array(DEFAULT_NONCE_BYTES);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Normalise a URL to scheme://host[:non-default-port]/path per RFC 5849 Section 3.4.1.2. */
export function normaliseBaseUrl(rawUrl: string): string {
  const parsed = new URL(rawUrl);
  const scheme = parsed.protocol.toLowerCase();
  const host = parsed.hostname.toLowerCase();
  const isDefaultPort =
    !parsed.port ||
    (scheme === HTTP_PROTOCOL && parsed.port === HTTP_DEFAULT_PORT) ||
    (scheme === HTTPS_PROTOCOL && parsed.port === HTTPS_DEFAULT_PORT);
  const portSegment = isDefaultPort ? "" : `:${parsed.port}`;
  return `${scheme}//${host}${portSegment}${parsed.pathname}`;
}

/** Construct the RFC 5849 Section 3.4.1 signature base string. */
export function buildSignatureBaseString(
  method: string,
  rawUrl: string,
  params: Array<[string, string]>,
): string {
  // RFC 5849 Section 3.4.1.3.2 requires sorting by encoded key, then encoded value.
  const encodedParams = params
    .map(([key, value]): [string, string] => [percentEncode(key), percentEncode(value)])
    .sort((left, right) => {
      if (left[0] < right[0]) return -1;
      if (left[0] > right[0]) return 1;
      if (left[1] < right[1]) return -1;
      if (left[1] > right[1]) return 1;
      return 0;
    });

  const parameterString = encodedParams
    .map(([key, value]) => `${key}=${value}`)
    .join("&");

  return [
    method.toUpperCase(),
    percentEncode(normaliseBaseUrl(rawUrl)),
    percentEncode(parameterString),
  ].join("&");
}

/** Convert raw signature bytes to standard Base64 without Node Buffer dependencies. */
function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCodePoint(byte);
  }
  return btoa(binary);
}

/** Compute an OAuth 1.0a HMAC-SHA1 signature using native Web Crypto. */
export async function signHmacSha1(
  baseString: string,
  consumerSecret: string,
  tokenSecret = "",
): Promise<string> {
  // RFC 5849 Section 3.4.2 signing key is `percentEncode(consumerSecret)&percentEncode(tokenSecret)`.
  const signingKey = `${percentEncode(consumerSecret)}&${percentEncode(tokenSecret)}`;
  const cryptoKey = await crypto.subtle.importKey(
    "raw",
    TEXT_ENCODER.encode(signingKey),
    { name: HMAC_ALGORITHM, hash: HMAC_HASH },
    false,
    ["sign"],
  );
  const signatureBuffer = await crypto.subtle.sign(
    HMAC_ALGORITHM,
    cryptoKey,
    TEXT_ENCODER.encode(baseString),
  );
  return bytesToBase64(new Uint8Array(signatureBuffer));
}

/** Build a signed OAuth 1.0a `Authorization` header value. */
export async function buildOAuthHeader(options: OAuthHeaderOptions): Promise<string> {
  const oauthParams: Record<string, string> = {
    oauth_consumer_key: options.consumerKey,
    oauth_nonce: options.nonce ?? generateNonce(),
    oauth_signature_method: OAUTH_SIGNATURE_METHOD,
    oauth_timestamp: options.timestamp ?? Math.floor(Date.now() / 1000).toString(),
    oauth_version: OAUTH_VERSION,
    ...options.extraOAuthParams,
  };
  if (options.token) {
    oauthParams.oauth_token = options.token;
  }

  const signatureParams: Array<[string, string]> = [
    ...(options.queryParams ?? []),
    ...Object.entries(oauthParams),
  ];
  const baseString = buildSignatureBaseString(options.method, options.url, signatureParams);
  const signature = await signHmacSha1(
    baseString,
    options.consumerSecret,
    options.tokenSecret ?? "",
  );

  const headerPairs = Object.entries({ ...oauthParams, oauth_signature: signature })
    .sort(([left], [right]) => {
      if (left < right) return -1;
      if (left > right) return 1;
      return 0;
    })
    .map(([key, value]) => `${percentEncode(key)}="${percentEncode(value)}"`);

  return `${OAUTH_HEADER_PREFIX}${headerPairs.join(", ")}`;
}

/** Convert raw bytes to lowercase hex string. */
function bytesToHex(bytes: Uint8Array): string {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Compute an HMAC-SHA256 hex digest using native Web Crypto. */
export async function signHmacSha256Hex(message: string, secret: string): Promise<string> {
  const cryptoKey = await crypto.subtle.importKey(
    "raw",
    TEXT_ENCODER.encode(secret),
    { name: HMAC_ALGORITHM, hash: SHA256_ALGORITHM },
    false,
    ["sign"],
  );
  const signatureBuffer = await crypto.subtle.sign(
    HMAC_ALGORITHM,
    cryptoKey,
    TEXT_ENCODER.encode(message),
  );
  return bytesToHex(new Uint8Array(signatureBuffer));
}

/** Constant-time string comparison to avoid timing leaks on HMAC checks. */
export function timingSafeEqual(left: string, right: string): boolean {
  if (left.length !== right.length) {
    return false;
  }
  let diff = 0;
  for (let index = 0; index < left.length; index += 1) {
    diff |= (left.codePointAt(index) ?? 0) ^ (right.codePointAt(index) ?? 0);
  }
  return diff === 0;
}

/** Return the first `length` hex characters of SHA-256(value) for anonymous log correlation. */
export async function sha256Prefix(
  value: string,
  length = DEFAULT_HASH_PREFIX_LENGTH,
): Promise<string> {
  if (!value) {
    return "";
  }
  const digest = await crypto.subtle.digest(SHA256_ALGORITHM, TEXT_ENCODER.encode(value));
  return bytesToHex(new Uint8Array(digest)).slice(0, length);
}
