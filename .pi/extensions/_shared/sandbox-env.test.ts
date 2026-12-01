import { describe, it, expect, beforeEach, afterEach } from "vitest";
import {
  isSensitiveEnvKey,
  sanitizeChildEnv,
  sanitizeLogText,
} from "./sandbox-env.ts";
import { buildChildEnv } from "../subagent/spawn.ts";

describe("Sandbox Environment Sanitization & Leak Prevention", () => {
  const originalEnv = { ...process.env };

  beforeEach(() => {
    process.env.LITTLE_CODER_SERVER_TOKEN = "super_secret_bearer_token_123456";
    process.env.GITHUB_TOKEN = "ghp_mockSecretTokenForTesting9876543210";
    process.env.OPENAI_API_KEY = "sk-mockSecretApiKey9876543210abcdef";
    process.env.DATABASE_URL = "postgres://admin:secretPass123@localhost:5432/db";
    process.env.NORMAL_VAR = "safe_public_value";
  });

  afterEach(() => {
    process.env = { ...originalEnv };
  });

  describe("isSensitiveEnvKey", () => {
    it("identifies known secret tokens and API keys as sensitive", () => {
      expect(isSensitiveEnvKey("LITTLE_CODER_SERVER_TOKEN")).toBe(true);
      expect(isSensitiveEnvKey("GITHUB_TOKEN")).toBe(true);
      expect(isSensitiveEnvKey("OPENAI_API_KEY")).toBe(true);
      expect(isSensitiveEnvKey("AWS_SECRET_ACCESS_KEY")).toBe(true);
      expect(isSensitiveEnvKey("DB_PASSWORD")).toBe(true);
    });

    it("identifies safe system variables as non-sensitive", () => {
      expect(isSensitiveEnvKey("PATH")).toBe(false);
      expect(isSensitiveEnvKey("HOME")).toBe(false);
      expect(isSensitiveEnvKey("TERM")).toBe(false);
      expect(isSensitiveEnvKey("COLORTERM")).toBe(false);
      expect(isSensitiveEnvKey("LITTLE_CODER_SUBAGENT")).toBe(false);
      expect(isSensitiveEnvKey("LITTLE_CODER_ALLOWED_TOOLS")).toBe(false);
    });
  });

  describe("sanitizeChildEnv", () => {
    it("strips all sensitive tokens from the child environment", () => {
      const sanitized = sanitizeChildEnv(process.env);

      expect(sanitized.LITTLE_CODER_SERVER_TOKEN).toBeUndefined();
      expect(sanitized.GITHUB_TOKEN).toBeUndefined();
      expect(sanitized.OPENAI_API_KEY).toBeUndefined();
      expect(sanitized.DATABASE_URL).toBeUndefined();
      expect(sanitized.NORMAL_VAR).toBe("safe_public_value");
    });

    it("preserves safe overrides and refuses sensitive overrides", () => {
      const sanitized = sanitizeChildEnv(process.env, {
        CUSTOM_OPTION: "value_123",
        LEAK_TOKEN: "attempted_leak",
      });

      expect(sanitized.CUSTOM_OPTION).toBe("value_123");
      expect(sanitized.LEAK_TOKEN).toBeUndefined();
    });
  });

  describe("sanitizeLogText", () => {
    it("redacts actual secret values present in environment", () => {
      const rawLog = "Connecting with token super_secret_bearer_token_123456 to remote server";
      const cleaned = sanitizeLogText(rawLog, process.env);
      expect(cleaned).not.toContain("super_secret_bearer_token_123456");
      expect(cleaned).toContain("[REDACTED_SECRET]");
    });

    it("redacts standard Bearer and GitHub token patterns in logs", () => {
      const log = "Authorization: Bearer secret_session_token_xyz987654321 and ghp_mockSecretTokenForTesting9876543210";
      const cleaned = sanitizeLogText(log);
      expect(cleaned).toContain("Bearer [REDACTED_TOKEN]");
      expect(cleaned).toContain("[REDACTED_GH_TOKEN]");
      expect(cleaned).not.toContain("secret_session_token_xyz987654321");
    });
  });

  describe("Integration with subagent buildChildEnv", () => {
    it("ensures buildChildEnv never leaks server tokens or API keys to sub-coders", () => {
      const childEnv = buildChildEnv({ TEST_ARG: "ok" });

      expect(childEnv.LITTLE_CODER_SERVER_TOKEN).toBeUndefined();
      expect(childEnv.GITHUB_TOKEN).toBeUndefined();
      expect(childEnv.OPENAI_API_KEY).toBeUndefined();
      expect(childEnv.TEST_ARG).toBe("ok");
      expect(childEnv.LITTLE_CODER_SUBAGENT).toBe("1");
      expect(childEnv.LITTLE_CODER_ALLOWED_TOOLS).toBeDefined();
    });
  });
});
