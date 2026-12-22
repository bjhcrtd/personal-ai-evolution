"""Deterministic stand-in for an AI agent CLI, used by worker integration tests."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    home = os.environ["PAE_HOME"]
    run_id = os.environ["PAE_RUN_ID"]
    prompt = sys.stdin.read()
    title = "unknown"
    for line in prompt.splitlines():
        if line.startswith("Task: "):
            title = line[6:].strip()
            break
    workspace = Path.cwd()
    (workspace / "result.txt").write_text(title + "\n", encoding="utf-8")
    base = [sys.executable, "-m", "personal_ai_evolution", "--home", home]
    verify = subprocess.run([*base, "verify", run_id], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if verify.returncode != 0:
        sys.stderr.write(verify.stdout + verify.stderr)
        return 1
    close = subprocess.run([
        *base, "close", run_id, "--status", "completed",
        "--summary", "Created result.txt through the verified autonomous worker pipeline.",
        "--lesson", "Write a machine-checkable deliverable before closing an autonomous task.",
        "--problem", "Runner exit alone does not prove delivery|Verification is a separate gate|Run verify against the produced artifact",
        "--improvement", "Keep verification commands non-interactive and deterministic.",
        "--evidence", "result.txt",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if close.returncode != 0:
        sys.stderr.write(close.stdout + close.stderr)
        return 1
    propose = subprocess.run([
        *base, "skill", "propose", run_id, "--name", "create-result-artifact",
        "--when-to-use", "a task asks for a small deterministic text artifact",
        "--procedure", "Run the task inside its declared workspace.",
        "--procedure", "Write the artifact to the agreed relative path.",
        "--procedure", "Verify the artifact exists and is non-empty before closing.",
        "--verification", "The artifact path passes a file/non-empty check in a closed completed run.",
        "--tag", "worker", "--tag", "artifact",
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if propose.returncode != 0:
        sys.stderr.write(propose.stdout + propose.stderr)
        return 1
    print(f"fake agent completed {run_id} ({title})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
