import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";
import { DEMO } from "@/lib/demo-flag";

// Everything except the sign-in/up pages requires a Clerk session.
const isPublicRoute = createRouteMatcher(["/sign-in(.*)", "/sign-up(.*)"]);

const protect = clerkMiddleware(async (auth, req) => {
  if (!isPublicRoute(req)) await auth.protect();
});

// DEMO is always false in production builds (see lib/demo-flag.ts). With the built-in sign-in
// (AUTH_MODE=local) the pages check the session in the browser and the API checks every request.
export default DEMO || process.env.NEXT_PUBLIC_AUTH_MODE !== "clerk" ? () => NextResponse.next() : protect;

export const config = {
  matcher: [
    // Skip Next.js internals and static files, unless found in search params
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
  ],
};
