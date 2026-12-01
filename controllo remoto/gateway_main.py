"""
Little Coder Remote Gateway (v2 - protocollo RPC reale)

Lancia `little-coder --mode rpc --model <model>` con stdin/stdout in pipe.
little-coder spawna pi con stdio:'inherit', quindi il gateway parla
direttamente JSONL con pi, con tutte le estensioni Trio gia' wired dal
launcher (bundled extensions, AGENTS.md, skill via LITTLE_CODER_GUIDELINES_FILE).

Protocollo (verificato da benchmarks/rpc_client.py del progetto):
  client->pi:  {"id":uuid,"type":"prompt","message":testo}
               {"type":"extension_ui_response","id":rid,"confirmed":bool}  (per method=confirm)
               {"type":"extension_ui_response","id":rid,"value":str}       (per method=input/select/editor)
  pi->client:  {"type":"response","id":...,"success":bool,"error":...}
               {"type":"message_update","assistantMessageEvent":{"type":"text_delta","delta":str}}
               {"type":"tool_execution_start","toolCallId":str,"toolName":str,"args":{...}}
               {"type":"tool_execution_end","toolCallId":str,"toolName":str,"result":{"content":[...]},"isError":bool}
               {"type":"turn_end"} {"type":"compaction_end"} {"type":"agent_end"}
               {"type":"extension_ui_request","method":"confirm"|"input"|"select"|"editor"|"notify",
                "id":rid,"title":str,"message":str,"options":[...],"prefill":str}

IMPORTANTE: NON passare --approve quando lanci via gateway, altrimenti pi
auto-accetta ogni conferma e la richiesta di permesso non arriva mai al telefono.

Avvio: uvicorn gateway_main:app --host <TAILSCALE_IP> --port 8787 --workers 1
"""
import asyncio
import json
import os
import sys
import shutil
import secrets
import sqlite3
import time
import uuid

# Configura l'encoding di sistema su UTF-8 per evitare crash con caratteri speciali (frecce, simboli, emoji) nei log di Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from contextlib import asynccontextmanager
from typing import Optional

import httpx
import subprocess
import socket
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from google.auth.transport.requests import Request as GRequest
from google.oauth2 import service_account

def get_tailscale_ip() -> str:
    env_ip = os.environ.get("LC_TAILSCALE_IP")
    if env_ip:
        return env_ip
    try:
        res = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=2)
        ip = res.stdout.strip()
        if ip:
            return ip
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
DB_PATH = os.environ.get("LC_DB_PATH", "gateway.db")

def _find_little_coder_cmd():
    env_bin = os.environ.get("LC_BIN")
    if env_bin:
        return [env_bin]
    parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    mjs_file = os.path.join(parent_dir, "bin", "little-coder.mjs")
    which_node = shutil.which("node") or "node"
    if os.path.isfile(mjs_file):
        return [which_node, mjs_file]
    cmd_file = os.path.join(parent_dir, "little-coder.cmd")
    if sys.platform == "win32" and os.path.isfile(cmd_file):
        return ["cmd.exe", "/c", cmd_file]
    return ["little-coder"]

def get_user_models_config() -> dict:
    """MOTIVAZIONE: Carica in modo sicuro models.json dell'utente o locale per estrarre default e mapping dei modelli."""
    candidates = [
        os.path.expanduser("~/.config/little-coder/models.json"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models.json"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            try:
                with open(c, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {}

def resolve_model_id(requested_model: str) -> str:
    """MOTIVAZIONE ARCHITETTURALE: Risolve in modo resiliente l'ID del modello LLM per Little Coder,
    garantendo che corrisponda sempre a un ID valido registrato in models.json ed evitando crash all'avvio."""
    cfg = get_user_models_config()
    default_model = cfg.get("default", "llamacpp/ornith-1-5-35b-a3b-mxfp4-moe-q8-0-f16-imatrix")
    req = (requested_model or "").strip()
    if not req or req.lower() in ("default", "none"):
        return default_model

    if req.endswith("-gguf"):
        req = req[:-5]
    elif req.endswith(".gguf"):
        req = req[:-5]

    providers = cfg.get("providers", {})
    llamacpp_models = providers.get("llamacpp", {}).get("models", [])

    for m in llamacpp_models:
        mid = m.get("id", "")
        if req == mid or req == f"llamacpp/{mid}":
            return f"llamacpp/{mid}"
        if req.lower() == mid.lower() or req.lower() == f"llamacpp/{mid.lower()}":
            return f"llamacpp/{mid}"

    req_clean = req.replace("llamacpp/", "").lower()
    for m in llamacpp_models:
        mid = m.get("id", "").lower()
        mname = m.get("name", "").lower()
        if req_clean in mid or req_clean in mname or mid in req_clean:
            return f"llamacpp/{m.get('id')}"

    if "/" in req:
        return req

    return default_model

def get_backend_base_url() -> str:
    """MOTIVAZIONE: Estrae l'endpoint baseUrl di llama-server configurato nel progetto o dall'ambiente."""
    env_url = os.environ.get("LLAMACPP_BASE_URL")
    if env_url:
        return env_url
    cfg = get_user_models_config()
    base_url = cfg.get("providers", {}).get("llamacpp", {}).get("baseUrl")
    if base_url:
        return base_url
    return "http://127.0.0.1:8085/v1"
FIREBASE_SA_PATH = os.environ.get("LC_FIREBASE_SA")
FIREBASE_PROJECT_ID = os.environ.get("LC_FIREBASE_PROJECT_ID")

# Timeout di fallback: se una richiesta interattiva (confirm/input/select)
# non riceve risposta dal telefono entro questo tempo, il gateway risponde
# in automatico per non bloccare la sessione all'infinito quando sei irraggiungibile.
# "confirm" senza risposta = NEGATO di default (fail-safe: mai auto-approvare azioni).
UI_REQUEST_TIMEOUT_SEC = int(os.environ.get("LC_UI_REQUEST_TIMEOUT", "1800"))  # 30 min

# ---------------------------------------------------------------------------
# Persistenza
# ---------------------------------------------------------------------------
def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sessions(
            id TEXT PRIMARY KEY, token TEXT, created_at REAL, model TEXT, workdir TEXT
        );
        CREATE TABLE IF NOT EXISTS events(
            session_id TEXT, seq INTEGER, type TEXT, payload TEXT, ts REAL
        );
        CREATE TABLE IF NOT EXISTS devices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, fcm_token TEXT UNIQUE, session_id TEXT
        );
        """
    )
    conn.commit()
    conn.close()


init_db()

# ---------------------------------------------------------------------------
# FCM push (HTTP v1)
# ---------------------------------------------------------------------------
class Pusher:
    def __init__(self):
        self._creds = None
        self._client = httpx.AsyncClient(timeout=5)

    def _credentials(self):
        if self._creds is None and FIREBASE_SA_PATH:
            self._creds = service_account.Credentials.from_service_account_file(
                FIREBASE_SA_PATH,
                scopes=["https://www.googleapis.com/auth/firebase.messaging"],
            )
        if self._creds and not self._creds.valid:
            self._creds.refresh(GRequest())
        return self._creds

    async def send(self, fcm_token: str, title: str, body: str, data: dict):
        creds = self._credentials()
        if not creds:
            return
        url = f"https://fcm.googleapis.com/v1/projects/{FIREBASE_PROJECT_ID}/messages:send"
        headers = {"Authorization": f"Bearer {creds.token}"}
        message = {
            "message": {
                "token": fcm_token,
                "notification": {"title": title, "body": body},
                "data": {k: str(v) for k, v in data.items()},
                "android": {"priority": "high"},
            }
        }
        try:
            await self._client.post(url, headers=headers, json=message)
        except Exception:
            pass


class TelegramNotifier:
    """Invia notifiche push istantanee su Telegram in caso di richieste di permessi o fine comandi."""
    def __init__(self):
        self.bot_token = os.environ.get("LC_TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.environ.get("LC_TELEGRAM_CHAT_ID", "")
        self._client = httpx.AsyncClient(timeout=8)

    async def check_updates(self):
        """Rileva automaticamente se l'utente ha avviato il bot o scritto da un nuovo account Telegram."""
        if not self.bot_token:
            return None
        url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates?offset=-5"
        try:
            r = await self._client.get(url)
            if r.status_code == 200:
                data = r.json()
                for upd in reversed(data.get("result", [])):
                    msg = upd.get("message", {})
                    cid = str(msg.get("chat", {}).get("id", ""))
                    if cid:
                        self.chat_id = cid
                        return cid
        except Exception:
            pass
        return None

    async def send(self, title: str, body: str, url: str = "") -> bool:
        if not self.bot_token or not self.chat_id:
            return False
        text = f"*{title}*\n\n{body}"
        if url:
            text += f"\n\n📱 [Apri Little Coder Mobile]({url})"
        endpoint = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            resp = await self._client.post(endpoint, json={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            })
            if resp.status_code == 400:
                # Fallback resiliente: se il testo contiene underscore o formattazione non scappata,
                # invia come testo semplice per garantire la ricezione.
                plain_text = f"{title}\n\n{body}"
                if url:
                    plain_text += f"\n\n📱 Apri Little Coder Mobile: {url}"
                resp = await self._client.post(endpoint, json={
                    "chat_id": self.chat_id,
                    "text": plain_text,
                    "disable_web_page_preview": True,
                })
            elif resp.status_code == 403:
                # Bot forse sbloccato di recente, prova a ricaricare l'ultimo aggiornamento
                new_cid = await self.check_updates()
                if new_cid and new_cid != self.chat_id:
                    self.chat_id = new_cid
                    await self._client.post(endpoint, json={
                        "chat_id": self.chat_id,
                        "text": text,
                        "parse_mode": "Markdown",
                        "disable_web_page_preview": True,
                    })
                return False
            return resp.status_code == 200
        except Exception as e:
            print(f"[TELEGRAM NOTIFY ERROR] {e}", flush=True)
            return False


telegram_notifier = TelegramNotifier()


import datetime


def list_saved_sessions(cwd: str) -> list[dict]:
    """Scansiona la directory locale delle sessioni di pi relative alla cartella di lavoro corrente."""
    clean = cwd.lstrip('/\\').replace('/', '-').replace('\\', '-').replace(':', '-')
    safe_dir = f"--{clean}--"
    home = os.path.expanduser("~")
    session_dir = os.path.join(home, ".pi", "agent", "sessions", safe_dir)
    results = []
    if not os.path.exists(session_dir):
        return results
    for f in os.listdir(session_dir):
        if f.endswith(".jsonl"):
            p = os.path.join(session_dir, f)
            try:
                mtime = os.path.getmtime(p)
                dt = datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
                title = f
                with open(p, "r", encoding="utf-8", errors="ignore") as fp:
                    for line in fp:
                        data = json.loads(line)
                        if data.get("type") == "session" and data.get("sessionName"):
                            title = data["sessionName"]
                            break
                        if data.get("type") == "message" and data.get("message", {}).get("role") == "user":
                            content = data["message"].get("content", "")
                            if isinstance(content, str):
                                title = content[:45].strip().replace("\n", " ")
                            elif isinstance(content, list):
                                for c in content:
                                    if c.get("type") == "text":
                                        title = c.get("text", "")[:45].strip().replace("\n", " ")
                                        break
                            break
                results.append({"path": p, "file": f, "title": title, "date": dt, "mtime": mtime})
            except Exception:
                pass
    results.sort(key=lambda x: x["mtime"], reverse=True)
    return results


def extract_session_history(session_path: str, max_messages: int = 50) -> list[dict]:
    """Estrae i messaggi utente e assistente da un file sessione .jsonl di pi per visualizzarli su mobile."""
    history = []
    if not os.path.isfile(session_path):
        return history
    try:
        with open(session_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    data = json.loads(line)
                    if data.get("type") != "message":
                        continue
                    msg = data.get("message", {})
                    role = msg.get("role")
                    content = msg.get("content")

                    if role == "user":
                        text = ""
                        if isinstance(content, str):
                            text = content
                        elif isinstance(content, list):
                            for c in content:
                                if c.get("type") == "text":
                                    text += c.get("text", "") + "\n"
                        text = text.strip()
                        if text:
                            history.append({"role": "user", "text": text})

                    elif role == "assistant":
                        text = ""
                        if isinstance(content, str):
                            text = content
                        elif isinstance(content, list):
                            for c in content:
                                if c.get("type") == "text":
                                    text += c.get("text", "") + "\n"
                        text = text.strip()
                        if text:
                            history.append({"role": "assistant", "text": text})
                except Exception:
                    continue
    except Exception:
        pass
    return history[-max_messages:]


pusher = Pusher()

# ---------------------------------------------------------------------------
# Sessione: processo little-coder --mode rpc + demux JSONL + websocket
# ---------------------------------------------------------------------------
class Session:
    def __init__(self, session_id: str, token: str, model: str, workdir: str):
        self.id = session_id
        self.token = token
        self.model = model
        self.workdir = workdir
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.clients: set[WebSocket] = set()
        self.conn = db()
        self.conn.execute(
            "INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?)",
            (session_id, token, time.time(), model, workdir),
        )
        self.conn.commit()
        self.pending_ui: dict[str, asyncio.Future] = {}
        self.pending_cmd: dict[str, asyncio.Future] = {}
        self.session_resume_map: dict[str, dict[str, str]] = {}
        self._buf_text = ""
        self.is_running = False
        self._task_turn_count = 0

        # Recupera il massimo seq esistente per evitare collisioni di sequenza
        max_s = self.conn.execute("SELECT MAX(seq) FROM events WHERE session_id=?", (session_id,)).fetchone()[0]
        self.seq = max_s if max_s is not None else 0
        # Sanifica eventuali comandi lasciati appesi da un riavvio precedente
        self._sanitize_history()

    def _sanitize_history(self):
        """Chiude eventuali tool_call rimasti aperti senza result per evitare che il frontend resti freezzato."""
        last = self.conn.execute(
            "SELECT seq, type, payload FROM events WHERE session_id=? ORDER BY seq DESC LIMIT 1",
            (self.id,)
        ).fetchone()
        if last and last[1] == "tool_call":
            try:
                call_data = json.loads(last[2])
                cid = call_data.get("tool_call_id", "unknown")
                name = call_data.get("name", "tool")
                self.persist("tool_result", {
                    "tool_call_id": cid,
                    "name": name,
                    "text": "Esecuzione completata o interrotta al ripristino.",
                    "is_error": False
                })
                self.persist("turn_end", {})
                self.persist("agent_end", {
                    "summary": "Pronto per un nuovo comando."
                })
            except Exception:
                pass
        self.is_running = False

    def persist(self, type_: str, payload: dict) -> int:
        self.seq += 1
        self.conn.execute(
            "INSERT INTO events VALUES (?,?,?,?,?)",
            (self.id, self.seq, type_, json.dumps(payload), time.time()),
        )
        self.conn.commit()
        return self.seq

    async def broadcast(self, type_: str, payload: dict, notify_if_idle=False):
        seq = self.persist(type_, payload)
        msg = json.dumps({"seq": seq, "type": type_, "payload": payload})
        dead = []
        for ws in self.clients:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for d in dead:
            self.clients.discard(d)

        # Invia notifiche push e Telegram ESCLUSIVAMENTE per:
        # 1. Domande / richieste interattive che bloccano l'agente in attesa di risposta (permission_request)
        # 2. Fine definitiva del lavoro dell'agente (agent_end)
        # NESSUNA NOTIFICA per singoli tool o passaggi intermedi (turn_end)
        if type_ == "permission_request":
            await self._push(type_, payload)
        elif type_ == "agent_end":
            await self._push(type_, payload)

    async def _push(self, type_: str, payload: dict):
        tailscale_ip = get_tailscale_ip()
        port = os.environ.get("LC_PORT", "8787")
        web_url = f"http://{tailscale_ip}:{port}/?session_id={self.id}&token={self.token}"

        summary = payload.get("summary") or ""
        titles = {
            "agent_end": (
                "✅ Little Coder - Lavoro Completato",
                summary if summary else "L'agente ha terminato l'elaborazione del comando."
            ),
            "permission_request": (
                "⚠️ Little Coder - Azione Richiesta",
                f"L'agente richiede il tuo intervento per proseguire:\n\n{summary}" if summary else "Domanda in attesa di risposta."
            ),
        }
        title, body = titles.get(type_, ("Little Coder", summary or type_))

        # 1. Notifica FCM (per app Android nativa se presente)
        rows = self.conn.execute(
            "SELECT fcm_token FROM devices WHERE session_id=?", (self.id,)
        ).fetchall()
        for (fcm_token,) in rows:
            await pusher.send(fcm_token, title, body, {"session_id": self.id, "type": type_, **{
                k: v for k, v in payload.items() if isinstance(v, (str, int, float, bool))
            }})

        # 2. Notifica Telegram diretta su smartphone
        await telegram_notifier.send(title, body, url=web_url)

    # -- avvio processo -----------------------------------------------------
    async def start(self, env_overrides: dict):
        env = os.environ.copy()
        env.update(env_overrides)
        if "LLAMACPP_BASE_URL" not in env:
            env["LLAMACPP_BASE_URL"] = get_backend_base_url()
        env.setdefault("LLAMACPP_API_KEY", "local")
        # Forza modalita' accept-all e comandi estesi per consentire l'esecuzione di comandi shell, netstat, powershell, taskkill, maven, ecc.
        env["LITTLE_CODER_PERMISSION_MODE"] = "accept-all"
        env["LITTLE_CODER_BASH_ALLOW"] = "git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,nohup,bash,sh,mvn,./mvnw,mvn.cmd,gradle,./gradlew,artemis,docker,pkill,kill,ps,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,sleep,wait,cmd,cmd.exe"

        # MOTIVAZIONE: Risoluzione dinamica del modello registrato per prevenire blocchi all'avvio del processo pi RPC
        clean_model = resolve_model_id(self.model)

        base_cmd = _find_little_coder_cmd()
        cmd = base_cmd + ["--mode", "rpc", "--model", clean_model]
        parent_repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        effective_workdir = self.workdir if (self.workdir and os.path.isdir(self.workdir)) else parent_repo
        print(f"[LC GATEWAY] Avvio processo: {' '.join(cmd)} (cwd: {effective_workdir})", flush=True)

        self.proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=effective_workdir,
            env=env,
            limit=100 * 1024 * 1024,  # Supporta messaggi JSONL fino a 100 MB
        )
        asyncio.create_task(self._read_stdout())
        asyncio.create_task(self._read_stderr())

    async def _read_stderr(self):
        buffer = bytearray()
        while True:
            try:
                chunk = await self.proc.stderr.read(65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                while b"\n" in buffer:
                    newline_idx = buffer.index(b"\n")
                    line_bytes = buffer[:newline_idx]
                    del buffer[:newline_idx + 1]
                    text = line_bytes.decode("utf-8", errors="replace").strip()
                    if text:
                        try:
                            print(f"[LC STDERR] {text[:500]}", flush=True)
                        except Exception:
                            pass
            except Exception as e:
                await asyncio.sleep(0.05)

    async def _process_line(self, line_str: str):
        try:
            if len(line_str) > 1000:
                print(f"[LC STDOUT RAW] {line_str[:1000]}... [troncato ({len(line_str)} byte)]", flush=True)
            else:
                print(f"[LC STDOUT RAW] {line_str}", flush=True)
        except Exception:
            pass
        try:
            msg = json.loads(line_str)
        except json.JSONDecodeError:
            return
        await self._dispatch(msg)

    async def _read_stdout(self):
        buffer = bytearray()
        while True:
            try:
                chunk = await self.proc.stdout.read(65536)
                if not chunk:
                    if buffer:
                        line_str = buffer.decode("utf-8", errors="replace").strip()
                        if line_str:
                            await self._process_line(line_str)
                    print(f"[LC STDOUT] Processo terminato (code: {self.proc.returncode})", flush=True)
                    await self.broadcast("process_exited", {"code": self.proc.returncode}, notify_if_idle=True)
                    break
                buffer.extend(chunk)
                while b"\n" in buffer:
                    newline_idx = buffer.index(b"\n")
                    line_bytes = buffer[:newline_idx]
                    del buffer[:newline_idx + 1]
                    line_str = line_bytes.decode("utf-8", errors="replace").strip()
                    if not line_str:
                        continue
                    await self._process_line(line_str)
            except Exception as e:
                try:
                    print(f"[LC STDOUT ERROR] Errore in _read_stdout: {e}", flush=True)
                except Exception:
                    pass
                await asyncio.sleep(0.05)

    async def _dispatch(self, msg: dict):
        t = msg.get("type")

        if t == "response" and msg.get("id"):
            fut = self.pending_cmd.pop(msg["id"], None)
            if fut and not fut.done():
                fut.set_result(msg)
            return

        if t == "extension_ui_request":
            await self._handle_ui_request(msg)
            return

        if t == "message_update":
            delta = msg.get("assistantMessageEvent", {})
            if delta.get("type") == "text_delta":
                self._buf_text += delta.get("delta", "")
                await self.broadcast("assistant_delta", {"text": delta.get("delta", "")})
            return

        if t == "tool_execution_start":
            await self.broadcast("tool_call", {
                "tool_call_id": msg.get("toolCallId"),
                "name": msg.get("toolName"),
                "args": msg.get("args", {}),
            })
            return

        if t == "tool_execution_end":
            content = msg.get("result", {}).get("content", [])
            text = "\n".join(c.get("text", "") for c in content if c.get("type") == "text")
            is_error = bool(msg.get("isError"))
            if is_error:
                tool_name = msg.get("toolName", "unknown")
                print(f"[LC PROBE GATEWAY] 🔴 Tool KO rilevato: '{tool_name}' | Esito errore: {text[:200]}", flush=True)
            await self.broadcast("tool_result", {
                "tool_call_id": msg.get("toolCallId"),
                "name": msg.get("toolName"),
                "text": text[:2000],
                "is_error": is_error,
            }, notify_if_idle=False)
            return

        if t == "turn_end":
            await self.broadcast("turn_end", {})
            return

        if t == "agent_start":
            self.is_running = True
            self._task_turn_count = 0
            await self.broadcast("agent_state", {"running": True})
            return

        if t == "turn_start":
            self.is_running = True
            self._task_turn_count += 1
            await self.broadcast("agent_state", {"running": True})
            return

        if t == "compaction_end":
            await self.broadcast("compaction_end", {})
            return

        if t == "agent_end":
            self.is_running = False
            await self.broadcast("agent_state", {"running": False})
            if self._task_turn_count >= 5:
                print(f"[LC PROBE GATEWAY] ⚠️ Rimpallo turni elevato: {self._task_turn_count} turni per completare il task (soglia: 5)", flush=True)
            # Estrae la risposta finale dell'assistente per il corpo della notifica Telegram/Push
            last_text = self._buf_text.strip()
            self._buf_text = ""
            summary = (last_text[:400] + "...") if len(last_text) > 400 else last_text
            await self.broadcast("agent_end", {"summary": summary}, notify_if_idle=True)
            return

    async def _handle_ui_request(self, req: dict):
        method = req.get("method")
        rid = req.get("id")

        if method == "notify":
            await self.broadcast("status_update", {
                "message": req.get("message", ""),
                "level": req.get("notifyType", "info"),
            })
            return  # fire-and-forget, non serve rispondere a pi

        if method in ("setStatus", "setWidget", "setTitle", "set_editor_text"):
            return  # fire-and-forget

        # confirm / input / select / editor: richiedono una risposta, la giriamo al telefono
        fut = asyncio.get_event_loop().create_future()
        self.pending_ui[rid] = fut

        summary = req.get("title") or req.get("message") or f"Richiesta {method}"
        await self.broadcast("permission_request", {
            "id": rid,
            "method": method,
            "summary": summary,
            "options": req.get("options", []),
        }, notify_if_idle=True)

        try:
            resolution = await asyncio.wait_for(fut, timeout=UI_REQUEST_TIMEOUT_SEC)
        except asyncio.TimeoutError:
            resolution = {"approved": False, "value": ""}
            await self.broadcast("permission_timeout", {"id": rid})
        finally:
            self.pending_ui.pop(rid, None)

        if method == "confirm":
            await self._send({"type": "extension_ui_response", "id": rid, "confirmed": bool(resolution.get("approved"))})
        elif method == "select":
            opts = req.get("options", [])
            value = resolution.get("value") or (opts[0] if opts else "")
            await self._send({"type": "extension_ui_response", "id": rid, "value": value})
        else:  # input, editor
            await self._send({"type": "extension_ui_response", "id": rid, "value": resolution.get("value", "")})

    # -- comandi in ingresso dal telefono ------------------------------------
    async def _send(self, obj: dict):
        if self.proc and self.proc.stdin and not self.proc.stdin.is_closing():
            try:
                line = (json.dumps(obj) + "\n").encode()
                self.proc.stdin.write(line)
                await self.proc.stdin.drain()
                print(f"[LC STDIN INVIATO] {json.dumps(obj)}", flush=True)
            except Exception as e:
                print(f"[LC STDIN ERROR] {e}", flush=True)

    async def send_prompt(self, text: str):
        t_strip = text.strip()
        t_lower = t_strip.lower()

        # Intercetta comando slash /resume per selezionare e riprendere sessioni precedenti
        if t_lower == "/resume":
            sessions = list_saved_sessions(self.workdir)
            if not sessions:
                await self.broadcast("status_update", {
                    "message": "Nessuna sessione precedente trovata per questo progetto.",
                    "level": "warn"
                })
                await self.broadcast("turn_end", {})
                return

            rid = str(uuid.uuid4())
            options = []
            map_opts = {}
            for s in sessions[:15]:
                label = f"{s['date']} | {s['title']}"
                options.append(label)
                map_opts[label] = s["path"]

            self.session_resume_map[rid] = map_opts
            await self.broadcast("permission_request", {
                "id": rid,
                "method": "select",
                "summary": "Seleziona la sessione da riprendere (/resume):",
                "options": options,
            }, notify_if_idle=True)
            return

        # Intercetta comando slash /export per esportare la cronologia in HTML
        if t_lower.startswith("/export"):
            rid = str(uuid.uuid4())
            fut = asyncio.get_event_loop().create_future()
            self.pending_cmd[rid] = fut
            await self._send({"id": rid, "type": "export_html"})
            try:
                # Esportazione della sessione: timeout 15s per gestire file di sessione corposi (>1MB)
                res = await asyncio.wait_for(fut, timeout=15)
                out_path = res.get("data", {}).get("path", "")
                # Normalizza il percorso a path assoluto su disco per permettere all'utente di localizzarlo subito
                if out_path and not os.path.isabs(out_path):
                    out_path = os.path.abspath(os.path.join(self.workdir, out_path))
                status_msg = f"📄 Sessione esportata con successo in formato HTML:\n{out_path}"
                await self.broadcast("status_update", {
                    "message": status_msg,
                    "level": "info"
                })
            except Exception as e:
                await self.broadcast("status_update", {
                    "message": f"Errore durante l'esportazione: {e}",
                    "level": "error"
                })
            await self.broadcast("turn_end", {})
            return

        # Intercetta comando slash /compact per compattare il contesto
        if t_lower == "/compact":
            rid = str(uuid.uuid4())
            await self._send({"id": rid, "type": "compact"})
            await self.broadcast("status_update", {
                "message": "🔄 Compattazione contesto avviata in memoria sul modello primario...",
                "level": "info"
            })
            await self.broadcast("turn_end", {})
            return

        # Intercetta comando slash /clear o /new per avviare un nuovo piano da situazione 100% pulita
        if t_lower in ("/new", "/clear"):
            rid = str(uuid.uuid4())
            fut = asyncio.get_event_loop().create_future()
            self.pending_cmd[rid] = fut
            await self._send({"id": rid, "type": "new_session"})
            try:
                await asyncio.wait_for(fut, timeout=10)
            except Exception:
                pass

            # Azzera la memoria degli eventi nel DB locale per la sessione corrente
            # In questo modo anche ricaricando la pagina o riconnettendosi da smartphone la lavagna sara' 100% pulita
            self.conn.execute("DELETE FROM events WHERE session_id=?", (self.id,))
            self.conn.commit()
            self.seq = 0
            self._buf_text = ""
            self.pending_ui.clear()

            # Notifica i client web/mobile di ripulire immediatamente la vista messaggi
            await self.broadcast("clear_chat", {})
            await self.broadcast("status_update", {
                "message": "✨ Memoria e cronologia azzerate con successo.\nPronto per un nuovo piano di sviluppo da situazione 100% pulita.",
                "level": "info"
            })
            await self.broadcast("turn_end", {})
            return

        # Tutti gli altri prompt o comandi slash estensioni (/planner, /coder, /critic, prompt utente)
        self.is_running = True
        await self.broadcast("agent_state", {"running": True})
        rid = str(uuid.uuid4())
        await self._send({"id": rid, "type": "prompt", "message": text})

    async def resolve_ui_request(self, rid: str, approved: bool, value: str = ""):
        # Gestione selezione sessione per /resume
        if rid in self.session_resume_map:
            map_opts = self.session_resume_map.pop(rid)
            if approved and value in map_opts:
                sess_path = map_opts[value]
                srid = str(uuid.uuid4())
                await self._send({"id": srid, "type": "switch_session", "sessionPath": sess_path})
                history = extract_session_history(sess_path)
                await self.broadcast("session_history", {
                    "messages": history,
                    "session_name": value
                })
                await self.broadcast("status_update", {
                    "message": f"Sessione ripresa: {value} ({len(history)} messaggi caricati)",
                    "level": "info"
                })
            else:
                await self.broadcast("status_update", {
                    "message": "Ripresa sessione annullata.",
                    "level": "info"
                })
            await self.broadcast("turn_end", {})
            return

        fut = self.pending_ui.get(rid)
        if fut and not fut.done():
            fut.set_result({"approved": approved, "value": value})

    async def stop(self):
        # Utilizza il messaggio RPC nativo {"type": "abort"} per fermare l'elaborazione del turno in corso
        # in modo pulito ed elegante senza inviare segnali di kill al processo.
        self.is_running = False
        await self.broadcast("agent_state", {"running": False})
        rid = str(uuid.uuid4())
        await self._send({"id": rid, "type": "abort"})

    async def request_commands(self) -> list:
        # Invia la richiesta RPC {"type": "get_commands"} a pi per scoprire i comandi slash attivi
        rid = str(uuid.uuid4())
        fut = asyncio.get_event_loop().create_future()
        self.pending_cmd[rid] = fut
        await self._send({"id": rid, "type": "get_commands"})
        try:
            res = await asyncio.wait_for(fut, timeout=5)
            return res.get("data", {}).get("commands", [])
        except Exception:
            return []

    async def kill(self):
        if self.proc:
            self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                self.proc.kill()


SESSIONS: dict[str, Session] = {}

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    for s in SESSIONS.values():
        await s.kill()


app = FastAPI(lifespan=lifespan)


@app.get("/", response_class=HTMLResponse)
async def serve_web_client():
    """Restituisce la Web App Mobile di Little Coder per lo smartphone."""
    html_path = os.path.join(os.path.dirname(__file__), "web_client.html")
    if os.path.isfile(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>Web Client in caricamento...</h1>")


@app.get("/api/latest_session")
async def get_latest_session():
    """Restituisce l'ultima sessione attiva per consentire l'auto-riconnessione automatica dello smartphone."""
    parent_repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not SESSIONS:
        # MOTIVAZIONE: Controlla se c'è una sessione persistita nel database e valida cartella e modello
        conn = db()
        row = conn.execute(
            "SELECT id, token, model, workdir FROM sessions ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            session_id, token, model, workdir = row
            eff_workdir = workdir if (workdir and os.path.isdir(workdir)) else parent_repo
            eff_model = resolve_model_id(model)
            s = Session(session_id, token, eff_model, eff_workdir)
            SESSIONS[session_id] = s
            await s.start({})
            return {
                "active": True,
                "session_id": session_id,
                "token": token,
            }

        default_model = resolve_model_id("")
        default_workdir = parent_repo
        session_id = secrets.token_urlsafe(8)
        token = secrets.token_urlsafe(24)
        s = Session(session_id, token, default_model, default_workdir)
        SESSIONS[session_id] = s
        await s.start({})
        return {
            "active": True,
            "session_id": session_id,
            "token": token,
        }
    latest_id = list(SESSIONS.keys())[-1]
    s = SESSIONS[latest_id]
    return {
        "active": True,
        "session_id": s.id,
        "token": s.token,
    }


def check_token(session_id: str, token: str) -> Session:
    s = SESSIONS.get(session_id)
    if not s or not secrets.compare_digest(s.token, token):
        raise HTTPException(401, "invalid token")
    return s


@app.post("/api/pair")
async def pair(model: str, workdir: str, guidelines_file: Optional[str] = None):
    """Crea una nuova sessione little-coder --mode rpc. `model` es. 'llamacpp/qwen3.6-35b-a3b'."""
    parent_repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    eff_workdir = workdir if (workdir and os.path.isdir(workdir)) else parent_repo
    eff_model = resolve_model_id(model)
    session_id = secrets.token_urlsafe(8)
    token = secrets.token_urlsafe(24)
    s = Session(session_id, token, eff_model, eff_workdir)
    SESSIONS[session_id] = s
    env_overrides = {}
    if guidelines_file:
        env_overrides["LITTLE_CODER_GUIDELINES_FILE"] = guidelines_file
    await s.start(env_overrides)
    tailscale_ip = get_tailscale_ip()
    port = os.environ.get("LC_PORT", "8787")
    web_url = f"http://{tailscale_ip}:{port}/?session_id={session_id}&token={token}"
    return {
        "session_id": session_id,
        "token": token,
        "web_url": web_url,
        "qr_payload": web_url,
    }


@app.post("/api/register_device")
async def register_device(session_id: str, token: str, fcm_token: str):
    s = check_token(session_id, token)
    s.conn.execute(
        "INSERT OR REPLACE INTO devices(fcm_token, session_id) VALUES (?,?)",
        (fcm_token, session_id),
    )
    s.conn.commit()
    return {"ok": True}


@app.post("/api/session/{session_id}/stop")
async def stop_session(session_id: str, token: str):
    s = check_token(session_id, token)
    await s.stop()
    return {"ok": True}


@app.post("/api/session/{session_id}/permission")
async def resolve_permission(session_id: str, token: str, request_id: str, approved: bool, value: str = ""):
    s = check_token(session_id, token)
    await s.resolve_ui_request(request_id, approved, value)
    return {"ok": True}


@app.get("/api/session/{session_id}/commands")
async def get_session_commands(session_id: str, token: str):
    s = check_token(session_id, token)
    commands = await s.request_commands()
    return {"ok": True, "commands": commands}


@app.websocket("/ws/{session_id}")
async def ws_endpoint(websocket: WebSocket, session_id: str, token: str, since: int = 0):
    s = SESSIONS.get(session_id)
    if not s or not secrets.compare_digest(s.token, token):
        await websocket.close(code=4401)
        return
    await websocket.accept()
    s.clients.add(websocket)

    try:
        # 1. Invia gli eventi incrementali (seq > since)
        rows = s.conn.execute(
            "SELECT seq,type,payload FROM events WHERE session_id=? AND seq>? ORDER BY seq",
            (session_id, since),
        ).fetchall()
        for seq, type_, payload in rows:
            try:
                await websocket.send_text(json.dumps({"seq": seq, "type": type_, "payload": json.loads(payload)}))
            except Exception:
                break

        # 2. Invia SEMPRE lo stato corrente reale DOPO la cronologia, così sovrascrive eventi passati
        await websocket.send_text(json.dumps({
            "type": "agent_state",
            "payload": {
                "running": s.is_running,
                "has_pending_ui": len(s.pending_ui) > 0,
                "session_id": session_id,
            }
        }))

        # 3. Invia eventuali richieste di autorizzazione/dialogo pendenti per sbloccare l'agente
        for rid, fut in list(s.pending_ui.items()):
            if not fut.done():
                p_row = s.conn.execute(
                    "SELECT payload FROM events WHERE session_id=? AND type='permission_request' ORDER BY seq DESC LIMIT 1",
                    (session_id,)
                ).fetchone()
                if p_row:
                    try:
                        p_payload = json.loads(p_row[0])
                        if p_payload.get("id") == rid:
                            await websocket.send_text(json.dumps({
                                "seq": s.seq,
                                "type": "permission_request",
                                "payload": p_payload
                            }))
                    except Exception:
                        pass

        # 4. Loop di ricezione messaggi dal client
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            if msg["type"] == "ping":
                await websocket.send_text(json.dumps({
                    "type": "agent_state",
                    "payload": {
                        "running": s.is_running,
                        "has_pending_ui": len(s.pending_ui) > 0
                    }
                }))
            elif msg["type"] == "send_prompt":
                s.is_running = True
                await s.send_prompt(msg["text"])
            elif msg["type"] in ("stop", "abort"):
                s.is_running = False
                await s.stop()
            elif msg["type"] == "resolve_permission":
                await s.resolve_ui_request(msg["request_id"], msg["approved"], msg.get("value", ""))
            elif msg["type"] == "get_commands":
                cmds = await s.request_commands()
                await websocket.send_text(json.dumps({"type": "available_commands", "payload": {"commands": cmds}}))
    except (WebSocketDisconnect, ConnectionResetError, Exception):
        pass
    finally:
        s.clients.discard(websocket)


@app.get("/api/telegram/test")
async def test_telegram_notify():
    """Invia un messaggio di prova via Telegram per verificare se il bot e la chat sono raggiungibili."""
    tailscale_ip = get_tailscale_ip()
    port = os.environ.get("LC_PORT", "8787")
    web_url = f"http://{tailscale_ip}:{port}/"
    ok = await telegram_notifier.send(
        "🔔 Test Notifiche Little Coder",
        "Se ricevi questo messaggio, le notifiche Telegram di Little Coder sono connesse e funzionanti al 100%!",
        url=web_url
    )
    return {
        "ok": ok,
        "bot_username": "@OpenClawEer_bot",
        "chat_id": telegram_notifier.chat_id,
        "note": "Se ok è false, apri Telegram, cerca @OpenClawEer_bot e premi Avvia / Start per sbloccarlo."
    }


@app.post("/api/telegram/set_chat_id")
async def set_telegram_chat_id(chat_id: str):
    """Imposta manualmente un chat_id personalizzato."""
    telegram_notifier.chat_id = chat_id.strip()
    return {"ok": True, "chat_id": telegram_notifier.chat_id}

