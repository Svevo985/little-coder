import { exec } from "node:child_process";

export async function createShadowCheckpoint(
  cwd: string,
  taskId: string,
  stepNumber: number
): Promise<string | null> {
  return new Promise((resolve) => {
    // 1. Create a silent stash commit without touching HEAD or index
    exec("git stash create", { cwd }, (err, stdout) => {
      const hash = stdout.trim();
      const refName = `refs/little-coder/checkpoints/${taskId}-step-${stepNumber}`;

      if (hash && hash.length >= 40) {
        exec(`git update-ref ${refName} ${hash}`, { cwd }, () => {
          resolve(hash);
        });
      } else {
        // If clean tree, point to HEAD
        exec("git rev-parse HEAD", { cwd }, (headErr, headOut) => {
          const headHash = headOut.trim();
          if (headHash && headHash.length >= 40) {
            exec(`git update-ref ${refName} ${headHash}`, { cwd }, () => {
              resolve(headHash);
            });
          } else {
            resolve(null);
          }
        });
      }
    });
  });
}

export async function restoreShadowCheckpoint(cwd: string, checkpointRef: string): Promise<boolean> {
  return new Promise((resolve) => {
    // Restores files in workspace without modifying HEAD commit
    exec(`git checkout ${checkpointRef} -- .`, { cwd }, (err) => {
      if (err) {
        // Fallback: try git reset --hard or git stash apply
        exec(`git restore --source=${checkpointRef} .`, { cwd }, (rErr) => {
          resolve(!rErr);
        });
        return;
      }
      resolve(true);
    });
  });
}

export async function cleanShadowCheckpoints(cwd: string, taskId: string): Promise<void> {
  return new Promise((resolve) => {
    const cmd = `git for-each-ref --format="%(refname)" refs/little-coder/checkpoints/${taskId}-*`;
    exec(cmd, { cwd }, (err, stdout) => {
      const refs = stdout.trim().split("\n").filter(Boolean);
      if (refs.length === 0) {
        resolve();
        return;
      }
      const delCmd = refs.map((r) => `git update-ref -d ${r}`).join(" && ");
      exec(delCmd, { cwd }, () => resolve());
    });
  });
}
