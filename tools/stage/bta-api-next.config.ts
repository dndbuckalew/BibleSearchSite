import type { NextConfig } from "next";

if (process.env.VERCEL_PROJECT_PRODUCTION_URL !== "bta-stage.vercel.app" ||
    process.env.NEXT_PUBLIC_BTA_SAME_ORIGIN_API !== "1" ||
    process.env.NEXT_PUBLIC_BTA_PUBLIC_WEB_ACCOUNTS !== "1" ||
    process.env.NEXT_PUBLIC_BTA_LOCAL_ACCOUNT_TESTS === "1" ||
    process.env.NEXT_PUBLIC_BTA_STAGE_ACCOUNT_PREVIEW === "1" ||
    process.env.NEXT_PUBLIC_BTA_STAGE_WEB_PROXY === "1") {
  throw new Error("Protected Stage build requires the Stage project and the same-origin web-account flags.");
}

const nextConfig: NextConfig = {
  outputFileTracingRoot: process.cwd(),
  images: { unoptimized: true },
};

export default nextConfig;
