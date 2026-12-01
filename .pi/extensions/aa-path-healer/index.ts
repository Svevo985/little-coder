import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import * as fs from "node:fs";
import * as path from "node:path";
import { harnessIntervention } from "../_shared/intervention.ts";

/**
 * Normalized representation of project index entries (both files and directories).
 */
export interface ProjectIndexEntry {
  name: string;
  normName: string;
  fullPath: string;
  relPath: string;
  segments: string[];
  isDirectory: boolean;
}

export interface ProjectIndex {
  exactMap: Map<string, ProjectIndexEntry[]>;
  normMap: Map<string, ProjectIndexEntry[]>;
  allEntries: ProjectIndexEntry[];
}

/**
 * Cache for file & directory tree lookups to keep search instant (O(1) after initial scan).
 * Dynamic and project-agnostic: indexes whatever files and directories exist in the project directory.
 */
const projectTreeCache = new Map<string, ProjectIndex>();

/**
 * In-memory set of recently discovered file & directory paths from tools (glob, grep, find, ls).
 */
export const recentDiscoveredFiles = new Set<string>();

export let lastValidTarget = "";

/**
 * Strips all non-alphanumeric characters and converts to lowercase.
 * Enables matching hallucinated spaces, case differences, and word splits:
 * e.g. "User Management Service" -> "usermanagementservice", "Data Processor Tests" -> "dataprocessortests"
 */
export function normalizeToken(s: string): string {
  if (!s || typeof s !== "string") return "";
  return s.toLowerCase().replace(/[^a-z0-9]/g, "");
}

/**
 * Levenshtein edit distance between two strings.
 */
export function levenshtein(a: string, b: string): number {
  if (a === b) return 0;
  if (!a.length) return b.length;
  if (!b.length) return a.length;
  const row: number[] = [];
  for (let i = 0; i <= b.length; i++) row[i] = i;
  for (let i = 1; i <= a.length; i++) {
    let prev = i;
    for (let j = 1; j <= b.length; j++) {
      const val = a[i - 1] === b[j - 1] ? row[j - 1] : Math.min(row[j - 1], prev, row[j]) + 1;
      row[j - 1] = prev;
      prev = val;
    }
    row[b.length] = prev;
  }
  return row[b.length];
}

/**
 * Multi-criteria fuzzy comparison between a target segment/name and candidate entry name.
 */
export function isFuzzyMatch(target: string, candidate: string): { match: boolean; score: number } {
  if (target === candidate) return { match: true, score: 100 };
  const targetLower = target.toLowerCase();
  const candLower = candidate.toLowerCase();
  if (targetLower === candLower) return { match: true, score: 95 };

  const normTarget = normalizeToken(target);
  const normCand = normalizeToken(candidate);
  if (normTarget.length > 0 && normTarget === normCand) {
    return { match: true, score: 90 };
  }

  // Substring or prefix match with spaces stripped (e.g. "TEST 2026" vs "TEST")
  if (normTarget.length >= 4 && normCand.length >= 4) {
    if (normTarget.startsWith(normCand) || normCand.startsWith(normTarget)) {
      return { match: true, score: 85 };
    }
  }

  // Levenshtein on normalized tokens (handles spaces stripped + small typos)
  if (normTarget.length >= 4 && normCand.length >= 4) {
    const normDist = levenshtein(normTarget, normCand);
    const maxNormLen = Math.max(normTarget.length, normCand.length);
    const allowedNormDist = maxNormLen <= 6 ? 1 : Math.max(1, Math.floor(maxNormLen * 0.25));
    if (normDist <= allowedNormDist) {
      return { match: true, score: 80 - normDist };
    }
  }

  // Levenshtein on lowercase strings
  if (targetLower.length >= 4 && candLower.length >= 4) {
    const dist = levenshtein(targetLower, candLower);
    const maxLen = Math.max(targetLower.length, candLower.length);
    const allowedDist = maxLen <= 6 ? 1 : Math.max(1, Math.floor(maxLen * 0.25));
    if (dist <= allowedDist) {
      return { match: true, score: 75 - dist };
    }
  }

  return { match: false, score: 0 };
}

/**
 * Sanitizes raw string input from LLM tool calls.
 * Removes outer quotes, backticks, escaped characters, markdown links, line numbers,
 * trailing ellipses, and duplicate slashes.
 */
export function sanitizeRawPath(rawInput: string): string {
  if (!rawInput || typeof rawInput !== "string") return "";
  let p = rawInput.trim();

  // Strip leading/trailing matching quotes or backticks
  p = p.replace(/^["'`]+|["'`]+$/g, "").trim();

  // Unescape backslash-escaped characters (spaces, parens, brackets, quotes)
  p = p.replace(/\\([ \t()[\]{}'"])/g, "$1");

  // Normalize backslashes to forward slashes
  p = p.replace(/\\/g, "/");

  // Unwrap markdown link syntax [text](path)
  const mdMatch = p.match(/^\[.*?\]\((.*?)\)$/);
  if (mdMatch) {
    p = mdMatch[1].trim();
  }

  // Strip file:// prefix if present
  p = p.replace(/^file:\/\//, "");

  // Strip line/column numbers or anchor suffixes: :123, :123:45, #L10, #L10-L20
  p = p.replace(/(?::\d+(?::\d+)?|#L\d+(?:-L\d+)?)$/, "");

  // Strip asterisks and inner ellipses
  p = p.replace(/\*+/g, "").replace(/\.{3,}/g, "").replace(/…/g, "");

  // Strip trailing ellipsis / dots
  p = p.replace(/[\s/]*\.{2,}$/, "").replace(/[\s/]*…$/, "");

  // Normalize duplicate slashes (preserve leading slash if absolute)
  const isAbs = p.startsWith("/");
  p = p.replace(/\/+/g, "/");
  if (isAbs && !p.startsWith("/")) p = `/${p}`;

  return p.trim();
}

/**
 * Builds or retrieves the project index for both files and directories in rootDir.
 */
function getProjectIndex(rootDir: string): ProjectIndex {
  const cached = projectTreeCache.get(rootDir);
  if (cached) return cached;

  const exactMap = new Map<string, ProjectIndexEntry[]>();
  const normMap = new Map<string, ProjectIndexEntry[]>();
  const allEntries: ProjectIndexEntry[] = [];

  function walk(current: string, depth = 0) {
    if (depth > 14) return;
    let dirents: fs.Dirent[];
    try {
      dirents = fs.readdirSync(current, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of dirents) {
      if (
        entry.name === ".git" ||
        entry.name === "target" ||
        entry.name === "build" ||
        entry.name === ".gradle" ||
        entry.name === "node_modules" ||
        entry.name === ".codegraph" ||
        entry.name === ".cache"
      ) {
        continue;
      }

      const full = path.join(current, entry.name);
      const rel = path.relative(rootDir, full).replace(/\\/g, "/");
      const isDir = entry.isDirectory();
      const normName = normalizeToken(entry.name);
      const segments = rel.split("/").map(normalizeToken).filter((s) => s.length > 0);

      const item: ProjectIndexEntry = {
        name: entry.name,
        normName,
        fullPath: full,
        relPath: rel,
        segments,
        isDirectory: isDir,
      };

      allEntries.push(item);

      const exactList = exactMap.get(entry.name) ?? [];
      exactList.push(item);
      exactMap.set(entry.name, exactList);

      if (normName) {
        const normList = normMap.get(normName) ?? [];
        normList.push(item);
        normMap.set(normName, normList);
      }

      if (isDir) {
        walk(full, depth + 1);
      }
    }
  }

  walk(rootDir);
  const index: ProjectIndex = { exactMap, normMap, allEntries };
  projectTreeCache.set(rootDir, index);
  return index;
}

/**
 * Searches the project tree index for a matching file or directory.
 * Considers exact match, normalized match (stripped spaces/case), and Levenshtein fuzzy match,
 * scoring candidates by subpath segment overlap and extension match.
 */
function searchProjectIndex(
  targetPath: string,
  rootDir: string
): { path: string; healed: boolean } | null {
  const index = getProjectIndex(rootDir);
  const rawBase = path.basename(targetPath);
  if (!rawBase || rawBase === "." || rawBase === "/") return null;

  const normBase = normalizeToken(rawBase);
  const targetSegments = targetPath.split(/[/\\]+/).map(normalizeToken).filter((s) => s.length > 0);
  const wantsDir = targetPath.endsWith("/") || targetSegments.length <= 1;

  // 1. Check recentDiscoveredFiles
  for (const disc of recentDiscoveredFiles) {
    const discBase = path.basename(disc);
    if (discBase === rawBase || normalizeToken(discBase) === normBase) {
      return { path: disc, healed: true };
    }
  }

  // 2. Candidate collection
  const candidatePool: Array<{ entry: ProjectIndexEntry; baseScore: number }> = [];
  const seenPaths = new Set<string>();

  const addCandidate = (entry: ProjectIndexEntry, baseScore: number) => {
    if (seenPaths.has(entry.fullPath)) return;
    seenPaths.add(entry.fullPath);
    candidatePool.push({ entry, baseScore });
  };

  // Exact name matches
  const exacts = index.exactMap.get(rawBase);
  if (exacts) {
    for (const e of exacts) addCandidate(e, 100);
  }

  // Case-insensitive / normalized name matches
  if (normBase) {
    const norms = index.normMap.get(normBase);
    if (norms) {
      for (const e of norms) addCandidate(e, 90);
    }
  }

  // Fuzzy matches on basename if pool is empty or to catch close typos
  if (candidatePool.length === 0) {
    for (const e of index.allEntries) {
      const matchRes = isFuzzyMatch(rawBase, e.name);
      if (matchRes.match) {
        addCandidate(e, matchRes.score);
      }
    }
  }

  if (candidatePool.length === 0) return null;

  // If single candidate with high confidence
  if (candidatePool.length === 1 && candidatePool[0].baseScore >= 70) {
    return { path: candidatePool[0].entry.fullPath, healed: true };
  }

  // 3. Multi-candidate scoring by path segments and extensions
  const targetExt = path.extname(rawBase).toLowerCase();
  let bestEntry: ProjectIndexEntry | null = null;
  let bestTotalScore = -1;

  for (const { entry, baseScore } of candidatePool) {
    let score = baseScore;

    // Segment overlap score
    for (const seg of targetSegments) {
      if (entry.segments.includes(seg)) {
        score += 15;
      }
    }

    // Extension match bonus
    const candExt = path.extname(entry.name).toLowerCase();
    if (targetExt && candExt === targetExt) {
      score += 10;
    }

    // Directory match bonus
    if (wantsDir && entry.isDirectory) {
      score += 5;
    }

    if (score > bestTotalScore) {
      bestTotalScore = score;
      bestEntry = entry;
    }
  }

  if (bestEntry) {
    return { path: bestEntry.fullPath, healed: true };
  }

  return null;
}

/**
 * Checks if the input path's prefix is a fuzzy/mangled representation of cwd.
 */
function fuzzyMatchCwdPrefix(inputPath: string, cwd: string): string | null {
  const normPath = inputPath.replace(/\\/g, "/").replace(/\/+$/, "");
  const normCwd = cwd.replace(/\\/g, "/").replace(/\/+$/, "");

  const pathParts = normPath.split("/").filter(Boolean);
  const cwdParts = normCwd.split("/").filter(Boolean);

  if (pathParts.length < cwdParts.length) return null;

  let matchCount = 0;
  for (let i = 0; i < cwdParts.length; i++) {
    const pSeg = pathParts[i];
    const cSeg = cwdParts[i];
    if (pSeg === cSeg || pSeg.toLowerCase() === cSeg.toLowerCase()) {
      matchCount++;
      continue;
    }
    const normP = normalizeToken(pSeg);
    const normC = normalizeToken(cSeg);
    if (normP && normP === normC) {
      matchCount++;
      continue;
    }
    if (normP.length >= 4 && normC.length >= 4 && (normP.startsWith(normC) || normC.startsWith(normP))) {
      matchCount++;
      continue;
    }
    const maxLen = Math.max(pSeg.length, cSeg.length);
    const dist = levenshtein(pSeg.toLowerCase(), cSeg.toLowerCase());
    if (dist <= Math.max(2, Math.floor(maxLen * 0.35))) {
      matchCount++;
      continue;
    }
    return null;
  }

  if (matchCount === cwdParts.length) {
    const remainder = pathParts.slice(cwdParts.length).join("/");
    return remainder ? path.resolve(cwd, remainder) : cwd;
  }
  return null;
}

/**
 * Walks down the filesystem step-by-step from root or cwd, matching each segment
 * against actual directory entries on disk (exact, normalized, or fuzzy).
 * Rescues misspelled directories on the host filesystem generically.
 */
function resolveFsStepByStep(
  inputPath: string,
  cwd: string
): { path: string; healed: boolean } | null {
  const isAbs = path.isAbsolute(inputPath);
  const parts = inputPath.split(/[/\\]+/).filter(Boolean);
  if (parts.length === 0) return null;

  let current = isAbs ? "/" : cwd;
  let healed = false;

  for (const part of parts) {
    const directCandidate = path.join(current, part);
    if (fs.existsSync(directCandidate)) {
      current = directCandidate;
      continue;
    }

    // Inspect real children of current directory
    let entries: string[] = [];
    try {
      entries = fs.readdirSync(current);
    } catch {
      return null;
    }

    let bestChild: string | null = null;
    let bestScore = 0;

    for (const entry of entries) {
      const res = isFuzzyMatch(part, entry);
      if (res.match && res.score > bestScore) {
        bestScore = res.score;
        bestChild = entry;
      }
    }

    if (bestChild) {
      current = path.join(current, bestChild);
      healed = true;
    } else {
      return null;
    }
  }

  if (fs.existsSync(current)) {
    return { path: path.resolve(current), healed };
  }
  return null;
}

/**
 * Clear basename and project tree cache (e.g. on session_start)
 */
export function clearPathHealerCache(): void {
  projectTreeCache.clear();
  recentDiscoveredFiles.clear();
  lastValidTarget = "";
}

/**
 * Robust, project-agnostic path auto-normalizer & healer.
 * Rescues unquoted paths, trailing dots, backslashes, repeated segments,
 * hallucinated spaces, word splits, case differences, and misspelled directories
 * across ANY project without hardcoding.
 */
export function healPath(
  rawInput: string,
  cwd: string
): { path: string; healed: boolean; original: string } {
  if (!rawInput || typeof rawInput !== "string") {
    return { path: rawInput, healed: false, original: rawInput };
  }

  const original = rawInput;
  const p = sanitizeRawPath(rawInput);
  if (!p) {
    return { path: rawInput, healed: false, original };
  }

  const isAbs = path.isAbsolute(p);

  // 1. Direct hit relative to cwd (check relative paths first to avoid polluting across cwd)
  if (!isAbs) {
    const cwdCandidate = path.resolve(cwd, p);
    if (fs.existsSync(cwdCandidate)) {
      const isHealed = p.startsWith("./") || cwdCandidate !== path.resolve(cwd, original);
      return { path: cwdCandidate, healed: isHealed, original };
    }
  }

  // 2. Direct hit on filesystem (for absolute paths)
  if (isAbs && fs.existsSync(p)) {
    return { path: path.resolve(p), healed: path.resolve(p) !== path.resolve(original), original };
  }

  // 3. Strip redundant leading ./
  if (p.startsWith("./")) {
    const stripped = path.resolve(cwd, p.slice(2));
    if (fs.existsSync(stripped)) {
      return { path: stripped, healed: true, original };
    }
  }

  // 4. Exact cwd prefix check
  const normalizedCwd = cwd.replace(/\\/g, "/").replace(/\/+$/, "");
  if (p.startsWith(normalizedCwd)) {
    const rel = p.slice(normalizedCwd.length).replace(/^\/+/, "");
    const full = path.resolve(cwd, rel);
    if (fs.existsSync(full)) {
      return { path: full, healed: true, original };
    }
  }

  // 5. Fuzzy match against cwd prefix (e.g. misspelled parent or cwd segments)
  const cwdFuzzyMatch = fuzzyMatchCwdPrefix(p, cwd);
  if (cwdFuzzyMatch) {
    if (fs.existsSync(cwdFuzzyMatch)) {
      return { path: cwdFuzzyMatch, healed: true, original };
    }
    const relRemainder = path.relative(cwd, cwdFuzzyMatch);
    if (relRemainder && relRemainder !== ".") {
      const indexedRemainder = searchProjectIndex(relRemainder, cwd);
      if (indexedRemainder) {
        return { path: indexedRemainder.path, healed: true, original };
      }
    }
  }

  // 6. Step-by-step filesystem matching (rescues misspelled directories on host filesystem)
  const fsResolved = resolveFsStepByStep(p, cwd);
  if (fsResolved && fsResolved.healed) {
    return { path: fsResolved.path, healed: true, original };
  }

  // 7. Dynamic Project Index Search (indexes both files and directories, spaces stripped & fuzzy)
  const treeMatch = searchProjectIndex(p, cwd);
  if (treeMatch) {
    return { path: treeMatch.path, healed: true, original };
  }

  // 8. Parent Directory Healing: if target file does not exist yet (e.g. write tool call),
  // but parent directory has typos/spaces, heal the directory and attach basename.
  const dirPart = path.dirname(p);
  const basePart = path.basename(p);
  if (dirPart && dirPart !== "." && dirPart !== "/" && basePart && basePart !== p) {
    const healedDir = healPath(dirPart, cwd);
    if (healedDir.healed && fs.existsSync(healedDir.path)) {
      try {
        if (fs.statSync(healedDir.path).isDirectory()) {
          const combined = path.join(healedDir.path, basePart);
          return { path: combined, healed: true, original };
        }
      } catch {}
    }
  }

  // 9. Fallback: return path resolved against cwd
  const fallback = isAbs ? path.resolve(p) : path.resolve(cwd, p);
  return { path: fallback, healed: false, original };
}

/**
 * Heals oldText by finding the exact verbatim block in the file if minor whitespace/indentation differs.
 */
export function healEditOldText(
  filePath: string,
  oldText: string,
  cwd?: string
): { oldText: string; healed: boolean } {
  if (!oldText || !filePath) {
    return { oldText, healed: false };
  }

  const resolved = cwd && !path.isAbsolute(filePath) ? path.resolve(cwd, filePath) : path.resolve(filePath);
  if (!fs.existsSync(resolved)) {
    return { oldText, healed: false };
  }

  let content: string;
  try {
    content = fs.readFileSync(resolved, "utf-8");
  } catch {
    return { oldText, healed: false };
  }

  if (content.includes(oldText)) {
    return { oldText, healed: false };
  }

  // Try trimmed lines comparison
  const normalizeLines = (text: string) => text.split("\n").map((l) => l.trim()).filter((l) => l.length > 0);
  const targetLines = normalizeLines(oldText);
  if (targetLines.length === 0) return { oldText, healed: false };

  const contentRawLines = content.split("\n");
  for (let i = 0; i <= contentRawLines.length - targetLines.length; i++) {
    let match = true;
    for (let j = 0; j < targetLines.length; j++) {
      if (contentRawLines[i + j].trim() !== targetLines[j]) {
        match = false;
        break;
      }
    }
    if (match) {
      const verbatimSlice = contentRawLines.slice(i, i + targetLines.length).join("\n");
      return { oldText: verbatimSlice, healed: true };
    }
  }

  return { oldText, healed: false };
}

/**
 * Cleans bash commands by replacing mangled paths or unquoted paths with spaces with clean relative paths.
 * Project-agnostic.
 */
export function healBashCommand(cmd: string, cwd: string): { command: string; healed: boolean } {
  if (!cmd || typeof cmd !== "string") {
    return { command: cmd, healed: false };
  }

  let cleaned = cmd;

  // Unwrap bash -c "..." or bash -c '...'
  const bashCMatch = cleaned.match(/^bash\s+-c\s+["'](.*)["']\s*$/);
  if (bashCMatch) {
    const inner = healBashCommand(bashCMatch[1], cwd);
    return { command: `bash -c "${inner.command.replace(/"/g, '\\"')}"`, healed: true };
  }

  // Strip redundant leading cd <path> && or cd <path> ; if navigating to cwd
  cleaned = cleaned.replace(/^cd\s+[^;&|]+(?:\s*&&\s*|\s*;\s*)/, "");

  // Rewrite shell builtin 'read <path>' or 'read_file <path>' to 'cat <path>'
  cleaned = cleaned.replace(/^(?:read|read_file|read_file_path)\s+(["']?[^"'\s;&|]+["']?)/, "cat $1");

  // Strip redundant binary absolute prefixes (e.g. /bin/cat -> cat, /usr/bin/find -> find)
  cleaned = cleaned.replace(/(?:["']?)(?:\/usr)?\/bin\/(cat|head|tail|less|ls|find|grep|sed|awk|pwd)\b/g, "$1");

  // Replace absolute path to cwd with relative .
  const normalizedCwd = cwd.replace(/\\/g, "/").replace(/\/+$/, "");
  cleaned = cleaned.replace(new RegExp(normalizedCwd.replace(/[-/\\^$*+?.()|[\]{}]/g, "\\$&") + "\\b", "g"), ".");

  // For cat, head, tail, less, realpath, ls, stat, file: heal the target argument
  const fileCmdMatch = cleaned.match(
    /^(cat|head|tail|less|realpath|ls|stat|file)\s+(?:\"([^\"]+)\"|\'([^\']+)\'|([^\s;&|]+))(.*)$/
  );
  if (fileCmdMatch) {
    const rawTarget = (fileCmdMatch[2] || fileCmdMatch[3] || fileCmdMatch[4] || "").trim();
    if (rawTarget && rawTarget !== "." && !rawTarget.startsWith("-")) {
      const res = healPath(rawTarget, cwd);
      if (res.healed || fs.existsSync(res.path)) {
        const rel = makeRelativePath(res.path, cwd);
        const formatted = rel.includes(" ") ? `"${rel}"` : rel;
        cleaned = `${fileCmdMatch[1]} ${formatted}${fileCmdMatch[5] ?? ""}`;
      }
    }
  }

  return { command: cleaned, healed: cleaned !== cmd };
}

/**
 * Convert absolute paths inside cwd to short relative paths starting with ./ or .
 */
export function makeRelativePath(absOrRel: string, cwd: string): string {
  if (!absOrRel || typeof absOrRel !== "string") return absOrRel;
  const normalizedCwd = cwd.replace(/\\/g, "/").replace(/\/+$/, "");
  let normalizedPath = absOrRel.replace(/\\/g, "/").trim();

  if (normalizedPath === normalizedCwd || normalizedPath === normalizedCwd + "/") {
    return ".";
  }

  if (normalizedPath.startsWith(normalizedCwd + "/")) {
    const rel = normalizedPath.slice(normalizedCwd.length + 1);
    return `./${rel}`;
  }
  return absOrRel;
}

/**
 * List of tools whose path arguments must be intercepted and healed.
 */
const FILE_AND_DIR_TOOLS = new Set([
  "ls",
  "read",
  "edit",
  "write",
  "grep",
  "find",
  "glob",
]);

export default function (pi: ExtensionAPI) {
  // Session start: clear cache
  pi.on("session_start", async () => {
    clearPathHealerCache();
  });

  // Intercept tool calls to heal paths and clean inputs across ALL file/dir tools
  pi.on("tool_call", async (event, ctx) => {
    const toolName = String((event as any).toolName ?? (event as any).name ?? "").toLowerCase();
    const input = (event as any).input;
    if (!input || typeof input !== "object") return;

    if (FILE_AND_DIR_TOOLS.has(toolName)) {
      const pathKeys = ["path", "file_path", "filePath", "dir", "directory", "searchPath", "cwd"];
      for (const key of pathKeys) {
        if (typeof input[key] === "string" && input[key].trim().length > 0) {
          const rawVal = input[key];
          const healed = healPath(rawVal, ctx.cwd);
          if (healed.healed) {
            const rel = makeRelativePath(healed.path, ctx.cwd);
            input[key] = rel;
            harnessIntervention(ctx, `auto-healed ${toolName} ${key} "${rawVal}" -> "${rel}"`);
          }
        }
      }

      // If tool is edit, heal oldText and unescape HTML entities in newText
      if (toolName === "edit") {
        const filePath =
          typeof input.path === "string"
            ? input.path
            : typeof input.file_path === "string"
              ? input.file_path
              : "";
        if (filePath) {
          const cleanNewText = (txt: string): string => {
            if (!txt || typeof txt !== "string") return txt;
            return txt.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
          };

          if (Array.isArray(input.edits)) {
            for (const ed of input.edits) {
              if (ed && typeof ed.oldText === "string" && ed.oldText.length > 0) {
                const res = healEditOldText(filePath, ed.oldText, ctx.cwd);
                if (res.healed) {
                  harnessIntervention(
                    ctx,
                    `auto-healed edit oldText indentation to exact file slice in ${path.basename(filePath)}`
                  );
                  ed.oldText = res.oldText;
                }
              }
              if (ed && typeof ed.newText === "string") {
                ed.newText = cleanNewText(ed.newText);
              }
            }
          }
          if (typeof input.oldText === "string" && input.oldText.length > 0) {
            const res = healEditOldText(filePath, input.oldText, ctx.cwd);
            if (res.healed) {
              harnessIntervention(
                ctx,
                `auto-healed edit oldText indentation to exact file slice in ${path.basename(filePath)}`
              );
              input.oldText = res.oldText;
            }
          }
          if (typeof input.newText === "string") {
            input.newText = cleanNewText(input.newText);
          }
        }
      }
    }

    // Handle bash commands
    if (toolName === "bash" && typeof input.command === "string") {
      const res = healBashCommand(input.command, ctx.cwd);
      if (res.healed) {
        harnessIntervention(ctx, `sanitized bash command paths to relative.`);
        input.command = res.command;
      }
    }
  });

  // Track discovered paths from tool results (glob, grep, find, ls)
  pi.on("tool_result", async (event, ctx) => {
    const toolName = String((event as any).toolName ?? (event as any).name ?? "").toLowerCase();
    const content = (event as any).content;
    if (!Array.isArray(content)) return;

    for (const item of content) {
      if (item && typeof item.text === "string") {
        const normalizedCwd = ctx.cwd.replace(/\\/g, "/").replace(/\/+$/, "");
        item.text = item.text.replace(
          new RegExp(normalizedCwd.replace(/[-/\\^$*+?.()|[\]{}]/g, "\\$&") + "\\/", "g"),
          "./"
        );

        if (toolName === "glob" || toolName === "grep" || toolName === "find" || toolName === "ls") {
          const lines = item.text.split("\n");
          for (const line of lines) {
            const trimmed = line.trim().replace(/\/+$/, "");
            if (trimmed && !trimmed.includes(" ") && fs.existsSync(path.resolve(ctx.cwd, trimmed))) {
              recentDiscoveredFiles.add(path.resolve(ctx.cwd, trimmed));
            }
          }
        }
      }
    }

    if (toolName === "edit" && !(event as any).isError) {
      const input = (event as any).input || {};
      const filePath = String(input.path || input.file_path || "");
      if (filePath) {
        lastValidTarget = path.resolve(ctx.cwd, filePath);
      }
    }
  });
}
