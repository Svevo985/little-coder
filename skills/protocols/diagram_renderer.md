# 📊 Protocollo Operativo: Rendering Grafico Diagrammi PlantUML e Mermaid (diagram-renderer)

> **Scopo**: Renderizzare diagrammi Mermaid e PlantUML in immagini PNG/SVG ad alta risoluzione visualizzabili direttamente all'utente o nei report.

---

## 🛠️ Come Utilizzarlo

Lo script Python `.agents/skills/diagram-renderer/scripts/render_mermaid.py` converte diagrammi Mermaid in PNG o SVG.

### 1. Esecuzione da Codice Inline
```powershell
python ".agents/skills/diagram-renderer/scripts/render_mermaid.py" --code "graph TD; A[Richiesta FE]-->B[Orchestratore]; B-->C[Microservizio];" --output "percorso/output.png"
```

### 2. Esecuzione da File Sorgente (`.mmd`)
```powershell
python ".agents/skills/diagram-renderer/scripts/render_mermaid.py" --input "percorso/diagramma.mmd" --output "percorso/output.png"
```

### 3. Visualizzazione nel Messaggio
Visualizzare l'immagine all'utente tramite Markdown:
```markdown
![Architettura di Flusso](file:///C:/Users/.../output.png)
```
