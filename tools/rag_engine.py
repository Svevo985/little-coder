#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Motore RAG Ibrido Locale (BM25 Full-Text + Embedding Semantico Multilingue)
per Little-Coder e Progetto GESTIM.

POTENZIAMENTI ARCHITETTURALI:
1. Estrazione primaria tramite Microsoft MarkItDown (converte DOCX con tabelle, PDF,
   XLSX, PPTX, HTML in Markdown strutturato pulito) + fallback completi su PyMuPDF,
   pypdf, python-docx (inclusa estrazione tabelle Word), openpyxl e OCR.
2. Ricerca Ibrida (BM25 SQLite FTS5 + Dense Embeddings + Reciprocal Rank Fusion RRF).
3. Post-processing intelligente tramite Worker LLM su :8090 (Qwen 3.5 2B):
   - format_mode="mermaid": sintetizza flussi operativi, chiamate tra microservizi
     e macchine a stati in diagrammi Mermaid compatti ad altissima densità relazionale.
   - format_mode="table": sintetizza regole di validazione, campi DTO e tabelle DB
     in tabelle Markdown dense senza perdita di identificatori tecnici.
   - format_mode="auto": sceglie automaticamente tra Mermaid e Tabella in base ai chunk.
"""

import os
import sys
import json
import sqlite3
import re
import time
import argparse
import warnings
import urllib.request
from typing import List, Dict, Any, Optional

warnings.filterwarnings("ignore")
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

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

MODULE_KEYWORDS = {
    "ms-intervento": ["intervento", "interventi", "pmp", "canone", "extra-canone", "rfx01", "rfx02", "rfx04", "ms02278"],
    "ms-congruita": ["congruita", "cgte", "prezziario", "rfx05", "ms02284"],
    "ms-verifiche": ["verifiche", "campionat", "verbale", "ctre", "allegato b", "rfx03", "rfx06", "ms02327"],
    "ms-acl": ["acl", "gimmi", "anagrafica", "rfx08", "ms02282"],
    "ms-documentale": ["documentale", "allegati", "upload", "streaming", "rfx09", "ms02279"],
    "ms-monitoraggio": ["monitoraggio", "sla", "penali", "rfx07", "ms02290"],
    "ms-selfreporting": ["selfreporting", "autodichiarazione", "ms02291"],
    "ms-notificheoper": ["notifiche", "bacheca", "messaggi", "pec", "icona", "rfx10", "ms02293"],
    "ms-orchestratore": ["orchestratore", "router", "sse", "ms02276"],
    "oracle-dba": ["oracle", "dba", "tabella", "tabelle", "schema", "tablespace", "sequenza", "ddl", "sql"],
    "frontend": ["gestimportal", "gestimnet", "wa04780", "wa04781", "angular", "sirio"],
}

_MARKITDOWN_INSTANCE = None
_MARKITDOWN_CHECKED = False


def _get_markitdown():
    global _MARKITDOWN_INSTANCE, _MARKITDOWN_CHECKED
    if not _MARKITDOWN_CHECKED:
        _MARKITDOWN_CHECKED = True
        try:
            from markitdown import MarkItDown
            _MARKITDOWN_INSTANCE = MarkItDown()
        except Exception:
            _MARKITDOWN_INSTANCE = None
    return _MARKITDOWN_INSTANCE


def detect_module(filename: str, path: str = "") -> str:
    """Rileva automaticamente il microservizio/dominio dai nomi dei file o cartelle."""
    combined = f"{filename} {path}".lower()
    for mod, keys in MODULE_KEYWORDS.items():
        if any(k in combined for k in keys):
            return mod
    return "generale"


def extract_file_text(file_path: str) -> str:
    """
    Estrae il testo strutturato in Markdown da documenti binari o testuali.
    Usa Microsoft MarkItDown come estrattore primario per documenti Office/PDF/HTML,
    mantenendo fallback deterministici completi (incluse tabelle Word) se assente.
    """
    if not os.path.isfile(file_path):
        return ""
    ext = os.path.splitext(file_path)[1].lower()

    # 1. File di testo piatto / codice sorgente
    if ext in [".txt", ".md", ".markdown", ".sql", ".java", ".json", ".xml", ".properties", ".yaml", ".yml", ".ts", ".js", ".csv"]:
        for enc in ["utf-8", "latin-1", "cp1252"]:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    return f.read()
            except Exception:
                continue
        return ""

    # 2. Estrattore primario MarkItDown per documenti strutturati (preserva tabelle e gerarchie in Markdown)
    if ext in (".docx", ".pdf", ".xlsx", ".xlsm", ".xls", ".pptx", ".html", ".htm", ".rtf", ".odt"):
        md_converter = _get_markitdown()
        if md_converter is not None:
            try:
                res = md_converter.convert(file_path)
                txt = getattr(res, "text_content", "") or ""
                if txt.strip():
                    return txt.strip()
            except Exception:
                pass

    # 3. Fallback PDF
    if ext == ".pdf":
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(file_path)
            pages = [page.get_text() for page in doc]
            return "\n".join(pages)
        except Exception:
            try:
                import pypdf
                reader = pypdf.PdfReader(file_path)
                return "\n".join([p.extract_text() or "" for p in reader.pages])
            except Exception:
                return ""

    # 4. Fallback Word DOCX (paragrafi + tabelle Word in formato pipe Markdown)
    elif ext == ".docx":
        try:
            import docx
            doc = docx.Document(file_path)
            out_lines = []
            for p in doc.paragraphs:
                if p.text.strip():
                    out_lines.append(p.text.strip())
            for t_idx, table in enumerate(doc.tables, 1):
                out_lines.append(f"\n[Tabella Word #{t_idx}]")
                for r_idx, row in enumerate(table.rows):
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        out_lines.append("| " + " | ".join(cells) + " |")
                        if r_idx == 0:
                            out_lines.append("|" + "|".join(["---"] * len(cells)) + "|")
            return "\n".join(out_lines)
        except Exception:
            return ""

    # 5. Fallback Excel
    elif ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            lines = []
            for ws in wb.worksheets:
                lines.append(f"[Foglio: {ws.title}]")
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c) for c in row if c is not None and str(c).strip()]
                    if cells:
                        lines.append(" | ".join(cells))
            wb.close()
            return "\n".join(lines)
        except Exception:
            return ""
    elif ext == ".xls":
        try:
            import pandas as pd
            sheets = pd.read_excel(file_path, sheet_name=None, header=None)
            lines = []
            for name, df in sheets.items():
                lines.append(f"[Foglio: {name}]")
                for row in df.itertuples(index=False):
                    cells = [str(c) for c in row if str(c) != "nan" and str(c).strip()]
                    if cells:
                        lines.append(" | ".join(cells))
            return "\n".join(lines)
        except Exception:
            return ""

    # 6. Fallback PowerPoint
    elif ext == ".pptx":
        try:
            from pptx import Presentation
            prs = Presentation(file_path)
            lines = []
            for i, slide in enumerate(prs.slides, 1):
                lines.append(f"[Slide {i}]")
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for para in shape.text_frame.paragraphs:
                            txt = "".join(run.text for run in para.runs).strip()
                            if txt:
                                lines.append(txt)
                    if getattr(shape, "has_table", False):
                        for row in shape.table.rows:
                            cells = [c.text.strip() for c in row.cells if c.text.strip()]
                            if cells:
                                lines.append(" | ".join(cells))
            return "\n".join(lines)
        except Exception:
            return ""

    # 7. Immagini (OCR)
    elif ext in (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp"):
        fname = os.path.basename(file_path)
        dims = ""
        try:
            from PIL import Image
            img = Image.open(file_path)
            dims = f" ({img.width}x{img.height})"
        except Exception:
            img = None
        try:
            if img is not None:
                import pytesseract
                txt = pytesseract.image_to_string(img, lang="ita+eng")
                if txt.strip():
                    return txt
        except Exception:
            pass
        return f"[Immagine: {fname}{dims}]"

    # 8. Word legacy (.doc)
    elif ext == ".doc":
        try:
            with open(file_path, "rb") as f:
                data = f.read()
            text = data.decode("latin-1", errors="ignore")
            chunks = re.findall(r"[\w\dàèéìòùÀÈÉÌÒÙ' \-.,:;()]{20,}", text)
            return "\n".join(chunks)
        except Exception:
            return ""

    return ""


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 150) -> List[str]:
    """Suddivide il testo in chunk logici rispettando paragrafi e tabelle Markdown."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end >= len(text):
            chunks.append(text[start:].strip())
            break
        break_pt = text.rfind("\n\n", start, end)
        if break_pt == -1 or break_pt < start + (chunk_size // 2):
            break_pt = text.rfind("\n", start, end)
        if break_pt == -1 or break_pt < start + (chunk_size // 2):
            break_pt = text.rfind(". ", start, end)
        if break_pt == -1 or break_pt < start + (chunk_size // 2):
            break_pt = end

        chunks.append(text[start:break_pt].strip())
        start = max(start + 1, break_pt - overlap)

    return [c for c in chunks if len(c) > 40]


def synthesize_rag_results_via_8090(
    query_str: str,
    results: List[Dict[str, Any]],
    format_mode: str = "auto",
) -> Optional[str]:
    """
    Post-processa i chunk estratti tramite il worker Qwen 2B su :8090 per restituire:
    - Un diagramma Mermaid compatto (sequenceDiagram / flowchart TD) per flussi e architetture
    - Una tabella Markdown densa per regole di business, tracciati DTO o vincoli DB.
    Restituisce None se :8090 non è raggiungibile (fallback automatico ai chunk grezzi).
    """
    if not results or format_mode == "raw":
        return None

    memory_url = os.environ.get("LITTLE_CODER_MEMORY_URL", "http://127.0.0.1:8090/v1/chat/completions")
    combined_chunks = []
    for i, r in enumerate(results, 1):
        combined_chunks.append(
            f"[Fonte {i}: {r['doc_name']} | Modulo: {r['module']}]\n{r['content']}"
        )
    raw_context = "\n\n".join(combined_chunks)[:9000]

    effective_mode = format_mode
    if effective_mode == "auto":
        flow_signals = re.findall(
            r"\b(flusso|sequenza|chiamata|invoca|microservizio|stato|transizione|rfx\d+|endpoint|async|coda|orchestr)\b",
            f"{query_str} {raw_context}",
            flags=re.IGNORECASE,
        )
        effective_mode = "mermaid" if len(flow_signals) >= 2 else "table"

    if effective_mode == "mermaid":
        format_instruction = (
            "Sintetizza il flusso operativo o architetturale in un diagramma ```mermaid (sequenceDiagram o flowchart TD) "
            "compatto e sintatticamente valido, seguito da massimo 5 bullet di vincoli tecnici esatti (nomi API, stati, tabelle)."
        )
    else:
        format_instruction = (
            "Sintetizza le regole di business, campi DTO, tabelle o vincoli in una Tabella Markdown compatta "
            "(colonne chiare, zero parole riempitive), preservando TUTTI gli identificatori tecnici esatti (TB_..., RFX..., nomi campi/API)."
        )

    system_prompt = (
        "Sei l'Estrattore di Contesto RAG per il Planner di Little-Coder.\n"
        f"{format_instruction}\n"
        "Non inventare MAI nomi di tabelle, endpoint o campi non presenti nei frammenti forniti."
    )

    payload = json.dumps({
        "model": "qwen3.5-2b-memory",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Query Planner: {query_str}\n\nFrammenti KB:\n{raw_context}"},
        ],
        "temperature": 0.1,
        "max_tokens": 900,
    }).encode("utf-8")

    try:
        req = urllib.request.Request(
            memory_url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "LittleCoderRAG"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                content = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                    .strip()
                )
                if content:
                    return f"### 📊 Sintesi KB ({effective_mode.upper()} via :8090)\n{content}"
    except Exception:
        return None
    return None


class HybridRAGEngine:
    """Motore RAG Ibrido integrato con database SQLite locale e ricerca BM25 + Embeddings."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_db()
        self._model = None
        self._model_loaded = False

    def _get_embedding_model(self):
        if not self._model_loaded:
            self._model_loaded = True
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2", device="cpu")
            except Exception:
                self._model = None
        return self._model

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rag_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_path TEXT,
                doc_name TEXT,
                module TEXT,
                chunk_index INTEGER,
                content TEXT,
                embedding BLOB
            )
        """)
        cur.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS rag_fts USING fts5(
                content,
                doc_name,
                module,
                tokenize='unicode61'
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rag_doc_meta (
                doc_path TEXT PRIMARY KEY,
                doc_name TEXT,
                module TEXT,
                mtime REAL,
                size INTEGER,
                indexed_at TEXT
            )
        """)
        conn.commit()
        conn.close()

    def _get_doc_fingerprint(self, path: str) -> tuple:
        try:
            st = os.stat(path)
            return (st.st_mtime, st.st_size)
        except OSError:
            return (0, 0)

    def get_docs_to_reindex(self, documents: List[Dict[str, Any]]) -> tuple:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("SELECT doc_path, mtime, size FROM rag_doc_meta")
        meta_map = {row[0]: (row[1], row[2]) for row in cur.fetchall()}
        conn.close()

        docs_to_index = []
        current_paths = set()
        for doc in documents:
            path = doc.get("path", "")
            current_paths.add(path)
            mtime, size = self._get_doc_fingerprint(path)
            if path not in meta_map or (mtime, size) != meta_map[path]:
                docs_to_index.append(doc)

        docs_to_remove = [p for p in meta_map if p not in current_paths]
        return docs_to_index, docs_to_remove

    def _remove_doc_chunks(self, conn, doc_path: str):
        cur = conn.cursor()
        cur.execute("DELETE FROM rag_fts WHERE rowid IN (SELECT id FROM rag_chunks WHERE doc_path = ?)", (doc_path,))
        cur.execute("DELETE FROM rag_chunks WHERE doc_path = ?", (doc_path,))
        cur.execute("DELETE FROM rag_doc_meta WHERE doc_path = ?", (doc_path,))

    def _update_doc_meta(self, conn, doc: Dict[str, Any]):
        path = doc.get("path", "")
        name = doc.get("name") or os.path.basename(path)
        mod = doc.get("module") or detect_module(name, path)
        mtime, size = self._get_doc_fingerprint(path)
        cur = conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO rag_doc_meta (doc_path, doc_name, module, mtime, size, indexed_at) VALUES (?, ?, ?, ?, ?, ?)",
            (path, name, mod, mtime, size, time.strftime("%Y-%m-%d %H:%M:%S")),
        )

    def index_documents(self, documents: List[Dict[str, Any]], progress_callback=None, incremental: bool = True) -> int:
        def _report(pct: float, phase: str, detail: str = ""):
            if progress_callback:
                try:
                    progress_callback(pct, phase, detail)
                except TypeError:
                    try:
                        progress_callback(int(pct), 100, phase)
                    except Exception:
                        pass

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        if incremental:
            docs_to_index, docs_to_remove = self.get_docs_to_reindex(documents)
            for rm_path in docs_to_remove:
                self._remove_doc_chunks(conn, rm_path)
            if docs_to_remove:
                conn.commit()
                _report(0.0, "Pulizia documenti rimossi", f"Rimossi {len(docs_to_remove)} documenti non più presenti")

            if not docs_to_index:
                conn.close()
                _report(100.0, "Indice già aggiornato", "Nessun documento modificato o nuovo da indicizzare.")
                return -1

            # Remove stale chunks for modified files before re-inserting
            for mod_doc in docs_to_index:
                self._remove_doc_chunks(conn, mod_doc.get("path", ""))
            conn.commit()

            documents = docs_to_index
            _report(0.0, "Indicizzazione incrementale", f"{len(documents)} documenti da reindicizzare (nuovi o modificati)")
        else:
            _report(0.0, "Avvio indicizzazione completa...", "Reset e pulizia indici SQLite precedenti")
            cur.execute("DELETE FROM rag_chunks")
            cur.execute("DELETE FROM rag_fts")
            cur.execute("DELETE FROM rag_doc_meta")
            conn.commit()

        embed_model = self._get_embedding_model()
        total_chunks = 0
        all_chunks_to_insert = []
        total_docs = len(documents)

        for idx, doc in enumerate(documents):
            path = doc.get("path", "")
            name = doc.get("name") or os.path.basename(path)
            custom_mod = doc.get("module") or detect_module(name, path)

            raw_text = extract_file_text(path)
            doc_chunks_count = 0
            if raw_text:
                chunks = chunk_text(raw_text, chunk_size=1000, overlap=150)
                doc_chunks_count = len(chunks)
                for c_idx, c_text in enumerate(chunks):
                    all_chunks_to_insert.append((path, name, custom_mod, c_idx, c_text))

            pct = ((idx + 1) / max(total_docs, 1)) * 30.0
            _report(pct, f"Fase 1/3: Estrazione testo ({idx + 1}/{total_docs})", f"{name} ({doc_chunks_count} chunk generati)")

        if not all_chunks_to_insert:
            conn.close()
            _report(100.0, "Nessun dato da indicizzare", "Nessun chunk valido estratto dai documenti.")
            return 0

        total_chunks_to_embed = len(all_chunks_to_insert)
        embeddings = None
        if embed_model:
            _report(30.0, "Fase 2/3: Inizializzazione Dense Embeddings", f"Preparazione SentenceTransformer per {total_chunks_to_embed} chunk...")
            try:
                import numpy as np
                texts = [c[4] for c in all_chunks_to_insert]
                batch_size = 32
                total_batches = (len(texts) + batch_size - 1) // batch_size
                all_emb_list = []
                for b_idx in range(total_batches):
                    b_start = b_idx * batch_size
                    b_end = min(b_start + batch_size, len(texts))
                    batch_texts = texts[b_start:b_end]
                    b_emb = embed_model.encode(batch_texts, batch_size=batch_size, show_progress_bar=False, normalize_embeddings=True)
                    all_emb_list.append(b_emb)
                    emb_pct = 30.0 + ((b_idx + 1) / total_batches) * 55.0
                    _report(
                        emb_pct,
                        f"Fase 2/3: Embeddings semantici (Batch {b_idx + 1}/{total_batches})",
                        f"Chunk vettorizzati: {b_end}/{total_chunks_to_embed} ({int((b_end / total_chunks_to_embed) * 100)}%)",
                    )
                embeddings = np.vstack(all_emb_list)
            except Exception as e:
                embeddings = None
                _report(85.0, "Fase 2/3: Fallback BM25 puro", f"Avviso calcolo embeddings: {e}")
        else:
            _report(85.0, "Fase 2/3: Modello dense non attivo", "SentenceTransformer non rilevato, indicizzazione BM25 pura.")

        _report(85.0, "Fase 3/3: Scrittura indici SQLite...", f"Salvataggio di {total_chunks_to_embed} chunk...")
        insert_batch_step = 25
        for i, item in enumerate(all_chunks_to_insert):
            path, name, mod, c_idx, c_text = item
            emb_blob = embeddings[i].astype("float32").tobytes() if embeddings is not None else None
            cur.execute(
                "INSERT INTO rag_chunks (doc_path, doc_name, module, chunk_index, content, embedding) VALUES (?, ?, ?, ?, ?, ?)",
                (path, name, mod, c_idx, c_text, emb_blob),
            )
            chunk_id = cur.lastrowid
            cur.execute(
                "INSERT INTO rag_fts (rowid, content, doc_name, module) VALUES (?, ?, ?, ?)",
                (chunk_id, c_text, name, mod),
            )
            total_chunks += 1

            if (i + 1) % insert_batch_step == 0 or (i + 1) == total_chunks_to_embed:
                ins_pct = 85.0 + ((i + 1) / total_chunks_to_embed) * 15.0
                _report(
                    min(ins_pct, 99.0),
                    f"Fase 3/3: Scrittura SQLite FTS5 ({i + 1}/{total_chunks_to_embed})",
                    f"Chunk memorizzati nel DB: {i + 1}/{total_chunks_to_embed}",
                )

        for doc in documents:
            self._update_doc_meta(conn, doc)

        conn.commit()
        conn.close()
        _report(100.0, "Indicizzazione completata con successo!", f"{total_chunks} chunk ibridi salvati nel database SQLite.")
        return total_chunks

    def query(self, query_str: str, module_filter: Optional[str] = None, top_k: int = 3) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        bm25_scores = {}
        clean_q = re.sub(r"[^\w\s]", " ", query_str)
        terms = [t for t in clean_q.split() if len(t) > 2]

        if terms:
            fts_query = " OR ".join(terms)
            sql_bm25 = "SELECT rowid, rank FROM rag_fts WHERE rag_fts MATCH ? "
            params = [fts_query]
            if module_filter and module_filter.lower() not in ("all", "generale"):
                sql_bm25 += " AND module = ? "
                params.append(module_filter)
            sql_bm25 += " ORDER BY rank LIMIT 25"
            try:
                for row in cur.execute(sql_bm25, params):
                    rowid, rank = row
                    bm25_scores[rowid] = -rank
            except Exception:
                pass

        dense_scores = {}
        embed_model = self._get_embedding_model()
        if embed_model:
            try:
                import numpy as np
                q_emb = embed_model.encode([query_str], normalize_embeddings=True)[0]
                sql_dense = "SELECT id, embedding FROM rag_chunks WHERE embedding IS NOT NULL"
                params_dense = []
                if module_filter and module_filter.lower() not in ("all", "generale"):
                    sql_dense += " AND module = ?"
                    params_dense.append(module_filter)
                for rowid, emb_blob in cur.execute(sql_dense, params_dense):
                    if emb_blob:
                        chunk_emb = np.frombuffer(emb_blob, dtype="float32")
                        sim = float(np.dot(q_emb, chunk_emb))
                        dense_scores[rowid] = sim
            except Exception:
                pass

        all_ids = set(bm25_scores.keys()).union(set(dense_scores.keys()))
        if not all_ids:
            like_sql = "SELECT id FROM rag_chunks WHERE content LIKE ? LIMIT ?"
            for r in cur.execute(like_sql, (f"%{query_str[:25]}%", top_k)):
                all_ids.add(r[0])

        sorted_bm25 = sorted(bm25_scores.keys(), key=lambda x: bm25_scores[x], reverse=True)
        sorted_dense = sorted(dense_scores.keys(), key=lambda x: dense_scores[x], reverse=True)

        bm25_ranks = {cid: rank for rank, cid in enumerate(sorted_bm25)}
        dense_ranks = {cid: rank for rank, cid in enumerate(sorted_dense)}

        final_scores = {}
        for cid in all_ids:
            score = 0.0
            if cid in bm25_ranks:
                score += 1.0 / (60.0 + bm25_ranks[cid])
            if cid in dense_ranks:
                score += 1.0 / (60.0 + dense_ranks[cid])
            final_scores[cid] = score

        top_ids = sorted(final_scores.keys(), key=lambda x: final_scores[x], reverse=True)[:top_k]

        results = []
        for cid in top_ids:
            cur.execute("SELECT doc_name, module, chunk_index, content, doc_path FROM rag_chunks WHERE id = ?", (cid,))
            row = cur.fetchone()
            if row:
                doc_name, mod, c_idx, content, doc_path = row
                results.append({
                    "id": cid,
                    "doc_name": doc_name,
                    "module": mod,
                    "chunk_index": c_idx,
                    "content": content,
                    "doc_path": doc_path,
                    "score": round(final_scores.get(cid, 0.0), 4),
                })

        conn.close()
        return results


def main():
    parser = argparse.ArgumentParser(description="Little-Coder Hybrid RAG Engine")
    subparsers = parser.add_subparsers(dest="command")

    p_index = subparsers.add_parser("index", help="Indicizza documenti nella knowledge base")
    p_index.add_argument("--db", required=True, help="Percorso del file SQLite rag_index.db")
    p_index.add_argument("--registry", required=True, help="File JSON con elenco documenti registrati")

    p_query = subparsers.add_parser("query", help="Esegue una query nel RAG")
    p_query.add_argument("--db", required=True, help="Percorso del file SQLite rag_index.db")
    p_query.add_argument("text", help="Testo della query di ricerca")
    p_query.add_argument("--module", default="all", help="Filtro per modulo/microservizio")
    p_query.add_argument("--limit", type=int, default=3, help="Numero massimo di chunk")
    p_query.add_argument(
        "--format-mode",
        choices=["auto", "mermaid", "table", "raw"],
        default="raw",
        help="Formato di sintesi post-retrieval tramite worker :8090",
    )
    p_query.add_argument("--json", action="store_true", help="Output in formato JSON")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    if args.command == "index":
        if not os.path.isfile(args.registry):
            print(f"[ERRORE] File registro documenti non trovato: {args.registry}", file=sys.stderr)
            sys.exit(1)
        with open(args.registry, "r", encoding="utf-8") as f:
            docs = json.load(f)
        engine = HybridRAGEngine(args.db)

        def cli_progress(pct, phase, detail=""):
            d_str = f" - {detail}" if detail else ""
            print(f"[{int(pct):3d}%] {phase}{d_str}")

        count = engine.index_documents(docs, progress_callback=cli_progress)
        print(f"[OK] Indicizzazione completata: {len(docs)} documenti ({count} chunk ibridi generati)")

    elif args.command == "query":
        clean_text = (args.text or "").strip()
        if not clean_text:
            print("Errore: il testo della query di ricerca non può essere vuoto.", file=sys.stderr)
            sys.exit(0)

        if not os.path.isfile(args.db):
            print(f"Database RAG non ancora inizializzato ({args.db}). Indicizza i documenti dalla GUI prima di interrogare la KB.")
            sys.exit(0)
        engine = HybridRAGEngine(args.db)
        res = engine.query(clean_text, module_filter=args.module, top_k=args.limit)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return

        if not res:
            print("Nessun frammento rilevante trovato per la query specificata.")
            return

        synthesized = synthesize_rag_results_via_8090(args.text, res, format_mode=args.format_mode)
        if synthesized:
            print(synthesized)
            print("\n--- Fonti Riferimento ---")
            for r in res:
                print(f"- {r['doc_name']} (Modulo: {r['module']}, Chunk #{r['chunk_index']}, score={r['score']})")
        else:
            for i, r in enumerate(res, 1):
                print(f"\n--- [Risultato {i}] {r['doc_name']} (Modulo: {r['module']}, Chunk #{r['chunk_index']}) ---")
                print(r["content"])
                print("-" * 60)


if __name__ == "__main__":
    main()
