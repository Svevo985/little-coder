"""
Script di utilità per creare una nuova sessione sul Gateway e generare il QR Code di Pairing.
Uso: python pair_session.py [modello] [workdir]
Es:  python pair_session.py llamacpp/qwen3.6-35b-a3b "C:\\percorso\\progetto"
"""
import sys
import os
import json
import httpx

def main():
    host = os.environ.get("LC_TAILSCALE_IP", "127.0.0.1")
    port = os.environ.get("LC_PORT", "8787")
    
    model = sys.argv[1] if len(sys.argv) > 1 else "llamacpp/qwen3.6-35b-a3b"
    workdir = sys.argv[2] if len(sys.argv) > 2 else os.path.dirname(os.path.abspath(__file__))

    url = f"http://{host}:{port}/api/pair?model={model}&workdir={workdir}"
    
    print(f"Richiesta creazione sessione a: {url} ...")
    try:
        resp = httpx.post(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"❌ Errore durante il pairing col gateway: {e}")
        print("Assicurati che gateway_main.py sia in esecuzione (start_gateway.bat).")
        sys.exit(1)

    qr_payload = data["qr_payload"]
    session_id = data["session_id"]
    
    print("\n" + "="*60)
    print(f"✅ SESSIONE CREATA CON SUCCESSO! (ID: {session_id})")
    print("="*60)
    print("Payload QR Code per l'app Android Little Coder Remote:\n")
    print(qr_payload)
    print("\nInquadra il seguente QR code con l'app sul telefono Android:")
    print("-" * 60)
    
    try:
        import qrcode
        qr = qrcode.QRCode()
        qr.add_data(qr_payload)
        qr.print_ascii(invert=True)
    except ImportError:
        print("(Installa 'pip install qrcode' per la resa grafica del QR code in terminale)")
        print(f"Payload JSON da inquadrare / incollare: {qr_payload}")

if __name__ == "__main__":
    main()
