#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
codegraph_indexer.py
Indicizzatore Deterministico e Grafo Dipendenze Multi-Microservizio (Java Spring Boot + Angular)
per il Planner di Little-Coder.

Funzionalità:
1. Scansione incrementale basata su (mtime, size) in SQLite (.little-coder/codegraph.db).
2. Estrazione simboli Java: @RestController, @RequestMapping, @Get/@Post/@Put/@Delete/@PatchMapping,
   @Service, @Repository, @Entity, @Table, DTO e metodi pubblici.
3. Estrazione simboli Angular/TS: @Component, @Injectable, chiamate HttpClient (get/post/put/delete/patch),
   rotte e selettori data-testid nei template HTML.
4. Supporto Python/JS/Kotlin per progetti polyglot.
5. Calcolo del Blast Radius per il Planner con output bounded (< 1.200 token) e formattazione rigorosa
   a confine di riga per non produrre mai output spezzato o non parsabile.
"""

import os
import re
import sys
import json
import sqlite3
import argparse
from typing import List, Dict, Any, Optional

EXCLUDED_DIRS = {
    ".git", ".svn", "node_modules", "target", "build", "dist", ".angular",
    "__pycache__", ".venv", "venv", ".idea", ".vscode", ".little-coder", ".pi", "coverage"
}

RE_JAVA_CLASS = re.compile(
    r"(?:@(RestController|Controller|Service|Repository|Entity|Component)\b[\s\S]{0,250}?)?\b(?:public\s+)?(?:abstract\s+|final\s+)?(?:class|interface|record|enum)\s+([A-Za-z0-9_]+)"
)
RE_JAVA_REQ_MAP = re.compile(r'@RequestMapping\s*\(\s*(?:value\s*=\s*|path\s*=\s*)?["\']([^"\']+)["\']')
RE_JAVA_METHOD_MAP = re.compile(
    r'@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping)\s*(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?["\']([^"\']*)["\'])?[\s\S]{0,180}?\b(?:public\s+)?[\w<>\[\],\s]+\s+([a-zA-Z0-9_]+)\s*\('
)
RE_JAVA_TABLE = re.compile(r'@Table\s*\(\s*name\s*=\s*["\']([^"\']+)["\']')

RE_TS_DECORATOR = re.compile(
    r'@(Component|Injectable|Directive|Pipe)\s*\(\s*\{([\s\S]{0,400}?)\}\s*\)[\s\S]{0,120}?\bexport\s+class\s+([A-Za-z0-9_]+)'
)
RE_TS_HTTP_CALL = re.compile(r'\.http\.(get|post|put|delete|patch)\s*(?:<[^>]+>)?\s*\(\s*[`"\']([^`"\']+)[`"\']')
RE_HTML_TESTID = re.compile(r'data-testid\s*=\s*["\']([^"\']+)["\']')

RE_PY_CLASS = re.compile(r'^class\s+([A-Za-z0-9_]+)(?:\((.*?)\))?', re.MULTILINE)
RE_PY_DEF = re.compile(r'^(?:async\s+)?def\s+([A-Za-z0-9_]+)\s*\(', re.MULTILINE)


def safe_truncate_lines(text: str, max_chars: int) -> str:
    """Tronca a confine di riga per non generare token o tag markdown spezzati."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Output limit reached ({max_chars} chars) — specify target to narrow results]"
    return text[:max_chars] + "\n… [Truncated]"


class MultiServiceCodeGraph:
    def __init__(self, root_dir: str):
        self.root_dir = os.path.abspath(root_dir)
        self.db_path = os.path.join(self.root_dir, ".little-coder", "codegraph.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cg_files (
                rel_path TEXT PRIMARY KEY,
                module TEXT,
                lang TEXT,
                mtime REAL,
                size INTEGER
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cg_nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rel_path TEXT,
                module TEXT,
                kind TEXT,
                name TEXT,
                detail TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS cg_edges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                src_path TEXT,
                src_name TEXT,
                edge_type TEXT,
                target_key TEXT
            )
        """)
        conn.commit()
        conn.close()

    def _detect_module(self, rel_path: str) -> str:
        parts = rel_path.replace("\\", "/").split("/")
        if len(parts) > 1 and parts[0] not in ("src", "app", "tests", "e2e"):
            return parts[0]
        return "root"

    def refresh(self) -> Dict[str, int]:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT rel_path, mtime, size FROM cg_files")
        existing = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

        seen_paths = set()
        indexed = 0

        for dirpath, dirnames, filenames in os.walk(self.root_dir):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
            for fname in filenames:
                ext = os.path.splitext(fname)[1].lower()
                if ext not in (".java", ".kt", ".ts", ".tsx", ".js", ".html", ".py"):
                    continue
                full_path = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full_path, self.root_dir).replace("\\", "/")
                seen_paths.add(rel_path)

                try:
                    st = os.stat(full_path)
                    fp = (st.st_mtime, st.st_size)
                except OSError:
                    continue

                if rel_path in existing and existing[rel_path] == fp:
                    continue

                # Re-index changed or new file
                cur.execute("DELETE FROM cg_nodes WHERE rel_path = ?", (rel_path,))
                cur.execute("DELETE FROM cg_edges WHERE src_path = ?", (rel_path,))
                mod = self._detect_module(rel_path)
                self._parse_and_insert(cur, full_path, rel_path, mod, ext)
                cur.execute(
                    "INSERT OR REPLACE INTO cg_files (rel_path, module, lang, mtime, size) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, ext.lstrip("."), fp[0], fp[1]),
                )
                indexed += 1

        # Cleanup deleted files
        removed = 0
        for old_path in list(existing.keys()):
            if old_path not in seen_paths:
                cur.execute("DELETE FROM cg_files WHERE rel_path = ?", (old_path,))
                cur.execute("DELETE FROM cg_nodes WHERE rel_path = ?", (old_path,))
                cur.execute("DELETE FROM cg_edges WHERE src_path = ?", (old_path,))
                removed += 1

        conn.commit()
        conn.close()
        return {"indexed": indexed, "removed": removed, "total_files": len(seen_paths)}

    def _parse_and_insert(self, cur, full_path: str, rel_path: str, mod: str, ext: str):
        try:
            with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception:
            return

        if ext in (".java", ".kt"):
            base_url = ""
            m_req = RE_JAVA_REQ_MAP.search(content)
            if m_req:
                base_url = m_req.group(1).rstrip("/")

            for m_cls in RE_JAVA_CLASS.finditer(content):
                stereotype = m_cls.group(1) or ("DTO" if "dto" in rel_path.lower() else "JavaClass")
                cls_name = m_cls.group(2)
                detail = stereotype
                if stereotype == "Entity":
                    m_tbl = RE_JAVA_TABLE.search(content)
                    if m_tbl:
                        detail = f"Entity -> table:{m_tbl.group(1)}"
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, stereotype, cls_name, detail),
                )

            for m_ep in RE_JAVA_METHOD_MAP.finditer(content):
                http_verb = m_ep.group(1).replace("Mapping", "").upper()
                sub_path = (m_ep.group(2) or "").strip()
                method_name = m_ep.group(3)
                full_ep = f"{base_url}/{sub_path.lstrip('/')}".rstrip("/") if sub_path else (base_url or "/")
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, "REST_ENDPOINT", f"{http_verb} {full_ep}", f"handler:{method_name}"),
                )

        elif ext in (".ts", ".tsx", ".js"):
            cls_name = os.path.splitext(os.path.basename(rel_path))[0]
            for m_dec in RE_TS_DECORATOR.finditer(content):
                dec_kind = m_dec.group(1)
                cls_name = m_dec.group(3)
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, f"Angular{dec_kind}", cls_name, ""),
                )

            for m_http in RE_TS_HTTP_CALL.finditer(content):
                verb = m_http.group(1).upper()
                raw_url = m_http.group(2)
                # Normalize template interpolation ${...} to *
                norm_url = re.sub(r"\$\{[^}]+\}", "*", raw_url)
                cur.execute(
                    "INSERT INTO cg_edges (src_path, src_name, edge_type, target_key) VALUES (?, ?, ?, ?)",
                    (rel_path, cls_name, "HTTP_CALL", f"{verb} {norm_url}"),
                )

        elif ext == ".html":
            test_ids = sorted(set(RE_HTML_TESTID.findall(content)))
            if test_ids:
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, "UI_TESTIDS", os.path.basename(rel_path), ", ".join(test_ids[:15])),
                )

        elif ext == ".py":
            for m in RE_PY_CLASS.finditer(content):
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, "PyClass", m.group(1), "class"),
                )
            for m in RE_PY_DEF.finditer(content):
                cur.execute(
                    "INSERT INTO cg_nodes (rel_path, module, kind, name, detail) VALUES (?, ?, ?, ?, ?)",
                    (rel_path, mod, "PyDef", m.group(1), "function"),
                )

    def render_summary(self, max_chars: int = 7500) -> str:
        stats = self.refresh()
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        cur.execute("SELECT DISTINCT module FROM cg_files ORDER BY module")
        modules = [r[0] for r in cur.fetchall()]

        lines = [
            f"- **Moduli rilevati ({len(modules)})**: {', '.join(modules) if modules else 'nessuno'} (file indicizzati: {stats['total_files']})",
        ]

        cur.execute("SELECT module, kind, name, detail, rel_path FROM cg_nodes WHERE kind IN ('RestController', 'REST_ENDPOINT', 'Service', 'Entity', 'AngularComponent', 'AngularInjectable', 'UI_TESTIDS', 'PyClass') ORDER BY module, kind, name LIMIT 80")
        rows = cur.fetchall()
        conn.close()

        if not rows:
            lines.append("- Nessun simbolo rilevato automaticamente.")
            return "\n".join(lines)

        by_mod: Dict[str, List[str]] = {}
        for mod, kind, name, detail, rel_path in rows:
            det = f" ({detail})" if detail else ""
            by_mod.setdefault(mod, []).append(f"  - `[{kind}]` **{name}**{det} -> `{rel_path}`")

        for mod, items in by_mod.items():
            lines.append(f"\n**Modulo `{mod}`:**")
            lines.extend(items[:20])

        return safe_truncate_lines("\n".join(lines), max_chars=max_chars)

    def query_blast_radius(self, target: str, depth: int = 2) -> str:
        clean_target = (target or "").strip().strip("'\"`")
        if clean_target.endswith("()"):
            clean_target = clean_target[:-2].strip()

        if not clean_target:
            return "Target non specificato o vuoto. Fornisci un nome di classe, metodo, endpoint REST o servizio."

        self.refresh()
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        like_pat = f"%{clean_target}%"
        cur.execute(
            "SELECT module, kind, name, detail, rel_path FROM cg_nodes WHERE name LIKE ? OR detail LIKE ? OR rel_path LIKE ? LIMIT 30",
            (like_pat, like_pat, like_pat),
        )
        matched_nodes = cur.fetchall()

        # Also find cross-stack HTTP calls matching target path or handler
        url_tail = clean_target.split("/")[-1] if "/" in clean_target else clean_target
        cur.execute(
            "SELECT src_path, src_name, edge_type, target_key FROM cg_edges WHERE target_key LIKE ? OR src_name LIKE ? LIMIT 25",
            (f"%{url_tail}%", like_pat),
        )
        matched_edges = cur.fetchall()

        # Neighbor nodes in the same modules/files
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
                f"Nessun nodo o dipendenza trovata nel CodeGraph per target='{clean_target}'.\n"
                "Suggerimenti:\n"
                "- Verifica il nome del simbolo senza virgolette o estensione.\n"
                "- Per endpoint REST, cerca il path relativo o una parola chiave (es. '/api/users' o 'users').\n"
                "- Usa 'read', 'grep' o 'glob' per esplorare direttamente i file sorgente se il simbolo non è ancora indicizzato."
            )

        out = [f"### 🕸️ CodeGraph Blast Radius per `{clean_target}`:"]
        if matched_nodes:
            out.append("\n#### Nodi Diretti (Backend / Frontend / UI):")
            for mod, kind, name, detail, rel_path in matched_nodes:
                det = f" ({detail})" if detail else ""
                out.append(f"- `[{mod}]` **{kind}** `{name}`{det} — `{rel_path}`")

        if matched_edges:
            out.append("\n#### Collegamenti Cross-Stack (Angular HttpClient <-> REST API):")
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


def main():
    parser = argparse.ArgumentParser(description="Little-Coder Multi-Service CodeGraph Indexer")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summary")
    p_sum.add_argument("--root", required=True)

    p_q = sub.add_parser("query")
    p_q.add_argument("--root", required=True)
    p_q.add_argument("--target", required=True)
    p_q.add_argument("--depth", type=int, default=2)

    args = parser.parse_args()
    cg = MultiServiceCodeGraph(args.root)
    if args.cmd == "summary":
        print(cg.render_summary())
    elif args.cmd == "query":
        print(cg.query_blast_radius(args.target, depth=args.depth))


if __name__ == "__main__":
    main()
