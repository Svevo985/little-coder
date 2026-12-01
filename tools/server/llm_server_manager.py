#!/usr/bin/env python3
# ==============================================================================
# llm_server_manager.py
# Demone / Servizio API per la gestione e selezione remota dei modelli LLM su GPU ROCm
# Architettura Single-Swap MI50 (32GB HBM2 gfx906):
# - Porta 8085: Slot Principale (Planner Qwen 27B -> 1 Swap -> Resident Dev/Verify Liquid 24B)
# - Porta 8090: Worker Ausiliario Always-On (Qwen 3.5 2B, -np 2, RAG Mermaid + Log Condenser + Autodidatta)
# - Porta 8082: Control Plane REST API
# ==============================================================================

import os
import sys
import json
import time
import socket
import urllib.request
import subprocess
import threading
import hmac
import secrets
from typing import Optional, Dict, Any
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HOME = os.path.expanduser("~")
if HOME == "/root" and os.path.exists("/home/user"):
    HOME = "/home/user"

DEFAULT_LLAMA_SERVER = (
    os.environ.get("LLAMA_SERVER_BIN") or
    os.path.join(
        HOME,
        "Documenti/llama.cpp-3-esperimenti-rnd/milpster-llama.cpp-mi50/build-rocm/bin/llama-server",
    )
)
if not os.path.exists(DEFAULT_LLAMA_SERVER):
    for cand in [
        os.path.join(HOME, "Documenti/llama.cpp-2-stabile-ottimizzata/milpster-llama.cpp-mi50/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llama.cpp-1-baseline/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llamacpp-gfx906-furnace/build-rocm/bin/llama-server"),
        os.path.join(HOME, "Documenti/llama.cpp-hip/build/bin/llama-server"),
    ]:
        if os.path.exists(cand):
            DEFAULT_LLAMA_SERVER = cand
            break

LOG_DIR = os.path.join(HOME, "llm-logs")
MODELS_DIR = os.path.join(HOME, ".lmstudio/models")
os.makedirs(LOG_DIR, exist_ok=True)


def get_or_create_server_token() -> Optional[str]:
    """
    Recupera o genera il Bearer token di sicurezza per il server manager.
    Fonti in ordine di priorità:
    1. Variabile d'ambiente LITTLE_CODER_SERVER_TOKEN
    2. File ~/.config/little-coder/server.token
    3. Generazione automatica di un token a 24 byte hex in ~/.config/little-coder/server.token (chmod 600)
    Può essere disabilitato esplicitamente solo con LITTLE_CODER_DISABLE_AUTH=1.
    """
    if os.environ.get("LITTLE_CODER_DISABLE_AUTH") == "1":
        return None

    env_tok = os.environ.get("LITTLE_CODER_SERVER_TOKEN")
    if env_tok and env_tok.strip():
        return env_tok.strip()

    token_dir = os.path.join(HOME, ".config/little-coder")
    token_file = os.path.join(token_dir, "server.token")

    if os.path.exists(token_file):
        try:
            with open(token_file, "r", encoding="utf-8") as f:
                t = f.read().strip()
                if t:
                    return t
        except Exception:
            pass

    try:
        os.makedirs(token_dir, exist_ok=True)
        new_token = secrets.token_hex(24)
        with open(token_file, "w", encoding="utf-8") as f:
            f.write(new_token + "\n")
        try:
            os.chmod(token_file, 0o600)
        except Exception:
            pass
        return new_token
    except Exception:
        return None


def get_server_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def find_gguf_models():
    search_dirs = [
        MODELS_DIR,
        os.path.join(HOME, "Documenti"),
        os.path.join(HOME, "local-ai"),
        os.path.join(HOME, "models"),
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
                        size_gb = round(os.path.getsize(full) / (1024 ** 3), 1)
                        found.append({
                            "name": f,
                            "path": full,
                            "size": f"{size_gb} GB",
                            "display": f"{f} ({size_gb} GB)",
                        })
    found.sort(key=lambda x: x["name"])
    return found


def is_memory_server_running(port=8090):
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/models", headers={"User-Agent": "Manager"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_memory_server_running(port=8090):
    if is_memory_server_running(port):
        return {"status": "ready", "running": True, "port": port}

    script_candidates = [
        os.path.join(HOME, "Scrivania/Ai/start_qwen_memory_server.sh"),
        os.path.join(HOME, "Documenti/start_qwen_memory_server.sh"),
    ]
    for script_path in script_candidates:
        if os.path.exists(script_path):
            subprocess.Popen(["bash", script_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            for _ in range(15):
                time.sleep(1)
                if is_memory_server_running(port):
                    return {"status": "ready", "running": True, "port": port}

    # Direct fallback launch for Qwen 2B / 3B auxiliary worker with -np 2 (concurrent RAG Mermaid + Log Condenser)
    models = find_gguf_models()
    mem_model = next(
        (m for m in models if any(k in m["name"].lower() for k in ["qwen3.5-2b", "qwen2.5-3b", "2b", "3b"])),
        None,
    )
    if mem_model and os.path.exists(DEFAULT_LLAMA_SERVER):
        env = os.environ.copy()
        env["HSA_OVERRIDE_GFX_VERSION"] = "9.0.6"
        env["HIP_VISIBLE_DEVICES"] = "0"
        log_path = os.path.join(LOG_DIR, f"llama-memory-worker-{port}.log")
        log_f = open(log_path, "w")
        cmd = [
            DEFAULT_LLAMA_SERVER,
            "-m", mem_model["path"],
            "--alias", "qwen3.5-2b-memory",
            "--device", "ROCm0",
            "-ngl", "99",
            "-c", "16384",
            "-np", "2",
            "--host", "0.0.0.0",
            "--port", str(port),
            "--flash-attn", "on",
            "-ctk", "q8_0",
            "-ctv", "q8_0",
        ]
        subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        for _ in range(15):
            time.sleep(1)
            if is_memory_server_running(port):
                return {"status": "ready", "running": True, "port": port, "model": mem_model["name"]}

    return {"status": "started_or_checking", "running": is_memory_server_running(port), "port": port}


class LLMProcessManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = None
        self.current_model = None
        self.current_port = 8085
        self.server_ip = get_server_ip()

    def is_port_in_use(self, port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            return s.connect_ex(("127.0.0.1", int(port))) == 0

    def free_port(self, port):
        try:
            subprocess.run(["fuser", "-k", "-9", f"{port}/tcp"], stderr=subprocess.DEVNULL)
            subprocess.run(["pkill", "-9", "-f", f"--port {port}"], stderr=subprocess.DEVNULL)
            for _ in range(10):
                if not self.is_port_in_use(port):
                    break
                time.sleep(0.5)
        except Exception:
            pass

    def get_active_info(self, port=None):
        ports_to_check = [port] if port else [8085, 8080, 8081]
        for p in ports_to_check:
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{p}/v1/models", headers={"User-Agent": "Manager"})
                with urllib.request.urlopen(req, timeout=1.5) as resp:
                    data = json.loads(resp.read().decode())
                    models = data.get("data", [])
                    if models:
                        return {
                            "running": True,
                            "port": p,
                            "model_id": models[0].get("id", ""),
                            "model_name": models[0].get("name", self.current_model or ""),
                        }
            except Exception:
                pass
        return {
            "running": False,
            "port": port or self.current_port,
            "model_id": "",
            "model_name": "",
        }

    def stop_server(self, port=None):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except Exception:
                    self.process.kill()
            target_p = port or self.current_port
            if target_p and int(target_p) != 8090:  # Never kill auxiliary memory worker :8090
                self.free_port(target_p)
            self.current_model = None

    def start_model(
        self,
        model_identifier,
        port=8085,
        ctx=131072,
        out=-1,
        ngl=None,
        reasoning=1500,
        cpu_moe=None,
        flash_attn=True,
        q4_kv=None,
    ):
        with self.lock:
            if not model_identifier or not str(model_identifier).strip():
                raise ValueError("Parametro 'model_identifier' obbligatorio e non vuoto.")

            model_str = str(model_identifier).strip()
            if ".." in model_str:
                raise ValueError("Tentativo di path traversal ('..') rilevato. Accesso negato.")

            # Rigorous parameter validation & clamping
            # 1. n_ctx: strictly clamped between 2048 and 262144
            try:
                eff_ctx = max(2048, min(int(ctx), 262144))
            except Exception:
                eff_ctx = 131072

            # 2. ngl: strictly clamped between 0 and 999
            if ngl is not None:
                try:
                    eff_ngl_val = max(0, min(int(ngl), 999))
                except Exception:
                    eff_ngl_val = 99
            else:
                eff_ngl_val = 99

            # 3. port: strictly between 1024 and 65535
            try:
                req_p = int(port) if (port and str(port).strip() not in ["", "None"]) else 8085
                if req_p < 1024 or req_p > 65535:
                    raise ValueError(f"Porta {req_p} non valida (deve essere tra 1024 e 65535).")
            except Exception as e:
                raise ValueError(f"Porta {port} non valida: {e}")
            target_port = req_p

            all_models = find_gguf_models()
            matched = None
            for m in all_models:
                if m["path"] == model_str or m["name"] == model_str or m["display"] == model_str:
                    matched = m
                    break
            if not matched:
                for m in all_models:
                    if model_str.lower() in m["name"].lower():
                        matched = m
                        break
            if not matched:
                clean_id = model_str.lower().replace("-", "").replace("_", "")
                for m in all_models:
                    clean_name = m["name"].lower().replace("-", "").replace("_", "")
                    if clean_id in clean_name or clean_name in clean_id:
                        matched = m
                        break

            ident_low = model_str.lower()

            qwen_flash_script = os.path.join(HOME, "Scrivania/Ai/run_qwen38_flash_next_coder.sh")
            if not os.path.exists(qwen_flash_script):
                qwen_flash_script = os.path.join(HOME, "Scrivania/run_qwen38_flash_next_coder.sh")
            is_qwen_flash = any(k in ident_low for k in ["next", "flash"]) or "qwen38_flash" in ident_low or "strata" in ident_low

            qwen38_mi50_script = os.path.join(HOME, "Scrivania/Ai/run_qwen3.8-27-q4.sh")
            if not os.path.exists(qwen38_mi50_script):
                qwen38_mi50_script = os.path.join(HOME, "Scrivania/run_qwen38_27b.sh")
            is_qwen38 = (
                not is_qwen_flash
                and any(k in ident_low for k in ["qwen3.8", "qwen 3.8", "qwen-3.8", "qwen38"])
                and any(k in ident_low for k in ["27b", "q4", "iq3", "iq2", "gsq"])
            )

            ornith35_script = os.path.join(HOME, "Scrivania/run_ornith15_35b.sh")
            is_ornith35 = ("ornith" in ident_low or (matched and "ornith" in matched["name"].lower())) and "35b" in (
                ident_low + (matched["name"].lower() if matched else "")
            )

            ornith9_script = os.path.join(HOME, "Scrivania/Ai/run_ornith15_9b.sh")
            is_ornith9 = (
                not is_ornith35
                and ("ornith" in ident_low or (matched and "ornith" in matched["name"].lower()))
                and any(k in (ident_low + (matched["name"].lower() if matched else "")) for k in ["9b", "ornith-1.5-9b", "ornith-9b"])
            )

            kat35_script = os.path.join(HOME, "Scrivania/run_qwen38_kat_35b.sh")
            is_kat35 = ("kat" in ident_low or "agentworld" in ident_low) and any(k in (ident_low + (matched["name"].lower() if matched else "")) for k in ["35b", "kat"])

            liquid_script = os.path.join(HOME, "Scrivania/Ai/run_lfm25_24b_q6_k.sh")
            if not os.path.exists(liquid_script):
                liquid_script = os.path.join(HOME, "Scrivania/Ai/run_lfm25_24b_turbo_q8_0.sh")
            if not os.path.exists(liquid_script):
                liquid_script = os.path.join(HOME, "Scrivania/Ai/run_lfm25_24b.sh")
            is_liquid = any(k in ident_low for k in ["liquid", "lfm", "lfm2", "lfm25"])

            if not matched and not is_qwen38 and not is_ornith35 and not is_qwen_flash and not is_liquid and not is_ornith9 and not is_kat35:
                # If explicit path or filename was provided:
                if "/" in model_str or "\\" in model_str or model_str.endswith(".gguf"):
                    if not model_str.lower().endswith(".gguf"):
                        raise ValueError("I file di modello personalizzati devono avere estensione .gguf.")
                    if not os.path.exists(model_str):
                        raise FileNotFoundError(f"File modello .gguf non trovato sul filesystem: {model_str}")
                    model_path = os.path.abspath(model_str)
                    model_name = os.path.basename(model_path)
                else:
                    raise ValueError(f"Modello '{model_identifier}' non trovato sul server.")

            default_qwen = "/home/user/.lmstudio/models/Local/Qwen3.8-27B-GSQ-RCO-IQ3_S-mtp/Qwen3.8-27B-GSQ-RCO-IQ3_S-mtp.gguf"
            model_path = matched["path"] if matched else (model_path if 'model_path' in locals() else default_qwen)
            model_name = (
                matched["name"]
                if matched
                else (model_name if 'model_name' in locals() else ("qwen3.8-kat-35b" if is_kat35 else ("ornith-1.5-9b" if is_ornith9 else ("liquid-lfm2.5-24b" if is_liquid else (os.path.basename(default_qwen) if not is_qwen_flash else "qwen3.8-flash-next")))))
            )
            model_stem = os.path.splitext(model_name)[0]
            model_id = "".join(c if c.isalnum() else "-" for c in model_stem.lower()).strip("-")
            if is_qwen_flash:
                model_id = "qwen3.8-flash-next"
            elif not model_id and is_qwen38:
                model_id = "qwen3-8-27b-q4-0-mtp"
            elif is_liquid:
                model_id = "liquid-lfm2.5-24b"
            elif is_ornith9:
                model_id = "ornith-1.5-9b-q6-k"
            elif is_kat35:
                model_id = "qwen3.8-kat-35b"

            # Check if already resident in VRAM on target_port
            active = self.get_active_info(target_port)
            if active["running"]:
                act_id = active["model_id"].lower()
                act_name = active["model_name"].lower()
                already_loaded = (
                    (is_liquid and ("lfm" in act_id or "liquid" in act_id or "lfm" in act_name))
                    or (is_qwen38 and ("27b" in act_id or "qwen3" in act_id))
                    or (is_qwen_flash and "flash" in act_id)
                    or (is_ornith9 and ("ornith" in act_id or "ornith" in act_name) and "9b" in (act_id + act_name))
                    or (is_kat35 and ("kat" in act_id or "kat" in act_name or "agentworld" in act_id or "agentworld" in act_name))
                    or (model_id in act_id)
                    or (model_name.lower() in act_name)
                )
                if already_loaded:
                    self.current_model = model_name
                    self.current_port = target_port
                    return {
                        "status": "ready",
                        "model_id": model_id,
                        "model_name": model_name,
                        "port": target_port,
                        "endpoint": f"http://{self.server_ip}:{target_port}/v1",
                        "reused": True,
                    }

            self.stop_server(target_port)
            timestamp = time.strftime("%Y%m%d-%H%M%S")

            if is_qwen_flash and os.path.exists(qwen_flash_script):
                log_path = os.path.join(LOG_DIR, f"strata-qwen38-flash-next-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["PORT"] = str(target_port)
                self.process = subprocess.Popen(
                    ["bash", qwen_flash_script, str(target_port)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            elif is_qwen38 and os.path.exists(qwen38_mi50_script):
                eff_ctx = max(int(ctx), 262144)
                log_path = os.path.join(LOG_DIR, f"llama-server-qwen38-27b-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["NO_GUI"] = "1"
                env["PORT"] = str(target_port)
                env["CTX_SIZE"] = str(eff_ctx)
                self.process = subprocess.Popen(
                    ["bash", qwen38_mi50_script, str(target_port), str(eff_ctx)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            elif is_ornith35 and os.path.exists(ornith35_script):
                log_path = os.path.join(LOG_DIR, f"llama-server-ornith15-35b-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["NO_GUI"] = "1"
                env["PORT"] = str(target_port)
                self.process = subprocess.Popen(
                    ["bash", ornith35_script, str(target_port)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            elif is_ornith9 and os.path.exists(ornith9_script):
                eff_ctx = int(ctx) if int(ctx) >= 32768 else 131072
                log_path = os.path.join(LOG_DIR, f"llama-server-ornith15-9b-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["NO_GUI"] = "1"
                env["PORT"] = str(target_port)
                env["CTX_SIZE"] = str(eff_ctx)
                self.process = subprocess.Popen(
                    ["bash", ornith9_script, str(target_port), str(eff_ctx)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            elif is_liquid and os.path.exists(liquid_script):
                eff_ctx = int(ctx) if int(ctx) >= 32768 else 131072
                log_path = os.path.join(LOG_DIR, f"llama-server-liquid-lfm25-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["NO_GUI"] = "1"
                env["PORT"] = str(target_port)
                env["CTX_SIZE"] = str(eff_ctx)
                env["REASONING_BUDGET"] = str(max(int(reasoning), 2048))
                self.process = subprocess.Popen(
                    ["bash", liquid_script, str(target_port), str(eff_ctx)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            elif is_kat35 and os.path.exists(kat35_script):
                eff_ctx = int(ctx) if int(ctx) >= 32768 else 131072
                log_path = os.path.join(LOG_DIR, f"llama-server-qwen38-kat-35b-{timestamp}.log")
                log_f = open(log_path, "w")
                env = os.environ.copy()
                env["NO_GUI"] = "1"
                env["PORT"] = str(target_port)
                env["CTX_SIZE"] = str(eff_ctx)
                self.process = subprocess.Popen(
                    ["bash", kat35_script, str(target_port), str(eff_ctx)],
                    stdout=log_f,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
                self.current_model = model_name
                self.current_port = target_port

            else:
                # Direct llama-server ROCm HIP launch with exact MI50 preset flags
                name_low = model_name.lower()
                eff_ngl = str(eff_ngl_val)
                if is_liquid:
                    eff_q4_kv = False  # Liquid LFM2.5 requires q8_0 KV cache
                    eff_reasoning = max(int(reasoning), 2048)
                elif "35b" in name_low:
                    eff_q4_kv = True if q4_kv is None else bool(q4_kv)
                    eff_reasoning = int(reasoning)
                else:
                    eff_q4_kv = True if q4_kv is None else bool(q4_kv)
                    eff_reasoning = int(reasoning)

                env = os.environ.copy()
                env["OMP_NUM_THREADS"] = "6" if "35b" in name_low else "12"
                env["OMP_PROC_BIND"] = "close"
                env["OMP_PLACES"] = "cores"
                env["HSA_OVERRIDE_GFX_VERSION"] = "9.0.6"
                env["HIP_VISIBLE_DEVICES"] = "0"

                cmd = [
                    DEFAULT_LLAMA_SERVER,
                    "-m", model_path,
                    "--alias", os.path.basename(model_path),
                    "--device", "ROCm0",
                    "-ngl", eff_ngl,
                    "-c", str(eff_ctx),
                    "--host", "0.0.0.0",
                    "--port", str(target_port),
                    "--flash-attn", "on" if flash_attn else "off",
                    "--reasoning-budget", str(eff_reasoning),
                    "--metrics",
                ]

                if eff_q4_kv:
                    cmd += ["-ctk", "q4_0", "-ctv", "q4_0"]
                else:
                    cmd += ["-ctk", "q8_0", "-ctv", "q8_0"]

                if is_liquid:
                    cmd += ["--dry-multiplier", "0.8", "--dry-base", "1.75", "--dry-allowed-length", "2"]

                cmd += [
                    "--parallel", "1",
                    "-t", "12", "--threads-batch", "12",
                    "--batch-size", "512", "--ubatch-size", "256",
                    "-n", str(out),
                    "--no-mmap",
                ]

                log_path = os.path.join(LOG_DIR, f"llama-server-{model_id}-{timestamp}.log")
                log_f = open(log_path, "w")
                self.process = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
                self.current_model = model_name
                self.current_port = target_port

            # Poll until ready
            server_ready = False
            for _ in range(90):
                time.sleep(1.5)
                if self.process and self.process.poll() is not None:
                    raise RuntimeError(f"llama-server si è arrestato inaspettatamente. Controlla {log_path}")
                try:
                    req = urllib.request.Request(f"http://127.0.0.1:{target_port}/v1/models", headers={"User-Agent": "Manager"})
                    with urllib.request.urlopen(req, timeout=1.5) as resp:
                        if resp.status == 200:
                            server_ready = True
                            break
                except Exception:
                    pass

            if not server_ready:
                self.stop_server(target_port)
                raise TimeoutError("Timeout durante il caricamento del modello in memoria VRAM.")

            return {
                "status": "ready",
                "model_id": model_id,
                "model_name": model_name,
                "port": target_port,
                "endpoint": f"http://{self.server_ip}:{target_port}/v1",
                "reused": False,
            }


MANAGER_INSTANCE = LLMProcessManager()


class ManagerHTTPHandler(BaseHTTPRequestHandler):
    def _get_cors_origin(self) -> Optional[str]:
        origin = self.headers.get("Origin")
        if not origin:
            return None
        allowed_exact = {
            "http://localhost:8080", "http://localhost:8082", "http://localhost:3000",
            "http://127.0.0.1:8080", "http://127.0.0.1:8082", "http://127.0.0.1:3000",
            f"http://{MANAGER_INSTANCE.server_ip}:8082",
            f"http://{MANAGER_INSTANCE.server_ip}:8080",
        }
        if origin in allowed_exact:
            return origin
        # Allow loopback origins with arbitrary ports
        if origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:"):
            return origin
        return None

    def _is_authenticated(self) -> bool:
        expected = get_or_create_server_token()
        if not expected:
            return True  # Auth explicitly disabled

        auth_header = self.headers.get("Authorization", "").strip()
        manager_token = self.headers.get("X-Manager-Token", "").strip()

        token = ""
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
        elif manager_token:
            token = manager_token

        if not token:
            return False

        return hmac.compare_digest(token, expected)

    def _send_json(self, status_code, data):
        payload = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))

        cors_origin = self._get_cors_origin()
        if cors_origin:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")

        # Robust Security Headers
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none';")

        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self):
        self.send_response(204)
        cors_origin = self._get_cors_origin()
        if cors_origin:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Manager-Token")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]

        # Health endpoint: permits readiness probe
        if path == "/health":
            self._send_json(200, {"status": "ok", "service": "llm-server-manager"})
            return

        if not self._is_authenticated():
            self._send_json(401, {
                "status": "error",
                "error": "Unauthorized: valid Bearer token or X-Manager-Token required.",
                "code": 401,
            })
            return

        if path == "/api/models":
            models = find_gguf_models()
            active = MANAGER_INSTANCE.get_active_info()
            self._send_json(200, {
                "status": "ok",
                "server_ip": MANAGER_INSTANCE.server_ip,
                "active_model": active,
                "models": models,
            })
        elif path == "/api/status":
            active = MANAGER_INSTANCE.get_active_info()
            self._send_json(200, {
                "status": "ok",
                "server_ip": MANAGER_INSTANCE.server_ip,
                "active_model": active,
            })
        elif path == "/api/memory-server":
            running = is_memory_server_running()
            self._send_json(200, {
                "status": "ok",
                "running": running,
                "port": 8090,
                "model": "qwen3.5-2b-memory",
            })
        else:
            self._send_json(404, {"error": "Endpoint non trovato", "path": path})

    def do_POST(self):
        path = self.path.split("?")[0]

        if not self._is_authenticated():
            self._send_json(401, {
                "status": "error",
                "error": "Unauthorized: valid Bearer token or X-Manager-Token required.",
                "code": 401,
            })
            return

        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body_raw = self.rfile.read(content_length) if content_length > 0 else b"{}"
            body = json.loads(body_raw.decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"JSON non valido: {e}"})
            return

        if path == "/api/start-model":
            model_name = body.get("model_name") or body.get("model_path")
            if not model_name:
                self._send_json(400, {"error": "Parametro 'model_name' obbligatorio."})
                return

            # Check path traversal
            if ".." in str(model_name):
                self._send_json(400, {"error": "Path traversal ('..') rilevato. Accesso negato."})
                return

            # Validate port
            try:
                port = int(body.get("port", 8085))
                if port < 1024 or port > 65535:
                    self._send_json(400, {"error": f"Porta {port} non valida (deve essere tra 1024 e 65535)."})
                    return
            except Exception:
                self._send_json(400, {"error": "Parametro 'port' non valido."})
                return

            # Clamp ctx / n_ctx between 2048 and 262144
            try:
                raw_ctx = body.get("n_ctx") if "n_ctx" in body else body.get("ctx", 131072)
                ctx = max(2048, min(int(raw_ctx), 262144))
            except Exception:
                ctx = 131072

            # Clamp ngl between 0 and 999
            raw_ngl = body.get("ngl")
            if raw_ngl is not None:
                try:
                    ngl = max(0, min(int(raw_ngl), 999))
                except Exception:
                    ngl = 99
            else:
                ngl = None

            out = int(body.get("out", -1))
            reasoning = int(body.get("reasoning", 1500))
            cpu_moe = body.get("cpu_moe")
            flash_attn = bool(body.get("flash_attn", True))
            q4_kv = body.get("q4_kv")

            try:
                result = MANAGER_INSTANCE.start_model(
                    model_identifier=model_name,
                    port=port,
                    ctx=ctx,
                    out=out,
                    ngl=ngl,
                    reasoning=reasoning,
                    cpu_moe=cpu_moe,
                    flash_attn=flash_attn,
                    q4_kv=q4_kv,
                )
                self._send_json(200, result)
            except Exception as e:
                self._send_json(500, {"error": str(e)})

        elif path == "/api/stop-model":
            port = int(body.get("port", 8085))
            MANAGER_INSTANCE.stop_server(port)
            self._send_json(200, {"status": "stopped", "port": port})
        elif path == "/api/memory-server":
            res = ensure_memory_server_running()
            self._send_json(200, res)
        else:
            self._send_json(404, {"error": "Endpoint non trovato", "path": path})


def run_manager_server(host="0.0.0.0", port=8082):
    server = ThreadingHTTPServer((host, port), ManagerHTTPHandler)
    print(f"[INFO] Little-Coder LLM Manager attivo su http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def start_manager_in_background(host="0.0.0.0", port=8082):
    t = threading.Thread(target=run_manager_server, args=(host, port), daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    p = 8082
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        p = int(sys.argv[1])
    run_manager_server(port=p)
