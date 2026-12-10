export async function workspaceApi<T>(
  url: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const multipart = body instanceof FormData;
  const response = await fetch(url, {
    method,
    cache: "no-store",
    headers:
      body !== undefined && !multipart
        ? { "Content-Type": "application/json" }
        : undefined,
    body:
      body === undefined ? undefined : multipart ? body : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail ?? payload?.error;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item: { msg: string }) => item.msg).join(". ")
          : `Workspace request failed (${response.status}).`,
    );
  }
  return payload as T;
}
