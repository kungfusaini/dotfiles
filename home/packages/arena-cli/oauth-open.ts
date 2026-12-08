import { spawn } from "child_process";

// Keep OAuth human-only and bound to the invoking Project Object workspace.
// The helper verifies launch/placement; propagate failure instead of waiting
// five minutes after an invisible or misplaced browser launch.
export function openUrl(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const child = spawn("project-workspace-exec", [
      "pi-browser", "open", "--headed", "--manual", "--persistent", url,
    ], { stdio: "inherit" });
    child.on("error", reject);
    child.on("exit", (code, signal) => {
      if (code === 0) resolve();
      else reject(new Error(`Are.na browser launch failed (${signal ?? code})`));
    });
  });
}
