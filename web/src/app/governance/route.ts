import { NextResponse } from "next/server";

export const runtime = "edge";

/** The page itself is a static file in public/; this route sends the bare
 * path to it, which the Cloudflare Pages adapter does not resolve on its own. */
export function GET(request: Request) {
  return NextResponse.redirect(new URL("/governance.html", request.url));
}
