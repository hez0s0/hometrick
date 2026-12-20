/**
 * Scaleway Serverless Functions (Node.js) adapter for the HomeTrick OAuth 1.0a signing proxy.
 *
 * Translates Scaleway's HTTP `event` into a standard Web `Request`, delegates to `handleRequest`,
 * and returns Scaleway's `{ statusCode, headers, body }` response object.
 */

import { handleRequest, type Env, type ProxyDependencies } from "./index.ts";

// Minimal ambient declaration so TypeScript type-checks cleanly without installing @types/node.
declare const process: {
  env: Record<string, string | undefined>;
};

export interface ScalewayEvent {
  path?: string;
  httpMethod?: string;
  headers?: Record<string, string | undefined>;
  queryStringParameters?: Record<string, string | undefined>;
  body?: string | null;
}

export interface ScalewayResponse {
  statusCode: number;
  headers: Record<string, string>;
  body: string;
}

const ENV_CONSUMER_KEY = "CHPP_CONSUMER_KEY";
const ENV_CONSUMER_SECRET = "CHPP_CONSUMER_SECRET";
const ENV_BLOCKED_CLIENTS = "BLOCKED_CLIENTS";
const PLACEHOLDER_ORIGIN = "https://proxy.local";
const METHOD_GET = "GET";
const METHOD_HEAD = "HEAD";
const ROOT_PATH = "/";

function readEnv(): Env {
  return {
    CHPP_CONSUMER_KEY: process.env[ENV_CONSUMER_KEY] ?? "",
    CHPP_CONSUMER_SECRET: process.env[ENV_CONSUMER_SECRET] ?? "",
    BLOCKED_CLIENTS: process.env[ENV_BLOCKED_CLIENTS] ?? "",
  };
}

/** Convert a Scaleway Serverless Function HTTP event into a Web Standards `Request`. */
export function eventToRequest(event: ScalewayEvent): Request {
  const method = (event.httpMethod ?? METHOD_GET).toUpperCase();
  const url = new URL(event.path || ROOT_PATH, PLACEHOLDER_ORIGIN);

  for (const [key, value] of Object.entries(event.queryStringParameters ?? {})) {
    if (value !== undefined) {
      url.searchParams.set(key, value);
    }
  }

  const headers = new Headers();
  for (const [key, value] of Object.entries(event.headers ?? {})) {
    if (value !== undefined) {
      headers.set(key, value);
    }
  }

  const hasBody = method !== METHOD_GET && method !== METHOD_HEAD && event.body != null;
  return new Request(url.toString(), {
    method,
    headers,
    body: hasBody ? event.body : undefined,
  });
}

/** Scaleway Serverless Functions entrypoint (`dist/scaleway.handle`). */
export async function handle(
  event: ScalewayEvent,
  _context?: unknown,
  deps?: ProxyDependencies,
): Promise<ScalewayResponse> {
  const request = eventToRequest(event);
  const response = await handleRequest(request, readEnv(), deps);

  const headers: Record<string, string> = {};
  response.headers.forEach((value, key) => {
    headers[key] = value;
  });

  return {
    statusCode: response.status,
    headers,
    body: await response.text(),
  };
}
