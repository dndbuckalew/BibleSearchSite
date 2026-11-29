const origin = "https://bta-stage.vercel.app";
const upstream = "https://bta-stage.fly.dev";
const methods = new Map([
  ["/accounts/local-demo-session", ["POST"]],
  ["/accounts/local-subscriber-code", ["POST"]],
  ["/accounts/local-subscriber-verify", ["POST"]],
  ["/accounts/me", ["GET"]],
  ["/accounts/settings", ["GET", "PUT"]],
  ["/accounts/stay-connected", ["GET", "PUT"]],
  ["/accounts/logout", ["POST"]],
  ["/accounts/subscriber-activity", ["POST"]],
  ["/help/topics", ["GET"]],
  ["/help/how-to", ["POST"]],
  ["/help/gaps", ["POST"]],
]);

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (process.env.BTA_STAGE_ACCOUNT_PROXY_ENABLED !== "1" ||
      process.env.VERCEL_PROJECT_PRODUCTION_URL !== "bta-stage.vercel.app" ||
      req.headers.host !== "bta-stage.vercel.app") return res.status(404).end();

  const path = req.query.path;
  if (typeof path !== "string" || !methods.get(path)?.includes(req.method) ||
      Object.keys(req.query).length !== 1) return res.status(404).end();
  if (req.method !== "GET" && req.headers.origin !== origin) return res.status(403).end();

  const gatewayToken = process.env.BTA_STAGE_SERVER_TOKEN;
  const accountGatewayToken = process.env.BTA_STAGE_ACCOUNT_GATEWAY_TOKEN;
  if (!gatewayToken || !accountGatewayToken || gatewayToken === accountGatewayToken) {
    return res.status(503).end();
  }
  const headers = {
    authorization: "Bearer " + gatewayToken,
    "x-bta-stage-account-gateway": accountGatewayToken,
    origin,
  };
  const session = req.headers.authorization;
  if (typeof session === "string" && /^Bearer [A-Za-z0-9_-]{43}$/.test(session)) {
    headers["x-bta-stage-account-session"] = session;
  }
  let body;
  if (req.method !== "GET" && req.body != null) {
    if (typeof req.body !== "object" || Buffer.isBuffer(req.body)) return res.status(400).end();
    body = JSON.stringify(req.body);
    if (Buffer.byteLength(body) > 8192) return res.status(413).end();
    headers["content-type"] = "application/json";
  }

  try {
    const response = await fetch(upstream + path, {
      method: req.method,
      headers,
      body,
      redirect: "error",
      signal: AbortSignal.timeout(10000),
    });
    const result = await response.text();
    if (response.headers.get("content-type")?.includes("application/json")) {
      res.setHeader("Content-Type", "application/json");
    }
    return res.status(response.status).send(result);
  } catch {
    return res.status(502).end();
  }
}
