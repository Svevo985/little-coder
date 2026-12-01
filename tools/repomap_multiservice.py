#!/usr/bin/env python3
"""
repomap_multiservice.py - Deterministic Multi-Microservice RepoMap Generator
Specialized for Java (Spring Boot) and Angular (TypeScript), with graceful generic fallback.
Extracts symbols, REST endpoints, DTO fields, Angular components, routes,
and data-testid attributes into a compact (<2500 tokens) prompt-injectable map.
Zero LLM calls, 100% deterministic, instant execution.
"""

import os
import re
import sys
import json
from pathlib import Path
from typing import Dict, List, Set, Any

IGNORED_DIRS = {
    ".git", ".idea", ".vscode", "target", "build", "node_modules", "dist",
    ".gradle", ".mvn", "__pycache__", ".pytest_cache", ".system_generated",
    ".settings", "bin", "out", "obj", ".little-coder", ".pi", "coverage", ".venv", "venv"
}

# --- Java Spring Regexes ---
RE_SPRING_CLASS = re.compile(
    r'@(?:RestController|Controller|Service|Repository|Entity|Configuration|Component)(?:\([^)]*\))?\s*'
    r'(?:@(?:RequestMapping|Table)[^)]*\)\s*)*'
    r'(?:public|protected|default)?\s*(?:abstract\s+)?(class|interface|record)\s+([A-Za-z0-9_]+)',
    re.MULTILINE
)
RE_MAPPING_CLASS = re.compile(
    r'@RequestMapping\s*\(\s*(?:value\s*=\s*)?["\']([^"\']+)["\']',
    re.IGNORECASE
)
RE_ENDPOINT_METHOD = re.compile(
    r'@(GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping)\s*'
    r'(?:\(\s*(?:value\s*=\s*)?["\']?([^"\'\),]+)["\']?[^\)]*\))?\s*'
    r'(?:@\w+(?:\([^)]*\))?\s*)*'
    r'(?:public|protected)?\s*([A-Za-z0-9_<>\[\],\s]+)\s+([A-Za-z0-9_]+)\s*\((.*?)\)',
    re.DOTALL
)
RE_DTO_FIELD = re.compile(
    r'^\s*(?:private|public|protected)\s+(?!static|final\s+static)([A-Za-z0-9_<>\[\],\s]+)\s+([A-Za-z0-9_]+)\s*;',
    re.MULTILINE
)

# --- Angular Regexes ---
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


def safe_truncate_lines(text: str, max_chars: int = 8000) -> str:
    """Safely truncates markdown output at a newline boundary to avoid broken tags/lines."""
    if len(text) <= max_chars:
        return text
    idx = text.rfind("\n", 0, max_chars)
    if idx > 0:
        return text[:idx] + f"\n\n… [Output bounded to {max_chars} chars to protect context window]"
    return text[:max_chars] + "\n… [Truncated]"


def scan_repository(root_dir: str) -> Dict[str, Any]:
    root = Path(root_dir).resolve()
    modules: Dict[str, Dict[str, Any]] = {}
    
    # Identify Java Maven/Gradle and Angular modules
    for p in root.rglob("*"):
        if any(ign in p.parts for ign in IGNORED_DIRS):
            continue
        if p.name == "pom.xml" or p.name in ("build.gradle", "build.gradle.kts"):
            mod_dir = str(p.parent.relative_to(root)) or "."
            if mod_dir not in modules:
                modules[mod_dir] = {"type": "java-spring", "endpoints": [], "entities": [], "services": [], "dtos": []}
        elif p.name == "angular.json" or (p.name == "package.json" and "angular" in p.read_text(errors="ignore").lower()):
            mod_dir = str(p.parent.relative_to(root)) or "."
            if mod_dir not in modules:
                modules[mod_dir] = {"type": "angular", "components": [], "services": [], "routes": [], "test_ids": set()}

    if not modules:
        # Fallback to generic project
        generic_files = []
        for p in root.iterdir():
            if p.name not in IGNORED_DIRS and not p.name.startswith("."):
                generic_files.append(p.name + ("/" if p.is_dir() else ""))
        modules["."] = {"type": "generic", "files": sorted(generic_files)[:25]}

    # Extract details
    for mod_dir, info in modules.items():
        mod_path = root / mod_dir if mod_dir != "." else root
        if info["type"] == "java-spring":
            _scan_java_module(mod_path, root, info)
        elif info["type"] == "angular":
            _scan_angular_module(mod_path, root, info)

    return {"root": str(root), "modules": modules}


def _scan_java_module(mod_path: Path, root: Path, info: Dict[str, Any]):
    for jf in mod_path.rglob("*.java"):
        if any(ign in jf.parts for ign in IGNORED_DIRS) or "src/test" in str(jf):
            continue
        try:
            content = jf.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        
        rel_path = str(jf.relative_to(root))
        
        # Check class annotations
        if "@RestController" in content or "@Controller" in content:
            class_prefix = ""
            m_pre = RE_MAPPING_CLASS.search(content)
            if m_pre:
                class_prefix = m_pre.group(1).rstrip("/")
            for m in RE_ENDPOINT_METHOD.finditer(content):
                verb = m.group(1).replace("Mapping", "").upper()
                if verb == "": verb = "ALL"
                sub_path = (m.group(2) or "").strip()
                if sub_path and not sub_path.startswith("/"):
                    sub_path = "/" + sub_path
                full_path = f"{class_prefix}{sub_path}" or "/"
                ret_type = m.group(3).strip()
                method_name = m.group(4).strip()
                params = " ".join(m.group(5).split())
                info["endpoints"].append({
                    "file": rel_path,
                    "verb": verb,
                    "path": full_path,
                    "method": f"{method_name}({params}) -> {ret_type}"
                })
        elif "@Service" in content or "@Repository" in content:
            for m in re.finditer(r'(?:public|default)?\s*(?:class|interface)\s+([A-Za-z0-9_]+)', content):
                info["services"].append({"file": rel_path, "name": m.group(1)})
        elif "@Entity" in content:
            for m in re.finditer(r'(?:public)?\s*class\s+([A-Za-z0-9_]+)', content):
                info["entities"].append({"file": rel_path, "name": m.group(1)})
        elif "DTO" in jf.name or "Request" in jf.name or "Response" in jf.name or "record" in content:
            fields = []
            for f in RE_DTO_FIELD.finditer(content):
                fields.append(f"{f.group(2)}: {f.group(1).strip()}")
            info["dtos"].append({"file": rel_path, "name": jf.stem, "fields": fields[:8]})


def _scan_angular_module(mod_path: Path, root: Path, info: Dict[str, Any]):
    # Scan TS files
    for tf in mod_path.rglob("*.ts"):
        if any(ign in tf.parts for ign in IGNORED_DIRS) or ".spec.ts" in tf.name:
            continue
        try:
            content = tf.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        rel_path = str(tf.relative_to(root))
        
        # Component
        for m in RE_NG_COMPONENT.finditer(content):
            info["components"].append({"file": rel_path, "name": m.group(2), "selector": m.group(1)})
        
        # Service & HTTP calls
        if "@Injectable" in content:
            calls = []
            for h in RE_HTTP_CALL.finditer(content):
                verb = h.group(1).upper()
                url = h.group(3)
                calls.append(f"{verb} {url}")
            info["services"].append({"file": rel_path, "name": tf.stem, "calls": calls[:6]})
            
        # Routes
        for r in RE_NG_ROUTE.finditer(content):
            r_path = r.group(1)
            target = r.group(2) or r.group(3) or "Lazy"
            info["routes"].append(f"/{r_path} -> {target.strip()}")

    # Scan HTML for data-testid
    for hf in mod_path.rglob("*.html"):
        if any(ign in hf.parts for ign in IGNORED_DIRS):
            continue
        try:
            content = hf.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for tid in RE_DATA_TESTID.findall(content):
            info["test_ids"].add(tid)


def format_repomap_markdown(scan_res: Dict[str, Any]) -> str:
    lines = [
        "### 🗺️ DETERMINISTIC REPO MAP (Multi-Service Java + Angular)",
        "Zero-turn knowledge map for the Planner. Use these exact signatures and selectors in Blackboard artifacts.\n"
    ]
    
    for mod_dir, info in scan_res.get("modules", {}).items():
        mtype = info.get("type", "generic")
        lines.append(f"#### 📦 Module: `{mod_dir}` ({mtype})")
        
        if mtype == "java-spring":
            endpoints = info.get("endpoints", [])
            if endpoints:
                lines.append("**REST Endpoints:**")
                for ep in endpoints[:15]:
                    lines.append(f"- `[{ep['verb']}] {ep['path']}` -> `{ep['method']}` (`{ep['file']}`)")
            
            entities = info.get("entities", [])
            if entities:
                lines.append(f"**Entities:** {', '.join(e['name'] for e in entities[:10])}")
                
            services = info.get("services", [])
            if services:
                lines.append(f"**Services:** {', '.join(s['name'] for s in services[:10])}")
                
            dtos = info.get("dtos", [])
            if dtos:
                lines.append("**DTOs / Records:**")
                for d in dtos[:8]:
                    fields_str = ", ".join(d["fields"]) if d["fields"] else "no fields"
                    lines.append(f"- `{d['name']}`: {{{fields_str}}}")
                    
        elif mtype == "angular":
            routes = info.get("routes", [])
            if routes:
                lines.append(f"**Routes:** {', '.join(routes[:8])}")
            
            components = info.get("components", [])
            if components:
                lines.append("**Components:**")
                for c in components[:10]:
                    lines.append(f"- `<{c['selector']}>` -> `{c['name']}` (`{c['file']}`)")
                    
            services = info.get("services", [])
            if services:
                lines.append("**HTTP Services:**")
                for s in services[:8]:
                    calls_str = f" ({', '.join(s['calls'])})" if s["calls"] else ""
                    lines.append(f"- `{s['name']}`{calls_str}")
                    
            test_ids = sorted(list(info.get("test_ids", set())))
            if test_ids:
                lines.append(f"**UI Selectors (`data-testid`):** {', '.join(f'`{t}`' for t in test_ids[:20])}")

        elif mtype == "generic":
            files = info.get("files", [])
            if files:
                lines.append(f"**Top Elements:** {', '.join(f'`{f}`' for f in files)}")
        
        lines.append("")
        
    return safe_truncate_lines("\n".join(lines), max_chars=8000)


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    res = scan_repository(root)
    md = format_repomap_markdown(res)
    print(md)


if __name__ == "__main__":
    main()
