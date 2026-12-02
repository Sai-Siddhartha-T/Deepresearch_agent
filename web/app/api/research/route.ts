export const runtime = "nodejs";
import { localApi } from "../local";
export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const apiUrl = localApi(request);
  if (!apiUrl) return Response.json({error: "Local requests only."}, {status: 403});

  try {
    const options: RequestInit & { duplex: "half" } = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: request.body,
      duplex: "half",
      redirect: "error",
      signal: request.signal,
      cache: "no-store",
    };
    const upstream = await fetch(`${apiUrl}/api/research`, options);

    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": upstream.headers.get("Content-Type") ?? "application/json",
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    return Response.json(
      { error: "Local research API is unavailable." },
      { status: 503 },
    );
  }
}


