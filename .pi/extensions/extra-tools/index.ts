import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "@sinclair/typebox";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import * as path from "node:path";
import { globFiles, renderGlobOutcome } from "./glob.ts";

/** Coerces incoming tool parameter values from string, array, or object into clean string. */
function coerceToString(val: unknown): string {
  if (val === null || val === undefined) return "";
  if (typeof val === "string") return val;
  if (Array.isArray(val)) {
    return val.length > 0 ? coerceToString(val[0]) : "";
  }
  if (typeof val === "object") {
    const obj = val as Record<string, unknown>;
    for (const key of ["pattern", "query", "url", "path", "q", "href", "target"]) {
      if (typeof obj[key] === "string") return obj[key] as string;
    }
    return JSON.stringify(val);
  }
  return String(val);
}

// Ports of tools.py::_glob, _webfetch, _websearch. Pi ships its own grep/find,
// so those are not re-registered here.
export default function (pi: ExtensionAPI) {
  // ── glob ────────────────────────────────────────────────────────────────
  pi.registerTool({
    name: "glob",
    label: "Glob",
    description:
      "Find files matching a glob pattern. Returns a sorted list of matching paths (up to 100). " +
      "Common dependency/build/cache dirs (node_modules, .git, dist, …) are skipped, and the walk " +
      "is bounded — for a focused search, pass a `path` rather than globbing a whole home directory.",
    parameters: Type.Object({
      pattern: Type.String({ description: "Glob pattern e.g. **/*.py or src/**/*.java" }),
      path: Type.Optional(Type.String({ description: "Base directory (default: current working directory)" })),
    }),
    async execute(_id, params: any) {
      try {
        const rawPattern = coerceToString(params?.pattern);
        const pattern = rawPattern.trim().replace(/^["'`]|["'`]$/g, "");
        if (!pattern) {
          return {
            content: [
              {
                type: "text",
                text: "Error: Glob pattern cannot be empty. Please provide a pattern (e.g. '**/*.java', 'src/**/*.ts', or '*.json').",
              },
            ],
            details: {},
            isError: true,
          };
        }

        const rawPath = coerceToString(params?.path);
        let base = rawPath ? rawPath.trim().replace(/^["'`]|["'`]$/g, "") : "";
        if (base.startsWith("~")) {
          base = path.join(homedir(), base.slice(1));
        }
        base = base ? path.resolve(process.cwd(), base) : process.cwd();

        if (!existsSync(base)) {
          return {
            content: [
              {
                type: "text",
                text: `Error: Base directory '${base}' does not exist. Please check the path or omit it to search from the current working directory.`,
              },
            ],
            details: {},
            isError: true,
          };
        }

        // Bounded walk: prunes heavy dirs and caps total entries scanned so a
        // recursive glob from a huge root can't exhaust the process heap.
        const outcome = await globFiles(pattern, { base });
        return {
          content: [{ type: "text", text: renderGlobOutcome(outcome) }],
          details: {},
        };
      } catch (e) {
        return {
          content: [{ type: "text", text: `Error: ${(e as Error).message}` }],
          details: {},
          isError: true,
        };
      }
    },
  });

  // ── webfetch ────────────────────────────────────────────────────────────
  pi.registerTool({
    name: "webfetch",
    label: "WebFetch",
    description: "Fetch a URL and return its text content (HTML stripped). Capped at 25K chars.",
    parameters: Type.Object({
      url: Type.String({ description: "URL to fetch (HTTP or HTTPS)" }),
      prompt: Type.Optional(Type.String({ description: "Hint for what to extract (informational)" })),
    }),
    async execute(_id, params: any) {
      try {
        const rawUrl = coerceToString(params?.url);
        let url = rawUrl.trim().replace(/^["'`]|["'`]$/g, "");
        if (!url) {
          return {
            content: [
              {
                type: "text",
                text: "Error: URL cannot be empty. Please provide a valid HTTP or HTTPS URL.",
              },
            ],
            details: {},
            isError: true,
          };
        }

        if (!/^https?:\/\//i.test(url)) {
          url = `https://${url}`;
        }

        try {
          new URL(url);
        } catch {
          return {
            content: [
              {
                type: "text",
                text: `Error: Invalid URL format '${url}'. Please provide a well-formed HTTP/HTTPS URL.`,
              },
            ],
            details: {},
            isError: true,
          };
        }

        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 30_000);
        let res: Response;
        try {
          res = await fetch(url, {
            headers: { "User-Agent": "little-coder/0.1" },
            redirect: "follow",
            signal: controller.signal,
          });
        } catch (fetchErr: any) {
          clearTimeout(timer);
          const isTimeout = fetchErr.name === "AbortError";
          return {
            content: [
              {
                type: "text",
                text: isTimeout
                  ? `Error: Request to '${url}' timed out after 30 seconds.`
                  : `Error fetching URL: ${fetchErr.message || String(fetchErr)}`,
              },
            ],
            details: {},
            isError: true,
          };
        }
        clearTimeout(timer);

        if (!res.ok) {
          return {
            content: [{ type: "text", text: `Error: HTTP ${res.status} ${res.statusText}` }],
            details: {},
            isError: true,
          };
        }

        const ct = res.headers.get("content-type") || "";
        let text = await res.text();
        if (ct.includes("html")) {
          text = text.replace(/<script[^>]*>[\s\S]*?<\/script>/gi, "");
          text = text.replace(/<style[^>]*>[\s\S]*?<\/style>/gi, "");
          text = text.replace(/<[^>]+>/g, " ");
          text = text.replace(/\s+/g, " ").trim();
        }
        if (text.length > 25_000) text = text.slice(0, 25_000);
        return { content: [{ type: "text", text }], details: {} };
      } catch (e) {
        return {
          content: [{ type: "text", text: `Error: ${(e as Error).message}` }],
          details: {},
          isError: true,
        };
      }
    },
  });

  // ── websearch ───────────────────────────────────────────────────────────
  pi.registerTool({
    name: "websearch",
    label: "WebSearch",
    description: "Search the web via DuckDuckGo and return the top ~8 results as Markdown.",
    parameters: Type.Object({
      query: Type.String({ description: "Search query" }),
    }),
    async execute(_id, params: any) {
      try {
        let rawQuery = params?.query;
        if (Array.isArray(rawQuery)) {
          rawQuery = rawQuery.map(coerceToString).join(" ");
        } else {
          rawQuery = coerceToString(rawQuery);
        }
        const query = rawQuery.trim().replace(/^["'`]|["'`]$/g, "");
        if (!query) {
          return {
            content: [
              {
                type: "text",
                text: "Error: Search query cannot be empty. Please provide search terms.",
              },
            ],
            details: {},
            isError: true,
          };
        }

        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 30_000);
        const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
        let res: Response;
        try {
          res = await fetch(url, {
            headers: { "User-Agent": "Mozilla/5.0 (compatible)" },
            redirect: "follow",
            signal: controller.signal,
          });
        } catch (fetchErr: any) {
          clearTimeout(timer);
          const isTimeout = fetchErr.name === "AbortError";
          return {
            content: [
              {
                type: "text",
                text: isTimeout
                  ? "Error: Web search request timed out after 30 seconds."
                  : `Error during web search: ${fetchErr.message || String(fetchErr)}`,
              },
            ],
            details: {},
            isError: true,
          };
        }
        clearTimeout(timer);

        const body = await res.text();
        const titleRe = /class="result__title"[^>]*>[\s\S]*?<a[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g;
        const snippetRe = /class="result__snippet"[^>]*>([\s\S]*?)<\/div>/g;
        const titles: Array<{ link: string; title: string }> = [];
        let m: RegExpExecArray | null;
        while ((m = titleRe.exec(body)) && titles.length < 8) {
          titles.push({ link: m[1], title: m[2].replace(/<[^>]+>/g, "").trim() });
        }
        const snippets: string[] = [];
        while ((m = snippetRe.exec(body)) && snippets.length < 8) {
          snippets.push(m[1].replace(/<[^>]+>/g, "").trim());
        }
        if (titles.length === 0) {
          return {
            content: [{ type: "text", text: "No results found" }],
            details: {},
          };
        }
        const out = titles
          .map((t, i) => `**${t.title}**\n${t.link}\n${snippets[i] ?? ""}`)
          .join("\n\n");
        return { content: [{ type: "text", text: out }], details: {} };
      } catch (e) {
        return {
          content: [{ type: "text", text: `Error: ${(e as Error).message}` }],
          details: {},
          isError: true,
        };
      }
    },
  });
}
