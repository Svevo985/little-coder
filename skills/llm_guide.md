# Little-Coder LLM Guide (Architecture, Conventions & Constraints)
> Capped Memory Budget: Max 120 lines. Maintained & compacted by Autodidatta.

## 1. Architectural Map & Contracts
- **FSM Orchestration**: Models operate across isolated roles: ROUTER -> PLANNER -> DEVELOPER -> CRITIC -> AUTODIDATTA.
- **Symbol Honesty Contract**: DEVELOPER must strictly adhere to the `LOCKED_SYMBOLS` defined by PLANNER. No invented APIs.
- **Memory & Compaction**: Persistent context and historical summarization are managed with compact representation.

## 2. Mandatory Coding Conventions
- **Defensive Boundaries**: Validate all inputs at module boundaries. Fail fast with explicit project exceptions.
- **No Incomplete Code**: Never output `// TODO`, placeholder ellipses (`// ... rest of code`), or empty catch blocks.
- **Deterministic Typing**: Maintain strict TypeScript / Java / Python type annotations. Never use untyped `any` or raw `Object` where DTOs exist.

## 3. Strict Path Handling Mandate (Anti-Drift & Anti-ENOENT)
- **Always Relative Paths**: The current working directory is the project root. ALWAYS use relative paths (e.g. `src/main/...`, `./package.json`). NEVER use absolute paths (e.g. `/home/...`, `/root/...`).
- **Never Guess Paths or Filenames**: ALWAYS run `glob` or `find` to discover exact file and directory paths before calling `read`, `edit`, `write`, or `ls`. Never guess filenames or extensions from memory.
- **Zero Spaces in Package / Directory Paths**: Package paths and module directories NEVER contain spaces (e.g. `org/example/service`, NEVER `org/Example Service/`). Keep package paths strictly dot/slash-separated lowercase without spaces.
- **Recovery on ENOENT**: If a tool returns "No such file or directory", NEVER guess another path. Immediately execute `glob` with a pattern (e.g. `**/*Target*.java`) to locate the actual file on disk.

## 4. Qwen 3.8 27B Reasoning Format & Thinking Rules
- **Reasoning Blocks**: The model deliberates inside `<think>...</think>`.
- **Close Thinking Before Output**: You MUST close the thinking tag (`</think>`) before generating tool calls or final output. NEVER place tool calls or structured artifacts inside `<think>...</think>`.
- **Focused Deliberation**: Keep internal reasoning concise, focused on root-cause analysis and exact edit boundaries. Do not repeat long code blocks or monologue in thinking to avoid exceeding the thinking budget.
- **Atomic Tool Calls**: Once `</think>` is closed, issue valid, well-formed tool calls with relative paths and minimal exact edits.

## 5. Anti-Loop & Tool Failure Protocol
- **No Identical Retries**: Never repeat an identical failed tool call with the same arguments (triggers immediate loop sentry abort).
- **Edit Failure Recovery**: If `edit` fails with "Could not find the exact text", use `read` with offset/limit to inspect the current file lines and whitespace, then retry with the exact 2-4 lines verbatim.
- **Stopping Condition**: When tests pass and CRITIC issues `### VERDICT: GREEN_LIGHT`, the task ends immediately without additional deliberation.
## 6. Protocollo Shell, `ls` & Avvio Server (Anti-KO & Anti-Loop)
- **Zero `ls` su path incerti in `bash`**: `ls <file_mancante>` esce con `exit code 2` (anche con `2>/dev/null`) e attiva le sonde di errore. Usa `glob` per cercare file, oppure `test -e <file> && ls -la <file> || true`.
- **Mai rinominare `.js` ↔ `.cjs` a tentoni**: leggi sempre `package.json` (`"type"`) prima di modificare estensioni o sintassi `import`/`require`.
- **Avvio Server & Probe HTTP**: per server dev (`vite`, `node`) usa `ShellStart`. In `bash`, non fare `nohup ... & sleep 4; python3 -c` (race condition + `KeyError` su JSON); usa `curl -s` e polling sulla porta.
- **Edit singolo su file critici**: preferisci 1 blocco per chiamata `edit` (evita `edits[1]` multipli che falliscono per mismatch) e rileggi con `read` al primo errore.
