export function accountApiUrl(path: string) {
  if (process.env.NEXT_PUBLIC_BTA_STAGE_ACCOUNT_PREVIEW === "1" ||
      process.env.NEXT_PUBLIC_BTA_STAGE_WEB_PROXY === "1") {
    return "/api/bta-account?path=" + encodeURIComponent(path);
  }
  const base = process.env.NEXT_PUBLIC_API_BASE_URL;
  return base ? base.replace(/\/$/, "") + path : undefined;
}
