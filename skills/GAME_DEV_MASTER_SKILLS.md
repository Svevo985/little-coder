# 🎮 LITTLE-CODER — GAME DEVELOPMENT MASTER SKILLS
## Pipeline 3D Nativa: Qwen3.8-Flash-Next ➔ Asset Catalog ➔ Blender ➔ glTF Transform ➔ Babylon.js (Vite) ➔ Playwright QA

---

### 1. Architettura della Pipeline di Sviluppo Giochi

```
Qwen3.8-Flash-Next (128k ctx, Reasoning 3000)
        │ API locale (porta 8080)
        ▼
Little Coder
        │
        ├── Read / Write / Edit / Bash
        ├── Skill dedicate al game development (questo file)
        ├── Sub-coder di analisi e verifica
        ├── Playwright Browser + BrowserScreenshot
        ├── Blender 4.0.2 Headless (`blender -b -P`)
        └── Asset Catalog (`python3 tools/game/asset_catalog.py`)
                 │
                 ▼
Kenney (CC0) + Quaternius (CC0 Rigged) + Poly Haven (CC0 PBR)
                 │
                 ▼
Blender Procedurale ➔ Export GLB ➔ glTF Transform (meshopt/draco/prune)
                 │
                 ▼
Babylon.js 7+ + TypeScript + Vite (`npm run dev` :5173)
                 │
                 ▼
Playwright ➔ Navigazione :5173 ➔ Verifica Canvas/WebGL ➔ Screenshot ➔ Correzione ciclica
```

---

### 2. Ruoli e Responsabilità dello Stack

| Componente | Ruolo Operativo |
| :--- | :--- |
| **Qwen3.8-Flash-Next** | Architettura gameplay, scrittura codice TS, chiamate tool, analisi visuale screenshot e decisioni fisiche/game loop. |
| **Little Coder** | Ciclo agentico, scaffolding del progetto, gestione file, esecuzione tool in background, sub-coder per verifiche mirate. |
| **Babylon.js (TS + Vite)** | Motore 3D WebGL/WebGPU in tempo reale: rendering, telecamere, luci, materiali PBR, fisica, GUI, audio e particelle. |
| **Asset Catalog (CC0)** | Ricerca di modelli 3D di Kenney, Quaternius e Poly Haven (personaggi animati, veicoli, armi, dungeon, sci-fi, natura). |
| **Blender 4.0.2** | Modifica mesh, unione parti modulari, UV unwrap, generazione procedurale di geometrie e export in formato `.glb`. |
| **glTF Transform** | Ottimizzazione drastica dei modelli GLB: deduplicazione vertici, potatura nodi inutilizzati, compressione meshopt e ridimensionamento texture. |
| **Playwright QA** | Test automatico nel browser headless: verifica errori console, controllo FPS/rendering loop, cattura screenshot con `BrowserScreenshot`. |

---

### 3. Scaffolding del Progetto: Babylon.js + TypeScript + Vite

Per creare un nuovo gioco 3D, esegui sempre lo scaffolding con Vite e installa le dipendenze essenziali di Babylon.js:

```bash
# 1. Creazione del template Vite Vanilla TypeScript
npm create vite@latest mio-gioco -- --template vanilla-ts
cd mio-gioco

# 2. Installazione librerie core di Babylon.js
npm install @babylonjs/core @babylonjs/loaders @babylonjs/gui @babylonjs/materials

# 3. Creazione cartelle per gli asset
mkdir -p public/assets/models public/assets/textures public/assets/audio screenshots
```

#### Struttura File Raccomandata
```
mio-gioco/
├── index.html                   # Canvas full-window con styling CSS pulito
├── package.json
├── tsconfig.json
├── vite.config.ts
├── public/
│   └── assets/
│       ├── models/              # Modelli .glb ottimizzati
│       ├── textures/            # Texture PNG/WebP
│       └── audio/               # Effetti sonori .mp3 / .ogg
├── screenshots/                 # Screenshot catturati da Playwright
└── src/
    ├── main.ts                  # Inizializzazione Engine e resize
    ├── game.ts                  # Loop di gioco, stato (menu, playing, gameover)
    ├── scene.ts                 # Configurazione Scene, Luci, Camera, Ombre
    ├── player.ts                # Entità Player, input, fisica e animazioni
    ├── assets.ts                # Loader centralizzato asincrono di asset GLB
    └── ui.ts                    # Interfaccia grafica 2D (HUD, punteggio, vite)
```

#### Codice Boilerplate: `index.html`
```html
<!DOCTYPE html>
<html lang="it">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>3D Game - Babylon.js</title>
    <style>
      html, body {
        overflow: hidden;
        width: 100%;
        height: 100%;
        margin: 0;
        padding: 0;
        background-color: #000;
      }
      #renderCanvas {
        width: 100%;
        height: 100%;
        touch-action: none;
        display: block;
      }
    </style>
  </head>
  <body>
    <canvas id="renderCanvas"></canvas>
    <script type="module" src="/src/main.ts"></script>
  </body>
</html>
```

#### Codice Boilerplate: `src/main.ts`
```typescript
import { Engine, Scene, Vector3, HemisphericLight, DirectionalLight, ShadowGenerator, ArcRotateCamera, Color4 } from "@babylonjs/core";
import "@babylonjs/loaders/glTF";

const canvas = document.getElementById("renderCanvas") as HTMLCanvasElement;
const engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true });

export function createBaseScene(): { scene: Scene, shadowGen: ShadowGenerator } {
  const scene = new Scene(engine);
  scene.clearColor = new Color4(0.05, 0.05, 0.08, 1);

  // Camera orbitale o libera
  const camera = new ArcRotateCamera("camera", -Math.PI / 2, Math.PI / 2.5, 10, Vector3.Zero(), scene);
  camera.attachControl(canvas, true);
  camera.lowerRadiusLimit = 2;
  camera.upperRadiusLimit = 50;

  // Illuminazione
  const hemiLight = new HemisphericLight("hemiLight", new Vector3(0, 1, 0), scene);
  hemiLight.intensity = 0.6;

  const dirLight = new DirectionalLight("dirLight", new Vector3(-1, -2, -1), scene);
  dirLight.position = new Vector3(20, 40, 20);
  dirLight.intensity = 0.8;

  // Ombre in tempo reale
  const shadowGen = new ShadowGenerator(1024, dirLight);
  shadowGen.useBlurExponentialShadowMap = true;
  shadowGen.blurKernel = 32;

  return { scene, shadowGen };
}

const { scene } = createBaseScene();

// Render loop con gestione resize
engine.runRenderLoop(() => {
  scene.render();
});

window.addEventListener("resize", () => {
  engine.resize();
});
```

---

### 3b. Rendering 3D ad Alta Qualità con Three.js (Importmap / Standalone)

Se il progetto viene sviluppato come pagina HTML standalone o con Three.js via `<script type="importmap">`, applica rigorosamente queste regole per ottenere una resa visiva professionale e moderna:

#### 1. Regola Fondamentale: Visibilità degli Oggetti (`scene.add`)
Ogni modello GLB instanziato o clonato (`node = cloneOf(...)`) **DEVE essere aggiunto alla scena (`scene.add(node)`)**.
Se ometti `scene.add(node)`, l'oggetto esisterà solo nella memoria JS e sarà **completamente invisibile** al giocatore.

```javascript
// Funzione standard sicura per posizionare qualsiasi oggetto nel mondo 3D
function spawnInWorld(node, x, z, scale = 1.0) {
  node.scale.setScalar(scale);
  const y = terrainHeight(x, z);
  node.position.set(x, y, z);
  node.traverse(child => {
    if (child.isMesh) {
      child.castShadow = true;
      child.receiveShadow = true;
    }
  });
  scene.add(node); // <-- OBBLIGATORIO: senza questo non si vede nulla a schermo!
  return node;
}
```

#### 2. Luci Cinematografiche, Ombre Morbide e Tone Mapping (Addio grafica piatta)
Non usare colori esadecimali piatti e luci senza ombre. Configura sempre:
```javascript
// Renderer moderno con ombre morbide e tonemapping cinematografico
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;

// Luce emisferica calda (cielo azzurro, terreno ocra)
const hemiLight = new THREE.HemisphereLight(0xb1e1ff, 0x3d4835, 0.7);
scene.add(hemiLight);

// Sole direzionale con mappa ombre ad alta risoluzione
const sun = new THREE.DirectionalLight(0xfffaed, 1.6);
sun.position.set(70, 110, 50);
sun.castShadow = true;
sun.shadow.mapSize.width = 2048;
sun.shadow.mapSize.height = 2048;
sun.shadow.camera.near = 0.5;
sun.shadow.camera.far = 300;
const d = 80;
sun.shadow.camera.left = -d; sun.shadow.camera.right = d;
sun.shadow.camera.top = d; sun.shadow.camera.bottom = -d;
sun.shadow.bias = -0.0004;
scene.add(sun);
```

#### 3. Gestione Corretta Texture ed Evitare lo Schermo Nero (Regola Asincrona)
* **MAI CLONARE UNA TEXTURE PRIMA CHE SIA CARICATA**: `TextureLoader.load()` è asincrono. Se esegui `texture.clone()` prima che l'immagine sia scaricata, il clone avrà `image = undefined` PER SEMPRE e Three.js renderizzerà la superficie (terreno o asfalto) in **NERO PECE**.
* **Carica sempre con Promise o callback `onLoad`**:
```javascript
function loadTextureAsync(url, repX = 1, repZ = 1) {
  return new Promise((resolve) => {
    new THREE.TextureLoader().load(url, (tex) => {
      tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
      tex.repeat.set(repX, repZ);
      tex.colorSpace = THREE.SRGBColorSpace;
      resolve(tex);
    });
  });
}
```
* **Mappa Terreno & Biomi**: Se il terreno usa colori dei vertici (`vertexColors: true`), non assegnare `m.map` con texture vuote o parziali. Se aggiungi una texture di erba, assicurati che sia già scaricata oppure mantieni i vertex colors nitidi con luce solare.

#### 4. Cielo e Mappe HDRI (Evitare il Cielo Nero e Shader Error)
* **MAI assegnare un DataTexture raw direttamente a `scene.background` o `scene.environment`!**
  In Three.js r160, assegnare un DataTexture grezzo da `RGBELoader` senza pre-filtraggio rompe lo shader IBL e fa diventare il cielo e le riflessioni **NERI**.
* **Soluzione Corretta e Stabile**:
  1. *Opzione A (Semplice e ultra-stabile)*: Usa un colore di cielo pulito con nebbia:
     ```javascript
     scene.background = new THREE.Color(0x78a3db);
     scene.fog = new THREE.Fog(0xa8c0de, 90, 280);
     ```
  2. *Opzione B (Con PMREMGenerator per HDR)*:
     ```javascript
     const pmrem = new THREE.PMREMGenerator(renderer);
     pmrem.compileEquirectangularShader();
     new RGBELoader().load(hdrUrl, (hdr) => {
       const envMap = pmrem.fromEquirectangular(hdr).texture;
       scene.environment = envMap;
       scene.background = envMap;
       hdr.dispose();
       pmrem.dispose();
     });
     ```

#### 5. Modelli Umanoidi e SkinnedMesh (Evitare i 2000 errori in console)
* I modelli realistici (come CesiumMan o personaggi animati) contengono uno scheletro (`SkinnedMesh`). In Three.js, eseguire `root.clone(true)` su uno SkinnedMesh **non clona correttamente le matrici delle ossa**, scatenando errori continui ad ogni frame (fino a 2000 errori in pochi secondi!).
* Per clonare modelli rigged: usa `SkeletonUtils.clone(root)` da `three/addons/utils/SkeletonUtils.js`, oppure usa direttamente l'istanza caricata senza clonazione per il player!

#### 6. Allestimento Visivo dei Negozi (Auto Salone e Armeria)
Non creare scatole chiuse o cartelli isolati:
* **Auto Salone**: posiziona le 3 auto (`sedan`, `race`, `suv-luxury`) su 3 piazzole rialzate/pedane ben visibili all'aperto sotto faretti dedicati. Il giocatore deve vederle chiaramente da lontano!
* **Armeria**: crea un banco di vendita aperto o una rastrelliera con i modelli 3D fisici delle 4 armi (`pistol`, `shotgun`, `uzi`, `sniper`) posizionati sopra pedestalli, ciascuno con cartellino prezzo ed etichetta 3D.
* **Terreno e Dettagli**: spargi alberi, rocce e cespugli con `spawnInWorld()` attorno a montagne e fiumi.

#### 7. REGOLA CRITICA DEL CRITIC: MAI AUTO-CERTIFICAZIONE SENZA CONTROLLO ERRORI
* **DIVIETO ASSOLUTO DI ACCETTARE UN AUDIT SOLO PERCHÉ UN TESTO NEL DOM DICE "OK"**:
  Se la console del browser ha errori di rendering, shader error o eccezioni JS, il gioco è **BOCCIATO AUTOMATICAMENTE (FAIL)**.
* **Verifica sempre la console**: il test Playwright deve verificare che non vi siano `[error]` o `[PAGEERROR]`. Se lo schermo è nero o la console ha errori, individua subito se l'errore deriva da texture non caricate, PMREM mancante o problemi di SkinnedMesh.

---

### 4. Gestione Asset: Ricerca, Download e Catalogazione

Utilizza lo script dedicato `tools/game/asset_catalog.py`:

```bash
# Ricerca modelli nei repository CC0 (Kenney, Quaternius, Poly Haven)
python3 tools/game/asset_catalog.py search "spaceship"
python3 tools/game/asset_catalog.py search "character"
python3 tools/game/asset_catalog.py search "dungeon"
python3 tools/game/asset_catalog.py search "tree"
```

#### Caricamento di Modelli GLB in Babylon.js
```typescript
import { SceneLoader, Scene, AbstractMesh, AnimationGroup } from "@babylonjs/core";

export async function loadGlbModel(
  scene: Scene,
  rootUrl: string,
  fileName: string
): Promise<{ meshes: AbstractMesh[], animationGroups: AnimationGroup[] }> {
  const result = await SceneLoader.ImportMeshAsync("", rootUrl, fileName, scene);
  
  // Abilita ombre e ricezione su tutte le sottomesh
  result.meshes.forEach((mesh) => {
    mesh.isPickable = true;
    mesh.receiveShadows = true;
  });

  return {
    meshes: result.meshes,
    animationGroups: result.animationGroups
  };
}
```

---

### 5. Blender 4.0.2: Generazione e Trasformazione Procedurale

Quando un modello personalizzato o una variante di mesh non è disponibile nel catalogo, usa Blender in modalità headless per crearlo o modificarlo:

```bash
# Esecuzione script Blender senza interfaccia grafica
blender -b -P scripts/generate_mesh.py -- --output public/assets/models/prop.glb
```

#### Template Script Python per Blender (`scripts/generate_mesh.py`):
```python
import bpy
import sys

# Pulisce la scena di default
bpy.ops.wm.read_factory_settings(use_empty=True)

# Crea geometria procedurale (es. Astronave o Ostacolo)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
obj = bpy.context.active_object
obj.scale = (1.5, 3.0, 0.5)
bpy.ops.object.transform_apply(scale=True)

# Export standard GLB
output_path = "public/assets/models/spaceship.glb"
for i, arg in enumerate(sys.argv):
    if arg == "--output" and i + 1 < len(sys.argv):
        output_path = sys.argv[i + 1]

bpy.ops.export_scene.gltf(
    filepath=output_path,
    export_format='GLB',
    use_selection=False,
    export_apply=True
)
print(f"Mesh esportata in: {output_path}")
```

---

### 6. glTF Transform: Compressione e Ottimizzazione GLB

Prima di distribuire i file `.glb` nel server Vite, ottimizzali sempre con `gltf-transform`:

```bash
# Ottimizzazione con deduplicazione e compressione meshopt
gltf-transform optimize in.glb out.glb --compress meshopt

# In alternativa, potatura nodi invisibili e riduzione texture
gltf-transform prune in.glb out.glb
gltf-transform resize --width 1024 --height 1024 in.glb out.glb
```

Oppure tramite lo strumento centralizzato:
```bash
python3 tools/game/asset_catalog.py optimize in.glb out.glb
```

---

### 7. Playwright: Collaudo Automatico, Screenshot e Correzione Ciclica

Il ruolo **Critic / Verificatore** deve sempre validare il funzionamento del gioco prima di approvare:

1. **Avvio server di sviluppo**:
   ```bash
   npm run dev -- --port 5173
   ```
2. **Navigazione Playwright via tool**:
   - `BrowserNavigate`: URL `http://localhost:5173`
3. **Verifica Canvas**:
   - Attendere che il canvas `#renderCanvas` sia presente nel DOM e che non vi siano errori WebGL/JS fatali.
4. **Cattura Screenshot**:
   - Invocare `BrowserScreenshot` con parametro `path: "screenshots/gameplay-test.png"`
5. **Analisi e Verdetto**:
   - Il modello analizza lo screenshot salvato:
     - La scena 3D viene renderizzata correttamente?
     - Le luci e le ombre sono visibili?
     - L'interfaccia UI (HUD) è leggibile e non sovrapposta?
     - Il giocatore e gli ostacoli sono proporzionati?
   - Se ci sono difetti grafici, errori di scala o bug di animazione, procedi alla correzione del codice o degli asset e riesegui il test.

---

### 8. Regole di Buona Pratica per Sviluppo Giochi

1. **Mai bloccare il thread principale**: tutte le mesh devono essere caricate con `SceneLoader.ImportMeshAsync` o gestite tramite `AssetsManager`.
2. **Asset puliti e leggeri**: target polycount < 25.000 vertici per scena per garantire 60 FPS stabili.
3. **Disposizione risorse**: mantieni sempre i file statici sotto `public/assets/models/` in modo che Vite li serva alla radice `/assets/models/`.
4. **Pulizia memoria**: rimuovi le mesh non più visibili o fuori dallo schermo con `mesh.dispose()`.
5. **Ispezione costante**: dopo ogni feature (movimento, collisioni, punteggio, spawn nemici), esegui un ciclo di verifica Playwright con screenshot.
