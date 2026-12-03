import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// Keep the fallback aligned with the documented local uvicorn port. Production
// requires BACKEND_API_URL and returns 503 when it is omitted.
const BACKEND_API_URL = (process.env.BACKEND_API_URL ?? "http://127.0.0.1:8011").replace(/\/+$/, "");

type RouteContext = {
  params: {
    path: string[];
  };
};

const BLOCKED_REQUEST_HEADERS = new Set([
  "accept-encoding",
  "connection",
  "content-length",
  "expect",
  "host",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);

const BLOCKED_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "keep-alive",
  "transfer-encoding",
]);

const REDIRECT_STATUSES = new Set([301, 302, 303, 307, 308]);
const DEFAULT_PROXY_BODY_LIMIT = 24 * 1024 * 1024;
const MIN_PROXY_BODY_LIMIT = 1024 * 1024;
const MAX_PROXY_BODY_LIMIT = 32 * 1024 * 1024;

class ProxyBodyError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

function proxyBodyLimit() {
  const configured = Number(process.env.MAX_PROXY_BODY_BYTES ?? DEFAULT_PROXY_BODY_LIMIT);
  return Number.isSafeInteger(configured) && configured >= MIN_PROXY_BODY_LIMIT && configured <= MAX_PROXY_BODY_LIMIT
    ? configured
    : DEFAULT_PROXY_BODY_LIMIT;
}

async function readBoundedBody(request: NextRequest): Promise<ArrayBuffer | undefined> {
  if (request.method === "GET" || request.method === "HEAD" || !request.body) {
    return undefined;
  }

  const limit = proxyBodyLimit();
  const header = request.headers.get("content-length");
  if (header) {
    const declared = Number(header);
    if (!Number.isSafeInteger(declared) || declared < 0) {
      throw new ProxyBodyError(400, "bad_request", "Invalid Content-Length header.");
    }
    if (declared > limit) {
      throw new ProxyBodyError(413, "payload_too_large", "Request body exceeds the configured limit.");
    }
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let received = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    received += value.byteLength;
    if (received > limit) {
      await reader.cancel();
      throw new ProxyBodyError(413, "payload_too_large", "Request body exceeds the configured limit.");
    }
    chunks.push(value);
  }

  const body = new Uint8Array(received);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body.buffer;
}

function buildUpstreamHeaders(request: NextRequest) {
  const headers = new Headers();

  for (const [key, value] of request.headers.entries()) {
    const normalized = key.toLowerCase();
    if (BLOCKED_REQUEST_HEADERS.has(normalized) || normalized.startsWith("sec-")) {
      continue;
    }
    headers.set(key, value);
  }

  return headers;
}

function buildClientHeaders(response: Response) {
  const headers = new Headers();

  for (const [key, value] of response.headers.entries()) {
    if (BLOCKED_RESPONSE_HEADERS.has(key.toLowerCase())) {
      continue;
    }
    headers.set(key, value);
  }

  headers.set("cache-control", "no-store");
  return headers;
}

function resolveSameBackendRedirect(location: string): string | null {
  try {
    const upstream = new URL(location, BACKEND_API_URL);
    const backend = new URL(BACKEND_API_URL);
    // Allow trailing-slash or http->https upgrade redirects ONLY to the same configured backend host.
    if (upstream.hostname === backend.hostname && (upstream.port === backend.port || upstream.protocol === "https:")) {
      return upstream.toString();
    }
  } catch {
    // Ignore malformed Location headers
  }
  return null;
}

function keepRedirectsOnProxy(response: Response, headers: Headers) {
  const location = response.headers.get("location");
  if (!location) {
    return;
  }

  try {
    const upstream = new URL(location, BACKEND_API_URL);
    const backend = new URL(BACKEND_API_URL);
    if (upstream.origin === backend.origin) {
      headers.set("location", `${upstream.pathname}${upstream.search}${upstream.hash}`);
    }
  } catch {
    // Preserve external/unparseable Location as supplied by upstream.
  }
}

async function fetchWithMethodPreservingRedirects(
  initialUrl: string,
  method: string,
  headers: Headers,
  bodyBuffer: ArrayBuffer | undefined,
  signal: AbortSignal,
): Promise<Response> {
  let currentUrl = initialUrl;

  for (let hop = 0; hop < 3; hop++) {
    const init: RequestInit = {
      method,
      headers,
      cache: "no-store",
      redirect: "manual",
      signal,
    };
    if (bodyBuffer !== undefined) {
      init.body = bodyBuffer;
    }

    const response = await fetch(currentUrl, init);
    if (!REDIRECT_STATUSES.has(response.status)) {
      return response;
    }

    const location = response.headers.get("location");
    if (!location) {
      return response;
    }
    const nextUrl = resolveSameBackendRedirect(location);
    if (!nextUrl || nextUrl === currentUrl) {
      return response;
    }
    // Follow upstream trailing-slash / protocol redirect server-side WITHOUT
    // downgrading POST multipart uploads to GET.
    currentUrl = nextUrl;
  }

  return fetch(currentUrl, {
    method,
    headers,
    cache: "no-store",
    redirect: "manual",
    signal,
    ...(bodyBuffer !== undefined ? { body: bodyBuffer } : {}),
  });
}

async function proxy(request: NextRequest, { params }: RouteContext) {
  if (!process.env.BACKEND_API_URL && process.env.VERCEL) {
    return Response.json(
      { detail: "The backend service is not configured." },
      { status: 503 },
    );
  }

  const upstreamPath = params.path.join("/");
  const targetUrl = `${BACKEND_API_URL}/api/${upstreamPath}${request.nextUrl.search}`;
  const headers = buildUpstreamHeaders(request);

  try {
    const bodyBuffer = await readBoundedBody(request);
    const response = await fetchWithMethodPreservingRedirects(
      targetUrl,
      request.method,
      headers,
      bodyBuffer,
      request.signal,
    );

    const clientHeaders = buildClientHeaders(response);
    keepRedirectsOnProxy(response, clientHeaders);
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers: clientHeaders,
    });
  } catch (error) {
    if (error instanceof ProxyBodyError) {
      return Response.json(
        { detail: error.message, error: { code: error.code } },
        { status: error.status },
      );
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      return Response.json({ detail: "Request cancelled." }, { status: 499 });
    }
    console.error(`Proxy request failed for ${request.method} ${targetUrl}:`, error);
    return Response.json(
      {
        detail: "Unable to reach the backend service through the frontend proxy.",
      },
      { status: 502 },
    );
  }
}

export {
  proxy as GET,
  proxy as POST,
  proxy as PUT,
  proxy as PATCH,
  proxy as DELETE,
  proxy as OPTIONS,
  proxy as HEAD,
};
