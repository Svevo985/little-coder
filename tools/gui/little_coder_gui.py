#!/usr/bin/env bash
# -*- coding: utf-8 -*-
""":"
exec python3 "$0" "$@"
":"""
# ==============================================================================
# little_coder_gui.py
# Centro di Controllo Grafico per Little-Coder & LLM Server (ROCm HIP + Tailscale)
# Supporta sia la modalità SERVER (Host GPU) sia la modalità CLIENT (Remoto via Tailscale)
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

DEFAULT_LLAMA_SERVER = os.path.join(HOME, "Documenti/llama.cpp-hip/build/bin/llama-server")
LOG_DIR = os.path.join(HOME, "llm-logs")
MODELS_DIR = os.path.join(HOME, ".lmstudio/models")
CONFIG_PATH = os.path.join(HOME, ".config/little-coder/models.json")
LAST_CONFIG_PATH = os.path.join(HOME, ".config/little-coder/last_gui_config.json")
NODE_BIN_DIR = os.path.join(HOME, ".nvm/versions/node/v24.17.0/bin")

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)

# Try importing manager daemon
try:
    sys.path.insert(0, os.path.join(HOME, "llm-servers"))
    sys.path.insert(0, os.path.join(HOME, "local-ai/src/little-coder/tools/server"))
    sys.path.insert(0, os.path.join(REPO_DIR, "tools/server"))
    import llm_server_manager
    HAVE_MANAGER = True
except Exception:
    HAVE_MANAGER = False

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

def get_tailscale_ip():
    try:
        # Su Windows, impostiamo CREATE_NO_WINDOW per evitare che l'invocazione da riga di comando
        # generi una finestra terminale nera lampeggiante prima dell'avvio della GUI
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.check_output(["tailscale", "ip", "-4"], stderr=subprocess.DEVNULL, timeout=2, creationflags=flags).decode().strip()
        if out:
            return out
    except Exception:
        pass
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
        os.path.join(HOME, "models")
    ]
    seen = set()
    found = []
    for d in search_dirs:
        if not os.path.exists(d):
            continue
        for root, _, files in os.walk(d):
            for f in files:
                if f.endswith(".gguf") and not any(x in f.lower() for x in ["vocab", "draft", "drafter", "embed"]):
                    full = os.path.join(root, f)
                    if full not in seen:
                        seen.add(full)
                        size_gb = round(os.path.getsize(full) / (1024**3), 1)
                        found.append({
                            "name": f,
                            "path": full,
                            "size": f"{size_gb} GB",
                            "display": f"{f} ({size_gb} GB)"
                        })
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


class RemoteLogViewer(tk.Toplevel):
    """
    Finestra grafica per visualizzare in streaming continuo i log di llama-server sul server remoto.
    Supporta la selezione della sorgente (Ornith 9B primario o Qwen 3B memoria) ed estrae in tempo reale
    la telemetria di velocita: token/s di prefill (prompt evaluation) e decode (generazione).
    """
    def __init__(self, parent, server_ip):
        super().__init__(parent)
        self.parent = parent
        self.server_ip = server_ip
        self.title(f"Log LLM Server Remoto — {server_ip}")
        self.geometry("980x680")
        self.minsize(750, 480)
        self.configure(bg="#1e1e2e")

        self.auto_refresh = tk.BooleanVar(value=True)
        self.log_target_var = tk.StringVar(value="Ornith 1.5 9B (:8081 - Primario)")
        self.is_running = True
        self.msg_queue = queue.Queue()

        # Header principale con controlli
        hdr = tk.Frame(self, bg="#181825", padx=12, pady=8)
        hdr.pack(fill="x")
        tk.Label(hdr, text=f"📋 Log Streaming llama-server ({server_ip})", font=("Segoe UI", 11, "bold"), fg="#89dceb", bg="#181825").pack(side="left")

        btn_box = tk.Frame(hdr, bg="#181825")
        btn_box.pack(side="right")

        # Selettore del file di log per distinguere Qwen 3.8 su 8085, Ornith 9B su 8081 e Qwen 3B su 8090
        tk.Label(btn_box, text="Sorgente:", font=("Segoe UI", 9), fg="#cdd6f4", bg="#181825").pack(side="left", padx=(0, 4))
        self.log_combo = ttk.Combobox(
            btn_box,
            textvariable=self.log_target_var,
            values=["Qwen 3.8 27B (:8085 - Vulkan)", "Ornith 1.5 9B (:8081 - Primario)", "LFM3 1.7B (:8090 - Memoria GPU)", "Più recente (Auto)"],
            state="readonly",
            width=28
        )
        self.log_combo.pack(side="left", padx=4)
        self.log_combo.bind("<<ComboboxSelected>>", lambda e: self.fetch_logs_thread())

        tk.Checkbutton(btn_box, text="Auto-refresh (2s)", variable=self.auto_refresh,
                       bg="#181825", fg="#a6e3a1", selectcolor="#313244", font=("Segoe UI", 9, "bold")).pack(side="left", padx=8)

        ttk.Button(btn_box, text="🔄 Aggiorna", command=self.fetch_logs_thread).pack(side="left", padx=4)
        ttk.Button(btn_box, text="Pulisci", command=lambda: self.txt.delete("1.0", tk.END)).pack(side="left", padx=4)

        # Barra di telemetria live per metriche di velocita (Prefill, Decode, Contesto)
        telemetry_frame = tk.Frame(self, bg="#11111b", padx=12, pady=6, highlightthickness=1, highlightbackground="#313244")
        telemetry_frame.pack(fill="x")

        self.lbl_decode = tk.Label(telemetry_frame, text="⚡ Decode: In attesa...", font=("Consolas", 10, "bold"), fg="#a6e3a1", bg="#11111b")
        self.lbl_decode.pack(side="left", padx=(0, 16))

        self.lbl_prefill = tk.Label(telemetry_frame, text="🚀 Prefill: In attesa...", font=("Consolas", 10, "bold"), fg="#89b4fa", bg="#11111b")
        self.lbl_prefill.pack(side="left", padx=(0, 16))

        self.lbl_ctx = tk.Label(telemetry_frame, text="🧠 Contesto: --", font=("Consolas", 10), fg="#f9e2af", bg="#11111b")
        self.lbl_ctx.pack(side="left", padx=(0, 16))

        txt_frame = tk.Frame(self, bg="#1e1e2e", padx=10, pady=8)
        txt_frame.pack(fill="both", expand=True)

        self.scroll = ttk.Scrollbar(txt_frame)
        self.scroll.pack(side="right", fill="y")

        self.txt = tk.Text(txt_frame, bg="#11111b", fg="#cdd6f4", insertbackground="#ffffff",
                           font=("Consolas", 10), wrap="none", yscrollcommand=self.scroll.set)
        self.txt.pack(side="left", fill="both", expand=True)
        self.scroll.config(command=self.txt.yview)

        self.status_bar = tk.Label(self, text="Connessione in corso...", font=("Segoe UI", 9), fg="#fab387", bg="#181825", padx=8, pady=4)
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

    def update_telemetry_ui(self, content: str):
        """Estrae le velocita di prefill e decode in tempo reale dai log di llama-server."""
        import re
        if not content:
            return

        # 1. Decode speed (eval time o tg token/s)
        eval_matches = re.findall(r'eval time\s*=\s*([\d\.]+)\s*ms\s*\/\s*(\d+)\s*tokens\s*\(\s*([\d\.]+)\s*ms per token,\s*([\d\.]+)\s*tokens per second\)', content)
        tg_matches = re.findall(r'tg\s*=\s*([\d\.]+)\s*t\/s', content)
        if eval_matches:
            last_eval = eval_matches[-1]
            ms_tot, tokens, ms_tok, t_sec = last_eval
            self.lbl_decode.config(text=f"⚡ Decode: {t_sec} t/s ({ms_tok} ms/tok, {tokens} tok)")
        elif tg_matches:
            self.lbl_decode.config(text=f"⚡ Decode: {tg_matches[-1]} t/s (live)")

        # 2. Prefill speed (prompt eval time)
        prompt_matches = re.findall(r'prompt eval time\s*=\s*([\d\.]+)\s*ms\s*\/\s*(\d+)\s*tokens\s*\(\s*([\d\.]+)\s*ms per token,\s*([\d\.]+)\s*tokens per second\)', content)
        prompt_proc = re.findall(r'prompt processing, n_tokens\s*=\s*(\d+).*?(\d+\.\d+)\s*tokens per second', content)
        if prompt_matches:
            last_prompt = prompt_matches[-1]
            ms_tot, tokens, ms_tok, t_sec = last_prompt
            self.lbl_prefill.config(text=f"🚀 Prefill: {t_sec} t/s ({ms_tok} ms/tok, {tokens} tok)")
        elif prompt_proc:
            last_proc = prompt_proc[-1]
            self.lbl_prefill.config(text=f"🚀 Prefill: {last_proc[1]} t/s ({last_proc[0]} tok)")

        # 3. Contesto attivo
        ctx_tokens = re.findall(r'n_tokens\s*=\s*(\d+)', content)
        if ctx_tokens:
            val = int(ctx_tokens[-1])
            self.lbl_ctx.config(text=f"🧠 Contesto: {val:,} token")

    def poll_queue(self):
        try:
            while True:
                content, err, filename = self.msg_queue.get_nowait()
                if content:
                    self.txt.delete("1.0", tk.END)
                    self.txt.insert(tk.END, content)
                    self.txt.see(tk.END)
                    self.update_telemetry_ui(content)
                    self.status_bar.config(text=f"Log [{filename}] sincronizzato alle {time.strftime('%H:%M:%S')}", fg="#a6e3a1")
                else:
                    self.status_bar.config(text=f"Impossibile leggere log: {err}", fg="#f38ba8")
        except queue.Empty:
            pass
        if self.is_running:
            self.after(100, self.poll_queue)

    def schedule_auto_refresh(self):
        if not self.is_running:
            return
        if self.auto_refresh.get():
            self.fetch_logs_thread()
        self.after(2000, self.schedule_auto_refresh)

    def fetch_logs_thread(self):
        t = threading.Thread(target=self._fetch_logs, daemon=True)
        t.start()

    def _fetch_logs(self):
        content = ""
        err = ""
        target_name = self.log_target_var.get()
        target_filename = "llama-server-ornith-1-5-9b.log"

        if "Qwen 3.8" in target_name or "8085" in target_name:
            target_filename = "llama-server-qwen38-vulkan.log"
        elif "LFM" in target_name or "8090" in target_name or "Memoria" in target_name:
            target_filename = "memory_server.log"
        elif "Auto" in target_name:
            target_filename = None

        # Tentativo 1: Recupero HTTP da server porta 8000
        try:
            if not target_filename:
                # Modalita automatica: cerca l'ultimo file modificato
                url_list = f"http://{self.server_ip}:8000/llm-logs/"
                with urllib.request.urlopen(url_list, timeout=2.5) as resp:
                    html = resp.read().decode("utf-8", errors="ignore")
                    import re
                    logs = re.findall(r'href="([^"]*llama-server[^"]*\.log)"', html)
                    if logs:
                        # Priorita a Ornith se presente nella lista
                        ornith_logs = [l for l in logs if "ornith" in l.lower()]
                        target_filename = ornith_logs[-1] if ornith_logs else logs[-1]
                    else:
                        target_filename = "llama-server-ornith-1-5-9b.log"

            url_file = f"http://{self.server_ip}:8000/llm-logs/{target_filename}"
            with urllib.request.urlopen(url_file, timeout=3) as fresp:
                raw = fresp.read()
                chunk = raw[-160000:] if len(raw) > 160000 else raw
                content = chunk.decode("utf-8", errors="ignore")
        except Exception as e:
            err = str(e)

        # Tentativo 2: Fallback SSH se HTTP non risponde o fallisce
        if not content:
            try:
                if target_filename:
                    remote_path = f"/home/user/llm-logs/{target_filename}"
                    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", f"user@{self.server_ip}",
                           f"tail -n 150 {remote_path}"]
                else:
                    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", f"user@{self.server_ip}",
                           "tail -n 150 $(ls -t /home/user/llm-logs/llama-server-*.log | head -1)"]

                flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=4, creationflags=flags)
                if res.returncode == 0 and res.stdout.strip():
                    content = res.stdout
            except Exception as e:
                err = f"{err} | SSH: {e}"

        self.msg_queue.put((content, err, target_filename or "log-server"))


class LittleCoderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Little-Coder Control Center — Trio Workflow & Tailscale LLM")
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
        self.tailscale_ip = get_tailscale_ip()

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

    def poll_task_queue(self):
        """Esegue sul main thread di Tkinter le operazioni inserite in coda dai thread in background."""
        try:
            while True:
                fn = self.task_queue.get_nowait()
                fn()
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
        self.style.configure("TCheckbutton", background="#1e1e2e", foreground="#ffffff")
        self.style.map("TCheckbutton", foreground=[("active", "#ffffff"), ("selected", "#ffffff")])
        self.style.configure("TEntry", fieldbackground="#313244", foreground="#ffffff", insertcolor="#ffffff")
        self.style.configure("TCombobox", fieldbackground="#313244", foreground="#ffffff", selectbackground="#45475a")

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
        self.start_btn.pack(side="left", padx=(0, 8))

        self.save_btn = ttk.Button(self.btn_box, text="💾 Salva Parametri", command=self.manual_save_config)
        self.save_btn.pack(side="left", padx=4)

        self.stop_btn = ttk.Button(self.btn_box, text="🛑 Arresta LLM Remoto", style="Danger.TButton", command=self.stop_server)
        self.stop_btn.pack(side="left", padx=4)

        self.logs_btn = ttk.Button(self.btn_box, text="📋 Log LLM Remoto", command=self.show_server_logs)
        self.logs_btn.pack(side="right")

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
        # 0. SELETTORE MODALITÀ: SERVER (HOST GPU) vs CLIENT (REMOTO VIA TAILSCALE)
        # ======================================================================
        mode_box = tk.Frame(self.scrollable_content, bg="#181825", padx=12, pady=8, relief="groove", bd=1)
        mode_box.pack(fill="x", pady=(0, 10))

        tk.Label(mode_box, text="Modalità Operativa:", font=("Segoe UI", 10, "bold"), fg="#f9e2af", bg="#181825").pack(side="left", padx=(0, 12))

        # Su Windows predefinito client, su Linux server
        default_mode = "client" if sys.platform == "win32" else "server"
        self.op_mode_var = tk.StringVar(value=default_mode)

        rb_cli = tk.Radiobutton(mode_box, text="💻 Client Remoto (Trio su questo PC ➔ Inferenza su Server GPU ROCm)",
                                variable=self.op_mode_var, value="client",
                                command=self.toggle_mode_ui, bg="#181825", fg="#ffffff", selectcolor="#313244",
                                activebackground="#181825", activeforeground="#ffffff", font=("Segoe UI", 9, "bold"))
        rb_cli.pack(side="left", padx=8)

        rb_srv = tk.Radiobutton(mode_box, text="🖥️ Server / Host GPU Locale (Esegue llama-server ROCm su questo PC)",
                                variable=self.op_mode_var, value="server",
                                command=self.toggle_mode_ui, bg="#181825", fg="#ffffff", selectcolor="#313244",
                                activebackground="#181825", activeforeground="#ffffff", font=("Segoe UI", 9, "bold"))
        rb_srv.pack(side="left", padx=8)

        # ======================================================================
        # 1. SELEZIONE MODELLO (Client Remoto vs Server Locale)
        # ======================================================================
        self.model_container = tk.Frame(self.scrollable_content, bg="#1e1e2e")
        self.model_container.pack(fill="x", pady=(0, 4))

        # --- Sezione Client: Selezione Modello sul Server Remoto ---
        self.client_model_group = ttk.LabelFrame(self.model_container,
                                                 text=" 1. Selezione Modello sul Server Remoto (Tailscale: 127.0.0.1) ",
                                                 padding=12)

        cli_conn_row = tk.Frame(self.client_model_group, bg="#1e1e2e")
        cli_conn_row.pack(fill="x", pady=(0, 6))

        tk.Label(cli_conn_row, text="IP Server Tailscale:", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.remote_ip_var = tk.StringVar(value="127.0.0.1")
        self.remote_ip_entry = ttk.Entry(cli_conn_row, textvariable=self.remote_ip_var, width=16)
        self.remote_ip_entry.pack(side="left", padx=6)

        tk.Label(cli_conn_row, text="Porta API:", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(4, 0))
        self.remote_mgr_port_var = tk.StringVar(value="8082")
        self.remote_mgr_port_entry = ttk.Entry(cli_conn_row, textvariable=self.remote_mgr_port_var, width=6)
        self.remote_mgr_port_entry.pack(side="left", padx=4)

        tk.Label(cli_conn_row, text="Porta LLM:", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(4, 0))
        self.remote_port_var = tk.StringVar(value="8081")
        self.remote_port_entry = ttk.Entry(cli_conn_row, textvariable=self.remote_port_var, width=6)
        self.remote_port_entry.pack(side="left", padx=4)

        btn_test = ttk.Button(cli_conn_row, text="🔄 Aggiorna Modelli Server", command=self.check_remote_server)
        btn_test.pack(side="right")

        self.client_status_lbl = tk.Label(self.client_model_group,
                                          text="Stato: In attesa di connessione al server GPU...",
                                          font=("Segoe UI", 9, "bold"), fg="#89dceb", bg="#1e1e2e")
        self.client_status_lbl.pack(anchor="w", pady=(4, 6))

        cli_mod_row = tk.Frame(self.client_model_group, bg="#1e1e2e")
        cli_mod_row.pack(fill="x", pady=(2, 6))

        tk.Label(cli_mod_row, text="Modello da Eseguire sul Server:", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.remote_model_var = tk.StringVar(value="")
        self.remote_model_combo = ttk.Combobox(cli_mod_row, textvariable=self.remote_model_var, width=48, state="readonly")
        self.remote_model_combo.pack(side="left", padx=8, fill="x", expand=True)
        self.remote_model_combo.bind("<<ComboboxSelected>>", self.on_remote_model_selected)

        cli_opts = tk.Frame(self.client_model_group, bg="#1e1e2e")
        cli_opts.pack(fill="x", pady=(2, 0))

        self.auto_switch_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            cli_opts, text="Carica/Sostituisci a caldo il modello sulla GPU del server prima dell'avvio",
            variable=self.auto_switch_var, bg="#1e1e2e", fg="#ffffff", selectcolor="#313244",
            activebackground="#1e1e2e", activeforeground="#ffffff", font=("Segoe UI", 9, "bold")
        ).pack(side="left")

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
        # 2. PARAMETRI DI SETUP LLAMA.CPP & PRESET RAPIDI
        # MOTIVAZIONE: Questo pannello è SEMPRE visibile e modificabile sia in Client
        # sia in Server mode. Consente la regolazione fine di context, GPU layers,
        # max tokens e reasoning budget.
        # ======================================================================
        self.param_group = ttk.LabelFrame(self.scrollable_content, text=" 2. Parametri di Setup llama.cpp (ROCm HIP) & Preset Rapidi ", padding=10)
        self.param_group.pack(fill="x", pady=4)

        preset_row = tk.Frame(self.param_group, bg="#1e1e2e")
        preset_row.pack(fill="x", pady=(0, 8))
        tk.Label(preset_row, text="Preset rapidi:", font=("Segoe UI", 9, "bold"), fg="#bac2de", bg="#1e1e2e").pack(side="left", padx=(0, 6))

        btn_pq = ttk.Button(preset_row, text="Qwen 3.8 27B (Vulkan :8085)", command=lambda: self.load_preset("qwen38_27b"))
        btn_pq.pack(side="left", padx=3)
        btn_p1 = ttk.Button(preset_row, text="Ornith 35B (70k)", command=lambda: self.load_preset("35b_70k"))
        btn_p1.pack(side="left", padx=3)
        btn_p2 = ttk.Button(preset_row, text="Ornith 35B (32k)", command=lambda: self.load_preset("35b_32k"))
        btn_p2.pack(side="left", padx=3)
        btn_p3 = ttk.Button(preset_row, text="Ornith 9B (GPU)", command=lambda: self.load_preset("9b_gpu"))
        btn_p3.pack(side="left", padx=3)
        btn_p4 = ttk.Button(preset_row, text="Gemma 12B/4B", command=lambda: self.load_preset("gemma"))
        btn_p4.pack(side="left", padx=3)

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
        self.ctx_combo = ttk.Combobox(p_grid, textvariable=self.ctx_var, values=["8192", "16384", "32768", "65536", "70000"], width=12)
        self.ctx_combo.grid(row=0, column=3, sticky="w", padx=6, pady=4)

        tk.Label(p_grid, text="Contesto Uscita (max_tokens):", fg="#ffffff", bg="#1e1e2e", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=4)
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
        self.net_group = ttk.LabelFrame(self.scrollable_content, text=" 🌐 Rete & Esposizione Tailscale (Server Host) ", padding=10)

        self.tailscale_var = tk.BooleanVar(value=True)
        ts_check = tk.Checkbutton(
            self.net_group, text="Esposto su rete Tailscale (--host 0.0.0.0)", variable=self.tailscale_var,
            command=self.update_net_labels, bg="#1e1e2e", fg="#ffffff", selectcolor="#313244",
            activebackground="#1e1e2e", activeforeground="#ffffff", font=("Segoe UI", 9, "bold")
        )
        ts_check.pack(anchor="w")

        self.ip_lbl = tk.Label(self.net_group, text=f"🌐 IP Tailscale: {self.tailscale_ip}", font=("Segoe UI", 9, "bold"), fg="#a6e3a1", bg="#1e1e2e")
        self.ip_lbl.pack(anchor="w", pady=(2, 0))

        self.url_lbl = tk.Label(self.net_group, text=f"🔗 Base URL OpenAI: http://{self.tailscale_ip}:{self.port_var.get()}/v1", font=("Segoe UI", 9), fg="#89dceb", bg="#1e1e2e")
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
        # 4. CONTESTO & SKILL PROGETTO (.MD) — LINEE GUIDA & STANDARD
        # ======================================================================
        self.context_group = ttk.LabelFrame(self.scrollable_content, text=" 4. Contesto & Skill Progetto (.md) — Linee Guida & Standard ", padding=10)
        self.context_group.pack(fill="x", pady=6)

        ctx_row = tk.Frame(self.context_group, bg="#1e1e2e")
        ctx_row.pack(fill="x")

        self.context_file_var = tk.StringVar(value="")
        self.context_entry = ttk.Entry(ctx_row, textvariable=self.context_file_var)
        self.context_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        btn_browse_ctx = ttk.Button(ctx_row, text="📂 Carica Contesto (.md)", command=self.browse_context_file)
        btn_browse_ctx.pack(side="right", padx=(4, 0))

        btn_clear_ctx = ttk.Button(ctx_row, text="❌ Rimuovi", command=self.clear_context_file)
        btn_clear_ctx.pack(side="right")

        self.context_info_lbl = tk.Label(
            self.context_group,
            text="Nessun file di contesto caricato (opzionale). Carica un file .md per istruire il modello sul contesto del progetto e gli standard.",
            font=("Segoe UI", 9), fg="#a6adc8", bg="#1e1e2e", anchor="w"
        )
        self.context_info_lbl.pack(fill="x", pady=(4, 0))

        # Applica configurazione iniziale della modalità
        self.toggle_mode_ui()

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
            self.status_lbl.config(text="Modalità Client: inferenza delegata al server GPU via Tailscale.", fg="#89dceb")
        else:
            self.client_model_group.pack_forget()
            self.server_model_group.pack(fill="x")
            self.net_group.pack(fill="x", after=self.param_group)

            self.start_btn.config(text="🚀 Avvia Stack & Little-Coder (Locale)")
            self.stop_btn.config(text="🛑 Arresta Server Locale")
            self.logs_btn.config(text="📋 Log Server Locale")
            self.status_lbl.config(text="Modalità Server: esecuzione locale llama-server su ROCm GPU.", fg="#fab387")

    def check_remote_server(self):
        remote_ip = self.remote_ip_var.get().strip() or "127.0.0.1"
        mgr_port = self.remote_mgr_port_var.get().strip() or "8082"
        llm_port = self.remote_port_var.get().strip() or "8081"
        mgr_url = f"http://{remote_ip}:{mgr_port}/api"

        self.client_status_lbl.config(text=f"Interrogazione server {remote_ip}:{mgr_port}...", fg="#89dceb")

        def _do_check():
            t0 = time.time()
            models_found = []
            active_info = {}
            error_msg = ""
            connected_only_llm = False

            try:
                req = urllib.request.Request(f"{mgr_url}/models", headers={"User-Agent": "LittleCoderClient"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    latency = round((time.time() - t0) * 1000, 1)
                    data = json.loads(resp.read().decode())
                    models_found = [m.get("display") or m.get("name") for m in data.get("models", [])]
                    active_info = data.get("active_model", {})
            except Exception as e:
                error_msg = str(e)
                # Fallback di controllo diretto su llama-server se il manager 8082 è momentaneamente non raggiungibile
                try:
                    direct_url = f"http://{remote_ip}:{llm_port}/v1/models"
                    req2 = urllib.request.Request(direct_url, headers={"User-Agent": "LittleCoderClient"})
                    with urllib.request.urlopen(req2, timeout=2) as resp2:
                        data2 = json.loads(resp2.read().decode())
                        m_list = [m.get("id") or m.get("name") for m in data2.get("data", [])]
                        if m_list:
                            models_found = m_list
                            connected_only_llm = True
                            error_msg = ""
                except Exception:
                    pass

            def _update_ui():
                try:
                    if models_found:
                        self.remote_model_combo["values"] = models_found
                        if active_info and active_info.get("running"):
                            act_name = active_info.get("model_name") or active_info.get("model_id")
                            if active_info.get("port"):
                                self.remote_port_var.set(str(active_info.get("port")))
                            for m in models_found:
                                if act_name in m:
                                    self.remote_model_var.set(m)
                                    break
                            else:
                                self.remote_model_var.set(models_found[0])
                            self.on_remote_model_selected()
                        else:
                            if not self.remote_model_var.get() or self.remote_model_var.get() not in models_found:
                                self.remote_model_var.set(models_found[0])
                            self.on_remote_model_selected()

                        if connected_only_llm:
                            self.client_status_lbl.config(
                                text=f"[OK] Connesso solo a llama-server (modello attivo: {models_found[0]}). Manager 8082 non attivo.",
                                fg="#f9e2af"
                            )
                        else:
                            act_text = f"Attivo in VRAM: {active_info.get('model_id')}" if active_info.get("running") else "Nessun modello attualmente in VRAM"
                            self.client_status_lbl.config(
                                text=f"[OK] Connesso ({latency}ms)! Trovati {len(models_found)} modelli sul server. ({act_text})",
                                fg="#a6e3a1"
                            )
                            self.status_lbl.config(text=f"Server GPU pronto ({len(models_found)} modelli disponibili).", fg="#a6e3a1")
                    else:
                        if error_msg:
                            self.client_status_lbl.config(text=f"[ERR] Errore connessione a {remote_ip}:{mgr_port}: {error_msg}", fg="#f38ba8")
                            self.status_lbl.config(text="Impossibile raggiungere il server GPU.", fg="#f38ba8")
                        else:
                            self.client_status_lbl.config(text=f"[OK] Connesso ({latency}ms), ma nessun modello GGUF trovato sul server.", fg="#fab387")
                except Exception:
                    pass

            self.task_queue.put(_update_ui)

        threading.Thread(target=_do_check, daemon=True).start()

    def update_net_labels(self):
        port = self.port_var.get().strip() or "8080"
        if self.tailscale_var.get():
            self.ip_lbl.config(text=f"🌐 IP Tailscale: {self.tailscale_ip}")
            self.url_lbl.config(text=f"🔗 Base URL: http://{self.tailscale_ip}:{port}/v1  (accessibile da remoto)")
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
                "tailscale": self.tailscale_var.get(),
            }
            if model_key:
                history[model_key] = current_params

            cfg = {
                "op_mode": self.op_mode_var.get(),
                "remote_ip": self.remote_ip_var.get(),
                "remote_mgr_port": self.remote_mgr_port_var.get(),
                "remote_port": self.remote_port_var.get(),
                "remote_model": self.remote_model_var.get(),
                "auto_switch": self.auto_switch_var.get(),
                "model_display": self.model_var.get(),
                "model_path": m["path"] if m else "",
                "model_name": m["name"] if m else "",
                "workdir": self.workdir_var.get(),
                "context_file": self.context_file_var.get(),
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
        if self.save_last_config():
            self.status_lbl.config(text="Parametri salvati con successo per i prossimi riavvii!", fg="#a6e3a1")
            messagebox.showinfo("Configurazione Salvata", "Tutti i parametri e la modalità selezionata sono stati memorizzati.")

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
                self.remote_model_var.set(cfg["remote_model"])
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

            if "ngl" in cfg: self.ngl_var.set(str(cfg["ngl"]))
            if "ctx" in cfg: self.ctx_var.set(str(cfg["ctx"]))
            if "out" in cfg: self.out_var.set(str(cfg["out"]))
            if "reasoning" in cfg: self.reasoning_var.set(str(cfg["reasoning"]))
            if "cpu_moe" in cfg: self.cpu_moe_var.set(str(cfg["cpu_moe"]))
            if "port" in cfg: self.port_var.set(str(cfg["port"]))
            if "flash_attn" in cfg: self.flash_var.set(bool(cfg["flash_attn"]))
            if "q4_kv" in cfg: self.q4_kv_var.set(bool(cfg["q4_kv"]))
            if "tailscale" in cfg: self.tailscale_var.set(bool(cfg["tailscale"]))
            if "workdir" in cfg and os.path.exists(cfg["workdir"]):
                self.workdir_var.set(cfg["workdir"])
            if "context_file" in cfg and cfg["context_file"] and os.path.isfile(cfg["context_file"]):
                self.context_file_var.set(cfg["context_file"])
                self.update_context_info_label()

            self.update_net_labels()
            self.toggle_mode_ui()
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
            if "tailscale" in saved: self.tailscale_var.set(bool(saved["tailscale"]))
            self.update_net_labels()
            self.status_lbl.config(text=f"Parametri memorizzati per '{m['name']}' ripristinati.", fg="#a6e3a1")
        else:
            self.apply_model_defaults(select_model=False)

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

    def browse_work_dir(self):
        d = filedialog.askdirectory(title="Seleziona Cartella di Lavoro Progetto", initialdir=self.workdir_var.get())
        if d:
            self.workdir_var.set(d)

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
                text="Nessun file di contesto caricato (opzionale). Carica un file .md per istruire il modello sul contesto del progetto e gli standard.",
                fg="#a6adc8"
            )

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
        if "qwen3.8" in name or "qwen 3.8" in name or "qwen-3.8" in name:
            self.load_preset("qwen38_27b", select_model=select_model)
        elif "35b" in name:
            self.load_preset("35b_32k", select_model=select_model)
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

    def on_remote_model_selected(self, event=None):
        # MOTIVAZIONE: Riconoscimento automatico del modello selezionato sul server remoto.
        # Se viene selezionato Qwen 3.8 27B, imposta automaticamente porta LLM 8085, contesto a 64k e reasoning.
        selected = self.remote_model_var.get()
        sel_low = selected.lower()
        if any(k in sel_low for k in ["qwen3.8", "qwen 3.8", "qwen-3.8"]):
            self.remote_port_var.set("8085")
            self.port_var.set("8085")
            self.ctx_var.set("64000")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.ngl_var.set("90")
            self.q4_kv_var.set(False)
            self.status_lbl.config(text="Selezionato Qwen 3.8 27B Vulkan (Porta LLM: 8085, Ctx: 64k).", fg="#a6e3a1")
        elif "35b" in sel_low:
            self.remote_port_var.set("8081")
            self.port_var.set("8081")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.ngl_var.set("35")
            self.cpu_moe_var.set("29")
            self.q4_kv_var.set(True)
        elif "9b" in sel_low:
            self.remote_port_var.set("8081")
            self.port_var.set("8081")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("2048")
            self.ngl_var.set("33")
            self.cpu_moe_var.set("0")
            self.q4_kv_var.set(True)
        elif "gemma" in sel_low:
            self.remote_port_var.set("8081")
            self.port_var.set("8081")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("2048")
            self.ngl_var.set("999")
            self.cpu_moe_var.set("0")
            self.q4_kv_var.set(False)
        self.update_net_labels()

    def load_preset(self, preset_type, select_model=True):
        if preset_type == "qwen38_27b":
            self.ngl_var.set("90")
            self.ctx_var.set("64000")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("0")
            self.port_var.set("8085")
            self.remote_port_var.set("8085")
            self.q4_kv_var.set(False)
            if select_model: self.select_model_by_keyword("Qwen3.8-27B-UD-IQ2_XXS")
        elif preset_type == "35b_70k":
            self.ngl_var.set("35")
            self.ctx_var.set("70000")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("29")
            self.port_var.set("8080")
            self.q4_kv_var.set(True)
            if select_model: self.select_model_by_keyword("35b")
        elif preset_type == "35b_32k":
            self.ngl_var.set("35")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("1500")
            self.cpu_moe_var.set("29")
            self.port_var.set("8081")
            self.q4_kv_var.set(True)
            if select_model: self.select_model_by_keyword("35b")
        elif preset_type == "9b_gpu":
            self.ngl_var.set("999")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("2048")
            self.cpu_moe_var.set("0")
            self.port_var.set("8081")
            self.q4_kv_var.set(False)
            if select_model: self.select_model_by_keyword("9b")
        elif preset_type in ["gemma", "12b", "26b"]:
            self.ngl_var.set("999")
            self.ctx_var.set("32768")
            self.out_var.set("8192")
            self.reasoning_var.set("2048")
            self.cpu_moe_var.set("0")
            self.port_var.set("8081")
            self.q4_kv_var.set(False)
            if select_model:
                self.select_model_by_keyword("gemma4-coding")
                if not any("gemma4-coding" in m["name"].lower() for m in self.models_list if m["display"] == self.model_var.get()):
                    self.select_model_by_keyword("gemma")
        elif preset_type == "3b":
            self.ngl_var.set("999")
            self.ctx_var.set("8192")
            self.out_var.set("4096")
            self.reasoning_var.set("0")
            self.cpu_moe_var.set("0")
            self.port_var.set("8090")
            self.q4_kv_var.set(False)
            if select_model: self.select_model_by_keyword("3b")
        self.update_net_labels()

    def select_model_by_keyword(self, kw):
        if self.op_mode_var.get() == "client":
            values = list(self.remote_model_combo["values"])
            for val in values:
                if kw.lower() in val.lower():
                    self.remote_model_var.set(val)
                    break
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
            time.sleep(1.5)
        except Exception:
            pass

    def update_models_json(self, model_id, model_name, endpoint, ctx, max_out, has_reasoning):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}

        providers = cfg.setdefault("providers", {})
        provider = providers.setdefault("llamacpp", {})
        provider.update({
            "api": "openai-completions",
            "baseUrl": endpoint,
            "apiKey": "local"
        })
        models = provider.setdefault("models", [])
        entry = {
            "id": model_id,
            "name": model_name,
            "reasoning": has_reasoning,
            "input": ["text"],
            "contextWindow": ctx,
            "maxTokens": max_out,
            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}
        }
        for i, existing in enumerate(models):
            if existing.get("id") == model_id:
                models[i] = entry
                break
        else:
            models.append(entry)

        cfg["default"] = f"llamacpp/{model_id}"
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
            f.write("\n")

    def start_stack_thread(self):
        self.save_last_config()
        self.start_btn.config(state="disabled")

        if self.op_mode_var.get() == "client":
            self.status_lbl.config(text="[1/3] Contatto server GPU...", fg="#89dceb")
            # Lettura sicura delle variabili Tkinter sul main thread prima di avviare il thread di background
            params = {
                "remote_ip": self.remote_ip_var.get().strip() or "127.0.0.1",
                "mgr_port": self.remote_mgr_port_var.get().strip() or "8082",
                "llm_port": self.remote_port_var.get().strip() or "8081",
                "selected_model": self.remote_model_var.get().strip(),
                "work_dir": self.workdir_var.get().strip() or REPO_DIR,
                "ctx": int(self.ctx_var.get().strip() or "32768"),
                "max_out": int(self.out_var.get().strip() or "8192"),
                "ngl": self.ngl_var.get().strip() or "999",
                "reasoning": int(self.reasoning_var.get().strip() or "1500"),
                "cpu_moe": int(self.cpu_moe_var.get().strip() or "0"),
                "flash_attn": bool(self.flash_var.get()),
                "q4_kv": bool(self.q4_kv_var.get()),
                "auto_switch": bool(self.auto_switch_var.get()),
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
            remote_ip = p["remote_ip"]
            mgr_port = p["mgr_port"]
            llm_port = p["llm_port"]
            selected_model = p["selected_model"]
            work_dir = os.path.normpath(p["work_dir"])
            ctx = p["ctx"]
            max_out = p["out"] if "out" in p else p["max_out"]
            ngl = p["ngl"]
            reasoning = p["reasoning"]
            cpu_moe = p["cpu_moe"]
            flash_attn = p["flash_attn"]
            q4_kv = p["q4_kv"]
            auto_switch = p["auto_switch"]

            endpoint = f"http://{remote_ip}:{llm_port}/v1"
            mgr_url = f"http://{remote_ip}:{mgr_port}/api"

            model_id = "gemma-4-e4b-uncensored-hauhaucs-aggressive-q6-k-p"
            model_name = selected_model or model_id

            # 1. Se richiesto, chiedi al manager remoto di avviare/caricare il modello scelto con tutti i parametri
            if auto_switch and selected_model:
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[1/3] Richiesta modello '{selected_model}' al server GPU...", fg="#89dceb"))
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
                    with urllib.request.urlopen(req, timeout=120) as resp:
                        data = json.loads(resp.read().decode())
                        if data.get("status") == "ready":
                            model_id = data.get("model_id", model_id)
                            model_name = data.get("model_name", model_name)
                            endpoint = data.get("endpoint", endpoint)
                            reused = data.get("reused", False)
                            msg = "Modello già pronto in VRAM!" if reused else "Modello caricato in VRAM sulla GPU con successo!"
                            self.task_queue.put(lambda: self.status_lbl.config(text=f"[2/3] {msg}", fg="#a6e3a1"))
                        else:
                            raise RuntimeError(data.get("error", "Risposta inattesa dal server"))
                except Exception as e:
                    err_conn = str(e)
                    self.task_queue.put(lambda: self.start_btn.config(state="normal"))
                    self.task_queue.put(lambda: messagebox.showerror("Errore Switch Modello", f"Impossibile avviare il modello sul server GPU ({mgr_url}):\n{err_conn}\n\nVerifica che il demone manager sia attivo su porta {mgr_port}."))
                    self.task_queue.put(lambda: self.status_lbl.config(text="Errore caricamento modello sul server.", fg="#f38ba8"))
                    return

            # 2. Aggiorna configurazione locale (~/.config/little-coder/models.json)
            self.task_queue.put(lambda: self.status_lbl.config(text="[3/3] Configurazione Little-Coder e avvio terminale...", fg="#89dceb"))
            self.update_models_json(model_id, model_name, endpoint, ctx, max_out, reasoning > 0)
            self.task_queue.put(self.save_last_config)

            # 2b. Verifica rigorosa e avvio garantito del server di memoria dedicato LFM3 1.7B (GPU porta 8090)
            self.task_queue.put(lambda: self.status_lbl.config(text="[2b/3] Controllo Memory Server LFM3 1.7B (GPU :8090)...", fg="#89dceb"))
            lfm_ready = False
            try:
                q_req = urllib.request.Request(f"http://{remote_ip}:8090/v1/models", headers={"User-Agent": "LittleCoderClient"})
                with urllib.request.urlopen(q_req, timeout=1.5) as q_resp:
                    if q_resp.status == 200:
                        lfm_ready = True
            except Exception:
                lfm_ready = False

            if not lfm_ready:
                self.task_queue.put(lambda: self.status_lbl.config(text=f"[2b/3] Avvio automatico LFM3 1.7B su GPU (:8090, ctx {ctx})...", fg="#f9e2af"))
                mem_script = "/home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh"
                if (remote_ip in ["127.0.0.1", "localhost", "127.0.0.1"] and sys.platform != "win32") and os.path.isfile(mem_script):
                    try:
                        subprocess.Popen(f"nohup env PORT=8090 CTX_SIZE={ctx} {mem_script} 8090 {ctx} 99 > /home/user/Documenti/memory_server.log 2>&1 &", shell=True)
                    except Exception as e:
                        safe_log(f"[WARN] Impossibile avviare direttamente LFM3 memory server: {e}")
                else:
                    try:
                        mem_req = urllib.request.Request(f"{mgr_url}/memory-server", data=b"{}", headers={"Content-Type": "application/json", "User-Agent": "LittleCoderClient"})
                        with urllib.request.urlopen(mem_req, timeout=15) as m_resp:
                            pass
                    except Exception as e:
                        safe_log(f"[WARN] Impossibile avviare automaticamente LFM3 memory server: {e}")
                for _ in range(10):
                    time.sleep(1)
                    try:
                        q_req = urllib.request.Request(f"http://{remote_ip}:8090/v1/models", headers={"User-Agent": "LittleCoderClient"})
                        with urllib.request.urlopen(q_req, timeout=1.5) as q_resp:
                            if q_resp.status == 200:
                                lfm_ready = True
                                break
                    except Exception:
                        pass

            if lfm_ready:
                self.task_queue.put(lambda: self.status_lbl.config(text="[2b/3] LFM3 1.7B (GPU :8090) ONLINE!", fg="#a6e3a1"))
            else:
                self.task_queue.put(lambda: self.status_lbl.config(text="[2b/3] Avviso: LFM3 8090 non raggiungibile, compattazione userà fallback.", fg="#f9e2af"))

            # 3. Lancia terminale locale con little-coder (supporto Windows nativo e Linux)
            context_file = p.get("context_file", "").strip()
            skill_cli_args = ""
            ctx_display = "Nessun documento caricato (standard)"
            if context_file and os.path.isfile(context_file):
                prepared_skill = prepare_project_skill(context_file, work_dir)
                if prepared_skill and os.path.isfile(prepared_skill):
                    # MOTIVAZIONE: Little-coder rileva automaticamente la skill in .pi/skills/project-context/.
                    # Usiamo il flag ufficiale --guidelines per iniettarla nello standard di progetto
                    # ed evitiamo @file che scaricherebbe tutto il file nel prompt utente della chat.
                    skill_cli_args = f'--guidelines "{prepared_skill}"'
                    ctx_display = f"{os.path.basename(context_file)} (linee guida & skill caricate)"

            if sys.platform == "win32":
                cli_mjs = os.path.normpath(os.path.join(REPO_DIR, "bin", "little-coder.mjs"))
                node_exe = get_valid_node_executable()
                node_dir = os.path.dirname(node_exe) if os.path.isfile(node_exe) else ""
                path_prepend = f'set "PATH={node_dir};%PATH%"\n' if node_dir else ""

                bat_script = f"""@echo off
chcp 65001 > nul
title Little-Coder Client [{model_id}] (Trio Loop)
{path_prepend}set "LLAMACPP_BASE_URL={endpoint}"
set "LLAMACPP_API_KEY=local"
set "LITTLE_CODER_COMPACT_AT_PERCENT=84"
set "LITTLE_CODER_MEMORY_URL=http://{remote_ip}:8090/v1/chat/completions"
set "LITTLE_CODER_BASH_ALLOW=git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false"

cls
echo ======================================================================
echo  [LITTLE-CODER] CLIENT REMOTO - TRIO LOOP: PLANNER - CODER - CRITIC
echo ======================================================================
echo Server Remoto  : {endpoint} (via Tailscale)
echo Modello Server : {model_name}
echo Memoria Storica: LFM3 1.7B GPU (http://{remote_ip}:8090) ^| Compact: 84%% (~54k)
echo Cartella Lavoro: {work_dir}
echo Contesto / MD  : {ctx_display}
echo Parametri LLM  : {ctx} ctx ^| Max out: {max_out} ^| Reasoning: {reasoning}
echo Node.js Runtime: {node_exe}
echo ----------------------------------------------------------------------
echo Comandi metodologici del Trio pronti nella chat:
echo   /planner [task] - Analisi ^& scomposizione e criteri di accettazione
echo   /coder   [istr] - Implementazione fedele del piano / fix mirati
echo   /critic  [istr] - Esecuzione test, review mirata, verdetto
echo   /workflow       - Stato del ciclo e verdetto attuale
echo   /memory         - Stato memoria LFM3 1.7B e file LITTLE_CODER_MEMORY.md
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
                terminal_script = f"""#!/usr/bin/env bash
export PATH="{NODE_BIN_DIR}:$HOME/.local/bin:$HOME/.npm-global/bin:$PATH"
export LLAMACPP_BASE_URL="{endpoint}"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_COMPACT_AT_PERCENT="84"
export LITTLE_CODER_MEMORY_URL="http://{remote_ip}:8090/v1/chat/completions"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false"

clear
echo "======================================================================"
echo " 🌐 LITTLE-CODER (CLIENT REMOTO) — TRIO LOOP: PLANNER ➔ CODER ➔ CRITIC"
echo "======================================================================"
echo "🔗 Server Remoto  : {endpoint} (via Tailscale)"
echo "🧠 Modello Server : {model_name}"
echo "🧠 Memoria Storica: LFM3 1.7B GPU (http://{remote_ip}:8090) | Compact: 84% (~54k)"
echo "📁 Cartella Lavoro: {work_dir}"
echo "📄 Contesto / MD  : {ctx_display}"
echo "📐 Contesto       : {ctx} token | Max out: {max_out} | Reasoning: {reasoning}"
echo "----------------------------------------------------------------------"
echo "Comandi metodologici del Trio pronti nella chat:"
echo "  /planner [task] - Analisi & scomposizione e criteri di accettazione"
echo "  /coder   [istr] - Implementazione fedele del piano / fix mirati"
echo "  /critic  [istr] - Esecuzione test via bash, review mirata, verdetto"
echo "  /workflow       - Stato del ciclo e verdetto attuale"
echo "======================================================================"
echo

cd "{work_dir}"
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
        m = self.get_selected_model_info()
        if not m:
            messagebox.showerror("Errore", "Nessun modello GGUF selezionato!")
            return

        self.save_last_config()

        model_path = m["path"]
        model_stem = os.path.splitext(m["name"])[0]
        model_id = "".join(c if c.isalnum() else "-" for c in model_stem.lower()).strip("-")

        port = self.port_var.get().strip() or "8080"
        host = "0.0.0.0" if self.tailscale_var.get() else "127.0.0.1"
        endpoint = f"http://127.0.0.1:{port}/v1"
        ts_endpoint = f"http://{self.tailscale_ip}:{port}/v1"
        ctx = int(self.ctx_var.get().strip() or "32768")
        max_out = int(self.out_var.get().strip() or "8192")
        ngl = self.ngl_var.get().strip() or "35"
        reasoning = int(self.reasoning_var.get().strip() or "0")
        n_cpu_moe = int(self.cpu_moe_var.get().strip() or "0")
        flash_attn = "on" if self.flash_var.get() else "off"
        work_dir = self.workdir_var.get().strip() or HOME

        self.start_btn.config(state="disabled")
        self.status_lbl.config(text=f"Verifica porta {port}...", fg="#89dceb")

        if self.is_port_in_use(port):
            try:
                resp = urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2)
                data = json.loads(resp.read().decode())
                current_id = data.get("data", [{}])[0].get("id", "")
                if model_id in current_id.lower() or os.path.basename(model_path) in current_id:
                    self.status_lbl.config(text=f"Server già attivo con questo modello su porta {port}!", fg="#a6e3a1")
                else:
                    self.status_lbl.config(text=f"Arresto vecchio processo su porta {port}...", fg="#f9e2af")
                    self.free_port(port)
            except Exception:
                self.status_lbl.config(text=f"Arresto vecchio processo su porta {port}...", fg="#f9e2af")
                self.free_port(port)

        server_ready = False
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=1)
            server_ready = True
        except Exception:
            server_ready = False

        if not server_ready:
            self.status_lbl.config(text=f"Avvio llama-server per {m['name']}...", fg="#fab387")
            timestamp = time.strftime("%Y%m%d-%H%M%S")
            self.log_file = os.path.join(LOG_DIR, f"llama-server-{model_id}-{timestamp}.log")

            env = os.environ.copy()
            env["OMP_NUM_THREADS"] = "6" if "35b" in model_id else "12"
            env["OMP_PROC_BIND"] = "close"
            env["OMP_PLACES"] = "cores"
            env["HSA_OVERRIDE_GFX_VERSION"] = "10.1.0"
            env["HIP_VISIBLE_DEVICES"] = "0"

            cmd = [
                DEFAULT_LLAMA_SERVER,
                "-m", model_path,
                "--alias", os.path.basename(model_path),
                "--device", "ROCm0",
                "-ngl", ngl,
                "-c", str(ctx),
                "--host", host,
                "--port", port,
                "--flash-attn", flash_attn,
                "--metrics",
            ]

            if "35b" in model_id:
                cmd += [
                    "-sm", "none", "-mg", "0",
                    "-t", "6", "--threads-batch", "6",
                    "-b", "1024", "-ub", "512",
                    "-ctk", "q4_0", "-ctv", "q4_0",
                    "-n", "-1", "-fit", "off", "-np", "1",
                    "--n-cpu-moe", str(n_cpu_moe),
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
                    "--batch-size", "512", "--ubatch-size", "256",
                    "--no-mmap"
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

        context_file = self.context_file_var.get().strip()
        skill_cli_args = ""
        ctx_display = "Nessun documento caricato (standard)"
        if context_file and os.path.isfile(context_file):
            prepared_skill = prepare_project_skill(context_file, work_dir)
            if prepared_skill and os.path.isfile(prepared_skill):
                # MOTIVAZIONE: Inietta le linee guida nel system prompt e registra la skill senza scaricare il file nel prompt utente
                skill_cli_args = f'--guidelines "{prepared_skill}"'
                ctx_display = f"{os.path.basename(context_file)} (linee guida & skill caricate)"

        self.status_lbl.config(text="Avvio terminale Little-Coder...", fg="#a6e3a1")
        terminal_script = f"""#!/usr/bin/env bash
export PATH="{NODE_BIN_DIR}:$HOME/.local/bin:$HOME/.npm-global/bin:$PATH"
export LLAMACPP_BASE_URL="{endpoint}"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false"

clear
echo "======================================================================"
echo " 🚀 LITTLE-CODER — TRIO WORKFLOW: PLANNER -> CODER -> CRITIC"
echo "======================================================================"
echo "🧠 Modello attivo : {m['name']}"
echo "🌐 Local Base URL : {endpoint}"
echo "🌐 Tailscale URL  : {ts_endpoint}"
echo "📁 Cartella lavoro: {work_dir}"
echo "📄 Contesto / MD  : {ctx_display}"
echo "📐 Contesto       : {ctx} token | Max out: {max_out} | Reasoning: {reasoning}"
echo "----------------------------------------------------------------------"
echo "Comandi metodologici del Trio pronti nella chat:"
echo "  /planner [task] - Analisi & scomposizione e criteri di accettazione"
echo "  /coder   [istr] - Implementazione fedele del piano / fix mirati"
echo "  /critic  [istr] - Esecuzione test via bash, review mirata, verdetto"
echo "  /workflow       - Stato del ciclo e verdetto attuale"
echo "======================================================================"
echo

cd "{work_dir}"
little-coder --model "llamacpp/{model_id}" {skill_cli_args} --approve
echo
read -r -p "Premi INVIO per chiudere questa sessione..."
"""

        temp_sh = os.path.join(LOG_DIR, "launch_terminal.sh")
        with open(temp_sh, "w") as f:
            f.write(terminal_script)
        os.chmod(temp_sh, 0o755)

        subprocess.Popen([
            "gnome-terminal",
            f"--working-directory={work_dir}",
            f"--title=Little-Coder [{model_id}] (Trio Loop)",
            "--",
            "bash", temp_sh
        ])

        self.status_lbl.config(text="Stack e Little-Coder attivi!", fg="#a6e3a1")
        self.start_btn.config(state="normal")


    def stop_remote_server(self):
        """Arresta il server LLM remoto inviando la richiesta al Manager e fallback SSH."""
        remote_ip = self.remote_ip_var.get().strip() or "127.0.0.1"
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
                    subprocess.run(["ssh", "-o", "BatchMode=yes", f"user@{remote_ip}", f"fuser -k {llm_port}/tcp"],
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

        port = self.port_var.get().strip() or "8080"
        self.status_lbl.config(text=f"Arresto in corso...", fg="#f9e2af")
        if self.server_process and self.server_process.poll() is None:
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=3)
            except Exception:
                self.server_process.kill()
        self.free_port(port)
        self.status_lbl.config(text="Server arrestato con successo.", fg="#fab387")
        self.start_btn.config(state="normal")

    def show_server_logs(self):
        if self.op_mode_var.get() == "client" or sys.platform == "win32":
            remote_ip = self.remote_ip_var.get().strip() or "127.0.0.1"
            win = RemoteLogViewer(self, remote_ip)
            win.focus()
        else:
            log_files = glob.glob(os.path.join(LOG_DIR, "llama-server-*.log"))
            if not log_files:
                messagebox.showinfo("Log Server", "Nessun file di log recente trovato.")
                return
            latest = max(log_files, key=os.path.getmtime)
            subprocess.Popen(["gnome-terminal", "--title=Log llama-server", "--", "tail", "-f", latest])


if __name__ == "__main__":
    app = LittleCoderApp()
    app.mainloop()
