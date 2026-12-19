import assert from "node:assert/strict";
import test from "node:test";

import { handleRequest, type Env } from "../src/index.ts";
import { handle as scalewayHandle } from "../src/scaleway.ts";
import {
  buildOAuthHeader,
  buildSignatureBaseString,
  percentEncode,
  sha256Prefix,
  signHmacSha1,
} from "../src/oauth.ts";

const TEST_ENV: Env = {
  CHPP_CONSUMER_KEY: "test_consumer_key",
  CHPP_CONSUMER_SECRET: "test_consumer_secret",
};

test("RFC 5849 Section 3.4 OAuth 1.0a HMAC-SHA1 signature test vector", async () => {
  // Known OAuth 1.0a test vector (RFC 5849 style)
  assert.equal(percentEncode("Ladies + Gentlemen"), "Ladies%20%2B%20Gentlemen");
  assert.equal(percentEncode("An encoded string!"), "An%20encoded%20string%21");

  const baseString = buildSignatureBaseString(
    "GET",
    "http://photos.example.net:80/photos",
    [
      ["file", "vacation.jpg"],
      ["size", "original"],
      ["oauth_consumer_key", "dpf43f3p2l4k3l03"],
      ["oauth_token", "nnch734d00sl2jdk"],
      ["oauth_signature_method", "HMAC-SHA1"],
      ["oauth_timestamp", "1191242096"],
      ["oauth_nonce", "kllo9940pd9333jh"],
      ["oauth_version", "1.0"],
    ],
  );
  const expectedBase =
    "GET&http%3A%2F%2Fphotos.example.net%2Fphotos&" +
    "file%3Dvacation.jpg%26oauth_consumer_key%3Ddpf43f3p2l4k3l03%26" +
    "oauth_nonce%3Dkllo9940pd9333jh%26oauth_signature_method%3DHMAC-SHA1%26" +
    "oauth_timestamp%3D1191242096%26oauth_token%3Dnnch734d00sl2jdk%26" +
    "oauth_version%3D1.0%26size%3Doriginal";
  assert.equal(baseString, expectedBase);

  const signature = await signHmacSha1(baseString, "kd94hf93k423kf44", "pfkkdhi9sl3r4s00");
  assert.equal(signature, "tR3+Ty81lMeYAr/Fid0kMTYa/WM=");

  const header = await buildOAuthHeader({
    method: "GET",
    url: "http://photos.example.net/photos",
    consumerKey: "dpf43f3p2l4k3l03",
    consumerSecret: "kd94hf93k423kf44",
    token: "nnch734d00sl2jdk",
    tokenSecret: "pfkkdhi9sl3r4s00",
    queryParams: [
      ["file", "vacation.jpg"],
      ["size", "original"],
    ],
    nonce: "kllo9940pd9333jh",
    timestamp: "1191242096",
  });
  assert.match(header, /^OAuth /);
  assert.match(header, /oauth_signature="tR3%2BTy81lMeYAr%2FFid0kMTYa%2FWM%3D"/);
});

test("POST /oauth/request_token signs upstream call and enforces read-only scope", async () => {
  const captured: Array<{ url: string; init?: RequestInit }> = [];
  const logs: string[] = [];

  const response = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/oauth/request_token", { method: "POST" }),
    TEST_ENV,
    {
      fetchImpl: async (input, init) => {
        captured.push({ url: String(input), init });
        return new Response("oauth_token=req_tok_123&oauth_token_secret=req_sec_456", {
          status: 200,
        });
      },
      log: (line) => logs.push(line),
    },
  );

  assert.equal(response.status, 200);
  const body = (await response.json()) as Record<string, string>;
  assert.equal(body.request_token, "req_tok_123");
  assert.equal(body.request_token_secret, "req_sec_456");
  assert.equal(
    body.url,
    "https://chpp.hattrick.org/oauth/authorize.aspx?oauth_token=req_tok_123&scope=",
  );
  assert.equal(captured.length, 1);
  assert.equal(captured[0].url, "https://chpp.hattrick.org/oauth/request_token.ashx");
  const authHeader = new Headers(captured[0].init?.headers).get("Authorization") ?? "";
  assert.match(authHeader, /oauth_callback="oob"/);
  assert.match(authHeader, /oauth_consumer_key="test_consumer_key"/);

  assert.equal(logs.length, 1);
  const entry = JSON.parse(logs[0]) as Record<string, unknown>;
  assert.equal(entry.file, "oauth/request_token");
  assert.equal(entry.status, 200);
  assert.equal(entry.client, "");
  assert.ok(!logs[0].includes("req_tok_123"));
  assert.ok(!logs[0].includes("test_consumer_secret"));
});

test("POST /oauth/access_token validates body and exchanges PIN", async () => {
  const badResponse = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/oauth/access_token", {
      method: "POST",
      body: JSON.stringify({ request_token: "only_one" }),
    }),
    TEST_ENV,
    { log: () => {} },
  );
  assert.equal(badResponse.status, 400);

  let capturedAuth = "";
  const okResponse = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/oauth/access_token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        request_token: "req_tok",
        request_token_secret: "req_sec",
        pin: " 987654 ",
      }),
    }),
    TEST_ENV,
    {
      fetchImpl: async (_input, init) => {
        capturedAuth = new Headers(init?.headers).get("Authorization") ?? "";
        return new Response("oauth_token=acc_tok&oauth_token_secret=acc_sec", { status: 200 });
      },
      log: () => {},
    },
  );

  assert.equal(okResponse.status, 200);
  const body = (await okResponse.json()) as Record<string, string>;
  assert.equal(body.access_token, "acc_tok");
  assert.equal(body.access_token_secret, "acc_sec");
  assert.match(capturedAuth, /oauth_verifier="987654"/);
  assert.match(capturedAuth, /oauth_token="req_tok"/);
});

test("GET /chpp signs request, streams XML, logs hashed client, and rejects missing headers", async () => {
  const missingHeaders = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/chpp?file=teamdetails&version=3.6"),
    TEST_ENV,
    { log: () => {} },
  );
  assert.equal(missingHeaders.status, 401);

  const logs: string[] = [];
  let upstreamUrl = "";
  let upstreamAuth = "";

  const okResponse = await handleRequest(
    new Request(
      "https://hometrick-proxy.deno.dev/chpp?file=live&actionType=viewAll&version=2.1",
      {
        method: "GET",
        headers: {
          "X-CHPP-Token": "user_access_token_xyz",
          "X-CHPP-Token-Secret": "user_access_secret_xyz",
        },
      },
    ),
    TEST_ENV,
    {
      fetchImpl: async (input, init) => {
        upstreamUrl = String(input);
        upstreamAuth = new Headers(init?.headers).get("Authorization") ?? "";
        return new Response("<HattrickData><FileName>live.xml</FileName></HattrickData>", {
          status: 200,
          headers: { "Content-Type": "text/xml; charset=utf-8" },
        });
      },
      log: (line) => logs.push(line),
    },
  );

  assert.equal(okResponse.status, 200);
  assert.equal(
    await okResponse.text(),
    "<HattrickData><FileName>live.xml</FileName></HattrickData>",
  );
  assert.equal(
    upstreamUrl,
    "https://chpp.hattrick.org/chppxml.ashx?file=live&actionType=viewAll&version=2.1",
  );
  assert.match(upstreamAuth, /oauth_token="user_access_token_xyz"/);
  assert.equal(okResponse.headers.get("Cache-Control"), "no-store");

  assert.equal(logs.length, 1);
  const expectedHash = await sha256Prefix("user_access_token_xyz", 8);
  const entry = JSON.parse(logs[0]) as Record<string, unknown>;
  assert.equal(entry.file, "live");
  assert.equal(entry.action, "viewAll");
  assert.equal(entry.client, expectedHash);
  assert.equal(entry.status, 200);
  assert.equal(typeof entry.ms, "number");
  assert.equal(entry.version, "dev");
  assert.ok(!logs[0].includes("user_access_token_xyz"));
  assert.ok(!logs[0].includes("user_access_secret_xyz"));
  assert.ok(!logs[0].includes("Authorization"));
});

test("route and method validation returns 404, 405, and 500 on missing secrets", async () => {
  const notFound = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/unknown"),
    TEST_ENV,
    { log: () => {} },
  );
  assert.equal(notFound.status, 404);

  const wrongMethod = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/oauth/request_token", { method: "GET" }),
    TEST_ENV,
    { log: () => {} },
  );
  assert.equal(wrongMethod.status, 405);

  const missingSecrets = await handleRequest(
    new Request("https://hometrick-proxy.deno.dev/oauth/request_token", { method: "POST" }),
    { CHPP_CONSUMER_KEY: "", CHPP_CONSUMER_SECRET: "" },
    { log: () => {} },
  );
  assert.equal(missingSecrets.status, 500);
});

test("Scaleway adapter translates event and returns statusCode, headers, and body", async () => {
  const prevKey = process.env.CHPP_CONSUMER_KEY;
  const prevSecret = process.env.CHPP_CONSUMER_SECRET;
  process.env.CHPP_CONSUMER_KEY = "scw_key";
  process.env.CHPP_CONSUMER_SECRET = "scw_secret";

  try {
    let capturedUrl = "";
    const result = await scalewayHandle(
      {
        httpMethod: "GET",
        path: "/chpp",
        queryStringParameters: { file: "teamdetails", version: "3.6" },
        headers: {
          "x-chpp-token": "tok_scw",
          "x-chpp-token-secret": "sec_scw",
        },
      },
      undefined,
      {
        fetchImpl: async (input) => {
          capturedUrl = String(input);
          return new Response("<HattrickData><TeamID>42</TeamID></HattrickData>", {
            status: 200,
            headers: { "Content-Type": "text/xml; charset=utf-8" },
          });
        },
        log: () => {},
      },
    );

    assert.equal(result.statusCode, 200);
    assert.equal(result.body, "<HattrickData><TeamID>42</TeamID></HattrickData>");
    assert.equal(result.headers["cache-control"], "no-store");
    assert.equal(
      capturedUrl,
      "https://chpp.hattrick.org/chppxml.ashx?file=teamdetails&version=3.6",
    );
  } finally {
    if (prevKey === undefined) delete process.env.CHPP_CONSUMER_KEY;
    else process.env.CHPP_CONSUMER_KEY = prevKey;
    if (prevSecret === undefined) delete process.env.CHPP_CONSUMER_SECRET;
    else process.env.CHPP_CONSUMER_SECRET = prevSecret;
  }
});
