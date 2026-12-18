import { createServerClient } from "@supabase/ssr";
import type { AuthError, User } from "@supabase/supabase-js";
import { NextResponse, type NextRequest } from "next/server";

/**
 * Hard cap on the Supabase auth round-trip. Middleware runs on every
 * request, so a slow or unreachable Supabase must never hang the site:
 * once this budget is spent the request is treated as signed out and
 * flagged via `authError` instead of blocking until the platform
 * kills the middleware (the Dec 17, 2026 504s).
 */
const AUTH_TIMEOUT_MS = 3000;

/** Fetch that aborts any single Supabase request exceeding the budget. */
function fetchWithTimeout(input: RequestInfo | URL, init?: RequestInit) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), AUTH_TIMEOUT_MS);
  const upstream = init?.signal;
  if (upstream) {
    if (upstream.aborted) {
      controller.abort();
    } else {
      upstream.addEventListener("abort", () => controller.abort(), {
        once: true,
      });
    }
  }
  return fetch(input, { ...init, signal: controller.signal }).finally(() => {
    clearTimeout(timer);
  });
}

/**
 * True when getUser failed because Supabase could not be reached —
 * network failure, abort/timeout, or an upstream 5xx (e.g. the 526s
 * of the Dec 17, 2026 incident) — as opposed to a definitive answer
 * such as "no session" or "invalid token", which is a normal sign-out.
 */
function isAuthFetchError(error: AuthError | null): boolean {
  if (!error) return false;
  if (error.name === "AuthRetryableFetchError") return true;
  return (
    typeof error.status === "number" &&
    (error.status === 0 || error.status >= 500)
  );
}

export async function updateSession(request: NextRequest) {
  let supabaseResponse = NextResponse.next({ request });

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) {
    return {
      response: supabaseResponse,
      user: null,
      configured: false as const,
      authError: false,
    };
  }

  const supabase = createServerClient(url, key, {
    global: { fetch: fetchWithTimeout },
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        supabaseResponse = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) =>
          supabaseResponse.cookies.set(name, value, options)
        );
      },
    },
  });

  let user: User | null = null;
  let authError = false;

  // The race is a backstop: even if the auth client retries internally,
  // updateSession always settles within the budget. A rejected or
  // timed-out lookup resolves to null and counts as an auth failure.
  const result = await Promise.race([
    supabase.auth.getUser().catch(() => null),
    new Promise<null>((resolve) =>
      setTimeout(() => resolve(null), AUTH_TIMEOUT_MS)
    ),
  ]);

  if (result === null) {
    authError = true;
  } else {
    user = result.data.user;
    authError = isAuthFetchError(result.error);
  }

  return { response: supabaseResponse, user, configured: true as const, authError };
}
