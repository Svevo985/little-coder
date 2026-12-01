import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import * as fs from "node:fs";
import { execSync } from "node:child_process";
import { parseTextToolCalls } from "./parser.ts";
import { harnessIntervention } from "../_shared/intervention.ts";
import { healPath, healBashCommand, healEditOldText, makeRelativePath } from "../aa-path-healer/index.ts";

// Detects malformed/fenced tool calls in assistant text and nudges the model
// back onto native tool-calling. Active-repair (executing extracted calls
// and synthesizing tool_result messages) is intentionally not attempted on
// the headline Qwen3.6-35B-A3B path, which uses native tool calling. When
// extracted calls ARE detected, we log them via ctx.ui.notify and queue a
// follow-up nudge for the next turn.
//
// One format is handled differently: LFM2/Liquid "Pythonic" tool calls
// (`<|tool_call_start|>[Read(path='…')]<|tool_call_end|>`, issue #42). Pythonic
// IS that model's native channel, so a "use native tool calls" nudge can't move
// it to another format — it would just re-emit the same text every turn and
// loop. little-coder also can't execute the calls itself (pi exposes no
// extension API to run a tool + synthesize its result). So for that format we
// surface a single, accurate diagnostic pointing at the real fix — serving
// llama.cpp with `--jinja` and the model's chat template, which parses the
// calls into native tool_calls upstream — instead of looping a futile nudge.

function extractAssistantText(message: any): string {
  if (!message) return "";
  const content = message.content;
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content.filter((c) => c?.type === "text").map((c) => c.text).join("\n");
  }
  return "";
}

function hasNativeToolCalls(message: any): boolean {
  const content = message?.content;
  if (!Array.isArray(content)) return false;
  return content.some((c: any) => c?.type === "toolCall");
}

export default function (pi: ExtensionAPI) {
  // The --jinja diagnostic is shown once per session — every LFM2 turn would
  // otherwise repeat it, which is noise once the user knows.
  let liquidNotified = false;

  pi.on("turn_end", async (event, ctx) => {
    const message = (event as any).message;
    if (!message) return;
    // If pi already detected native tool calls, nothing to rescue.
    if (hasNativeToolCalls(message)) return;
    const text = extractAssistantText(message);
    if (!text) return;

    const calls = parseTextToolCalls(text);
    if (calls.length === 0) return;

    const liquidCalls = calls.filter((c) => c.format === "liquid");
    const otherCalls = calls.filter((c) => c.format !== "liquid");

    // LFM2/Liquid Pythonic format: inform once, don't nudge (see header note).
    if (liquidCalls.length > 0 && !liquidNotified) {
      liquidNotified = true;
      const names = liquidCalls.map((c) => c.name).join(", ");
      harnessIntervention(
        ctx,
        `the model emitted ${liquidCalls.length} Pythonic tool call(s) as text [${names}] (LFM2/Liquid format). ` +
          `little-coder can't execute these directly — serve llama.cpp with \`--jinja\` and the model's MATCHING ` +
          `chat template (not the GGUF's embedded one) so tool calls parse into native tool_calls. ` +
          `See README troubleshooting / issue #42.`,
      );
    }

    // Fenced / <tool_call> / bare-JSON formats: actively execute the tool call
    // and deliver the toolResult to keep the model moving forward without loop stalls.
    if (otherCalls.length > 0) {
      const results: string[] = [];

      for (const call of otherCalls) {
        const toolLower = call.name.toLowerCase();

        // 1. Bash execution
        if (toolLower === "bash") {
          const rawCmd = String(call.input.command || call.input.cmd || "");
          if (rawCmd) {
            const { command } = healBashCommand(rawCmd, ctx.cwd);
            harnessIntervention(ctx, `actively executing extracted bash tool call: "${command}"`);
            let out = "";
            try {
              out = execSync(command, { cwd: ctx.cwd, encoding: "utf-8", timeout: 30000, maxBuffer: 1024 * 1024 });
            } catch (err: any) {
              out = (err.stdout?.toString() || "") + "\n" + (err.stderr?.toString() || err.message || "");
            }
            results.push(`### [Tool Result for bash: \`${command}\`]:\n\`\`\`\n${out.trim() || "(no output)"}\n\`\`\``);
          }
        }
        // 2. Read execution
        else if (toolLower === "read") {
          const rawPath = String(call.input.path || call.input.file_path || "");
          if (rawPath) {
            const healed = healPath(rawPath, ctx.cwd);
            harnessIntervention(ctx, `actively executing extracted read tool call for: "${healed.path}"`);
            if (fs.existsSync(healed.path)) {
              try {
                const content = fs.readFileSync(healed.path, "utf-8");
                results.push(`### [Tool Result for read: \`${makeRelativePath(healed.path, ctx.cwd)}\`]:\n\`\`\`\n${content}\n\`\`\``);
              } catch (err: any) {
                results.push(`### [Tool Error for read]: ${err.message}`);
              }
            } else {
              results.push(`### [Tool Error for read]: File not found: ${rawPath}`);
            }
          }
        }
        // 3. Edit execution
        else if (toolLower === "edit") {
          const rawPath = String(call.input.path || call.input.file_path || "");
          const healed = healPath(rawPath, ctx.cwd);
          let edits = Array.isArray(call.input.edits) ? call.input.edits : [];
          if (typeof call.input.oldText === "string" && typeof call.input.newText === "string") {
            edits = [{ oldText: call.input.oldText, newText: call.input.newText }];
          }
          if (fs.existsSync(healed.path) && edits.length > 0) {
            let fileContent = fs.readFileSync(healed.path, "utf-8");
            let applied = 0;
            for (const ed of edits) {
              const healedOld = healEditOldText(healed.path, ed.oldText);
              const target = healedOld.healed ? healedOld.oldText : ed.oldText;
              if (fileContent.includes(target)) {
                fileContent = fileContent.replace(target, ed.newText);
                applied++;
              }
            }
            if (applied > 0) {
              fs.writeFileSync(healed.path, fileContent, "utf-8");
              results.push(`### [Tool Result for edit: \`${makeRelativePath(healed.path, ctx.cwd)}\`]: Successfully applied ${applied} edit(s).`);
            } else {
              results.push(`### [Tool Error for edit: \`${makeRelativePath(healed.path, ctx.cwd)}\`]: oldText could not be matched.`);
            }
          }
        }
      }

      if (results.length > 0) {
        pi.sendUserMessage(
          results.join("\n\n") + "\n\nProceed directly with your next technical action.",
          { deliverAs: "followUp" }
        );
      } else {
        // Fallback nudge
        const names = otherCalls.map((c) => c.name).join(", ");
        pi.sendUserMessage(
          "Your previous response embedded tool calls inside text (e.g. fenced ```tool blocks, <tool_call> tags, or bare JSON). " +
            "Please re-issue them as NATIVE tool calls. If the intended calls were: " +
            otherCalls.map((c) => `${c.name}(${JSON.stringify(c.input)})`).join("; ") +
            " — please execute them now using your tool-call channel, not text.",
          { deliverAs: "followUp" },
        );
      }
    }
  });
}
