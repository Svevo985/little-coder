#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cleanup_old_files.py
Scansiona ricorsivamente il repository Little-Coder ed elimina i file di backup
con estensione '._old' (inclusi eventuali stub '._old.gdoc' sincronizzati da Drive)
dopo aver verificato in locale che tutte le patch funzionino.

Uso:
  python3 cleanup_old_files.py --dry-run   # Mostra i file ._old senza cancellarli
  python3 cleanup_old_files.py --yes       # Elimina definitivamente tutti i file ._old
"""

import os
import sys
import argparse


def find_old_files(root_dir: str):
    old_files = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", "__pycache__", ".venv", "venv")]
        for fname in filenames:
            if fname.endswith("._old") or fname.endswith("._old.gdoc"):
                old_files.append(os.path.join(dirpath, fname))
    old_files.sort()
    return old_files


def main():
    parser = argparse.ArgumentParser(description="Pulizia file ._old nel repository Little-Coder")
    parser.add_argument("--root", default=os.path.dirname(os.path.abspath(__file__)), help="Directory radice del repo")
    parser.add_argument("--dry-run", action="store_true", help="Elenca i file senza eliminarli")
    parser.add_argument("--yes", action="store_true", help="Conferma eliminazione definitiva")
    args = parser.parse_args()

    old_files = find_old_files(args.root)
    if not old_files:
        print("✅ Nessun file '._old' trovato nel repository.")
        return

    print(f"Trovati {len(old_files)} file di backup '._old':")
    for f in old_files:
        print(f"  - {os.path.relpath(f, args.root)}")

    if args.dry_run or not args.yes:
        print("\nℹ️ Modalità anteprima: nessun file eliminato. Esegui con '--yes' per rimuoverli.")
        return

    removed = 0
    for f in old_files:
        try:
            os.remove(f)
            removed += 1
        except Exception as e:
            print(f"[ERRORE] Impossibile rimuovere {f}: {e}", file=sys.stderr)

    print(f"\n🗑️ Rimossi {removed}/{len(old_files)} file '._old' con successo.")


if __name__ == "__main__":
    main()
