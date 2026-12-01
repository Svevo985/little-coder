#!/usr/bin/env python3
# ==============================================================================
# remote_llm_infra.py
# Gestore e orchestratore remoto per l'infrastruttura LLM:
# - Modello Primario: Qwen 3.8 27B Q4_0 + MTP (:8085) a 256k di contesto
# - Modello Compattatore Memoria: Qwen 3.5 2B Q4_K_M (:8090) su GPU MI50
# ==============================================================================
import sys
import time
import json
import socket
import subprocess
import urllib.request
import urllib.error

# Garanzia di compatibilità encoding con qualsiasi console Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REMOTE_HOST = "127.0.0.1"
SSH_USER = "vik985"
QWEN_PORT = 8085
MEMORY_PORT = 8090

def run_ssh(cmd, timeout=30):
    ssh_cmd = [
        "ssh", "-n",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=6",
        f"{SSH_USER}@{REMOTE_HOST}",
        cmd
    ]
    try:
        res = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=timeout)
        return res.returncode == 0, res.stdout, res.stderr
    except Exception as e:
        return False, "", str(e)

def is_port_open(port, timeout=2.0):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex((REMOTE_HOST, int(port))) == 0
    except Exception:
        return False

def check_endpoint(port, timeout=2.5):
    try:
        url = f"http://{REMOTE_HOST}:{port}/v1/models"
        req = urllib.request.Request(url, headers={"User-Agent": "RemoteInfraMgr"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode())
                models = data.get("data", [])
                model_id = models[0].get("id", "ready") if models else "ready"
                return True, model_id
    except Exception:
        pass
    return False, ""

def test_inference(port, model_name, prompt="Ciao"):
    try:
        url = f"http://{REMOTE_HOST}:{port}/v1/chat/completions"
        payload = {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 15
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                choice = data.get("choices", [{}])[0].get("message", {})
                content = choice.get("content") or choice.get("reasoning_content") or "OK"
                return True, content.strip()[:60]
    except Exception as e:
        return False, str(e)
    return False, "Nessuna risposta"

def cmd_status():
    print("=" * 70)
    print(" 🔍 STATO INFRASTRUTTURA REMOTA LLM (GPU AMD INSTINCT MI50)")
    print(f"    Host: {REMOTE_HOST} (Tailscale)")
    print("=" * 70)

    q_ok, q_id = check_endpoint(QWEN_PORT)
    m_ok, m_id = check_endpoint(MEMORY_PORT)

    print(f"  [1] Qwen 3.8 27B Q4_0 + MTP (:{QWEN_PORT}) : {'🟢 ONLINE (' + q_id + ')' if q_ok else '🔴 OFFLINE'}")
    print(f"  [2] Qwen 3.5 2B Compattatore (:{MEMORY_PORT}) : {'🟢 ONLINE (' + m_id + ')' if m_ok else '🔴 OFFLINE'}")

    ok, out, _ = run_ssh("rocm-smi --showmeminfo vram 2>/dev/null | grep -E 'GPU\\[0\\]' || true")
    if ok and out.strip():
        print("\n  📊 VRAM GPU MI50:")
        for line in out.strip().split("\n"):
            print(f"     {line.strip()}")
    print("=" * 70)
    return q_ok and m_ok

def cmd_start():
    print("=" * 70)
    print(" 🚀 AVVIO INFRASTRUTTURA REMOTA LLM DA WINDOWS")
    print(f"    Host: {REMOTE_HOST} (AMD Instinct MI50 32GB)")
    print("    1. Qwen 3.8 27B Q4_0 + MTP (:8085) - Modello Primario (256k Ctx)")
    print("    2. Qwen 3.5 2B Q4_K_M       (:8090) - Compattatore Memoria (GPU)")
    print("=" * 70)

    print("⚡ Invio comando di avvio remoto via SSH...")
    ok, out, err = run_ssh("nohup /home/user/Documenti/start_full_infrastructure.sh > /home/user/Documenti/infra_launcher.log 2>&1 &", timeout=10)
    if not ok:
        print(f"❌ Errore durante il trigger SSH: {err}")
        return False

    print("⏳ Attesa caricamento modelli in VRAM...")
    ready_qwen = False
    ready_memory = False

    for attempt in range(1, 45):
        time.sleep(2)
        if not ready_qwen:
            ready_qwen, q_id = check_endpoint(QWEN_PORT)
            if ready_qwen:
                print(f"\n   ✅ Qwen 3.8 27B Q4_0 + MTP caricato e ONLINE su porta {QWEN_PORT} ({q_id})")
        if not ready_memory:
            ready_memory, m_id = check_endpoint(MEMORY_PORT)
            if ready_memory:
                print(f"\n   ✅ Qwen 3.5 2B Compattatore caricato e ONLINE su porta {MEMORY_PORT} ({m_id})")

        if ready_qwen and ready_memory:
            break
        print(".", end="", flush=True)

    print("")
    if ready_qwen and ready_memory:
        print("\n🎉 INFRASTRUTTURA REMOTA ATTIVA CON SUCCESSO!")
        print("🧪 Test di inferenza rapido...")
        q_test, q_res = test_inference(QWEN_PORT, "Qwen3.8-27B-Q4_0", "Rispondi 'Qwen 27B pronto'")
        print(f"   Qwen 27B Primario : {'🟢 ' + q_res if q_test else '⚠️ Test fallito: ' + q_res}")
        m_test, m_res = test_inference(MEMORY_PORT, "Qwen3.5-2B-Q4_K_M", "Rispondi 'Qwen 2B pronto'")
        print(f"   Qwen 2B Memoria   : {'🟢 ' + m_res if m_test else '⚠️ Test fallito: ' + m_res}")

        cmd_status()
        return True
    else:
        print(f"⚠️ Timeout: Qwen 27B={ready_qwen}, Qwen 2B Memoria={ready_memory}")
        print("Visualizzazione ultimi log remoti:")
        _, q_log, _ = run_ssh("tail -n 15 /home/user/Documenti/qwen_server.log 2>/dev/null || true")
        _, m_log, _ = run_ssh("tail -n 15 /home/user/Documenti/memory_server.log 2>/dev/null || true")
        print("--- Qwen Server Log ---")
        print(q_log)
        print("--- Memory Server Log ---")
        print(m_log)
        return False

def cmd_stop():
    print("=" * 70)
    print(" 🛑 ARRESTO INFRASTRUTTURA REMOTA LLM (8085 + 8090)")
    print("=" * 70)
    ok, out, err = run_ssh("/home/user/Documenti/stop_full_infrastructure.sh", timeout=15)
    if ok:
        print(out)
        print("✅ Infrastruttura remota arrestata.")
    else:
        print(f"❌ Errore durante l'arresto: {err}")

if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "start"
    if action == "start":
        cmd_start()
    elif action == "stop":
        cmd_stop()
    elif action == "status":
        cmd_status()
    else:
        print(f"Uso: python remote_llm_infra.py [start|stop|status]")
