import urllib.request
import json
import sys

def test_inference(url, name, prompt):
    payload = json.dumps({
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 40,
        "temperature": 0.2
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            msg = data["choices"][0]["message"]
            content = msg.get("content", "")
            reasoning = msg.get("reasoning_content", "")
            ans = content or f"[Thinking: {reasoning[:60]}...]" if (content or reasoning) else "[Risposta vuota ma HTTP 200 OK]"
            print(f"✅ [{name}] Risposta:\n   \"{ans}\"")
            return True
    except Exception as e:
        print(f"❌ [{name}] ERRORE: {e}")
        return False

if __name__ == "__main__":
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    mode = "LOCALE" if host in ("127.0.0.1", "localhost") else "REMOTA"
    print(f"=== TEST INFERENZA {mode} ({host}) ===")
    ok1 = test_inference(f"http://{host}:8085/v1/chat/completions", f"Qwen 3.8 27B + MTP (:8085)", "Rispondi sinteticamente: confermi che sei operativo?")
    ok2 = test_inference(f"http://{host}:8090/v1/chat/completions", f"Qwen 3.5 2B Compattatore (:8090)", "Rispondi sinteticamente: confermi la memoria attiva?")
    if ok1 and ok2:
        print(f"🎉 TEST {mode} COMPLETATO CON SUCCESSO!")
    else:
        sys.exit(1)
