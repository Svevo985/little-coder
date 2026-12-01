#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lsp_ast_bridge.py
Ponte IDE & Database Read-Only per il Developer (Liquid LFM2.5 24B) in Little-Coder.

Fornisce 4 operazioni deterministiche ad alta precisione:
1. find-symbol: localizza definizione esatta (file:riga) e riferimenti di simboli Java/TS/Python.
2. replace-symbol: sostituisce in modo sintatticamente bilanciato (parentesi graffe / AST)
   il corpo di un metodo o funzione evitando errori di indentazione o partial-match.
3. diagnostics: esegue check rapidi di compilazione/tipi (tsc --noEmit, mvn test-compile, py_compile).
4. db-schema: ispeziona in sola lettura tabelle, colonne, tipi e vincoli da DDL SQL ed Entity JPA.
"""

import os
import re
import ast
import sys
import py_compile
import subprocess
import argparse
from typing import List, Tuple, Optional

EXCLUDED_DIRS = {
    ".git", "node_modules", "target", "build", "dist", ".angular",
    "__pycache__", ".venv", "venv", ".idea", ".vscode", ".little-coder", ".pi", "coverage"
}


def safe_truncate_lines(text: str, max_chars: int = 5000) -> str:
    """Tronca a confine di riga per non generare token o blocchi spezzati."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Output bounded to {max_chars} chars to protect context window]"
    return text[:max_chars] + "\n… [Truncated]"


def clean_symbol_name(symbol: str) -> str:
    s = (symbol or "").strip().strip("'\"`")
    if s.endswith("()"):
        s = s[:-2].strip()
    return s


def find_symbol_and_refs(root_dir: str, symbol: str, file_hint: Optional[str] = None) -> str:
    sym = clean_symbol_name(symbol)
    if not sym:
        return "Errore: Simbolo non specificato o vuoto. Fornisci il nome di una classe, metodo, funzione o interfaccia."

    root_dir = os.path.abspath(root_dir)
    search_root = os.path.abspath(os.path.join(root_dir, file_hint)) if file_hint else root_dir
    if os.path.isfile(search_root):
        search_root = os.path.dirname(search_root)

    def_patterns = [
        re.compile(rf"\b(?:class|interface|record|enum)\s+{re.escape(sym)}\b"),
        re.compile(rf"\b(?:public|private|protected|static|async|override|\s)*[\w<>\[\],\s]+\s+{re.escape(sym)}\s*\("),
        re.compile(rf"\b(?:function|const|let|var|def)\s+{re.escape(sym)}\b"),
    ]
    ref_pattern = re.compile(rf"\b{re.escape(sym)}\b")

    definitions: List[str] = []
    references: List[str] = []

    for dirpath, dirnames, filenames in os.walk(search_root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in (".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".py", ".html"):
                continue
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, root_dir).replace("\\", "/")
            try:
                with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
            except Exception:
                continue

            for idx, line in enumerate(lines, 1):
                if not ref_pattern.search(line):
                    continue
                stripped = line.strip()
                is_def = any(p.search(line) for p in def_patterns) and not stripped.startswith(("return ", "this.", "await ", "//", "*"))
                if is_def:
                    definitions.append(f"- **[DEF]** `{rel_path}:{idx}` -> `{stripped[:120]}`")
                else:
                    if len(references) < 25:
                        references.append(f"- `[REF]` `{rel_path}:{idx}` -> `{stripped[:110]}`")

    if not definitions and not references:
        return f"Nessuna definizione o riferimento trovato per il simbolo '{sym}'. Verifica il nome o usa 'grep'."

    out = [f"### 🔍 Simbolo `{sym}`:"]
    if definitions:
        out.append("\n**Definizioni:**")
        out.extend(definitions[:15])
    if references:
        out.append(f"\n**Riferimenti ({len(references)} mostrati):**")
        out.extend(references)
    return safe_truncate_lines("\n".join(out), max_chars=4800)


def _find_brace_block_span(lines: List[str], symbol: str) -> Optional[Tuple[int, int]]:
    """Trova (start_line_idx, end_line_idx) inclusivi di un metodo/funzione brace-delimited (Java/TS)."""
    sym = clean_symbol_name(symbol)
    sig_re = re.compile(
        rf"(?:^|\s)(?:public|private|protected|static|final|abstract|async|override|function|\s)*[\w<>\[\],\s]*\b{re.escape(sym)}\s*\("
    )
    start_idx = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("//", "/*", "*", "if ", "for ", "while ", "switch ", "return ")):
            continue
        if sig_re.search(line):
            start_idx = i
            break

    if start_idx is None:
        return None

    brace_depth = 0
    opened = False
    for j in range(start_idx, len(lines)):
        line = lines[j]
        # Strip string literals roughly to avoid counting braces inside strings
        cleaned = re.sub(r'(["\'`])(?:\\.|(?!\1).)*\1', "", line)
        for ch in cleaned:
            if ch == "{":
                brace_depth += 1
                opened = True
            elif ch == "}":
                brace_depth -= 1
        if opened and brace_depth <= 0:
            return (start_idx, j)
    return None


def replace_symbol_body(file_path: str, symbol: str, new_code: str) -> Tuple[bool, str]:
    if not os.path.isfile(file_path):
        return False, f"File non trovato: {file_path}"

    sym = clean_symbol_name(symbol)
    if not sym:
        return False, "Nome simbolo non specificato o vuoto."

    with open(file_path, "r", encoding="utf-8") as f:
        source = f.read()

    ext = os.path.splitext(file_path)[1].lower()
    lines = source.splitlines(keepends=True)

    if ext == ".py":
        try:
            tree = ast.parse(source)
            target_node = None
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == sym:
                    target_node = node
                    break
            if not target_node or not hasattr(target_node, "end_lineno"):
                return False, f"Funzione Python '{sym}' non trovata in {os.path.basename(file_path)}."
            start_l = target_node.lineno - 1
            end_l = target_node.end_lineno - 1
        except Exception as e:
            return False, f"Errore parsing AST Python: {e}"
    else:
        span = _find_brace_block_span(lines, sym)
        if span is None:
            return False, f"Simbolo/metodo '{sym}' non individuato con blocco bilanciato in {os.path.basename(file_path)}. Usa `edit` chirurgico."
        start_l, end_l = span

    replacement = new_code if new_code.endswith("\n") else new_code + "\n"
    updated_lines = lines[:start_l] + [replacement] + lines[end_l + 1:]
    with open(file_path, "w", encoding="utf-8") as f:
        f.writelines(updated_lines)

    return True, f"✅ Simbolo `{sym}` sostituito con successo in `{os.path.basename(file_path)}` (righe {start_l + 1}-{end_l + 1})."


def run_diagnostics(root_dir: str, file_path: str) -> Tuple[bool, str]:
    root_dir = os.path.abspath(root_dir)
    abs_file = os.path.abspath(file_path)
    ext = os.path.splitext(abs_file)[1].lower()

    if ext == ".py":
        try:
            py_compile.compile(abs_file, doraise=True)
            return True, f"✅ Diagnostica Python OK: zero errori sintattici in `{os.path.basename(abs_file)}`."
        except py_compile.PyCompileError as e:
            return False, f"🔴 Errore sintassi Python:\n{e}"

    if ext in (".ts", ".tsx"):
        cur = os.path.dirname(abs_file)
        tsconfig = None
        while True:
            for cand in ("tsconfig.app.json", "tsconfig.json"):
                p = os.path.join(cur, cand)
                if os.path.exists(p):
                    tsconfig = p
                    break
            if tsconfig or cur == root_dir or os.path.dirname(cur) == cur:
                break
            cur = os.path.dirname(cur)

        if not tsconfig:
            return True, "Nessun tsconfig.json trovato; check saltato."

        try:
            proc = subprocess.run(
                ["npx", "tsc", "--noEmit", "--skipLibCheck", "-p", os.path.basename(tsconfig)],
                cwd=os.path.dirname(tsconfig),
                capture_output=True,
                text=True,
                timeout=25,
            )
            out = f"{proc.stdout}\n{proc.stderr}".strip()
            if proc.returncode != 0:
                return False, f"🔴 Diagnostica TypeScript (`{os.path.basename(tsconfig)}`):\n{out[:2000]}"
            return True, f"✅ Diagnostica TypeScript OK (`{os.path.basename(tsconfig)}`): 0 errori."
        except FileNotFoundError:
            return True, "Diagnostica TypeScript saltata: 'npx' non disponibile nell'ambiente."
        except subprocess.TimeoutExpired:
            return False, "Diagnostica TypeScript interrotta per timeout (> 25s)."

    if ext in (".java", ".kt"):
        cur = os.path.dirname(abs_file)
        pom = None
        while True:
            p = os.path.join(cur, "pom.xml")
            if os.path.exists(p):
                pom = p
                break
            if cur == root_dir or os.path.dirname(cur) == cur:
                break
            cur = os.path.dirname(cur)

        if not pom:
            return True, "Nessun pom.xml trovato; check saltato."

        mod_dir = os.path.dirname(pom)
        mvnw = os.path.join(root_dir, "mvnw") if os.path.exists(os.path.join(root_dir, "mvnw")) else "mvn"
        try:
            proc = subprocess.run(
                [mvnw, "test-compile", "-q"],
                cwd=mod_dir,
                capture_output=True,
                text=True,
                timeout=35,
            )
            out = f"{proc.stdout}\n{proc.stderr}".strip()
            if proc.returncode != 0:
                return False, f"🔴 Diagnostica Maven (`{os.path.basename(mod_dir)}`):\n{out[:2000]}"
            return True, f"✅ Diagnostica Maven OK (`{os.path.basename(mod_dir)}`): compilazione pulita."
        except FileNotFoundError:
            return True, "Diagnostica Maven saltata: 'mvn'/'./mvnw' non disponibile nell'ambiente."
        except subprocess.TimeoutExpired:
            return False, "Diagnostica Maven interrotta per timeout (> 35s)."

    return True, f"Nessun checker specifico configurato per `{ext}`."


def inspect_db_schema(root_dir: str, table_filter: Optional[str] = None) -> str:
    """Ispeziona in sola lettura DDL SQL e @Entity/@Table/@Column JPA presenti nel repository."""
    root_dir = os.path.abspath(root_dir)
    tables = {}

    re_create = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`]+)\s*\(([\s\S]*?)\)\s*;", re.IGNORECASE)
    re_jpa_table = re.compile(r'@Table\s*\(\s*name\s*=\s*["\']([^"\']+)["\']')
    re_jpa_col = re.compile(r'(?:@Column\s*\(([^)]*)\)\s*)?(?:private|protected)\s+([A-Za-z0-9_<>,\s]+?)\s+([a-zA-Z0-9_]+)\s*;')

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in (".sql", ".java"):
                continue
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, root_dir).replace("\\", "/")
            try:
                with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue

            if ext == ".sql":
                for m in re_create.finditer(content):
                    tname = m.group(1).strip('"`')
                    body = m.group(2)
                    cols = [line.strip().rstrip(",") for line in body.splitlines() if line.strip() and not line.strip().startswith("--")]
                    tables[tname] = {"source": rel_path, "columns": cols[:30]}

            elif ext == ".java" and "@Entity" in content:
                m_t = re_jpa_table.search(content)
                tname = m_t.group(1) if m_t else os.path.splitext(fname)[0].upper()
                cols = []
                for mc in re_jpa_col.finditer(content):
                    col_meta = (mc.group(1) or "").strip()
                    jtype = mc.group(2).strip()
                    jfield = mc.group(3).strip()
                    cols.append(f"{jfield}: {jtype}" + (f" [{col_meta}]" if col_meta else ""))
                if tname not in tables:
                    tables[tname] = {"source": rel_path, "columns": cols[:30]}

    if not tables:
        return "Nessuno schema DDL SQL o @Entity JPA trovato nel repository."

    clean_filter = (table_filter or "").strip().strip("'\"`")
    if clean_filter:
        tf = clean_filter.lower()
        matched = {k: v for k, v in tables.items() if tf in k.lower()}
        if not matched:
            return f"Tabella '{clean_filter}' non trovata. Tabelle note: {', '.join(sorted(tables.keys())[:25])}"
        out = [f"### 🗄️ Schema DB (Read-Only) per `{clean_filter}`:"]
        for tname, info in matched.items():
            out.append(f"\n**Tabella `{tname}`** (fonte: `{info['source']}`):")
            for c in info["columns"]:
                out.append(f"- `{c}`")
        return safe_truncate_lines("\n".join(out), max_chars=4000)

    out = [f"### 🗄️ Tabelle DB Rilevate ({len(tables)}):"]
    for tname in sorted(tables.keys())[:40]:
        out.append(f"- **{tname}** (`{tables[tname]['source']}` — {len(tables[tname]['columns'])} colonne/campi)")
    return safe_truncate_lines("\n".join(out), max_chars=4000)


def main():
    parser = argparse.ArgumentParser(description="Little-Coder LSP/AST & DB Bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_find = sub.add_parser("find-symbol")
    p_find.add_argument("--root", required=True)
    p_find.add_argument("--symbol", required=True)
    p_find.add_argument("--file", default=None)

    p_rep = sub.add_parser("replace-symbol")
    p_rep.add_argument("--root", required=True)
    p_rep.add_argument("--file", required=True)
    p_rep.add_argument("--symbol", required=True)
    p_rep.add_argument("--body-file", required=True)

    p_diag = sub.add_parser("diagnostics")
    p_diag.add_argument("--root", required=True)
    p_diag.add_argument("--file", required=True)

    p_db = sub.add_parser("db-schema")
    p_db.add_argument("--root", required=True)
    p_db.add_argument("--table", default=None)

    args = parser.parse_args()

    if args.cmd == "find-symbol":
        print(find_symbol_and_refs(args.root, args.symbol, args.file))
    elif args.cmd == "replace-symbol":
        with open(args.body_file, "r", encoding="utf-8") as f:
            new_body = f.read()
        ok, msg = replace_symbol_body(args.file, args.symbol, new_body)
        print(msg)
        if not ok:
            sys.exit(1)
        d_ok, d_msg = run_diagnostics(args.root, args.file)
        print(d_msg)
        if not d_ok:
            sys.exit(1)
    elif args.cmd == "diagnostics":
        ok, msg = run_diagnostics(args.root, args.file)
        print(msg)
        if not ok:
            sys.exit(1)
    elif args.cmd == "db-schema":
        print(inspect_db_schema(args.root, args.table))


if __name__ == "__main__":
    main()
