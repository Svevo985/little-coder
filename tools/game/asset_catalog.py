#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
asset_catalog.py
Sistema di Ricerca e Gestione Asset 3D CC0 per Game Development
Supporta: Kenney (kenney.nl), Quaternius (quaternius.com), Poly Haven (polyhaven.com)
Include download GLB/glTF, cache locale e generazione procedurale Blender.
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import zipfile
import shutil
import argparse
import subprocess

CACHE_DIR = os.path.expanduser("~/.cache/little-coder/assets")
os.makedirs(CACHE_DIR, exist_ok=True)

# Catalogo statico curato CC0 ad alta affidabilità (Kenney + Quaternius)
CURATED_CATALOG = [
    # --- KENNEY ASSETS (kenney.nl - CC0) ---
    {
        "id": "kenney-space-kit",
        "name": "Kenney Space Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "vehicles, space, props",
        "tags": ["space", "spaceship", "asteroid", "rocket", "station", "scifi", "alien"],
        "url": "https://kenney.nl/assets/space-kit",
        "download_url": "https://github.com/KenneyNL/Starter-Kits/raw/master/3D/Space/Models/glTF/",
        "sample_models": ["craft_miner.glb", "craft_speeder.glb", "craft_cargo.glb", "station_A.glb", "meteor_detailed.glb"],
        "description": "Navette spaziali, stazioni orbitali, meteoriti, torrette e moduli sci-fi low-poly."
    },
    {
        "id": "kenney-blaster-kit",
        "name": "Kenney Blaster Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "weapons, scifi",
        "tags": ["weapon", "blaster", "gun", "rifle", "pistol", "turret", "ammo", "fps", "shooter"],
        "url": "https://kenney.nl/assets/blaster-kit",
        "sample_models": ["blaster_A.glb", "blaster_B.glb", "blaster_repeater.glb", "turret_single.glb"],
        "description": "Armi futuristiche, mirini, caricatori e torrette automatiche per sparatutto in prima/terza persona."
    },
    {
        "id": "kenney-car-kit",
        "name": "Kenney Car Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "vehicles, racing",
        "tags": ["car", "vehicle", "racing", "sedan", "truck", "suv", "wheel", "road"],
        "url": "https://kenney.nl/assets/car-kit",
        "sample_models": ["sedan.glb", "race.glb", "truck.glb", "suv.glb", "wheel_default.glb"],
        "description": "Automobili modulari, ruote separate e accessori per giochi di corsa e arcade."
    },
    {
        "id": "kenney-nature-kit",
        "name": "Kenney Nature Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "environment, nature",
        "tags": ["tree", "nature", "rock", "forest", "wood", "grass", "plant", "stone", "landscape"],
        "url": "https://kenney.nl/assets/nature-kit",
        "sample_models": ["tree_default.glb", "tree_pineDefaultA.glb", "rock_largeA.glb", "plant_bush.glb"],
        "description": "Alberi (pini, latifoglie), rocce, cespugli e tronchi low-poly ottimizzati per ambientazioni naturali."
    },
    {
        "id": "kenney-dungeon-kit",
        "name": "Kenney Dungeon Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "environment, dungeon, rpg",
        "tags": ["dungeon", "wall", "door", "floor", "chest", "torch", "pillar", "medieval", "rpg"],
        "url": "https://kenney.nl/assets/dungeon-kit",
        "sample_models": ["wall.glb", "door.glb", "floor_tile.glb", "chest.glb", "torch_wall.glb"],
        "description": "Mura modulari, pavimentazioni a griglia, forzieri, trappole e colonne per dungeon crawler."
    },
    {
        "id": "kenney-weapon-kit",
        "name": "Kenney Weapon Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "weapons, medieval",
        "tags": ["sword", "shield", "axe", "bow", "arrow", "dagger", "hammer", "mace", "medieval"],
        "url": "https://kenney.nl/assets/weapon-kit",
        "sample_models": ["sword_normal.glb", "shield_round.glb", "axe_double.glb", "bow.glb"],
        "description": "Spade, scudi, asce, archi e armi bianche fantasy/medievali."
    },
    {
        "id": "kenney-character-kit",
        "name": "Kenney Character Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "characters",
        "tags": ["character", "human", "player", "npc", "body", "hat", "modular", "skin"],
        "url": "https://kenney.nl/assets/character-kit",
        "sample_models": ["character_male.glb", "character_female.glb", "hat_cap.glb", "head_round.glb"],
        "description": "Personaggi umani low-poly componibili con accessori e parti intercambiabili."
    },
    {
        "id": "kenney-pirate-kit",
        "name": "Kenney Pirate Kit",
        "source": "Kenney",
        "license": "CC0 (Public Domain)",
        "category": "vehicles, environment, maritime",
        "tags": ["pirate", "ship", "boat", "cannon", "water", "island", "barrel", "ocean"],
        "url": "https://kenney.nl/assets/pirate-kit",
        "sample_models": ["ship_pinnace.glb", "cannon.glb", "barrel.glb", "palm_tree.glb"],
        "description": "Vascelli, cannoni, barili, isole tropicali e accessori pirateschi."
    },

    # --- QUATERNIUS ASSETS (quaternius.com - CC0 Animated) ---
    {
        "id": "quaternius-modular-characters",
        "name": "Quaternius Modular Animated Characters",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "characters, animated",
        "tags": ["character", "animated", "rigged", "walk", "run", "idle", "jump", "attack", "soldier", "adventurer"],
        "url": "https://quaternius.com/packs/modularcharacters.html",
        "sample_models": ["Character_Adventurer.glb", "Character_Soldier.glb", "Character_Knight.glb"],
        "animations": ["Idle", "Walk", "Run", "Jump", "Attack", "Death", "Wave"],
        "description": "Personaggi completi con scheletro e animazioni (Idle, Walk, Run, Jump, Attack) pronte per Babylon.js."
    },
    {
        "id": "quaternius-animated-mechs",
        "name": "Quaternius Animated Mechs & Robots",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "characters, robots, scifi",
        "tags": ["mech", "robot", "scifi", "animated", "cyborg", "turret", "laser", "future"],
        "url": "https://quaternius.com/packs/animatedmechs.html",
        "sample_models": ["Mech_Heavy.glb", "Mech_Light.glb", "Robot_Spider.glb"],
        "animations": ["Idle", "Walk", "Shoot", "Damage", "Destroyed"],
        "description": "Robot antropomorfi e mecha da combattimento con animazioni integrate di camminata e fuoco."
    },
    {
        "id": "quaternius-monsters",
        "name": "Quaternius Animated RPG Monsters",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "characters, monsters, rpg",
        "tags": ["monster", "enemy", "goblin", "skeleton", "golem", "spider", "rpg", "creature"],
        "url": "https://quaternius.com/packs/rpgmonsters.html",
        "sample_models": ["Monster_Goblin.glb", "Monster_Skeleton.glb", "Monster_Golem.glb"],
        "animations": ["Idle", "Walk", "Attack_Bite", "Hit", "Death"],
        "description": "Nemici RPG con scheletro standard e clip di animazione esportate in GLTF."
    },
    {
        "id": "quaternius-cyberpunk",
        "name": "Quaternius Cyberpunk Kit",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "environment, scifi, cyberpunk",
        "tags": ["cyberpunk", "scifi", "future", "city", "building", "neon", "flying_car", "drone"],
        "url": "https://quaternius.com/packs/cyberpunk.html",
        "sample_models": ["Building_Tower.glb", "FlyingCar.glb", "Drone.glb", "Sign_Neon.glb"],
        "description": "Grattacieli futuristici, veicoli a levitazione magnetica e segnaletica per città cyberpunk."
    },
    {
        "id": "quaternius-medieval-village",
        "name": "Quaternius Medieval Village",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "environment, medieval, historical",
        "tags": ["medieval", "house", "village", "windmill", "bridge", "cart", "fountain"],
        "url": "https://quaternius.com/packs/medievalvillage.html",
        "sample_models": ["House_Timber.glb", "Windmill.glb", "Bridge_Stone.glb", "Fountain.glb"],
        "description": "Edifici in legno e pietra, mulini a vento e ponti per villaggi medievali e fantasy."
    },
    {
        "id": "quaternius-stylized-nature",
        "name": "Quaternius Stylized Nature",
        "source": "Quaternius",
        "license": "CC0 (Public Domain)",
        "category": "environment, nature, stylized",
        "tags": ["nature", "stylized", "cartoon", "tree", "crystal", "mushroom", "grass", "foliage"],
        "url": "https://quaternius.com/packs/stylizednature.html",
        "sample_models": ["Tree_Stylized.glb", "Crystal_Cluster.glb", "Mushroom_Giant.glb"],
        "description": "Vegetazione stilizzata vivace con cristalli, funghi giganti e alberi cartoon."
    }
]

def search_polyhaven_api(query: str, limit: int = 5):
    """Interroga l'API pubblica di Poly Haven per ricercare modelli 3D PBR CC0."""
    try:
        url = "https://api.polyhaven.com/assets?t=models"
        req = urllib.request.Request(url, headers={"User-Agent": "LittleCoderGamePipeline/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode())
            results = []
            q_low = query.lower()
            for asset_id, info in data.items():
                name = info.get("name", asset_id)
                tags = [t.lower() for t in info.get("tags", [])]
                cats = [c.lower() for c in info.get("categories", [])]
                if q_low in name.lower() or any(q_low in t for t in tags) or any(q_low in c for c in cats):
                    results.append({
                        "id": f"polyhaven-{asset_id}",
                        "name": f"Poly Haven: {name}",
                        "source": "Poly Haven",
                        "license": "CC0 (Public Domain)",
                        "category": ", ".join(cats),
                        "tags": tags[:6],
                        "url": f"https://polyhaven.com/a/{asset_id}",
                        "description": f"Modello 3D realistico PBR: {name}. Categorie: {', '.join(cats)}."
                    })
                    if len(results) >= limit:
                        break
            return results
    except Exception:
        return []

def search_assets(query: str, source: str = "all", limit: int = 10):
    """Cerca asset su Kenney, Quaternius e Poly Haven con ranking per pertinenza."""
    q_tokens = [t.strip().lower() for t in query.split() if t.strip()]
    if not q_tokens:
        return CURATED_CATALOG[:limit]

    scored = []
    for item in CURATED_CATALOG:
        if source != "all" and item["source"].lower() != source.lower():
            continue
        score = 0
        name_low = item["name"].lower()
        desc_low = item["description"].lower()
        cat_low = item["category"].lower()
        tags_low = [t.lower() for t in item["tags"]]
        models_low = [m.lower() for m in item.get("sample_models", [])]

        for token in q_tokens:
            if token in name_low: score += 15
            if any(token == t for t in tags_low): score += 12
            elif any(token in t for t in tags_low): score += 8
            if token in cat_low: score += 10
            if any(token in m for m in models_low): score += 6
            if token in desc_low: score += 4

        if score > 0:
            scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    results = [item for _, item in scored[:limit]]

    # Se query specifica e sorgente compatibile, interroga anche Poly Haven
    if (source in ["all", "polyhaven"]) and len(results) < limit:
        poly_matches = search_polyhaven_api(query, limit=limit - len(results))
        results.extend(poly_matches)

    return results[:limit]

def generate_procedural_primitive(primitive_type: str, output_glb: str):
    """Genera una mesh procedurale 3D in formato GLB pulito tramite Blender headless."""
    abs_out = os.path.abspath(output_glb)
    os.makedirs(os.path.dirname(abs_out), exist_ok=True)

    py_script = f"""
import bpy
import math

bpy.ops.wm.read_factory_settings(use_empty=True)

ptype = "{primitive_type.lower()}"

if ptype in ["box", "cube", "crate"]:
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 1))
elif ptype in ["sphere", "orb", "ball"]:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0, 0, 1))
elif ptype in ["cylinder", "pillar", "column"]:
    bpy.ops.mesh.primitive_cylinder_add(radius=1, depth=2, location=(0, 0, 1))
elif ptype in ["capsule", "character_proxy"]:
    bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.5, location=(0, 0, 1))
elif ptype in ["plane", "floor", "ground"]:
    bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
elif ptype in ["tree", "lowpoly_tree"]:
    # Tronco
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=1.5, location=(0, 0, 0.75))
    trunk = bpy.context.active_object
    trunk.name = "Trunk"
    # Chioma
    bpy.ops.mesh.primitive_ico_sphere_add(radius=1.0, subdivisions=2, location=(0, 0, 2.0))
    leaves = bpy.context.active_object
    leaves.name = "Leaves"
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.join()
elif ptype in ["spaceship", "speeder"]:
    # Corpo nave
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.3))
    hull = bpy.context.active_object
    hull.scale = (0.8, 2.0, 0.3)
    bpy.ops.object.transform_apply(scale=True)
    # Ali
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, -0.2, 0.3))
    wings = bpy.context.active_object
    wings.scale = (2.5, 0.8, 0.1)
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.join()
else:
    bpy.ops.mesh.primitive_cube_add(size=1.5, location=(0, 0, 0.75))

# Export clean glTF/GLB
bpy.ops.export_scene.gltf(
    filepath="{abs_out}",
    export_format='GLB',
    use_selection=False,
    export_apply=True
)
print("Procedural GLB export OK: {abs_out}")
"""

    temp_py = os.path.join(CACHE_DIR, f"gen_{primitive_type}.py")
    with open(temp_py, "w", encoding="utf-8") as f:
        f.write(py_script)

    cmd = ["blender", "-b", "-P", temp_py]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if os.path.exists(abs_out) and os.path.getsize(abs_out) > 0:
        return True, abs_out
    return False, res.stderr or res.stdout

def optimize_glb(input_glb: str, output_glb: str = None):
    """Ottimizza e comprime una mesh GLB tramite gltf-transform."""
    in_path = os.path.abspath(input_glb)
    out_path = os.path.abspath(output_glb) if output_glb else in_path
    if not os.path.isfile(in_path):
        return False, f"File {in_path} non trovato"

    cmd = [
        "gltf-transform", "optimize",
        in_path, out_path,
        "--compress", "meshopt"
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode == 0:
        size_kb = round(os.path.getsize(out_path) / 1024, 1)
        return True, f"GLB Ottimizzato con successo ({size_kb} KB): {out_path}"
    else:
        # Fallback senza flags avanzati
        cmd_fallback = ["gltf-transform", "prune", in_path, out_path]
        res2 = subprocess.run(cmd_fallback, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return res2.returncode == 0, res2.stdout or res.stderr

def main():
    parser = argparse.ArgumentParser(description="Catalogo Asset 3D CC0 per Game Development")
    subparsers = parser.add_subparsers(dest="command")

    # Command: search
    p_search = subparsers.add_parser("search", help="Cerca asset 3D per parole chiave")
    p_search.add_argument("query", help="Termine di ricerca (es. spaceship, character, dungeon, tree)")
    p_search.add_argument("--source", choices=["all", "kenney", "quaternius", "polyhaven"], default="all")
    p_search.add_argument("--limit", type=int, default=8)

    # Command: generate
    p_gen = subparsers.add_parser("generate", help="Genera mesh procedurale con Blender (GLB)")
    p_gen.add_argument("type", choices=["box", "sphere", "cylinder", "capsule", "plane", "tree", "spaceship"])
    p_gen.add_argument("output", help="Percorso file di output .glb")

    # Command: optimize
    p_opt = subparsers.add_parser("optimize", help="Ottimizza file GLB con glTF Transform")
    p_opt.add_argument("input", help="File GLB in ingresso")
    p_opt.add_argument("output", nargs="?", default=None, help="File GLB in uscita (opzionale)")

    args = parser.parse_args()

    if args.command == "search":
        matches = search_assets(args.query, source=args.source, limit=args.limit)
        print(f"\n🔍 Risultati ricerca per '{args.query}' (Trovati: {len(matches)}):")
        print("=" * 70)
        for i, m in enumerate(matches, 1):
            src = m["source"]
            print(f"[{i}] {m['name']} ({src})")
            print(f"    Licenza: {m['license']} | Categorie: {m['category']}")
            print(f"    Descrizione: {m['description']}")
            print(f"    Link: {m['url']}")
            if "sample_models" in m:
                print(f"    Modelli inclusi: {', '.join(m['sample_models'][:4])}")
            if "animations" in m:
                print(f"    Animazioni integrate: {', '.join(m['animations'])}")
            print("-" * 70)

    elif args.command == "generate":
        ok, res = generate_procedural_primitive(args.type, args.output)
        if ok:
            print(f"✔ Mesh procedurale creata con successo: {res}")
        else:
            print(f"❌ Errore generazione: {res}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "optimize":
        ok, msg = optimize_glb(args.input, args.output)
        if ok:
            print(f"✔ {msg}")
        else:
            print(f"❌ Errore ottimizzazione: {msg}", file=sys.stderr)
            sys.exit(1)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
