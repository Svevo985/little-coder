import { describe, it, expect, beforeEach, afterEach } from "vitest";
import {
  parseToolKoFile,
  parseCycleLoopsFile,
  generateOperationalCard,
  generateLlmGuideClarification,
  resetProbeLogs,
  runAutodidattaPipeline,
  shouldTriggerAutodidatta,
  resolveLlmGuidePath,
  resolveAutodidattaLogPath,
  writeAutodidattaLog,
  type ToolKoEntry,
  type CycleLoopEntry
} from "./autodidatta.ts";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

describe("Autodidatta Extension - Meta-Apprendimento e Pipeline 3 Fasi", () => {
  const testWorkspace = join(tmpdir(), "lc-test-autodidatta-" + Date.now());
  const logsDir = join(testWorkspace, "logs");
  const skillsDir = join(testWorkspace, "skills");

  beforeEach(() => {
    mkdirSync(logsDir, { recursive: true });
    mkdirSync(skillsDir, { recursive: true });
  });

  afterEach(() => {
    try {
      if (existsSync(testWorkspace)) {
        rmSync(testWorkspace, { recursive: true, force: true });
      }
    } catch {
      // Ignora pulizia
    }
  });

  describe("Parsing canali di input (Tool KO & Cycle Loops)", () => {
    it("effettua il parsing di file JSONL di tool KO", () => {
      const jsonlPath = join(logsDir, "tool_failures.jsonl");
      const record = {
        timestamp: "2026-10-17T12:00:00Z",
        tool_name: "write",
        arguments: { path: "/app/main.py" },
        error_message: "Write refused — /app/main.py already exists.",
        error_category: "WRITE_ON_EXISTING_FILE",
        skill_improvement_recommendation: "Usare edit per modifiche chirurgiche su file esistenti."
      };
      writeFileSync(jsonlPath, JSON.stringify(record) + "\n", "utf-8");

      const entries = parseToolKoFile(jsonlPath);
      expect(entries.length).toBe(1);
      expect(entries[0].tool_name).toBe("write");
      expect(entries[0].error_category).toBe("WRITE_ON_EXISTING_FILE");
      expect(entries[0].error_message).toContain("already exists");
    });

    it("effettua il parsing di file di log testuale leggibile di tool KO (tool_ko.log)", () => {
      const textLogPath = join(testWorkspace, "tool_ko.log");
      const block = [
        "🔴 [TOOL KO DETECTED] 2026-10-17T12:05:00Z | Turno: 2",
        "--------------------------------------------------------------------------------",
        "Tool Invocato: edit",
        "Categoria:     EDIT_STRING_NOT_FOUND",
        "Task Utente:   Modifica funzione check",
        "Argomenti:     {}",
        "Errore:        String not found in target file",
        "💡 Suggerimento Miglioramento Skill:",
        "   Eseguire read mirato prima di rieseguire edit.",
        "================================================================================\n"
      ].join("\n");
      writeFileSync(textLogPath, block, "utf-8");

      const entries = parseToolKoFile(textLogPath);
      expect(entries.length).toBe(1);
      expect(entries[0].tool_name).toBe("edit");
      expect(entries[0].error_category).toBe("EDIT_STRING_NOT_FOUND");
    });

    it("effettua il parsing di file JSONL di loop e rimpalli turni", () => {
      const loopJsonl = join(logsDir, "excessive_turns.jsonl");
      const record = {
        timestamp: "2026-10-17T12:10:00Z",
        user_task: "Risolvi bug in OrderController",
        total_turns: 6,
        threshold: 5,
        trigger_reason: "REPEAT_EDIT_LOOP",
        stuck_point_diagnosis: "Loop di modifica concentrato su 'edit' con 3 fallimenti consecutivi.",
        skills_help_recommendation: "Stop ai retry identici, eseguire read con offset/limit."
      };
      writeFileSync(loopJsonl, JSON.stringify(record) + "\n", "utf-8");

      const entries = parseCycleLoopsFile(loopJsonl);
      expect(entries.length).toBe(1);
      expect(entries[0].total_turns).toBe(6);
      expect(entries[0].trigger_reason).toBe("REPEAT_EDIT_LOOP");
      expect(entries[0].stuck_point_diagnosis).toContain("Loop di modifica");
    });
  });

  describe("FASE A: Generazione schede operative few-shot", () => {
    it("genera schede operative complete con few-shot ed anti-pattern per WRITE_ON_EXISTING_FILE", () => {
      const entry: ToolKoEntry = {
        timestamp: "2026-10-17T12:00:00Z",
        tool_name: "write",
        error_message: "Write refused — file already exists",
        error_category: "WRITE_ON_EXISTING_FILE",
        source_file: "test"
      };

      const card = generateOperationalCard(entry);
      expect(card).toContain("#### 🛠️ Scheda Operativa Autodidatta: `write` — [WRITE_ON_EXISTING_FILE]");
      expect(card).toContain("##### Regole e Parametri Corretti:");
      expect(card).toContain("edit");
      expect(card).toContain("##### Esempio Few-Shot Corretto:");
      expect(card).toContain("##### Anti-Pattern da Evitare:");
    });

    it("genera schede operative per EDIT_STRING_NOT_FOUND con protocollo read-then-edit", () => {
      const entry: ToolKoEntry = {
        timestamp: "2026-10-17T12:00:00Z",
        tool_name: "edit",
        error_message: "String not found in target file",
        error_category: "EDIT_STRING_NOT_FOUND",
        source_file: "test"
      };

      const card = generateOperationalCard(entry);
      expect(card).toContain("EDIT_STRING_NOT_FOUND");
      expect(card).toContain("read mirato");
      expect(card).toContain("oldText");
    });

    it("genera schede operative per comandi Windows e interpreti inline", () => {
      const entryWin: ToolKoEntry = {
        timestamp: "2026-10-17T12:00:00Z",
        tool_name: "bash",
        error_message: "python3: command not found",
        error_category: "WINDOWS_PYTHON3_NOT_FOUND",
        source_file: "test"
      };
      const cardWin = generateOperationalCard(entryWin);
      expect(cardWin).toContain("python3");
      expect(cardWin).toContain("python script.py");
    });
  });

  describe("FASE B: Generazione chiarimenti architetturali per LLM Guide", () => {
    it("genera chiarimenti architetturali basati sulla diagnosi di stallo", () => {
      const loop: CycleLoopEntry = {
        timestamp: "2026-10-17T12:15:00Z",
        user_task: "Configura datasource Oracle",
        total_turns: 7,
        threshold: 5,
        trigger_reason: "REPEAT_EDIT_LOOP",
        stuck_point_diagnosis: "Disallineamento fine riga CRLF Windows durante modifiche multiple",
        skills_help_recommendation: "Eseguire read prima di edit per vedere fine riga esatti",
        source_file: "test"
      };

      const clarif = generateLlmGuideClarification(loop);
      expect(clarif).toContain("Chiarimento Architetturale & Risoluzione Stallo: [REPEAT_EDIT_LOOP]");
      expect(clarif).toContain("Configura datasource Oracle");
      expect(clarif).toContain("Disallineamento fine riga CRLF");
      expect(clarif).toContain("Stop all'Over-Deliberation");
      expect(clarif).toContain("Stopping Condition Immediata");
    });
  });

  describe("FASE C: Sbianchettamento e Reset dei Log delle Sonde", () => {
    it("svuota a 0 byte tutti i file di log delle sonde presenti", () => {
      const f1 = join(logsDir, "tool_failures.jsonl");
      const f2 = join(testWorkspace, "tool_ko.log");
      const f3 = join(logsDir, "excessive_turns.jsonl");
      const f4 = join(testWorkspace, "cycle_loops.log");

      writeFileSync(f1, "errore 1\n", "utf-8");
      writeFileSync(f2, "errore 2\n", "utf-8");
      writeFileSync(f3, "loop 1\n", "utf-8");
      writeFileSync(f4, "loop 2\n", "utf-8");

      expect(statSync(f1).size).toBeGreaterThan(0);
      expect(statSync(f2).size).toBeGreaterThan(0);

      const cleared = resetProbeLogs(testWorkspace, [f1, f2, f3, f4]);
      expect(cleared.length).toBe(4);

      expect(statSync(f1).size).toBe(0);
      expect(statSync(f2).size).toBe(0);
      expect(statSync(f3).size).toBe(0);
      expect(statSync(f4).size).toBe(0);
    });
  });

  describe("Pipeline Completa runAutodidattaPipeline", () => {
    it("esegue Fase A, Fase B e Fase C in sequenza end-to-end", () => {
      const toolLog = join(logsDir, "tool_failures.jsonl");
      const loopLog = join(logsDir, "excessive_turns.jsonl");
      const skillMaster = join(skillsDir, "LITTLE_CODER_MASTER_SKILLS.md");
      const llmGuide = join(testWorkspace, "llm_guide.md");

      // Inizializza Skill Master di prova
      writeFileSync(skillMaster, "# Little Coder Master Skills\n\n## 1. Regole\nTest", "utf-8");

      // Popola i log delle sonde
      const toolFail = {
        timestamp: "2026-10-17T12:20:00Z",
        tool_name: "bash",
        arguments: { command: "node -e 'process.exit(1)'" },
        error_message: "Inline interpreter blocked by whitelist",
        error_category: "SHELL_INLINE_INTERPRETER_BLOCKED",
        skill_improvement_recommendation: "Scrivere script su file fisico ed eseguirlo con node script.mjs."
      };
      writeFileSync(toolLog, JSON.stringify(toolFail) + "\n", "utf-8");

      const loopEvent = {
        timestamp: "2026-10-17T12:25:00Z",
        user_task: "Implementazione Outbox pattern",
        total_turns: 6,
        threshold: 5,
        trigger_reason: "OVER_DELIBERATION_READS",
        stuck_point_diagnosis: "Over-deliberation con 5 letture senza alcuna scrittura di codice",
        skills_help_recommendation: "Limitare esplorazione a 2-3 file target."
      };
      writeFileSync(loopLog, JSON.stringify(loopEvent) + "\n", "utf-8");

      // Esecuzione Pipeline
      const result = runAutodidattaPipeline({
        cwd: testWorkspace,
        skillMasterPath: skillMaster,
        llmGuidePath: llmGuide,
        toolKoLogs: [toolLog],
        cycleLoopLogs: [loopLog]
      });

      // Verifiche Fase A (Skill Master aggiornato)
      expect(result.skillMasterUpdated).toBe(true);
      expect(result.operationalCardsAdded).toBe(1);
      const updatedMaster = readFileSync(skillMaster, "utf-8");
      expect(updatedMaster).toContain("Registro Meta-Apprendimento Autodidatta");
      expect(updatedMaster).toContain("SHELL_INLINE_INTERPRETER_BLOCKED");

      // Verifiche Fase B (LLM Guide aggiornata)
      expect(result.llmGuideUpdated).toBe(true);
      expect(result.guideEntriesAdded).toBe(1);
      const updatedGuide = readFileSync(llmGuide, "utf-8");
      expect(updatedGuide).toContain("Chiarimento Architetturale & Risoluzione Stallo");
      expect(updatedGuide).toContain("OVER_DELIBERATION_READS");

      // Verifiche Fase C (Log sbianchettati a 0 byte)
      expect(statSync(toolLog).size).toBe(0);
      expect(statSync(loopLog).size).toBe(0);

      // Verifiche persistenza log dell'Autodidatta (logs/autodidatta.log)
      expect(result.autodidattaLogPath).toBeTruthy();
      expect(existsSync(result.autodidattaLogPath)).toBe(true);
      const autodidattaContent = readFileSync(result.autodidattaLogPath, "utf-8");
      expect(autodidattaContent).toContain("AUTODIDATTA META-LEARNING RUN");
      expect(autodidattaContent).toContain("Fase C - Sbianchettamento Sonde");

      // Verifiche idempotenza: riesecuzione non duplica le schede già apprese
      const reResult = runAutodidattaPipeline({
        cwd: testWorkspace,
        skillMasterPath: skillMaster,
        llmGuidePath: llmGuide,
        toolKoLogs: [toolLog],
        cycleLoopLogs: [loopLog]
      });
      expect(reResult.operationalCardsAdded).toBe(0);
      expect(reResult.guideEntriesAdded).toBe(0);
    });

    it("rileva file guida simile esistente come PROJECT_GUIDE_LLM.md e accoda correzioni senza duplicazioni", () => {
      // Setup workspace con file PROJECT_GUIDE_LLM.md preesistente
      const projectGuide = join(testWorkspace, "PROJECT_GUIDE_LLM.md");
      const initialContent = [
        "# Guida Tecnica Master — Progetto Test",
        "",
        "## 1. Architettura Esagonale",
        "Regole di business iniziali del progetto.",
        ""
      ].join("\n");
      writeFileSync(projectGuide, initialContent, "utf-8");

      // Verifica che resolveLlmGuidePath individui PROJECT_GUIDE_LLM.md
      const resolved = resolveLlmGuidePath(testWorkspace);
      expect(resolved).toBe(projectGuide);

      // Prepara sonda ciclo per stallo su edit
      const loopLog = join(logsDir, "excessive_turns.jsonl");
      const loopEvent: CycleLoopEntry = {
        timestamp: "2026-10-22T10:00:00Z",
        user_task: "Refactor error log su database Oracle",
        total_turns: 12,
        threshold: 10,
        trigger_reason: "REPEAT_EDIT_LOOP",
        stuck_point_diagnosis: "Loop di modifica concentrato su 'edit' con fallimenti di matching",
        skills_help_recommendation: "Imporre protocollo rigido read-then-edit prima di ogni modifica",
        source_file: loopLog
      };
      writeFileSync(loopLog, JSON.stringify(loopEvent) + "\n", "utf-8");

      // Prima esecuzione Autodidatta: deve modificare ed accodare a PROJECT_GUIDE_LLM.md
      const res1 = runAutodidattaPipeline({
        cwd: testWorkspace,
        cycleLoopLogs: [loopLog],
        toolKoLogs: []
      });

      expect(res1.llmGuideUpdated).toBe(true);
      expect(res1.guideEntriesAdded).toBe(1);
      expect(res1.llmGuidePath).toBe(projectGuide);

      const updatedContent = readFileSync(projectGuide, "utf-8");
      // Il contenuto originale deve essere intatto
      expect(updatedContent).toContain("## 1. Architettura Esagonale");
      expect(updatedContent).toContain("Regole di business iniziali");
      // La sezione dell'Autodidatta deve essere stata accodata
      expect(updatedContent).toContain("## 🔄 Diagnosi Rimpalli e Ottimizzazioni Architetturali Autodidatta");
      expect(updatedContent).toContain("Loop di modifica concentrato su 'edit'");
      expect(updatedContent).toContain("Imporre protocollo rigido read-then-edit");

      // Seconda esecuzione con lo stesso loop (anche con turni diversi o timestamp diverso)
      const loopEvent2: CycleLoopEntry = {
        ...loopEvent,
        timestamp: "2026-10-22T10:05:00Z",
        total_turns: 15
      };
      writeFileSync(loopLog, JSON.stringify(loopEvent2) + "\n", "utf-8");

      const res2 = runAutodidattaPipeline({
        cwd: testWorkspace,
        cycleLoopLogs: [loopLog],
        toolKoLogs: []
      });

      // Idempotenza: non deve duplicare la correzione già presente
      expect(res2.guideEntriesAdded).toBe(0);
      expect(res2.llmGuideUpdated).toBe(false);

      // Il conteggio delle occorrenze della diagnosi nel file deve rimanere esattamente 1
      const occurrences = (readFileSync(projectGuide, "utf-8").match(/Loop di modifica concentrato su 'edit'/g) || []).length;
      expect(occurrences).toBe(1);
    });

    it("rileva file simile con pattern euristico nel workspace (es. custom_guide.md)", () => {
      const customGuide = join(testWorkspace, "custom_project_guide.md");
      writeFileSync(customGuide, "# Custom Guide", "utf-8");

      // Rimuove eventuali file noti prioritari per testare l'euristica
      const knownFile = join(testWorkspace, "PROJECT_GUIDE_LLM.md");
      if (existsSync(knownFile)) {
        rmSync(knownFile, { force: true });
      }

      const resolved = resolveLlmGuidePath(testWorkspace);
      expect(resolved).toBe(customGuide);
    });
  });

  describe("shouldTriggerAutodidatta", () => {
    it("si attiva se sono presenti log con contenuto", () => {
      const toolLog = join(logsDir, "tool_failures.jsonl");
      writeFileSync(toolLog, "test error", "utf-8");
      expect(shouldTriggerAutodidatta([], testWorkspace)).toBe(true);
    });

    it("si attiva quando il Critic conclude positivamente con VERDICT: APPROVATO", () => {
      const messages = [
        { role: "user", content: "implementa feature" },
        { role: "assistant", content: "Ho completato. VERDICT: APPROVATO per tutti i subtask." }
      ];
      expect(shouldTriggerAutodidatta(messages, testWorkspace)).toBe(true);
    });

    it("non si attiva su sessioni vuote senza log né messaggi di completamento", () => {
      expect(shouldTriggerAutodidatta([], testWorkspace)).toBe(false);
    });
  });
});
