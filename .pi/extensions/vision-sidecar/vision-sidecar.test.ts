import { describe, it, expect } from "vitest";
import { extractImagePathsFromPrompt, modelSupportsImage, resolveVisionEndpoint } from "./index.ts";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

describe("vision-sidecar extension helpers", () => {
  it("detects when model does not support images", () => {
    expect(modelSupportsImage({ model: { input: ["text"] } })).toBe(false);
    expect(modelSupportsImage({ model: { input: ["text", "image"] } })).toBe(true);
  });

  it("extracts existing image paths from user prompt", () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "lc-vis-"));
    const img = path.join(tmpDir, "screen.png");
    fs.writeFileSync(img, "fake");
    const found = extractImagePathsFromPrompt(`Guarda questo ${img} e correggi i colori`, tmpDir);
    expect(found).toEqual([img]);
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });

  it("resolves vision endpoint from memory url fallback", () => {
    expect(resolveVisionEndpoint({ LITTLE_CODER_VISION_URL: "http://127.0.0.1:8095/v1/chat/completions" })).toBe(
      "http://127.0.0.1:8095/v1/chat/completions",
    );
    expect(resolveVisionEndpoint({})).toBe("http://127.0.0.1:8095/v1/chat/completions");
  });
});
