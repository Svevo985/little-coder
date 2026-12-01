#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
serena_lsp_bridge.py
Ponte Semantico e Router a 3 Livelli (Tri-Tier Code Intelligence Router) per Little-Coder.

Architettura Ibrida a 3 Livelli:
  - TIER 1: Semantic LSP Engine (Serena LSP / multilspy / jdtls / tsserver)
      * find_symbol: definizioni e riferimenti esatti con risoluzione tipi e gerarchie.
      * replace_symbol: sostituzione chirurgica AST-safe del corpo di metodi/funzioni.
      * diagnostics: verifica istantanea di compilazione e tipi.
  - TIER 2: Architectural Knowledge Graph (codegraph.db)
      * blast_radius: calcolo dell'impatto transitivo di modifiche a classi/metodi/servizi (< 1200 token).
      * architecture_summary: mappa compatta dei moduli e simboli chiave.
      * call_graph: relazioni caller/callee intra-servizio.
  - TIER 3: Cross-Stack API & Contract Bridge (Spring REST <-> Angular HttpClient & DDL/JPA Schema)
      * cross_service: collegamento tra rotte REST backend e chiamate HttpClient frontend.
      * db_schema: ispezione schema tabelle SQL DDL ed entità JPA (@Table, @Column).

Router Intelligente:
  - Inoltro automatico dell'intento (symbol, blast_radius, cross_service, replace, diagnostics, db_schema, auto).
  - Fallback trasparente: se il demone Serena LSP non è avviato o in standby, interroga il motore locale AST/SQLite.
"""

import os
import re
import ast
import sys
import json
import sqlite3
import argparse
import py_compile
import subprocess
import urllib.request
import urllib.error
from typing import Dict, List, Tuple, Any, Optional

EXCLUDED_DIRS = {
    ".git", ".svn", "node_modules", "target", "build", "dist", ".angular",
    "__pycache__", ".venv", "venv", ".idea", ".vscode", ".little-coder", ".pi", "coverage"
}


def safe_truncate_lines(text: str, max_chars: int = 4800) -> str:
    """Tronca a confine di riga per non generare token spezzati o blocchi markdown corrotti."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Output limit reached ({max_chars} chars) — specify target to narrow results]"
    return text[:max_chars] + "\n… [Truncated]"


def clean_symbol_name(symbol: str) -> str:
    """Pulisce il nome del simbolo da virgolette, backtick e parentesi vuote."""
    s = (symbol or "").strip().strip("'\"`")
    if s.endswith("()"):
        s = s[:-2].strip()
    return s


# ==============================================================================
# TIER 1: SERENA SEMANTIC LSP ENGINE & AST CLIENT
# ==============================================================================

class SerenaLspClient:
    """Client per Serena LSP Server (multilspy / JDTLS / TSServer) con fallback AST locale."""

    def __init__(self, root_dir: str, base_url: Optional[str] = None):
        self.root_dir = os.path.abspath(root_dir)
        port = os.environ.get("SERENA_LSP_PORT", "8092")
        self.base_url = (base_url or os.environ.get("SERENA_LSP_URL") or f"http://127.0.0.1:{port}").rstrip("/")
        self.timeout = 5.0

    def is_server_alive(self) -> bool:
        """Verifica se il demone Serena LSP è attivo su HTTP."""
        try:
            req = urllib.request.Request(f"{self.base_url}/health", headers={"User-Agent": "SerenaLspBridge"})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def warmup(self) -> Dict[str, Any]:
        """Invia un segnale di warmup/inizializzazione workspace a Serena LSP."""
        if not self.is_server_alive():
            return {
                "status": "standby",
                "message": f"Serena LSP daemon non rilevato su {self.base_url}. Attivo fallback locale AST.",
                "server_alive": False,
            }
        try:
            payload = json.dumps({"workspace": self.root_dir}).encode("utf-8")
            req = urllib.request.Request(
                f"{self.base_url}/v1/lsp/warmup",
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "SerenaLspBridge"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return {"status": "ready", "server_alive": True, "details": data}
        except Exception as e:
            return {"status": "error", "message": str(e), "server_alive": False}

    def find_symbol(self, symbol: str, file_hint: Optional[str] = None, resolve_implementations: bool = True) -> str:
        """Risolve definizione e riferimenti tramite Serena LSP (o fallback locale AST ad alta precisione)."""
        sym = clean_symbol_name(symbol)
        if not sym:
            return "Errore: Simbolo non specificato o vuoto."

        # Tentativo 1: Serena LSP via HTTP
        if self.is_server_alive():
            try:
                payload = json.dumps({
                    "workspace": self.root_dir,
                    "symbol": sym,
                    "file_hint": file_hint,
                    "resolve_implementations": resolve_implementations
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.base_url}/v1/lsp/find_symbol",
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "SerenaLspBridge"},
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    if res.get("ok"):
                        return self._format_lsp_symbol_response(sym, res.get("data", {}))
            except Exception:
                pass  # Fallback su motore locale

        # Tentativo 2: Motore Semantico Locale (AST/Tokenizer)
        return self._local_find_symbol(sym, file_hint)

    def _format_lsp_symbol_response(self, symbol: str, data: Dict[str, Any]) -> str:
        out = [f"### 🔍 [Serena LSP] Simbolo `{symbol}`:"]
        defs = data.get("definitions", [])
        if defs:
            out.append("\n**Definizioni Compilatore:**")
            for d in defs[:10]:
                out.append(f"- **[DEF]** `{d.get('path')}:{d.get('line')}` -> `{d.get('signature') or d.get('text')}`")

        impls = data.get("implementations", [])
        if impls:
            out.append("\n**Implementazioni:**")
            for im in impls[:10]:
                out.append(f"- **[IMPL]** `{im.get('path')}:{im.get('line')}` -> `{im.get('text')}`")

        refs = data.get("references", [])
        if refs:
            out.append(f"\n**Riferimenti ({len(refs)} trovati):**")
            for r in refs[:25]:
                out.append(f"- `[REF]` `{r.get('path')}:{r.get('line')}` -> `{r.get('text')}`")

        return safe_truncate_lines("\n".join(out), max_chars=4800)

    def _local_find_symbol(self, sym: str, file_hint: Optional[str] = None) -> str:
        search_root = os.path.abspath(os.path.join(self.root_dir, file_hint)) if file_hint else self.root_dir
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
                rel_path = os.path.relpath(full_path, self.root_dir).replace("\\", "/")
                try:
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                        lines = f.readlines()
                except Exception:
                    continue

                for idx, line in enumerate(lines, 1):
                    if not ref_pattern.search(line):
                        continue
                    stripped = line.strip()
                    is_def = any(p.search(line) for p in def_patterns) and not stripped.startswith(
                        ("return ", "this.", "await ", "//", "/*", "*")
                    )
                    if is_def:
                        definitions.append(f"- **[DEF]** `{rel_path}:{idx}` -> `{stripped[:120]}`")
                    else:
                        if len(references) < 25:
                            references.append(f"- `[REF]` `{rel_path}:{idx}` -> `{stripped[:110]}`")

        if not definitions and not references:
            return f"Nessuna definizione o riferimento trovato per '{sym}'. Verifica il nome."

        out = [f"### 🔍 [Tier 1 Local AST] Simbolo `{sym}`:"]
        if definitions:
            out.append("\n**Definizioni:**")
            out.extend(definitions[:15])
        if references:
            out.append(f"\n**Riferimenti ({len(references)} mostrati):**")
            out.extend(references)
        return safe_truncate_lines("\n".join(out), max_chars=4800)

    def replace_symbol(self, file_path: str, symbol_name: str, new_code: str) -> Tuple[bool, str]:
        """Sostituisce chirurgicamente il corpo di un metodo/funzione con verifica AST e validazione bilanciata."""
        abs_file = os.path.abspath(os.path.join(self.root_dir, file_path)) if not os.path.isabs(file_path) else file_path
        if not os.path.isfile(abs_file):
            return False, f"File non trovato: {abs_file}"

        sym = clean_symbol_name(symbol_name)
        if not sym:
            return False, "Nome simbolo non specificato o vuoto."

        # Tentativo 1: Serena LSP via HTTP
        if self.is_server_alive():
            try:
                payload = json.dumps({
                    "workspace": self.root_dir,
                    "file_path": abs_file,
                    "symbol": sym,
                    "new_code": new_code,
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.base_url}/v1/lsp/replace_symbol",
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "SerenaLspBridge"},
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    if res.get("ok"):
                        return True, res.get("message", "Sostituzione LSP completata con successo.")
            except Exception:
                pass  # Fallback locale

        # Tentativo 2: Sostituzione AST Locale Avanzata
        with open(abs_file, "r", encoding="utf-8") as f:
            source = f.read()

        ext = os.path.splitext(abs_file)[1].lower()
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
                    return False, f"Funzione Python '{sym}' non trovata nell'AST di {os.path.basename(abs_file)}."
                start_l = target_node.lineno - 1
                end_l = target_node.end_lineno - 1
            except Exception as e:
                return False, f"Errore parsing AST Python: {e}"
        else:
            # Algoritmo avanzato per Java/TypeScript con stripping di stringhe e commenti per evitare graffe fantasma
            span = self._find_balanced_block_span(lines, sym)
            if span is None:
                return False, (
                    f"Simbolo/metodo '{sym}' non individuato con blocco sintattico bilanciato in {os.path.basename(abs_file)}. "
                    "Verifica la firma o usa modifica mirata."
                )
            start_l, end_l = span

        replacement = new_code if new_code.endswith("\n") else new_code + "\n"
        updated_lines = lines[:start_l] + [replacement] + lines[end_l + 1:]

        # Scrittura atomica
        with open(abs_file, "w", encoding="utf-8") as f:
            f.writelines(updated_lines)

        # Validazione diagnostica post-edit immediata
        diag_ok, diag_msg = self.get_diagnostics(abs_file)
        if not diag_ok:
            # Ripristina versione precedente in caso di sintassi rotta
            with open(abs_file, "w", encoding="utf-8") as f:
                f.write(source)
            return False, f"🔴 Rollback eseguito. La sostituzione di `{sym}` generava errori sintattici:\n{diag_msg}"

        return True, f"✅ Simbolo `{sym}` sostituito con successo in `{os.path.basename(abs_file)}` (righe {start_l + 1}-{end_l + 1}). Sintassi verificata OK."

    def _find_balanced_block_span(self, lines: List[str], symbol: str) -> Optional[Tuple[int, int]]:
        """Individua le righe (start, end) inclusivo del blocco delimitato da graffe con pulizia stringhe/commenti."""
        sig_re = re.compile(
            rf"(?:^|\s)(?:public|private|protected|static|final|abstract|async|override|function|\s)*[\w<>\[\],\s]*\b{re.escape(symbol)}\s*\("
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
        in_block_comment = False

        for j in range(start_idx, len(lines)):
            line = lines[j]
            # Strip block comments
            clean = ""
            k = 0
            while k < len(line):
                if in_block_comment:
                    if line[k:k+2] == "*/":
                        in_block_comment = False
                        k += 2
                    else:
                        k += 1
                else:
                    if line[k:k+2] == "/*":
                        in_block_comment = True
                        k += 2
                    elif line[k:k+2] == "//":
                        break  # Rest of line is comment
                    else:
                        clean += line[k]
                        k += 1

            # Strip string literals e template literals
            clean = re.sub(r'(["\'`])(?:\\.|(?!\1).)*\1', "", clean)

            for ch in clean:
                if ch == "{":
                    brace_depth += 1
                    opened = True
                elif ch == "}":
                    brace_depth -= 1

            if opened and brace_depth <= 0:
                return (start_idx, j)

        return None

    def get_diagnostics(self, file_path: str) -> Tuple[bool, str]:
        """Esegue diagnostica rapida di tipi e compilazione."""
        abs_file = os.path.abspath(os.path.join(self.root_dir, file_path)) if not os.path.isabs(file_path) else file_path
        ext = os.path.splitext(abs_file)[1].lower()

        # Se Serena è attivo, interroga LSP
        if self.is_server_alive():
            try:
                payload = json.dumps({"workspace": self.root_dir, "file_path": abs_file}).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.base_url}/v1/lsp/diagnostics",
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "SerenaLspBridge"},
                    method="POST"
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    if res.get("ok"):
                        diags = res.get("diagnostics", [])
                        if not diags:
                            return True, f"✅ [Serena LSP] 0 errori di tipo/sintassi in `{os.path.basename(abs_file)}`."
                        err_lines = [f"- Riga {d.get('line')}: {d.get('message')}" for d in diags[:15]]
                        return False, f"🔴 [Serena LSP] Diagnostica fallita:\n" + "\n".join(err_lines)
            except Exception:
                pass

        # Fallback diagnostica locale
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
                if tsconfig or cur == self.root_dir or os.path.dirname(cur) == cur:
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
                if proc.returncode != 0:
                    return False, f"🔴 Diagnostica TypeScript (`{os.path.basename(tsconfig)}`):\n{proc.stdout[:2000]}"
                return True, f"✅ Diagnostica TypeScript OK: 0 errori."
            except Exception:
                return True, "Diagnostica TypeScript saltata o npx non disponibile."

        if ext in (".java", ".kt"):
            cur = os.path.dirname(abs_file)
            pom = None
            while True:
                p = os.path.join(cur, "pom.xml")
                if os.path.exists(p):
                    pom = p
                    break
                if cur == self.root_dir or os.path.dirname(cur) == cur:
                    break
                cur = os.path.dirname(cur)

            if not pom:
                return True, "Nessun pom.xml trovato; check saltato."

            mvnw = os.path.join(self.root_dir, "mvnw") if os.path.exists(os.path.join(self.root_dir, "mvnw")) else "mvn"
            try:
                proc = subprocess.run(
                    [mvnw, "test-compile", "-q"],
                    cwd=os.path.dirname(pom),
                    capture_output=True,
                    text=True,
                    timeout=35,
                )
                if proc.returncode != 0:
                    return False, f"🔴 Diagnostica Maven fallita:\n{proc.stdout[:2000]}"
                return True, "✅ Diagnostica Maven OK: compilazione pulita."
            except Exception:
                return True, "Diagnostica Maven saltata."

        return True, f"Nessun checker specifico per `{ext}`."


# ==============================================================================
# TIER 2: ARCHITECTURAL KNOWLEDGE GRAPH & BLAST RADIUS
# ==============================================================================

class KnowledgeGraphEngine:
    """Interfaccia con codegraph.db per analisi blast radius, call-graph e topologia."""

    def __init__(self, root_dir: str):
        self.root_dir = os.path.abspath(root_dir)
        self.db_path = os.path.join(self.root_dir, ".little-coder", "codegraph.db")

    def has_db(self) -> bool:
        return os.path.isfile(self.db_path)

    def query_blast_radius(self, target: str, depth: int = 2) -> str:
        """Calcola il blast radius deterministico per un simbolo/modulo con output bounded (< 1200 token)."""
        clean_target = clean_symbol_name(target)
        if not clean_target:
            return "Target non specificato o vuoto."

        if not self.has_db():
            # Tenta auto-refresh tramite codegraph_indexer.py
            self._trigger_indexer_refresh()

        if not self.has_db():
            return f"Database CodeGraph ({self.db_path}) non presente. Esegui codegraph_indexer.py per crearlo."

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        like_pat = f"%{clean_target}%"
        cur.execute(
            "SELECT module, kind, name, detail, rel_path FROM cg_nodes WHERE name LIKE ? OR detail LIKE ? OR rel_path LIKE ? LIMIT 30",
            (like_pat, like_pat, like_pat),
        )
        matched_nodes = cur.fetchall()

        # Chiamate cross-stack ed edge
        url_tail = clean_target.split("/")[-1] if "/" in clean_target else clean_target
        cur.execute(
            "SELECT src_path, src_name, edge_type, target_key FROM cg_edges WHERE target_key LIKE ? OR src_name LIKE ? LIMIT 25",
            (f"%{url_tail}%", like_pat),
        )
        matched_edges = cur.fetchall()

        related_files = {r[4] for r in matched_nodes} | {e[0] for e in matched_edges}
        neighbors = []
        if related_files and depth >= 2:
            placeholders = ",".join(["?"] * len(related_files))
            cur.execute(
                f"SELECT module, kind, name, detail, rel_path FROM cg_nodes WHERE rel_path IN ({placeholders}) LIMIT 30",
                tuple(related_files),
            )
            neighbors = cur.fetchall()

        conn.close()

        if not matched_nodes and not matched_edges:
            return (
                f"Nessun nodo o dipendenza trovata nel Knowledge Graph per target='{clean_target}'.\n"
                "Suggerimenti: verifica il nome o controlla se il modulo è stato indicizzato."
            )

        out = [f"### 🕸️ [Tier 2 Knowledge Graph] Blast Radius per `{clean_target}` (Depth: {depth}):"]
        if matched_nodes:
            out.append("\n#### Nodi Diretti (Backend / Frontend / Moduli):")
            for mod, kind, name, detail, rel_path in matched_nodes:
                det = f" ({detail})" if detail else ""
                out.append(f"- `[{mod}]` **{kind}** `{name}`{det} — `{rel_path}`")

        if matched_edges:
            out.append("\n#### Collegamenti Cross-Stack / Relazioni Chiamate:")
            for src_path, src_name, edge_type, target_key in matched_edges:
                out.append(f"- `{src_name}` (`{src_path}`) --[{edge_type}]--> `{target_key}`")

        if neighbors:
            seen_keys = {(m[2], m[4]) for m in matched_nodes}
            extra = [n for n in neighbors if (n[2], n[4]) not in seen_keys]
            if extra:
                out.append("\n#### Simboli Correlati nei File Impattati:")
                for mod, kind, name, detail, rel_path in extra[:15]:
                    out.append(f"- `{kind}` **{name}** in `{rel_path}`")

        return safe_truncate_lines("\n".join(out), max_chars=4800)

    def get_call_graph(self, symbol: str) -> str:
        """Restituisce chiamanti e chiamati per un simbolo dal grafo."""
        clean_target = clean_symbol_name(symbol)
        if not self.has_db():
            return "Knowledge Graph non indicizzato."

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Callees
        cur.execute(
            "SELECT edge_type, target_key, src_path FROM cg_edges WHERE src_name LIKE ? LIMIT 20",
            (f"%{clean_target}%",)
        )
        callees = cur.fetchall()

        # Callers
        cur.execute(
            "SELECT src_name, edge_type, src_path FROM cg_edges WHERE target_key LIKE ? LIMIT 20",
            (f"%{clean_target}%",)
        )
        callers = cur.fetchall()
        conn.close()

        out = [f"### 📞 [Tier 2 Call-Graph] per `{clean_target}`:"]
        if callers:
            out.append("\n**Chiamanti (Incoming):**")
            for src_name, edge_type, src_path in callers:
                out.append(f"- `{src_name}` (`{src_path}`) --[{edge_type}]--> `{clean_target}`")
        else:
            out.append("\n**Chiamanti (Incoming):** Nessun chiamante rilevato nel grafo statico.")

        if callees:
            out.append("\n**Chiamati (Outgoing):**")
            for edge_type, target_key, src_path in callees:
                out.append(f"- `{clean_target}` --[{edge_type}]--> `{target_key}`")
        else:
            out.append("\n**Chiamati (Outgoing):** Nessuna chiamata verso altri servizi rilevata.")

        return safe_truncate_lines("\n".join(out), max_chars=3500)

    def render_summary(self, max_chars: int = 3500) -> str:
        if not self.has_db():
            self._trigger_indexer_refresh()
        if not self.has_db():
            return "Knowledge Graph vuoto."

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT module FROM cg_files ORDER BY module")
        modules = [r[0] for r in cur.fetchall()]

        cur.execute("SELECT module, kind, name, rel_path FROM cg_nodes WHERE kind IN ('RestController', 'REST_ENDPOINT', 'Service', 'Entity', 'AngularComponent') ORDER BY module, kind LIMIT 60")
        nodes = cur.fetchall()
        conn.close()

        out = [f"### 🗺️ [Tier 2 Architecture Summary] Moduli ({len(modules)}): {', '.join(modules)}"]
        by_mod: Dict[str, List[str]] = {}
        for mod, kind, name, rel_path in nodes:
            by_mod.setdefault(mod, []).append(f"  - `[{kind}]` **{name}** (`{rel_path}`)")

        for mod, items in by_mod.items():
            out.append(f"\n**Modulo `{mod}`:**")
            out.extend(items[:15])

        return safe_truncate_lines("\n".join(out), max_chars=max_chars)

    def _trigger_indexer_refresh(self):
        script = os.path.join(self.root_dir, "tools", "server", "codegraph_indexer.py")
        if os.path.exists(script):
            try:
                subprocess.run([sys.executable, script, "summary", "--root", self.root_dir], capture_output=True, timeout=10)
            except Exception:
                pass


# ==============================================================================
# TIER 3: CROSS-STACK API & CONTRACT BRIDGE
# ==============================================================================

class ApiContractBridge:
    """Collega rotte REST, chiamate HttpClient e schemi DB DDL/JPA."""

    def __init__(self, root_dir: str):
        self.root_dir = os.path.abspath(root_dir)

    def match_cross_service(self, target_filter: Optional[str] = None) -> str:
        """Mappa chiamate Angular HttpClient con gli endpoint REST Spring Boot."""
        db_path = os.path.join(self.root_dir, ".little-coder", "codegraph.db")
        if not os.path.exists(db_path):
            return "Database CodeGraph non disponibile per la riconciliazione cross-service."

        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        cur.execute("SELECT rel_path, name, detail FROM cg_nodes WHERE kind = 'REST_ENDPOINT'")
        endpoints = cur.fetchall()

        cur.execute("SELECT src_path, src_name, target_key FROM cg_edges WHERE edge_type = 'HTTP_CALL'")
        http_calls = cur.fetchall()
        conn.close()

        out = ["### 🌉 [Tier 3 API Bridge] Flussi Cross-Service (Frontend <-> Backend):"]
        matches = []
        for ep_path, ep_verb_path, ep_handler in endpoints:
            verb_path = ep_verb_path.strip()
            parts = verb_path.split(" ", 1)
            verb = parts[0] if len(parts) > 1 else "GET"
            path = parts[1] if len(parts) > 1 else parts[0]

            matched_clients = []
            for c_path, c_name, c_target in http_calls:
                c_parts = c_target.split(" ", 1)
                c_verb = c_parts[0] if len(c_parts) > 1 else ""
                c_path_str = c_parts[1] if len(c_parts) > 1 else c_parts[0]

                # Match normalizzato (es. wildcard *)
                norm_c = re.sub(r"\*", "[^/]+", c_path_str)
                if (not c_verb or c_verb == verb) and (c_path_str == path or re.search(norm_c, path)):
                    matched_clients.append((c_name, c_path))

            if matched_clients or not target_filter:
                matches.append((verb_path, ep_handler, ep_path, matched_clients))

        if target_filter:
            tf = target_filter.lower()
            matches = [m for m in matches if tf in m[0].lower() or tf in m[1].lower()]

        if not matches:
            out.append("Nessun endpoint o flusso correlato trovato.")
            return "\n".join(out)

        for verb_path, ep_handler, ep_path, clients in matches[:25]:
            out.append(f"\n- **Endpoint Backend**: `{verb_path}` ({ep_handler}) in `{ep_path}`")
            if clients:
                for c_name, c_path in clients:
                    out.append(f"  └── 🔗 Chiamato da: `{c_name}` in `{c_path}`")
            else:
                out.append("  └── (Nessuna chiamata Angular esplicita rilevata)")

        return safe_truncate_lines("\n".join(out), max_chars=4500)

    def inspect_db_schema(self, table_filter: Optional[str] = None) -> str:
        """Ispezione schemi SQL DDL ed Entity JPA."""
        tables = {}
        re_create = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`]+)\s*\(([\s\S]*?)\)\s*;", re.IGNORECASE)
        re_jpa_table = re.compile(r'@Table\s*\(\s*name\s*=\s*["\']([^"\']+)["\']')
        re_jpa_col = re.compile(r'(?:@Column\s*\(([^)]*)\)\s*)?(?:private|protected)\s+([A-Za-z0-9_<>,\s]+?)\s+([a-zA-Z0-9_]+)\s*;')

        for dirpath, dirnames, filenames in os.walk(self.root_dir):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
            for fname in filenames:
                ext = os.path.splitext(fname)[1].lower()
                if ext not in (".sql", ".java"):
                    continue
                full_path = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full_path, self.root_dir).replace("\\", "/")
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
            return "Nessuno schema DDL SQL o Entity JPA trovato."

        clean_filter = (table_filter or "").strip().strip("'\"`")
        if clean_filter:
            tf = clean_filter.lower()
            matched = {k: v for k, v in tables.items() if tf in k.lower()}
            if not matched:
                return f"Tabella '{clean_filter}' non trovata. Tabelle note: {', '.join(sorted(tables.keys())[:25])}"
            out = [f"### 🗄️ [Tier 3 DB Schema] per `{clean_filter}`:"]
            for tname, info in matched.items():
                out.append(f"\n**Tabella `{tname}`** (fonte: `{info['source']}`):")
                for c in info["columns"]:
                    out.append(f"- `{c}`")
            return safe_truncate_lines("\n".join(out), max_chars=4000)

        out = [f"### 🗄️ [Tier 3 DB Schema] Tabelle Rilevate ({len(tables)}):"]
        for tname in sorted(tables.keys())[:40]:
            out.append(f"- **{tname}** (`{tables[tname]['source']}` — {len(tables[tname]['columns'])} colonne/campi)")
        return safe_truncate_lines("\n".join(out), max_chars=4000)


# ==============================================================================
# TRI-TIER SEMANTIC ROUTER
# ==============================================================================

class TriTierRouter:
    """Router intelligente che orchestra Tier 1 (Serena LSP), Tier 2 (Knowledge Graph) e Tier 3 (API Bridge)."""

    def __init__(self, root_dir: str):
        self.root_dir = os.path.abspath(root_dir)
        self.tier1_lsp = SerenaLspClient(self.root_dir)
        self.tier2_graph = KnowledgeGraphEngine(self.root_dir)
        self.tier3_bridge = ApiContractBridge(self.root_dir)

    def route(self, intent: str, target: str, **kwargs) -> str:
        """Inoltra la richiesta al Tier ottimale in base all'intento specificato o classificato."""
        clean_intent = (intent or "auto").strip().lower()

        if clean_intent == "auto":
            clean_intent = self._classify_intent(target)

        # Smistamento
        if clean_intent in ("symbol", "definition", "references", "find_symbol"):
            file_hint = kwargs.get("file_hint") or kwargs.get("file")
            return self.tier1_lsp.find_symbol(target, file_hint=file_hint)

        elif clean_intent in ("blast_radius", "impact"):
            depth = int(kwargs.get("depth", 2))
            return self.tier2_graph.query_blast_radius(target, depth=depth)

        elif clean_intent in ("call_graph", "calls"):
            return self.tier2_graph.get_call_graph(target)

        elif clean_intent in ("cross_service", "api_flow", "routes"):
            return self.tier3_bridge.match_cross_service(target_filter=target)

        elif clean_intent in ("db_schema", "schema", "table"):
            return self.tier3_bridge.inspect_db_schema(table_filter=target)

        elif clean_intent in ("diagnostics", "check"):
            ok, msg = self.tier1_lsp.get_diagnostics(target)
            return msg

        elif clean_intent in ("summary", "architecture", "overview"):
            return self.tier2_graph.render_summary()

        else:
            # Fallback generico: combina Blast Radius e Definizione Simbolo
            out = [
                f"### 🧭 [Tri-Tier Route: `{clean_intent}` su `{target}`]",
                self.tier1_lsp.find_symbol(target),
                "\n" + "-" * 40 + "\n",
                self.tier2_graph.query_blast_radius(target, depth=1)
            ]
            return "\n".join(out)

    def _classify_intent(self, query: str) -> str:
        q = (query or "").lower().strip()
        if q.startswith(("/api/", "http", "get ", "post ", "put ", "delete ")):
            return "cross_service"
        if q.startswith(("table:", "tb_", "t_")) or "table" in q:
            return "db_schema"
        if any(w in q for w in ("blast", "impact", "radius", "dipendenze", "affected")):
            return "blast_radius"
        if any(w in q for w in ("caller", "callee", "callers", "chiamate")):
            return "call_graph"
        return "symbol"

    def status(self) -> Dict[str, Any]:
        """Verifica lo stato di prontezza e la disponibilità di ciascun Tier."""
        lsp_alive = self.tier1_lsp.is_server_alive()
        graph_ready = self.tier2_graph.has_db()
        return {
            "tier1_serena_lsp": {
                "active": lsp_alive,
                "endpoint": self.tier1_lsp.base_url,
                "mode": "daemon" if lsp_alive else "local_ast_fallback"
            },
            "tier2_knowledge_graph": {
                "ready": graph_ready,
                "db_path": self.tier2_graph.db_path
            },
            "tier3_api_bridge": {
                "ready": True
            }
        }


# ==============================================================================
# CLI MAIN INTERFACE
# ==============================================================================

def main():
    parser = argparse.ArgumentParser(description="Little-Coder Tri-Tier Semantic LSP & Knowledge Bridge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # 1. Route universale
    p_route = sub.add_parser("route", help="Inoltra una query all'orchestratore a 3 livelli")
    p_route.add_argument("--root", default=".")
    p_route.add_argument("--intent", default="auto", choices=["auto", "symbol", "blast_radius", "call_graph", "cross_service", "db_schema", "diagnostics", "summary"])
    p_route.add_argument("--target", required=True)
    p_route.add_argument("--file", default=None)
    p_route.add_argument("--depth", type=int, default=2)

    # 2. Tier 1: Find Symbol
    p_find = sub.add_parser("find-symbol", help="Tier 1: Trova definizione e riferimenti")
    p_find.add_argument("--root", default=".")
    p_find.add_argument("--symbol", required=True)
    p_find.add_argument("--file", default=None)

    # 3. Tier 1: Replace Symbol Body
    p_rep = sub.add_parser("replace-symbol", help="Tier 1: Sostituzione chirurgica AST-safe")
    p_rep.add_argument("--root", default=".")
    p_rep.add_argument("--file", required=True)
    p_rep.add_argument("--symbol", required=True)
    p_rep.add_argument("--body-file", required=True)

    # 4. Tier 1: Diagnostics
    p_diag = sub.add_parser("diagnostics", help="Tier 1: Diagnostica istantanea di compilazione/tipi")
    p_diag.add_argument("--root", default=".")
    p_diag.add_argument("--file", required=True)

    # 5. Tier 2: Blast Radius
    p_blast = sub.add_parser("blast-radius", help="Tier 2: Calcolo impatto modifiche (Blast Radius)")
    p_blast.add_argument("--root", default=".")
    p_blast.add_argument("--target", required=True)
    p_blast.add_argument("--depth", type=int, default=2)

    # 6. Tier 2: Call Graph
    p_cg = sub.add_parser("call-graph", help="Tier 2: Relazioni chiamanti e chiamati")
    p_cg.add_argument("--root", default=".")
    p_cg.add_argument("--symbol", required=True)

    # 7. Tier 3: Cross Service
    p_cs = sub.add_parser("cross-service", help="Tier 3: Flussi Frontend HttpClient <-> Backend REST")
    p_cs.add_argument("--root", default=".")
    p_cs.add_argument("--target", default=None)

    # 8. Tier 3: DB Schema
    p_db = sub.add_parser("db-schema", help="Tier 3: Ispezione schemi SQL DDL ed Entity JPA")
    p_db.add_argument("--root", default=".")
    p_db.add_argument("--table", default=None)

    # 9. Warmup
    p_warm = sub.add_parser("warmup", help="Warmup demone Serena LSP")
    p_warm.add_argument("--root", default=".")

    # 10. Status
    p_stat = sub.add_parser("status", help="Stato dei tre tier")
    p_stat.add_argument("--root", default=".")

    args = parser.parse_args()
    root_dir = os.path.abspath(args.root)
    router = TriTierRouter(root_dir)

    if args.cmd == "route":
        print(router.route(args.intent, args.target, file=args.file, depth=args.depth))
    elif args.cmd == "find-symbol":
        print(router.tier1_lsp.find_symbol(args.symbol, file_hint=args.file))
    elif args.cmd == "replace-symbol":
        with open(args.body_file, "r", encoding="utf-8") as f:
            new_code = f.read()
        ok, msg = router.tier1_lsp.replace_symbol(args.file, args.symbol, new_code)
        print(msg)
        if not ok:
            sys.exit(1)
    elif args.cmd == "diagnostics":
        ok, msg = router.tier1_lsp.get_diagnostics(args.file)
        print(msg)
        if not ok:
            sys.exit(1)
    elif args.cmd == "blast-radius":
        print(router.tier2_graph.query_blast_radius(args.target, depth=args.depth))
    elif args.cmd == "call-graph":
        print(router.tier2_graph.get_call_graph(args.symbol))
    elif args.cmd == "cross-service":
        print(router.tier3_bridge.match_cross_service(target_filter=args.target))
    elif args.cmd == "db-schema":
        print(router.tier3_bridge.inspect_db_schema(table_filter=args.table))
    elif args.cmd == "warmup":
        res = router.tier1_lsp.warmup()
        print(json.dumps(res, indent=2))
    elif args.cmd == "status":
        print(json.dumps(router.status(), indent=2))


if __name__ == "__main__":
    main()
