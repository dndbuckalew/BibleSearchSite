import type { NextConfig } from "next";

function accountRewrites(): NextConfig {
  const upstream = new URL(process.env.BTA_ACCOUNT_PROXY_UPSTREAM ?? "");
  if (upstream.protocol !== "https:" || upstream.origin !== upstream.href.slice(0, -1)) {
    throw new Error("BTA account proxy requires a bare HTTPS backend origin.");
  }
  const paths = [
    "/accounts/:path*",
    "/api/query",
    "/api/study",
    "/api/results",
    "/api/results/stream",
    "/api/scripture/options",
  ];
  return {
    async rewrites() {
      return paths.map(path => ({ source: "/bta-api" + path, destination: upstream.origin + path }));
    },
    async headers() {
      return [{ source: "/bta-api/:path*", headers: [{ key: "Cache-Control", value: "private, no-store" }] }];
    },
  };
}

const sameOriginApi = process.env.NEXT_PUBLIC_BTA_SAME_ORIGIN_API === "1";
if (process.env.VERCEL_ENV === "production") {
  const previewFlags = [
    process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS,
    process.env.NEXT_PUBLIC_BTA_STAGE_ACCOUNT_PREVIEW,
    process.env.NEXT_PUBLIC_BTA_STAGE_WEB_PROXY,
  ];
  if (previewFlags.includes("1")) throw new Error("Account preview flags are prohibited in production.");
  if (process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS === "1" && !sameOriginApi) {
    throw new Error("Production web accounts require the same-origin account API.");
  }
}

const nextConfig: NextConfig = {
  ...(sameOriginApi ? accountRewrites() : { output: "export" }),
  images: {
    unoptimized: true,
  },
};

export default nextConfig;
