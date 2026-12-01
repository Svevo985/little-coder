#!/usr/bin/env bash
# -*- coding: utf-8 -*-
""":"
exec python3 "$0" "$@"
":"""
# ==============================================================================
# little_coder_gui.py
# Centro di Controllo Grafico per Little-Coder & LLM Inference Backend (Locale / Remoto)
# Supporta inferenza locale sullo stesso PC (localhost) o inferenza remota su server di rete
# ==============================================================================

import os
import sys
import glob
import json
import time
import shutil
import socket
import signal
import queue
import re
import http.client
import urllib.request
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

HOME = os.path.expanduser("~")
if HOME == "/root" and os.path.exists("/home/user"):
    HOME = "/home/user"

# Directory radice del repository Little-Coder
REPO_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_LLAMA_SERVER = (
    os.environ.get("LLAMA_SERVER_BIN") or
    os.path.join(HOME, "Documenti/llama.cpp-upstream/build-rocm/bin/llama-server")
)
if not os.path.exists(DEFAULT_LLAMA_SERVER):
    for cand in [
        os.path.join(HOME, "Documenti/llama.cpp-inkling-baseline/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llama.cpp-3-esperimenti-rnd/milpster-llama.cpp-mi50/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llama.cpp-2-stabile-ottimizzata/milpster-llama.cpp-mi50/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llama.cpp-1-baseline/build-rocm/bin/llama-server"),
    ]:
        if os.path.exists(cand):
            DEFAULT_LLAMA_SERVER = cand
            break
LOG_DIR = os.path.join(HOME, "llm-logs")
MODELS_DIR = os.path.join(HOME, ".lmstudio/models")
CONFIG_PATH = os.path.join(HOME, ".config/little-coder/models.json")
LAST_CONFIG_PATH = os.path.join(HOME, ".config/little-coder/last_gui_config.json")
RAG_REGISTRY_PATH = os.path.join(HOME, ".config/little-coder/rag_registry.json")
NODE_BIN_DIR = os.path.join(HOME, ".nvm/versions/node/v24.17.0/bin")

# ======================================================================
# FILTRI DOCUMENTALI PER LA KNOWLEDGE BASE RAG
# MOTIVAZIONE ARCHITETTURALE:
# La Knowledge Base RAG deve contenere ESCLUSIVAMENTE documenti di progetto
# (PDF, Markdown, Word, Excel, PowerPoint, TXT, immagini diagrammi),
# escludendo categoricamente sorgenti (.py, .java, .ts, .js, ecc.) e file di build.
# Questo garantisce che l'indice vettoriale FTS5 + Embeddings sia focalizzato
# sui requisiti di business e specifiche senza inquinare la memoria del modello.
# ======================================================================
RAG_DOCUMENT_EXTENSIONS = {
    # Documenti PDF
    ".pdf",
    # Documentazione tecnica Markdown
    ".md", ".markdown",
    # Documenti Microsoft Word & OpenDocument Text
    ".docx", ".doc", ".odt", ".rtf",
    # Fogli di calcolo Excel & tabelle dati
    ".xlsx", ".xls", ".csv", ".ods",
    # Presentazioni PowerPoint
    ".pptx", ".ppt", ".odp",
    # Testo semplice & note tecniche
    ".txt",
    # Schemi grafici, diagrammi architetturali e immagini (OCR)
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"
}

RAG_EXCLUDED_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "target", "build", "dist",
    "bin", "obj", "out", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".idea", ".vscode", ".venv", "venv", "env", ".env", ".pi",
    ".mvn", ".gradle", "coverage", ".next", ".nuxt", "vendor"
}

RAG_CODE_EXTENSIONS = {
    ".py", ".pyc", ".pyo", ".pyd", ".ipynb",
    ".java", ".class", ".jar", ".war",
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rs", ".php", ".rb", ".swift", ".kt",
    ".sh", ".bash", ".bat", ".cmd", ".ps1",
    ".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".properties",
    ".html", ".css", ".scss", ".sass", ".less",
    ".sql", ".log", ".lock", ".map", ".exe", ".dll", ".so"
}

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)

# ==============================================================================
# SCRIPT E MODELLI LLM PRECONFIGURATI SUL SERVER GPU REMOTO (AMD MI50 32GB)
# Cartella Remota: /home/user/Scrivania/Ai
# ARCHITETTURA DELLE PORTE:
# - Modello Primario Qwen 3.8 27B Q4_0 + MTP: Porta 8085 (256k contesto su MI50)
# - Modello Memoria LFM3 1.7B Q8_0: Porta 8090 (Compattatore GPU su MI50)
# - Tutti gli altri modelli LLM singoli: Porta 8085
# ==============================================================================
DEFAULT_SERVER_AI_SCRIPTS = [
    # Configurazione Dual Server 110k (KAT 35B Q6_K su :8085 + Compattatore Memoria LFM3 su :8090).
    # Architettura: Permette l'esecuzione simultanea sulla GPU AMD MI50 (32GB HBM2) allocando ~27.2GB per KAT 35B
    # e ~1.1GB per LFM3 1.7B memoria (totale ~28.3GB / 32GB con ~3.7GB di headroom di sicurezza).
    {
        "name": "Avvia Qwen 3.8 KAT 35B Coder Q6_K (110k Dual + Memoria :8090)",
        "script": "/home/user/Scrivania/Ai/run_qwen38_kat_35b_q6_k.sh",
        "desktop": "Avvia_Qwen38_KAT_35B_Q6_110K.desktop",
        "role": "primary",
        "default_port": "8085",
        "memory_port": "8090",
        "default_params": {
            "ctx": "110000",
            "out": "-1",
            "reasoning": "2500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Qwen 3.8 KAT 35B Coder Q6_K (:8085 - 110k Ctx) + LFM3 1.7B Memoria (:8090 - 110k Ctx)"
    },
    # Configurazione Monolitica Speculativa 110k (KAT 35B Q6_K con Qwen 3.5 2B Drafter integrato).
    # Architettura: Include già internamente il drafter speculativo (occupando 30.4GB su 32GB).
    # Essendo un modello monolitico ad alta VRAM, opera in modalità standalone disattivando la porta memoria :8090
    # per prevenire Out-Of-Memory (OOM) sul bus VRAM della scheda.
    {
        "name": "Avvia Qwen 3.8 KAT 35B Speculative (110k / MI50 Spec2B)",
        "script": "/home/user/Scrivania/Ai/run_qwen38_kat_35b_speculative_110k.sh",
        "desktop": "Avvia_Qwen38_KAT_35B_Spec110K.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "110000",
            "out": "-1",
            "reasoning": "2500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Qwen 3.8 KAT 35B Coder Q6_K + Qwen3.5-2B Speculative Monolitico (:8085 - 110k Ctx)"
    },
    {
        "name": "Avvia Qwen 3.8 KAT 35B Coder Q6_K (131k / MI50 Champion)",
        "script": "/home/user/Scrivania/Ai/run_qwen38_kat_35b_q6_k.sh",
        "desktop": "Avvia_Qwen38_KAT_35B_Q6.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "131072",
            "out": "-1",
            "reasoning": "2500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Qwen 3.8 KAT 35B Coder Q6_K (:8085 - 131k Ctx Champion)"
    },
    {
        "name": "Avvia Qwen 3.8 KAT 35B Coder Q5_K_M (131k / MI50 Champion)",
        "script": "/home/user/Scrivania/Ai/run_qwen38_kat_35b.sh",
        "desktop": "Avvia_Qwen38_KAT_35B.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "131072",
            "out": "-1",
            "reasoning": "2500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Qwen 3.8 KAT 35B Coder Q5_K_M (:8085 - 131k Ctx Champion)"
    },
    {
        "name": "Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)",
        "script": "/home/user/Scrivania/Ai/run_qwen3.8-27-q4.sh",
        "desktop": "Avvia_Qwen38_27B.desktop",
        "role": "primary",
        "default_port": "8085",
        "memory_port": "8090",
        "default_params": {
            "ctx": "262144",
            "out": "-1",
            "reasoning": "1500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": True,
        },
        "description": "Qwen 3.8 27B Q4_0 MTP 256k (:8085) + LFM3 1.7B Memoria (:8090)"
    },
    {
        "name": "Avvia Qwen3.8-27-Q4",
        "script": "/home/user/Scrivania/Ai/run_qwen3.8-27-q4.sh",
        "desktop": "Avvia_Qwen38_27B.desktop",
        "role": "primary",
        "default_port": "8085",
        "memory_port": "8090",
        "default_params": {
            "ctx": "262144",
            "out": "-1",
            "reasoning": "1500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": True,
        },
        "description": "Qwen 3.8 27B Q4_0 MTP 256k (:8085) + LFM3 1.7B Memoria (:8090)"
    },
    {
        "name": "Avvia LFM3 1.7B Memoria (GPU MI50 :8090)",
        "script": "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh",
        "desktop": "Avvia LFM3 1.7B Memoria.desktop",
        "role": "memory",
        "default_port": "8090",
        "memory_port": "",
        "default_params": {
            "ctx": "131072",
            "out": "-1",
            "reasoning": "1000",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8090",
            "flash": True,
            "q4_kv": True,
        },
        "description": "LFM3 1.7B Q8_0 Compattatore Memoria GPU (:8090 - Contesto Dinamico)"
    },
    {
        "name": "Avvia Strata Qwen Coder (128k / MI50)",
        "script": "/home/user/Scrivania/Ai/run_qwen38_flash_next_coder.sh",
        "desktop": "Avvia_Strata_Qwen_Coder.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "131072",
            "out": "-1",
            "reasoning": "2500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Strata Qwen 3.8 Flash Next Coder (:8085 - 128k Ctx)"
    },
    {
        "name": "Avvia Ornith 1.5 35B A3B (254k / MI50)",
        "script": "/home/user/Scrivania/Ai/run_ornith15_35b.sh",
        "desktop": "Avvia_Ornith_15_35B.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "254000",
            "out": "-1",
            "reasoning": "2000",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Ornith 1.5 35B A3B (:8085 - 254k Ctx Full VRAM)"
    },
    {
        "name": "Avvia LFM 2.5 24B (256k FP16 / MI50)",
        "script": "/home/user/Scrivania/Ai/run_lfm25_24b.sh",
        "desktop": "Avvia_LFM25_24B.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "262144",
            "out": "-1",
            "reasoning": "1500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": False,
        },
        "description": "Liquid AI LFM 2.5 24B A2B (:8085 - 256k Ctx)"
    },
    {
        "name": "Avvia Spark 4B Q8 (256k Ctx - MI50)",
        "script": "/home/user/Scrivania/Ai/run_Spark-X2.5-4B-Q8.sh",
        "desktop": "Avvia Spark 4B Q8 (256k Ctx - MI50).desktop",
        "role": "memory",
        "default_port": "8086",
        "memory_port": "",
        "default_params": {
            "ctx": "256000",
            "out": "-1",
            "reasoning": "1500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8086",
            "flash": True,
            "q4_kv": True,
        },
        "description": "Spark-X2.5-4B-Q8 Server Memoria (:8086 - 256k Ctx su MI50)"
    },
    {
        "name": "Avvia Spark 4B BF16 (1M Ctx / MI50)",
        "script": "/home/user/Scrivania/Ai/run_Spark-X2.5-4B-bf16.sh",
        "desktop": "Avvia_Spark_4B_BF16_MI50_1M.desktop",
        "role": "standalone",
        "default_port": "8085",
        "memory_port": "",
        "default_params": {
            "ctx": "1048576",
            "out": "-1",
            "reasoning": "1500",
            "ngl": "99",
            "cpu_moe": "0",
            "port": "8085",
            "flash": True,
            "q4_kv": True,
        },
        "description": "Spark-X2.5-4B-BF16 1M Contesto (:8085)"
    }
]

# Try importing manager daemon
try:
    sys.path.insert(0, os.path.join(HOME, "llm-servers"))
    sys.path.insert(0, os.path.join(HOME, "local-ai/src/little-coder/tools/server"))
    sys.path.insert(0, os.path.join(REPO_DIR, "tools/server"))
    import llm_server_manager
    HAVE_MANAGER = True
except Exception:
    HAVE_MANAGER = False

# Importazione modulo RAG Ibrido (BM25 FTS5 + Dense Embeddings)
try:
    sys.path.insert(0, os.path.join(REPO_DIR, "tools"))
    import rag_engine
    HAVE_RAG_ENGINE = True
except Exception:
    HAVE_RAG_ENGINE = False

def safe_log(msg: str):
    """Scrive messaggi informativi o di errore in modo sicuro, verificando la presenza di sys.stderr.
    In Windows, quando l'applicazione viene lanciata tramite pythonw.exe (senza finestra console associata),
    sys.stderr e sys.stdout sono impostati a None: invocare write() direttamente causerebbe un AttributeError fatale."""
    try:
        if sys.stderr is not None:
            sys.stderr.write(f"{msg}\n")
            sys.stderr.flush()
    except Exception:
        pass

def get_default_host():
    """Restituisce l'host di default (localhost 127.0.0.1) per l'inferenza LLM."""
    return "127.0.0.1"

def get_valid_node_executable():
    """Individua l'eseguibile Node.js che soddisfa il requisito di versione >= 22.19.0.
    In ambiente Windows possono essere presenti molteplici installazioni (es. in Program Files e in AppData\\Local\\NodeJS).
    Questa scansione preventiva garantisce che Little-Coder utilizzi sempre la versione più recente idonea."""
    candidates = []
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.append(os.path.join(local_app, "NodeJS", "node.exe"))
            candidates.append(os.path.join(local_app, "Programs", "node", "node.exe"))
        user_profile = os.environ.get("USERPROFILE", "")
        if user_profile:
            candidates.append(os.path.join(user_profile, "AppData", "Local", "NodeJS", "node.exe"))
            candidates.append(os.path.join(user_profile, "AppData", "Roaming", "nvm", "current", "node.exe"))
        prog_files = os.environ.get("ProgramFiles", "C:\\Program Files")
        candidates.append(os.path.join(prog_files, "nodejs", "node.exe"))
        prog_files_x86 = os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")
        candidates.append(os.path.join(prog_files_x86, "nodejs", "node.exe"))

    which_node = shutil.which("node")
    if which_node and which_node not in candidates:
        candidates.append(which_node)

    valid_cand = None
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    for cand in candidates:
        if cand and os.path.isfile(cand):
            try:
                out = subprocess.check_output([cand, "-v"], stderr=subprocess.DEVNULL, timeout=2, creationflags=flags).decode().strip()
                ver_clean = out.lstrip("v")
                parts = [int(p) for p in ver_clean.split(".") if p.isdigit()]
                if len(parts) >= 2:
                    if parts[0] > 22 or (parts[0] == 22 and parts[1] >= 19):
                        return cand
                    if valid_cand is None:
                        valid_cand = cand
            except Exception:
                pass

    return valid_cand or "node"

def find_gguf_models():
    search_dirs = [
        MODELS_DIR,
        os.path.join(HOME, "Documenti"),
        os.path.join(HOME, "local-ai"),
        os.path.join(HOME, "models"),
        os.path.join(HOME, "strata-mi50/Strata-data/models")
    ]
    seen = set()
    found = []
    for d in search_dirs:
        if not os.path.exists(d):
            continue
        for root, _, files in os.walk(d, followlinks=True):
            for f in files:
                if f.endswith(".gguf") and not any(x in f.lower() for x in ["vocab", "draft", "drafter", "embed"]):
                    # Se il modello è diviso in più shard, mostra solo lo shard 1 principale (-00001-of-)
                    if "-of-" in f and not ("-00001-of-" in f or "-00000-of-" in f):
                        continue
                    full = os.path.join(root, f)
                    if not os.path.isfile(full):
                        continue
                    try:
                        real_p = os.path.realpath(full)
                        if real_p not in seen:
                            seen.add(real_p)
                            size_gb = round(os.path.getsize(full) / (1024**3), 1)
                            found.append({
                                "name": f,
                                "path": full,
                                "size": f"{size_gb} GB",
                                "display": f"{f} ({size_gb} GB)"
                            })
                    except (OSError, FileNotFoundError):
                        continue
    found.sort(key=lambda x: x["name"])
    return found

def prepare_project_skill(context_file_path: str, work_dir: str) -> str:
    """Prepara ed esporta il documento di contesto fornito dall'utente come Skill standard per Little-Coder.
    Genera la cartella .pi/skills/project-context/ all'interno del workspace selezionato con il file SKILL.md.
    Se il documento .md non possiede il frontmatter YAML per Agent Skills, lo integra automaticamente
    con metadati chiari (nome conforme al pattern [a-z0-9-] e descrizione standard di conformità), consentendo al modello
    sia di disporre del contesto generale sia delle linee guida architetturali di implementazione.
    Restituisce il percorso assoluto del file SKILL.md generato."""
    if not context_file_path or not os.path.isfile(context_file_path):
        return ""

    try:
        import re
        with open(context_file_path, "r", encoding="utf-8", errors="ignore") as src:
            content = src.read()

        stripped = content.strip()
        has_frontmatter = stripped.startswith("---") and "\n---" in stripped[3:]

        # MOTIVAZIONE ARCHITETTURALE: little-coder (e pi runtime) impone la validazione rigida:
        # 'name contains invalid characters (must be lowercase a-z, 0-9, hyphens only)'.
        # Qualsiasi carattere diverso (come underscore '_' o maiuscole) manda la skill in conflitto.
        stem = os.path.splitext(os.path.basename(context_file_path))[0]
        clean_name = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "project-context"

        if not has_frontmatter:
            frontmatter = (
                f"---\n"
                f"name: {clean_name}\n"
                f"description: \"Contesto generale di progetto, architettura e linee guida per mantenere lo standard di implementazione\"\n"
                f"---\n\n"
            )
            skill_content = frontmatter + content
        else:
            # Se ha già un frontmatter, sanitizziamo il campo 'name:' per garantire conformità al pattern [a-z0-9-]
            parts = stripped.split("---", 2)
            fm_text = parts[1] if len(parts) > 1 else ""
            body_text = parts[2] if len(parts) > 2 else stripped
            if re.search(r"^name:\s*.+$", fm_text, flags=re.MULTILINE):
                # Sostituiamo il valore di name con uno sanitizzato privo di underscore
                def _sanitize_name_line(m):
                    orig_val = m.group(1).strip().strip('"\'')
                    sanitized_val = re.sub(r"[^a-z0-9]+", "-", orig_val.lower()).strip("-") or clean_name
                    return f"name: {sanitized_val}"
                fm_text = re.sub(r"^name:\s*(.+)$", _sanitize_name_line, fm_text, flags=re.MULTILINE)
            else:
                fm_text = f"name: {clean_name}\n" + fm_text.lstrip()

            skill_content = f"---\n{fm_text.strip()}\n---\n\n{body_text.lstrip()}"

        skill_dir = os.path.join(work_dir, ".pi", "skills", "project-context")
        os.makedirs(skill_dir, exist_ok=True)
        skill_file = os.path.join(skill_dir, "SKILL.md")
        with open(skill_file, "w", encoding="utf-8") as dst:
            dst.write(skill_content)

        return os.path.abspath(skill_file)
    except Exception as e:
        safe_log(f"[WARN] Impossibile preparare la skill dal file {context_file_path}: {e}")
        return os.path.abspath(context_file_path)


def extract_text_for_rag(file_path: str) -> str:
    """Estrae testo da file Markdown, SQL, TXT, Java, JSON, PDF, DOCX, Excel, PPTX o immagini per l'indicizzazione RAG in Little-Coder."""
    if not file_path or not os.path.isfile(file_path):
        return ""
    if HAVE_RAG_ENGINE:
        try:
            return rag_engine.extract_file_text(file_path)
        except Exception as e:
            safe_log(f"[WARN] Impossibile estrarre testo RAG da {file_path}: {e}")
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext in [".md", ".txt", ".sql", ".json", ".java", ".py", ".ts", ".js", ".xml", ".yaml", ".yml", ".html", ".css"]:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        elif ext == ".pdf":
            import fitz
            doc = fitz.open(file_path)
            txt = "\n".join(page.get_text() for page in doc)
            return txt
        elif ext == ".docx":
            import docx
            doc = docx.Document(file_path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as e:
        safe_log(f"[WARN] Impossibile estrarre testo RAG da {file_path}: {e}")
    return ""


def parse_context_size(raw_val, default=32768) -> int:
    """
    MOTIVAZIONE ARCHITETTURALE: Interpreta valori di contesto inseriti dall'utente o da combobox,
    supportando formati come '256k', '512k', '132k', '128k', '64k', '256', '512', '132', '128', '262144 (256k)' o numeri interi puri.
    """
    if raw_val is None:
        return default
    s = str(raw_val).strip().lower()
    if not s:
        return default
    # Se presente parentesi (es. '262144 (256k)' o '135168 (132k)'), estrai solo il primo token numerico
    s = s.split()[0].replace(",", "").replace(".", "")
    # MOTIVAZIONE: Riconosce suffissi 'm' (milioni di token) e 'k' (migliaia) oltre agli interi puri
    if s.endswith("m"):
        try:
            return int(float(s[:-1].strip()) * 1024 * 1024)
        except Exception:
            return default
    if s.endswith("k"):
        try:
            return int(float(s[:-1].strip()) * 1024)
        except Exception:
            return default
    try:
        val = int(s)
        # Se l'utente scrive '64', '128', '132', '256', '512' o '1024' intende le migliaia di token
        if val in (64, 128, 132, 256, 512, 1024):
            return val * 1024
        return val
    except Exception:
        return default


def parse_max_out(raw_val, default=8192) -> int:
    """
    MOTIVAZIONE ARCHITETTURALE: Supporta -1 per consentire output illimitato (nessun limite di token generati)
    in conformità con lo standard OpenAI Completions e llama-server.
    """
    if raw_val is None:
        return default
    s = str(raw_val).strip().lower()
    if s in ("-1", "illimitato", "unlimited", "none", "inf"):
        return -1
    try:
        return int(s.split()[0])
    except Exception:
        return default


def sync_rag_knowledge_skill(documents: list, work_dir: str) -> str:
    """
    Compila tutti i documenti registrati nel RAG in una skill standard per Little-Coder.
    Genera il file .pi/skills/project-rag/SKILL.md all'interno del workspace selezionato.
    Questo garantisce che Qwen 3.8 27B e il Trio Workflow abbiano cognizione di causa immediata
    su standard architetturali, tabelle Oracle DBA, convenzioni e regole di business.
    """
    if not documents or not work_dir or not os.path.isdir(work_dir):
        return ""

    try:
        sections = []
        total_chars = 0
        valid_docs_count = 0

        for doc_info in documents:
            path = doc_info.get("path")
            if not path or not os.path.isfile(path):
                continue
            content = extract_text_for_rag(path)
            if not content.strip():
                continue

            fname = os.path.basename(path)
            sections.append(f"### 📄 Documento: `{fname}`\n*Percorso:* `{path}`\n\n```text\n{content.strip()}\n```\n")
            total_chars += len(content)
            valid_docs_count += 1

        if not sections:
            return ""

        frontmatter = (
            "---\n"
            "name: project-rag\n"
            "description: \"Knowledge Base RAG di progetto con documentazione tecnica, specifiche, schemi DB e linee guida\"\n"
            "---\n\n"
            "# 📚 Knowledge Base RAG & Contesto di Progetto\n\n"
            "> [!NOTE]\n"
            f"> Knowledge Base sincronizzata automaticamente dal Control Center Little-Coder: {valid_docs_count} documenti caricati ({total_chars:,} caratteri).\n\n"
        )

        skill_dir = os.path.join(work_dir, ".pi", "skills", "project-rag")
        os.makedirs(skill_dir, exist_ok=True)
        skill_file = os.path.join(skill_dir, "SKILL.md")
        with open(skill_file, "w", encoding="utf-8") as dst:
            dst.write(frontmatter + "\n".join(sections))

        safe_log(f"[INFO] Skill RAG generata con successo in {skill_file} ({valid_docs_count} documenti)")
        return os.path.abspath(skill_file)
    except Exception as e:
        safe_log(f"[WARN] Impossibile sincronizzare la skill RAG: {e}")
        return ""


class RemoteLogViewer(tk.Toplevel):
    """
    Finestra grafica per visualizzare in streaming continuo (NRT - Near Real-Time) i log di llama-server.
    Eliminata la dropdown manuale dei modelli: rileva in automatico tramite /api/status l'LLM attualmente in esecuzione
    sul server remoto e acquisisce sia il file di log attivo sia la telemetria live su porta target (/metrics).
    """
    def __init__(self, parent, server_ip):
        super().__init__(parent)
        self.parent = parent
        self.server_ip = server_ip
        self.title(f"Log LLM Server Remoto ({server_ip}) — Live Streaming NRT")
        self.geometry("980x680")
        self.minsize(750, 480)
        self.configure(bg="#1e1e2e")

        self.auto_refresh = tk.BooleanVar(value=True)
        self.is_running = True
        self.msg_queue = queue.Queue()

        # Header principale con badge dinamico e controlli NRT
        hdr = tk.Frame(self, bg="#181825", padx=12, pady=8)
        hdr.pack(fill="x")
        tk.Label(hdr, text=f"📋 Log Streaming llama-server ({server_ip})", font=("Segoe UI", 11, "bold"), fg="#89dceb", bg="#181825").pack(side="left")

        # MOTIVAZIONE: Badge informativo dinamico che sostituisce la dropdown manuale.
        # Mostra immediatamente il modello attualmente caricato in memoria e in esecuzione,
        # evitando confusioni con log storici obsoleti di modelli non attivi.
        self.badge_active = tk.Label(hdr, text="🔍 Rilevamento modello in corso...", font=("Segoe UI", 9, "bold"), fg="#f9e2af", bg="#313244", padx=10, pady=3, relief="ridge")
        self.badge_active.pack(side="left", padx=12)

        btn_box = tk.Frame(hdr, bg="#181825")
        btn_box.pack(side="right")

        tk.Checkbutton(btn_box, text="Auto-refresh (2s)", variable=self.auto_refresh,
                       bg="#181825", fg="#a6e3a1", selectcolor="#313244", font=("Segoe UI", 9, "bold")).pack(side="left", padx=8)

        ttk.Button(btn_box, text="🔄 Aggiorna Ora", command=self.fetch_logs_thread).pack(side="left", padx=4)
        ttk.Button(btn_box, text="Pulisci", command=lambda: self.txt.delete("1.0", tk.END)).pack(side="left", padx=4)

        # Barra di telemetria live per metriche di velocita (Prefill, Decode, Contesto, Speculative Decoding)
        telemetry_frame = tk.Frame(self, bg="#11111b", padx=12, pady=6, highlightthickness=1, highlightbackground="#313244")
        telemetry_frame.pack(fill="x")

        self.lbl_status = tk.Label(telemetry_frame, text="Stato: In attesa...", font=("Segoe UI", 9, "bold"), fg="#fab387", bg="#11111b")
        self.lbl_status.pack(side="left", padx=(0, 16))

        self.lbl_decode = tk.Label(telemetry_frame, text="⚡ Decode: -- t/s", font=("Consolas", 10, "bold"), fg="#a6e3a1", bg="#11111b")
        self.lbl_decode.pack(side="left", padx=(0, 16))

        self.lbl_prefill = tk.Label(telemetry_frame, text="🚀 Prefill: -- t/s", font=("Consolas", 10, "bold"), fg="#89b4fa", bg="#11111b")
        self.lbl_prefill.pack(side="left", padx=(0, 16))

        self.lbl_ctx = tk.Label(telemetry_frame, text="🧠 Contesto: --", font=("Consolas", 10), fg="#f9e2af", bg="#11111b")
        self.lbl_ctx.pack(side="left", padx=(0, 16))

        self.lbl_draft = tk.Label(telemetry_frame, text="", font=("Consolas", 10), fg="#cba6f7", bg="#11111b")
        self.lbl_draft.pack(side="left", padx=(0, 16))

        # MOTIVAZIONE: Rimossa la sezione statica dei parametri/preset per massimizzare l'area visibile dei log
        # ed evitare discrepanze rispetto alla configurazione reale del server di inferenza.

        txt_frame = tk.Frame(self, bg="#1e1e2e", padx=10, pady=8)
        txt_frame.pack(fill="both", expand=True)

        self.scroll = ttk.Scrollbar(txt_frame)
        self.scroll.pack(side="right", fill="y")

        self.txt = tk.Text(txt_frame, bg="#11111b", fg="#cdd6f4", insertbackground="#ffffff",
                           font=("Consolas", 10), wrap="none", yscrollcommand=self.scroll.set)
        self.txt.pack(side="left", fill="both", expand=True)
        self.scroll.config(command=self.txt.yview)

        self.status_bar = tk.Label(self, text="Connessione al server GPU...", font=("Segoe UI", 9), fg="#fab387", bg="#181825", padx=8, pady=4)
        self.status_bar.pack(fill="x")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_queue()
        self.fetch_logs_thread()
        self.schedule_auto_refresh()

    def on_close(self):
        # Chiusura sicura del visualizzatore log: ferma il ciclo di refresh e distrugge la finestra secondaria
        self.is_running = False
        try:
            self.destroy()
        except Exception:
            pass

    def poll_queue(self):
        """Elabora gli aggiornamenti asincroni ricevuti dal worker thread sul thread principale Tkinter."""
        try:
            while True:
                data = self.msg_queue.get_nowait()
                content = data.get("content", "")
                err = data.get("err", "")
                filename = data.get("filename", "log-server")
                telem = data.get("telem", {})

                # 1. Aggiornamento Badge Modello Attivo
                m_name = telem.get("model_name", "LLM")
                m_port = telem.get("port", 8085)
                m_run = telem.get("is_running", False)
                if m_run:
                    self.badge_active.config(text=f"🟢 Live: {m_name} (Porta {m_port})", fg="#a6e3a1", bg="#181825")
                else:
                    self.badge_active.config(text=f"🔴 Nessun modello attivo rilevato", fg="#f38ba8", bg="#181825")

                # 2. Aggiornamento Stato di Elaborazione
                is_proc = telem.get("is_processing", False)
                if is_proc:
                    self.lbl_status.config(text="⚡ IN GENERAZIONE", fg="#a6e3a1")
                elif m_run:
                    self.lbl_status.config(text="💤 IN ATTESA (IDLE)", fg="#fab387")
                else:
                    self.lbl_status.config(text="⚪ OFFLINE", fg="#6c7086")

                # 3. Aggiornamento Metriche Velocita & Contesto
                dec_spd = telem.get("decode_speed", 0.0)
                pref_spd = telem.get("prefill_speed", 0.0)
                ctx_val = telem.get("ctx_tokens", 0)
                draft_rate = telem.get("draft_rate")

                self.lbl_decode.config(text=f"⚡ Decode: {dec_spd:.1f} t/s" if dec_spd > 0 else "⚡ Decode: -- t/s")
                self.lbl_prefill.config(text=f"🚀 Prefill: {pref_spd:.1f} t/s" if pref_spd > 0 else "🚀 Prefill: -- t/s")
                if ctx_val > 0:
                    self.lbl_ctx.config(text=f"🧠 Contesto: {ctx_val:,} tok")
                else:
                    self.lbl_ctx.config(text="🧠 Contesto: --")

                if draft_rate is not None:
                    self.lbl_draft.config(text=f"🎯 Spec. Draft: {draft_rate:.1f}% acc.")
                else:
                    self.lbl_draft.config(text="")

                # 4. Aggiornamento Contenuto Testuale dei Log
                if content:
                    self.txt.delete("1.0", tk.END)
                    self.txt.insert(tk.END, content)
                    self.txt.see(tk.END)
                    self.status_bar.config(text=f"Log [{filename}] sincronizzato alle {time.strftime('%H:%M:%S')} (NRT 2s)", fg="#a6e3a1")
                elif err:
                    self.status_bar.config(text=f"Stato: {err}", fg="#f38ba8")
        except queue.Empty:
            pass
        if self.is_running:
            self.after(100, self.poll_queue)

    def schedule_auto_refresh(self):
        """Ciclo di auto-aggiornamento periodico ogni 2 secondi come richiesto dall'utente."""
        if not self.is_running:
            return
        if self.auto_refresh.get():
            self.fetch_logs_thread()
        self.after(2000, self.schedule_auto_refresh)

    def fetch_logs_thread(self):
        t = threading.Thread(target=self._fetch_logs, daemon=True)
        t.start()

    def _fetch_logs(self):
        """
        Interroga in parallelo lo stato del server, le metriche prestazionali di llama-server
        e acquisisce via SSH le ultime righe dell'ultimo file di log scritto su disco.
        """
        import re
        telem = {
            "model_name": "LLM",
            "port": 8085,
            "is_running": False,
            "is_processing": False,
            "decode_speed": 0.0,
            "prefill_speed": 0.0,
            "ctx_tokens": 0,
            "draft_rate": None
        }
        content = ""
        err = ""
        detected_filename = "llama-server.log"

        # PASSO 1: Rilevamento automatico modello attivo tramite endpoint manager :8082
        try:
            req_st = urllib.request.Request(f"http://{self.server_ip}:8082/api/status", headers={"User-Agent": "RemoteLogViewer"})
            with urllib.request.urlopen(req_st, timeout=1.2) as resp_st:
                data_st = json.loads(resp_st.read().decode())
                active = data_st.get("active_model", {})
                telem["is_running"] = active.get("running", False)
                telem["port"] = active.get("port", 8085)
                telem["model_name"] = active.get("model_name") or active.get("model_id") or "LLM Server"
        except Exception:
            # Fallback se manager 8082 non risponde: prova porta 8085
            telem["port"] = 8085
            telem["is_running"] = True

        # PASSO 2: Acquisizione telemetria in tempo reale da /metrics del server LLM attivo
        target_port = telem["port"]
        try:
            req_m = urllib.request.Request(f"http://{self.server_ip}:{target_port}/metrics", headers={"User-Agent": "RemoteLogViewer"})
            with urllib.request.urlopen(req_m, timeout=1.2) as resp_m:
                m_txt = resp_m.read().decode("utf-8", errors="ignore")

                # Controllo se llama-server sta processando una richiesta (generazione attiva)
                m_req = re.search(r'llamacpp:requests_processing\s+([0-9.]+)', m_txt)
                if m_req:
                    telem["is_processing"] = int(float(m_req.group(1))) > 0

                # Velocità decode (istantanea se disponibile, altrimenti media accumulata)
                m_pred_s = re.search(r'llamacpp:predicted_tokens_seconds\s+([0-9.]+)', m_txt)
                if m_pred_s and float(m_pred_s.group(1)) > 0:
                    telem["decode_speed"] = float(m_pred_s.group(1))
                else:
                    m_tot_tok = re.search(r'llamacpp:tokens_predicted_total\s+([0-9.]+)', m_txt)
                    m_tot_sec = re.search(r'llamacpp:tokens_predicted_seconds_total\s+([0-9.]+)', m_txt)
                    if m_tot_tok and m_tot_sec and float(m_tot_sec.group(1)) > 0:
                        telem["decode_speed"] = round(float(m_tot_tok.group(1)) / float(m_tot_sec.group(1)), 2)

                # Velocità prefill (istantanea o media)
                m_prompt_s = re.search(r'llamacpp:prompt_tokens_seconds\s+([0-9.]+)', m_txt)
                if m_prompt_s and float(m_prompt_s.group(1)) > 0:
                    telem["prefill_speed"] = float(m_prompt_s.group(1))
                else:
                    m_p_tok = re.search(r'llamacpp:prompt_tokens_total\s+([0-9.]+)', m_txt)
                    m_p_sec = re.search(r'llamacpp:prompt_seconds_total\s+([0-9.]+)', m_txt)
                    if m_p_tok and m_p_sec and float(m_p_sec.group(1)) > 0:
                        telem["prefill_speed"] = round(float(m_p_tok.group(1)) / float(m_p_sec.group(1)), 2)

                # Contesto totale allocato / cache
                m_ctx = re.search(r'llamacpp:n_tokens_max\s+([0-9.]+)', m_txt)
                if m_ctx:
                    telem["ctx_tokens"] = int(float(m_ctx.group(1)))

                # Tasso di accettazione speculative decoding (draft tokens)
                m_draft = re.search(r'llamacpp:spec_decode_num_draft_tokens_total\s+([0-9.]+)', m_txt)
                m_acc = re.search(r'llamacpp:spec_decode_num_accepted_tokens_total\s+([0-9.]+)', m_txt)
                if m_draft and m_acc and float(m_draft.group(1)) > 0:
                    telem["draft_rate"] = round(float(m_acc.group(1)) / float(m_draft.group(1)) * 100, 1)
        except Exception as e:
            err = f"Metrics HTTP: {e}"

        # PASSO 3: Acquisizione file di log attivo reale via SSH (tail sul file modificato più di recente)
        try:
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            # MOTIVAZIONE ARCHITETTURALE:
            # 1. Cerca dinamicamente l'ultimo file .log toccato da llama-server in /home/user/llm-logs/.
            # 2. Su Windows subprocess.run usa per impostazione predefinita cp1252/ANSI, causando
            #    UnicodeDecodeError e blocco della visualizzazione log in presenza di caratteri UTF-8/emoji (es. ⚡).
            #    L'uso esplicito di encoding="utf-8" ed errors="replace" garantisce robustezza assoluta.
            # 3. Timeout a 6s per assorbire latenze variabili di connessione cifrata sulla rete o VPN.
            cmd = [
                "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=4",
                f"user@{self.server_ip}",
                "sh -c 'F=$(ls -t /home/user/llm-logs/*.log 2>/dev/null | head -1); echo \"[FILE:$F]\"; tail -n 150 \"$F\"'"
            ]
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                creationflags=flags
            )
            if res.returncode == 0 and res.stdout:
                raw_out = res.stdout.strip()
                lines = raw_out.splitlines()
                if lines and lines[0].startswith("[FILE:"):
                    detected_filename = lines[0].replace("[FILE:", "").rstrip("]").split("/")[-1]
                    content = "\n".join(lines[1:])
                else:
                    content = raw_out

                # Rimozione sequenze di escape colore ANSI per visualizzazione testuale pulita in Tkinter
                content = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', content)

                # Rifinitura telemetria dai log per catturare la velocita istantanea dell'ultimo token stream
                tg_matches = re.findall(r'tg\s*=\s*([\d\.]+)\s*t\/s', content)
                if tg_matches:
                    telem["decode_speed"] = float(tg_matches[-1])

                prompt_proc = re.findall(r'prompt processing, n_tokens\s*=\s*(\d+).*?(\d+\.\d+)\s*tokens per second', content)
                if prompt_proc:
                    telem["prefill_speed"] = float(prompt_proc[-1][1])
            else:
                err_msg = res.stderr.strip() if res.stderr else "Nessun output ricevuto via SSH"
                err = f"{err} | SSH err: {err_msg}" if err else f"SSH err: {err_msg}"
        except Exception as e:
            err = f"{err} | SSH exception: {e}" if err else f"SSH exception: {e}"

        self.msg_queue.put({
            "content": content,
            "err": err,
            "filename": detected_filename,
            "telem": telem
        })


class AutodidattaLogViewer(tk.Toplevel):
    """
    MOTIVAZIONE ARCHITETTURALE:
    Fornisce all'utente una vista grafica dedicata per ispezionare il log operativo dell'Autodidatta
    (ruolo n. 5 del sistema, posto in coda a ogni percorso operativo) e monitorare lo stato delle sonde
    di diagnostica (tool_failures ed excessive_turns).
    Consente di:
    1. Verificare l'attivita di spazzolamento automatico delle sonde e l'estrazione dei pattern KO.
    2. Monitorare la generazione delle schede operative few-shot e dei chiarimenti per l'LLM.
    3. Rilevare in tempo reale l'avvenuto sbianchettamento (azzeramento a 0 byte) dei log delle sonde.
    4. Sbianchettare manualmente le sonde o aggiornare la vista con refresh immediato.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.title("🎓 Registro Autodidatta & Ispezione Sonde — Little-Coder")
        self.geometry("980x700")
        self.minsize(780, 520)
        self.configure(bg="#1e1e2e")

        self.auto_refresh = tk.BooleanVar(value=True)
        self.is_running = True

        # Header principale con badge stato sonde e pulsanti di controllo
        hdr = tk.Frame(self, bg="#181825", padx=12, pady=8)
        hdr.pack(fill="x")

        tk.Label(
            hdr,
            text="🎓 Registro Operativo Autodidatta (Ruolo 5)",
            font=("Segoe UI", 11, "bold"),
            fg="#89dceb",
            bg="#181825"
        ).pack(side="left")

        self.badge_status = tk.Label(
            hdr,
            text="🔍 Scansione sonde...",
            font=("Segoe UI", 9, "bold"),
            fg="#f9e2af",
            bg="#313244",
            padx=10,
            pady=3,
            relief="ridge"
        )
        self.badge_status.pack(side="left", padx=12)

        btn_box = tk.Frame(hdr, bg="#181825")
        btn_box.pack(side="right")

        tk.Checkbutton(
            btn_box,
            text="Auto-refresh (3s)",
            variable=self.auto_refresh,
            bg="#181825",
            fg="#a6e3a1",
            selectcolor="#313244",
            font=("Segoe UI", 9, "bold")
        ).pack(side="left", padx=8)

        ttk.Button(btn_box, text="🔄 Aggiorna", command=self.refresh_data).pack(side="left", padx=4)
        ttk.Button(btn_box, text="🧹 Sbianchetta Sonde", command=self.trigger_clear_probes).pack(side="left", padx=4)
        ttk.Button(btn_box, text="📋 Copia Log", command=self.copy_log_to_clipboard).pack(side="left", padx=4)

        # Pannello informativo sintetico sulle sonde e sul logfile attivo
        info_frame = tk.Frame(self, bg="#11111b", padx=12, pady=6, highlightthickness=1, highlightbackground="#313244")
        info_frame.pack(fill="x")

        self.lbl_probe_ko = tk.Label(
            info_frame,
            text="🛠 Tool KO: --",
            font=("Consolas", 9),
            fg="#cdd6f4",
            bg="#11111b"
        )
        self.lbl_probe_ko.pack(side="left", padx=(0, 16))

        self.lbl_probe_loops = tk.Label(
            info_frame,
            text="🔄 Loop/Rimpalli: --",
            font=("Consolas", 9),
            fg="#cdd6f4",
            bg="#11111b"
        )
        self.lbl_probe_loops.pack(side="left", padx=(0, 16))

        self.lbl_log_file = tk.Label(
            info_frame,
            text="📁 Logfile: --",
            font=("Consolas", 9),
            fg="#f9e2af",
            bg="#11111b"
        )
        self.lbl_log_file.pack(side="left", padx=(0, 16))

        # Area di testo scrollabile con colorazione tematica Catppuccin
        txt_frame = tk.Frame(self, bg="#1e1e2e", padx=10, pady=8)
        txt_frame.pack(fill="both", expand=True)

        self.scroll = ttk.Scrollbar(txt_frame)
        self.scroll.pack(side="right", fill="y")

        self.txt = tk.Text(
            txt_frame,
            bg="#11111b",
            fg="#cdd6f4",
            insertbackground="#ffffff",
            font=("Consolas", 10),
            wrap="word",
            yscrollcommand=self.scroll.set
        )
        self.txt.pack(side="left", fill="both", expand=True)
        self.scroll.config(command=self.txt.yview)

        # Tag stilistici per evidenziare le fasi dell'autodidatta
        self.txt.tag_config("hdr", foreground="#89dceb", font=("Consolas", 10, "bold"))
        self.txt.tag_config("sep", foreground="#585b70")
        self.txt.tag_config("success", foreground="#a6e3a1", font=("Consolas", 10, "bold"))
        self.txt.tag_config("warning", foreground="#f9e2af")
        self.txt.tag_config("danger", foreground="#f38ba8")
        self.txt.tag_config("accent", foreground="#cba6f7")
        self.txt.tag_config("bullet", foreground="#89b4fa")

        # Barra di stato a piè di pagina
        self.status_bar = tk.Label(
            self,
            text="Inizializzazione vista registro...",
            font=("Segoe UI", 9),
            fg="#fab387",
            bg="#181825",
            padx=8,
            pady=4
        )
        self.status_bar.pack(fill="x")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh_data()
        self.schedule_auto_refresh()

    def on_close(self):
        self.is_running = False
        try:
            self.destroy()
        except Exception:
            pass

    def schedule_auto_refresh(self):
        if not self.is_running:
            return
        if self.auto_refresh.get():
            try:
                self.refresh_data(silent=True)
            except Exception:
                pass
        self.after(3000, self.schedule_auto_refresh)

    def get_search_directories(self):
        """Restituisce l'elenco delle cartelle candidate in cui risiedono i log dell'autodidatta e delle sonde."""
        dirs = []
        workdir = self.parent.workdir_var.get().strip() if hasattr(self.parent, "workdir_var") else ""
        if workdir and os.path.exists(workdir):
            dirs.append(workdir)
            dirs.append(os.path.join(workdir, "logs"))
        dirs.append(REPO_DIR)
        dirs.append(os.path.join(REPO_DIR, "logs"))
        dirs.append(os.path.join(HOME, ".config", "little-coder", "logs"))
        res = []
        seen = set()
        for d in dirs:
            norm = os.path.normpath(os.path.abspath(d))
            if norm not in seen:
                seen.add(norm)
                res.append(norm)
        return res

    def find_autodidatta_log_path(self):
        """Individua il file di log dell'Autodidatta attivo sul sistema."""
        custom = os.environ.get("LITTLE_CODER_AUTODIDATTA_LOG")
        if custom and os.path.isfile(custom):
            return custom
        for d in self.get_search_directories():
            cand = os.path.join(d, "autodidatta.log") if not d.endswith("logs") else os.path.join(d, "autodidatta.log")
            if os.path.isfile(cand):
                return cand
            if not d.endswith("logs"):
                cand_sub = os.path.join(d, "logs", "autodidatta.log")
                if os.path.isfile(cand_sub):
                    return cand_sub
        return os.path.join(REPO_DIR, "logs", "autodidatta.log")

    def inspect_probe_status(self):
        """Scansiona tutti i file sonda (tool KO e cycle loops) e ne riassume lo stato quantitativo."""
        ko_count = 0
        ko_bytes = 0
        loop_count = 0
        loop_bytes = 0
        ko_files = []
        loop_files = []

        seen_files = set()
        for d in self.get_search_directories():
            if not os.path.isdir(d):
                continue
            try:
                files = os.listdir(d)
            except Exception:
                continue
            for f in files:
                path = os.path.join(d, f)
                if not os.path.isfile(path):
                    continue
                norm = os.path.normpath(path)
                if norm in seen_files:
                    continue

                if f in ("tool_failures.jsonl", "tool_failures.log", "tool_ko.log"):
                    seen_files.add(norm)
                    size = os.path.getsize(norm)
                    ko_bytes += size
                    lines = 0
                    if size > 0:
                        try:
                            with open(norm, "r", encoding="utf-8", errors="replace") as fp:
                                lines = sum(1 for line in fp if line.strip())
                        except Exception:
                            pass
                    ko_count += lines
                    ko_files.append((norm, size, lines))

                elif f in ("excessive_turns.jsonl", "excessive_turns.log", "cycle_loops.log"):
                    seen_files.add(norm)
                    size = os.path.getsize(norm)
                    loop_bytes += size
                    lines = 0
                    if size > 0:
                        try:
                            with open(norm, "r", encoding="utf-8", errors="replace") as fp:
                                lines = sum(1 for line in fp if line.strip())
                        except Exception:
                            pass
                    loop_count += lines
                    loop_files.append((norm, size, lines))

        return {
            "ko_count": ko_count,
            "ko_bytes": ko_bytes,
            "loop_count": loop_count,
            "loop_bytes": loop_bytes,
            "ko_files": ko_files,
            "loop_files": loop_files,
        }

    def refresh_data(self, silent=False):
        """Ricarica il logfile e analizza lo stato delle sonde, aggiornando la GUI."""
        probes = self.inspect_probe_status()
        log_path = self.find_autodidatta_log_path()

        total_events = probes["ko_count"] + probes["loop_count"]
        total_bytes = probes["ko_bytes"] + probes["loop_bytes"]

        if total_events == 0 and total_bytes == 0:
            self.badge_status.config(
                text="🟢 Sonde Sbianchettate (0 KO pendenti)",
                fg="#a6e3a1",
                bg="#1e3a2f"
            )
        else:
            self.badge_status.config(
                text=f"🟡 Sonde con Eventi Pendenti ({total_events} eventi, {total_bytes} B)",
                fg="#f9e2af",
                bg="#3d3725"
            )

        self.lbl_probe_ko.config(
            text=f"🛠 Tool KO: {probes['ko_count']} eventi ({probes['ko_bytes']} B)"
        )
        self.lbl_probe_loops.config(
            text=f"🔄 Loop: {probes['loop_count']} eventi ({probes['loop_bytes']} B)"
        )
        log_display = os.path.basename(log_path) if log_path else "Non presente"
        log_size = os.path.getsize(log_path) if os.path.isfile(log_path) else 0
        self.lbl_log_file.config(text=f"📁 Logfile: {log_display} ({log_size} B)")

        content = ""
        if os.path.isfile(log_path):
            try:
                with open(log_path, "r", encoding="utf-8", errors="replace") as fp:
                    content = fp.read()
            except Exception as e:
                content = f"[ERRORE LETTURA LOG]: {e}"
        else:
            content = (
                "================================================================================\n"
                "🎓 REGISTRO OPERATIVO AUTODIDATTA — IN ATTESA DELLA PRIMA ESECUZIONE\n"
                "================================================================================\n\n"
                f"Percorso monitorato: {log_path}\n\n"
                "L'Autodidatta (ruolo n. 5) si attiva automaticamente al termine di ciascun task\n"
                "(all'evento agent_end o richiamando da terminale il comando /autodidatta run):\n"
                " 1. Spazzola i file delle sonde diagnostiche (tool_failures.jsonl ed excessive_turns.jsonl)\n"
                " 2. Analizza i pattern di errore e genera schede operative few-shot di auto-correzione\n"
                " 3. Aggiorna LITTLE_CODER_MASTER_SKILLS.md e PROJECT_GUIDELINES.md\n"
                " 4. Esegue lo sbianchettamento automatico dei file sonda resettandoli a 0 byte\n"
                " 5. Registra ogni azione qui e stampa il riepilogo a console con banner visibile.\n\n"
                "Quando lancerai un task o eseguirai '/autodidatta run', troverai qui lo storico puntuale."
            )

        current_text = self.txt.get("1.0", tk.END).strip()
        if silent and current_text == content.strip():
            return

        prev_yview = self.txt.yview()
        self.txt.delete("1.0", tk.END)

        for line in content.splitlines():
            line_str = line + "\n"
            if line.startswith("===") or line.startswith("---"):
                self.txt.insert(tk.END, line_str, "sep")
            elif "🎓 [AUTODIDATTA" in line:
                self.txt.insert(tk.END, line_str, "hdr")
            elif "Esito Pipeline: SUCCESSO" in line or "SUCCESSO" in line:
                self.txt.insert(tk.END, line_str, "success")
            elif "Fase C - Sbianchettamento Sonde" in line or "Sbianchettato:" in line:
                self.txt.insert(tk.END, line_str, "success")
            elif "Fase A" in line or "Fase B" in line:
                self.txt.insert(tk.END, line_str, "accent")
            elif "Sonde Ispezionate:" in line or "Analisi Errori" in line or "Analisi Rimpalli" in line:
                self.txt.insert(tk.END, line_str, "warning")
            elif "•" in line:
                self.txt.insert(tk.END, line_str, "bullet")
            elif "ERRORE" in line or "FALLITO" in line or "KO" in line:
                self.txt.insert(tk.END, line_str, "danger")
            else:
                self.txt.insert(tk.END, line_str)

        if prev_yview[1] >= 0.98 or not silent:
            self.txt.see(tk.END)
        else:
            self.txt.yview_moveto(prev_yview[0])

        now_str = time.strftime("%H:%M:%S")
        self.status_bar.config(
            text=f"Registro aggiornato alle {now_str} • {len(content.splitlines())} righe • {log_path}",
            fg="#a6e3a1" if total_events == 0 else "#f9e2af"
        )

    def trigger_clear_probes(self):
        """Invoca lo sbianchettamento delle sonde tramite il metodo dell'applicazione principale."""
        self.parent.clear_probe_logs()
        self.refresh_data()

    def copy_log_to_clipboard(self):
        """Copia l'intero testo del log negli appunti di sistema."""
        try:
            content = self.txt.get("1.0", tk.END)
            self.clipboard_clear()
            self.clipboard_append(content)
            messagebox.showinfo("Copia Log", "Contenuto del log copiato negli appunti!", parent=self)
        except Exception as e:
            messagebox.showerror("Errore Copia", f"Impossibile copiare il log: {e}", parent=self)


class LittleCoderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Little-Coder Control Center — Trio Workflow & Local/Remote LLM")
        # Dimensioni iniziali ergonomiche e minime flessibili:
        # Consentono l'uso fluido anche su display di laptop o monitor con scaling DPI al 125%/150%,
        # lasciando spazio visibile sia all'area scrollabile che al footer fisso dei comandi.
        self.geometry("860x760")
        self.minsize(720, 500)

        # Style & Colors
        self.configure(bg="#1e1e2e")
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        self.setup_styles()
        self.models_list = find_gguf_models()
        self.server_process = None
        self.default_host = get_default_host()
        self.endpoint_url_var = tk.StringVar(value="http://127.0.0.1:8080/v1")
        self.rag_documents = self.load_rag_registry()
        # Modelli e script preconfigurati sul server remoto /home/user/Scrivania/Ai
        self.server_scripts = list(DEFAULT_SERVER_AI_SCRIPTS)
        # Dizionario di override dei parametri per modello (salvati dall'utente)
        self.model_overrides = {}

        self.task_queue = queue.Queue()
        self.is_running = True

        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll_task_queue()

        if not self.load_last_config():
            self.apply_model_defaults()

        # Se in modalità Client (predefinita su Windows), interroga subito il server GPU per popolare i modelli
        if self.op_mode_var.get() == "client":
            self.check_remote_server()

        # Avvia demone di gestione server su 8082 in background se su server
        self.ensure_manager_daemon()
        self.start_sys_widget_timer()
        # Verifica e avvio automatico del compattatore memoria (:8090) se non già in esecuzione
        self.ensure_memory_compactor_at_startup()

    def poll_task_queue(self):
        """Esegue sul main thread di Tkinter le operazioni inserite in coda dai thread in background."""
        try:
            while True:
                fn = self.task_queue.get_nowait()
                try:
                    fn()
                except Exception as e:
                    # BUGFIX: un task UI in errore non deve più uccidere la pompa (freeze totale della UI)
                    safe_log(f"[WARN] Task UI fallito: {e}")
        except queue.Empty:
            pass
        if self.is_running:
            self.after(100, self.poll_task_queue)

    def ensure_manager_daemon(self):
        # Il demone manager gestisce i modelli in locale su Linux con GPU ROCm.
        # Su Windows (modalità client) non deve essere avviato per evitare porte o processi fantasma.
        if sys.platform != "win32" and HAVE_MANAGER:
            try:
                mgr = llm_server_manager.LLMProcessManager()
                if not mgr.is_port_in_use(8082):
                    llm_server_manager.start_manager_in_background(host="0.0.0.0", port=8082)
            except Exception as e:
                safe_log(f"[WARN] Demone manager non avviato: {e}")

    def setup_styles(self):
        self.style.configure(".", background="#1e1e2e", foreground="#ffffff", font=("Segoe UI", 10))
        self.style.configure("TLabel", background="#1e1e2e", foreground="#ffffff")
        self.style.configure("TLabelframe", background="#1e1e2e", foreground="#89b4fa", font=("Segoe UI", 10, "bold"))
        self.style.configure("TLabelframe.Label", background="#1e1e2e", foreground="#89b4fa")
        self.style.configure("TButton", font=("Segoe UI", 10, "bold"), padding=6, background="#313244", foreground="#ffffff")
        self.style.map("TButton", background=[("active", "#45475a")], foreground=[("active", "#ffffff")])
        self.style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"), padding=8, background="#a6e3a1", foreground="#11111b")
        self.style.map("Accent.TButton", background=[("active", "#94e2d5")])
        self.style.configure("Danger.TButton", font=("Segoe UI", 10, "bold"), padding=6, background="#f38ba8", foreground="#11111b")
        self.style.map("Danger.TButton", background=[("active", "#eba0ac")])
        # Stile Warning Catppuccin Peach per operazioni di manutenzione e pulizia diagnostica
        self.style.configure("Warning.TButton", font=("Segoe UI", 10, "bold"), padding=6, background="#fab387", foreground="#11111b")
        self.style.map("Warning.TButton", background=[("active", "#f9e2af")])
        self.style.configure("TCheckbutton", background="#1e1e2e", foreground="#ffffff")
        self.style.map("TCheckbutton", foreground=[("active", "#ffffff"), ("selected", "#ffffff")])
        self.style.configure("TEntry", fieldbackground="#313244", foreground="#ffffff", insertcolor="#ffffff")
        self.style.configure("TCombobox", fieldbackground="#313244", foreground="#ffffff", selectbackground="#45475a")
        # Stili Treeview scuri Catppuccin per la tabella dei documenti RAG
        self.style.configure("Treeview", background="#181825", foreground="#cdd6f4", fieldbackground="#181825", borderwidth=0, font=("Segoe UI", 9))
        self.style.configure("Treeview.Heading", background="#313244", foreground="#89b4fa", font=("Segoe UI", 9, "bold"))
        self.style.map("Treeview", background=[("selected", "#45475a")], foreground=[("selected", "#ffffff")])

    def build_ui(self):
        # ======================================================================
        # 1. HEADER SUPERIORE FISSO
        # ======================================================================
        header = tk.Frame(self, bg="#181825", padx=16, pady=10)
        header.pack(side="top", fill="x")

        title_lbl = tk.Label(header, text="⚡ Little-Coder Control Center", font=("Segoe UI", 15, "bold"), fg="#fab387", bg="#181825")
        title_lbl.pack(anchor="w")

        sub_lbl = tk.Label(header, text="Metodologia: Planner (1) ➔ Coder (2) ➔ Critic (3) | Architettura Distribuita Client/Server", font=("Segoe UI", 9), fg="#a6adc8", bg="#181825")
        sub_lbl.pack(anchor="w")

        # ======================================================================
        # 2. FOOTER AZIONI FISSO IN BASSO (STICKY ACTION BAR)
        # MOTIVAZIONE ARCHITETTURALE: Ancorato permanentemente al fondo della finestra tramite
        # side='bottom'. In questo modo, qualsiasi sia la risoluzione dello schermo o lo scaling DPI
        # (es. laptop a 125%/150%), i pulsanti operativi (Avvia, Salva, Arresta, Log) e lo stato
        # rimangono SEMPRE visibili e cliccabili, senza mai essere spinti fuori dallo schermo.
        # ======================================================================
        action_frame = tk.Frame(self, bg="#181825", padx=16, pady=10, relief="groove", bd=1)
        action_frame.pack(side="bottom", fill="x")

        self.status_lbl = tk.Label(action_frame, text="Pronto.", font=("Segoe UI", 10, "bold"), fg="#fab387", bg="#181825")
        self.status_lbl.pack(anchor="w", pady=(0, 6))

        self.btn_box = tk.Frame(action_frame, bg="#181825")
        self.btn_box.pack(fill="x")

        self.start_btn = ttk.Button(self.btn_box, text="🚀 Avvia Little-Coder (Client)", style="Accent.TButton", command=self.start_stack_thread)
        self.start_btn.pack(side="left", padx=(0, 6))

        self.remote_qr_btn = ttk.Button(self.btn_box, text="📱 Connetti Smartphone (QR Code)", command=self.show_remote_qr_dialog)
        self.remote_qr_btn.pack(side="left", padx=4)

        self.save_btn = ttk.Button(self.btn_box, text="💾 Salva Parametri", command=self.manual_save_config)
        self.save_btn.pack(side="left", padx=4)

        self.stop_btn = ttk.Button(self.btn_box, text="🛑 Arresta LLM Remoto", style="Danger.TButton", command=self.stop_server)
        self.stop_btn.pack(side="left", padx=4)

        self.logs_btn = ttk.Button(self.btn_box, text="📋 Log LLM Remoto", command=self.show_server_logs)
        self.logs_btn.pack(side="right")

        self.autodidatta_logs_btn = ttk.Button(self.btn_box, text="🎓 Log Autodidatta", command=self.show_autodidatta_logs)
        self.autodidatta_logs_btn.pack(side="right", padx=(0, 4))

        # MOTIVAZIONE ARCHITETTURALE: Consente all'utente di sbianchettare manualmente a comando
        # i file di log delle sonde (tool_failures ed excessive_turns) direttamente con un click,
        # azzerando i dati storici per consentire un'analisi diagnostica pulita della sessione corrente.
        self.clear_probe_btn = ttk.Button(self.btn_box, text="🧹 Sbianchetta Log Sonde", style="Warning.TButton", command=self.clear_probe_logs)
        self.clear_probe_btn.pack(side="right", padx=(0, 6))

        # MOTIVAZIONE ARCHITETTURALE: Consente di azzerare la memoria storicizzata di Spark-X2.5-4B
        # (cancellazione di LITTLE_CODER_MEMORY.md ed erase della KV cache dello slot 0 via porta 8090)
        # prima di iniziare un task nuovo, prevenendo allucinazioni da contesti passati.
        self.clear_memory_btn = ttk.Button(self.btn_box, text="🧠 Cancella Memoria Spark (Nuovo Task)", style="Warning.TButton", command=self.clear_spark_memory)
        self.clear_memory_btn.pack(side="right", padx=(0, 6))

        # ======================================================================
        # 3. AREA CENTRALE SCROLLABILE & RESPONSIVE (CANVAS + SCROLLBAR)
        # MOTIVAZIONE: Racchiude tutte le sezioni di configurazione in un canvas scorrevole.
        # Supporta la rotellina del mouse (mousewheel) e si adatta responsive al 100% della
        # larghezza quando l'utente ridimensiona la finestra.
        # ======================================================================
        canvas_container = tk.Frame(self, bg="#1e1e2e")
        canvas_container.pack(side="top", fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_container, bg="#1e1e2e", highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        # Frame contenitore dei controlli all'interno del Canvas
        self.scrollable_content = tk.Frame(self.canvas, bg="#1e1e2e", padx=14, pady=8)
        self.canvas_window_id = self.canvas.create_window((0, 0), window=self.scrollable_content, anchor="nw")

        # Responsive in larghezza: adatta la larghezza del frame interno a quella del canvas
        def _on_canvas_configure(event):
            self.canvas.itemconfig(self.canvas_window_id, width=event.width)
        self.canvas.bind("<Configure>", _on_canvas_configure)

        # Aggiornamento dell'area di scorrimento (scrollregion) al variare dei widget contenuti
        def _on_content_configure(event):
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.scrollable_content.bind("<Configure>", _on_content_configure)

        # Scorrimento fluido con rotellina del mouse su Windows
        def _on_mousewheel(event):
            if not getattr(self, "is_running", False):
                return
            try:
                self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass
        self.bind_all("<MouseWheel>", _on_mousewheel)

        # ======================================================================
        # 0. SELETTORE MODALITÀ: SERVER (HOST GPU) vs CLIENT / ENDPOINT HTTP
        # ======================================================================
        mode_box = tk.Frame(self.scrollable_content, bg="#181825", padx=12, pady=8, relief="groove", bd=1)
        mode_box.pack(fill="x", pady=(0, 10))

        tk.Label(mode_box, text="Modalità Operativa:", font=("Segoe UI", 10, "bold"), fg="#f9e2af", bg="#181825").pack(side="left", padx=(0, 12))

        # Su Windows predefinito client, su Linux server
        default_mode = "client" if sys.platform == "win32" else "server"
        self.op_mode_var = tk.StringVar(value=default_mode)

        rb_cli = tk.Radiobutton(mode_box, text="💻 Inferenza Remota / Endpoint HTTP (Trio su questo PC ➔ LLM via /v1)",
                                variable=self.op_mode_var, value="client",
                                command=self.toggle_mode_ui, bg="#181825", fg="#ffffff", selectcolor="#313244",
                                activebackground="#181825", activeforeground="#ffffff", font=("Segoe UI", 9, "bold"))
        rb_cli.pack(side="left", padx=8)

        rb_srv = tk.Radiobutton(mode_box, text="🖥️ Server / Host GPU Locale (Esegue llama-server locale su questo PC)",
                                variable=self.op_mode_var, value="server",
                                command=self.toggle_mode_ui, bg="#181825", fg="#ffffff", selectcolor="#313244",
                                activebackground="#181825", activeforeground="#ffffff", font=("Segoe UI", 9, "bold"))
        rb_srv.pack(side="left", padx=8)

        # ======================================================================
        # 1. SELEZIONE MODELLO & ENDPOINT (Locale o Remoto)
        # ======================================================================
        self.model_container = tk.Frame(self.scrollable_content, bg="#1e1e2e")
        self.model_container.pack(fill="x", pady=(0, 4))

        # --- Sezione Client: Configurazione Endpoint Inferenza LLM ---
        self.client_model_group = ttk.LabelFrame(self.model_container,
                                                 text=" 1. Configurazione Endpoint Inferenza LLM (Locale / Remoto) ",
                                                 padding=12)

        cli_conn_row = tk.Frame(self.client_model_group, bg="#1e1e2e")
        cli_conn_row.pack(fill="x", pady=(0, 6))

        tk.Label(cli_conn_row, text="Endpoint Base URL (/v1):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.remote_ip_var = tk.StringVar(value="http://127.0.0.1:8085/v1")
        self.remote_ip_entry = ttk.Entry(cli_conn_row, textvariable=self.remote_ip_var, width=30)
        self.remote_ip_entry.pack(side="left", padx=4)

        tk.Label(cli_conn_row, text="Memoria:", fg="#f38ba8", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(4, 2))
        self.memory_port_var = tk.StringVar(value="8090")
        self.memory_port_entry = ttk.Entry(cli_conn_row, textvariable=self.memory_port_var, width=6)
        self.memory_port_entry.pack(side="left", padx=(0, 4))

        btn_test = ttk.Button(cli_conn_row, text="🔍 Test & Carica", command=self.check_remote_server)
        btn_test.pack(side="left", padx=2)

        btn_qwen90 = ttk.Button(cli_conn_row, text="⚡ Qwen :8085 + Memoria :8090", command=self.setup_qwen85_memory90)
        btn_qwen90.pack(side="left", padx=2)

        btn_gpu85 = ttk.Button(cli_conn_row, text="🌐 :8085", command=lambda: self.remote_ip_var.set("http://127.0.0.1:8085/v1"))
        btn_gpu85.pack(side="left", padx=2)

        btn_loc80 = ttk.Button(cli_conn_row, text="🏠 :8080", command=lambda: self.remote_ip_var.set("http://127.0.0.1:8080/v1"))
        btn_loc80.pack(side="left", padx=2)

        btn_ollama = ttk.Button(cli_conn_row, text="🦙 Ollama", command=lambda: self.remote_ip_var.set("http://127.0.0.1:11434/v1"))
        btn_ollama.pack(side="left", padx=2)

        # --- Selezione Modelli Presenti sul Server GPU (/home/user/Scrivania/Ai) ---
        cli_model_row = tk.Frame(self.client_model_group, bg="#1e1e2e")
        cli_model_row.pack(fill="x", pady=(4, 2))

        tk.Label(cli_model_row, text="Modelli presenti sul server:", fg="#89dceb", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.server_script_var = tk.StringVar(value="Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)")
        script_display_names = [s["name"] for s in self.server_scripts]
        self.server_scripts_combo = ttk.Combobox(cli_model_row, textvariable=self.server_script_var,
                                                 values=script_display_names,
                                                 state="readonly", width=42)
        self.server_scripts_combo.pack(side="left", padx=4)
        self.server_scripts_combo.bind("<<ComboboxSelected>>", self.on_server_script_selected)

        # Alias retrocompatibile per componenti che leggono remote_model_var e remote_model_combo
        self.remote_model_var = self.server_script_var
        self.remote_model_combo = self.server_scripts_combo

        btn_scan = ttk.Button(cli_model_row, text="📂 Scansiona /Scrivania/Ai", command=self.scan_remote_scripts)
        btn_scan.pack(side="left", padx=2)

        btn_launch = ttk.Button(cli_model_row, text="🚀 Avvia Modello Selezionato", command=self.launch_remote_server)
        btn_launch.pack(side="left", padx=2)

        btn_spark_mem = ttk.Button(cli_model_row, text="⚡ Avvia LFM3 Memoria (:8090)", command=self.launch_spark_memory)
        btn_spark_mem.pack(side="left", padx=2)

        btn_dual_stack = ttk.Button(cli_model_row, text="⚡ Avvia Entrambi (:8085 + :8090)", command=self.launch_dual_qwen_spark)
        btn_dual_stack.pack(side="left", padx=2)

        btn_stop_remote = ttk.Button(cli_model_row, text="🛑 Ferma LLM Remoti", command=self.stop_remote_servers)
        btn_stop_remote.pack(side="left", padx=2)

        self.remote_mgr_port_var = tk.StringVar(value="8082")
        self.remote_port_var = tk.StringVar(value="8085")
        self.auto_switch_var = tk.BooleanVar(value=False)

        # ======================================================================
        # PANNELLO INDICATORI DI STATO DUAL LLM & COESISTENZA GPU MI50 (32GB)
        # Mostra visivamente se il Modello Principale e la Memoria GPU sono operativi insieme.
        # ======================================================================
        self.dual_status_frame = tk.Frame(self.client_model_group, bg="#181825", bd=1, relief="ridge", padx=10, pady=8)
        self.dual_status_frame.pack(fill="x", pady=(6, 4))

        status_row_top = tk.Frame(self.dual_status_frame, bg="#181825")
        status_row_top.pack(fill="x")

        self.main_llm_status_lbl = tk.Label(status_row_top, text="⚪ LLM Principale: Verifica in corso...",
                                            font=("Segoe UI", 9, "bold"), fg="#a6adc8", bg="#181825")
        self.main_llm_status_lbl.pack(side="left", padx=(0, 16))

        self.spark_status_lbl = tk.Label(status_row_top, text="⚪ Memoria GPU: Verifica in corso...",
                                         font=("Segoe UI", 9, "bold"), fg="#a6adc8", bg="#181825")
        self.spark_status_lbl.pack(side="left", padx=(0, 16))

        btn_refresh_ports = ttk.Button(status_row_top, text="🔄 Controlla Porte", command=self.refresh_dual_llm_status)
        btn_refresh_ports.pack(side="right")

        self.mi50_dual_banner_lbl = tk.Label(
            self.dual_status_frame,
            text="⚡ Verifica coesistenza modelli su AMD Radeon Instinct MI50 (32GB)...",
            font=("Segoe UI", 9, "bold"), fg="#89dceb", bg="#181825", padx=6, pady=3
        )
        self.mi50_dual_banner_lbl.pack(fill="x", pady=(4, 0))

        self.client_status_lbl = tk.Label(self.client_model_group,
                                          text="Stato: Pronto su http://127.0.0.1:8085/v1. Porta Memoria: 8090.",
                                          font=("Segoe UI", 9), fg="#a6e3a1", bg="#1e1e2e")
        self.client_status_lbl.pack(anchor="w", pady=(2, 0))

        # --- Sezione Server: Selezione Modello GGUF Locale ---
        self.server_model_group = ttk.LabelFrame(self.model_container,
                                                 text=" 1. Selezione Modello GGUF Locale (Host GPU) ",
                                                 padding=10)

        m_row = tk.Frame(self.server_model_group, bg="#1e1e2e")
        m_row.pack(fill="x")

        self.model_var = tk.StringVar()
        model_names = [m["display"] for m in self.models_list]
        self.model_combo = ttk.Combobox(m_row, textvariable=self.model_var, values=model_names, state="readonly", width=52)
        self.model_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.model_combo.bind("<<ComboboxSelected>>", self.on_model_selected)

        browse_btn = ttk.Button(m_row, text="Sfoglia GGUF...", command=self.browse_model_file)
        browse_btn.pack(side="right")

        # ======================================================================
        # 1b. ASSEGNAZIONE RUOLI & MODELLI TRIO (PLANNER / DEVELOPER)
        # Permette di scegliere se usare un singolo LLM per l'intero ciclo
        # oppure abilitare l'hot-swap VRAM tra Planner e Developer.
        # ======================================================================
        self.workflow_roles_group = ttk.LabelFrame(
            self.scrollable_content,
            text=" 🎭 Assegnazione Ruoli & Modelli (Trio Workflow: Planner / Developer) ",
            padding=10
        )
        self.workflow_roles_group.pack(fill="x", pady=4)

        wf_mode_row = tk.Frame(self.workflow_roles_group, bg="#1e1e2e")
        wf_mode_row.pack(fill="x", pady=(0, 6))

        tk.Label(
            wf_mode_row,
            text="Strategia Ruoli:",
            fg="#cdd6f4", bg="#1e1e2e", font=("Segoe UI", 9, "bold")
        ).pack(side="left", padx=(0, 10))

        self.workflow_mode_var = tk.StringVar(value="single")
        rb_single = ttk.Radiobutton(
            wf_mode_row,
            text="Modello Unico (Nessuno Swap - 1 solo LLM per tutto il ciclo)",
            variable=self.workflow_mode_var,
            value="single",
            command=self.on_workflow_mode_changed
        )
        rb_single.pack(side="left", padx=(0, 16))

        rb_dual = ttk.Radiobutton(
            wf_mode_row,
            text="Ruoli Separati (Hot-Swap VRAM: Planner dedicato + Developer dedicato)",
            variable=self.workflow_mode_var,
            value="dual",
            command=self.on_workflow_mode_changed
        )
        rb_dual.pack(side="left")

        wf_grid = tk.Frame(self.workflow_roles_group, bg="#1e1e2e")
        wf_grid.pack(fill="x", pady=(2, 4))
        wf_grid.columnconfigure(1, weight=1)

        tk.Label(
            wf_grid,
            text="🧠 Modello Planner:",
            fg="#89dceb", bg="#1e1e2e", font=("Segoe UI", 9, "bold")
        ).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)

        self.workflow_planner_var = tk.StringVar()
        self.workflow_planner_combo = ttk.Combobox(
            wf_grid,
            textvariable=self.workflow_planner_var,
            state="readonly",
            width=45
        )
        self.workflow_planner_combo.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=3)
        self.workflow_planner_combo.bind("<<ComboboxSelected>>", self.on_workflow_planner_selected)

        tk.Label(
            wf_grid,
            text="Turno 1: Esplorazione & SPEC_PACKET",
            fg="#6c7086", bg="#1e1e2e", font=("Segoe UI", 8, "italic")
        ).grid(row=0, column=2, sticky="w", pady=3)

        tk.Label(
            wf_grid,
            text="💻 Modello Developer & Critic:",
            fg="#a6e3a1", bg="#1e1e2e", font=("Segoe UI", 9, "bold")
        ).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)

        self.workflow_coder_var = tk.StringVar()
        self.workflow_coder_combo = ttk.Combobox(
            wf_grid,
            textvariable=self.workflow_coder_var,
            state="disabled",
            width=45
        )
        self.workflow_coder_combo.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=3)
        self.workflow_coder_combo.bind("<<ComboboxSelected>>", self.on_workflow_coder_selected)

        self.workflow_coder_hint_lbl = tk.Label(
            wf_grid,
            text="Stesso modello del Planner (Nessuno swap)",
            fg="#6c7086", bg="#1e1e2e", font=("Segoe UI", 8, "italic")
        )
        self.workflow_coder_hint_lbl.grid(row=1, column=2, sticky="w", pady=3)

        self.workflow_banner_lbl = tk.Label(
            self.workflow_roles_group,
            text="🟢 Modalità Monolitica: Little-Coder eseguirà tutto il ciclo con lo stesso modello senza alcuno swap in VRAM.",
            font=("Segoe UI", 8, "bold"), fg="#a6e3a1", bg="#181825", padx=6, pady=3, relief="groove"
        )
        self.workflow_banner_lbl.pack(fill="x", pady=(4, 0))

        # ======================================================================
        # 2. PARAMETRI DI SETUP INFERENZA & OVERRIDE MODELLO
        # MOTIVAZIONE: Consente di visualizzare i parametri definiti nello script del server
        # e applicare override personalizzati persistenti salvati dall'utente.
        # ======================================================================
        self.param_group = ttk.LabelFrame(self.scrollable_content, text=" 2. Parametri di Setup Inferenza & Override Modello ", padding=10)
        self.param_group.pack(fill="x", pady=4)

        # Barra di gestione Override per il Modello Selezionato
        override_bar = tk.Frame(self.param_group, bg="#181825", bd=1, relief="ridge", padx=8, pady=6)
        override_bar.pack(fill="x", pady=(0, 8))

        self.cur_model_param_lbl = tk.Label(
            override_bar,
            text="Modello: Avvia Qwen 3.8 27B IQ3_S (Speed Champion r5_q4k)",
            font=("Segoe UI", 9, "bold"), fg="#89dceb", bg="#181825"
        )
        self.cur_model_param_lbl.pack(side="left")

        self.override_badge_lbl = tk.Label(
            override_bar,
            text="📋 Default da Script",
            font=("Segoe UI", 8, "bold"), fg="#89dceb", bg="#313244", padx=6, pady=2
        )
        self.override_badge_lbl.pack(side="left", padx=8)

        btn_save_override = ttk.Button(
            override_bar, text="💾 Salva Parametri Modello", command=self.save_current_model_params
        )
        btn_save_override.pack(side="right", padx=3)

        btn_reset_override = ttk.Button(
            override_bar, text="🔄 Ripristina Default Script", command=self.reset_current_model_params
        )
        btn_reset_override.pack(side="right", padx=3)

        # Banner informativo dinamico dello stato dei parametri
        self.preset_banner_lbl = tk.Label(
            self.param_group,
            text="⚡ Parametri attivi: Ctx 131072 | Porta :8085 | GPU Layers Offload: 99",
            font=("Segoe UI", 9, "bold"), fg="#a6e3a1", bg="#181825", padx=8, pady=4, relief="groove"
        )
        self.preset_banner_lbl.pack(fill="x", pady=(0, 6))

        p_grid = tk.Frame(self.param_group, bg="#1e1e2e")
        p_grid.pack(fill="x")
        for col in range(4):
            p_grid.columnconfigure(col, weight=1)

        tk.Label(p_grid, text="GPU Layers Offload (-ngl):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=4)
        self.ngl_var = tk.StringVar(value="999")
        self.ngl_entry = ttk.Entry(p_grid, textvariable=self.ngl_var, width=12)
        self.ngl_entry.grid(row=0, column=1, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="Lunghezza Contesto (-c):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=0, column=2, sticky="w", pady=4)
        self.ctx_var = tk.StringVar(value="32768")
        self.ctx_combo = ttk.Combobox(
            p_grid, textvariable=self.ctx_var,
            values=["8192", "16384", "32768", "64000", "65536", "70000", "131072 (128k)", "135168 (132k)", "262144 (256k)", "524288 (512k)", "1048576 (1M)"],
            width=16
        )
        self.ctx_combo.grid(row=0, column=3, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="Contesto Uscita (-1 = illimitato):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=4)
        self.out_var = tk.StringVar(value="8192")
        self.out_entry = ttk.Entry(p_grid, textvariable=self.out_var, width=12)
        self.out_entry.grid(row=1, column=1, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="Reasoning Budget (tokens):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=1, column=2, sticky="w", pady=4)
        self.reasoning_var = tk.StringVar(value="1500")
        self.reasoning_entry = ttk.Entry(p_grid, textvariable=self.reasoning_var, width=12)
        self.reasoning_entry.grid(row=1, column=3, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="CPU MoE Offload (--n-cpu-moe):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=4)
        self.cpu_moe_var = tk.StringVar(value="0")
        self.cpu_moe_entry = ttk.Entry(p_grid, textvariable=self.cpu_moe_var, width=12)
        self.cpu_moe_entry.grid(row=2, column=1, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="Porta Server (-p):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=2, column=2, sticky="w", pady=4)
        self.port_var = tk.StringVar(value="8081")
        self.port_entry = ttk.Entry(p_grid, textvariable=self.port_var, width=12)
        self.port_entry.grid(row=2, column=3, sticky="w", padx=6, pady=4)

        opt_row = tk.Frame(self.param_group, bg="#1e1e2e")
        opt_row.pack(fill="x", pady=(8, 0))

        self.flash_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_row, text="Flash Attention (--flash-attn on)", variable=self.flash_var,
            bg="#1e1e2e", fg="#ffffff", selectcolor="#313244", activebackground="#1e1e2e",
            activeforeground="#ffffff", font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 16))

        self.q4_kv_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            opt_row, text="Quantizzazione KV Cache (-ctk q4_0 -ctv q4_0)", variable=self.q4_kv_var,
            bg="#1e1e2e", fg="#ffffff", selectcolor="#313244", activebackground="#1e1e2e",
            activeforeground="#ffffff", font=("Segoe UI", 9)
        ).pack(side="left")

        # --- Sezione Rete Server Host (Visibile solo in modalità Server) ---
        self.net_group = ttk.LabelFrame(self.scrollable_content, text=" 🌐 Rete & Esposizione Server Host ", padding=10)

        self.bind_all_var = tk.BooleanVar(value=False)
        self.tailscale_var = self.bind_all_var  # Alias retrocompatibile
        net_check = tk.Checkbutton(
            self.net_group, text="Consenti connessioni dall'esterno (--host 0.0.0.0 invece di 127.0.0.1)", variable=self.bind_all_var,
            command=self.update_net_labels, bg="#1e1e2e", fg="#ffffff", selectcolor="#313244",
            activebackground="#1e1e2e", activeforeground="#ffffff", font=("Segoe UI", 9, "bold")
        )
        net_check.pack(anchor="w")

        self.ip_lbl = tk.Label(self.net_group, text="🌐 Host di ascolto: 127.0.0.1", font=("Segoe UI", 9, "bold"), fg="#a6e3a1", bg="#1e1e2e")
        self.ip_lbl.pack(anchor="w", pady=(2, 0))

        self.url_lbl = tk.Label(self.net_group, text=f"🔗 Base URL OpenAI: http://127.0.0.1:{self.port_var.get()}/v1", font=("Segoe UI", 9), fg="#89dceb", bg="#1e1e2e")
        self.url_lbl.pack(anchor="w")
        self.port_var.trace_add("write", lambda *args: self.update_net_labels())

        # ======================================================================
        # 3. CARTELLA DI LAVORO PROGETTO (WORKSPACE LOCALE SUL PC)
        # ======================================================================
        self.dir_group = ttk.LabelFrame(self.scrollable_content, text=" 3. Cartella di Lavoro Progetto (Workspace Locale sul PC) ", padding=10)
        self.dir_group.pack(fill="x", pady=6)

        dir_row = tk.Frame(self.dir_group, bg="#1e1e2e")
        dir_row.pack(fill="x")

        default_workdir = REPO_DIR if os.path.exists(REPO_DIR) else HOME
        self.workdir_var = tk.StringVar(value=default_workdir)
        self.workdir_entry = ttk.Entry(dir_row, textvariable=self.workdir_var)
        self.workdir_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        btn_browse_dir = ttk.Button(dir_row, text="Sfoglia...", command=self.browse_work_dir)
        btn_browse_dir.pack(side="right")

        # ======================================================================
        # 4. SKILLS & PROTOCOLLI DI SVILUPPO (COMPORTAMENTO AGENTE)
        # ======================================================================
        self.skills_group = ttk.LabelFrame(self.scrollable_content, text=" 4. 🛠️ Skills & Protocolli di Sviluppo (Comportamento Agente) ", padding=10)
        self.skills_group.pack(fill="x", pady=6)

        sk_hdr = tk.Frame(self.skills_group, bg="#1e1e2e")
        sk_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(sk_hdr, text="Linee Guida & Ruoli Attivi:", font=("Segoe UI", 9, "bold"), fg="#89dceb", bg="#1e1e2e").pack(side="left")

        self.skills_badge_lbl = tk.Label(
            sk_hdr, text="Trio Loop: Planner (Architettura) | Coder (Chirurgico) | Critic (Test)", font=("Segoe UI", 8, "bold"), fg="#a6e3a1", bg="#181825", padx=6, pady=1
        )
        self.skills_badge_lbl.pack(side="right")

        sk_row = tk.Frame(self.skills_group, bg="#1e1e2e")
        sk_row.pack(fill="x", pady=(2, 4))

        self.skills_file_var = tk.StringVar(value="")
        self.skills_entry = ttk.Entry(sk_row, textvariable=self.skills_file_var)
        self.skills_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ttk.Button(sk_row, text="Sfoglia Linee Guida...", command=self.browse_skills_file).pack(side="left", padx=2)
        ttk.Button(sk_row, text="Ripristina Default", command=self.reset_skills_file).pack(side="left", padx=2)

        self.skills_info_lbl = tk.Label(
            self.skills_group,
            text="Le Skill definiscono come lavora l'agente (ruoli Planner-Coder-Critic, regole di modifica chirurgica, protocolli di review).",
            font=("Segoe UI", 8), fg="#a6adc8", bg="#1e1e2e", anchor="w"
        )
        self.skills_info_lbl.pack(fill="x")

        # ======================================================================
        # 5. KNOWLEDGE BASE RAG IBRIDA (DATI & SPECIFICHE DI PROGETTO)
        # ======================================================================
        self.rag_group = ttk.LabelFrame(self.scrollable_content, text=" 5. 📚 Knowledge Base RAG Ibrida (Dati & Specifiche di Progetto) ", padding=10)
        self.rag_group.pack(fill="x", pady=6)

        # Header riassuntivo documenti
        rag_hdr = tk.Frame(self.rag_group, bg="#1e1e2e")
        rag_hdr.pack(fill="x", pady=(0, 4))
        self.rag_count_lbl = tk.Label(
            rag_hdr, text="Caricamento Knowledge Base...", font=("Segoe UI", 9, "bold"), fg="#89dceb", bg="#1e1e2e"
        )
        self.rag_count_lbl.pack(side="left")

        self.rag_badge_lbl = tk.Label(
            rag_hdr, text="Motore Ibrido: BM25 (FTS5) + Multilingual Embeddings", font=("Segoe UI", 8, "bold"), fg="#f9e2af", bg="#181825", padx=6, pady=1
        )
        self.rag_badge_lbl.pack(side="right")

        # Tabella Treeview Documenti con Scrollbar
        rag_table_frame = tk.Frame(self.rag_group, bg="#1e1e2e")
        rag_table_frame.pack(fill="x", pady=(2, 6))

        rag_cols = ("name", "module", "type", "size", "path")
        self.rag_tree = ttk.Treeview(rag_table_frame, columns=rag_cols, show="headings", height=5, selectmode="browse")
        self.rag_tree.heading("name", text="Nome Documento")
        self.rag_tree.heading("module", text="Modulo / Microservizio")
        self.rag_tree.heading("type", text="Formato")
        self.rag_tree.heading("size", text="Dimensione")
        self.rag_tree.heading("path", text="Percorso File")

        self.rag_tree.column("name", width=220, minwidth=140)
        self.rag_tree.column("module", width=130, minwidth=90, anchor="center")
        self.rag_tree.column("type", width=60, minwidth=50, anchor="center")
        self.rag_tree.column("size", width=75, minwidth=55, anchor="e")
        self.rag_tree.column("path", width=260, minwidth=140)

        rag_scroll = ttk.Scrollbar(rag_table_frame, orient="vertical", command=self.rag_tree.yview)
        self.rag_tree.configure(yscrollcommand=rag_scroll.set)
        rag_scroll.pack(side="right", fill="y")
        self.rag_tree.pack(side="left", fill="x", expand=True)

        # Barra dei pulsanti operativi
        rag_btn_bar = tk.Frame(self.rag_group, bg="#1e1e2e")
        rag_btn_bar.pack(fill="x", pady=(4, 6))

        ttk.Button(rag_btn_bar, text="➕ Aggiungi File...", command=self.add_rag_files).pack(side="left", padx=(0, 4))
        ttk.Button(rag_btn_bar, text="📂 Aggiungi Cartella...", command=self.add_rag_folder).pack(side="left", padx=4)
        ttk.Button(rag_btn_bar, text="🗑️ Elimina", command=self.delete_selected_rag_file).pack(side="left", padx=4)
        ttk.Button(rag_btn_bar, text="🧹 Svuota", command=self.clear_rag_files).pack(side="left", padx=4)
        ttk.Button(rag_btn_bar, text="🛡️ Filtra Solo Documenti", command=self.purge_code_from_rag).pack(side="left", padx=4)

        ttk.Button(rag_btn_bar, text="🔍 Prova Query RAG", command=self.test_rag_query_dialog).pack(side="right", padx=(4, 0))
        self.rag_full_rebuild_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(rag_btn_bar, text="Full Rebuild", variable=self.rag_full_rebuild_var).pack(side="right", padx=4)
        self.rag_index_btn = ttk.Button(rag_btn_bar, text="⚡ Indicizza RAG Ibrido", style="Accent.TButton", command=self.rebuild_hybrid_rag_index)
        self.rag_index_btn.pack(side="right", padx=4)

        # ======================================================================
        # BARRA PROGRESSO E TELEMETRIA INDICIZZAZIONE RAG IN TEMPO REALE
        # MOTIVAZIONE ARCHITETTURALE: Fornisce visibilità completa sull'avanzamento
        # delle 3 fasi dell'indicizzazione ibrida (Testo -> Embeddings -> FTS5),
        # evitando l'impressione di blocco dell'applicazione durante il calcolo vettoriale.
        # ======================================================================
        self.rag_progress_frame = tk.Frame(self.rag_group, bg="#181825", padx=10, pady=8, relief="solid", bd=1)
        self.rag_progress_frame.pack(fill="x", pady=(4, 6))

        rag_prog_hdr = tk.Frame(self.rag_progress_frame, bg="#181825")
        rag_prog_hdr.pack(fill="x")

        self.rag_prog_phase_lbl = tk.Label(
            rag_prog_hdr,
            text="Stato RAG: Verifica indice locale...",
            font=("Segoe UI", 9, "bold"),
            fg="#89dceb",
            bg="#181825"
        )
        self.rag_prog_phase_lbl.pack(side="left")

        self.rag_prog_pct_lbl = tk.Label(
            rag_prog_hdr,
            text="0%",
            font=("Segoe UI", 9, "bold"),
            fg="#fab387",
            bg="#181825"
        )
        self.rag_prog_pct_lbl.pack(side="right")

        # Barra di progresso grafica determinata
        self.rag_progress_bar = ttk.Progressbar(
            self.rag_progress_frame,
            orient="horizontal",
            mode="determinate",
            maximum=100
        )
        self.rag_progress_bar.pack(fill="x", pady=(5, 4))

        # Dettaglio operazione corrente in tempo reale
        self.rag_prog_detail_lbl = tk.Label(
            self.rag_progress_frame,
            text="Pronto per l'indicizzazione. Clicca su '⚡ Indicizza RAG Ibrido' per generare la Knowledge Base.",
            font=("Segoe UI", 8),
            fg="#a6adc8",
            bg="#181825",
            anchor="w"
        )
        self.rag_prog_detail_lbl.pack(fill="x")

        self.context_file_var = tk.StringVar(value="")
        self.context_info_lbl = tk.Label(
            self.rag_group,
            text="I documenti vengono indicizzati in SQLite (.pi/rag/project_rag.db) e interrogati on-demand dall'LLM via tool `rag_query(query, module)` senza consumare contesto.",
            font=("Segoe UI", 8), fg="#a6adc8", bg="#1e1e2e", anchor="w"
        )
        self.context_info_lbl.pack(fill="x")

        self.populate_rag_tree()

        # ======================================================================
        # 6. SYS WIDGET LIVE (TELEMETRIA LLM REAL-TIME AL SECONDO)
        # ======================================================================
        self.sys_widget_group = ttk.LabelFrame(self.scrollable_content, text=" 6. 📊 Sys Widget Live (Telemetria LLM Real-Time al Secondo) ", padding=10)
        self.sys_widget_group.pack(fill="x", pady=6)

        sw_grid = tk.Frame(self.sys_widget_group, bg="#1e1e2e")
        sw_grid.pack(fill="x")
        for col in range(4):
            sw_grid.columnconfigure(col, weight=1)

        # Prefill
        tk.Label(sw_grid, text="Velocità Prefill:", fg="#89dceb", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=2)
        self.sw_prefill_lbl = tk.Label(sw_grid, text="-- t/s", fg="#fab387", bg="#1e1e2e", font=("Segoe UI", 10, "bold"))
        self.sw_prefill_lbl.grid(row=0, column=1, sticky="w", padx=4, pady=2)

        # Decode
        tk.Label(sw_grid, text="Velocità Decode:", fg="#89dceb", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=0, column=2, sticky="w", pady=2)
        self.sw_decode_lbl = tk.Label(sw_grid, text="-- t/s", fg="#a6e3a1", bg="#1e1e2e", font=("Segoe UI", 10, "bold"))
        self.sw_decode_lbl.grid(row=0, column=3, sticky="w", padx=4, pady=2)

        # Contesto
        tk.Label(sw_grid, text="Utilizzo Contesto:", fg="#cdd6f4", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=2)
        self.sw_ctx_lbl = tk.Label(sw_grid, text="-- / -- (--%)", fg="#cba6f7", bg="#1e1e2e", font=("Segoe UI", 9, "bold"))
        self.sw_ctx_lbl.grid(row=1, column=1, sticky="w", padx=4, pady=2)

        # Stato Slot
        tk.Label(sw_grid, text="Stato Inferenza:", fg="#cdd6f4", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=1, column=2, sticky="w", pady=2)
        self.sw_status_lbl = tk.Label(sw_grid, text="In attesa", fg="#a6adc8", bg="#1e1e2e", font=("Segoe UI", 9, "bold"))
        self.sw_status_lbl.grid(row=1, column=3, sticky="w", padx=4, pady=2)

        # Barra progresso contesto
        self.sw_prog = ttk.Progressbar(self.sys_widget_group, orient="horizontal", mode="determinate", maximum=100)
        self.sw_prog.pack(fill="x", pady=(6, 2))

        # Applica configurazione iniziale della modalità
        self.toggle_mode_ui()
        if hasattr(self, "populate_workflow_model_combos"):
            self.populate_workflow_model_combos()

    def toggle_mode_ui(self):
        """Alterna la visualizzazione tra Client Remoto e Server Locale senza nascondere parametri e workspace."""
        mode = self.op_mode_var.get()
        if mode == "client":
            self.server_model_group.pack_forget()
            self.net_group.pack_forget()
            self.client_model_group.pack(fill="x")

            self.start_btn.config(text="🚀 Avvia Little-Coder (Client)")
            self.stop_btn.config(text="🛑 Arresta LLM Remoto")
            self.logs_btn.config(text="📋 Log LLM Remoto")
            self.status_lbl.config(text="Modalità Client: inferenza delegata all'endpoint LLM selezionato.", fg="#89dceb")
        else:
            self.client_model_group.pack_forget()
            self.server_model_group.pack(fill="x")
            self.net_group.pack(fill="x", after=self.param_group)

            self.start_btn.config(text="🚀 Avvia Stack & Little-Coder (Locale)")
            self.stop_btn.config(text="🛑 Arresta Server Locale")
            self.logs_btn.config(text="📋 Log Server Locale")
            self.status_lbl.config(text="Modalità Server: esecuzione locale llama-server su GPU.", fg="#fab387")

    def check_remote_server(self):
        """Interroga l'endpoint HTTP configurato (OpenAI-compatibile, llama.cpp, Ollama, vLLM, LM Studio)
        per verificare la connettività e popolare dinamicamente la lista dei modelli disponibili."""
        raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8080/v1"
        if not raw_target.startswith("http://") and not raw_target.startswith("https://"):
            raw_target = f"http://{raw_target}"

        clean_base = raw_target.rstrip("/")
        candidates = []
        if clean_base.endswith("/v1"):
            candidates.append(f"{clean_base}/models")
            candidates.append(f"{clean_base[:-3]}/models")
        else:
            candidates.append(f"{clean_base}/v1/models")
            candidates.append(f"{clean_base}/models")

        self.client_status_lbl.config(text=f"Connessione a {clean_base} in corso...", fg="#89dceb")

        def _do_check():
            t0 = time.time()
            models_found = []
            error_msg = ""
            connected_url = ""

            for target_url in candidates:
                try:
                    req = urllib.request.Request(target_url, headers={"User-Agent": "LittleCoderClient", "Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=4) as resp:
                        latency = round((time.time() - t0) * 1000, 1)
                        data = json.loads(resp.read().decode())
                        # Supporto per payload OpenAI {"data": [{"id": ...}]}
                        if "data" in data and isinstance(data["data"], list):
                            for m in data["data"]:
                                mid = m.get("id") or m.get("name")
                                if mid: models_found.append(mid)
                        # Supporto per payload {"models": [...]} (Ollama / server manager)
                        elif "models" in data and isinstance(data["models"], list):
                            for m in data["models"]:
                                mid = m.get("display") or m.get("name") or m.get("id") or (m if isinstance(m, str) else "")
                                if mid: models_found.append(mid)
                        connected_url = target_url
                        error_msg = ""
                        break
                except Exception as e:
                    error_msg = str(e)

            def _update_ui():
                try:
                    if models_found:
                        # BUGFIX: la tendina 'Modelli presenti sul server' contiene SEMPRE le entry
                        # script di /Scrivania/Ai (aggancio script/parametri). I modelli live restano
                        # informativi nel banner di stato, senza sovrascrivere la selezione dell'utente.
                        preview = ", ".join(models_found[:2]) + (" ..." if len(models_found) > 2 else "")
                        self.client_status_lbl.config(
                            text=f"✅ Connesso ({latency} ms)! {len(models_found)} modello/i live su {clean_base}: {preview}",
                            fg="#a6e3a1"
                        )
                        self.status_lbl.config(text=f"Endpoint LLM pronto ({len(models_found)} modelli disponibili).", fg="#a6e3a1")
                    else:
                        if error_msg:
                            self.client_status_lbl.config(text=f"⚠️ Connessione fallita a {clean_base}: {error_msg}", fg="#f38ba8")
                            self.status_lbl.config(text="Impossibile raggiungere l'endpoint LLM.", fg="#f38ba8")
                        else:
                            self.client_status_lbl.config(text=f"✅ Connesso ({latency} ms), nessun modello restituito da /models.", fg="#fab387")
                except Exception:
                    pass

            self.task_queue.put(_update_ui)

        threading.Thread(target=_do_check, daemon=True).start()

    def update_net_labels(self):
        port = self.port_var.get().strip() or "8080"
        is_all = self.bind_all_var.get() if hasattr(self, "bind_all_var") else False
        if is_all:
            self.ip_lbl.config(text="🌐 Host di ascolto: 0.0.0.0 (tutte le interfacce)")
            self.url_lbl.config(text=f"🔗 Base URL: http://0.0.0.0:{port}/v1  (accessibile da rete)")
        else:
            self.ip_lbl.config(text="🌐 Host Locale: 127.0.0.1")
            self.url_lbl.config(text=f"🔗 Base URL: http://127.0.0.1:{port}/v1  (solo locale)")

    def on_close(self):
        # Gestisce la chiusura sicura quando l'utente clicca sulla 'X' in alto a destra.
        # Isola in blocchi protetti il salvataggio dei parametri e la distruzione della finestra
        # per garantire che la UI si chiuda sempre e il processo termini pulito.
        self.is_running = False
        try:
            # Rilascia l'evento di scorrimento rotellina globale per prevenire callback orfane
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass

        try:
            self.save_last_config()
        except Exception as e:
            safe_log(f"[WARN] Errore salvataggio config in on_close: {e}")

        try:
            self.destroy()
        except Exception:
            pass

        try:
            self.quit()
        except Exception:
            pass

        # Uscita definitiva del processo: garantisce l'arresto immediato di eventuali socket o thread
        # in background, impedendo che il processo rimanga orfano o appeso nel Task Manager di Windows.
        try:
            os._exit(0)
        except Exception:
            pass

    def get_models_history(self):
        if not os.path.exists(LAST_CONFIG_PATH):
            return {}
        try:
            with open(LAST_CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("models_history", {})
        except Exception:
            return {}

    def save_last_config(self):
        try:
            m = self.get_selected_model_info()
            model_key = m["name"] if m else self.model_var.get()
            history = self.get_models_history()

            current_params = {
                "ngl": self.ngl_var.get(),
                "ctx": self.ctx_var.get(),
                "out": self.out_var.get(),
                "reasoning": self.reasoning_var.get(),
                "cpu_moe": self.cpu_moe_var.get(),
                "port": self.port_var.get(),
                "flash_attn": self.flash_var.get(),
                "q4_kv": self.q4_kv_var.get(),
                "bind_all": self.bind_all_var.get() if hasattr(self, "bind_all_var") else False,
            }
            if model_key:
                history[model_key] = current_params

            if not hasattr(self, "model_overrides") or not isinstance(self.model_overrides, dict):
                self.model_overrides = {}

            cur_override = {
                "ngl": str(self.ngl_var.get()).strip(),
                "ctx": str(self.ctx_var.get()).strip(),
                "out": str(self.out_var.get()).strip(),
                "reasoning": str(self.reasoning_var.get()).strip(),
                "cpu_moe": str(self.cpu_moe_var.get()).strip(),
                "port": str(self.port_var.get()).strip(),
                "flash": bool(self.flash_var.get()),
                "q4_kv": bool(self.q4_kv_var.get()),
                "is_custom": True
            }
            if hasattr(self, "server_script_var") and self.server_script_var.get().strip():
                self.model_overrides[self.server_script_var.get().strip()] = cur_override
            if model_key:
                self.model_overrides[model_key] = cur_override

            cfg = {
                "op_mode": self.op_mode_var.get(),
                "remote_ip": self.remote_ip_var.get(),
                "remote_mgr_port": self.remote_mgr_port_var.get(),
                "remote_port": self.remote_port_var.get(),
                "remote_model": self.remote_model_var.get(),
                "selected_server_script": self.server_script_var.get() if hasattr(self, "server_script_var") else "",
                "workflow_mode": self.workflow_mode_var.get() if hasattr(self, "workflow_mode_var") else "single",
                "workflow_planner_model": self.workflow_planner_var.get() if hasattr(self, "workflow_planner_var") else "",
                "workflow_coder_model": self.workflow_coder_var.get() if hasattr(self, "workflow_coder_var") else "",
                "model_overrides": getattr(self, "model_overrides", {}),
                "memory_port": self.memory_port_var.get() if hasattr(self, "memory_port_var") else "8085",
                "auto_switch": self.auto_switch_var.get(),
                "model_display": self.model_var.get(),
                "model_path": m["path"] if m else "",
                "model_name": m["name"] if m else "",
                "workdir": self.workdir_var.get(),
                "context_file": self.context_file_var.get(),
                "skills_file": self.skills_file_var.get() if hasattr(self, "skills_file_var") else "",
                **current_params,
                "models_history": history
            }
            os.makedirs(os.path.dirname(LAST_CONFIG_PATH), exist_ok=True)
            with open(LAST_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2)
            safe_log(f"[INFO] Configurazione salvata in {LAST_CONFIG_PATH}")
            return True
        except Exception as e:
            safe_log(f"[WARN] Impossibile salvare last_gui_config: {e}")
            return False

    def manual_save_config(self):
        cur_script = self.server_script_var.get().strip() if hasattr(self, "server_script_var") else ""
        m = self.get_selected_model_info()
        cur_override = {
            "ngl": str(self.ngl_var.get()).strip(),
            "ctx": str(self.ctx_var.get()).strip(),
            "out": str(self.out_var.get()).strip(),
            "reasoning": str(self.reasoning_var.get()).strip(),
            "cpu_moe": str(self.cpu_moe_var.get()).strip(),
            "port": str(self.port_var.get()).strip(),
            "flash": bool(self.flash_var.get()),
            "q4_kv": bool(self.q4_kv_var.get()),
            "is_custom": True
        }
        if not hasattr(self, "model_overrides") or not isinstance(self.model_overrides, dict):
            self.model_overrides = {}
        if cur_script:
            self.model_overrides[cur_script] = cur_override
        if m and m.get("name"):
            self.model_overrides[m["name"]] = cur_override

        if self.save_last_config():
            try:
                ctx = parse_context_size(self.ctx_var.get())
                max_out = parse_max_out(self.out_var.get())
                reasoning = int(self.reasoning_var.get().strip() or "0")
                if self.op_mode_var.get() == "client":
                    model_name = self.remote_model_var.get().strip()
                    model_stem = os.path.splitext(model_name)[0]
                    model_id = "".join(c if c.isalnum() else "-" for c in model_stem.lower()).strip("-")
                    remote_ip = self.remote_ip_var.get().strip() or "127.0.0.1"
                    llm_port = self.remote_port_var.get().strip() or "8080"
                    endpoint = f"http://{remote_ip}:{llm_port}/v1"
                else:
                    m = self.get_selected_model_info()
                    if m:
                        model_name = m["name"]
                        model_stem = os.path.splitext(model_name)[0]
                        model_id = "".join(c if c.isalnum() else "-" for c in model_stem.lower()).strip("-")
                        port = self.port_var.get().strip() or "8080"
                        endpoint = f"http://127.0.0.1:{port}/v1"
                    else:
                        model_name = ""
                        model_id = ""
                        endpoint = ""
                if model_id:
                    self.update_models_json(model_id, model_name, endpoint, ctx, max_out, reasoning > 0)
            except Exception as e:
                safe_log(f"[WARN] Errore sincronizzazione parametri: {e}")

            if cur_script:
                self.apply_model_params_to_ui(cur_script)
            self.status_lbl.config(text=f"Parametri salvati con successo per i prossimi riavvii! (Ctx: {self.ctx_var.get()})", fg="#a6e3a1")
            messagebox.showinfo("Configurazione Salvata", f"Tutti i parametri e il contesto ({self.ctx_var.get()} token) di Little-Coder sono stati memorizzati con successo.")

    def load_last_config(self):
        if not os.path.exists(LAST_CONFIG_PATH):
            return False
        try:
            with open(LAST_CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)

            if "op_mode" in cfg:
                self.op_mode_var.set(cfg["op_mode"])
            if "remote_ip" in cfg:
                self.remote_ip_var.set(cfg["remote_ip"])
            if "remote_mgr_port" in cfg:
                self.remote_mgr_port_var.set(cfg["remote_mgr_port"])
            if "remote_port" in cfg:
                self.remote_port_var.set(cfg["remote_port"])
            if "remote_model" in cfg:
                # BUGFIX: ripristina solo se è un'entry script valida (mai un nome grezzo .gguf,
                # che romperebbe l'aggancio script/parametri della tendina)
                saved_rm = cfg["remote_model"]
                if any(s["name"] == saved_rm for s in self.server_scripts):
                    self.remote_model_var.set(saved_rm)
            if "model_overrides" in cfg and isinstance(cfg["model_overrides"], dict):
                self.model_overrides = cfg["model_overrides"]
            if "selected_server_script" in cfg and hasattr(self, "server_script_var"):
                saved_script = cfg["selected_server_script"]
                if any(s["name"] == saved_script for s in self.server_scripts):
                    self.server_script_var.set(saved_script)
            if "workflow_mode" in cfg and hasattr(self, "workflow_mode_var"):
                self.workflow_mode_var.set(cfg["workflow_mode"])
            if "workflow_planner_model" in cfg and hasattr(self, "workflow_planner_var"):
                self.workflow_planner_var.set(cfg["workflow_planner_model"])
            if "workflow_coder_model" in cfg and hasattr(self, "workflow_coder_var"):
                self.workflow_coder_var.set(cfg["workflow_coder_model"])
            if "memory_port" in cfg and hasattr(self, "memory_port_var"):
                self.memory_port_var.set(cfg["memory_port"])
            if "auto_switch" in cfg:
                self.auto_switch_var.set(bool(cfg["auto_switch"]))

            saved_path = cfg.get("model_path")
            saved_name = cfg.get("model_name")
            saved_disp = cfg.get("model_display")
            matched = None
            if saved_path:
                for m in self.models_list:
                    if m["path"] == saved_path:
                        matched = m
                        break
            if not matched and saved_name:
                for m in self.models_list:
                    if m["name"] == saved_name:
                        matched = m
                        break
            if not matched and saved_disp:
                for m in self.models_list:
                    if m["display"] == saved_disp:
                        matched = m
                        break

            if matched:
                self.model_var.set(matched["display"])
            elif self.models_list:
                self.model_var.set(self.models_list[0]["display"])

            saved_ctx = str(cfg.get("ctx", ""))
            if "ngl" in cfg: self.ngl_var.set(str(cfg["ngl"]))
            if "ctx" in cfg: self.ctx_var.set(saved_ctx)
            if "out" in cfg: self.out_var.set(str(cfg["out"]))
            if "reasoning" in cfg: self.reasoning_var.set(str(cfg["reasoning"]))
            if "cpu_moe" in cfg: self.cpu_moe_var.set(str(cfg["cpu_moe"]))
            if "port" in cfg: self.port_var.set(str(cfg["port"]))
            if "flash_attn" in cfg: self.flash_var.set(bool(cfg["flash_attn"]))
            if "q4_kv" in cfg: self.q4_kv_var.set(bool(cfg["q4_kv"]))
            if "bind_all" in cfg and hasattr(self, "bind_all_var"): self.bind_all_var.set(bool(cfg["bind_all"]))
            elif "tailscale" in cfg and hasattr(self, "bind_all_var"): self.bind_all_var.set(bool(cfg["tailscale"]))
            if "workdir" in cfg and os.path.exists(cfg["workdir"]):
                self.workdir_var.set(cfg["workdir"])
            if "context_file" in cfg and cfg["context_file"] and os.path.isfile(cfg["context_file"]):
                self.context_file_var.set(cfg["context_file"])
                self.update_context_info_label()
            if "skills_file" in cfg and cfg["skills_file"]:
                saved_sk = cfg["skills_file"]
                if os.path.isfile(saved_sk) and hasattr(self, "skills_file_var"):
                    self.skills_file_var.set(saved_sk)
                    if hasattr(self, "skills_info_lbl"):
                        self.skills_info_lbl.config(
                            text=f"Linee guida/Skill attive: {os.path.basename(saved_sk)} ({saved_sk})",
                            fg="#a6e3a1"
                        )

            if hasattr(self, "server_script_var"):
                self.apply_model_params_to_ui(self.server_script_var.get())
                cur_override = self.model_overrides.get(self.server_script_var.get()) if hasattr(self, "model_overrides") else None
                if saved_ctx and (not cur_override or not cur_override.get("is_custom")):
                    self.ctx_var.set(saved_ctx)

            self.update_net_labels()
            self.toggle_mode_ui()
            if hasattr(self, "populate_workflow_model_combos"):
                self.populate_workflow_model_combos()
            self.status_lbl.config(text="Parametri dell'ultima sessione caricati con successo.", fg="#a6e3a1")
            return True
        except Exception as e:
            safe_log(f"[WARN] Impossibile caricare last_gui_config: {e}")
            return False

    def on_model_selected(self, event=None):
        m = self.get_selected_model_info()
        if not m:
            return
        model_key = m["name"]
        history = self.get_models_history()
        if model_key in history:
            saved = history[model_key]
            if "ngl" in saved: self.ngl_var.set(str(saved["ngl"]))
            if "ctx" in saved: self.ctx_var.set(str(saved["ctx"]))
            if "out" in saved: self.out_var.set(str(saved["out"]))
            if "reasoning" in saved: self.reasoning_var.set(str(saved["reasoning"]))
            if "cpu_moe" in saved: self.cpu_moe_var.set(str(saved["cpu_moe"]))
            if "port" in saved: self.port_var.set(str(saved["port"]))
            if "flash_attn" in saved: self.flash_var.set(bool(saved["flash_attn"]))
            if "q4_kv" in saved: self.q4_kv_var.set(bool(saved["q4_kv"]))
            if "bind_all" in saved and hasattr(self, "bind_all_var"): self.bind_all_var.set(bool(saved["bind_all"]))
            elif "tailscale" in saved and hasattr(self, "bind_all_var"): self.bind_all_var.set(bool(saved["tailscale"]))
            self.update_net_labels()
            self.status_lbl.config(text=f"Parametri memorizzati per '{m['name']}' ripristinati.", fg="#a6e3a1")
        else:
            self.apply_model_defaults(select_model=False)

        # Sincronizza ruoli Trio se in modalità single
        if hasattr(self, "workflow_mode_var") and self.workflow_mode_var.get() == "single":
            if hasattr(self, "workflow_planner_var"):
                self.workflow_planner_var.set(m["name"])
            if hasattr(self, "workflow_coder_var"):
                self.workflow_coder_var.set(m["name"])
            if hasattr(self, "on_workflow_mode_changed"):
                self.on_workflow_mode_changed()

    def browse_model_file(self):
        f = filedialog.askopenfilename(
            title="Seleziona Modello GGUF",
            initialdir=MODELS_DIR,
            filetypes=[("Modelli GGUF", "*.gguf"), ("Tutti i file", "*.*")]
        )
        if f:
            size_gb = round(os.path.getsize(f) / (1024**3), 1)
            name = os.path.basename(f)
            display = f"{name} ({size_gb} GB)"
            entry = {"name": name, "path": f, "size": f"{size_gb} GB", "display": display}
            self.models_list.append(entry)
            self.model_combo["values"] = [m["display"] for m in self.models_list]
            self.model_var.set(display)
            self.on_model_selected()
            if hasattr(self, "populate_workflow_model_combos"):
                self.populate_workflow_model_combos()

    def get_all_available_workflow_models(self):
        """Restituisce una lista unificata di opzioni modello disponibili (script del server + file GGUF locali)."""
        options = []
        seen = set()
        for s in getattr(self, "server_scripts", []):
            name = s.get("name", "").strip()
            if name and name not in seen:
                seen.add(name)
                options.append(name)
        for m in getattr(self, "models_list", []):
            name = m.get("name", "").strip()
            if name and name not in seen:
                seen.add(name)
                options.append(name)
        return options

    def resolve_model_id(self, identifier: str) -> str:
        """Risolve un identificatore di modello (nome file, display name, nome script o ID)
        in un ID modello standardizzato compatibile con llamacpp/{model_id} e models.json."""
        if not identifier:
            return ""
        ident = identifier.strip()
        if ident.startswith("llamacpp/"):
            ident = ident[len("llamacpp/"):]

        # Riconoscimento rapido per keyword famose
        ident_lower = ident.lower()
        if "kat" in ident_lower:
            return "qwen3-8-kat-agentworld-35b-a3b-coder-q5-k-m"
        elif "qwen3.8-27" in ident_lower or "qwen 3.8 27b" in ident_lower:
            return "qwen3-8-27b-q4-0"
        elif "max-neo" in ident_lower or ("turbo" in ident_lower and "lfm" in ident_lower):
            return "lfm2-5-24b-a2b-tbrill-max-neo-q8-0"
        elif "liquid" in ident_lower:
            return "liquid-lfm2.5-24b"

        # 1. Controlla in server_scripts
        for s in getattr(self, "server_scripts", []):
            if s.get("name") == ident or s.get("script") == ident:
                s_name = s.get("name", "")
                s_script = s.get("script", "").lower()
                if "qwen38_kat" in s_script or "kat" in s_name.lower():
                    return "qwen3-8-kat-agentworld-35b-a3b-coder-q5-k-m"
                elif "qwen3.8-27" in s_script or "qwen 3.8 27b" in s_name.lower():
                    return "qwen3-8-27b-q4-0"
                elif "lfm25_24b_turbo" in s_script or "max-neo" in s_name.lower():
                    return "lfm2-5-24b-a2b-tbrill-max-neo-q8-0"
                elif "lfm25_24b" in s_script or "liquid" in s_name.lower():
                    return "liquid-lfm2.5-24b"
                elif "ornith15_35b" in s_script or "ornith" in s_name.lower():
                    return "ornith-1-5-35b"
                stem = os.path.splitext(os.path.basename(s.get("script", s_name)))[0].replace("run_", "")
                return "".join(c if c.isalnum() else "-" for c in stem.lower()).strip("-")

        # 2. Controlla in models_list
        for m in getattr(self, "models_list", []):
            if m.get("display") == ident or m.get("name") == ident or m.get("path") == ident:
                stem = os.path.splitext(m.get("name", ""))[0]
                return "".join(c if c.isalnum() else "-" for c in stem.lower()).strip("-")

        # 3. Controlla nei modelli definiti in models.json
        try:
            for cfg_path in [CONFIG_PATH, os.path.join(REPO_DIR, "models.json")]:
                if os.path.isfile(cfg_path):
                    with open(cfg_path, "r", encoding="utf-8") as f:
                        cfg_data = json.load(f)
                    for m in cfg_data.get("providers", {}).get("llamacpp", {}).get("models", []):
                        if m.get("id") == ident or m.get("name") == ident:
                            return m["id"]
        except Exception:
            pass

        # 4. Fallback: pulizia caratteri speciali
        stem = os.path.splitext(os.path.basename(ident))[0]
        if "(" in stem:
            stem = stem.split("(")[0].strip()
        clean = "".join(c if c.isalnum() else "-" for c in stem.lower()).strip("-")
        return clean or ident.lower()

    def populate_workflow_model_combos(self):
        """Popola le tendine di Planner e Developer con i modelli disponibili."""
        options = self.get_all_available_workflow_models()
        if not options:
            return

        if hasattr(self, "workflow_planner_combo"):
            self.workflow_planner_combo["values"] = options
        if hasattr(self, "workflow_coder_combo"):
            self.workflow_coder_combo["values"] = options

        current_main = ""
        if hasattr(self, "op_mode_var") and self.op_mode_var.get() == "client":
            if hasattr(self, "server_script_var") and self.server_script_var.get():
                current_main = self.server_script_var.get()
            elif hasattr(self, "remote_model_var") and self.remote_model_var.get():
                current_main = self.remote_model_var.get()
        else:
            m = self.get_selected_model_info() if hasattr(self, "get_selected_model_info") else None
            if m:
                current_main = m.get("name", "")

        if hasattr(self, "workflow_planner_var"):
            p_val = self.workflow_planner_var.get()
            if not p_val or p_val not in options:
                if current_main and current_main in options:
                    self.workflow_planner_var.set(current_main)
                elif options:
                    self.workflow_planner_var.set(options[0])

        mode = self.workflow_mode_var.get() if hasattr(self, "workflow_mode_var") else "single"
        if mode == "single":
            if hasattr(self, "workflow_coder_var") and hasattr(self, "workflow_planner_var"):
                self.workflow_coder_var.set(self.workflow_planner_var.get())
        else:
            if hasattr(self, "workflow_coder_var"):
                c_val = self.workflow_coder_var.get()
                if not c_val or c_val not in options:
                    liquid_opt = next((o for o in options if "lfm" in o.lower() or "liquid" in o.lower()), None)
                    if liquid_opt:
                        self.workflow_coder_var.set(liquid_opt)
                    elif len(options) > 1:
                        self.workflow_coder_var.set(options[1])
                    elif options:
                        self.workflow_coder_var.set(options[0])

        self.on_workflow_mode_changed()

    def on_workflow_mode_changed(self):
        """Gestisce il cambio radio tra 'Modello Unico' e 'Ruoli Separati'."""
        mode = self.workflow_mode_var.get() if hasattr(self, "workflow_mode_var") else "single"
        if mode == "single":
            if hasattr(self, "workflow_coder_combo"):
                self.workflow_coder_combo.config(state="disabled")
            if hasattr(self, "workflow_coder_var") and hasattr(self, "workflow_planner_var"):
                self.workflow_coder_var.set(self.workflow_planner_var.get())
            if hasattr(self, "workflow_coder_hint_lbl"):
                self.workflow_coder_hint_lbl.config(
                    text="Stesso modello del Planner (Nessuno swap VRAM)",
                    fg="#6c7086"
                )
            if hasattr(self, "workflow_banner_lbl"):
                self.workflow_banner_lbl.config(
                    text="🟢 Modalità Monolitica: Little-Coder eseguirà tutto il ciclo con lo stesso modello senza alcuno swap in VRAM.",
                    fg="#a6e3a1"
                )
        else:
            if hasattr(self, "workflow_coder_combo"):
                self.workflow_coder_combo.config(state="readonly")
            if hasattr(self, "workflow_coder_hint_lbl"):
                self.workflow_coder_hint_lbl.config(
                    text="Turni 2-N: Developer & Critic (Swappato in VRAM)",
                    fg="#fab387"
                )
            p_name = self.workflow_planner_var.get() if hasattr(self, "workflow_planner_var") else ""
            c_name = self.workflow_coder_var.get() if hasattr(self, "workflow_coder_var") else ""
            if hasattr(self, "workflow_banner_lbl"):
                self.workflow_banner_lbl.config(
                    text=f"🔄 Hot-Swap VRAM Abilitato: Planner [{p_name}] ➔ Developer [{c_name}] al Turno 2.",
                    fg="#fab387"
                )

    def on_workflow_planner_selected(self, event=None):
        mode = self.workflow_mode_var.get() if hasattr(self, "workflow_mode_var") else "single"
        if mode == "single":
            if hasattr(self, "workflow_coder_var") and hasattr(self, "workflow_planner_var"):
                self.workflow_coder_var.set(self.workflow_planner_var.get())
        self.on_workflow_mode_changed()

    def on_workflow_coder_selected(self, event=None):
        self.on_workflow_mode_changed()

    def browse_work_dir(self):
        d = filedialog.askdirectory(title="Seleziona Cartella di Lavoro Progetto", initialdir=self.workdir_var.get())
        if d:
            self.workdir_var.set(d)
            # Allinea immediatamente lo stato dell'indice RAG per la nuova cartella
            self.update_rag_index_status()

    def browse_context_file(self):
        """Apre il file dialog per selezionare un documento Markdown (.md) da usare come Contesto e Skill."""
        init_dir = self.workdir_var.get() if os.path.exists(self.workdir_var.get()) else HOME
        f = filedialog.askopenfilename(
            title="Seleziona Documento di Contesto & Linee Guida (.md)",
            filetypes=[("File Markdown", "*.md"), ("Tutti i file", "*.*")],
            initialdir=init_dir
        )
        if f:
            self.context_file_var.set(os.path.normpath(f))
            self.update_context_info_label()

    def clear_context_file(self):
        """Azzera il file di contesto selezionato."""
        self.context_file_var.set("")
        self.update_context_info_label()

    def update_context_info_label(self):
        """Aggiorna l'etichetta descrittiva del contesto / skill mostrando dimensione e nome del file caricato."""
        f = self.context_file_var.get().strip()
        if f and os.path.isfile(f):
            try:
                size_kb = round(os.path.getsize(f) / 1024, 1)
                name = os.path.basename(f)
                self.context_info_lbl.config(
                    text=f"[OK] Skill Attiva: '{name}' ({size_kb} KB) — Verrà caricata all'avvio come Skill e linee guida di sviluppo.",
                    fg="#a6e3a1"
                )
            except Exception:
                self.context_info_lbl.config(text=f"[OK] File selezionato: {f}", fg="#a6e3a1")
        else:
            self.context_info_lbl.config(
                text="Nessun file di contesto caricato (opzionale). Carica documenti nel RAG per istruire il modello sugli standard di progetto.",
                fg="#a6adc8"
            )

    def load_rag_registry(self):
        """Carica l'elenco dei documenti registrati nella Knowledge Base RAG di Little-Coder."""
        if os.path.exists(RAG_REGISTRY_PATH):
            try:
                with open(RAG_REGISTRY_PATH, "r", encoding="utf-8") as f:
                    docs = json.load(f)
                    if isinstance(docs, list):
                        # Filtra solo i documenti ancora esistenti su disco
                        return [d for d in docs if isinstance(d, dict) and os.path.isfile(d.get("path", ""))]
            except Exception as e:
                safe_log(f"[WARN] Impossibile caricare RAG registry: {e}")
        return []

    def save_rag_registry(self):
        """Salva l'elenco dei documenti RAG nel file di configurazione."""
        try:
            os.makedirs(os.path.dirname(RAG_REGISTRY_PATH), exist_ok=True)
            with open(RAG_REGISTRY_PATH, "w", encoding="utf-8") as f:
                json.dump(self.rag_documents, f, indent=2)
            safe_log(f"[INFO] RAG registry salvato in {RAG_REGISTRY_PATH} ({len(self.rag_documents)} doc)")
        except Exception as e:
            safe_log(f"[WARN] Impossibile salvare RAG registry: {e}")

    def browse_skills_file(self):
        """Seleziona un file personalizzato di skill o linee guida di sviluppo (.md)."""
        init_dir = self.workdir_var.get() if os.path.exists(self.workdir_var.get()) else HOME
        f = filedialog.askopenfilename(
            title="Seleziona File di Skill / Linee Guida di Sviluppo",
            filetypes=[("Markdown Skill & Guidelines", "*.md"), ("Tutti i file", "*.*")],
            initialdir=init_dir
        )
        if f and os.path.isfile(f):
            norm_f = os.path.normpath(f)
            self.skills_file_var.set(norm_f)
            if hasattr(self, "skills_info_lbl"):
                self.skills_info_lbl.config(
                    text=f"Linee guida/Skill attive: {os.path.basename(norm_f)} ({norm_f})",
                    fg="#a6e3a1"
                )
            self.status_lbl.config(text=f"Linee guida/Skill impostate su: {os.path.basename(norm_f)}", fg="#a6e3a1")
            self.save_last_config()

    def reset_skills_file(self):
        """Ripristina la configurazione predefinita delle Skill (AGENTS.md con Trio Loop)."""
        self.skills_file_var.set("")
        if hasattr(self, "skills_info_lbl"):
            self.skills_info_lbl.config(
                text="Le Skill definiscono come lavora l'agente (ruoli Planner-Coder-Critic, regole di modifica chirurgica, protocolli di review).",
                fg="#a6adc8"
            )
        self.status_lbl.config(text="Linee guida/Skill ripristinate al default AGENTS.md (Trio Loop standard).", fg="#89dceb")
        self.save_last_config()

    def populate_rag_tree(self):
        """Aggiorna la tabella grafica dei documenti RAG con colonna modulo/microservizio."""
        if not hasattr(self, "rag_tree"):
            return
        for item in self.rag_tree.get_children():
            self.rag_tree.delete(item)

        total_bytes = 0
        for doc in self.rag_documents:
            path = doc.get("path", "")
            if not os.path.isfile(path):
                continue
            name = doc.get("name") or os.path.basename(path)
            mod = doc.get("module") or (rag_engine.detect_module(name, path) if HAVE_RAG_ENGINE else "generale")
            doc["module"] = mod
            ext = os.path.splitext(name)[1].lower() or "file"
            sz = doc.get("size", "0 KB")
            try:
                total_bytes += os.path.getsize(path)
            except Exception:
                pass
            self.rag_tree.insert("", "end", values=(name, mod, ext, sz, path))

        total_kb = round(total_bytes / 1024, 1)
        count = len(self.rag_documents)
        if count > 0:
            self.rag_count_lbl.config(
                text=f"📚 Knowledge Base: {count} documenti ({total_kb} KB totali)",
                fg="#a6e3a1"
            )
            self.context_info_lbl.config(
                text=f"Pronto: {count} documenti. Clicca su '⚡ Indicizza RAG Ibrido' per aggiornare il database vettoriale e BM25.",
                fg="#a6e3a1"
            )
        else:
            self.rag_count_lbl.config(
                text="📚 Knowledge Base: 0 documenti indicizzati",
                fg="#89dceb"
            )
            self.context_info_lbl.config(
                text="Nessun documento caricato. Usa '➕ Aggiungi File...' per inserire specifiche o capitolati di progetto.",
                fg="#a6adc8"
            )

        # Allinea lo stato della barra di progresso e telemetria SQLite
        self.update_rag_index_status()

    def update_rag_index_status(self):
        """
        Verifica la presenza e la consistenza del database SQLite locale (.pi/rag/project_rag.db)
        e sincronizza la barra di progresso e le label di stato.
        
        MOTIVAZIONE ARCHITETTURALE:
        Mantiene l'utente costantemente informato sulla prontezza dell'indice: se il file .db
        è già presente sul disco mostra il conteggio dei chunk e porta la progress bar al 100%,
        altrimenti indica chiaramente la necessità di avviare l'indicizzazione.
        """
        if not hasattr(self, "rag_progress_bar") or getattr(self, "is_indexing_rag", False):
            return

        work_dir = self.workdir_var.get().strip() if hasattr(self, "workdir_var") else ""
        db_path = os.path.join(work_dir, ".pi", "rag", "project_rag.db") if work_dir else ""

        if db_path and os.path.isfile(db_path):
            try:
                db_kb = round(os.path.getsize(db_path) / 1024, 1)
                chunks_cnt = 0
                try:
                    import sqlite3
                    with sqlite3.connect(db_path) as conn:
                        cur = conn.cursor()
                        cur.execute("SELECT count(*) FROM rag_chunks")
                        chunks_cnt = cur.fetchone()[0]
                except Exception:
                    pass

                self.rag_progress_bar['value'] = 100
                self.rag_prog_pct_lbl.config(text="100%", fg="#a6e3a1")
                self.rag_prog_phase_lbl.config(
                    text=f"Stato RAG: Indice SQLite Pronto ({chunks_cnt} chunk indicizzati)",
                    fg="#a6e3a1"
                )
                self.rag_prog_detail_lbl.config(
                    text=f"Database: {db_path} ({db_kb} KB). Ricerca ibrida FTS5 + Dense Embeddings pronta.",
                    fg="#a6e3a1"
                )
            except Exception:
                pass
        else:
            self.rag_progress_bar['value'] = 0
            self.rag_prog_pct_lbl.config(text="0%", fg="#fab387")
            doc_cnt = len(getattr(self, "rag_documents", []))
            if doc_cnt > 0:
                self.rag_prog_phase_lbl.config(text="Stato RAG: Documenti pronti da indicizzare", fg="#fab387")
                self.rag_prog_detail_lbl.config(
                    text=f"{doc_cnt} documenti registrati. Clicca su '⚡ Indicizza RAG Ibrido' per generare l'indice.",
                    fg="#fab387"
                )
            else:
                self.rag_prog_phase_lbl.config(text="Stato RAG: Nessun documento registrato", fg="#89dceb")
                self.rag_prog_detail_lbl.config(
                    text="Aggiungi file o cartelle alla tabella sopra per poter indicizzare.",
                    fg="#a6adc8"
                )

    def add_rag_files(self):
        """Apre un file dialog multi-selezione per aggiungere documenti al RAG."""
        init_dir = self.workdir_var.get() if os.path.exists(self.workdir_var.get()) else HOME
        files = filedialog.askopenfilenames(
            title="Seleziona Documenti da inserire nella Knowledge Base RAG",
            filetypes=[
                ("Tutti i documenti (*.pdf, *.md, *.docx, *.xlsx, ...)", "*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.csv;*.pptx;*.ppt;*.md;*.markdown;*.txt;*.odt;*.ods;*.odp;*.rtf;*.jpg;*.jpeg;*.png;*.bmp;*.gif;*.webp"),
                ("Documenti PDF (*.pdf)", "*.pdf"),
                ("Documentazione Markdown (*.md, *.markdown)", "*.md;*.markdown"),
                ("Documenti Word (*.docx, *.doc, *.odt, *.rtf)", "*.docx;*.doc;*.odt;*.rtf"),
                ("Excel & Fogli di Calcolo (*.xlsx, *.xls, *.csv, *.ods)", "*.xlsx;*.xls;*.csv;*.ods"),
                ("Presentazioni PowerPoint (*.pptx, *.ppt, *.odp)", "*.pptx;*.ppt;*.odp"),
                ("Testo Semplice & Note (*.txt)", "*.txt"),
                ("Schemi & Immagini OCR (*.jpg, *.png, *.jpeg, *.webp)", "*.jpg;*.jpeg;*.png;*.bmp;*.gif;*.webp"),
                ("Tutti i file (*.*)", "*.*")
            ],
            initialdir=init_dir
        )
        if not files:
            return

        added_count = 0
        skipped_code_files = []
        existing_paths = {os.path.normpath(d.get("path", "")) for d in self.rag_documents}
        for f in files:
            norm_f = os.path.normpath(f)
            if norm_f in existing_paths or not os.path.isfile(norm_f):
                continue
            fname = os.path.basename(norm_f)
            ext = os.path.splitext(fname)[1].lower()
            # MOTIVAZIONE: Rifiuta automaticamente sorgenti di codice (.py, .java, ecc.) per non inquinare il RAG
            if ext in RAG_CODE_EXTENSIONS:
                skipped_code_files.append(fname)
                continue
            if ext not in RAG_DOCUMENT_EXTENSIONS:
                continue
            try:
                st = os.stat(norm_f)
                sz_kb = f"{round(st.st_size / 1024, 1)} KB"
                dt = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
                mod = rag_engine.detect_module(fname, norm_f) if HAVE_RAG_ENGINE else "generale"
                self.rag_documents.append({
                    "name": fname,
                    "module": mod,
                    "path": norm_f,
                    "size": sz_kb,
                    "date": dt
                })
                existing_paths.add(norm_f)
                added_count += 1
            except Exception as e:
                safe_log(f"[WARN] Errore lettura metadati file {norm_f}: {e}")

        if skipped_code_files:
            msg_warn = f"Sono stati ignorati {len(skipped_code_files)} file di codice sorgente (.py, ecc.):\n" + ", ".join(skipped_code_files[:8])
            if len(skipped_code_files) > 8:
                msg_warn += f"\n...e altri {len(skipped_code_files) - 8} file."
            messagebox.showinfo("File Codice Esclusi", msg_warn)

        if added_count > 0:
            self.save_rag_registry()
            self.populate_rag_tree()
            self.status_lbl.config(text=f"Aggiunti {added_count} documenti alla Knowledge Base RAG!", fg="#a6e3a1")
            self.rebuild_hybrid_rag_index()

    def add_rag_folder(self):
        """
        Importa ricorsivamente ESCLUSIVAMENTE documenti validi (PDF, Markdown, Word, Excel,
        PowerPoint, TXT, immagini diagrammi) da una cartella, escludendo automaticamente qualsiasi
        file di codice sorgente (.py, .java, .ts, ecc.) e cartelle di build/cache.
        """
        init_dir = self.workdir_var.get() if os.path.exists(self.workdir_var.get()) else HOME
        folder = filedialog.askdirectory(title="Seleziona Cartella Documenti RAG", initialdir=init_dir)
        if not folder or not os.path.isdir(folder):
            return

        added_count = 0
        skipped_code_count = 0
        existing_paths = {os.path.normpath(d.get("path", "")) for d in self.rag_documents}

        for root, dirs, files in os.walk(folder):
            # MOTIVAZIONE ARCHITETTURALE: Pruning dinamico dell'albero di directory.
            # Rimuovendo sul posto le cartelle di build, moduli npm e cache da 'dirs',
            # os.walk evita di scendere ricorsivamente in decine di migliaia di file irrilevanti,
            # riducendo il tempo di scansione da minuti a pochi millisecondi.
            dirs[:] = [
                d for d in dirs
                if d.lower() not in RAG_EXCLUDED_DIRS and not d.startswith(".")
            ]

            for fname in files:
                ext = os.path.splitext(fname)[1].lower()

                # Esclusione categorica file di codice sorgente, script e build
                if ext in RAG_CODE_EXTENSIONS:
                    skipped_code_count += 1
                    continue

                # Ammette esclusivamente formati documentali ufficiali
                if ext in RAG_DOCUMENT_EXTENSIONS:
                    full_p = os.path.normpath(os.path.join(root, fname))
                    if full_p in existing_paths or not os.path.isfile(full_p):
                        continue
                    try:
                        st = os.stat(full_p)
                        sz_kb = f"{round(st.st_size / 1024, 1)} KB"
                        dt = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
                        mod = rag_engine.detect_module(fname, full_p) if HAVE_RAG_ENGINE else "generale"
                        self.rag_documents.append({
                            "name": fname,
                            "module": mod,
                            "path": full_p,
                            "size": sz_kb,
                            "date": dt
                        })
                        existing_paths.add(full_p)
                        added_count += 1
                    except Exception:
                        pass

        if added_count > 0:
            self.save_rag_registry()
            self.populate_rag_tree()
            info_msg = f"Importati {added_count} documenti (PDF, Markdown, Word, Excel, TXT)."
            if skipped_code_count > 0:
                info_msg += f" Ignorati {skipped_code_count} file di codice sorgente (.py, ecc.)."
            self.status_lbl.config(text=info_msg, fg="#a6e3a1")
            self.rebuild_hybrid_rag_index()
        else:
            if skipped_code_count > 0:
                messagebox.showinfo(
                    "Nessun documento idoneo",
                    f"Nessun nuovo documento supportato (PDF, Word, Excel, Markdown, PowerPoint, TXT) trovato nella cartella.\n\n"
                    f"Sono stati ignorati automaticamente {skipped_code_count} file di codice sorgente / build (.py, .java, ecc.)."
                )
            else:
                messagebox.showinfo(
                    "Nessun nuovo documento",
                    "Nessun nuovo file documentale trovato nella cartella selezionata.\n\n"
                    "Formati ammessi: PDF (.pdf), Word (.docx, .doc, .odt), Excel (.xlsx, .xls, .csv), "
                    "PowerPoint (.pptx), Markdown (.md), Note (.txt) e immagini diagrammi (.png, .jpg, .jpeg, .webp)."
                )

    def purge_code_from_rag(self):
        """
        Rimuove automaticamente dalla Knowledge Base RAG tutti i file di codice sorgente
        (.py, .java, .ts, .js, .json, .xml, ecc.) eventualmente caricati in precedenza,
        mantenendo esclusivamente documenti idonei (PDF, Markdown, Word, Excel, TXT, immagini).
        """
        if not self.rag_documents:
            messagebox.showinfo("Knowledge Base Vuota", "Nessun documento registrato nella Knowledge Base.")
            return

        code_docs = []
        valid_docs = []
        for d in self.rag_documents:
            path = d.get("path", "")
            ext = os.path.splitext(path)[1].lower()
            if ext in RAG_CODE_EXTENSIONS or ext not in RAG_DOCUMENT_EXTENSIONS:
                code_docs.append(d)
            else:
                valid_docs.append(d)

        if not code_docs:
            messagebox.showinfo(
                "Knowledge Base Pulita",
                f"Tutti i {len(self.rag_documents)} documenti presenti nella Knowledge Base sono documenti idonei "
                "(PDF, Markdown, Word, Excel, TXT o immagini).\nNessun file di codice sorgente (.py, .java, ecc.) rilevato."
            )
            return

        msg = (
            f"Rilevati {len(code_docs)} file non documentali (codice sorgente / build) su {len(self.rag_documents)} totali:\n"
            + "\n".join([f"- {d.get('name', os.path.basename(d.get('path', '')))}" for d in code_docs[:10]])
        )
        if len(code_docs) > 10:
            msg += f"\n...e altri {len(code_docs) - 10} file."
        msg += "\n\nVuoi rimuoverli dalla Knowledge Base mantenendo solo i documenti validi?"

        if messagebox.askyesno("Filtra Solo Documenti", msg):
            self.rag_documents = valid_docs
            self.save_rag_registry()
            self.populate_rag_tree()
            self.status_lbl.config(
                text=f"Rimossi {len(code_docs)} file di codice! Rimasti {len(valid_docs)} documenti idonei.",
                fg="#a6e3a1"
            )
            self.rebuild_hybrid_rag_index()

    def delete_selected_rag_file(self):
        """Elimina il documento selezionato nella tabella RAG."""
        sel = self.rag_tree.selection()
        if not sel:
            messagebox.showinfo("Nessuna Selezione", "Seleziona un documento dalla tabella per eliminarlo.")
            return

        item = self.rag_tree.item(sel[0])
        vals = item.get("values", [])
        if not vals or len(vals) < 5:
            return

        target_path = vals[4]
        fname = vals[0]
        if messagebox.askyesno("Elimina Documento", f"Rimuovere '{fname}' dalla Knowledge Base RAG?"):
            self.rag_documents = [d for d in self.rag_documents if os.path.normpath(d.get("path", "")) != os.path.normpath(target_path)]
            self.save_rag_registry()
            self.populate_rag_tree()
            self.status_lbl.config(text=f"Rimosso documento '{fname}' dalla Knowledge Base.", fg="#fab387")

    def clear_rag_files(self):
        """Azzera tutti i documenti della Knowledge Base RAG."""
        if not self.rag_documents:
            return
        if messagebox.askyesno("Svuota Knowledge Base", "Sei sicuro di voler rimuovere TUTTI i documenti dalla Knowledge Base RAG?"):
            self.rag_documents = []
            self.save_rag_registry()
            self.populate_rag_tree()
            self.status_lbl.config(text="Knowledge Base RAG svuotata completamente.", fg="#fab387")

    def rebuild_hybrid_rag_index(self):
        """
        Indicizza i documenti nel database SQLite locale (.pi/rag/project_rag.db) con ricerca ibrida BM25 + Embeddings
        fornendo avanzamento real-time sulla Progress Bar e telemetria dettagliata.
        
        MOTIVAZIONE ARCHITETTURALE:
        - Thread separato per non bloccare il rendering e l'input della GUI.
        - Disabilitazione temporanea del pulsante per prevenire race conditions e corruzione SQLite.
        - Aggiornamento thread-safe tramite task_queue per UI fluida e reattiva a 60 fps.
        """
        work_dir = self.workdir_var.get().strip()
        if not work_dir or not os.path.isdir(work_dir):
            messagebox.showwarning("Workspace non valido", "Seleziona prima una cartella di lavoro progetto valida.")
            return

        if not self.rag_documents:
            messagebox.showinfo("Knowledge Base Vuota", "Aggiungi prima uno o più documenti alla tabella.")
            return

        if not HAVE_RAG_ENGINE:
            messagebox.showerror("Motore RAG non disponibile", "Impossibile caricare tools/rag_engine.py.")
            return

        db_path = os.path.join(work_dir, ".pi", "rag", "project_rag.db")
        self.is_indexing_rag = True
        if hasattr(self, "rag_index_btn"):
            self.rag_index_btn.config(state="disabled")

        if hasattr(self, "rag_progress_bar"):
            self.rag_progress_bar['value'] = 0
        if hasattr(self, "rag_prog_pct_lbl"):
            self.rag_prog_pct_lbl.config(text="0%", fg="#fab387")
        _mode_lbl = "Incrementale" if not self.rag_full_rebuild_var.get() else "Full Rebuild"
        if hasattr(self, "rag_prog_phase_lbl"):
            self.rag_prog_phase_lbl.config(text=f"Avvio indicizzazione RAG ({_mode_lbl})...", fg="#fab387")
        if hasattr(self, "rag_prog_detail_lbl"):
            self.rag_prog_detail_lbl.config(text="Inizializzazione database e modello vettoriale...", fg="#cdd6f4")
        self.status_lbl.config(text=f"Indicizzazione RAG Ibrido ({_mode_lbl}) in corso (BM25 FTS5 + Embeddings)...", fg="#fab387")

        def _on_progress(pct: float, phase: str, detail: str = ""):
            """Callback invocato dal motore RAG per aggiornare lo stato e la progress bar."""
            def _ui_tick():
                if hasattr(self, "rag_progress_bar"):
                    self.rag_progress_bar['value'] = pct
                if hasattr(self, "rag_prog_pct_lbl"):
                    self.rag_prog_pct_lbl.config(text=f"{int(pct)}%", fg="#fab387" if pct < 100 else "#a6e3a1")
                if hasattr(self, "rag_prog_phase_lbl"):
                    self.rag_prog_phase_lbl.config(text=phase, fg="#fab387" if pct < 100 else "#a6e3a1")
                if hasattr(self, "rag_prog_detail_lbl") and detail:
                    self.rag_prog_detail_lbl.config(text=detail, fg="#cdd6f4")
                self.status_lbl.config(text=f"[RAG {int(pct)}%] {phase}", fg="#fab387")
            self.task_queue.put(_ui_tick)

        def _do_index():
            try:
                engine = rag_engine.HybridRAGEngine(db_path)
                # Modalità incrementale (default) o full rebuild (checkbox)
                use_incremental = not self.rag_full_rebuild_var.get()
                chunks_count = engine.index_documents(self.rag_documents, progress_callback=_on_progress, incremental=use_incremental)
                db_kb = round(os.path.getsize(db_path) / 1024, 1) if os.path.isfile(db_path) else 0

                def _done_ok():
                    self.is_indexing_rag = False
                    if hasattr(self, "rag_index_btn"):
                        self.rag_index_btn.config(state="normal")
                    if hasattr(self, "rag_progress_bar"):
                        self.rag_progress_bar['value'] = 100
                    if hasattr(self, "rag_prog_pct_lbl"):
                        self.rag_prog_pct_lbl.config(text="100%", fg="#a6e3a1")

                    if chunks_count == -1:
                        # Nessun documento modificato: indice già aggiornato
                        if hasattr(self, "rag_prog_phase_lbl"):
                            self.rag_prog_phase_lbl.config(
                                text="Stato RAG: Indice già aggiornato (nessuna modifica rilevata)",
                                fg="#a6e3a1"
                            )
                        if hasattr(self, "rag_prog_detail_lbl"):
                            self.rag_prog_detail_lbl.config(
                                text=f"Tutti i {len(self.rag_documents)} documenti sono già indicizzati e invariati.",
                                fg="#a6e3a1"
                            )
                        self.status_lbl.config(text="RAG: Indice già aggiornato, nessuna reindicizzazione necessaria.", fg="#a6e3a1")
                        messagebox.showinfo(
                            "Indice RAG Aggiornato",
                            f"Tutti i {len(self.rag_documents)} documenti sono già indicizzati e invariati.\n"
                            f"Nessuna reindicizzazione necessaria.\n\n"
                            f"Per una rebuild completa, svuota la Knowledge Base e ri-indicizza."
                        )
                    else:
                        if hasattr(self, "rag_prog_phase_lbl"):
                            self.rag_prog_phase_lbl.config(
                                text=f"Stato RAG: Indicizzazione incrementale completata ({chunks_count} chunk nuovi)",
                                fg="#a6e3a1"
                            )
                        if hasattr(self, "rag_prog_detail_lbl"):
                            self.rag_prog_detail_lbl.config(
                                text=f"Database SQLite: {db_path} ({db_kb} KB) | {len(self.rag_documents)} documenti totali.",
                                fg="#a6e3a1"
                            )
                        self.status_lbl.config(text=f"RAG incrementale: {chunks_count} chunk aggiornati in SQLite ({db_kb} KB)!", fg="#a6e3a1")
                        messagebox.showinfo(
                            "Indicizzazione Incrementale Completata",
                            f"Reindicizzazione incrementale RAG completata!\n\n"
                            f"• Documenti totali: {len(self.rag_documents)}\n"
                            f"• Chunk nuovi/aggiornati: {chunks_count}\n"
                            f"• Database SQLite: {db_path} ({db_kb} KB)\n"
                            f"• Motore: BM25 (FTS5) + Multilingual Embeddings\n\n"
                            f"Solo i documenti modificati sono stati reindicizzati."
                        )
                self.task_queue.put(_done_ok)
            except Exception as e:
                err_msg = str(e)
                def _done_err():
                    self.is_indexing_rag = False
                    if hasattr(self, "rag_index_btn"):
                        self.rag_index_btn.config(state="normal")
                    if hasattr(self, "rag_progress_bar"):
                        self.rag_progress_bar['value'] = 0
                    if hasattr(self, "rag_prog_pct_lbl"):
                        self.rag_prog_pct_lbl.config(text="ERR", fg="#f38ba8")
                    if hasattr(self, "rag_prog_phase_lbl"):
                        self.rag_prog_phase_lbl.config(text="Errore indicizzazione RAG", fg="#f38ba8")
                    if hasattr(self, "rag_prog_detail_lbl"):
                        self.rag_prog_detail_lbl.config(text=err_msg, fg="#f38ba8")
                    self.status_lbl.config(text=f"Errore indicizzazione RAG: {err_msg}", fg="#f38ba8")
                    messagebox.showerror("Errore Indicizzazione", f"Si è verificato un errore durante l'indicizzazione:\n{err_msg}")
                self.task_queue.put(_done_err)

        threading.Thread(target=_do_index, daemon=True).start()

    def test_rag_query_dialog(self):
        """Apre una finestra di dialogo interattiva per verificare istantaneamente la risposta del motore RAG Ibrido."""
        work_dir = self.workdir_var.get().strip()
        db_path = os.path.join(work_dir, ".pi", "rag", "project_rag.db")
        if not os.path.isfile(db_path):
            messagebox.showinfo("Indice RAG assente", "Indicizza prima i documenti cliccando su '⚡ Indicizza RAG Ibrido'.")
            return

        win = tk.Toplevel(self)
        win.title("🔍 Test Query - Knowledge Base RAG Ibrida")
        win.geometry("760x520")
        win.configure(bg="#1e1e2e")

        hdr = tk.Frame(win, bg="#181825", padx=12, pady=8)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🔍 Test Ricerca RAG Ibrida (BM25 + Dense Embeddings)", font=("Segoe UI", 11, "bold"), fg="#89dceb", bg="#181825").pack(side="left")

        q_frame = tk.Frame(win, bg="#1e1e2e", padx=12, pady=8)
        q_frame.pack(fill="x")

        tk.Label(q_frame, text="Query di ricerca:", font=("Segoe UI", 9, "bold"), fg="#ffffff", bg="#1e1e2e").pack(anchor="w")
        query_entry = ttk.Entry(q_frame, width=70)
        query_entry.pack(fill="x", pady=(2, 6))
        query_entry.focus()

        opt_box = tk.Frame(q_frame, bg="#1e1e2e")
        opt_box.pack(fill="x")

        tk.Label(opt_box, text="Filtro Modulo:", font=("Segoe UI", 9), fg="#bac2de", bg="#1e1e2e").pack(side="left")
        mod_var = tk.StringVar(value="all")
        mod_combo = ttk.Combobox(opt_box, textvariable=mod_var, values=["all", "ms-intervento", "ms-congruita", "ms-verifiche", "ms-acl", "ms-documentale", "oracle-dba", "generale"], width=16, state="readonly")
        mod_combo.pack(side="left", padx=6)

        txt_frame = tk.Frame(win, bg="#11111b", padx=12, pady=6)
        txt_frame.pack(fill="both", expand=True)

        res_txt = tk.Text(txt_frame, bg="#11111b", fg="#cdd6f4", font=("Consolas", 10), wrap="word")
        res_scroll = ttk.Scrollbar(txt_frame, command=res_txt.yview)
        res_txt.configure(yscrollcommand=res_scroll.set)
        res_scroll.pack(side="right", fill="y")
        res_txt.pack(side="left", fill="both", expand=True)

        def _exec_search():
            q = query_entry.get().strip()
            if not q:
                return
            res_txt.delete("1.0", tk.END)
            res_txt.insert(tk.END, f"Ricerca in corso per: '{q}'...\n")
            try:
                engine = rag_engine.HybridRAGEngine(db_path)
                results = engine.query(q, module_filter=mod_var.get(), top_k=3)
                res_txt.delete("1.0", tk.END)
                if not results:
                    res_txt.insert(tk.END, "Nessun frammento rilevante trovato per questa query.\n")
                    return
                for i, r in enumerate(results, 1):
                    res_txt.insert(tk.END, f"=== [Risultato {i}] — {r['doc_name']} (Modulo: {r['module']}, Score: {r['score']}) ===\n")
                    res_txt.insert(tk.END, f"File: {r['doc_path']}\n\n")
                    res_txt.insert(tk.END, r['content'] + "\n\n" + "-"*65 + "\n\n")
            except Exception as ex:
                res_txt.insert(tk.END, f"Errore durante la ricerca: {ex}\n")

        ttk.Button(opt_box, text="🚀 Esegui Ricerca", style="Accent.TButton", command=_exec_search).pack(side="right")
        query_entry.bind("<Return>", lambda e: _exec_search())

    def get_selected_model_info(self):
        disp = self.model_var.get()
        for m in self.models_list:
            if m["display"] == disp or m["name"] in disp:
                return m
        if self.models_list:
            return self.models_list[0]
        return None

    def apply_model_defaults(self, select_model=True):
        m = self.get_selected_model_info()
        if not m:
            if self.models_list:
                self.model_var.set(self.models_list[0]["display"])
                m = self.models_list[0]
            else:
                return

        name = m["name"].lower()
        if "flash" in name and ("next" in name or "qwen" in name):
            self.load_preset("qwen38_flash_next_128k", select_model=select_model)
        elif "spark" in name and "bf16" in name:
            self.load_preset("spark4b_bf16_1m", select_model=select_model)
        elif "spark" in name:
            self.load_preset("spark4b_q8_1m", select_model=select_model)
        elif any(k in name for k in ["flash", "next"]) or "qwen3.8-flash" in name:
            # MOTIVAZIONE: Riconoscimento automatico del modello Qwen 3.8 Flash Next Coder (Strata 128k e reasoning 2500)
            self.load_preset("qwen38_next_flash", select_model=select_model)
        elif "qwen3.8" in name or "qwen 3.8" in name or "qwen-3.8" in name:
            self.load_preset("qwen38_27b", select_model=select_model)
        elif "35b" in name:
            # MOTIVAZIONE: Default automatico a 256k Full VRAM per sfruttare l'ampia memoria da 32GB della GPU MI50
            self.load_preset("35b_256k", select_model=select_model)
        elif "9b" in name:
            self.load_preset("9b_gpu", select_model=select_model)
        elif "26b" in name:
            self.load_preset("26b", select_model=select_model)
        elif "3b" in name:
            self.load_preset("3b", select_model=select_model)
        else:
            self.ngl_var.set("999")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8081")

    def setup_qwen85_memory90(self):
        """
        Configura istantaneamente l'architettura Dual LLM su GPU AMD MI50:
        - Modello Primario (Coding & Agent): Qwen 3.8 27B Q4_0 + MTP su porta 8085 (256k contesto nativo, reasoning 1500)
        - Modello Memoria (Compattazione & Storico): LFM3 1.7B Q8_0 su porta 8090 (Contesto GPU dinamico allineato al primario, 100% VRAM)
        """
        remote_ip = "127.0.0.1"
        self.remote_ip_var.set(f"http://{remote_ip}:8085/v1")
        self.remote_port_var.set("8085")
        self.port_var.set("8085")
        self.memory_port_var.set("8090")
        self.auto_switch_var.set(False)
        self.set_remote_model_entry("Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)")
        self.ngl_var.set("99")
        self.ctx_var.set("262144")
        self.out_var.set("-1")
        self.reasoning_var.set("1500")
        self.cpu_moe_var.set("0")
        self.flash_var.set(True)
        self.q4_kv_var.set(True)
        if hasattr(self, "preset_banner_lbl"):
            self.preset_banner_lbl.config(
                text="🚀 Dual LLM MI50: Qwen 3.8 27B Q4_0 MTP (:8085 - 256k Ctx) | LFM3 1.7B Memoria (:8090 - GPU)",
                fg="#a6e3a1"
            )
        if hasattr(self, "client_status_lbl"):
            self.client_status_lbl.config(
                text=f"Stato: Configurato Dual Stack (Qwen :8085 + LFM3 Memoria :8090) su {remote_ip}",
                fg="#a6e3a1"
            )
        self.status_lbl.config(text="Configurato Dual Stack: Qwen 3.8 su porta 8085 e LFM3 Memoria su porta 8090.", fg="#a6e3a1")
        self.save_last_config()

    def setup_qwen85_spark86(self):
        """Alias di compatibilità per setup_qwen85_memory90."""
        self.setup_qwen85_memory90()

    def apply_model_params_to_ui(self, model_name):
        """Applica ai campi dell'interfaccia i parametri per il modello selezionato.
        Se l'utente ha salvato un override personalizzato con 'Salva Parametri Modello',
        carica i valori salvati dall'utente; altrimenti carica i default prescritti nello script."""
        item = next((s for s in self.server_scripts if s["name"] == model_name), None)
        if not item:
            return

        # Verifica presenza di override salvato manualmente dall'utente
        user_override = self.model_overrides.get(model_name)
        if not user_override:
            m = self.get_selected_model_info()
            if m and m.get("name") in self.model_overrides:
                user_override = self.model_overrides[m["name"]]
            elif m and m.get("name") in self.get_models_history():
                h = self.get_models_history()[m["name"]]
                user_override = {**h, "is_custom": True}

        if user_override and user_override.get("is_custom"):
            p = user_override
            is_custom = True
        else:
            p = item["default_params"]
            is_custom = False

        if "ngl" in p: self.ngl_var.set(str(p["ngl"]))
        if "ctx" in p: self.ctx_var.set(str(p["ctx"]))
        if "out" in p: self.out_var.set(str(p["out"]))
        if "reasoning" in p: self.reasoning_var.set(str(p["reasoning"]))
        if "cpu_moe" in p: self.cpu_moe_var.set(str(p["cpu_moe"]))
        if "port" in p:
            self.port_var.set(str(p["port"]))
            self.remote_port_var.set(str(p["port"]))
        if "flash" in p: self.flash_var.set(bool(p["flash"]))
        if "q4_kv" in p: self.q4_kv_var.set(bool(p["q4_kv"]))

        target_port = p.get("port", item.get("default_port", "8085"))
        self.remote_ip_var.set(f"http://127.0.0.1:{target_port}/v1")
        if item.get("memory_port"):
            self.memory_port_var.set(item["memory_port"])

        if hasattr(self, "cur_model_param_lbl"):
            self.cur_model_param_lbl.config(text=f"Modello: {model_name}")
        if hasattr(self, "override_badge_lbl"):
            if is_custom:
                self.override_badge_lbl.config(
                    text="💾 Override Utente Attivo",
                    fg="#a6e3a1", bg="#1e3a2f"
                )
            else:
                self.override_badge_lbl.config(
                    text="📋 Default da Script",
                    fg="#89dceb", bg="#313244"
                )
        if hasattr(self, "preset_banner_lbl"):
            self.preset_banner_lbl.config(
                text=f"⚡ Parametri attivi per {model_name}: Ctx {self.ctx_var.get()} | Porta :{self.port_var.get()} | NGL {self.ngl_var.get()} | {'Override Utente' if is_custom else 'Default Script'}",
                fg="#a6e3a1" if is_custom else "#89dceb"
            )

    def get_dynamic_memory_context(self) -> int:
        """Calcola e restituisce la dimensione di contesto per il compattatore memoria (LFM3 1.7B su :8090).
        Eredita dinamicamente il contesto dal modello principale (self.ctx_var), garantendo un minimo di 32768 token."""
        raw_ctx = self.ctx_var.get() if hasattr(self, "ctx_var") else "131072"
        main_ctx = parse_context_size(raw_ctx, default=131072)
        return max(32768, main_ctx)

    def ensure_memory_compactor_at_startup(self):
        """Verifica all'avvio di Little Coder se il compattatore di memoria (LFM3 1.7B su :8090)
        è già in esecuzione. Se spento, lo avvia automaticamente in background con contesto dinamico."""
        target_ip = self.remote_ip_var.get().strip() if hasattr(self, "remote_ip_var") else "127.0.0.1"
        def _check_and_start_memory():
            time.sleep(1.2)
            parsed = urllib.parse.urlparse(target_ip if "://" in target_ip else f"http://{target_ip}")
            host = parsed.hostname or "127.0.0.1"
            mem_port = "8090"
            check_url = f"http://{host}:{mem_port}/v1/models"
            is_alive = False
            try:
                req = urllib.request.Request(check_url, headers={"User-Agent": "LittleCoderGUI"})
                with urllib.request.urlopen(req, timeout=2.0) as resp:
                    if resp.status == 200:
                        is_alive = True
            except Exception:
                is_alive = False

            if not is_alive:
                mem_ctx = self.get_dynamic_memory_context()
                self.task_queue.put(lambda: self.status_lbl.config(
                    text=f"⚡ [Auto-Start] Avvio automatico Compattatore Memoria (LFM3 1.7B :8090, ctx {mem_ctx})...",
                    fg="#fab387"
                ))
                is_local = (host in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32")
                script_path = "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
                log_file = "/home/user/Documenti/memory_server.log"
                if is_local:
                    try:
                        subprocess.run(f"nohup env PORT={mem_port} CTX_SIZE={mem_ctx} {script_path} {mem_port} {mem_ctx} 99 > {log_file} 2>&1 &", shell=True)
                    except Exception as e:
                        safe_log(f"[WARN] Auto-start locale memoria fallito: {e}")
                else:
                    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                    cmd = [
                        "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                        f"user@{host}",
                        f"nohup env PORT={mem_port} CTX_SIZE={mem_ctx} {script_path} {mem_port} {mem_ctx} 99 > {log_file} 2>&1 &"
                    ]
                    try:
                        subprocess.run(cmd, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    except Exception as e:
                        safe_log(f"[WARN] Auto-start SSH memoria fallito: {e}")

                # Polling readiness
                for _ in range(25):
                    time.sleep(2.0)
                    try:
                        req = urllib.request.Request(check_url, headers={"User-Agent": "LittleCoderGUI"})
                        with urllib.request.urlopen(req, timeout=2.0) as resp:
                            if resp.status == 200:
                                break
                    except Exception:
                        pass
            self.task_queue.put(lambda: self.refresh_dual_llm_status())

        threading.Thread(target=_check_and_start_memory, daemon=True).start()

    def on_server_script_selected(self, event=None):
        """Scatenato quando l'utente seleziona un modello dalla dropdown 'Modelli presenti sul server'.
        Imposta i parametri corretti e se il modello selezionato è spento o differisce,
        avvia automaticamente l'inferenza del modello + drafter MTP."""
        selected_name = self.server_script_var.get().strip()
        self.apply_model_params_to_ui(selected_name)
        self.status_lbl.config(text=f"Caricati parametri per: {selected_name}", fg="#a6e3a1")

        # Sincronizza ruoli Trio se in modalità single
        if hasattr(self, "workflow_mode_var") and self.workflow_mode_var.get() == "single":
            if hasattr(self, "workflow_planner_var"):
                self.workflow_planner_var.set(selected_name)
            if hasattr(self, "workflow_coder_var"):
                self.workflow_coder_var.set(selected_name)
            if hasattr(self, "on_workflow_mode_changed"):
                self.on_workflow_mode_changed()

        self.save_last_config()
        self.refresh_dual_llm_status()

        target_port = self.port_var.get().strip() or "8085"
        raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8085/v1"
        parsed = urllib.parse.urlparse(raw_target if "://" in raw_target else f"http://{raw_target}")
        remote_ip = parsed.hostname or "127.0.0.1"

        def _auto_start_if_needed():
            time.sleep(0.4)
            check_url = f"http://{remote_ip}:{target_port}/v1/models"
            is_active = False
            try:
                req = urllib.request.Request(check_url, headers={"User-Agent": "LittleCoderGUI"})
                with urllib.request.urlopen(req, timeout=1.8) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode())
                        models = data.get("data", []) or data.get("models", [])
                        if models:
                            cur_id = models[0].get("id", "")
                            if "27b" in selected_name.lower() and "27b" in cur_id.lower():
                                is_active = True
                            elif cur_id and cur_id.lower() in selected_name.lower():
                                is_active = True
            except Exception:
                is_active = False

            if not is_active:
                self.task_queue.put(lambda: self.launch_remote_server())
            else:
                self.task_queue.put(lambda: self.status_lbl.config(
                    text=f"🟢 {selected_name} è già operativo in VRAM con Drafter MTP su :{target_port}!",
                    fg="#a6e3a1"
                ))

        threading.Thread(target=_auto_start_if_needed, daemon=True).start()

    def set_remote_model_entry(self, value):
        """Forza la tendina a contenere SEMPRE un'entry script valida (aggancio script/parametri).
        Un nome grezzo (.gguf / id server) viene mappato sull'entry script corrispondente;
        se nessuna entry corrisponde, viene mantenuta l'entry corrente (mai un nome grezzo)."""
        value = (value or "").strip()
        if not value:
            return
        valid = [s["name"] for s in self.server_scripts]
        if value in valid:
            self.remote_model_var.set(value)
            return

        def _norm(s):
            return "".join(ch for ch in str(s).lower() if ch.isalnum())

        stem = _norm(os.path.splitext(value)[0])
        for s in self.server_scripts:
            script_norm = _norm(os.path.basename(s["script"]).replace(".sh", "").replace("run_", ""))
            if script_norm and (script_norm in stem or stem in script_norm):
                self.remote_model_var.set(s["name"])
                return
        # Alias espliciti per i preset storici (nomi server diversi dai nomi script)
        alias_map = [
            (("qwen", "27b"), "Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)"),
            (("qwen", "q4"), "Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)"),
            (("qwen", "3.5"), "Avvia Qwen 3.5 2B Memoria (GPU MI50 :8090)"),
            (("qwen", "memory"), "Avvia Qwen 3.5 2B Memoria (GPU MI50 :8090)"),
            (("spark", "memory"), "Avvia Qwen 3.5 2B Memoria (GPU MI50 :8090)"),
            (("spark", "q8"), "Avvia Spark 4B Q8 (256k Ctx - MI50)"),
            (("spark", "bf16"), "Avvia Spark 4B BF16 (1M Ctx / MI50)"),
            (("qwen", "flash"), "Avvia Strata Qwen Coder (128k / MI50)"),
            (("ornith", "35b"), "Avvia Ornith 1.5 35B A3B (254k / MI50)"),
        ]
        for keys, entry in alias_map:
            if all(k in stem for k in keys) and entry in valid:
                self.remote_model_var.set(entry)
                return
        # Nessuna entry corrispondente: mantiene la selezione corrente

    def on_remote_model_selected(self, event=None):
        """Alias retrocompatibile per on_server_script_selected."""
        self.on_server_script_selected(event)

    def save_current_model_params(self):
        """Salva i parametri correnti come override personalizzato per il modello selezionato.
        Questi parametri avranno la precedenza al prossimo avvio dell'applicazione."""
        model_name = self.server_script_var.get().strip()
        if not model_name:
            return
        self.model_overrides[model_name] = {
            "ngl": self.ngl_var.get().strip(),
            "ctx": self.ctx_var.get().strip(),
            "out": self.out_var.get().strip(),
            "reasoning": self.reasoning_var.get().strip(),
            "cpu_moe": self.cpu_moe_var.get().strip(),
            "port": self.port_var.get().strip(),
            "flash": bool(self.flash_var.get()),
            "q4_kv": bool(self.q4_kv_var.get()),
            "is_custom": True
        }
        self.save_last_config()
        self.apply_model_params_to_ui(model_name)
        self.status_lbl.config(text=f"Parametri salvati per '{model_name}'. Verranno ricaricati automaticamente!", fg="#a6e3a1")
        messagebox.showinfo("Parametri Modello Salvati", f"I parametri personalizzati per '{model_name}' sono stati memorizzati.\n\nAl prossimo riavvio di Little Coder o alla successiva selezione di questo modello, verranno caricati automaticamente!")

    def reset_current_model_params(self):
        """Ripristina i parametri del modello selezionato ai valori originali prescritti nello script."""
        model_name = self.server_script_var.get().strip()
        if not model_name:
            return
        if model_name in self.model_overrides:
            del self.model_overrides[model_name]
        self.save_last_config()
        self.apply_model_params_to_ui(model_name)
        self.status_lbl.config(text=f"Parametri ripristinati ai default dello script per '{model_name}'.", fg="#89dceb")
        messagebox.showinfo("Parametri Ripristinati", f"I parametri per '{model_name}' sono stati ripristinati ai valori originali definiti nello script del server.")

    def refresh_dual_llm_status(self):
        """Interroga in parallelo gli endpoint HTTP del Modello Principale (:8085) e del Compattatore Memoria (:8090)
        per verificare lo stato effettivo e aggiornare gli indicatori grafici e il banner coesistenza MI50."""
        remote_ip = "127.0.0.1"
        main_port = self.port_var.get().strip() or "8085"
        spark_port = self.memory_port_var.get().strip() or "8090"

        def _check():
            main_model_id = None
            spark_model_id = None

            # 1. Check porta principale
            try:
                req = urllib.request.Request(f"http://{remote_ip}:{main_port}/v1/models", headers={"User-Agent": "LittleCoderGUI"})
                with urllib.request.urlopen(req, timeout=2.5) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode())
                        models = data.get("data", []) or data.get("models", [])
                        if models:
                            first = models[0]
                            main_model_id = first.get("id") or first.get("name") or "Attivo"
            except Exception:
                main_model_id = None

            # 2. Check porta memoria GPU (8090)
            try:
                req = urllib.request.Request(f"http://{remote_ip}:{spark_port}/v1/models", headers={"User-Agent": "LittleCoderGUI"})
                with urllib.request.urlopen(req, timeout=2.5) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode())
                        models = data.get("data", []) or data.get("models", [])
                        if models:
                            first = models[0]
                            spark_model_id = first.get("id") or first.get("name") or "Attivo"
            except Exception:
                spark_model_id = None

            def _update():
                # Aggiorna badge Principale
                if hasattr(self, "main_llm_status_lbl"):
                    if main_model_id:
                        disp_m = (main_model_id[:26] + "...") if len(main_model_id) > 26 else main_model_id
                        self.main_llm_status_lbl.config(
                            text=f"🟢 LLM Principale (:{main_port}): {disp_m}",
                            fg="#a6e3a1"
                        )
                    else:
                        self.main_llm_status_lbl.config(
                            text=f"🔴 LLM Principale (:{main_port}): Non attivo / Spento",
                            fg="#f38ba8"
                        )

                # Aggiorna badge Memoria GPU
                if hasattr(self, "spark_status_lbl"):
                    if spark_model_id:
                        disp_s = (spark_model_id[:26] + "...") if len(spark_model_id) > 26 else spark_model_id
                        self.spark_status_lbl.config(
                            text=f"🟢 Memoria GPU (:{spark_port}): {disp_s}",
                            fg="#a6e3a1"
                        )
                    else:
                        self.spark_status_lbl.config(
                            text=f"⚪ Memoria GPU (:{spark_port}): Non attivo / Spento",
                            fg="#a6adc8"
                        )

                # Aggiorna banner coesistenza GPU MI50
                if hasattr(self, "mi50_dual_banner_lbl"):
                    if main_model_id and spark_model_id:
                        self.mi50_dual_banner_lbl.config(
                            text="⚡ ENTRAMBI GLI LLM OPERATIVI SULLA GPU AMD RADEON INSTINCT MI50 (32GB)!",
                            fg="#a6e3a1", bg="#1e3a2f"
                        )
                    elif main_model_id and not spark_model_id:
                        self.mi50_dual_banner_lbl.config(
                            text="ℹ️ LLM Principale attivo su MI50. Memoria non attiva (premi '⚡ Avvia Qwen Memoria' per affiancarlo).",
                            fg="#89dceb", bg="#181825"
                        )
                    elif not main_model_id and spark_model_id:
                        self.mi50_dual_banner_lbl.config(
                            text=f"ℹ️ Memoria attiva su MI50 (:{spark_port}). In attesa dell'avvio del Modello Principale (:{main_port}).",
                            fg="#f9e2af", bg="#181825"
                        )
                    else:
                        self.mi50_dual_banner_lbl.config(
                            text="⚪ Nessun modello attivo sulla GPU remota. Scegli un modello e premi '🚀 Avvia Modello Selezionato'.",
                            fg="#a6adc8", bg="#181825"
                        )

            self.task_queue.put(_update)

        threading.Thread(target=_check, daemon=True).start()

    def launch_remote_server(self):
        """Avvia il modello selezionato sul server GPU (in locale o via SSH se remoto).
        Utilizza i parametri attuali o gli override salvati dall'utente."""
        selected_name = self.server_script_var.get().strip()
        item = next((s for s in self.server_scripts if s["name"] == selected_name), None)
        script_path = item["script"] if item else "/home/user/Scrivania/Ai/run_Qwen3.8-27B-GSQ-RCO-IQ3_S.sh"
        port = self.port_var.get().strip() or (item["default_port"] if item else "8085")
        ctx = parse_context_size(self.ctx_var.get())
        if ctx < 8192:
            ctx = 32768
        raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8085/v1"
        parsed = urllib.parse.urlparse(raw_target if "://" in raw_target else f"http://{raw_target}")
        remote_ip = parsed.hostname or "127.0.0.1"
        is_local = (remote_ip in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32")

        self.client_status_lbl.config(
            text=f"Avvio {selected_name} su {remote_ip}:{port} (contesto {ctx})...",
            fg="#fab387"
        )
        if hasattr(self, "main_llm_status_lbl"):
            self.main_llm_status_lbl.config(
                text=f"⏳ LLM Principale: Inizializzazione porta :{port}...",
                fg="#fab387"
            )
        self.status_lbl.config(text=f"Avvio server GPU ({selected_name})...", fg="#fab387")

        def _do_launch():
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            log_file = f"/home/user/Documenti/llm_{port}.log"

            if is_local:
                # 1. Libera porta locale
                try:
                    subprocess.run(f"fuser -k {port}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port}' 2>/dev/null || true", shell=True)
                    time.sleep(1.0)
                except Exception:
                    pass
                # 2. Lancia direttamente lo script locale
                try:
                    subprocess.run(f"nohup env PORT={port} CTX_SIZE={ctx} {script_path} {port} {ctx} > {log_file} 2>&1 &", shell=True)
                except Exception as e:
                    err_msg = str(e)
                    self.task_queue.put(lambda: self.client_status_lbl.config(text=f"Errore lancio locale: {err_msg}", fg="#f38ba8"))
                    return
            else:
                # 1. Libera via SSH
                kill_cmd = [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                    f"user@{remote_ip}",
                    f"fuser -k {port}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port}' 2>/dev/null || true"
                ]
                try:
                    subprocess.run(kill_cmd, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    time.sleep(1.2)
                except Exception:
                    pass

                # 2. Lancia lo script via SSH
                remote_cmd = (
                    f"nohup env PORT={port} CTX_SIZE={ctx} {script_path} {port} {ctx} "
                    f"> {log_file} 2>&1 &"
                )
                launch_ssh = [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                    f"user@{remote_ip}",
                    remote_cmd
                ]
                try:
                    subprocess.run(launch_ssh, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                except Exception as e:
                    err_msg = str(e)
                    self.task_queue.put(lambda: self.client_status_lbl.config(text=f"Errore lancio SSH: {err_msg}", fg="#f38ba8"))
                    return

            # 3. Polling dell'endpoint HTTP
            check_url = f"http://{remote_ip}:{port}/v1/models"
            ready = False
            for _ in range(30):
                time.sleep(2.0)
                try:
                    req = urllib.request.Request(check_url, headers={"User-Agent": "LittleCoderGUI"})
                    with urllib.request.urlopen(req, timeout=2.5) as resp:
                        if resp.status == 200:
                            ready = True
                            break
                except Exception:
                    pass

            def _done():
                if ready:
                    self.remote_ip_var.set(f"http://{remote_ip}:{port}/v1")
                    self.client_status_lbl.config(
                        text=f"✅ {selected_name} attivo e pronto su http://{remote_ip}:{port}/v1!",
                        fg="#a6e3a1"
                    )
                    self.status_lbl.config(text=f"Server GPU online con {selected_name}!", fg="#a6e3a1")
                    self.refresh_dual_llm_status()
                else:
                    self.client_status_lbl.config(
                        text=f"⏳ Server avviato ma ancora in fase di caricamento pesi su porta {port}.",
                        fg="#f9e2af"
                    )
                    self.refresh_dual_llm_status()

            self.task_queue.put(_done)

        threading.Thread(target=_do_launch, daemon=True).start()

    def launch_spark_memory(self):
        """Avvia LFM3 1.7B Q8_0 come server secondario di memoria/compattazione su porta 8090
        tramite lo script /home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh interamente in GPU VRAM (100% offload - 99 layer)
        con contesto dinamico ereditato dal modello principale."""
        script_path = "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
        port = self.memory_port_var.get().strip() or "8090"
        ctx = self.get_dynamic_memory_context()
        raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8085/v1"
        parsed = urllib.parse.urlparse(raw_target if "://" in raw_target else f"http://{raw_target}")
        remote_ip = parsed.hostname or "127.0.0.1"
        is_local = (remote_ip in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32")

        self.client_status_lbl.config(
            text=f"Avvio LFM3 1.7B Memoria su {remote_ip}:{port} (contesto dinamico {ctx})...",
            fg="#fab387"
        )
        if hasattr(self, "spark_status_lbl"):
            self.spark_status_lbl.config(
                text=f"⏳ Memoria GPU: Inizializzazione porta :{port} (ctx {ctx})...",
                fg="#fab387"
            )
        self.status_lbl.config(text=f"Avvio LFM3 1.7B Memoria su porta {port} (ctx {ctx})...", fg="#fab387")

        def _do_launch_spark():
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            log_file = "/home/user/Documenti/memory_server.log"

            if is_local:
                # 1. Libera porta locale
                try:
                    subprocess.run(f"fuser -k {port}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port}' 2>/dev/null || true", shell=True)
                    time.sleep(1.0)
                except Exception:
                    pass
                # 2. Lancia direttamente lo script locale con contesto dinamico
                try:
                    subprocess.run(f"nohup env PORT={port} CTX_SIZE={ctx} {script_path} {port} {ctx} 99 > {log_file} 2>&1 &", shell=True)
                except Exception as e:
                    err_msg = str(e)
                    self.task_queue.put(lambda: self.client_status_lbl.config(text=f"Errore avvio locale Memoria: {err_msg}", fg="#f38ba8"))
                    return
            else:
                # 1. Libera via SSH
                kill_cmd = [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                    f"user@{remote_ip}",
                    f"fuser -k {port}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port}' 2>/dev/null || true"
                ]
                try:
                    subprocess.run(kill_cmd, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    time.sleep(1.2)
                except Exception:
                    pass

                # 2. Lancia lo script via SSH con contesto dinamico
                remote_cmd = (
                    f"nohup env PORT={port} CTX_SIZE={ctx} {script_path} {port} {ctx} 99 > {log_file} 2>&1 &"
                )
                launch_ssh = [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                    f"user@{remote_ip}",
                    remote_cmd
                ]
                try:
                    subprocess.run(launch_ssh, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                except Exception as e:
                    err_msg = str(e)
                    self.task_queue.put(lambda: self.client_status_lbl.config(text=f"Errore avvio Memoria SSH: {err_msg}", fg="#f38ba8"))
                    return

            # 3. Polling dell'endpoint memoria
            ready = False
            check_url = f"http://{remote_ip}:{port}/v1/models"
            for _ in range(30):
                time.sleep(2.0)
                try:
                    req = urllib.request.Request(check_url, headers={"User-Agent": "LittleCoderGUI"})
                    with urllib.request.urlopen(req, timeout=2.5) as resp:
                        if resp.status == 200:
                            ready = True
                            break
                except Exception:
                    pass

            def _done():
                if ready:
                    self.client_status_lbl.config(
                        text=f"✅ Qwen 3.5 2B Memoria operativo su http://{remote_ip}:{port}/v1!",
                        fg="#a6e3a1"
                    )
                    self.status_lbl.config(text=f"Qwen 3.5 2B Memoria (GPU) operativo su porta {port}!", fg="#a6e3a1")
                    self.refresh_dual_llm_status()
                else:
                    self.client_status_lbl.config(
                        text=f"⏳ Qwen 3.5 2B Memoria avviato, caricamento pesi in corso...",
                        fg="#f9e2af"
                    )
                    self.refresh_dual_llm_status()

            self.task_queue.put(_done)

        threading.Thread(target=_do_launch_spark, daemon=True).start()

    def launch_dual_qwen_spark(self):
        """Avvia in sequenza sia Qwen 3.5 2B Memoria su porta 8090 sia Qwen 3.8 27B su porta 8085."""
        self.launch_spark_memory()
        def _delayed_qwen():
            mem_port = self.memory_port_var.get().strip() or "8090"
            raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8085/v1"
            parsed = urllib.parse.urlparse(raw_target if "://" in raw_target else f"http://{raw_target}")
            remote_ip = parsed.hostname or "127.0.0.1"
            spark_check = f"http://{remote_ip}:{mem_port}/v1/models"
            for _ in range(15):
                time.sleep(1.0)
                try:
                    with urllib.request.urlopen(urllib.request.Request(spark_check, headers={"User-Agent": "LittleCoderGUI"}), timeout=1.5) as r:
                        if r.status == 200:
                            break
                except Exception:
                    pass
            time.sleep(1.0)
            self.task_queue.put(lambda: self.apply_model_params_to_ui("Avvia Qwen 3.8 27B Q4_0 (256k Ctx + MTP - Campione)"))
            time.sleep(0.5)
            self.launch_remote_server()
        threading.Thread(target=_delayed_qwen, daemon=True).start()

    def stop_remote_servers(self):
        """Arresta tutti i server LLM attivi sul server GPU (porte 8085 e 8086)."""
        raw_target = self.remote_ip_var.get().strip() or "http://127.0.0.1:8085/v1"
        parsed = urllib.parse.urlparse(raw_target if "://" in raw_target else f"http://{raw_target}")
        remote_ip = parsed.hostname or "127.0.0.1"
        is_local = (remote_ip in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32")

        self.client_status_lbl.config(text="Arresto server LLM su porte 8085 e 8086...", fg="#fab387")
        self.status_lbl.config(text="Chiusura processi LLM sul server GPU...", fg="#fab387")

        def _do_stop():
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            if is_local:
                try:
                    subprocess.run("fuser -k 8085/tcp 8086/tcp 8090/tcp 2>/dev/null; pkill -9 -f 'llama-server' 2>/dev/null || true", shell=True)
                except Exception:
                    pass
            else:
                cmd = [
                    "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5",
                    f"user@{remote_ip}",
                    "fuser -k 8085/tcp 8086/tcp 8090/tcp 2>/dev/null; pkill -9 -f 'llama-server' 2>/dev/null || true"
                ]
                try:
                    subprocess.run(cmd, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                except Exception:
                    pass
            time.sleep(1.5)
            self.task_queue.put(lambda: self.refresh_dual_llm_status())

        threading.Thread(target=_do_stop, daemon=True).start()

    def scan_remote_scripts(self):
        """Scansiona via SSH la cartella /home/user/Scrivania/Ai sul server GPU remoto (127.0.0.1)
        per individuare tutti gli script .sh e file .desktop disponibili."""
        self.client_status_lbl.config(text="Scansione /home/user/Scrivania/Ai sul server in corso...", fg="#89dceb")

        def _do_scan():
            cmd = [
                "ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=4",
                "user@127.0.0.1",
                "ls -1 /home/user/Scrivania/Ai/run_*.sh /home/user/Scrivania/Ai/*.desktop 2>/dev/null"
            ]
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=6, creationflags=flags)
                lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]

                known_scripts = {s["script"]: s for s in self.server_scripts}
                new_items = list(self.server_scripts)

                for line in lines:
                    if line.endswith(".sh") and line not in known_scripts:
                        bname = os.path.basename(line)
                        stem = os.path.splitext(bname)[0].replace("run_", "").replace("_", " ").title()
                        new_item = {
                            "name": f"Avvia {stem}",
                            "script": line,
                            "desktop": "",
                            "role": "standalone",
                            "default_port": "8085",
                            "memory_port": "",
                            "default_params": {
                                "ctx": "131072",
                                "out": "-1",
                                "reasoning": "1500",
                                "ngl": "99",
                                "cpu_moe": "0",
                                "port": "8085",
                                "flash": True,
                                "q4_kv": False,
                            },
                            "description": f"Script {bname}"
                        }
                        new_items.append(new_item)
                        known_scripts[line] = new_item

                self.server_scripts = new_items

                def _update_scan():
                    names = [s["name"] for s in self.server_scripts]
                    self.server_scripts_combo["values"] = names
                    self.client_status_lbl.config(
                        text=f"✅ Scansione completata: {len(self.server_scripts)} modelli/script in /home/user/Scrivania/Ai!",
                        fg="#a6e3a1"
                    )
                    self.refresh_dual_llm_status()
                    self.populate_workflow_model_combos()
                self.task_queue.put(_update_scan)
            except Exception as e:
                err_s = str(e)
                self.task_queue.put(lambda: self.client_status_lbl.config(text=f"⚠️ Errore scansione SSH: {err_s}", fg="#f38ba8"))

        threading.Thread(target=_do_scan, daemon=True).start()

    def load_preset(self, preset_type, select_model=True):
        if preset_type == "ctx32k":
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Preset Standard (32k): 32.768 token contesto | Max output: 8192 | Reasoning: 1500",
                    fg="#a6e3a1"
                )
        elif preset_type == "ctx64k":
            self.ctx_var.set("65536")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🚀 Preset Medio (64k): 65.536 token contesto | Max output: illimitato (-1) | Reasoning: 1500",
                    fg="#a6e3a1"
                )
        elif preset_type == "ctx128k":
            self.ctx_var.set("131072")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🔥 Preset Ampio (128k): 131.072 token contesto | Max output: illimitato (-1) | Reasoning: 1500",
                    fg="#a6e3a1"
                )
        elif preset_type in ["ctx132k", "132k"]:
            self.ctx_var.set("135168")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🔥 Preset Fast Reasoning (132k): 135.168 token contesto | Max output: illimitato (-1) | Reasoning: 1500",
                    fg="#a6e3a1"
                )
        elif preset_type == "ctx16k":
            self.ctx_var.set("16384")
            self.out_var.set("4096")
            self.reasoning_var.set("1000")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="💡 Preset Compatto (16k): 16.384 token contesto | Max output: 4096 | Reasoning: 1000",
                    fg="#fab387"
                )
        elif preset_type == "ctx1m":
            self.ctx_var.set("1048576")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🌟 Preset Ultra (1M): 1.048.576 token contesto | Max output: illimitato (-1) | Reasoning: 1500",
                    fg="#a6e3a1"
                )
        elif preset_type in ["spark4b_q8_1m", "spark4b_q8"]:
            # MOTIVAZIONE ARCHITETTURALE: Preset ottimizzato per Spark-X2.5-4B Q8_0 con 1 Milione di contesto
            # nativo (1,048,576 token) su AMD Radeon Instinct MI50 (32GB HBM2).
            # Con KV cache quantizzata Q8_0 (~18.4GB) e pesi Q8 (4.1GB), l'allocazione VRAM totale
            # e' di circa 22.5GB su 32GB, garantendo altissima precisione numerica ed evitando OOM su porta 8085.
            self.set_remote_model_entry("Spark-X2.5-4B-Q8_0.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("1048576")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(False)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🔥 Spark-X2.5 4B Q8 (MI50): ROCm gfx906 | Flash-Attn ON | KV Q8_0 (~22.5GB) | 1M Contesto (1,048,576 token) | Porta :8085",
                    fg="#a6e3a1"
                )
            if select_model: self.select_model_by_keyword("Spark-X2.5-4B-Q8")
        elif preset_type in ["spark4b_bf16_1m", "spark4b_bf16"]:
            # MOTIVAZIONE ARCHITETTURALE: Preset ottimizzato per Spark-X2.5-4B BF16 nativo (pesi non quantizzati)
            # con 1 Milione di contesto nativo (1,048,576 token) su AMD Radeon Instinct MI50 (32GB HBM2).
            # Con pesi BF16 nativi (7.7GB) e KV cache Q4_0 (~9.2GB), l'occupazione VRAM totale e' di ~26.6GB su 32GB,
            # mantenendo la fedelta assoluta dei pesi matematici e reasoning DeepSeek su porta 8085.
            self.set_remote_model_entry("Spark-X2.5-4B-bf16.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("1048576")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(True)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🔥 Spark-X2.5 4B BF16 (MI50): Pesi Nativi BF16 | Flash-Attn ON | KV Q4_0 (~26.6GB) | 1M Contesto (1,048,576 token) | Porta :8085",
                    fg="#a6e3a1"
                )
            if select_model: self.select_model_by_keyword("Spark-X2.5-4B-bf16")
        elif preset_type in ["qwen38_flash_next_128k", "flash_next_128k", "flash_next", "qwen38_next_flash", "qwen38_flash_next", "qwen_next_flash", "qwen3.8-flash-next"]:
            # MOTIVAZIONE ARCHITETTURALE: Preset ottimizzato per Qwen 3.8 Flash Next Coder (Strata ROCm HIP)
            # su server remoto Linux GPU MI50. Esegue lo script /home/user/Scrivania/Ai/run_qwen38_flash_next_coder.sh
            # con contesto nativo 128k (131.072 token), budget reasoning 3000 e output illimitato su porta 8080.
            self.set_remote_model_entry("Qwen3.8-Flash-Next-GSQ-RCO-IQ1_M-00001-of-00002.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("131072")
            self.out_var.set("-1")
            self.reasoning_var.set("3000")
            self.cpu_moe_var.set("0")
            self.port_var.set("8080")
            self.remote_port_var.set("8080")
            self.q4_kv_var.set(False)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Qwen 3.8 Flash Next Coder (MI50): Strata ROCm HIP | 128k Ctx (131,072 token) | VRAM ~24GB | Porta :8080",
                    fg="#a6e3a1"
                )
            if select_model: self.select_model_by_keyword("flash")
        elif preset_type in ["game_dev_pipeline", "game_dev", "game"]:
            self.load_preset("qwen38_flash_next_128k", select_model=select_model)
            game_sk = os.path.join(REPO_DIR, "skills", "GAME_DEV_MASTER_SKILLS.md")
            if os.path.isfile(game_sk) and hasattr(self, "skills_file_var"):
                self.skills_file_var.set(game_sk)
                if hasattr(self, "skills_info_lbl"):
                    self.skills_info_lbl.config(
                        text=f"Linee guida/Skill attive: GAME_DEV_MASTER_SKILLS.md ({game_sk})",
                        fg="#a6e3a1"
                    )
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🎮 3D Game Dev Mode: Qwen Flash Next | Babylon.js + Blender + glTF Transform + Playwright | 128k Ctx",
                    fg="#a6e3a1"
                )
        elif preset_type in ["qwen38_512k", "qwen38_27b"]:
            self.set_remote_model_entry("Qwen3.8-27B-GSQ-RCO-IQ3_S-mtp.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("524288")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(False)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Qwen 3.8 27B IQ3_S (MI50): DFlash2 Q8_0 | KV FP16 (~26GB VRAM) | 512k YaRN | Output: -1 | Porta :8085",
                    fg="#a6e3a1"
                )
        elif preset_type == "qwen38_256k":
            self.set_remote_model_entry("Qwen3.8-27B-GSQ-RCO-IQ3_S-mtp.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("262144")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(False)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Qwen 3.8 27B IQ3_S (MI50): DFlash2 Q8_0 | KV FP16 (~26GB VRAM) | 256k Nativo | Output: -1 | Porta :8085",
                    fg="#a6e3a1"
                )
        elif preset_type == "qwen38_64k":
            self.set_remote_model_entry("Qwen3.8-27B-GSQ-RCO-IQ3_S-mtp.gguf")
            self.ngl_var.set("99")
            self.ctx_var.set("64000")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(False)
            self.flash_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Qwen 3.8 27B IQ3_S (MI50): DFlash2 Q8_0 | KV FP16 (~26GB VRAM) | 64k Turbo | Output: -1 | Porta :8085",
                    fg="#a6e3a1"
                )
        elif preset_type == "35b_256k":
            # MOTIVAZIONE ARCHITETTURALE: Preset ottimizzato per server GPU AMD Instinct MI50 (32GB HBM2).
            # Ornith 1.5 35B A3B gira interamente in VRAM (ngl 99, cpu_moe 0) consumando ~22GB/32GB con contesto esteso 254k su porta 8085.
            self.set_remote_model_entry("ornith-35b")
            self.ngl_var.set("99")
            self.ctx_var.set("254000")
            self.out_var.set("-1")
            self.reasoning_var.set("2000")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.flash_var.set(True)
            self.q4_kv_var.set(False)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="🚀 Ornith 35B (256k Full VRAM): ROCm MI50 | 254k Ctx | ngl 99, CPU-MoE 0 | Porta :8085",
                    fg="#a6e3a1"
                )
            if select_model: self.select_model_by_keyword("35b")
        elif preset_type == "35b_70k":
            self.set_remote_model_entry("ornith-35b")
            self.ngl_var.set("35")
            self.ctx_var.set("70000")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("29")
            self.port_var.set("8080")
            self.remote_port_var.set("8080")
            self.q4_kv_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Ornith 35B (70k): ROCm HIP | 70k Ctx | ngl 35, CPU-MoE 29 | q4_0 KV | Porta :8080",
                    fg="#fab387"
                )
            if select_model: self.select_model_by_keyword("35b")
        elif preset_type == "35b_32k":
            self.set_remote_model_entry("ornith-35b")
            self.ngl_var.set("35")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("29")
            self.port_var.set("8081")
            self.remote_port_var.set("8081")
            self.q4_kv_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Ornith 35B (32k): ROCm HIP | 32k Ctx | ngl 35, CPU-MoE 29 | q4_0 KV | Porta :8081",
                    fg="#fab387"
                )
            if select_model: self.select_model_by_keyword("35b")
        elif preset_type == "9b_gpu":
            self.set_remote_model_entry("ornith-9b")
            self.ngl_var.set("999")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("2048")
            self.cpu_moe_var.set("0")
            self.port_var.set("8081")
            self.remote_port_var.set("8081")
            self.q4_kv_var.set(False)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Ornith 9B: ROCm HIP | 32k Ctx | ngl 999 (Full GPU) | Reasoning 2048 | Porta :8081",
                    fg="#89b4fa"
                )
            if select_model: self.select_model_by_keyword("9b")
        elif preset_type in ["gemma", "12b", "26b"]:
            self.set_remote_model_entry("gemma-4-e4b-uncensored-hauhaucs-aggressive-q6-k-p")
            self.ngl_var.set("999")
            self.ctx_var.set("131072")
            self.out_var.set("-1")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8081")
            self.remote_port_var.set("8081")
            self.q4_kv_var.set(False)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Gemma 4B Uncensored (RAG): 131k Ctx Nativo | Output: -1 | Porta :8081",
                    fg="#f9e2af"
                )
            if select_model: self.select_model_by_keyword("gemma")
        elif preset_type in ["3b", "4b", "spark"]:
            self.ngl_var.set("999")
            self.ctx_var.set("254000")
            self.out_var.set("4096")
            self.reasoning_var.set("0")
            self.cpu_moe_var.set("0")
            self.port_var.set("8090")
            self.remote_port_var.set("8090")
            self.q4_kv_var.set(True)
            if hasattr(self, "preset_banner_lbl"):
                self.preset_banner_lbl.config(
                    text="⚡ Spark-X2.5 4B Q8 (Memoria VRAM MI50): 254k Ctx | Porta :8090",
                    fg="#a6e3a1"
                )
            if select_model: self.select_model_by_keyword("spark")
        self.update_net_labels()

    def select_model_by_keyword(self, kw):
        if self.op_mode_var.get() == "client":
            if hasattr(self, "remote_model_combo") and self.remote_model_combo:
                values = list(self.remote_model_combo["values"])
                for val in values:
                    if kw.lower() in val.lower():
                        self.remote_model_var.set(val)
                        return
            self.remote_model_var.set(kw)
        else:
            for m in self.models_list:
                if kw.lower() in m["name"].lower():
                    self.model_var.set(m["display"])
                    break

    def is_port_in_use(self, port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex(('127.0.0.1', int(port))) == 0

    def free_port(self, port):
        try:
            subprocess.run(["fuser", "-k", f"{port}/tcp"], stderr=subprocess.DEVNULL)
            subprocess.run(["pkill", "-9", "-f", "strata"], stderr=subprocess.DEVNULL)
            time.sleep(1.5)
        except Exception:
            pass

    def update_models_json(self, model_id, model_name, endpoint, ctx, max_out, has_reasoning):
        # Pi valida maxTokens > 0: se max_out e' -1 (unlimited in llama-server), usa 32768 per la specifica di Pi
        max_tokens_val = 32768 if max_out <= 0 else max_out
        # Abilita input multimodale ("image") per i modelli dotati di mmproj (Qwen 3.8, Inkling, Nemotron, Gemma)
        _low_m = f"{model_id} {model_name}".lower()
        _is_vision = any(k in _low_m for k in ("qwen3.8", "qwen3-8", "inkling", "nemotron", "gemma"))
        entry = {
            "id": model_id,
            "name": model_name,
            "reasoning": has_reasoning,
            "input": ["text", "image"] if _is_vision else ["text"],
            "contextWindow": ctx,
            "maxTokens": max_tokens_val,
            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
        }

        # Ruoli di workflow Trio: Planner / Developer
        wf_mode = getattr(self, "workflow_mode_var", None)
        mode = wf_mode.get() if wf_mode else "single"
        if mode == "single":
            plan_id = model_id
            act_id = model_id
            handover_cfg = "manual"
        else:
            plan_sel = self.workflow_planner_var.get() if hasattr(self, "workflow_planner_var") else ""
            act_sel = self.workflow_coder_var.get() if hasattr(self, "workflow_coder_var") else ""
            plan_id = self.resolve_model_id(plan_sel) or model_id
            act_id = self.resolve_model_id(act_sel) or model_id
            handover_cfg = "auto" if plan_id != act_id else "manual"

        # 1. Aggiorna configurazione (~/.config/little-coder/models.json e repo models.json)
        target_files = [CONFIG_PATH, os.path.join(REPO_DIR, "models.json")]
        if os.path.exists("/root/.config/little-coder"):
            target_files.append("/root/.config/little-coder/models.json")

        for cfg_file in target_files:
            try:
                cfg = {}
                if os.path.isfile(cfg_file):
                    with open(cfg_file, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                providers = cfg.setdefault("providers", {})
                provider = providers.setdefault("llamacpp", {})
                provider.update({
                    "api": "openai-completions",
                    "baseUrl": endpoint,
                    "apiKey": "local"
                })
                models = provider.setdefault("models", [])
                for i, existing in enumerate(models):
                    if existing.get("id") == model_id:
                        models[i] = entry
                        break
                else:
                    models.append(entry)

                if act_id and act_id != model_id:
                    for existing in models:
                        if existing.get("id") == act_id:
                            break
                    else:
                        models.append({
                            "id": act_id,
                            "name": act_id,
                            "reasoning": True,
                            "input": ["text"],
                            "contextWindow": ctx,
                            "maxTokens": max_tokens_val,
                            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
                        })

                cfg["default"] = f"llamacpp/{model_id}"
                cfg["planModel"] = f"llamacpp/{plan_id}"
                cfg["actionModel"] = f"llamacpp/{act_id}"
                cfg["handover"] = handover_cfg
                os.makedirs(os.path.dirname(cfg_file), exist_ok=True)
                with open(cfg_file, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, indent=2)
                    f.write("\n")
            except Exception as e:
                safe_log(f"[WARN] Impossibile aggiornare {cfg_file}: {e}")

        # 2. Sincronizza ~/.pi/agent/settings.json affinche' Pi selezioni direttamente llamacpp/{model_id}
        agent_dirs = [os.path.join(HOME, ".pi", "agent")]
        if os.path.exists("/root/.pi/agent") and "/root/.pi/agent" not in agent_dirs:
            agent_dirs.append("/root/.pi/agent")

        for ad in agent_dirs:
            try:
                st_path = os.path.join(ad, "settings.json")
                st = {}
                if os.path.isfile(st_path):
                    with open(st_path, "r", encoding="utf-8") as f:
                        st = json.load(f)
                st["defaultProvider"] = "llamacpp"
                st["defaultModel"] = model_id
                os.makedirs(ad, exist_ok=True)
                with open(st_path, "w", encoding="utf-8") as f:
                    json.dump(st, f, indent=2)
                    f.write("\n")
            except Exception as e:
                safe_log(f"[WARN] Impossibile aggiornare {ad}/settings.json: {e}")

            # 3. Sincronizza ~/.pi/agent/models.json con il provider llamacpp
            try:
                m_path = os.path.join(ad, "models.json")
                pm = {}
                if os.path.isfile(m_path):
                    with open(m_path, "r", encoding="utf-8") as f:
                        pm = json.load(f)
                p_prov = pm.setdefault("providers", {})
                p_lc = p_prov.setdefault("llamacpp", {})
                p_lc.update({
                    "baseUrl": endpoint,
                    "api": "openai-completions",
                    "apiKey": "local",
                    "compat": {
                        "supportsDeveloperRole": False,
                        "supportsReasoningEffort": False
                    }
                })
                p_models = p_lc.setdefault("models", [])
                for i, existing in enumerate(p_models):
                    if existing.get("id") == model_id:
                        p_models[i] = entry
                        break
                else:
                    p_models.append(entry)
                with open(m_path, "w", encoding="utf-8") as f:
                    json.dump(pm, f, indent=2)
                    f.write("\n")
            except Exception as e:
                safe_log(f"[WARN] Impossibile aggiornare {ad}/models.json: {e}")

    def _ensure_gpu_servers(self, script_item, host, port, ctx_val, mem_port_str):
        """Fase di avvio GPU (aggancio script tendina): verifica che il modello principale
        selezionato e Spark memoria siano attivi; se spenti li lancia via SSH con lo script
        agganciato alla entry e attende il readiness dell'endpoint HTTP."""
        ep_url = f"http://{host}:{port}/v1/models"

        def _port_alive(base_url, timeout=2.5):
            try:
                req = urllib.request.Request(base_url, headers={"User-Agent": "LittleCoderGUI"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.status == 200
            except Exception:
                return False

        def _wait_ready(base_url, max_wait=120.0):
            t_end = time.time() + max_wait
            while time.time() < t_end:
                if _port_alive(base_url):
                    return True
                time.sleep(2.0)
            return _port_alive(base_url)

        def _ssh_launch(script_path, port_val, ctx_launch, log_file):
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            is_local = (host in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32")
            if is_local:
                try:
                    subprocess.run(f"fuser -k {port_val}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port_val}' 2>/dev/null || true", shell=True)
                    time.sleep(1.0)
                    subprocess.run(f"nohup env PORT={port_val} CTX_SIZE={ctx_launch} {script_path} {port_val} {ctx_launch} > {log_file} 2>&1 &", shell=True)
                    return True
                except Exception as e:
                    safe_log(f"[WARN] Avvio locale {script_path}: {e}")
                    return False
            else:
                ssh_base = ["ssh", "-n", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5", f"user@{host}"]
                kill_cmd = ssh_base + [
                    f"fuser -k {port_val}/tcp 2>/dev/null; pkill -9 -f 'llama-server.*--port {port_val}' 2>/dev/null || true"
                ]
                try:
                    subprocess.run(kill_cmd, timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    time.sleep(1.2)
                except Exception:
                    pass
                remote_cmd = f"nohup env PORT={port_val} CTX_SIZE={ctx_launch} {script_path} {port_val} {ctx_launch} > {log_file} 2>&1 &"
                try:
                    subprocess.run(ssh_base + [remote_cmd], timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    return True
                except Exception as e:
                    safe_log(f"[WARN] Avvio SSH {script_path}: {e}")
                    return False

        role = script_item.get("role", "primary") if script_item else "primary"
        mem_ctx = max(32768, parse_context_size(ctx_val, default=131072))
        if role == "memory":
            script = script_item.get("script") or "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
            label, log_file, launch_port, launch_ctx = "LFM3 Memoria", "/home/user/Documenti/memory_server.log", port, mem_ctx
        else:
            script = script_item.get("script") or "/home/user/Scrivania/Ai/run_qwen3.8-27-q4.sh"
            label, log_file, launch_port, launch_ctx = "LLM Principale", f"/home/user/Documenti/llm_{port}.log", port, ctx_val
        if _port_alive(ep_url):
            self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ✅ {label} attivo su http://{host}:{launch_port}/v1", fg="#a6e3a1"))
        else:
            self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] {label} spento: lancio {os.path.basename(script)} su :{launch_port}...", fg="#fab387"))
            launched = _ssh_launch(script, launch_port, launch_ctx, log_file)
            if _wait_ready(ep_url, max_wait=120.0):
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ✅ {label} operativo su :{launch_port}!", fg="#a6e3a1"))
            elif launched:
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ⏳ {label} in caricamento pesi su :{launch_port} (procedo)...", fg="#f9e2af"))
            else:
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ⚠️ {label} non avviato (errore SSH/script). Procedo comunque.", fg="#f38ba8"))
        # Memoria GPU aggiuntiva (:8090 default) + Vision CPU (:8095) fissi per ogni avvio primary
        mem_port_str = (mem_port_str or "").strip() or "8090"
        if role == "primary" and str(mem_port_str) != str(launch_port):
            mem_url = f"http://{host}:{mem_port_str}/v1/models"
            if _port_alive(mem_url):
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ✅ Memoria GPU attiva su :{mem_port_str}", fg="#a6e3a1"))
            else:
                mem_entry = next((s for s in self.server_scripts if s.get("role") == "memory"), None)
                mem_script = mem_entry.get("script") if mem_entry else "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] Memoria GPU spenta: lancio {os.path.basename(mem_script)} su :{mem_port_str} (ctx {mem_ctx})...", fg="#fab387"))
                launched_s = _ssh_launch(mem_script, mem_port_str, mem_ctx, "/home/user/Documenti/memory_server.log")
                if _wait_ready(mem_url, max_wait=90.0):
                    self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ✅ Memoria GPU operativa su :{mem_port_str}!", fg="#a6e3a1"))
                elif launched_s:
                    self.task_queue.put(lambda: self.status_lbl.config(text=f"[Avvio] ⏳ LFM3 Memoria in caricamento pesi su :{mem_port_str} (procedo)...", fg="#f9e2af"))
        if role == "primary":
            vis_url = f"http://{host}:8095/v1/models"
            if not _port_alive(vis_url):
                vis_script = "/home/user/Scrivania/Ai/run_qwen3_vl_4b_vision_cpu.sh"
                self.task_queue.put(lambda: self.status_lbl.config(text="[Avvio] Vision CPU spenta: lancio Qwen3-VL-4B su :8095...", fg="#fab387"))
                _ssh_launch(vis_script, "8095", "4096", "/home/user/Documenti/vision_cpu_server.log")
                _wait_ready(vis_url, max_wait=30.0)
        self.refresh_dual_llm_status()

    def start_stack_thread(self):
        self.save_last_config()
        self.start_btn.config(state="disabled")

        if self.op_mode_var.get() == "client":
            self.status_lbl.config(text="[1/3] Contatto server GPU...", fg="#89dceb")
            # Lettura sicura delle variabili Tkinter sul main thread prima di avviare il thread di background
            def _safe_int(v, default):
                try:
                    return int(str(v).strip() or str(default))
                except (TypeError, ValueError):
                    return default
            params = {
                "remote_ip": self.remote_ip_var.get().strip() or "http://127.0.0.1:8080/v1",
                "mgr_port": self.remote_mgr_port_var.get().strip() or "8082",
                "llm_port": self.remote_port_var.get().strip() or "8080",
                "selected_model": self.remote_model_var.get().strip(),
                "work_dir": self.workdir_var.get().strip() or REPO_DIR,
                "ctx": parse_context_size(self.ctx_var.get()),
                "max_out": parse_max_out(self.out_var.get()),
                "ngl": self.ngl_var.get().strip() or "999",
                "reasoning": _safe_int(self.reasoning_var.get(), 1500),
                "cpu_moe": _safe_int(self.cpu_moe_var.get(), 0),
                "flash_attn": bool(self.flash_var.get()),
                "q4_kv": bool(self.q4_kv_var.get()),
                "auto_switch": bool(self.auto_switch_var.get()),
                "memory_port": self.memory_port_var.get().strip() if hasattr(self, "memory_port_var") else "8085",
                "context_file": self.context_file_var.get().strip(),
            }
            t = threading.Thread(target=self.start_client_stack, args=(params,), daemon=True)
            t.start()
        else:
            self.status_lbl.config(text="Configurazione memorizzata. Avvio in corso...", fg="#89dceb")
            t = threading.Thread(target=self.start_stack, daemon=True)
            t.start()

    def start_client_stack(self, p):
        try:
            raw_target = p["remote_ip"].strip() or "http://127.0.0.1:8080/v1"
            if not raw_target.startswith("http://") and not raw_target.startswith("https://"):
                raw_target = f"http://{raw_target}"
            clean_target = raw_target.rstrip("/")
            if clean_target.endswith("/v1"):
                endpoint = clean_target
            else:
                endpoint = f"{clean_target}/v1"

            mgr_port = p["mgr_port"]
            llm_port = p["llm_port"]
            selected_model = p["selected_model"] or "default-local-model"
            # BUGFIX: se il campo IP non contiene la porta (es. "127.0.0.1"),
            # l'endpoint cadeva su porta 80 e il LLM non era mai raggiungibile.
            _parsed_ep = urllib.parse.urlparse(endpoint)
            ep_host = _parsed_ep.hostname or "127.0.0.1"
            ep_port = _parsed_ep.port or llm_port
            endpoint = f"http://{ep_host}:{ep_port}/v1"
            work_dir = os.path.normpath(p["work_dir"])
            ctx = p["ctx"]
            max_out = p["out"] if "out" in p else p["max_out"]
            ngl = p["ngl"]
            reasoning = p["reasoning"]
            cpu_moe = p["cpu_moe"]
            flash_attn = p["flash_attn"]
            q4_kv = p["q4_kv"]
            auto_switch = p["auto_switch"]

            # Estrazione hostname per eventuale server manager remoto
            host_part = clean_target.split("://")[-1].split(":")[0].split("/")[0]
            mgr_url = f"http://{host_part}:{mgr_port}/api"

            model_id = selected_model
            model_name = selected_model

            # 0. FASE AVVIO GPU: aggancio script dalla tendina — verifica/avvio LLM principale + Spark memoria
            script_item = next((s for s in self.server_scripts if s["name"] == selected_model), None)
            if script_item is not None:
                mem_port_str = (p.get("memory_port") or "8085").strip() or "8085"
                self._ensure_gpu_servers(script_item, ep_host, ep_port, ctx, mem_port_str)

            # 1. Se richiesto e se c'è un server manager GPU attivo, richiedi caricamento modello
            if auto_switch and selected_model and script_item is None:
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[1/3] Verifica disponibilità modello '{selected_model}'...", fg="#89dceb"))
                try:
                    payload = json.dumps({
                        "model_name": selected_model,
                        "port": int(llm_port),
                        "ctx": ctx,
                        "out": max_out,
                        "ngl": ngl,
                        "reasoning": reasoning,
                        "cpu_moe": cpu_moe,
                        "flash_attn": flash_attn,
                        "q4_kv": q4_kv
                    }).encode("utf-8")
                    req = urllib.request.Request(f"{mgr_url}/start-model", data=payload, headers={"Content-Type": "application/json", "User-Agent": "LittleCoderClient"})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        data = json.loads(resp.read().decode())
                        if data.get("status") == "ready":
                            model_id = data.get("model_id", model_id)
                            model_name = data.get("model_name", model_name)
                            endpoint = data.get("endpoint", endpoint)
                            reused = data.get("reused", False)
                            msg = "Modello già pronto in VRAM!" if reused else "Modello caricato in VRAM con successo!"
                            self.task_queue.put(lambda: self.status_lbl.config(text=f"[2/3] {msg}", fg="#a6e3a1"))
                except Exception:
                    # Backend standard (llama-server, Ollama, vLLM, LM Studio) senza demone manager ausiliario
                    self.task_queue.put(lambda: self.status_lbl.config(text=f"[1/3] Endpoint attivo su {endpoint} con '{selected_model}'", fg="#a6e3a1"))

            # 2. Aggiorna configurazione locale (~/.config/little-coder/models.json)
            self.task_queue.put(lambda: self.status_lbl.config(text="[3/3] Configurazione Little-Coder e avvio terminale...", fg="#89dceb"))
            self.update_models_json(model_id, model_name, endpoint, ctx, max_out, reasoning > 0)
            self.task_queue.put(self.save_last_config)

            # 2b. Gestione Memoria Storica: Spark-X2.5-4B su VRAM GPU MI50 con 254k contesto
            # MOTIVAZIONE ARCHITETTURALE: La memoria e la compattazione sono delegate a Spark-X2.5-4B
            # allocato sulla VRAM della GPU MI50 (porta configurabile, default :8085) con 254k token,
            # azzerando l'overhead sul modello principale (Qwen :8085) e azzerando lo slot dopo la sintesi.
            mem_port = p.get("memory_port") or (self.memory_port_var.get().strip() if hasattr(self, "memory_port_var") else "8085") or "8085"
            remote_host = urllib.parse.urlparse(endpoint).hostname or "127.0.0.1"
            memory_url = f"http://{remote_host}:{mem_port}/v1/chat/completions"
            self.task_queue.put(lambda: self.status_lbl.config(
                text=f"[2/3] Memoria: Spark-X2.5-4B (GPU MI50 :{mem_port} - 254k Ctx) attiva", fg="#a6e3a1"
            ))

            # 3. Lancia terminale locale con little-coder (supporto Windows nativo e Linux)
            skills_file = getattr(self, "skills_file_var", None)
            skills_path = skills_file.get().strip() if skills_file else ""
            skill_cli_args = ""
            skill_display = "AGENTS.md (Trio Loop predefinito)"
            if skills_path and os.path.isfile(skills_path):
                skill_cli_args = f'--guidelines "{skills_path}"'
                skill_display = f"{os.path.basename(skills_path)}"

            context_file = p.get("context_file", "").strip() if isinstance(p, dict) else (self.context_file_var.get().strip() if hasattr(self, "context_file_var") else "")
            if context_file and os.path.isfile(context_file):
                prepared_skill = prepare_project_skill(context_file, work_dir)
                if prepared_skill and os.path.isfile(prepared_skill):
                    skill_cli_args = f'{skill_cli_args} --skill "{prepared_skill}"'.strip()
                    skill_display = f"{os.path.basename(context_file)} (/skill:project-context caricata)"

            # Verifica / indicizzazione automatica Knowledge Base RAG Ibrida (.pi/rag/project_rag.db)
            rag_display = "Nessun documento indicizzato"
            if getattr(self, "rag_documents", None):
                db_path = os.path.join(work_dir, ".pi", "rag", "project_rag.db")
                if not os.path.isfile(db_path) and HAVE_RAG_ENGINE:
                    try:
                        eng = rag_engine.HybridRAGEngine(db_path)
                        def _auto_prog(pct, phase, detail=""):
                            self.task_queue.put(lambda: self.status_lbl.config(
                                text=f"[Auto-RAG {int(pct)}%] {phase}", fg="#fab387"
                            ))
                            if hasattr(self, "rag_progress_bar"):
                                self.task_queue.put(lambda: self.rag_progress_bar.config(value=pct))
                                self.task_queue.put(lambda: self.rag_prog_pct_lbl.config(text=f"{int(pct)}%"))
                                self.task_queue.put(lambda: self.rag_prog_phase_lbl.config(text=phase))
                        eng.index_documents(self.rag_documents, progress_callback=_auto_prog)
                        self.task_queue.put(self.update_rag_index_status)
                    except Exception as e:
                        safe_log(f"[WARN] Errore auto-indicizzazione RAG: {e}")
                # Uso di un trattino anziché del pipe '|' per prevenire conflitti con l'interprete cmd.exe di Windows
                rag_display = f"RAG Ibrido ({len(self.rag_documents)} doc in SQLite) - Tool: rag_query"

            out_display = "illimitato (-1)" if max_out == -1 else str(max_out)
            # MOTIVAZIONE: Formattazione leggibile di contesti ad alta scala fino a 1M token (Spark-X2.5-4B)
            if ctx >= 1048576 and ctx % (1024 * 1024) == 0:
                ctx_display_param = f"{ctx} token ({ctx//(1024*1024)}M)"
            elif ctx >= 1024 and ctx % 1024 == 0:
                ctx_display_param = f"{ctx} token ({ctx//1024}k)"
            else:
                ctx_display_param = f"{ctx} token"

            # Ruoli Trio Workflow: Planner e Developer
            wf_mode = getattr(self, "workflow_mode_var", None)
            mode = wf_mode.get() if wf_mode else "single"
            if mode == "single":
                plan_ref = f"llamacpp/{model_id}"
                action_ref = f"llamacpp/{model_id}"
                handover_env = "manual"
                role_desc = "Modello Unico (Nessuno swap in VRAM)"
                p_display = model_name
                c_display = f"{model_name} (Identico al Planner - Zero Swap)"
            else:
                plan_sel = self.workflow_planner_var.get() if hasattr(self, "workflow_planner_var") else ""
                act_sel = self.workflow_coder_var.get() if hasattr(self, "workflow_coder_var") else ""
                p_id = self.resolve_model_id(plan_sel) or model_id
                c_id = self.resolve_model_id(act_sel) or model_id
                plan_ref = f"llamacpp/{p_id}"
                action_ref = f"llamacpp/{c_id}"
                handover_env = "auto" if p_id != c_id else "manual"
                role_desc = "Ruoli Separati (Hot-Swap VRAM abilitato)"
                p_display = plan_sel or p_id
                c_display = act_sel or c_id

            if sys.platform == "win32":
                cli_mjs = os.path.normpath(os.path.join(REPO_DIR, "bin", "little-coder.mjs"))
                node_exe = get_valid_node_executable()
                node_dir = os.path.dirname(node_exe) if os.path.isfile(node_exe) else ""
                path_prepend = f'set "PATH={node_dir};%PATH%"\n' if node_dir else ""
                # Escape preventivo dei caratteri di shell speciali per il file batch Windows
                rag_display_bat = rag_display.replace("|", "^|").replace("&", "^&")

                bat_script = f"""@echo off
chcp 65001 > nul
title Little-Coder Client [{model_id}] (Trio Loop)
{path_prepend}set "LLAMACPP_BASE_URL={endpoint}"
set "LLAMACPP_API_KEY=local"
set "LITTLE_CODER_PLAN_MODEL={plan_ref}"
set "LITTLE_CODER_ACTION_MODEL={action_ref}"
set "LITTLE_CODER_MODEL_HANDOVER={handover_env}"
set "LITTLE_CODER_COMPACT_AT_PERCENT=85"
set "LITTLE_CODER_NO_UPDATE_CHECK=1"
set "LITTLE_CODER_MEMORY_URL={memory_url}"
set "LITTLE_CODER_MEMORY_MODEL=LFM3-1.7B"
set "LITTLE_CODER_VISION_URL={memory_url.replace(f':{mem_port}', ':8095')}"
set "LITTLE_CODER_VISION_MODEL=Qwen3-VL-4B-Instruct"
set "LITTLE_CODER_BASH_ALLOW=git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,nohup,sleep,pkill,kill,cmd,cmd.exe,mvn,mvn.cmd,./mvnw,gradle,./gradlew"

cls
echo ======================================================================
echo  [LITTLE-CODER] CLIENT LLM - TRIO LOOP: PLANNER - CODER - CRITIC
echo ======================================================================
echo Endpoint LLM   : {endpoint}
echo Modello Server : {model_name}
echo Strategia Ruoli: {role_desc}
echo Modello Planner: {p_display}
echo Modello Coder  : {c_display}
echo Memoria Storica: Spark-X2.5-4B (GPU MI50 :{mem_port} - 254k Ctx)
echo Cartella Lavoro: {work_dir}
echo Skill / Ruoli  : {skill_display}
echo Knowledge Base : {rag_display_bat}
echo Parametri LLM  : {ctx_display_param} ^| Max out: {out_display} ^| Reasoning: {reasoning}
echo Node.js Runtime: {node_exe}
echo ----------------------------------------------------------------------
echo Comandi metodologici del Trio pronti nella chat:
echo   /planner [task] - Analisi ^& scomposizione e criteri di accettazione
echo   /coder   [istr] - Implementazione fedele del piano / fix mirati
echo   /critic  [istr] - Esecuzione test, review mirata, verdetto
echo   /game    [brief] - Modalita' 3D Game: Babylon.js + Blender + glTF + Playwright
echo   /workflow       - Stato del ciclo e verdetto attuale
echo   /memory         - Stato memoria e parametri di contesto
echo ======================================================================
echo.
cd /d "{work_dir}"
"{node_exe}" "{cli_mjs}" --model "llamacpp/{model_id}" {skill_cli_args} --approve
echo.
pause
"""
                temp_bat = os.path.join(LOG_DIR, "launch_terminal_client.bat")
                with open(temp_bat, "w", encoding="utf-8") as f:
                    f.write(bat_script)

                try:
                    subprocess.Popen(f'start "Little-Coder Client [{model_id}]" cmd.exe /k "{temp_bat}"', shell=True)
                    self.task_queue.put(lambda: self.status_lbl.config(text="Little-Coder Client avviato nella console Windows!", fg="#a6e3a1"))
                except Exception as e:
                    err_cmd = str(e)
                    self.task_queue.put(lambda: messagebox.showerror("Errore Console", f"Impossibile avviare la console Windows:\n{err_cmd}"))
                    self.task_queue.put(lambda: self.status_lbl.config(text="Errore avvio console.", fg="#f38ba8"))
            else:
                ctx_display = skill_display
                terminal_script = f"""#!/usr/bin/env bash
export PATH="{NODE_BIN_DIR}:$HOME/.local/bin:$HOME/.npm-global/bin:$PATH"
export LLAMACPP_BASE_URL="{endpoint}"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_PLAN_MODEL="{plan_ref}"
export LITTLE_CODER_ACTION_MODEL="{action_ref}"
export LITTLE_CODER_MODEL_HANDOVER="{handover_env}"
export LITTLE_CODER_COMPACT_AT_PERCENT="85"
export LITTLE_CODER_NO_UPDATE_CHECK="1"
export LITTLE_CODER_MEMORY_URL="{memory_url}"
export LITTLE_CODER_MEMORY_MODEL="LFM3-1.7B"
export LITTLE_CODER_VISION_URL="{memory_url.replace(f':{mem_port}', ':8095')}"
export LITTLE_CODER_VISION_MODEL="Qwen3-VL-4B-Instruct"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,nohup,sleep,pkill,kill,cmd,cmd.exe,mvn,mvn.cmd,./mvnw,gradle,./gradlew"

clear
echo "======================================================================"
echo " 🌐 LITTLE-CODER (CLIENT) — TRIO LOOP: PLANNER ➔ CODER ➔ CRITIC"
echo "======================================================================"
echo "🔗 Endpoint LLM   : {endpoint}"
echo "🧠 Modello Server : {model_name}"
echo "🎭 Strategia Ruoli: {role_desc}"
echo "🧠 Modello Planner: {p_display}"
echo "💻 Modello Coder  : {c_display}"
echo "🧠 Memoria Storica: Spark-X2.5-4B (GPU MI50 :{mem_port} - 254k contesto)"
echo "📁 Cartella Lavoro: {work_dir}"
echo "📄 Contesto / MD  : {ctx_display}"
echo "📐 Contesto       : {ctx_display_param} | Max out: {out_display} | Reasoning: {reasoning}"
echo "----------------------------------------------------------------------"
echo "Comandi metodologici del Trio pronti nella chat:"
echo "  /planner [task] - Analisi & scomposizione e criteri di accettazione"
echo "  /coder   [istr] - Implementazione fedele del piano / fix mirati"
echo "  /critic  [istr] - Esecuzione test via bash, review mirata, verdetto"
echo "  /game    [brief] - Modalità 3D Game: Babylon.js + Blender + glTF + Playwright"
echo "  /workflow       - Stato del ciclo e verdetto attuale"
echo "======================================================================"
echo

cd "{work_dir}"
python3 "{REPO_DIR}/tools/genera_repo_map.py" --target-dir "{work_dir}" 2>/dev/null || true
little-coder --model "llamacpp/{model_id}" {skill_cli_args} --approve
echo
read -r -p "Premi INVIO per chiudere questa sessione..."
"""
                temp_sh = os.path.join(LOG_DIR, "launch_terminal_client.sh")
                with open(temp_sh, "w") as f:
                    f.write(terminal_script)
                os.chmod(temp_sh, 0o755)

                term_cmd = "gnome-terminal"
                try:
                    subprocess.Popen([
                        term_cmd,
                        f"--working-directory={work_dir}",
                        f"--title=Little-Coder Client [{model_id}] (Trio Loop)",
                        "--",
                        "bash", temp_sh
                    ])
                    self.task_queue.put(lambda: self.status_lbl.config(text="Little-Coder Client avviato con successo nel terminale locale!", fg="#a6e3a1"))
                except Exception:
                    try:
                        subprocess.Popen(["x-terminal-emulator", "-e", f"bash {temp_sh}"])
                        self.task_queue.put(lambda: self.status_lbl.config(text="Little-Coder Client avviato con successo nel terminale locale!", fg="#a6e3a1"))
                    except Exception as e:
                        err_term = str(e)
                        self.task_queue.put(lambda: messagebox.showerror("Errore Terminale", f"Impossibile avviare il terminale:\n{err_term}"))
                        self.task_queue.put(lambda: self.status_lbl.config(text="Errore avvio terminale.", fg="#f38ba8"))
        except Exception as e:
            err_gen = str(e)
            safe_log(f"[ERROR] Errore start_client_stack: {err_gen}")
            self.task_queue.put(lambda: self.status_lbl.config(text=f"Errore avvio: {err_gen}", fg="#f38ba8"))
            self.task_queue.put(lambda: messagebox.showerror("Errore Avvio Little-Coder", f"Si è verificato un errore durante l'avvio:\n{err_gen}"))
        finally:
            self.task_queue.put(lambda: self.start_btn.config(state="normal"))

    def start_stack(self):
        try:
            self._do_start_stack()
        except Exception as e:
            err_stk = str(e)
            safe_log(f"[ERROR] start_stack crash: {err_stk}")
            self.task_queue.put(lambda: messagebox.showerror("Errore Avvio Stack", f"Si è verificato un errore durante l'avvio dello stack:\n{err_stk}"))
            self.task_queue.put(lambda: self.status_lbl.config(text=f"Errore: {err_stk}", fg="#f38ba8"))
        finally:
            self.task_queue.put(lambda: self.start_btn.config(state="normal"))

    def _do_start_stack(self):
        m = self.get_selected_model_info()
        if not m:
            messagebox.showerror("Errore", "Nessun modello GGUF selezionato!")
            return

        # Verifica che il binario llama-server locale esista prima di lanciare Popen:
        # se mancante (o senza ROCm su questo PC), evita il fallimento silenzioso del thread.
        if not os.path.exists(DEFAULT_LLAMA_SERVER):
            self.task_queue.put(
                lambda: self.status_lbl.config(
                    text="\u274c llama-server locale non trovato - usa la modalit\u00e0 Client (GPU remota).",
                    fg="#f38ba8"))
            self.task_queue.put(
                lambda: messagebox.showerror(
                    "llama-server non trovato",
                    "Il binario llama-server locale\n\n    %s\n\nnon esiste su questo PC.\n\nLa modalit\u00e0 'Locale' esegue il modello su QUESTO PC, che ha una AMD Instinct MI50 (ROCm 6.2) utilizzabile.\n\nSe manca, reinstallalo in /home/user/Documenti/milpster-llama.cpp-mi50/build-rocm/bin/llama-server." % DEFAULT_LLAMA_SERVER))
            return

        self.save_last_config()
        self.start_btn.config(state="disabled")

        model_path = m["path"]
        model_stem = os.path.splitext(m["name"])[0]
        model_id = "".join(c if c.isalnum() else "-" for c in model_stem.lower()).strip("-")

        port = self.port_var.get().strip() or "8080"
        host = "0.0.0.0" if (hasattr(self, "bind_all_var") and self.bind_all_var.get()) else "127.0.0.1"
        endpoint = f"http://127.0.0.1:{port}/v1"
        net_endpoint = f"http://0.0.0.0:{port}/v1" if host == "0.0.0.0" else endpoint
        ctx = parse_context_size(self.ctx_var.get())
        if ctx < 8192:
            ctx = 32768
        max_out = parse_max_out(self.out_var.get())
        ngl = self.ngl_var.get().strip() or "35"
        reasoning = int(self.reasoning_var.get().strip() or "0")
        n_cpu_moe = int(self.cpu_moe_var.get().strip() or "0")
        flash_attn = "on" if self.flash_var.get() else "off"
        work_dir = self.workdir_var.get().strip() or HOME

        self.status_lbl.config(text=f"Verifica disponibilità modello su GPU...", fg="#89dceb")

        # Verifica intelligente porte candidate (porta configurata + standard 8085, 8081, 8080)
        candidate_ports = []
        try:
            p_val = int(port)
            if p_val not in candidate_ports:
                candidate_ports.append(p_val)
        except Exception:
            pass
        for cp in [8085, 8081, 8080]:
            if cp not in candidate_ports:
                candidate_ports.append(cp)

        server_ready = False
        active_found_port = None
        model_base = os.path.basename(model_path).lower()
        model_stem = os.path.splitext(model_base)[0]
        generic_aliases = {"", "default", "default-local-model"}

        for cp in candidate_ports:
            if self.is_port_in_use(cp):
                try:
                    req_test = urllib.request.Request(f"http://127.0.0.1:{cp}/v1/models", headers={"User-Agent": "LittleCoderGUI"})
                    with urllib.request.urlopen(req_test, timeout=1.5) as resp:
                        data = json.loads(resp.read().decode())
                        models_list = data.get("data", [])
                        if models_list:
                            m0 = models_list[0]
                            candidates = [m0.get("id", "")] + list(m0.get("aliases", []) or [])
                            norm_cands = {c.lower() for c in candidates if c and c.lower() not in generic_aliases}
                            if model_id.lower() in norm_cands or model_base in norm_cands or model_stem in norm_cands:
                                active_found_port = cp
                                break
                except Exception:
                    pass

        if active_found_port is not None:
            port = str(active_found_port)
            self.port_var.set(port)
            endpoint = f"http://127.0.0.1:{port}/v1"
            net_endpoint = f"http://0.0.0.0:{port}/v1" if host == "0.0.0.0" else endpoint
            self.status_lbl.config(text=f"Server già attivo con questo modello su porta {port}!", fg="#a6e3a1")
            server_ready = True
        else:
            # Arresto deterministico di qualsiasi server LLM/script precedente per liberare tutta la VRAM MI50
            # ed evitare conflitti di porta o OOM quando si passa a modelli grandi (es. Inkling 22GB).
            self.status_lbl.config(text="Arresto server precedente e liberazione VRAM MI50...", fg="#fab387")
            if getattr(self, "server_process", None) is not None:
                try:
                    self.server_process.terminate()
                    self.server_process.wait(timeout=2)
                except Exception:
                    try:
                        self.server_process.kill()
                    except Exception:
                        pass
                self.server_process = None

            ports_to_free = list(dict.fromkeys(candidate_ports + [8087, 8090]))
            for cp in ports_to_free:
                if self.is_port_in_use(cp):
                    self.free_port(cp)
            for pattern in ["llama-server", "/Scrivania/Ai/run_"]:
                try:
                    subprocess.run(["pkill", "-9", "-f", pattern], stderr=subprocess.DEVNULL)
                except Exception:
                    pass

            # Attesa attiva (max 10s) che tutti i processi llama-server siano terminati e le porte libere
            for _ in range(20):
                alive = False
                try:
                    chk = subprocess.run(["pgrep", "-f", "llama-server"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if chk.returncode == 0:
                        alive = True
                except Exception:
                    pass
                ports_busy = any(self.is_port_in_use(cp) for cp in ports_to_free)
                if not alive and not ports_busy:
                    break
                time.sleep(0.5)
            time.sleep(0.5)

        if not server_ready:
            timestamp = time.strftime("%Y%m%d-%H%M%S")
            key = f"{model_id} {model_base}".lower()

            # Tabella ordinata di routing verso lo script dedicato in ~/Scrivania/Ai/:
            # ogni modello speciale richiede il proprio fork/binario llama-server compilato ad hoc.
            ai_dir = os.path.join(HOME, "Scrivania/Ai")
            script_rules = [
                (lambda k: "nariq" in k, ["run_qwen3.8-27b-nariq-su_llama_rnd.sh"]),
                (lambda k: "inkling" in k, ["run_inkling_2_mini_q8_dspark.sh", "run_inkling_2_mini.sh"]),
                (lambda k: any(t in k for t in ("flash-next", "flash_next", "strata")), ["run_qwen38_flash_next_coder.sh"]),
                (lambda k: "nemotron" in k and "74b" in k, ["run_nemotron_74b_a9b.sh"]),
                (lambda k: "nemotron" in k, ["run_nemotron_3_nano_30b.sh"]),
                (lambda k: any(t in k for t in ("lfm2.5", "lfm2-5", "lfm25")), ["run_lfm25_24b.sh"]),
                (lambda k: "ornith" in k and "bigbang" in k, ["run_ornith_bigbang_35b_q5_fast.sh", "run_ornith_bigbang_35b_q5.sh"]),
                (lambda k: "ornith" in k and "heretic" in k, ["run_ornith_heretic_35b_apex_quality.sh"]),
                (lambda k: "ornith" in k and "9b" in k, ["run_ornith15_9b.sh"]),
                (lambda k: "ornith" in k, ["run_ornith15_35b.sh"]),
                (lambda k: "twil" in k, ["run_twil_8b.sh"]),
                (lambda k: "kat" in k and "q6" in k, ["run_qwen38_kat_35b_q6_k.sh"]),
                (lambda k: "kat" in k or ("qwen" in k and "35b" in k), ["run_qwen38_kat_35b_q4_k_m.sh", "run_qwen38_kat_35b.sh"]),
                (lambda k: "turbo" in k, ["run_qwen38_27b_turbo_fusion.sh"]),
                (lambda k: "qwen" in k and ("q6" in k or "q6k" in k), ["run_qwen3.8-27b-q6k-su_llama_rnd.sh"]),
                (lambda k: "qwen" in k and ("27b" in k or "q4" in k), ["run_qwen3.8-27b-q4-su_llama_rnd.sh", "run_qwen3.8-27-q4.sh"]),
            ]

            dedicated_script = None
            for pred, candidates in script_rules:
                if pred(key):
                    for cand in candidates:
                        full_cand = os.path.join(ai_dir, cand)
                        if os.path.exists(full_cand):
                            dedicated_script = full_cand
                            break
                    if dedicated_script:
                        break

            self.log_file = os.path.join(LOG_DIR, f"llama-server-{model_id}-{timestamp}.log")
            env = os.environ.copy()
            env["LC_ALL"] = "C"
            env["NO_GUI"] = "1"
            env["PORT"] = str(port)
            env["CTX_SIZE"] = str(ctx)
            env["MODEL"] = model_path

            if dedicated_script:
                self.status_lbl.config(text=f"Avvio {os.path.basename(dedicated_script)} per {m['name']}...", fg="#fab387")
                cmd = ["bash", dedicated_script, str(port), str(ctx)]
            else:
                self.status_lbl.config(text=f"Avvio llama-server per {m['name']}...", fg="#fab387")
                env["OMP_NUM_THREADS"] = "6" if "35b" in key else "12"
                env["OMP_PROC_BIND"] = "close"
                env["OMP_PLACES"] = "cores"
                env["HSA_OVERRIDE_GFX_VERSION"] = "9.0.6"
                env["HIP_VISIBLE_DEVICES"] = "0"
                env["GPU_TARGETS"] = "gfx906"
                env["AMDGPU_TARGETS"] = "gfx906"
                env["GGML_CUDA_FATTN_PATH"] = "force_convert"
                env["GGML_TURBO_DECODE_NATIVE"] = "1"
                if os.path.exists("/usr/lib/x86_64-linux-gnu/libtcmalloc_minimal.so.4"):
                    env["LD_PRELOAD"] = "/usr/lib/x86_64-linux-gnu/libtcmalloc_minimal.so.4"
                    env["TCMALLOC_RELEASE_RATE"] = "10.0"
                env["MALLOC_ARENA_MAX"] = "2"

                cmd = [
                    DEFAULT_LLAMA_SERVER,
                    "-m", model_path,
                    "--alias", f"{model_id},{os.path.basename(model_path)}",
                    "--device", "ROCm0",
                    "-ngl", ngl,
                    "-c", str(ctx),
                    "--host", host,
                    "--port", port,
                    "--flash-attn", flash_attn,
                    "--metrics",
                ]
                if "35b" in key:
                    cmd += [
                        "-sm", "none", "-mg", "0",
                        "-t", "6", "--threads-batch", "6",
                        "-b", "1024", "-ub", "512",
                        "-ctk", "q4_0", "-ctv", "q4_0",
                        "-n", "-1", "-fit", "off", "-np", "1",
                        "--reasoning-budget", str(reasoning),
                    ]
                else:
                    if self.q4_kv_var.get():
                        cmd += ["-ctk", "q4_0", "-ctv", "q4_0"]
                    else:
                        cmd += ["--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]
                    cmd += [
                        "--parallel", "1",
                        "-t", "12", "--threads-batch", "12",
                        "--batch-size", "512", "--ubatch-size", "256"
                    ]

            log_f = open(self.log_file, "w")
            self.server_process = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, env=env)

            for i in range(120):
                self.status_lbl.config(text=f"Caricamento modello in memoria... ({i*2}s)", fg="#fab387")
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=1)
                    server_ready = True
                    break
                except Exception:
                    pass
                if self.server_process.poll() is not None:
                    self.status_lbl.config(text="Errore: llama-server si è arrestato. Vedi log.", fg="#f38ba8")
                    self.start_btn.config(state="normal")
                    return
                time.sleep(2)

            if not server_ready:
                self.status_lbl.config(text="Timeout attesa llama-server!", fg="#f38ba8")
                self.start_btn.config(state="normal")
                return

        self.status_lbl.config(text="Configurazione Little-Coder & Trio Loop...", fg="#89dceb")
        self.update_models_json(model_id, m["name"], endpoint, ctx, max_out, reasoning > 0)

        # Gestione Skills & Protocolli di Sviluppo
        skills_file = getattr(self, "skills_file_var", None)
        skills_path = skills_file.get().strip() if skills_file else ""
        skill_cli_args = ""
        skill_display = "AGENTS.md (Trio Loop predefinito)"
        if skills_path and os.path.isfile(skills_path):
            skill_cli_args = f'--guidelines "{skills_path}"'
            skill_display = f"{os.path.basename(skills_path)}"

        context_file = self.context_file_var.get().strip() if hasattr(self, "context_file_var") else ""
        if context_file and os.path.isfile(context_file):
            prepared_skill = prepare_project_skill(context_file, work_dir)
            if prepared_skill and os.path.isfile(prepared_skill):
                skill_cli_args = f'{skill_cli_args} --skill "{prepared_skill}"'.strip()
                skill_display = f"{os.path.basename(context_file)} (/skill:project-context caricata)"

        # Gestione Knowledge Base RAG Ibrida
        rag_display = "Nessun documento indicizzato"
        if getattr(self, "rag_documents", None):
            db_path = os.path.join(work_dir, ".pi", "rag", "project_rag.db")
            if not os.path.isfile(db_path) and HAVE_RAG_ENGINE:
                try:
                    eng = rag_engine.HybridRAGEngine(db_path)
                    def _auto_prog_srv(pct, phase, detail=""):
                        self.task_queue.put(lambda: self.status_lbl.config(
                            text=f"[Auto-RAG {int(pct)}%] {phase}", fg="#fab387"
                        ))
                        if hasattr(self, "rag_progress_bar"):
                            self.task_queue.put(lambda: self.rag_progress_bar.config(value=pct))
                            self.task_queue.put(lambda: self.rag_prog_pct_lbl.config(text=f"{int(pct)}%"))
                            self.task_queue.put(lambda: self.rag_prog_phase_lbl.config(text=phase))
                    eng.index_documents(self.rag_documents, progress_callback=_auto_prog_srv)
                    self.task_queue.put(self.update_rag_index_status)
                except Exception as e:
                    safe_log(f"[WARN] Errore auto-indicizzazione RAG: {e}")
            rag_display = f"RAG Ibrido ({len(self.rag_documents)} doc in SQLite) - Tool: rag_query"

        # Verifica ed eventuale avvio automatico del compattatore memoria Qwen 3.5 2B (:8090) su VRAM MI50
        mem_port = self.memory_port_var.get().strip() if hasattr(self, "memory_port_var") else "8090"
        if not mem_port:
            mem_port = "8090"
        mem_url = f"http://127.0.0.1:{mem_port}/v1/models"
        mem_ready = False
        try:
            req = urllib.request.Request(mem_url, headers={"User-Agent": "LittleCoderGUI"})
            with urllib.request.urlopen(req, timeout=1.5) as r:
                mem_ready = (r.status == 200)
        except Exception:
            mem_ready = False

        mem_script = "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
        if not mem_ready and os.path.isfile(mem_script):
            mem_ctx = self.get_dynamic_memory_context()
            self.status_lbl.config(text=f"Avvio Memoria GPU (:{mem_port}, ctx {mem_ctx})...", fg="#fab387")
            try:
                subprocess.Popen(
                    f"nohup env PORT={mem_port} CTX_SIZE={mem_ctx} {mem_script} {mem_port} {mem_ctx} 99 > /home/user/Documenti/memory_server.log 2>&1 &",
                    shell=True
                )
            except Exception as e:
                safe_log(f"Errore avvio Memoria GPU locale: {e}")

        # Avvio automatico Vision Sidecar CPU (:8095) se non già attivo
        vis_script = "/home/user/Scrivania/Ai/run_qwen3_vl_4b_vision_cpu.sh"
        vis_ready = False
        try:
            req = urllib.request.Request("http://127.0.0.1:8095/v1/models", headers={"User-Agent": "LittleCoderGUI"})
            with urllib.request.urlopen(req, timeout=1.5) as r:
                vis_ready = (r.status == 200)
        except Exception:
            vis_ready = False
        if not vis_ready and os.path.isfile(vis_script):
            try:
                subprocess.Popen(
                    f"nohup {vis_script} 8095 4096 > /home/user/Documenti/vision_cpu_server.log 2>&1 &",
                    shell=True
                )
            except Exception as e:
                safe_log(f"Errore avvio Vision CPU locale: {e}")

        wf_mode = getattr(self, "workflow_mode_var", None)
        mode = wf_mode.get() if wf_mode else "single"
        if mode == "single":
            plan_ref = f"llamacpp/{model_id}"
            action_ref = f"llamacpp/{model_id}"
            handover_env = "manual"
            role_desc = "Modello Unico (Nessuno swap in VRAM)"
            p_display = m['name']
            c_display = f"{m['name']} (Identico al Planner - Zero Swap)"
        else:
            plan_sel = self.workflow_planner_var.get() if hasattr(self, "workflow_planner_var") else ""
            act_sel = self.workflow_coder_var.get() if hasattr(self, "workflow_coder_var") else ""
            p_id = self.resolve_model_id(plan_sel) or model_id
            c_id = self.resolve_model_id(act_sel) or model_id
            plan_ref = f"llamacpp/{p_id}"
            action_ref = f"llamacpp/{c_id}"
            handover_env = "auto" if p_id != c_id else "manual"
            role_desc = "Ruoli Separati (Hot-Swap VRAM abilitato)"
            p_display = plan_sel or p_id
            c_display = act_sel or c_id

        self.status_lbl.config(text="Avvio terminale Little-Coder...", fg="#a6e3a1")
        terminal_script = f"""#!/usr/bin/env bash
export PATH="{NODE_BIN_DIR}:$HOME/.local/bin:$HOME/.npm-global/bin:$PATH"
export LLAMACPP_BASE_URL="{endpoint}"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_PLAN_MODEL="{plan_ref}"
export LITTLE_CODER_ACTION_MODEL="{action_ref}"
export LITTLE_CODER_MODEL_HANDOVER="{handover_env}"
export LITTLE_CODER_COMPACT_AT_PERCENT="85"
export LITTLE_CODER_NO_UPDATE_CHECK="1"
export LITTLE_CODER_MEMORY_URL="http://127.0.0.1:{mem_port}/v1/chat/completions"
export LITTLE_CODER_MEMORY_MODEL="LFM3-1.7B"
export LITTLE_CODER_VISION_URL="http://127.0.0.1:8095/v1/chat/completions"
export LITTLE_CODER_VISION_MODEL="Qwen3-VL-4B-Instruct"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,nohup,sleep,pkill,kill,cmd,cmd.exe,mvn,mvn.cmd,./mvnw,gradle,./gradlew"

clear
echo "======================================================================"
echo " 🚀 LITTLE-CODER — TRIO WORKFLOW: PLANNER -> CODER -> CRITIC"
echo "======================================================================"
echo "🧠 Modello attivo : {m['name']}"
echo "🎭 Strategia Ruoli: {role_desc}"
echo "🧠 Modello Planner: {p_display}"
echo "💻 Modello Coder  : {c_display}"
echo "🧠 Memoria Storica: Qwen 3.5 2B Compattatore (GPU MI50 :{mem_port} - 32k contesto)"
echo "🌐 Base URL LLM   : {endpoint}"
echo "📁 Cartella lavoro: {work_dir}"
echo "🛠️ Skill / Ruoli  : {skill_display}"
echo "📚 Knowledge Base : {rag_display}"
echo "📐 Contesto       : {ctx} token | Max out: {max_out} | Reasoning: {reasoning}"
echo "----------------------------------------------------------------------"
echo "Comandi metodologici del Trio pronti nella chat:"
echo "  /planner [task] - Analisi & scomposizione e criteri di accettazione"
echo "  /coder   [istr] - Implementazione fedele del piano / fix mirati"
echo "  /critic  [istr] - Esecuzione test via bash, review mirata, verdetto"
echo "  /game    [brief] - Modalità 3D Game: Babylon.js + Blender + glTF + Playwright"
echo "  /workflow       - Stato del ciclo e verdetto attuale"
echo "======================================================================"
echo

cd "{work_dir}"
python3 "{REPO_DIR}/tools/genera_repo_map.py" --target-dir "{work_dir}" 2>/dev/null || true
little-coder --model "llamacpp/{model_id}" {skill_cli_args} --approve
echo
read -r -p "Premi INVIO per chiudere questa sessione..."
"""

        temp_sh = os.path.join(LOG_DIR, "launch_terminal.sh")
        with open(temp_sh, "w") as f:
            f.write(terminal_script)
        os.chmod(temp_sh, 0o755)

        term_cmd = "gnome-terminal"
        try:
            subprocess.Popen([
                term_cmd,
                f"--working-directory={work_dir}",
                f"--title=Little-Coder [{model_id}] (Trio Loop)",
                "--",
                "bash", temp_sh
            ])
            self.task_queue.put(lambda: self.status_lbl.config(text="Stack e Little-Coder attivi nel terminale!", fg="#a6e3a1"))
        except Exception:
            try:
                subprocess.Popen(["x-terminal-emulator", "-e", f"bash {temp_sh}"])
                self.task_queue.put(lambda: self.status_lbl.config(text="Stack e Little-Coder attivi nel terminale!", fg="#a6e3a1"))
            except Exception as e:
                err_term = str(e)
                self.task_queue.put(lambda: messagebox.showerror("Errore Terminale", f"Impossibile avviare il terminale:\n{err_term}"))
                self.task_queue.put(lambda: self.status_lbl.config(text="Errore avvio terminale.", fg="#f38ba8"))


    def stop_remote_server(self):
        """Arresta il server LLM remoto inviando la richiesta al Manager e fallback SSH."""
        raw_target = self.remote_ip_var.get().strip() or "127.0.0.1"
        remote_ip = raw_target.split("://")[-1].split(":")[0].split("/")[0] or "127.0.0.1"
        mgr_port = self.remote_mgr_port_var.get().strip() or "8082"
        llm_port = self.remote_port_var.get().strip() or "8081"
        self.status_lbl.config(text=f"Arresto server LLM su {remote_ip}:{llm_port} in corso...", fg="#fab387")

        def _do_stop():
            stopped = False
            try:
                payload = json.dumps({"port": int(llm_port)}).encode("utf-8")
                req = urllib.request.Request(f"http://{remote_ip}:{mgr_port}/api/stop-model", data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode())
                    if data.get("status") == "stopped":
                        stopped = True
            except Exception:
                pass

            if not stopped:
                try:
                    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                    subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new", f"user@{remote_ip}", f"fuser -k {llm_port}/tcp"],
                                   timeout=6, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
                    stopped = True
                except Exception:
                    pass

            def _done():
                if stopped:
                    self.status_lbl.config(text=f"Server LLM ({remote_ip}:{llm_port}) arrestato. VRAM GPU liberata!", fg="#a6e3a1")
                    messagebox.showinfo("Server Arrestato", f"Il server LLM su {remote_ip}:{llm_port} e' stato arrestato con successo.\nLa memoria VRAM della GPU e' stata liberata.")
                    self.check_remote_server()
                else:
                    self.status_lbl.config(text=f"Impossibile arrestare il server su {remote_ip}:{llm_port}.", fg="#f38ba8")
                    messagebox.showerror("Errore", f"Impossibile arrestare il server remoto su {remote_ip}:{llm_port}.\nVerifica che il server sia acceso.")
            self.task_queue.put(_done)

        threading.Thread(target=_do_stop, daemon=True).start()

    def stop_server(self):
        if self.op_mode_var.get() == "client":
            self.stop_remote_server()
            return

        port = self.port_var.get().strip() or "8085"
        self.status_lbl.config(text=f"Arresto in corso...", fg="#f9e2af")
        if self.server_process and self.server_process.poll() is None:
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=3)
            except Exception:
                self.server_process.kill()
        self.server_process = None

        candidate_ports = [8085, 8081, 8080]
        try:
            p_val = int(port)
            if p_val not in candidate_ports:
                candidate_ports.insert(0, p_val)
        except Exception:
            pass
        for cp in candidate_ports:
            self.free_port(cp)
        try:
            subprocess.run(["pkill", "-9", "-f", "llama-server"], stderr=subprocess.DEVNULL)
        except Exception:
            pass

        self.status_lbl.config(text="Server arrestato con successo. VRAM GPU liberata!", fg="#fab387")
        self.start_btn.config(state="normal")

    def render_qr_on_canvas(self, canvas, payload_str):
        """Disegna la matrice QR code su un Canvas Tkinter."""
        canvas.delete("all")
        c_w = int(canvas.cget("width"))
        c_h = int(canvas.cget("height"))
        try:
            import qrcode
            qr = qrcode.QRCode(border=2)
            qr.add_data(payload_str)
            qr.make(fit=True)
            matrix = qr.get_matrix()
            rows = len(matrix)
            cols = len(matrix[0]) if rows > 0 else 0

            cell_size = max(1, min(c_w // cols, c_h // rows))
            offset_x = (c_w - (cols * cell_size)) // 2
            offset_y = (c_h - (rows * cell_size)) // 2

            canvas.create_rectangle(0, 0, c_w, c_h, fill="white", outline="")

            for r in range(rows):
                for c in range(cols):
                    if matrix[r][c]:
                        x0 = offset_x + (c * cell_size)
                        y0 = offset_y + (r * cell_size)
                        canvas.create_rectangle(x0, y0, x0 + cell_size, y0 + cell_size, fill="black", outline="")
        except Exception:
            canvas.create_rectangle(0, 0, c_w, c_h, fill="#1e1e2e", outline="")
            canvas.create_text(
                c_w // 2, c_h // 2,
                text="Installa 'pip install qrcode' per il grafico QR.\nIncolla il payload JSON sottostante nell'app Android:",
                fill="#89b4fa", justify="center", font=("Segoe UI", 9)
            )

    def show_remote_qr_dialog(self):
        """Apre una finestra di dialogo pop-up con il QR code di pairing per lo smartphone Android (in background thread)."""
        work_dir = self.workdir_var.get().strip() or REPO_DIR
        model_name = self.remote_model_var.get().strip() if self.op_mode_var.get() == "client" else self.model_var.get()
        model_id = "llamacpp/" + "".join(c if c.isalnum() else "-" for c in model_name.lower()).strip("-")
        # MOTIVAZIONE: Recupera il model_id reale configurato in models.json per evitare disallineamenti di nome con Pi
        try:
            if os.path.isfile(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as _f_cfg:
                    _d_cfg = json.load(_f_cfg)
                    if _d_cfg.get("default"):
                        model_id = _d_cfg["default"]
        except Exception:
            pass

        gw_dir = os.path.join(REPO_DIR, "controllo remoto")
        log_file = os.path.join(gw_dir, "gateway_uvicorn.log")

        def _do_pairing():
            self.task_queue.put(lambda: self.status_lbl.config(text="Verifica Gateway Remoto su porta 8787...", fg="#89dceb"))

            def _ping_gateway():
                try:
                    req = urllib.request.Request("http://127.0.0.1:8787/docs")
                    with urllib.request.urlopen(req, timeout=1.0) as resp:
                        return resp.status == 200
                except Exception:
                    return False

            if not _ping_gateway():
                self.task_queue.put(lambda: self.status_lbl.config(text="Avvio Gateway Remoto (FastAPI) in background...", fg="#fab387"))
                try:
                    # Garantisce l'uso di python.exe (e non pythonw.exe) e reindirizza su file di log per evitare crash su sys.stdout
                    py_bin = sys.executable.replace("pythonw.exe", "python.exe")
                    out_f = open(log_file, "a", encoding="utf-8")
                    # MOTIVAZIONE ARCHITETTURALE: Passare esplicitamente gw_dir in PYTHONPATH e il flag --app-dir a uvicorn
                    # garantisce che l'import del modulo 'gateway_main' riesca sempre senza errori di ModuleNotFoundError su Windows.
                    gw_env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": gw_dir}
                    subprocess.Popen(
                        [py_bin, "-m", "uvicorn", "gateway_main:app", "--app-dir", gw_dir, "--host", "0.0.0.0", "--port", "8787"],
                        cwd=gw_dir,
                        stdout=out_f,
                        stderr=out_f,
                        env=gw_env,
                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
                    )
                except Exception as e:
                    safe_log(f"[WARN] Errore avvio gateway: {e}")

            # Loop di retry per attendere che uvicorn completi l'avvio del socket
            qr_payload = None
            last_err = None
            pair_url = f"http://127.0.0.1:8787/api/pair?model={urllib.parse.quote(model_id)}&workdir={urllib.parse.quote(work_dir)}"

            for attempt in range(16):  # fino a 8 secondi di attesa
                try:
                    req = urllib.request.Request(pair_url, data=b"", headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=3.0) as resp:
                        data = json.loads(resp.read().decode())
                        qr_payload = data.get("qr_payload", "")
                        if qr_payload:
                            break
                except Exception as e:
                    last_err = e
                    time.sleep(0.5)

            if not qr_payload:
                err_msg = str(last_err)
                self.task_queue.put(lambda: self.status_lbl.config(text=f"Errore connessione Gateway: {err_msg}", fg="#f38ba8"))
                self.task_queue.put(lambda: messagebox.showerror(
                    "Errore Pairing",
                    f"Impossibile generare la sessione dal Gateway (porta 8787):\n{err_msg}\n\nVerifica il file di log: {log_file}"
                ))
                return

            def _open_popup():
                self.status_lbl.config(text="Sessione Smartphone generata con successo!", fg="#a6e3a1")
                win = tk.Toplevel(self)
                win.title("📱 Connessione Smartphone Android (QR Code)")
                win.geometry("460x590")
                win.configure(bg="#181825")
                win.transient(self)

                tk.Label(win, text="📱 Little Coder Remote (Web App Mobile)", font=("Segoe UI", 12, "bold"), fg="#89b4fa", bg="#181825").pack(pady=(12, 4))
                tk.Label(win, text="Inquadra il QR con la fotocamera del tuo smartphone per aprire l'app nel browser:", font=("Segoe UI", 9), fg="#cdd6f4", bg="#181825").pack(pady=(0, 8))

                canvas = tk.Canvas(win, width=280, height=280, bg="white", highlightthickness=0)
                canvas.pack(pady=4)

                self.render_qr_on_canvas(canvas, qr_payload)

                tf = tk.Frame(win, bg="#181825")
                tf.pack(fill="x", padx=16, pady=6)

                txt = tk.Text(tf, height=2, bg="#1e1e2e", fg="#a6e3a1", font=("Consolas", 8), wrap="char")
                txt.insert("1.0", qr_payload)
                txt.config(state="disabled")
                txt.pack(fill="x", pady=4)

                def _copy():
                    win.clipboard_clear()
                    win.clipboard_append(qr_payload)
                    messagebox.showinfo("Copiato", "Link Web copiato negli appunti! Puoi incollarlo nel browser dello smartphone.")

                # MOTIVAZIONE ARCHITETTURALE: Permette di usare la Web App sia da PC (schermo grande) sia da smartphone
                # contemporaneamente sulla stessa sessione WebSocket condivisa per monitoraggio e stop a distanza in tempo reale.
                bf = tk.Frame(tf, bg="#181825")
                bf.pack(fill="x", pady=4)

                def _open_pc_browser():
                    import webbrowser
                    webbrowser.open(qr_payload)

                ttk.Button(bf, text="💻 Apri nel Browser di questo PC", command=_open_pc_browser).pack(side="left")
                ttk.Button(bf, text="🔗 Copia Link Mobile", command=_copy).pack(side="right")

                info_lbl = tk.Label(
                    win,
                    text="💡 Puoi chiudere questa GUI in qualsiasi momento!\nIl Gateway e Little Coder continuano a girare in ascolto in background.",
                    font=("Segoe UI", 8, "italic"),
                    fg="#fab387",
                    bg="#181825",
                    justify="center"
                )
                info_lbl.pack(pady=(8, 12))

            self.task_queue.put(_open_popup)

        threading.Thread(target=_do_pairing, daemon=True).start()

    def start_sys_widget_timer(self):
        self.cached_n_ctx = None
        self.poll_sys_widget()

    def poll_sys_widget(self):
        if not getattr(self, "is_running", True):
            return

        def _fetch():
            try:
                mode = self.op_mode_var.get()
                if mode == "client":
                    raw_target = self.remote_ip_var.get().strip() or "127.0.0.1"
                    host = raw_target.split("://")[-1].split(":")[0].split("/")[0] or "127.0.0.1"
                    port = int(self.remote_port_var.get().strip() or "8080")
                else:
                    host = "127.0.0.1"
                    port = int(self.port_var.get().strip() or "8081")

                # MOTIVAZIONE: In modalità client, se la porta configurata (es. 8081) non risponde,
                # tentiamo la porta 8085 (utilizzata da Qwen 3.8 Vulkan) affinché la telemetria live
                # sia visualizzata correttamente senza richiedere configurazioni manuali dell'utente.
                candidate_ports = [port, 8085] if (mode == "client" and port != 8085) else [port]
                active_port = None
                m_txt = None

                for cp in candidate_ports:
                    try:
                        conn_m = http.client.HTTPConnection(host, cp, timeout=1.0)
                        conn_m.request("GET", "/metrics", headers={"User-Agent": "curl/8.5.0", "Accept": "*/*", "Connection": "close"})
                        resp_m = conn_m.getresponse()
                        if resp_m.status == 200:
                            m_txt = resp_m.read().decode("utf-8")
                            active_port = cp
                            conn_m.close()
                            break
                        conn_m.close()
                    except Exception:
                        pass

                if not m_txt or not active_port:
                    raise RuntimeError("Nessun endpoint llama-server raggiungibile")

                # Fetch props for n_ctx if not cached
                if not self.cached_n_ctx:
                    try:
                        conn_p = http.client.HTTPConnection(host, active_port, timeout=1.2)
                        conn_p.request("GET", "/props", headers={"User-Agent": "curl/8.5.0", "Accept": "*/*", "Connection": "close"})
                        resp_p = conn_p.getresponse()
                        if resp_p.status == 200:
                            p_data = json.loads(resp_p.read().decode("utf-8"))
                            self.cached_n_ctx = p_data.get("default_generation_settings", {}).get("n_ctx", 64000)
                        conn_p.close()
                    except Exception:
                        pass

                m_p = re.search(r"llamacpp:prompt_tokens_seconds\s+([0-9.]+)", m_txt)
                m_d = re.search(r"llamacpp:predicted_tokens_seconds\s+([0-9.]+)", m_txt)
                m_tok = re.search(r"llamacpp:n_tokens_max\s+([0-9.]+)", m_txt)
                m_proc = re.search(r"llamacpp:requests_processing\s+([0-9.]+)", m_txt)

                prefill = float(m_p.group(1)) if m_p else 0.0
                decode = float(m_d.group(1)) if m_d else 0.0
                used_tokens = int(float(m_tok.group(1))) if m_tok else 0
                is_proc = int(float(m_proc.group(1))) > 0 if m_proc else False

                n_ctx = self.cached_n_ctx or 64000
                pct = (used_tokens / n_ctx * 100) if n_ctx > 0 else 0.0

                def _update():
                    if not getattr(self, "is_running", True):
                        return
                    self.sw_prefill_lbl.config(
                        text=f"{prefill:.1f} t/s" if prefill > 0 else "-- t/s",
                        fg="#fab387" if (is_proc and decode == 0) else "#89dceb"
                    )
                    self.sw_decode_lbl.config(
                        text=f"{decode:.1f} t/s" if decode > 0 else "-- t/s",
                        fg="#a6e3a1" if (is_proc and decode > 0) else "#94e2d5"
                    )
                    self.sw_ctx_lbl.config(
                        text=f"{used_tokens:,} / {n_ctx:,} ({pct:.1f}%)",
                        fg="#f9e2af" if pct > 80 else "#cba6f7"
                    )
                    if is_proc:
                        if decode > 0:
                            self.sw_status_lbl.config(text="⚡ Generazione (Decode)...", fg="#a6e3a1")
                        else:
                            self.sw_status_lbl.config(text="⚡ Valutazione Prompt...", fg="#fab387")
                    else:
                        self.sw_status_lbl.config(text="🟢 Pronto / In Attesa", fg="#a6adc8")

                    self.sw_prog["value"] = min(pct, 100)

                self.task_queue.put(_update)
            except Exception:
                def _set_idle():
                    if not getattr(self, "is_running", True):
                        return
                    self.sw_prefill_lbl.config(text="-- t/s", fg="#6c7086")
                    self.sw_decode_lbl.config(text="-- t/s", fg="#6c7086")
                    self.sw_ctx_lbl.config(text="Server offline o in attesa", fg="#6c7086")
                    self.sw_status_lbl.config(text="⚪ Disconnesso", fg="#6c7086")
                    self.sw_prog["value"] = 0
                self.task_queue.put(_set_idle)

        threading.Thread(target=_fetch, daemon=True).start()
        if getattr(self, "is_running", True):
            self.after(1000, self.poll_sys_widget)

    def show_server_logs(self):
        if self.op_mode_var.get() == "client" or sys.platform == "win32":
            raw_target = self.remote_ip_var.get().strip() or "127.0.0.1"
            remote_ip = raw_target.split("://")[-1].split(":")[0].split("/")[0] or "127.0.0.1"
            win = RemoteLogViewer(self, remote_ip)
            win.focus()
        else:
            log_files = glob.glob(os.path.join(LOG_DIR, "llama-server-*.log"))
            if not log_files:
                messagebox.showinfo("Log Server", "Nessun file di log recente trovato.")
                return
            latest = max(log_files, key=os.path.getmtime)
            subprocess.Popen(["gnome-terminal", "--title=Log llama-server", "--", "tail", "-f", latest])

    def show_autodidatta_logs(self):
        """MOTIVAZIONE ARCHITETTURALE:
        Apre la finestra di ispezione grafica e monitoraggio per il registro operativo dell'Autodidatta
        (ruolo n. 5 del sistema Little-Coder) e lo stato live delle sonde di osservabilita (tool_failures ed excessive_turns).
        Permette allo sviluppatore di verificare sia l'avvenuto spazzolamento e la generazione delle schede few-shot,
        sia lo sbianchettamento automatico o manuale dei file sonda per avere sempre un quadro chiaro dell'apprendimento."""
        win = AutodidattaLogViewer(self)
        win.focus()

    def clear_probe_logs(self):
        """Cancella i file di log generati dalle sonde di osservabilità (tool_failures ed excessive_turns)
        sia nel workspace di progetto corrente, sia nella root di Little-Coder e nei percorsi utente.
        Permette all'utente di azzerare la cronologia diagnostica per avviare analisi completamente pulite."""
        confirm = messagebox.askyesno(
            "Sbianchetta Log Sonde",
            "Vuoi cancellare i file di log delle sonde di diagnostica?\n\n"
            "Verranno rimossi:\n"
            "• tool_failures.jsonl e tool_failures.log (errori invocazione tool)\n"
            "• excessive_turns.jsonl e excessive_turns.log (loop e rimpalli turni)\n\n"
            "I log applicativi dei microservizi e di sistema non verranno toccati.",
            icon="question"
        )
        if not confirm:
            return

        target_dirs = []
        # 1. Cartella di lavoro del progetto selezionata nella GUI
        workdir = self.workdir_var.get().strip() if hasattr(self, "workdir_var") else ""
        if workdir and os.path.exists(workdir):
            target_dirs.append(workdir)
            target_dirs.append(os.path.join(workdir, "logs"))

        # 2. Directory radice di Little-Coder
        target_dirs.append(REPO_DIR)
        target_dirs.append(os.path.join(REPO_DIR, "logs"))

        # 3. Directory di configurazione utente fallback (~/.config/little-coder/logs)
        target_dirs.append(os.path.join(HOME, ".config", "little-coder", "logs"))

        probe_file_patterns = [
            "tool_failures.jsonl",
            "tool_failures.log",
            "excessive_turns.jsonl",
            "excessive_turns.log",
        ]

        deleted_files = []
        seen_paths = set()

        for d in target_dirs:
            if not os.path.isdir(d):
                continue
            for pattern in probe_file_patterns:
                file_path = os.path.join(d, pattern)
                normalized = os.path.normpath(os.path.abspath(file_path))
                if normalized in seen_paths:
                    continue
                seen_paths.add(normalized)
                if os.path.isfile(normalized):
                    try:
                        os.remove(normalized)
                        deleted_files.append(normalized)
                    except Exception as err:
                        safe_log(f"Impossibile rimuovere {normalized}: {err}")

        count = len(deleted_files)
        if count > 0:
            msg_list = "\n".join(f"• {f}" for f in deleted_files[:6])
            if count > 6:
                msg_list += f"\n... e altri {count - 6} file"
            self.status_lbl.config(
                text=f"🧹 Log sonde sbianchettati con successo ({count} file rimossi). Analisi pulita pronta.",
                fg="#a6e3a1"
            )
            messagebox.showinfo(
                "Log Sonde Sbianchettati",
                f"Svuotati con successo {count} file di log delle sonde:\n\n{msg_list}\n\n"
                "La prossima sessione di test partirà pulita al 100% senza dati storici residui."
            )
        else:
            self.status_lbl.config(text="Log sonde già puliti (nessun file trovato).", fg="#89dceb")
            messagebox.showinfo(
                "Log Sonde Puliti",
                "I file di log delle sonde (tool_failures ed excessive_turns) sono già vuoti o non presenti.\n"
                "L'ambiente di diagnostica è già perfettamente pulito."
            )

    def clear_spark_memory(self):
        """Azzera la memoria storicizzata gestita da Spark-X2.5-4B per consentire l'inizio di un nuovo task pulito.
        Rimuove il file LITTLE_CODER_MEMORY.md nel workspace attivo e invia una richiesta HTTP POST
        a Spark-X2.5-4B (:8090) su llama-server (/slots/0?action=erase) per azzerare la KV cache dello slot."""
        confirm = messagebox.askyesno(
            "Cancella Memoria Spark (Nuovo Task)",
            "Vuoi davvero azzerare la memoria storicizzata per iniziare un nuovo task?\n\n"
            "Verranno eseguite le seguenti operazioni:\n"
            "• Eliminazione del file LITTLE_CODER_MEMORY.md nel workspace di lavoro\n"
            "• Azzeramento immediato della KV cache dello slot 0 di Spark-X2.5-4B (:8090) su VRAM GPU MI50\n\n"
            "Questa operazione garantisce che la prossima sessione non erediti contesto o decisioni passate.",
            icon="question"
        )
        if not confirm:
            return

        deleted_files = []
        target_dirs = []
        workdir = self.workdir_var.get().strip() if hasattr(self, "workdir_var") else ""
        if workdir and os.path.exists(workdir):
            target_dirs.append(workdir)
        target_dirs.append(REPO_DIR)
        target_dirs.append(os.getcwd())

        seen = set()
        for d in target_dirs:
            if not os.path.isdir(d):
                continue
            mem_file = os.path.join(d, "LITTLE_CODER_MEMORY.md")
            norm = os.path.normpath(os.path.abspath(mem_file))
            if norm not in seen and os.path.isfile(norm):
                seen.add(norm)
                try:
                    os.remove(norm)
                    deleted_files.append(norm)
                except Exception as e:
                    safe_log(f"Impossibile rimuovere {norm}: {e}")

        # Chiamata di reset slot verso il server memoria (porta configurata, default :8090)
        raw_target = self.remote_ip_var.get().strip() if hasattr(self, "remote_ip_var") else "127.0.0.1"
        remote_ip = raw_target.split("://")[-1].split(":")[0].split("/")[0] or "127.0.0.1"
        mem_port = self.memory_port_var.get().strip() if hasattr(self, "memory_port_var") else "8090"
        spark_url = f"http://{remote_ip}:{mem_port}/slots/0?action=erase"
        slot_erased = False
        try:
            req = urllib.request.Request(
                spark_url,
                data=b"{}",
                headers={"Content-Type": "application/json", "User-Agent": "LittleCoderGUI"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=3.5) as resp:
                slot_erased = resp.status == 200
        except Exception as e:
            safe_log(f"Reset slot Memoria non riuscito (server offline o irraggiungibile): {e}")

        slot_msg = f"🟢 Cache KV slot 0 azzerata su Memoria GPU (:{mem_port})" if slot_erased else f"⚪ Memoria (:{mem_port}) offline o slot già vuoto"
        file_msg = f"🟢 Rimosso {len(deleted_files)} file LITTLE_CODER_MEMORY.md" if deleted_files else "⚪ Nessun file di memoria trovato (già pulito)"

        self.status_lbl.config(
            text=f"🧠 Memoria AI azzerata per nuovo task ({slot_msg}, {file_msg})",
            fg="#a6e3a1"
        )
        messagebox.showinfo(
            "Memoria Azzerata per Nuovo Task",
            f"Memoria storicizzata azzerata con successo per il nuovo task!\n\n"
            f"• File locale: {file_msg}\n"
            f"• KV Cache Memoria GPU (:{mem_port}): {slot_msg}\n\n"
            "La prossima compattazione e sessione di lavoro partiranno da zero senza residui storici."
        )


if __name__ == "__main__":
    app = LittleCoderApp()
    if "--autostart" in sys.argv or "--start" in sys.argv:
        app.after(1500, app.start_stack_thread)
    app.mainloop()
