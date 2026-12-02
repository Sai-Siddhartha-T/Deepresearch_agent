import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { createServer } from "node:net";
import { fileURLToPath } from "node:url";
import path from "node:path";

const web = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(web);
const windows = process.platform === "win32";
const python = path.join(root, ".venv", windows ? "Scripts/python.exe" : "bin/python");
const next = path.join(web, "node_modules/next/dist/bin/next");
const children = [];
let stopping = false;

function stop(code) {
  if (stopping) return;
  stopping = true;
  process.exitCode = code;
  for (const child of children) {
    if (!child.pid || child.exitCode !== null || child.signalCode) continue;
    if (windows) {
      spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      try { process.kill(-child.pid, "SIGTERM"); } catch (err) {
        if (err.code !== "ESRCH") console.error(err.message);
      }
    }
  }
}

function launch(command, args, cwd, env = process.env) {
  const child = spawn(command, args, { cwd, env, stdio: "inherit", detached: !windows });
  children.push(child);
  child.once("error", err => { console.error(err.message); stop(1); });
  child.once("exit", (code, signal) => stop(code ?? (signal ? 1 : 0)));
}

function availablePort(port) {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      const selected = server.address().port;
      server.close(err => err ? reject(err) : resolve(selected));
    });
  });
}

process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
try {
  if (!existsSync(next)) throw new Error("Install the frontend dependencies with npm --prefix web install from simple_agent.");
  try { await availablePort(3000); } catch (err) {
    throw new Error("Cannot bind localhost:3000 (" + err.code + "). Close the existing frontend before starting another.");
  }
  let api = process.env.RESEARCH_API_URL;
  if (api) {
    const url = new URL(api);
    if (!["127.0.0.1", "localhost", "[::1]"].includes(url.hostname) || !["http:", "https:"].includes(url.protocol)
        || url.username || url.password) throw new Error("Configure a loopback research API address.");
    api = url.origin;
  }
  if (!api) {
    if (!existsSync(python)) throw new Error("Create the Python .venv and install requirements.txt in simple_agent first.");
    const port = await availablePort(0);
    api = "http://127.0.0.1:" + port;
    launch(python, ["-m", "uvicorn", "api:app", "--reload", "--no-access-log", "--no-proxy-headers", "--host", "127.0.0.1", "--port", String(port)], root);
  }
  console.log("Research studio: http://localhost:3000\nResearch API: " + api);
  launch(process.execPath, [next, "dev", "--hostname", "127.0.0.1", "--port", "3000"], web, { ...process.env, RESEARCH_API_URL: api });
} catch (err) {
  console.error(err.message);
  stop(1);
}

