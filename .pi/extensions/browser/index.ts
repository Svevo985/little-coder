import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "@sinclair/typebox";
import { existsSync } from "node:fs";

// Port of local/tools/browser.py, unified with interactive BrowserSnapshot,
// BrowserEvaluate, BrowserWait, resilient Chromium launch/recovery, and
// console + XHR/Fetch HTTP >= 400 network error capture.

const CHUNK_SIZE = 2048;
const MAX_SNAPSHOT_CHARS = 6000;
const MAX_EVAL_CHARS = 4096;

function readablePageText(): string {
  const doc = (globalThis as any).document;
  if (!doc?.body) return "";
  const clone = doc.body.cloneNode(true);
  const drop = clone.querySelectorAll(
    "script, style, noscript, iframe, nav, header, footer, aside, form",
  );
  drop.forEach((n: any) => n.remove());
  return (clone.innerText || "").replace(/\n{3,}/g, "\n\n").trim();
}

function fullPageText(selector?: string): string {
  const doc = (globalThis as any).document;
  if (!doc?.body) return "";
  const root = selector ? doc.querySelector(selector) : doc.body;
  if (!root) return "";
  const clone = root.cloneNode(true);
  clone.querySelectorAll("script, style, noscript, iframe").forEach((n: any) => n.remove());
  return (clone.innerText || "").replace(/\n{3,}/g, "\n\n").trim();
}

function collectDomSnapshot(): {
  headings: string[];
  alerts: string[];
  elements: Array<{
    ref: string;
    tag: string;
    type?: string;
    role?: string;
    label: string;
    selector: string;
    value?: string;
    disabled?: boolean;
    options?: string[];
  }>;
} {
  const doc = (globalThis as any).document;
  const win = globalThis as any;
  if (!doc?.body) return { headings: [], alerts: [], elements: [] };

  const isVisible = (el: any): boolean => {
    if (!el || el.nodeType !== 1) return false;
    if (el.hidden || el.getAttribute?.("aria-hidden") === "true") return false;
    const style = win.getComputedStyle ? win.getComputedStyle(el) : null;
    if (style && (style.display === "none" || style.visibility === "hidden")) return false;
    return true;
  };

  const headings: string[] = [];
  doc.querySelectorAll("h1, h2, h3").forEach((h: any) => {
    if (headings.length >= 10 || !isVisible(h)) return;
    const t = (h.innerText || h.textContent || "").replace(/\s+/g, " ").trim();
    if (t) headings.push(`${h.tagName.toLowerCase()}: ${t.slice(0, 120)}`);
  });

  const alerts: string[] = [];
  doc.querySelectorAll('[role="alert"], .error, .alert, .alert-danger, .invalid-feedback').forEach((a: any) => {
    if (alerts.length >= 8 || !isVisible(a)) return;
    const t = (a.innerText || a.textContent || "").replace(/\s+/g, " ").trim();
    if (t) alerts.push(t.slice(0, 200));
  });

  const interactiveSelector = [
    "a[href]",
    "button",
    "input:not([type='hidden'])",
    "select",
    "textarea",
    "[role='button']",
    "[role='link']",
    "[role='textbox']",
    "[role='combobox']",
    "[role='checkbox']",
    "[role='radio']",
    "[role='tab']",
    "[contenteditable='true']",
  ].join(", ");

  const nodes = Array.from(doc.querySelectorAll(interactiveSelector)) as any[];
  const elements: Array<{
    ref: string;
    tag: string;
    type?: string;
    role?: string;
    label: string;
    selector: string;
    value?: string;
    disabled?: boolean;
    options?: string[];
  }> = [];

  let idx = 1;
  for (const el of nodes) {
    if (elements.length >= 80) break;
    if (!isVisible(el)) continue;

    const ref = `e${idx++}`;
    el.setAttribute("data-lc-ref", ref);

    const tag = (el.tagName || "").toLowerCase();
    const type = el.getAttribute("type") || undefined;
    const role = el.getAttribute("role") || undefined;
    const id = el.getAttribute("id");
    const name = el.getAttribute("name");
    const testId = el.getAttribute("data-testid");
    const placeholder = el.getAttribute("placeholder");
    const ariaLabel = el.getAttribute("aria-label");

    let labelText = ariaLabel || "";
    if (!labelText && id) {
      const lbl = doc.querySelector(`label[for="${id.replace(/"/g, '\\"')}"]`);
      if (lbl) labelText = (lbl.innerText || lbl.textContent || "").replace(/\s+/g, " ").trim();
    }
    if (!labelText) {
      labelText = (el.innerText || el.textContent || placeholder || name || id || "").replace(/\s+/g, " ").trim();
    }

    let selector = `[data-lc-ref="${ref}"]`;
    if (testId) selector = `[data-testid="${testId}"]`;
    else if (id) selector = `#${id}`;
    else if (name) selector = `${tag}[name="${name}"]`;

    let val: string | undefined;
    if (tag === "input" || tag === "textarea" || tag === "select") {
      if (type === "password") {
        val = el.value ? "***" : "";
      } else if (type === "checkbox" || type === "radio") {
        val = el.checked ? "checked" : "unchecked";
      } else if (typeof el.value === "string" && el.value.length > 0) {
        val = el.value.slice(0, 60);
      }
    }

    let options: string[] | undefined;
    if (tag === "select" && el.options) {
      options = Array.from(el.options as any[])
        .slice(0, 12)
        .map((o: any) => `${o.value}=${(o.text || "").trim()}`);
    }

    elements.push({
      ref,
      tag,
      ...(type ? { type } : {}),
      ...(role ? { role } : {}),
      label: labelText.slice(0, 80),
      selector,
      ...(val !== undefined ? { value: val } : {}),
      ...(el.disabled ? { disabled: true } : {}),
      ...(options ? { options } : {}),
    });
  }

  return { headings, alerts, elements };
}

interface BrowserSession {
  pw: any;
  browser: any;
  context: any;
  page: any;
  history: string[];
  extractCache: Map<string, string>;
  consoleErrors: string[];
  networkErrors: string[];
  error: string;
}

const sessions = new Map<string, BrowserSession>();

function sessionKey(): string {
  return process.env.LITTLE_CODER_SESSION_ID || "default";
}

function headful(): boolean {
  return !!process.env.BROWSER_HEADFUL;
}

function normalizeRef(raw?: string): string | null {
  const t = (raw ?? "").trim();
  if (!t) return null;
  const m = t.match(/^\[?(?:ref=)?(e\d+)\]?$/i);
  return m ? m[1].toLowerCase() : null;
}

function findSystemChromium(): string | undefined {
  for (const p of ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]) {
    if (existsSync(p)) return p;
  }
  return undefined;
}

async function launchChromium(playwright: any) {
  const baseOpts: Record<string, any> = {
    headless: !headful(),
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  };
  try {
    return await playwright.chromium.launch(baseOpts);
  } catch (err: any) {
    const sysChrome = findSystemChromium();
    if (sysChrome) {
      return await playwright.chromium.launch({
        ...baseOpts,
        executablePath: sysChrome,
      });
    }
    throw err;
  }
}

async function ensureSession(): Promise<BrowserSession> {
  const key = sessionKey();
  let sess = sessions.get(key);
  if (sess && sess.page && !sess.page.isClosed()) {
    const connected = typeof sess.browser?.isConnected === "function" ? sess.browser.isConnected() : true;
    if (connected) return sess;
    await resetBrowserSession(key);
  }

  sess = {
    pw: null, browser: null, context: null, page: null,
    history: [], extractCache: new Map(), consoleErrors: [], networkErrors: [], error: "",
  };
  sessions.set(key, sess);

  try {
    const playwright: any = await import("playwright" as any);
    const browser = await launchChromium(playwright);
    const context = await browser.newContext({
      userAgent: "Mozilla/5.0 (little-coder research agent)",
      viewport: { width: 1280, height: 900 },
    });
    const page = await context.newPage();
    page.setDefaultTimeout(20_000);
    sess.consoleErrors = [];
    sess.networkErrors = [];
    page.on("pageerror", (err: any) => {
      sess!.consoleErrors.push(`[PAGEERROR] ${err?.message || err}`);
    });
    page.on("console", (msg: any) => {
      if (msg.type() === "error") {
        sess!.consoleErrors.push(`[CONSOLE_ERROR] ${msg.text()}`);
      }
    });
    page.on("response", async (resp: any) => {
      try {
        const status = typeof resp.status === "function" ? resp.status() : 0;
        if (status >= 400) {
          const req = typeof resp.request === "function" ? resp.request() : null;
          const url = typeof resp.url === "function" ? resp.url() : "";
          if (url.endsWith("/favicon.ico") && status === 404) return;
          const method = req && typeof req.method === "function" ? req.method() : "GET";
          let bodySnippet = "";
          try {
            const txt = await resp.text();
            if (txt) {
              bodySnippet = ` | body: ${txt.replace(/\s+/g, " ").trim().slice(0, 260)}`;
            }
          } catch {
            // response body unavailable (e.g. redirect/preflight)
          }
          sess!.networkErrors.push(`[HTTP_${status}] ${method} ${url}${bodySnippet}`);
          if (sess!.networkErrors.length > 50) {
            sess!.networkErrors.shift();
          }
        }
      } catch {
        // ignore observer errors
      }
    });
    page.on("requestfailed", (req: any) => {
      try {
        const url = typeof req.url === "function" ? req.url() : "";
        if (url.endsWith("/favicon.ico")) return;
        const method = typeof req.method === "function" ? req.method() : "GET";
        const failure = typeof req.failure === "function" ? req.failure() : null;
        const errText = failure?.errorText || "connection failed";
        sess!.networkErrors.push(`[NET_FAILED] ${method} ${url} | ${errText}`);
        if (sess!.networkErrors.length > 50) {
          sess!.networkErrors.shift();
        }
      } catch {
        // ignore observer errors
      }
    });
    sess.pw = playwright;
    sess.browser = browser;
    sess.context = context;
    sess.page = page;
  } catch (e: any) {
    if (e?.code === "ERR_MODULE_NOT_FOUND" || /Cannot find module 'playwright'/.test(e?.message ?? "")) {
      sess.error = "Playwright is not installed. Run: npm install playwright && npx playwright install chromium";
    } else {
      sess.error = `Browser launch failed: ${e?.message ?? e}`;
    }
  }
  return sess;
}

export async function resetBrowserSession(sessionId?: string): Promise<void> {
  const key = sessionId ?? sessionKey();
  const sess = sessions.get(key);
  if (!sess) return;
  sessions.delete(key);
  try { if (sess.page) await sess.page.close(); } catch {}
  try { if (sess.context) await sess.context.close(); } catch {}
  try { if (sess.browser) await sess.browser.close(); } catch {}
}

function errorResult(text: string) {
  return { content: [{ type: "text" as const, text }], details: {}, isError: true };
}
function textResult(text: string) {
  return { content: [{ type: "text" as const, text }], details: {} };
}

function formatErrorDelta(sess: BrowserSession, prevConsole: number, prevNet: number): string {
  const newC = sess.consoleErrors.slice(prevConsole);
  const newN = sess.networkErrors.slice(prevNet);
  let out = "";
  if (newC.length > 0) {
    out += `\n\n⚠️ NEW CONSOLE ERRORS (${newC.length}):\n` + newC.slice(0, 5).join("\n");
  }
  if (newN.length > 0) {
    out += `\n\n⚠️ NEW NETWORK HTTP >= 400 ERRORS (${newN.length}):\n` + newN.slice(0, 5).join("\n");
  }
  return out;
}

function resolveLocator(
  page: any,
  opts: { selector?: string; target?: string; ref?: string; role?: string; name?: string; text?: string },
) {
  const ref = normalizeRef(opts.ref) || normalizeRef(opts.target) || normalizeRef(opts.selector);
  if (ref) return page.locator(`[data-lc-ref="${ref}"]`).first();
  const r = (opts.role ?? "").trim();
  const n = (opts.name ?? "").trim();
  if (r) {
    return (n ? page.getByRole(r, { name: n }) : page.getByRole(r)).first();
  }
  const sel = (opts.selector ?? opts.target ?? "").trim();
  if (sel) return page.locator(sel).first();
  const txt = (opts.text ?? "").trim();
  if (txt) return page.getByText(txt).first();
  return null;
}

export default function (pi: ExtensionAPI) {
  pi.on("session_shutdown", async () => {
    await resetBrowserSession();
  });

  // ── BrowserNavigate ──────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserNavigate",
    label: "BrowserNavigate",
    description:
      "Navigate the browser to a URL. Must start with http:// or https://. " +
      "After navigating, call BrowserSnapshot to inspect interactive elements/forms/refs, or BrowserExtract to read article text.",
    parameters: Type.Object({
      url: Type.String({ description: "URL to navigate to" }),
      waitUntil: Type.Optional(Type.String({ description: "domcontentloaded (default), load, or networkidle" })),
    }),
    async execute(_id, { url, waitUntil }) {
      const u = (url ?? "").trim();
      if (!u) return errorResult("Error: url is required");
      if (!u.startsWith("http://") && !u.startsWith("https://")) {
        return errorResult("Error: url must start with http:// or https://");
      }
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        sess.consoleErrors = [];
        sess.networkErrors = [];
        const wu = waitUntil === "load" || waitUntil === "networkidle" ? waitUntil : "domcontentloaded";
        const resp = await sess.page.goto(u, { waitUntil: wu });
        sess.history.push(sess.page.url());
        sess.extractCache.clear();
        const status = resp ? resp.status() : "?";
        const title = await sess.page.title();
        const errReport = formatErrorDelta(sess, 0, 0);
        return textResult(`[status=${status}] ${sess.page.url()}\ntitle: ${title}${errReport}`);
      } catch (e: any) {
        return errorResult(`Error navigating to ${u}: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserSnapshot ──────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserSnapshot",
    label: "BrowserSnapshot",
    description:
      "Capture a compact semantic snapshot of the current page: headings, visible alerts/errors, " +
      "and interactive elements (inputs, forms, buttons, links, selects) with [ref=eN] and CSS selectors.",
    parameters: Type.Object({}),
    async execute() {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        const snap = await sess.page.evaluate(collectDomSnapshot);
        const title = await sess.page.title();
        const lines: string[] = [
          `URL: ${sess.page.url()} | Title: ${title} | Errors: console=${sess.consoleErrors.length}, net=${sess.networkErrors.length}`,
        ];
        if (snap.alerts.length > 0) {
          lines.push("Alerts/Errors on page:");
          for (const a of snap.alerts) lines.push(`  ! ${a}`);
        }
        if (snap.headings.length > 0) {
          lines.push("Headings:");
          for (const h of snap.headings) lines.push(`  ${h}`);
        }
        if (snap.elements.length === 0) {
          lines.push("(no visible interactive elements detected)");
        } else {
          lines.push(`Interactive elements (${snap.elements.length}):`);
          for (const el of snap.elements) {
            const attrs: string[] = [];
            if (el.type) attrs.push(`type=${el.type}`);
            if (el.role) attrs.push(`role=${el.role}`);
            if (el.value !== undefined) attrs.push(`val=${JSON.stringify(el.value)}`);
            if (el.disabled) attrs.push("disabled");
            if (el.options && el.options.length > 0) attrs.push(`options=[${el.options.join(", ")}]`);
            const attrStr = attrs.length > 0 ? ` (${attrs.join(", ")})` : "";
            lines.push(`  [${el.ref}] <${el.tag}> "${el.label}"${attrStr} -> selector: ${el.selector}`);
          }
        }
        let out = lines.join("\n");
        if (out.length > MAX_SNAPSHOT_CHARS) {
          out = out.slice(0, MAX_SNAPSHOT_CHARS) + "\n... [snapshot truncated]";
        }
        return textResult(out);
      } catch (e: any) {
        return errorResult(`Error capturing snapshot: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserClick ─────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserClick",
    label: "BrowserClick",
    description:
      "Click an element by ref from BrowserSnapshot (e.g. 'e3'), CSS selector, ARIA role (+ optional name), or visible text.",
    parameters: Type.Object({
      selector: Type.Optional(Type.String({ description: "CSS selector or [ref=eN]" })),
      target: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot (e.g. 'e3') or CSS selector" })),
      ref: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot (e.g. 'e3')" })),
      role: Type.Optional(Type.String({ description: "ARIA role (e.g. button, link)" })),
      name: Type.Optional(Type.String({ description: "Accessible name for role" })),
      text: Type.Optional(Type.String({ description: "Visible text of element to click" })),
    }),
    async execute(_id, { selector, target, ref, role, name, text }) {
      const hasTarget = Boolean(
        (ref ?? target ?? selector ?? role ?? text ?? "").trim()
      );
      if (!hasTarget) {
        return errorResult("Error: provide either 'selector' or 'role' (or 'ref'/'target'/'text')");
      }
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const loc = resolveLocator(sess.page, { selector, target, ref, role, name, text });
      if (!loc) {
        return errorResult("Error: provide either 'selector' or 'role' (or 'ref'/'target'/'text')");
      }
      const prevConsole = sess.consoleErrors.length;
      const prevNet = sess.networkErrors.length;
      try {
        await loc.click();
        await sess.page.waitForLoadState("domcontentloaded", { timeout: 5_000 }).catch(() => {});
        await sess.page.waitForTimeout(150);
        sess.history.push(sess.page.url());
        sess.extractCache.clear();
        const errReport = formatErrorDelta(sess, prevConsole, prevNet);
        return textResult(`clicked. url=${sess.page.url()}${errReport}`);
      } catch (e: any) {
        return errorResult(`Error clicking: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserType ──────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserType",
    label: "BrowserType",
    description: "Fill a form field by CSS selector or BrowserSnapshot ref (e.g. 'e2'). Optionally submit with Enter.",
    parameters: Type.Object({
      selector: Type.Optional(Type.String({ description: "CSS selector of the input" })),
      target: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot (e.g. 'e2') or CSS selector" })),
      ref: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot (e.g. 'e2')" })),
      text: Type.String({ description: "Text to type" }),
      submit: Type.Optional(Type.Boolean({ description: "Press Enter after typing" })),
    }),
    async execute(_id, { selector, target, ref, text, submit }) {
      const targetStr = (ref ?? target ?? selector ?? "").trim();
      const t = text ?? "";
      if (!targetStr) return errorResult("Error: selector is required");
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const loc = resolveLocator(sess.page, { selector, target, ref });
      if (!loc) return errorResult("Error: selector is required");
      const prevConsole = sess.consoleErrors.length;
      const prevNet = sess.networkErrors.length;
      try {
        await loc.fill(t);
        if (submit) {
          await loc.press("Enter");
          await sess.page.waitForLoadState("domcontentloaded", { timeout: 5_000 }).catch(() => {});
          await sess.page.waitForTimeout(150);
          sess.history.push(sess.page.url());
          sess.extractCache.clear();
        }
        const errReport = formatErrorDelta(sess, prevConsole, prevNet);
        return textResult(`typed ${t.length} chars into ${targetStr}${submit ? " + Enter" : ""}${errReport}`);
      } catch (e: any) {
        return errorResult(`Error typing: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserSelect ────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserSelect",
    label: "BrowserSelect",
    description: "Select an option from a <select> dropdown element by CSS selector or ref, matching by value, label, or index.",
    parameters: Type.Object({
      selector: Type.Optional(Type.String({ description: "CSS selector of the <select> element" })),
      target: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot or CSS selector" })),
      ref: Type.Optional(Type.String({ description: "Ref from BrowserSnapshot" })),
      value: Type.Optional(Type.String({ description: "Value attribute of the option to select" })),
      label: Type.Optional(Type.String({ description: "Visible text/label of the option to select" })),
      index: Type.Optional(Type.Integer({ description: "0-based index of the option to select" })),
    }),
    async execute(_id, { selector, target, ref, value, label, index }) {
      const sel = (ref ?? target ?? selector ?? "").trim();
      if (!sel) return errorResult("Error: selector is required");
      if (value === undefined && label === undefined && index === undefined) {
        return errorResult("Error: provide at least one of 'value', 'label', or 'index'");
      }
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const loc = resolveLocator(sess.page, { selector, target, ref });
      if (!loc) return errorResult("Error: selector is required");
      const prevConsole = sess.consoleErrors.length;
      const prevNet = sess.networkErrors.length;
      try {
        let optionArg: any;
        if (label !== undefined) {
          optionArg = { label: String(label) };
        } else if (value !== undefined) {
          optionArg = { value: String(value) };
        } else {
          optionArg = { index: Number(index) };
        }
        const selectedValues = await loc.selectOption(optionArg);
        await sess.page.waitForLoadState("domcontentloaded", { timeout: 5_000 }).catch(() => {});
        await sess.page.waitForTimeout(100);
        sess.history.push(sess.page.url());
        sess.extractCache.clear();
        const errReport = formatErrorDelta(sess, prevConsole, prevNet);
        return textResult(`selected option on ${sel}: [${selectedValues.join(", ")}]${errReport}`);
      } catch (e: any) {
        return errorResult(`Error selecting option on ${sel}: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserScroll ────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserScroll",
    label: "BrowserScroll",
    description: "Scroll the current page up, down, top, or bottom (default 800px down).",
    parameters: Type.Object({
      direction: Type.Optional(Type.String({ description: "up, down, top, or bottom" })),
      amount: Type.Optional(Type.Integer({ description: "Pixels (default 800)" })),
    }),
    async execute(_id, { direction, amount }) {
      const dir = ((direction ?? "down") as string).toLowerCase();
      const amt = typeof amount === "number" ? amount : 800;
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        if (dir === "top") {
          await sess.page.evaluate(() => window.scrollTo(0, 0));
        } else if (dir === "bottom") {
          await sess.page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
        } else {
          const dy = dir === "down" ? amt : -amt;
          await sess.page.evaluate((d: number) => window.scrollBy(0, d), dy);
        }
        return textResult(`scrolled ${dir}${dir === "top" || dir === "bottom" ? "" : ` by ${amt}px`}`);
      } catch (e: any) {
        return errorResult(`Error scrolling: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserExtract ───────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserExtract",
    label: "BrowserExtract",
    description:
      "Extract the current page's text in 2KB chunks with cursor+has_more. " +
      "mode='readable' (default) extracts main article text; mode='full' includes forms, nav, and headers.",
    parameters: Type.Object({
      cursor: Type.Optional(Type.String({ description: "Byte offset to start from (default 0)" })),
      mode: Type.Optional(Type.String({ description: "'readable' (default) or 'full' (includes forms & nav)" })),
      selector: Type.Optional(Type.String({ description: "Optional CSS selector to scope extraction (forces full mode)" })),
    }),
    async execute(_id, { cursor, mode, selector }) {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const m = selector || mode === "full" ? `full:${selector || "body"}` : "readable";
      try {
        if (!sess.extractCache.has(m)) {
          let text: string;
          if (selector || mode === "full") {
            text = await sess.page.evaluate(fullPageText, selector);
          } else {
            text = await sess.page.evaluate(readablePageText);
            if (!text) {
              text = await sess.page.evaluate(fullPageText);
            }
          }
          sess.extractCache.set(m, text ?? "");
        }
        const full = sess.extractCache.get(m) ?? "";
        const startRaw = parseInt((cursor ?? "0") as string, 10);
        const start = Number.isFinite(startRaw) ? startRaw : 0;
        if (start < 0 || start >= full.length) {
          return textResult(`[cursor=${start} past end (length=${full.length})]`);
        }
        const end = Math.min(start + CHUNK_SIZE, full.length);
        const chunk = full.slice(start, end);
        const hasMore = end < full.length;
        const footerBits = [
          `cursor=${start}`,
          `next=${hasMore ? end : "null"}`,
          `total=${full.length}`,
        ];
        if (hasMore) footerBits.push("has_more=true");
        return textResult(`${chunk}\n[${footerBits.join(" ")}]`);
      } catch (e: any) {
        return errorResult(`Error extracting: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserEvaluate ──────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserEvaluate",
    label: "BrowserEvaluate",
    description:
      "Evaluate a JavaScript expression or function in the current page context and return the serialized result (capped at 4KB).",
    parameters: Type.Object({
      script: Type.String({ description: "JavaScript expression or function body to evaluate" }),
    }),
    async execute(_id, { script }) {
      const code = (script ?? "").trim();
      if (!code) return errorResult("Error: script is required");
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const prevConsole = sess.consoleErrors.length;
      const prevNet = sess.networkErrors.length;
      try {
        const res = await sess.page.evaluate((src: string) => {
          const fn = new Function(`return (${src})`);
          let val: any;
          try {
            val = fn();
            if (typeof val === "function") val = val();
          } catch {
            val = new Function(src)();
          }
          return val;
        }, code);
        let serialized = typeof res === "string" ? res : JSON.stringify(res, null, 2);
        if (serialized === undefined) serialized = "undefined";
        if (serialized.length > MAX_EVAL_CHARS) {
          serialized = serialized.slice(0, MAX_EVAL_CHARS) + "\n... [truncated]";
        }
        const errReport = formatErrorDelta(sess, prevConsole, prevNet);
        return textResult(`${serialized}${errReport}`);
      } catch (e: any) {
        return errorResult(`Error evaluating script: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserWait ──────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserWait",
    label: "BrowserWait",
    description: "Wait for a CSS selector to become visible, text to appear/disappear, or a bounded time in ms (max 15000).",
    parameters: Type.Object({
      selector: Type.Optional(Type.String({ description: "CSS selector to wait for" })),
      text: Type.Optional(Type.String({ description: "Visible text to wait for" })),
      textGone: Type.Optional(Type.String({ description: "Text to wait to disappear" })),
      ms: Type.Optional(Type.Integer({ description: "Milliseconds to sleep (default 1000, max 15000)" })),
    }),
    async execute(_id, { selector, text, textGone, ms }) {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        if (selector && selector.trim()) {
          await sess.page.locator(selector.trim()).first().waitFor({ state: "visible", timeout: 15_000 });
          return textResult(`visible: ${selector.trim()}`);
        }
        if (text && text.trim()) {
          await sess.page.getByText(text.trim()).first().waitFor({ state: "visible", timeout: 15_000 });
          return textResult(`text appeared: ${text.trim()}`);
        }
        if (textGone && textGone.trim()) {
          await sess.page.getByText(textGone.trim()).first().waitFor({ state: "hidden", timeout: 15_000 });
          return textResult(`text gone: ${textGone.trim()}`);
        }
        const delay = Math.min(Math.max(Number(ms ?? 1000), 50), 15_000);
        await sess.page.waitForTimeout(delay);
        return textResult(`waited ${delay}ms`);
      } catch (e: any) {
        return errorResult(`Error waiting: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserBack ──────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserBack",
    label: "BrowserBack",
    description: "Navigate back in the browser's history.",
    parameters: Type.Object({}),
    async execute() {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        await sess.page.goBack({ waitUntil: "domcontentloaded", timeout: 5_000 }).catch(() => {});
        sess.extractCache.clear();
        return textResult(`back. url=${sess.page.url()}`);
      } catch (e: any) {
        return errorResult(`Error going back: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserHistory ───────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserHistory",
    label: "BrowserHistory",
    description: "List the last 20 URLs visited in this session.",
    parameters: Type.Object({}),
    async execute() {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      if (sess.history.length === 0) return textResult("(no pages visited yet)");
      const lines = sess.history.slice(-20).map((u, i) => `${i + 1}. ${u}`);
      return textResult(lines.join("\n"));
    },
  });

  // ── BrowserScreenshot ────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserScreenshot",
    label: "BrowserScreenshot",
    description: "Capture a screenshot of the current page / canvas (PNG) and save it to disk.",
    parameters: Type.Object({
      path: Type.Optional(Type.String({ description: "Target file path (.png)" })),
      fullPage: Type.Optional(Type.Boolean({ description: "Capture full page or viewport only (default false)" })),
    }),
    async execute(_id, { path: outPath, fullPage }) {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      try {
        const fs = await import("node:fs");
        const p = await import("node:path");
        const savePath = (outPath && outPath.trim())
          ? outPath.trim()
          : `screenshots/screen-${Date.now()}.png`;
        const dir = p.dirname(savePath);
        if (dir && !fs.existsSync(dir)) {
          fs.mkdirSync(dir, { recursive: true });
        }
        await sess.page.screenshot({ path: savePath, fullPage: !!fullPage });
        const absPath = p.resolve(savePath);
        const title = await sess.page.title();
        const errCount = sess.consoleErrors.length + sess.networkErrors.length;
        let errReport = "";
        if (errCount > 0) {
          errReport =
            `\n\n⚠️ ATTENTION: Page currently has ${errCount} console/network errors!\n` +
            [...sess.consoleErrors, ...sess.networkErrors].slice(0, 4).join("\n");
        }
        return textResult(`Screenshot captured successfully!\nPath: ${absPath}\nURL: ${sess.page.url()}\nTitle: ${title}${errReport}`);
      } catch (e: any) {
        return errorResult(`Error capturing screenshot: ${e?.message ?? e}`);
      }
    },
  });

  // ── BrowserErrors ────────────────────────────────────────────────────
  pi.registerTool({
    name: "BrowserErrors",
    label: "BrowserErrors",
    description:
      "Get the list of console errors, unhandled JS exceptions, and failed HTTP/XHR network responses (status >= 400) captured by the browser.",
    parameters: Type.Object({
      limit: Type.Optional(Type.Integer({ description: "Max errors to return (default 15)" })),
      clear: Type.Optional(Type.Boolean({ description: "Clear recorded errors after returning (default false)" })),
    }),
    async execute(_id, { limit, clear }) {
      const sess = await ensureSession();
      if (sess.error) return errorResult(`Error: ${sess.error}`);
      const lim = limit && limit > 0 ? limit : 15;
      const totalConsole = sess.consoleErrors.length;
      const totalNet = sess.networkErrors.length;
      if (totalConsole === 0 && totalNet === 0) {
        return textResult("No console or HTTP >= 400 network errors recorded (0 errors).");
      }
      const sections: string[] = [];
      if (totalConsole > 0) {
        const shownC = sess.consoleErrors.slice(0, lim);
        sections.push(`Console errors (${shownC.length}/${totalConsole}):\n` + shownC.join("\n"));
      }
      if (totalNet > 0) {
        const shownN = sess.networkErrors.slice(0, lim);
        sections.push(`Network HTTP >= 400 errors (${shownN.length}/${totalNet}):\n` + shownN.join("\n"));
      }
      if (clear) {
        sess.consoleErrors = [];
        sess.networkErrors = [];
      }
      return textResult(sections.join("\n\n"));
    },
  });
}
