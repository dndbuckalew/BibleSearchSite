import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { test } from "node:test";
import { GET, POST } from "./bta-api-route.mjs";

const host = "bta-stage.vercel.app";
const origin = "https://" + host;
const cookieName = "__Host-bta-remember";
const session = randomBytes(32).toString("base64url");
const serverToken = randomBytes(32).toString("base64url");
const gatewayToken = randomBytes(32).toString("base64url");

function setup(t, responder) {
  const settings = {
    BTA_STAGE_ACCOUNT_PROXY_ENABLED: "1",
    VERCEL_PROJECT_PRODUCTION_URL: host,
    BTA_STAGE_SERVER_TOKEN: serverToken,
    BTA_STAGE_ACCOUNT_GATEWAY_TOKEN: gatewayToken,
  };
  for (const [name, value] of Object.entries(settings)) {
    const previous = process.env[name];
    process.env[name] = value;
    t.after(() => {
      if (previous === undefined) delete process.env[name];
      else process.env[name] = previous;
    });
  }
  return t.mock.method(globalThis, "fetch", async (url, request) => {
    assert.match(url, /^https:\/\/bta-stage\.fly\.dev\//);
    assert.equal(request.headers.get("authorization") === "Bearer " + serverToken, true);
    assert.equal(request.headers.get("x-bta-stage-account-gateway") === gatewayToken, true);
    assert.equal(request.headers.get("origin"), origin);
    assert.equal(request.redirect, "error");
    return responder(new URL(url).pathname, request);
  });
}

function incoming(path, { method = "POST", body, headers = {} } = {}) {
  return new Request(origin + "/bta-api" + path, {
    method, headers: { host, origin, "content-type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

test("rejects the wrong host, project, origin, path, and missing gateway credential", async t => {
  const upstream = setup(t, () => assert.fail("Blocked requests must not reach Fly"));
  assert.equal((await GET(incoming("/accounts/me", { method: "GET", headers: { host: "elsewhere.example" } }))).status, 404);
  assert.equal((await POST(incoming("/api/query", { headers: { origin: "https://elsewhere.example" } }))).status, 403);
  assert.equal((await GET(incoming("/accounts/local-demo-session", { method: "GET" }))).status, 404);
  assert.equal((await POST(incoming("/api/query?upstream=other"))).status, 404);
  process.env.VERCEL_PROJECT_PRODUCTION_URL = "elsewhere.example";
  assert.equal((await POST(incoming("/api/query"))).status, 404);
  process.env.VERCEL_PROJECT_PRODUCTION_URL = host;
  delete process.env.BTA_STAGE_ACCOUNT_GATEWAY_TOKEN;
  assert.equal((await POST(incoming("/api/query"))).status, 503);
  assert.equal(upstream.mock.callCount(), 0);
});

test("forwards a synthetic verification exchange and preserves the remembered cookie on restore", async t => {
  const exchange = ["request-code", "verify-code", "restore-session", "logout"];
  const rememberHeader = cookieName + "=" + session + "; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=3600";
  const clearedHeader = cookieName + "=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0";
  let step = 0;
  setup(t, (path, request) => {
    const action = exchange[step++];
    assert.equal(path, action === "logout" ? "/accounts/logout" : "/accounts/web/" + action);
    if (action === "request-code") return new Response(null, { status: 202 });
    if (action === "verify-code") {
      assert.equal(JSON.parse(new TextDecoder().decode(request.body)).remember_session, true);
      assert.equal(request.headers.has("cookie"), false);
      return Response.json({ verified: true }, { headers: { "Set-Cookie": rememberHeader } });
    }
    if (action === "logout") {
      assert.equal(request.headers.get("x-bta-stage-account-session") === "Bearer " + session, true);
      return new Response(null, { status: 204, headers: { "Set-Cookie": clearedHeader } });
    }
    assert.equal(request.headers.get("cookie") === cookieName + "=" + session, true);
    return Response.json({ restored: true });
  });
  assert.equal((await POST(incoming("/accounts/web/request-code", { body: { mode: "signin" } }))).status, 202);
  const verified = await POST(incoming("/accounts/web/verify-code", { body: { remember_session: true } }));
  assert.equal(verified.headers.get("set-cookie") === rememberHeader, true);
  assert.equal(verified.headers.get("cache-control"), "private, no-store");
  const restore = await POST(incoming("/accounts/web/restore-session", {
    headers: { cookie: "vercel-protection=ignored; " + cookieName + "=" + session },
  }));
  assert.deepEqual(await restore.json(), { restored: true });
  const logout = await POST(incoming("/accounts/logout", { headers: { authorization: "Bearer " + session } }));
  assert.equal(logout.status, 204);
  assert.equal(logout.headers.get("set-cookie") === clearedHeader, true);
  assert.equal(step, exchange.length);
});

test("preserves signed-out rejection and delivers the first Scripture chunk before stream completion", async t => {
  const encoder = new TextEncoder();
  let source;
  setup(t, (_path, request) => {
    const forwarded = request.headers.get("x-bta-stage-account-session");
    if (!forwarded) return new Response(null, { status: 401 });
    assert.equal(forwarded === "Bearer " + session, true);
    return new Response(new ReadableStream({
      start(controller) {
        source = controller;
        source.enqueue(encoder.encode('{"event":"section"}\n'));
      },
    }), { headers: { "Content-Type": "application/x-ndjson" } });
  });
  assert.equal((await POST(incoming("/api/query", {
    headers: { "x-bta-stage-account-session": "Bearer " + session }, body: {},
  }))).status, 401);
  assert.equal((await POST(incoming("/api/results/stream", { body: {} }))).status, 401);
  const response = await POST(incoming("/api/results/stream", {
    headers: { authorization: "Bearer " + session }, body: {},
  }));
  assert.equal(response.headers.get("content-type"), "application/x-ndjson");
  const reader = response.body.getReader();
  assert.equal(new TextDecoder().decode((await reader.read()).value), '{"event":"section"}\n');
  source.enqueue(encoder.encode('{"event":"complete"}\n'));
  source.close();
  assert.equal(new TextDecoder().decode((await reader.read()).value), '{"event":"complete"}\n');
  assert.equal((await reader.read()).done, true);
});
