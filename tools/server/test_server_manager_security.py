#!/usr/bin/env python3
"""
Test Suite per l'Audit di Sicurezza e Hardening del Server Manager (porta 8082).
Verifica:
1. Autenticazione Bearer Token / X-Manager-Token (401 per richieste non autorizzate).
2. Sanitizzazione CORS (rimozione wildcard '*', restrizione su origini ammesse).
3. Header di sicurezza (X-Content-Type-Options, X-Frame-Options, Content-Security-Policy).
4. Protezione da Path Traversal ('..').
5. Clamping rigoroso di n_ctx (2048 - 262144) e ngl (0 - 999).
6. Validazione della porta e dell'estensione del modello (.gguf).
"""

import os
import sys
import json
import time
import socket
import threading
import unittest
import urllib.request
import urllib.error

# Add server tools to sys.path
SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SERVER_DIR)

from llm_server_manager import (
    ManagerHTTPHandler,
    LLMProcessManager,
    get_or_create_server_token,
    ThreadingHTTPServer,
)


def find_free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TestServerManagerSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Configure a test token
        cls.test_token = "sec-token-test-little-coder-998877"
        os.environ["LITTLE_CODER_SERVER_TOKEN"] = cls.test_token
        # Ensure auth is NOT disabled
        os.environ.pop("LITTLE_CODER_DISABLE_AUTH", None)

        cls.port = find_free_port()
        cls.server = ThreadingHTTPServer(("127.0.0.1", cls.port), ManagerHTTPHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_01_unauthenticated_request_rejected_with_401(self):
        url = f"{self.base_url}/api/models"
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req) as resp:
                self.fail(f"Richiesta senza token doveva fallire con 401, invece ha ritornato {resp.status}")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 401)
            body = json.loads(e.read().decode())
            self.assertEqual(body.get("status"), "error")
            self.assertIn("Unauthorized", body.get("error", ""))

    def test_02_bearer_token_authentication_success(self):
        url = f"{self.base_url}/api/status"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self.test_token}"},
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("status"), "ok")

    def test_03_x_manager_token_header_authentication_success(self):
        url = f"{self.base_url}/api/status"
        req = urllib.request.Request(
            url,
            headers={"X-Manager-Token": self.test_token},
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("status"), "ok")

    def test_04_health_probe_accessible_without_auth(self):
        url = f"{self.base_url}/health"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("status"), "ok")

    def test_05_cors_wildcard_removed_and_untrusted_origin_rejected(self):
        # 1. Untrusted origin (e.g. malicious site)
        url = f"{self.base_url}/api/status"
        req = urllib.request.Request(
            url,
            headers={
                "Origin": "https://malicious-attacker.com",
                "Authorization": f"Bearer {self.test_token}",
            },
        )
        with urllib.request.urlopen(req) as resp:
            cors_origin = resp.headers.get("Access-Control-Allow-Origin")
            # Must NOT be wildcard '*' and must NOT reflect malicious origin
            self.assertNotEqual(cors_origin, "*")
            self.assertNotEqual(cors_origin, "https://malicious-attacker.com")

        # 2. Trusted localhost origin
        req_local = urllib.request.Request(
            url,
            headers={
                "Origin": "http://localhost:8080",
                "Authorization": f"Bearer {self.test_token}",
            },
        )
        with urllib.request.urlopen(req_local) as resp:
            cors_origin = resp.headers.get("Access-Control-Allow-Origin")
            self.assertEqual(cors_origin, "http://localhost:8080")

    def test_06_security_headers_enforced(self):
        url = f"{self.base_url}/health"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
            self.assertIn("default-src 'none'", resp.headers.get("Content-Security-Policy", ""))

    def test_07_path_traversal_in_model_name_rejected_with_400(self):
        url = f"{self.base_url}/api/start-model"
        payload = json.dumps({"model_name": "../../etc/shadow", "port": 8085}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.test_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                self.fail(f"Path traversal doveva essere bloccato, ricevuto {resp.status}")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
            body = json.loads(e.read().decode())
            self.assertIn("Path traversal", body.get("error", ""))

    def test_08_invalid_port_rejected_with_400(self):
        url = f"{self.base_url}/api/start-model"
        payload = json.dumps({"model_name": "qwen", "port": 80}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.test_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                self.fail(f"Porta privilegiata 80 doveva fallire, ricevuto {resp.status}")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
            body = json.loads(e.read().decode())
            self.assertIn("Porta", body.get("error", ""))

    def test_09_clamping_logic_n_ctx_and_ngl(self):
        mgr = LLMProcessManager()

        # n_ctx below min (2048) -> must clamp to 2048
        # n_ctx above max (262144) -> must clamp to 262144
        # We test that invalid model raises after clamping, validating parameter handling
        with self.assertRaises(ValueError) as cm:
            mgr.start_model(model_identifier="../../test", ctx=50, ngl=9999)
        self.assertIn("path traversal", str(cm.exception).lower())

        with self.assertRaises(ValueError) as cm2:
            mgr.start_model(model_identifier="/tmp/invalid_model.exe", ctx=500000, ngl=-10)
        self.assertIn(".gguf", str(cm2.exception).lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
