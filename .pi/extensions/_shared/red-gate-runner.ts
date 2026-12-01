import { exec } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import type { TestSuiteManifest } from "./blackboard.ts";

export type RedGateState =
  | "VALID_TDD_RED"
  | "SERVICE_DOWN"
  | "SYNTAX_OR_IMPORT_ERROR"
  | "FALSE_POSITIVE_GREEN";

export interface RedGateResult {
  passed: boolean;
  state: RedGateState;
  reason: string;
  failedTests: string[];
  rawOutput: string;
}

const RE_SERVICE_DOWN = [
  /ECONNREFUSED/i,
  /ERR_CONNECTION_REFUSED/i,
  /connect\s+ETIMEDOUT/i,
  /502\s+Bad\s+Gateway/i,
  /503\s+Service\s+Unavailable/i,
  /net::ERR_NAME_NOT_RESOLVED/i,
];

const RE_COMPILE_SYNTAX_ERRORS = [
  /compilation\s+failed/i,
  /cannot\s+find\s+symbol/i,
  /package\s+[\w\.]+\s+does\s+not\s+exist/i,
  /syntax\s*error/i,
  /\bTS\d{4}:/,
  /Cannot\s+find\s+module/i,
  /ReferenceError/i,
  /SyntaxError/i,
  /unresolved\s+compilation\s+problem/i,
  /';'\s+expected/i,
  /invalid\s+flag/i,
  /No\s+tests\s+found/i,
];

const RE_ASSERTION_FAILURES = [
  /AssertionError/i,
  /AssertionFailedError/i,
  /expected:\s*<.*?>\s*but\s*was:\s*<.*?>/i,
  /expected\s+.*?\s+to\s+(?:equal|be|include|contain|have)/i,
  /expect\(received\)\.(?:toBe|toEqual|toBeTruthy|toContain|toBeVisible)/i,
  /Assertion\s+failed/i,
  /Error:\s+expect\(.*?\)/i,
  /Timed\s+out\s+\d+ms\s+waiting\s+for\s+(?:expect|locator|selector)/i,
  /locator\..*?\s+failed/i,
  /status\s+expected:<200>\s+but\s+was:<404>/i,
  /status\s+expected:<2\d\d>\s+but\s+was:<(?:4\d\d|500)>/i,
  /404\s+Not\s+Found/i,
  /405\s+Method\s+Not\s+Allowed/i,
];

async function checkHttpEndpointReachable(urlStr: string, timeoutMs = 2500): Promise<boolean> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const resp = await fetch(urlStr, { method: "GET", signal: controller.signal });
    clearTimeout(timer);
    return resp.status !== 502 && resp.status !== 503;
  } catch {
    return false;
  }
}

/**
 * Executes the test commands specified in the manifest and validates the 3-state Red-Gate condition.
 */
export async function runRedGate(manifest: TestSuiteManifest, cwd: string): Promise<RedGateResult> {
  const commands = manifest.testCommands;
  if (!commands || commands.length === 0) {
    return {
      passed: false,
      state: "SYNTAX_OR_IMPORT_ERROR",
      reason: "Nessun comando di test specificato in 03_test_suite_manifest.json per il Red-Gate.",
      failedTests: [],
      rawOutput: "",
    };
  }

  for (const tc of commands) {
    if (tc.healthcheckUrl) {
      const reachable = await checkHttpEndpointReachable(tc.healthcheckUrl);
      if (!reachable) {
        return {
          passed: false,
          state: "SERVICE_DOWN",
          reason:
            `🛑 [RED-GATE SERVIZIO SPENTO]: L'endpoint target ${tc.healthcheckUrl} non è raggiungibile (ECONNREFUSED / 502 / 503).\n` +
            `Avvia il microservizio Spring Boot o il dev-server Angular prima di eseguire il Red-Gate E2E, oppure usa un test di integrazione self-contained.`,
          failedTests: [tc.command],
          rawOutput: `Pre-flight check failed for ${tc.healthcheckUrl}`,
        };
      }
    }
  }

  let aggregatedOutput = "";
  let anyCommandFailed = false;
  let hasServiceDown = false;
  let hasSyntaxError = false;
  let hasAssertionFailure = false;
  const failedTests: string[] = [];

  for (const tc of commands) {
    const cmd = tc.command;
    const testCwd = tc.cwd ? path.resolve(cwd, tc.cwd) : cwd;

    const res = await new Promise<{ exitCode: number; stdout: string; stderr: string }>((resolve) => {
      exec(cmd, { cwd: testCwd, timeout: 60000, maxBuffer: 10 * 1024 * 1024 }, (err, stdout, stderr) => {
        const exitCode = err ? err.code || 1 : 0;
        resolve({ exitCode, stdout: stdout || "", stderr: stderr || "" });
      });
    });

    const combined = `${res.stdout}\n${res.stderr}`;
    aggregatedOutput += `\n--- [TEST CMD: ${cmd}] ---\n${combined}`;

    if (res.exitCode !== 0) {
      anyCommandFailed = true;
      failedTests.push(cmd);

      if (RE_SERVICE_DOWN.some((re) => re.test(combined))) {
        hasServiceDown = true;
      }
      if (RE_COMPILE_SYNTAX_ERRORS.some((re) => re.test(combined))) {
        hasSyntaxError = true;
      }
      if (RE_ASSERTION_FAILURES.some((re) => re.test(combined))) {
        hasAssertionFailure = true;
      }
    }
  }

  if (!anyCommandFailed) {
    return {
      passed: false,
      state: "FALSE_POSITIVE_GREEN",
      reason:
        "🛑 [RED-GATE FALSO POSITIVO]: Tutti i test sono passati con successo prima dell'implementazione! " +
        "Il Red-Gate richiede che il test fallisca prima delle modifiche applicative (stato RED).",
      failedTests: [],
      rawOutput: aggregatedOutput.slice(-4000),
    };
  }

  if (hasServiceDown && !hasAssertionFailure) {
    return {
      passed: false,
      state: "SERVICE_DOWN",
      reason:
        "🛑 [RED-GATE SERVIZIO SPENTO]: Il test E2E è fallito per connessione rifiutata (ECONNREFUSED / server non avviato). " +
        "Assicurati che backend/frontend siano attivi prima di procedere al Developer.",
      failedTests,
      rawOutput: aggregatedOutput.slice(-4000),
    };
  }

  if (hasSyntaxError && !hasAssertionFailure) {
    return {
      passed: false,
      state: "SYNTAX_OR_IMPORT_ERROR",
      reason:
        "🛑 [RED-GATE TEST NON VALIDO]: Il test fallisce per errori di compilazione, sintassi o import errati. " +
        "Correggi la sintassi del test (sei ancora nella fase Planner) prima dello swap verso Liquid.",
      failedTests,
      rawOutput: aggregatedOutput.slice(-4000),
    };
  }

  return {
    passed: true,
    state: "VALID_TDD_RED",
    reason:
      "✅ [RED-GATE SUPERATO]: Rilevato fallimento funzionale atteso (stato VALID_TDD_RED confermato). " +
      "Test bloccati in sola lettura e via libera allo swap verso Developer.",
    failedTests,
    rawOutput: aggregatedOutput.slice(-4000),
  };
}

function findNearestFileUpwards(startDir: string, rootStopDir: string, targetNames: string[]): string | null {
  let current = path.resolve(startDir);
  const stop = path.resolve(rootStopDir);
  while (true) {
    for (const name of targetNames) {
      const candidate = path.join(current, name);
      if (fs.existsSync(candidate)) {
        return candidate;
      }
    }
    if (current === stop || path.dirname(current) === current) break;
    current = path.dirname(current);
  }
  return null;
}

/**
 * Fast Post-Edit Syntax Gate: executes scoped rapid compilation check right after an edit on TS/Java.
 */
export async function executeFastSyntaxGate(filePath: string, cwd: string): Promise<{ ok: boolean; errors?: string }> {
  const ext = path.extname(filePath).toLowerCase();
  const fileDir = path.dirname(path.resolve(filePath));
  let checkCmd = "";
  let execCwd = cwd;

  if (ext === ".ts" || ext === ".tsx") {
    const nearestTsConfig = findNearestFileUpwards(fileDir, cwd, ["tsconfig.app.json", "tsconfig.json"]);
    if (nearestTsConfig) {
      execCwd = path.dirname(nearestTsConfig);
      checkCmd = `npx tsc --noEmit --skipLibCheck -p "${path.basename(nearestTsConfig)}"`;
    }
  } else if (ext === ".java") {
    const nearestPom = findNearestFileUpwards(fileDir, cwd, ["pom.xml"]);
    if (nearestPom) {
      execCwd = path.dirname(nearestPom);
      const rootMvnw = fs.existsSync(path.join(cwd, "mvnw")) ? path.join(cwd, "mvnw") : null;
      const localMvnw = fs.existsSync(path.join(execCwd, "mvnw")) ? path.join(execCwd, "mvnw") : null;
      const mvn = localMvnw ? "./mvnw" : rootMvnw ? `"${rootMvnw}"` : "mvn";
      checkCmd = `${mvn} test-compile -q -Dcheckstyle.skip=true -Dspring-javaformat.skip=true`;
    } else if (fs.existsSync(path.join(cwd, "build.gradle")) || fs.existsSync(path.join(cwd, "gradlew"))) {
      const gradlew = fs.existsSync(path.join(cwd, "gradlew")) ? "./gradlew" : "gradle";
      checkCmd = `${gradlew} testClasses -q`;
    }
  }

  if (!checkCmd) {
    return { ok: true };
  }

  return new Promise((resolve) => {
    exec(checkCmd, { cwd: execCwd, timeout: 12000, maxBuffer: 2 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err || (stderr && stderr.trim().length > 0)) {
        const out = `${stdout}\n${stderr}`.trim();
        if (/error|TS\d{4}|failed|cannot find symbol/i.test(out)) {
          resolve({ ok: false, errors: out.slice(0, 1500) });
          return;
        }
      }
      resolve({ ok: true });
    });
  });
}

function preFilterLogDeterministically(rawLog: string, maxChars = 9500): string {
  if (rawLog.length <= maxChars) return rawLog;
  const lines = rawLog.split("\n");
  const important: string[] = [];
  for (const line of lines) {
    if (
      /(?:Caused by:|AssertionError|AssertionFailedError|Expected|Actual|FAILURE|FAIL\b|\[ERROR\]|Error:|Exception:|TS\d{4}:|locator\.|at\s+[\w\.\/]+:\d+)/i.test(
        line
      )
    ) {
      important.push(line);
    }
  }
  const tail = lines.slice(-35);
  const combined = [...important.slice(0, 80), "--- TAIL ---", ...tail].join("\n");
  return combined.slice(0, maxChars);
}

/**
 * Condenses verbose test output using Qwen 2B on port :8090 (with deterministic pre-filter & fallback).
 */
export async function condenseLogVia8090(rawLog: string, signal?: AbortSignal): Promise<string> {
  if (rawLog.length <= 1500) {
    return rawLog;
  }

  const memoryUrl = process.env.LITTLE_CODER_MEMORY_URL || "http://127.0.0.1:8090/v1/chat/completions";
  const systemPrompt = [
    "Sei il Log Condenser L1 deterministico per Little-Coder.",
    "Analizza l'output del test fallito ed estrai ESCLUSIVAMENTE in massimo 20 righe:",
    "1. [FAILED TEST]: Nome del test fallito",
    "2. [ASSERTION / ROOT CAUSE]: Asserzione o eccezione esatta (Expected vs Actual / HTTP status / Caused by)",
    "3. [LOCATION]: File sorgente e riga del workspace coinvolti",
    "Zero preamboli, zero markdown superfluo, solo fatti tecnici sintetici ed esatti.",
  ].join("\n");

  const snippet = preFilterLogDeterministically(rawLog, 9500);

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    if (signal) {
      signal.addEventListener("abort", () => controller.abort(), { once: true });
    }

    const resp = await fetch(memoryUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model: "qwen3.5-2b-memory",
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: snippet },
        ],
        temperature: 0.1,
        max_tokens: 600,
      }),
      signal: controller.signal,
    });
    clearTimeout(timer);

    if (resp.ok) {
      const data: any = await resp.json();
      const content = data.choices?.[0]?.message?.content?.trim();
      if (content) {
        return content;
      }
    }
  } catch {
    // Fallback to deterministic extraction
  }

  const lines = snippet.split("\n");
  const extracted: string[] = [];
  for (const line of lines) {
    if (/(?:Caused by:|AssertionError|expected|actual|FAILURE|FAIL\b|\[ERROR\]|Error:|TS\d{4}:|at\s+[\w\.\/]+:\d+)/i.test(line)) {
      extracted.push(line.trim());
      if (extracted.length >= 20) break;
    }
  }
  return extracted.length > 0 ? extracted.join("\n") : snippet.slice(-1400);
}
