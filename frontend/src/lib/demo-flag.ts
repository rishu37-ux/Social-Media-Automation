/**
 * Demo mode: `npm run demo` runs the dashboard with sample data and no Clerk or
 * backend. It is compiled out of production builds, so it can never bypass auth
 * in a deployed app.
 */
export const DEMO = process.env.NEXT_PUBLIC_DEMO_MODE === "1" && process.env.NODE_ENV !== "production";
// Modules that import ./demo repeat this expression inline instead of importing
// DEMO: Next substitutes the env vars at each use site, so the minifier can fold
// the branch and leave the sample data out of production bundles.
