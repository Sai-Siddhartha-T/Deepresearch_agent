const hosts = new Set(["localhost", "127.0.0.1", "[::1]"]);

export function localApi(request: Request): string | null {
  const incoming = new URL(request.url);
  const origin = request.headers.get("origin");
  try {
    const host = new URL("http://" + (request.headers.get("host") ?? incoming.host));
    if (!hosts.has(host.hostname) || !hosts.has(incoming.hostname)) return null;
    if (origin && !(new URL(origin).host === host.host && new URL(origin).protocol === incoming.protocol)) return null;
    const api = new URL(process.env.RESEARCH_API_URL ?? "http://127.0.0.1:8000");
    return hosts.has(api.hostname) && ["http:", "https:"].includes(api.protocol)
      && !api.username && !api.password ? api.origin : null;
  } catch {
    return null;
  }
}
