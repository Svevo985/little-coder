// sandbox-env.ts - Sanitizzazione dell'Ambiente e Protezione Token per Processi Child & Subagent

export const EXPLICIT_SENSITIVE_KEYS = new Set([
  "LITTLE_CODER_SERVER_TOKEN",
  "SERVER_TOKEN",
  "AUTH_TOKEN",
  "BEARER_TOKEN",
  "GITHUB_TOKEN",
  "GH_TOKEN",
  "GIT_TOKEN",
  "GIT_PASSWORD",
  "GIT_ASKPASS",
  "GITLAB_TOKEN",
  "GL_TOKEN",
  "SLACK_TOKEN",
  "DISCORD_TOKEN",
  "OPENAI_API_KEY",
  "ANTHROPIC_API_KEY",
  "MISTRAL_API_KEY",
  "GROQ_API_KEY",
  "DEEPSEEK_API_KEY",
  "GEMINI_API_KEY",
  "COHERE_API_KEY",
  "AWS_SECRET_ACCESS_KEY",
  "AWS_SESSION_TOKEN",
  "AWS_SECURITY_TOKEN",
  "DATABASE_URL",
  "DB_PASSWORD",
  "POSTGRES_PASSWORD",
  "MYSQL_PWD",
  "SSH_PRIVATE_KEY",
  "SUDO_PASSWORD",
]);

// Pattern regex per intercettare chiavi sensibili
const SENSITIVE_KEY_PATTERN = /(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|AUTH_KEY)/i;

// Eccezioni di variabili non sensibili che contengono pattern comuni (es. TERM, COLORTERM, TOKENIZERS_PARALLELISM)
const SAFE_EXCEPTIONS = new Set([
  "COLORTERM",
  "TERM",
  "TOKENIZERS_PARALLELISM",
  "PI_SKIP_VERSION_CHECK",
  "LITTLE_CODER_SUBAGENT",
  "LITTLE_CODER_ALLOWED_TOOLS",
  "LITTLE_CODER_PERMISSION_MODE",
]);

/**
 * Verifica se una variabile d'ambiente è considerata sensibile.
 */
export function isSensitiveEnvKey(key: string): boolean {
  if (SAFE_EXCEPTIONS.has(key)) return false;
  if (EXPLICIT_SENSITIVE_KEYS.has(key)) return true;
  return SENSITIVE_KEY_PATTERN.test(key);
}

/**
 * Sanitizza l'ambiente di esecuzione per processi child (dispatch, subagent, bash, bg-shell).
 * Rimuove categoricamente LITTLE_CODER_SERVER_TOKEN, token git, chiavi API e credenziali.
 */
export function sanitizeChildEnv(
  baseEnv: NodeJS.ProcessEnv = process.env,
  overrides?: Record<string, string | undefined>
): NodeJS.ProcessEnv {
  const cleanEnv: NodeJS.ProcessEnv = {};

  for (const [k, v] of Object.entries(baseEnv)) {
    if (!v || isSensitiveEnvKey(k)) {
      continue;
    }
    cleanEnv[k] = v;
  }

  // Assicura che LITTLE_CODER_SERVER_TOKEN non sia MAI ereditato
  delete cleanEnv.LITTLE_CODER_SERVER_TOKEN;

  // Applica gli override espliciti del chiamante (se non contengono chiavi sensibili)
  if (overrides) {
    for (const [k, v] of Object.entries(overrides)) {
      if (v !== undefined) {
        if (!isSensitiveEnvKey(k)) {
          cleanEnv[k] = v;
        }
      }
    }
  }

  return cleanEnv;
}

/**
 * Maschera stringhe segrete o token all'interno di stringhe di log, diagnostica o output.
 */
export function sanitizeLogText(text: string, env: NodeJS.ProcessEnv = process.env): string {
  if (!text) return "";
  let sanitized = text;

  // 1. Maschera pattern tipici di Bearer token o token con prefissi standard
  sanitized = sanitized.replace(/(Bearer\s+)[A-Za-z0-9_\-\.]{12,}/gi, "$1[REDACTED_TOKEN]");
  sanitized = sanitized.replace(/(ghp_[A-Za-z0-9]{20,})/gi, "[REDACTED_GH_TOKEN]");
  sanitized = sanitized.replace(/(sk-[A-Za-z0-9_-]{20,})/gi, "[REDACTED_API_KEY]");

  // 2. Maschera i valori reali residui presenti nelle variabili sensibili dell'ambiente corrente
  for (const [k, v] of Object.entries(env)) {
    if (v && v.length >= 8 && isSensitiveEnvKey(k)) {
      sanitized = sanitized.split(v).join("[REDACTED_SECRET]");
    }
  }

  return sanitized;
}
