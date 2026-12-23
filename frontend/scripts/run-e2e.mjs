import { spawn, spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const port = process.env.PLAYWRIGHT_PORT ?? "3102";
const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? `http://127.0.0.1:${port}`;
const nextBin = path.join(scriptDirectory, "..", "node_modules", "next", "dist", "bin", "next");
const playwrightBin = path.join(scriptDirectory, "..", "node_modules", "@playwright", "test", "cli.js");

const delay = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

async function waitForServer(server) {
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    if (server.exitCode !== null) throw new Error(`Next dev server exited early (${server.exitCode})`);
    try {
      await fetch(baseURL, { signal: AbortSignal.timeout(1500) });
      return;
    } catch {
      await delay(500);
    }
  }
  throw new Error(`Next dev server did not become ready at ${baseURL}`);
}

function stopTree(child) {
  if (!child || child.exitCode !== null) return;
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
  } else {
    try { process.kill(-child.pid, "SIGTERM"); } catch {}
  }
}

function runPlaywright(args) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const finish = (result) => {
      if (settled) return;
      settled = true;
      resolve(result);
    };
    const child = spawn(process.execPath, [playwrightBin, "test", ...args], {
      stdio: ["inherit", "pipe", "pipe"],
      env: { ...process.env, PLAYWRIGHT_BASE_URL: baseURL },
    });
    let outputTail = "";
    let cleanupTimer;
    let forcedCleanup = false;
    const forward = (stream, target) => {
      stream.on("data", (chunk) => {
        target.write(chunk);
        outputTail = (outputTail + chunk.toString()).slice(-8192);
        const hasSummary = /\b\d+ (?:passed|failed)(?:\s|,|\()/i.test(outputTail);
        if (!cleanupTimer && hasSummary) {
          cleanupTimer = setTimeout(() => {
            const summary = outputTail.match(/\b(\d+) passed(?:,\s*(\d+) failed)?/i);
            const completedSuccessfully = summary && Number(summary[2] ?? 0) === 0;
            if (child.exitCode === null) {
              forcedCleanup = true;
              stopTree(child);
            }
            child.stdout.destroy();
            child.stderr.destroy();
            finish({
              code: completedSuccessfully ? 0 : 1,
              signal: null,
            });
          }, 2000);
          cleanupTimer.unref();
        }
      });
    };
    forward(child.stdout, process.stdout);
    forward(child.stderr, process.stderr);
    child.once("error", reject);
    child.once("exit", (code, signal) => {
      if (cleanupTimer) clearTimeout(cleanupTimer);
      child.stdout.destroy();
      child.stderr.destroy();
      const summary = outputTail.match(/\b(\d+) passed(?:,\s*(\d+) failed)?/i);
      const completedSuccessfully = summary && Number(summary[2] ?? 0) === 0;
      const cleanedSuccessfulRun = forcedCleanup && completedSuccessfully;
      finish({
        code: forcedCleanup ? (completedSuccessfully ? 0 : 1) : code ?? 1,
        signal: cleanedSuccessfulRun ? null : signal,
      });
    });
  });
}

async function main() {
  const server = spawn(process.execPath, [nextBin, "dev", "--hostname", "127.0.0.1", "--port", port], {
    stdio: "inherit",
    detached: process.platform !== "win32",
    env: process.env,
  });
  let interrupted = false;
  const interrupt = () => { interrupted = true; stopTree(server); };
  process.on("SIGINT", interrupt);
  process.on("SIGTERM", interrupt);
  try {
    await waitForServer(server);
    const result = await runPlaywright(process.argv.slice(2));
    process.exitCode = result.signal ? 1 : result.code;
  } finally {
    process.off("SIGINT", interrupt);
    process.off("SIGTERM", interrupt);
    stopTree(server);
    if (interrupted) process.exitCode = 130;
  }
}

main().then(() => {
  process.exit(process.exitCode ?? 0);
}).catch((error) => {
  console.error(error.message);
  process.exit(1);
});
