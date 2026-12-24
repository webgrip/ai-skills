/**
 * guard-secrets — opencode v2 plugin (Plugin.define / ctx.tool.hook).
 * Port of the v1 plugin (git history) and claude-config's PreToolUse hook.
 * Blocks plaintext-secret leaks before the edit/write tool runs:
 *   1. never create decrypted secret artifacts (*.decrypted*, *decrypted~*)
 *   2. a *.sops.yaml / *.sops.yml write must contain SOPS ciphertext (ENC[)
 *   3. gitleaks, on PATH or through mise, scans the new content with the
 *      repository's own .gitleaks.toml, and only a finding blocks: gitleaks
 *      missing, timing out or exiting with anything but the findings code
 *      warns and continues
 * Blocking = throw; a hook failure fails the operation it intercepts and
 * the message surfaces to the model (v2 equivalent of v1's throw / the
 * shell hook's exit-2).
 *
 * G3-probed 2026-07-14 on 0.0.0-next-15495: args live at input.input with
 * {path, content}. Older fallbacks retained for cross-build safety.
 * Pinned against @opencode-ai/plugin 0.0.0-next-15495.
 */
import { Plugin } from "@opencode-ai/plugin/v2";
import { basename, dirname, join, relative, resolve } from "node:path";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { writeFile, rm, mkdir, mkdtemp, stat } from "node:fs/promises";
import { tmpdir } from "node:os";

const run = promisify(execFile);

const LEAKS_FOUND_EXIT_CODE = 10;
const SCAN_TIMEOUT_MS = 30_000;
const COMPLIANT_PATH =
  "Reference the value instead of writing it: follow the repo's own secrets convention " +
  "where it documents one, else keep the value in the vault and read it with an " +
  "ExternalSecret (SOPS only at the floor), wired by existingSecret/envFromSecret.";

function blocked(message) {
  return new Error(`BLOCKED: ${message}`);
}

function warn(message) {
  console.warn(`guard-secrets: ${message}`);
}

async function gitleaksPath() {
  try {
    const { stdout } = await run("/bin/sh", ["-c", "command -v gitleaks || mise which gitleaks 2>/dev/null"]);
    return stdout.trim() || null;
  } catch {
    return null;
  }
}

async function exists(path) {
  try {
    await stat(path);
    return true;
  } catch {
    return false;
  }
}

// The repository root above `file` and its .gitleaks.toml, if any, so the
// repository's own allowlist (test fixtures, published test vectors) applies.
async function repoConfig(file) {
  let dir = dirname(resolve(file));
  for (;;) {
    const config = join(dir, ".gitleaks.toml");
    if (await exists(config)) return { root: dir, config };
    if (await exists(join(dir, ".git"))) return { root: dir, config: null };
    const parent = dirname(dir);
    if (parent === dir) return { root: null, config: null };
    dir = parent;
  }
}

function scanTarget(file, root) {
  const inRepository = root ? relative(root, resolve(file)) : "";
  if (inRepository && !inRepository.startsWith("..")) return inRepository;
  return basename(file) || "content.txt";
}

async function gitleaksExitCode(gitleaks, file, content) {
  const { root, config } = await repoConfig(file);
  const scratch = await mkdtemp(join(tmpdir(), "guard-secrets-"));
  try {
    const target = join(scratch, scanTarget(file, root));
    await mkdir(dirname(target), { recursive: true });
    await writeFile(target, content);
    const argv = ["detect", "--no-banner", "--no-git", "--redact", "--exit-code", String(LEAKS_FOUND_EXIT_CODE), "-s", scratch];
    if (config) argv.push("--config", config);
    await run(gitleaks, argv, { timeout: SCAN_TIMEOUT_MS });
    return 0;
  } catch (error) {
    if (typeof error?.code === "number") return error.code;
    throw error;
  } finally {
    await rm(scratch, { recursive: true, force: true }).catch(() => {});
  }
}

async function scanPlaintext(file, content) {
  const base = basename(file);
  const gitleaks = await gitleaksPath();
  if (!gitleaks) {
    warn("gitleaks not on PATH or in mise; plaintext scan skipped. Pin it in .mise.toml.");
    return;
  }
  let exitCode;
  try {
    exitCode = await gitleaksExitCode(gitleaks, file, content);
  } catch (error) {
    warn(`gitleaks could not run (${error?.message ?? error}); plaintext scan skipped.`);
    return;
  }
  if (exitCode === LEAKS_FOUND_EXIT_CODE) {
    throw blocked(`gitleaks flagged a likely plaintext secret in ${base}. ${COMPLIANT_PATH}`);
  }
  if (exitCode !== 0) {
    warn(`gitleaks exited ${exitCode} without a finding; plaintext scan skipped. Run 'gitleaks version' by hand to see why.`);
  }
}

export default Plugin.define({
  id: "webgrip.guard-secrets",
  setup: async (ctx) => {
    ctx.tool.hook("execute.before", async (input) => {
      const tool = (input?.tool ?? input?.name ?? "").toLowerCase();
      if (tool !== "edit" && tool !== "write") return;

      const args = input?.input ?? input?.args ?? {};
      const file = args.path ?? args.filePath ?? args.file_path ?? "";
      const content = args.content ?? args.newString ?? args.new_string ?? "";
      if (!file) return;
      const base = basename(file);

      if (/\.decrypted|decrypted~/.test(base)) {
        throw blocked(
          `refusing to write a decrypted secret artifact (${base}). Plaintext secrets never ` +
            "touch disk: the value stays in the vault, or at the floor in an encrypted *.sops.yaml.",
        );
      }

      if (/\.sops\.ya?ml$/.test(base) && content && !content.includes("ENC[")) {
        throw blocked(`${base} is a SOPS file but the content isn't encrypted. Edit plaintext elsewhere, then 'sops --encrypt'.`);
      }

      if (content) await scanPlaintext(file, content);
    });
  },
});
