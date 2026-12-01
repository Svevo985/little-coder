#!/usr/bin/env python3
"""
genera_repo_map.py - Generatore ultraleggero, deterministico e bounded di Repo Map (Alberatura + AST Firme).
Progettato specificamente per LLM locali (24B-32B) e Little-Coder per eliminare round-trip esplorativi
(ls/glob/grep) e preservare al 100% la Prompt Cache di llama-server (MI50 / ROCm).

Funzionalità:
1. Genera un'alberatura visiva compatta del repository (bounded: max items per dir e max righe totali).
2. Estrae l'AST compresso con sole firme pubbliche e numeri di riga (Java, Kotlin, Python, TypeScript, Go).
3. Mantiene il contesto rigorosamente compatto (< 2.500 token) senza tagliare a metà righe o simboli.
4. Inietta o aggiorna atomicamente la sezione Repo Map all'interno di PROJECT_GUIDELINES.md e REPO_MAP.md.
"""

import sys
import os
import re
import argparse
from pathlib import Path
from typing import List, Tuple, Dict, Set

# Directory e file da ignorare sempre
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

# Regex per estrazione AST
RE_JAVA_TYPE = re.compile(
    r'^(?:(?:public|protected|private|abstract|static|final|sealed|non-sealed)\s+)*(class|interface|enum|record)\s+([A-Za-z0-9_]+)'
)
RE_JAVA_METHOD = re.compile(
    r'^(?:(?:public|protected|private|static|final|abstract|synchronized|default|native)\s+)*([A-Za-z0-9_<>,\[\]\s]+)\s+([A-Za-z0-9_]+)\s*\((.*?)\)'
)
RE_ANNOTATION = re.compile(r'^\s*(@[A-Za-z0-9_]+(?:\(.*?\))?)')

RE_PY_DEF = re.compile(r'^(?:async\s+)?def\s+([A-Za-z0-9_]+)\s*\((.*?)\)')
RE_PY_CLASS = re.compile(r'^class\s+([A-Za-z0-9_]+)(?:\((.*?)\))?')

RE_TS_EXPORT = re.compile(
    r'^(?:export\s+)?(?:default\s+)?(function|class|interface|type|const|let|var)\s+([A-Za-z0-9_]+)'
)
RE_GO_FUNC = re.compile(r'^func\s+(?:\([^)]+\)\s+)?([A-Za-z0-9_]+)\s*\(')
RE_GO_TYPE = re.compile(r'^type\s+([A-Za-z0-9_]+)\s+(struct|interface)\b')


def safe_truncate_lines(text: str, max_chars: int = 10000) -> str:
    """Tronca il testo garantendo che non venga spezzata alcuna riga o simbolo a metà."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Limite output raggiunto (~{max_chars} caratteri) per preservare il budget di contesto del modello]"
    return text[:max_chars] + "\n… [Truncated]"


def extract_java_ast(lines: List[str]) -> List[Tuple[int, str, str]]:
    """Estrae (riga, tipo_simbolo, firma) da sorgenti Java/Kotlin."""
    symbols = []
    annos = []
    
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
            continue
            
        m_anno = RE_ANNOTATION.match(s)
        if m_anno and not any(k in s for k in ("class", "interface", "enum", "record")):
            annos.append(m_anno.group(1))
            continue
            
        m_type = RE_JAVA_TYPE.match(s)
        if m_type:
            anno_prefix = f"[{', '.join(annos)}] " if annos else ""
            clean_sig = s.split('{')[0].strip()
            symbols.append((idx, "TYPE", f"{anno_prefix}{clean_sig}"))
            annos = []
            continue
            
        m_meth = RE_JAVA_METHOD.match(s)
        if m_meth:
            ret_type = m_meth.group(1).strip()
            name = m_meth.group(2).strip()
            excluded = {"if", "for", "while", "switch", "catch", "new", "return", "throw"}
            if name not in excluded and ret_type not in excluded:
                anno_prefix = f"[{', '.join(annos)}] " if annos else ""
                clean_sig = m_meth.group(0).split('{')[0].strip()
                symbols.append((idx, "METH", f"{anno_prefix}{clean_sig}"))
            annos = []
            continue
            
        if annos and not s.startswith("@"):
            annos = []
            
    return symbols


def extract_python_ast(lines: List[str]) -> List[Tuple[int, str, str]]:
    """Estrae classi e funzioni/metodi con riga da sorgenti Python."""
    symbols = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m_cls = RE_PY_CLASS.match(s)
        if m_cls:
            symbols.append((idx, "CLASS", s.rstrip(':').strip()))
            continue
        m_def = RE_PY_DEF.match(s)
        if m_def:
            symbols.append((idx, "DEF", s.rstrip(':').strip()))
            continue
    return symbols


def extract_ts_ast(lines: List[str]) -> List[Tuple[int, str, str]]:
    """Estrae classi, funzioni, tipi e interfacce da sorgenti TypeScript/JavaScript."""
    symbols = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
            continue
        m = RE_TS_EXPORT.match(s)
        if m:
            clean_sig = s.split('{')[0].rstrip(';').strip()
            symbols.append((idx, m.group(1).upper(), clean_sig))
    return symbols


def extract_go_ast(lines: List[str]) -> List[Tuple[int, str, str]]:
    """Estrae tipi e funzioni da sorgenti Go."""
    symbols = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        mf = RE_GO_FUNC.match(s)
        if mf:
            symbols.append((idx, "FUNC", s.split('{')[0].strip()))
            continue
        mt = RE_GO_TYPE.match(s)
        if mt:
            symbols.append((idx, "TYPE", s.split('{')[0].strip()))
            continue
    return symbols


def extract_file_symbols(filepath: Path) -> List[Tuple[int, str, str]]:
    ext = filepath.suffix.lower()
    if ext in IGNORED_EXTENSIONS:
        return []
    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()
    except Exception:
        return []

    if ext in (".java", ".kt"):
        return extract_java_ast(lines)
    elif ext in (".py",):
        return extract_python_ast(lines)
    elif ext in (".ts", ".tsx", ".js", ".jsx"):
        return extract_ts_ast(lines)
    elif ext in (".go",):
        return extract_go_ast(lines)
    return []


def build_visual_tree(root_dir: Path, max_depth: int = 3, max_items_per_dir: int = 20, max_total_lines: int = 90) -> str:
    """Genera una rappresentazione ASCII ad albero bounded delle directory e dei file sorgente principali."""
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
                lines.append(f"{prefix}└── … [ulteriori file omessi per brevità]")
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
            lines.append(f"{prefix}└── … ({len(filtered) - max_items_per_dir} altri elementi)")

    walk(root_dir)
    return "\n".join(lines)


def generate_repo_map_content(root_dir: Path) -> str:
    """Genera l'intero blocco Markdown compresso e bounded per la Repo Map."""
    buf = []
    buf.append("<!-- REPO_MAP_START -->")
    buf.append("## 🗺️ REPOSITORY MAP & AST SKELETON (Deterministic Cold-Start Context)")
    buf.append("> [!NOTE]")
    buf.append("> Questa mappa è generata in pre-flight per dare al Planner e ai sotto-agenti visibilità istantanea")
    buf.append("> dell'alberatura e delle firme AST pubbliche con numeri di riga esatti (`L<riga>`),")
    buf.append("> azzerando round-trip esplorativi (`ls`/`glob`) e preservando la KV-Cache di `llama-server`.\n")

    buf.append("### 🌳 Alberatura del Progetto")
    buf.append("```text")
    buf.append(build_visual_tree(root_dir, max_depth=3, max_items_per_dir=20, max_total_lines=80))
    buf.append("```\n")

    buf.append("### 🧬 Firme AST & Coordinate Simboli (`File -> [L<riga>] Definizione`)")
    
    # Raccogli tutti i sorgenti rilevanti
    candidates = []
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith(".")]
        for file in files:
            p = Path(root) / file
            if p.suffix.lower() in (".java", ".kt", ".py", ".ts", ".tsx", ".js", ".go"):
                candidates.append(p)
                
    candidates.sort()

    # Prioritize main source files over test files if repository has many files
    main_files = [f for f in candidates if not any(t in str(f).lower() for t in ("/test", "/tests", ".test.", ".spec.", "_test."))]
    test_files = [f for f in candidates if f not in main_files]
    prioritized = main_files + test_files

    # Bounded file count
    max_files = 45
    selected_files = prioritized[:max_files]

    current_module = ""
    for file_path in selected_files:
        try:
            rel_path = file_path.relative_to(root_dir)
        except ValueError:
            rel_path = file_path
        symbols = extract_file_symbols(file_path)
        if not symbols:
            continue
            
        parts = rel_path.parts
        module_name = "/".join(parts[:2]) if len(parts) >= 2 else str(rel_path.parent)
        if module_name != current_module:
            current_module = module_name
            buf.append(f"\n#### 📦 `{current_module}`")

        buf.append(f"📄 **`{rel_path}`**")
        # Cap symbols per file to 10
        for lno, kind, sig in symbols[:10]:
            buf.append(f"- `L{lno:<4}` `{sig}`")
        if len(symbols) > 10:
            buf.append(f"- `…` ({len(symbols) - 10} ulteriori simboli)")
        buf.append("")

    if len(prioritized) > max_files:
        buf.append(f"\n… [{len(prioritized) - max_files} ulteriori file sorgente omessi per preservare la finestra di contesto]")

    buf.append("<!-- REPO_MAP_END -->\n")
    return safe_truncate_lines("\n".join(buf), max_chars=11000)


def update_guidelines_file(guidelines_path: Path, repo_map_md: str, target_dir: Path):
    """Inietta o aggiorna atomicamente la sezione REPO_MAP dentro PROJECT_GUIDELINES.md eliminando
    totalmente blocchi precedenti (zero sovrapposizioni) e salva anche REPO_MAP.md standalone."""
    
    # 1. Salva sempre il file dedicato REPO_MAP.md nella radice del progetto
    repo_map_standalone = target_dir / "REPO_MAP.md"
    try:
        repo_map_standalone.write_text(repo_map_md.strip() + "\n", encoding="utf-8")
        print(f"✓ File dedicato REPO_MAP.md aggiornato in: {repo_map_standalone}")
    except Exception as e:
        print(f"⚠ Avviso: Impossibile scrivere REPO_MAP.md ({e})", file=sys.stderr)

    # 2. Aggiorna PROJECT_GUIDELINES.md rimuovendo qualsiasi blocco REPO_MAP precedente
    if guidelines_path.exists():
        existing_text = guidelines_path.read_text(encoding="utf-8", errors="replace")
    else:
        existing_text = f"# Project Guidelines\n\n"

    start_tag = "<!-- REPO_MAP_START -->"
    end_tag = "<!-- REPO_MAP_END -->"

    # Rimuovi TUTTE le occorrenze precedenti del blocco per evitare duplicati o accumuli
    clean_pattern = re.compile(rf"\s*{re.escape(start_tag)}.*?{re.escape(end_tag)}\s*", re.DOTALL)
    cleaned_text = clean_pattern.sub("\n\n", existing_text).strip()

    # Inserisci il nuovo blocco subito dopo l'intestazione H1 iniziale (# Titolo)
    lines = cleaned_text.splitlines()
    insert_idx = 0
    for i, l in enumerate(lines):
        if l.startswith("# "):
            insert_idx = i + 1
            break

    pre = "\n".join(lines[:insert_idx]).strip()
    post = "\n".join(lines[insert_idx:]).strip()

    parts = []
    if pre:
        parts.append(pre)
    parts.append(repo_map_md.strip())
    if post:
        parts.append(post)

    final_text = "\n\n".join(parts).strip() + "\n"
    guidelines_path.write_text(final_text, encoding="utf-8")
    print(f"✓ Repo Map aggiornata senza sovrapposizioni in: {guidelines_path}")


def main():
    parser = argparse.ArgumentParser(description="Generatore ultraleggero di Repo Map per Little-Coder / LLM locali.")
    parser.add_argument("--target-dir", "-t", default=".", help="Directory radice del progetto da analizzare (default: .)")
    parser.add_argument("--output", "-o", default=None, help="File di output Markdown (default: PROJECT_GUIDELINES.md nel target-dir)")
    parser.add_argument("--stdout", action="store_true", help="Stampa il risultato su standard output invece di scrivere su file")
    
    args = parser.parse_args()
    target_dir = Path(args.target_dir).resolve()
    
    if not target_dir.exists():
        print(f"❌ Errore: Directory {target_dir} non trovata.", file=sys.stderr)
        sys.exit(1)

    print(f"🔍 Scansione repository e generazione firme AST su: {target_dir}")
    repo_map_content = generate_repo_map_content(target_dir)

    if args.stdout:
        print(repo_map_content)
        return

    output_path = Path(args.output).resolve() if args.output else target_dir / "PROJECT_GUIDELINES.md"
    update_guidelines_file(output_path, repo_map_content, target_dir)


if __name__ == "__main__":
    main()
