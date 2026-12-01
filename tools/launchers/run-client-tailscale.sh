#!/usr/bin/env bash
# ==============================================================================
# run-client-tailscale.sh
# Esegue Little-Coder sul PC Client (di lavoro) delegando l'inferenza LLM
# al Server remoto GPU tramite connessione sicura Tailscale.
# Supporta la selezione e l'avvio remoto del modello desiderato sul server!
# ==============================================================================
set -e

SERVER_IP="${1:-YOUR_TAILSCALE_IP}"
MODEL_TARGET="${2:-}"
WORK_DIR="${3:-$(pwd)}"

# Se il secondo parametro è una cartella esistente e non un modello, usalo come cartella
if [ -d "$MODEL_TARGET" ]; then
    WORK_DIR="$MODEL_TARGET"
    MODEL_TARGET=""
fi

MGR_PORT=8082
LLM_PORT="${LLM_PORT:-8085}"
MGR_URL="http://${SERVER_IP}:${MGR_PORT}/api"
CONFIG_FILE="$HOME/.config/little-coder/models.json"

echo "======================================================================"
echo " 🌐 LITTLE-CODER — CLIENT REMOTO VIA TAILSCALE"
echo "======================================================================"
echo "🔗 Server Target  : $SERVER_IP (API: $MGR_PORT | Default LLM Port: $LLM_PORT)"
echo "📁 Cartella Lavoro: $WORK_DIR"
echo "----------------------------------------------------------------------"

SERVER_TOKEN="${LITTLE_CODER_SERVER_TOKEN:-}"
if [ -z "$SERVER_TOKEN" ] && [ -f "$HOME/.config/little-coder/server.token" ]; then
    SERVER_TOKEN="$(cat "$HOME/.config/little-coder/server.token" | tr -d ' \r\n')"
fi
AUTH_HEADERS=()
if [ -n "$SERVER_TOKEN" ]; then
    AUTH_HEADERS=(-H "Authorization: Bearer $SERVER_TOKEN" -H "X-Manager-Token: $SERVER_TOKEN")
fi

# 1. Se è stato richiesto un modello specifico, chiedi al server manager di avviarlo
if [ -n "$MODEL_TARGET" ]; then
    echo "🔄 Richiesta avvio/cambio modello '$MODEL_TARGET' sul server GPU..."
    RESP=$(curl -s "${AUTH_HEADERS[@]}" -X POST "$MGR_URL/start-model" \
        -H "Content-Type: application/json" \
        -d "{\"model_name\": \"$MODEL_TARGET\", \"port\": $LLM_PORT, \"ctx\": 64000, \"out\": 8192}" \
        --connect-timeout 5 --max-time 120 || echo '{"error": "connessione fallita"}')
    
    STATUS=$(echo "$RESP" | jq -r '.status // empty' 2>/dev/null || echo "")
    if [ "$STATUS" = "ready" ]; then
        ACTIVE_MODEL_NAME=$(echo "$RESP" | jq -r '.model_name')
        MODEL_ID=$(echo "$RESP" | jq -r '.model_id')
        REUSED=$(echo "$RESP" | jq -r '.reused')
        if [ "$REUSED" = "true" ]; then
            echo "✔ Modello '$ACTIVE_MODEL_NAME' già pronto in VRAM sul server!"
        else
            echo "✔ Modello '$ACTIVE_MODEL_NAME' caricato con successo sulla GPU!"
        fi
    else
        ERR=$(echo "$RESP" | jq -r '.error // "Errore sconosciuto"')
        echo "⚠️  Attenzione durante il cambio modello sul server: $ERR"
        echo "   Tentativo di connessione all'endpoint attivo esistente..."
    fi
fi

# 2. Verifica connettività verso il server LLM (prova 8080, 8085 poi 8081)
FOUND_PORT=""
for P in "$LLM_PORT" 8080 8085 8081; do
    TEST_URL="http://${SERVER_IP}:${P}/v1"
    echo "⏳ Verifica connessione a $TEST_URL/models..."
    HTTP_STATUS=$(curl -s -o /tmp/tailscale_models.json -w "%{http_code}" "$TEST_URL/models" --connect-timeout 3 || echo "000")
    if [ "$HTTP_STATUS" = "200" ]; then
        FOUND_PORT="$P"
        LLM_PORT="$P"
        BASE_URL="$TEST_URL"
        break
    fi
done

if [ -z "$FOUND_PORT" ]; then
    echo "❌ Errore: Impossibile contattare il server LLM su http://${SERVER_IP}:8085 o :8081."
    echo "   Assicurati che:"
    echo "   1. Tailscale sia attivo su entrambi i PC ('tailscale status')"
    echo "   2. Il server llama.cpp sia in esecuzione sul server GPU sulla porta 8085 o 8081"
    echo "   (Puoi anche richiedere l'avvio con: little-coder-client $SERVER_IP [nome_modello])"
    exit 1
fi

echo "✔ Connessione al server GPU stabilita con successo su porta $LLM_PORT!"

# 3. Estrai o conferma il modello attivo
if [ -z "$MODEL_ID" ]; then
    ACTIVE_MODEL_NAME=$(node -e '
        try {
            const fs = require("fs");
            const data = JSON.parse(fs.readFileSync("/tmp/tailscale_models.json", "utf8"));
            const model = (data.data && data.data[0] && (data.data[0].id || data.data[0].name)) || "gemma-4-e4b-uncensored-hauhaucs-aggressive-q6-k-p";
            console.log(model);
        } catch(e) {
            console.log("gemma-4-e4b-uncensored-hauhaucs-aggressive-q6-k-p");
        }
    ' 2>/dev/null || echo "gemma-4-e4b-uncensored-hauhaucs-aggressive-q6-k-p")

    MODEL_ID=$(echo "$ACTIVE_MODEL_NAME" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g' | sed 's/--*/-/g' | sed 's/^-//;s/-$//')
fi
echo "🧠 Modello attivo per la sessione: $MODEL_ID"

# 4. Configura models.json locale per puntare al server Tailscale
mkdir -p "$(dirname "$CONFIG_FILE")"
node -e '
    const fs = require("fs");
    const cfgPath = process.argv[1];
    const baseUrl = process.argv[2];
    const modelId = process.argv[3];
    const modelName = process.argv[4];

    let cfg = {};
    if (fs.existsSync(cfgPath)) {
        try { cfg = JSON.parse(fs.readFileSync(cfgPath, "utf8")); } catch(e) {}
    }
    cfg.providers = cfg.providers || {};
    cfg.providers.llamacpp = {
        api: "openai-completions",
        baseUrl: baseUrl,
        apiKey: "local"
    };
    cfg.providers.llamacpp.models = cfg.providers.llamacpp.models || [];
    
    const entry = {
        id: modelId,
        name: modelName,
        reasoning: true,
        input: ["text"],
        contextWindow: 64000,
        maxTokens: 8192,
        cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }
    };

    const idx = cfg.providers.llamacpp.models.findIndex(m => m.id === modelId);
    if (idx >= 0) {
        cfg.providers.llamacpp.models[idx] = entry;
    } else {
        cfg.providers.llamacpp.models.push(entry);
    }
    cfg.default = `llamacpp/${modelId}`;

    fs.writeFileSync(cfgPath, JSON.stringify(cfg, null, 2) + "\n");
' "$CONFIG_FILE" "$BASE_URL" "$MODEL_ID" "$ACTIVE_MODEL_NAME"

echo "✔ File $CONFIG_FILE configurato per il server remoto."

# 5. Imposta variabili d'ambiente per il client
export LLAMACPP_BASE_URL="$BASE_URL"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,nohup,sleep,pkill,kill,cmd,cmd.exe,mvn,mvn.cmd,./mvnw,gradle,./gradlew"

echo "======================================================================"
echo " 🚀 Avvio Little-Coder Trio Workflow su: $WORK_DIR"
echo "======================================================================"

cd "$WORK_DIR"
exec little-coder --model "llamacpp/$MODEL_ID" --approve
