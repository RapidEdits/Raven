// Main-process client for the local Raven agent service. Only this module ever reads the service token.
import { spawn, type ChildProcess } from "node:child_process";
import { createWriteStream, existsSync, mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { ErrorBody } from "../../../packages/contracts/src/index";

export type Result<T> = { ok: true; data: T } | { ok: false; error: ErrorBody };

// Tasks run in the background on the service; every request from here is short.
const REQUEST_TIMEOUT_MS = 30_000;

export function dataDir(): string {
  if (process.env.RAVEN_DATA_DIR) return process.env.RAVEN_DATA_DIR;
  const local = process.env.LOCALAPPDATA ?? join(process.env.USERPROFILE ?? "", "AppData", "Local");
  return join(local, "Raven");
}

function serviceEndpoint(): { base: string; token: string } | ErrorBody {
  const dir = dataDir();
  let token: string;
  try {
    token = readFileSync(join(dir, "service-token"), "ascii").trim();
  } catch {
    return { code: "service_not_started", message: "Raven service has not been started on this machine yet.", retryable: true };
  }
  let port = Number(process.env.RAVEN_PORT ?? 47821);
  try {
    const info = JSON.parse(readFileSync(join(dir, "service.json"), "utf8")) as { port?: number };
    if (typeof info.port === "number") port = info.port;
  } catch {
    // service.json is absent when the service is stopped; fall back to the configured port.
  }
  return { base: `http://127.0.0.1:${port}`, token };
}

let child: ChildProcess | null = null;

async function healthy(): Promise<boolean> {
  try {
    const res = await fetch(`http://127.0.0.1:${Number(process.env.RAVEN_PORT ?? 47821)}/health`,
      { signal: AbortSignal.timeout(1000) });
    return res.ok;
  } catch {
    return false;
  }
}

/** The installed app starts its bundled service (raven-agent.exe) unless one already answers, e.g. a dev service
 *  from scripts\dev.ps1. Its output goes to <data dir>\logs\service.log; the window does not wait for it. */
export async function ensureService(exe: string | null): Promise<void> {
  if (child || !exe || !existsSync(exe) || (await healthy())) return;
  const logs = join(dataDir(), "logs");
  mkdirSync(logs, { recursive: true });
  const log = createWriteStream(join(logs, "service.log"), { flags: "a" });
  log.write(`\n--- ${new Date().toISOString()} starting ${exe}\n`);
  child = spawn(exe, [], { windowsHide: true, stdio: ["ignore", "pipe", "pipe"], env: process.env });
  child.stdout?.pipe(log, { end: false });
  child.stderr?.pipe(log, { end: false });
  child.on("exit", (code) => {
    log.write(`--- service exited (${code})\n`);
    child = null;
  });
}

/** Stop the service this app started (never one it found running). Tasks are saved and resume after a restart. */
export async function endSession(): Promise<void> {
  // The bundled child is force-terminated by Windows. Hand back input before closing it.
  if (child) await serviceRequest("POST", "/session/end");
  else await serviceRequest("POST", "/voice/stop");
}

export function stopService(): void {
  child?.kill();
  child = null;
}

export async function serviceRequest<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<Result<T>> {
  const ep = serviceEndpoint();
  if ("code" in ep) return { ok: false, error: ep };
  const ctrl = new AbortController();
  const binary = body instanceof Blob;
  const timer = setTimeout(() => ctrl.abort(), binary ? 95_000 : REQUEST_TIMEOUT_MS);
  try {
    const res = await fetch(ep.base + path, {
      method,
      headers: { Authorization: `Bearer ${ep.token}`, "Content-Type": binary ? body.type : "application/json" },
      body: binary ? body : body === undefined ? undefined : JSON.stringify(body),
      signal: ctrl.signal,
    });
    const json = (await res.json().catch(() => null)) as unknown;
    if (res.ok) return { ok: true, data: json as T };
    const err = (json as { error?: ErrorBody } | null)?.error;
    return {
      ok: false,
      error: err ?? { code: "http_error", message: `Service returned HTTP ${res.status}.`, retryable: false },
    };
  } catch (e) {
    const aborted = (e as Error).name === "AbortError";
    return {
      ok: false,
      error: aborted
        ? { code: "service_timeout", message: "Raven service did not respond in time.", retryable: true }
        : { code: "service_unreachable", message: "Cannot reach the Raven service. Is it running?", retryable: true },
    };
  } finally {
    clearTimeout(timer);
  }
}
