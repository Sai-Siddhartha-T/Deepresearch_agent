export const dynamic = "force-dynamic";
import { localApi } from "../../local";

type Context = { params: Promise<{ path: string[] }> };
async function forward(request: Request, context: Context) {
  const api = localApi(request);
  if (!api)
    return Response.json(
      { detail: "Unexpected browser origin" },
      { status: 403 },
    );
  const { path } = await context.params;
  if (path.some((s) => !/^[a-zA-Z0-9_-]+$/.test(s)))
    return new Response(null, { status: 400 });
  const url =
    api +
    "/api/workspace/" +
    path.join("/") +
    new URL(request.url).search;
  const headers = new Headers();
  for (const key of ["content-type", "content-length", "last-event-id"]) {
    const value = request.headers.get(key);
    if (value) headers.set(key, value);
  }
  try {
    const options: RequestInit & { duplex: "half" } = {
      method: request.method,
      headers,
      body: request.body,
      duplex: "half",
      signal: request.signal,
      cache: "no-store",
      redirect: "error",
    };
    const upstream = await fetch(url, options);
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type":
          upstream.headers.get("Content-Type") ?? "application/json",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        ...(upstream.headers.has("Content-Disposition") ? {"Content-Disposition":upstream.headers.get("Content-Disposition")!} : {}),
      },
    });
  } catch {
    return Response.json(
      { detail: "The local research API is unavailable." },
      { status: 503 },
    );
  }
}
export { forward as GET, forward as POST, forward as PATCH, forward as DELETE };
