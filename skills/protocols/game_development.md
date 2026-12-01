---
name: game-development-pipeline
type: protocol
topic: 3d-game-development-pipeline
triggers: [/game, /gamemode, game, babylon, babylonjs, 3d, glb, gltf, blender, kenney, quaternius, polyhaven]
keywords: [game, 3d, babylon, babylonjs, typescript, vite, blender, gltf, glb, kenney, quaternius, polyhaven, playwright, screenshot, canvas, physics, mesh, render, animation]
token_cost: 160
requires_tools: [read, write, edit, bash]
user_invocable: true
---
## Protocollo Operativo: Game Development 3D Pipeline
Questo protocollo governa lo sviluppo completo di videogiochi 3D con Qwen 3.8 Flash Next, Little Coder, Babylon.js, Blender, glTF Transform e Playwright.

### 🎮 Fasi della Pipeline:
1. **Pianificazione & Game Design (`/planner` o `/game`)**:
   - Definisci genere (shooter, runner, rpg, arcade, puzzle), visuale (terza persona, prima persona, isometrica), schema di controllo (WASD, mouse, touch).
   - Elenca gli asset necessari: giocatore, nemici, ostacoli, ambiente, effetti sonori, UI (HUD punteggio/vite).

2. **Scaffolding e Dipendenze**:
   - Inizializza con Vite TypeScript: `npm create vite@latest mio-gioco -- --template vanilla-ts`
   - Dipendenze obbligatorie: `@babylonjs/core`, `@babylonjs/loaders`, `@babylonjs/gui`, `@babylonjs/materials`.
   - Struttura cartelle: `public/assets/models/`, `public/assets/textures/`, `public/assets/audio/`, `screenshots/`.

3. **Asset Sourcing & Processing**:
   - Cerca modelli CC0 con il catalogo: `python3 tools/game/asset_catalog.py search "<chiave>"`
   - Per modelli procedurali o adattamenti geometrici, usa Blender headless: `blender -b -P script.py -- ...`
   - Ottimizza sempre i file GLB prima del deploy: `gltf-transform optimize in.glb out.glb --compress meshopt`

4. **Sviluppo Modulare del Gioco**:
   - Separa sempre: `main.ts` (engine & loop), `scene.ts` (setup luci/camera/ombre), `player.ts` (controller/fisica), `assets.ts` (loader asincrono), `ui.ts` (Babylon GUI HUD).
   - Usa `SceneLoader.ImportMeshAsync` per evitare blocchi del frame rate.

5. **Collaudo e Validazione Visuale con Playwright (`/critic`)**:
   - Avvia dev server: `npm run dev -- --port 5173` (in background via `ShellStart` o subprocess).
   - Usa `BrowserNavigate` per aprire `http://localhost:5173`.
   - Verifica assenza di errori in console.
   - Cattura screenshot con `BrowserScreenshot` (`screenshots/test.png`).
   - Ispeziona lo screenshot: verifica rendering 3D, luci, scala delle mesh e corretta disposizione della UI.
   - Correggi eventuali anomalie fino al raggiungimento di un rendering pulito a 60 FPS.
