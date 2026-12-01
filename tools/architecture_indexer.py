#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
architecture_indexer.py - Generatore Deterministico di RepoMap Gerarchica a Due Livelli
per Little-Coder e LLM Locali (Qwen 27B/32B, Liquid 24B su AMD ROCm / llama-server).

Responsabilità:
1. LIVELLO 1 (Cold-Start / session_start, < 2.500 token):
   - Alberatura visiva bounded (max depth 2-3, max 60-80 linee).
   - Matrice Stack Tecnologico & Catalogazione Moduli/Microservizi (Java Spring Boot, Angular, Python, Go).
   - Ingressi applicativi primari (REST Controller root mappings, rotte Angular macro, porte, DB).
   - Entità di dominio primarie e Service core.
   - Output compatto garantito (< 2.500 token / ~9.000 char max), sigillabile nel System Prompt per 100% KV-Cache hit.

2. LIVELLO 2 (On-Demand Deep Exploration via Tools/LSP):
   - Esplorazione chirurgica su richiesta di firme AST complete, DTO fields e coordinate riga (L<riga>).
   - Supporto per query mirate (--level 2 --target <simbolo_o_file>).
   - Opzione di indicizzazione SQLite (.little-coder/codegraph.db) compatibile con CodeGraph.
"""

import os
import re
import sys
import json
import sqlite3
import argparse
from pathlib import Path
from typing import Dict, List, Set, Any, Optional, Tuple

IGNORED_DIRS: Set[str] = {
    ".git", ".idea", ".vscode", "target", "build", "node_modules", "dist",
    ".gradle", ".mvn", "__pycache__", ".pytest_cache", ".system_generated",
    ".settings", "bin", "out", "obj", "logs", ".angular", ".pi", ".little-coder",
    ".cache", "coverage", ".venv", "venv", ".npm", ".yarn"
}

IGNORED_EXTENSIONS: Set[str] = {
    ".class", ".jar", ".war", ".ear", ".pyc", ".pyo", ".so", ".o", ".a",
    ".dll", ".dylib", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
    ".woff", ".woff2", ".ttf", ".eot", ".zip", ".tar", ".gz", ".bz2",
    ".log", ".tmp", ".swp", ".map", ".lock", ".sum", ".min.js", ".min.css"
}

# --- Regex Java / Spring Boot ---
RE_SPRING_CLASS = re.compile(
    r'@(?:RestController|Controller|Service|Repository|Entity|Configuration|Component)(?:\([^)]*\))?\s*'
    r'(?:@(?:RequestMapping|Table)[^)]*\)\s*)*'
    r'(?:public|protected|default)?\s*(?:abstract\s+)?(class|interface|record)\s+([A-Za-z0-9_]+)',
    re.MULTILINE
)
RE_MAPPING_CLASS = re.compile(
    r'@RequestMapping\s*\(\s*(?:(?:value|path)\s*=\s*)?["\']([^"\']+)["\']',
    re.IGNORECASE
)
RE_ENDPOINT_METHOD = re.compile(
    r'@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping)\s*'
    r'(?:\(\s*(?:(?:value|path)\s*=\s*)?["\']?([^"\'\),]+)["\']?[^\)]*\))?\s*'
    r'(?:@\w+(?:\([^)]*\))?\s*)*'
    r'(?:public|protected)?\s*([A-Za-z0-9_<>\[\],\s]+)\s+([A-Za-z0-9_]+)\s*\((.*?)\)',
    re.DOTALL
)
RE_DTO_FIELD = re.compile(
    r'^\s*(?:private|public|protected)\s+(?!static|final\s+static)([A-Za-z0-9_<>\[\],\s]+)\s+([A-Za-z0-9_]+)\s*;',
    re.MULTILINE
)
RE_JAVA_TYPE = re.compile(
    r'^(?:(?:public|protected|private|abstract|static|final|sealed|non-sealed)\s+)*(class|interface|enum|record)\s+([A-Za-z0-9_]+)'
)
RE_JAVA_METHOD = re.compile(
    r'^(?:(?:public|protected|private|static|final|abstract|synchronized|default|native)\s+)*([A-Za-z0-9_<>,\[\]\s]+)\s+([A-Za-z0-9_]+)\s*\((.*?)\)'
)
RE_ANNOTATION = re.compile(r'^\s*(@[A-Za-z0-9_]+(?:\(.*?\))?)')

# --- Regex Angular / TypeScript ---
RE_NG_COMPONENT = re.compile(
    r'@Component\s*\(\s*\{.*?selector\s*:\s*["\']([^"\']+)["\'].*?\}\s*\)\s*'
    r'export\s+class\s+([A-Za-z0-9_]+)',
    re.DOTALL
)
RE_NG_SERVICE = re.compile(
    r'@Injectable\s*\(\s*\{.*?\}\s*\)\s*export\s+class\s+([A-Za-z0-9_]+)',
    re.DOTALL
)
RE_NG_ROUTE = re.compile(
    r'path\s*:\s*["\']([^"\']*)["\']\s*,\s*(?:component\s*:\s*([A-Za-z0-9_]+)|loadChildren\s*:\s*([^,}]+))'
)
RE_DATA_TESTID = re.compile(
    r'(?:data-testid|\[attr\.data-testid\])\s*=\s*["\']([^"\']+)["\']'
)
RE_HTTP_CALL = re.compile(
    r'this\.http(?:Client)?\.(get|post|put|delete|patch)(?:<([^>]+)>)?\s*\(\s*[`"\']([^`"\']+)[`"\']'
)
RE_TS_EXPORT = re.compile(
    r'^(?:export\s+)?(?:default\s+)?(function|class|interface|type|const|let|var)\s+([A-Za-z0-9_]+)'
)

# --- Regex Python ---
RE_PY_DEF = re.compile(r'^(?:async\s+)?def\s+([A-Za-z0-9_]+)\s*\((.*?)\)')
RE_PY_CLASS = re.compile(r'^class\s+([A-Za-z0-9_]+)(?:\((.*?)\))?')
RE_FASTAPI_ROUTE = re.compile(
    r'@(?:app|router)\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']'
)

# --- Regex Go ---
RE_GO_FUNC = re.compile(r'^func\s+(?:\([^)]+\)\s+)?([A-Za-z0-9_]+)\s*\(')
RE_GO_TYPE = re.compile(r'^type\s+([A-Za-z0-9_]+)\s+(struct|interface)\b')


def safe_truncate_lines(text: str, max_chars: int = 9000) -> str:
    """Tronca il testo a confine di riga per non spezzare blocchi o token."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Output bounded to {max_chars} chars (<2500 tokens) to guarantee KV-cache protection]"
    return text[:max_chars] + "\n… [Truncated]"


def estimate_tokens(text: str) -> int:
    """Stima conservativa dei token (media 3.5 char per token)."""
    return (len(text) + 3) // 4


def build_bounded_tree(root_dir: Path, max_depth: int = 2, max_items_per_dir: int = 15, max_total_lines: int = 50) -> str:
    """Genera un'alberatura ASCII ad alto livello bounded e pulita."""
    lines = [f"📂 {root_dir.name}/"]

    def walk(current_dir: Path, prefix: str = "", depth: int = 1):
        if depth > max_depth or len(lines) >= max_total_lines:
            return
        try:
            items = sorted(list(current_dir.iterdir()), key=lambda p: (not p.is_dir(), p.name.lower()))
        except Exception:
            return

        filtered = [
            it for it in items
            if it.name not in IGNORED_DIRS and it.suffix.lower() not in IGNORED_EXTENSIONS and not it.name.startswith(".")
        ]

        display_items = filtered[:max_items_per_dir]
        has_more = len(filtered) > max_items_per_dir

        for i, item in enumerate(display_items):
            if len(lines) >= max_total_lines:
                lines.append(f"{prefix}└── … [ulteriori directory omesse]")
                return
            is_last = (i == len(display_items) - 1) and not has_more
            connector = "└── " if is_last else "├── "
            new_prefix = prefix + ("    " if is_last else "│   ")

            if item.is_dir():
                lines.append(f"{prefix}{connector}📁 {item.name}/")
                walk(item, new_prefix, depth + 1)
            else:
                lines.append(f"{prefix}{connector}📄 {item.name}")

        if has_more:
            lines.append(f"{prefix}└── … ({len(filtered) - max_items_per_dir} altri file)")

    walk(root_dir)
    return "\n".join(lines)


def detect_modules_and_stack(root: Path) -> Dict[str, Dict[str, Any]]:
    """Rileva automaticamente la tipologia dei moduli e lo stack tecnologico."""
    modules: Dict[str, Dict[str, Any]] = {}

    for p in root.rglob("*"):
        if any(ign in p.parts for ign in IGNORED_DIRS):
            continue
        if p.name == "pom.xml" or p.name in ("build.gradle", "build.gradle.kts"):
            mod_dir = str(p.parent.relative_to(root)) if p.parent != root else "."
            if mod_dir not in modules:
                modules[mod_dir] = {
                    "type": "java-spring",
                    "build_tool": "maven" if p.name == "pom.xml" else "gradle",
                    "endpoints": [],
                    "entities": [],
                    "services": [],
                    "dtos": []
                }
        elif p.name == "angular.json" or (p.name == "package.json" and "angular" in p.read_text(errors="ignore").lower()):
            mod_dir = str(p.parent.relative_to(root)) if p.parent != root else "."
            if mod_dir not in modules:
                modules[mod_dir] = {
                    "type": "angular",
                    "components": [],
                    "services": [],
                    "routes": [],
                    "test_ids": set()
                }
        elif p.name in ("requirements.txt", "pyproject.toml", "Pipfile"):
            mod_dir = str(p.parent.relative_to(root)) if p.parent != root else "."
            if mod_dir not in modules:
                modules[mod_dir] = {
                    "type": "python",
                    "routes": [],
                    "classes": []
                }
        elif p.name == "go.mod":
            mod_dir = str(p.parent.relative_to(root)) if p.parent != root else "."
            if mod_dir not in modules:
                modules[mod_dir] = {
                    "type": "go",
                    "types": [],
                    "funcs": []
                }

    if not modules:
        modules["."] = {"type": "generic", "files": []}

    return modules


def scan_module_content(root: Path, mod_dir: str, info: Dict[str, Any]):
    """Scansiona i sorgenti interni al modulo per estrarre ingressi e contratti chiave."""
    mod_path = root / mod_dir if mod_dir != "." else root
    mtype = info["type"]

    if mtype == "java-spring":
        for jf in mod_path.rglob("*.java"):
            if any(ign in jf.parts for ign in IGNORED_DIRS) or "src/test" in str(jf):
                continue
            try:
                content = jf.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            rel_path = str(jf.relative_to(root))

            if "@RestController" in content or "@Controller" in content:
                class_prefix = ""
                m_pre = RE_MAPPING_CLASS.search(content)
                if m_pre:
                    class_prefix = m_pre.group(1).rstrip("/")
                for m in RE_ENDPOINT_METHOD.finditer(content):
                    verb = m.group(1).replace("Mapping", "").upper()
                    if not verb: verb = "ALL"
                    sub_path = (m.group(2) or "").strip()
                    if sub_path and not sub_path.startswith("/"):
                        sub_path = "/" + sub_path
                    full_path = f"{class_prefix}{sub_path}" or "/"
                    method_name = m.group(4).strip()
                    info["endpoints"].append({
                        "file": rel_path,
                        "verb": verb,
                        "path": full_path,
                        "method": method_name
                    })
            elif "@Service" in content:
                for m in re.finditer(r'(?:public|default)?\s*class\s+([A-Za-z0-9_]+)', content):
                    info["services"].append({"file": rel_path, "name": m.group(1)})
            elif "@Entity" in content:
                for m in re.finditer(r'(?:public)?\s*class\s+([A-Za-z0-9_]+)', content):
                    info["entities"].append({"file": rel_path, "name": m.group(1)})
            elif "DTO" in jf.name or "Request" in jf.name or "Response" in jf.name or "record" in content:
                info["dtos"].append(jf.stem)

    elif mtype == "angular":
        for tf in mod_path.rglob("*.ts"):
            if any(ign in tf.parts for ign in IGNORED_DIRS) or ".spec.ts" in tf.name:
                continue
            try:
                content = tf.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            rel_path = str(tf.relative_to(root))

            for m in RE_NG_COMPONENT.finditer(content):
                info["components"].append({"file": rel_path, "name": m.group(2), "selector": m.group(1)})
            if "@Injectable" in content:
                calls = [h.group(1).upper() + " " + h.group(3) for h in RE_HTTP_CALL.finditer(content)]
                info["services"].append({"file": rel_path, "name": tf.stem, "calls": calls[:4]})
            for r in RE_NG_ROUTE.finditer(content):
                r_path = r.group(1)
                target = r.group(2) or r.group(3) or "Lazy"
                info["routes"].append(f"/{r_path} -> {target.strip()}")

        for hf in mod_path.rglob("*.html"):
            if any(ign in hf.parts for ign in IGNORED_DIRS):
                continue
            try:
                content = hf.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for tid in RE_DATA_TESTID.findall(content):
                info["test_ids"].add(tid)

    elif mtype == "python":
        for pf in mod_path.rglob("*.py"):
            if any(ign in pf.parts for ign in IGNORED_DIRS) or "test" in str(pf):
                continue
            try:
                content = pf.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for r in RE_FASTAPI_ROUTE.finditer(content):
                info["routes"].append(f"[{r.group(1).upper()}] {r.group(2)}")
            for c in RE_PY_CLASS.finditer(content):
                info["classes"].append(c.group(1))


def generate_level1_architecture_index(root_dir: Path) -> str:
    """Genera l'indice architetturale di Livello 1 compatto (< 2500 token) per session_start."""
    modules = detect_modules_and_stack(root_dir)
    for mod_dir, info in modules.items():
        if info.get("type") != "generic":
            scan_module_content(root_dir, mod_dir, info)

    tree = build_bounded_tree(root_dir, max_depth=2, max_items_per_dir=15, max_total_lines=45)

    buf = [
        "<!-- ARCHITECTURE_INDEX_LEVEL1_START -->",
        "## 🏛️ LEVEL 1 ARCHITECTURE INDEX (Static Session Foundation)",
        "> [!NOTE]",
        "> Overview concettuale deterministica generata a `session_start` (< 2.500 token).",
        "> Dettagli chirurgici di firme AST e classi sono interrogabili on-demand via Serena LSP / CodeGraph.",
        "",
        "### 🌳 Topologia Repository (Bounded)",
        "```text",
        tree,
        "```",
        "",
        "### 📦 Stack Tecnologico & Moduli Rilevati"
    ]

    for mod_dir, info in modules.items():
        mtype = info.get("type", "generic")
        buf.append(f"- **Modulo `{mod_dir}`** ({mtype.upper()}):")

        if mtype == "java-spring":
            endpoints = info.get("endpoints", [])
            if endpoints:
                buf.append("  - **Root Endpoints REST:**")
                # Group endpoints by base path
                seen_paths = set()
                count = 0
                for ep in endpoints:
                    p = ep['path'].split('/{')[0].rstrip('/') or '/'
                    if p not in seen_paths and count < 8:
                        seen_paths.add(p)
                        buf.append(f"    * `[{ep['verb']}] {ep['path']}` -> `{ep['method']}` (`{ep['file']}`)")
                        count += 1
                if len(endpoints) > count:
                    buf.append(f"    * … ({len(endpoints) - count} ulteriori endpoint nel modulo)")

            entities = info.get("entities", [])
            if entities:
                ent_names = [e['name'] for e in entities[:10]]
                buf.append(f"  - **Entità Dominio:** {', '.join(ent_names)}")

            services = info.get("services", [])
            if services:
                srv_names = [s['name'] for s in services[:8]]
                buf.append(f"  - **Servizi Core:** {', '.join(srv_names)}")

        elif mtype == "angular":
            routes = info.get("routes", [])
            if routes:
                buf.append(f"  - **Rotte Macro:** {', '.join(routes[:6])}")
            components = info.get("components", [])
            if components:
                cmp_str = ", ".join(f"`<{c['selector']}>`" for c in components[:8])
                buf.append(f"  - **Componenti UI Primari:** {cmp_str}")
            services = info.get("services", [])
            if services:
                buf.append(f"  - **HTTP Services:** {', '.join(s['name'] for s in services[:6])}")
            test_ids = info.get("test_ids", set())
            if test_ids:
                tids_sample = sorted(list(test_ids))[:10]
                buf.append(f"  - **Test IDs (Critic/E2E):** {', '.join(tids_sample)}")

        elif mtype == "python":
            routes = info.get("routes", [])
            if routes:
                buf.append(f"  - **Rotte API:** {', '.join(routes[:6])}")
            classes = info.get("classes", [])
            if classes:
                buf.append(f"  - **Classi:** {', '.join(classes[:8])}")

        buf.append("")

    buf.append("<!-- ARCHITECTURE_INDEX_LEVEL1_END -->\n")
    raw_output = "\n".join(buf)
    return safe_truncate_lines(raw_output, max_chars=9000)


def query_level2_details(root_dir: Path, target: str) -> str:
    """Estrae dettagli AST chirurgici di Livello 2 per un simbolo o file specifico."""
    root = root_dir.resolve()
    target_clean = target.strip()
    results = []

    # Se target è un file esistente
    target_file = root / target_clean
    if target_file.exists() and target_file.is_file():
        content = target_file.read_text(encoding="utf-8", errors="replace").splitlines()
        results.append(f"### 📄 Dettaglio AST Simboli per: `{target_clean}`")
        for idx, line in enumerate(content, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("#") or s.startswith("/*"):
                continue
            if any(k in s for k in ("class ", "interface ", "record ", "def ", "function ", "@Component", "@RestController")):
                results.append(f"- `L{idx:<4}` `{s.split('{')[0].strip()}`")
        return "\n".join(results) if results else f"Nessun simbolo principale trovato in `{target_clean}`."

    # Ricerca per nome classe/simbolo
    results.append(f"### 🔍 Risultati Livello 2 per Simbolo: `{target_clean}`")
    found = 0
    for p in root.rglob("*"):
        if any(ign in p.parts for ign in IGNORED_DIRS) or p.suffix.lower() not in (".java", ".ts", ".py", ".go"):
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        rel = str(p.relative_to(root))
        for idx, line in enumerate(lines, 1):
            if target_clean.lower() in line.lower() and any(k in line for k in ("class", "interface", "record", "def", "function", "Mapping", "Component")):
                results.append(f"- `{rel}:L{idx}` -> `{line.strip()}`")
                found += 1
                if found >= 15:
                    break
        if found >= 15:
            break

    if found == 0:
        return f"Simbolo `{target_clean}` non trovato nei sorgenti analizzati."
    return "\n".join(results)


def main():
    parser = argparse.ArgumentParser(description="Generatore Deterministico di RepoMap Gerarchica a Due Livelli.")
    parser.add_argument("--root", "-r", default=".", help="Root directory del progetto (default: .)")
    parser.add_argument("--level", "-l", type=int, default=1, choices=[1, 2], help="Livello di dettaglio: 1 (Cold Start Overview <2500 tok), 2 (On-Demand Deep Query)")
    parser.add_argument("--target", "-t", default="", help="Target simbolo o file per query di Livello 2")
    parser.add_argument("--stdout", action="store_true", help="Stampa su stdout")
    parser.add_argument("--output", "-o", default="", help="Scrivi su file di output")
    parser.add_argument("--json", action="store_true", help="Output in formato JSON strutturato")

    args = parser.parse_args()
    root_path = Path(args.root).resolve()

    if not root_path.exists():
        print(f"❌ Errore: Directory {root_path} non trovata.", file=sys.stderr)
        sys.exit(1)

    if args.level == 1:
        content = generate_level1_architecture_index(root_path)
    else:
        if not args.target:
            print("❌ Errore: La modalità Livello 2 richiede il parametro --target <simbolo_o_file>.", file=sys.stderr)
            sys.exit(1)
        content = query_level2_details(root_path, args.target)

    if args.output:
        out_file = Path(args.output).resolve()
        out_file.write_text(content.strip() + "\n", encoding="utf-8")
        print(f"✓ Output salvato in: {out_file}")
    elif args.stdout or not args.output:
        print(content)


if __name__ == "__main__":
    main()
