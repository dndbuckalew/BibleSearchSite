const stageHost = "bta-stage.vercel.app";
const stageOrigin = "https://" + stageHost;
const flyOrigin = "https://bta-stage.fly.dev";
const rememberedCookie = /(?:^|;\s*)__Host-bta-remember=([A-Za-z0-9_-]{43})(?=;|$)/;
const methods = new Map([
  ["/accounts/web/request-code", ["POST"]],
  ["/accounts/web/verify-code", ["POST"]],
  ["/accounts/web/restore-session", ["POST"]],
  ["/accounts/web/reviews", ["GET", "POST"]],
  ["/accounts/me", ["GET"]],
  ["/accounts/settings", ["GET", "PUT"]],
  ["/accounts/stay-connected", ["GET", "PUT"]],
  ["/accounts/logout", ["POST"]],
  ["/accounts/subscriber-activity", ["POST"]],
  ["/api/query", ["POST"]],
  ["/api/results/stream", ["POST"]],
  ["/api/scripture/options", ["GET"]],
]);
const cookieResponses = new Set([
  "/accounts/web/verify-code", "/accounts/web/restore-session", "/accounts/logout",
]);

export const runtime = "nodejs";
export const maxDuration = 90;

function statusResponse(status) {
  return new Response(null, { status, headers: { "Cache-Control": "private, no-store" } });
}

async function handle(request) {
  if (process.env.BTA_STAGE_ACCOUNT_PROXY_ENABLED !== "1" ||
      process.env.VERCEL_PROJECT_PRODUCTION_URL !== stageHost ||
      request.headers.get("host") !== stageHost) return statusResponse(404);

  const url = new URL(request.url);
  const path = url.pathname.slice("/bta-api".length);
  const method = request.method;
  if (url.search || !methods.get(path)?.includes(method)) return statusResponse(404);
  if (method !== "GET" && request.headers.get("origin") !== stageOrigin) return statusResponse(403);

  const serverToken = process.env.BTA_STAGE_SERVER_TOKEN;
  const gatewayToken = process.env.BTA_STAGE_ACCOUNT_GATEWAY_TOKEN;
  if (!serverToken || !gatewayToken || serverToken === gatewayToken) return statusResponse(503);

  const headers = new Headers({
    Authorization: "Bearer " + serverToken,
    "X-BTA-Stage-Account-Gateway": gatewayToken,
    Origin: stageOrigin,
  });
  const session = request.headers.get("authorization");
  if (session && /^Bearer [A-Za-z0-9_-]{43}$/.test(session)) {
    headers.set("X-BTA-Stage-Account-Session", session);
  }
  if (path === "/accounts/web/restore-session") {
    const remember = rememberedCookie.exec(request.headers.get("cookie") ?? "");
    if (remember) headers.set("Cookie", "__Host-bta-remember=" + remember[1]);
  }

  let body;
  try {
    if (request.body) {
      if (Number(request.headers.get("content-length")) > 8192) return statusResponse(413);
      body = await request.arrayBuffer();
      if (body.byteLength > 8192) return statusResponse(413);
      if (body.byteLength) {
        if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
          return statusResponse(415);
        }
        headers.set("Content-Type", "application/json");
      } else {
        body = undefined;
      }
    }

    const response = await fetch(flyOrigin + path, {
      method, headers, body, cache: "no-store", redirect: "error",
      signal: AbortSignal.any([
        request.signal, AbortSignal.timeout(path === "/api/results/stream" ? 75_000 : 15_000),
      ]),
    });
    const output = new Headers({ "Cache-Control": "private, no-store" });
    const contentType = response.headers.get("content-type");
    if (contentType) output.set("Content-Type", contentType);
    const cookie = response.headers.get("set-cookie");
    if (cookieResponses.has(path) && cookie?.startsWith("__Host-bta-remember=")) {
      output.set("Set-Cookie", cookie);
    }
    return new Response(response.body, { status: response.status, headers: output });
  } catch {
    return statusResponse(502);
  }
}

export { handle as GET, handle as POST, handle as PUT };
