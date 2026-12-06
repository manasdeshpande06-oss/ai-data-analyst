import { NextRequest } from "next/server";

const BACKEND_BASE = (
  process.env.BACKEND_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export async function proxyRequestToBackend(
  request: NextRequest,
  pathSegments: string[]
) {
  const targetPath = (pathSegments || []).join("/");
  const search = request.nextUrl.search || "";
  const targetUrl = `${BACKEND_BASE}/${targetPath}${search}`;

  const forwardHeaders = new Headers();
  const passThroughHeaders = ["cookie", "x-csrf-token", "content-type", "accept"];
  for (const name of passThroughHeaders) {
    const value = request.headers.get(name);
    if (value) {
      forwardHeaders.set(name, value);
    }
  }

  const method = request.method.toUpperCase();
  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers: forwardHeaders,
    cache: "no-store",
    redirect: "manual",
  };

  if (method !== "GET" && method !== "HEAD" && request.body) {
    init.body = request.body;
    init.duplex = "half";
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const responseHeaders = new Headers();

    const contentType = upstream.headers.get("content-type");
    if (contentType) responseHeaders.set("content-type", contentType);
    const cacheControl = upstream.headers.get("cache-control");
    responseHeaders.set("cache-control", cacheControl || "no-store");
    const xAccel = upstream.headers.get("x-accel-buffering");
    if (xAccel) responseHeaders.set("x-accel-buffering", xAccel);

    const setCookies =
      typeof upstream.headers.getSetCookie === "function"
        ? upstream.headers.getSetCookie()
        : [];

    for (const cookieVal of setCookies) {
      responseHeaders.append("set-cookie", cookieVal);
    }

    if (setCookies.length === 0) {
      const singleSetCookie = upstream.headers.get("set-cookie");
      if (singleSetCookie) {
        responseHeaders.append("set-cookie", singleSetCookie);
      }
    }

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Unable to connect to the backend service." },
      { status: 502 }
    );
  }
}

