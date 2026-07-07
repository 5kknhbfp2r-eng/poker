# CLAUDE.md


----


Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.
---



## Commit, versioning & handoff convention (follow exactly)

### Sessions and steps
- `main` carries ONE commit per session: `poker.N: <session headline>` (N increments once per session).
- Work each session on a branch named `poker.N`, committing small self-contained STEPS
  `poker.N.m: <change>` (m = 1, 2, 3…), each carrying before→after numbers where relevant.
  Commit steps FREQUENTLY so a crash/restart/compression loses no progress.
### Landing on main (squash-and-merge)
- Land via squash-merge. SET THE SQUASH TITLE EXPLICITLY to `poker.N: <session headline>` —
  do NOT accept GitHub's prefill (it defaults to the branch/PR name, which is wrong). The
  headline summarizes the WHOLE SESSION's net outcome (before→after of the main goal/metric),
  not the last step. Keep the prefilled step-message list in the body.
- PRESERVE STEP HISTORY: squashing drops the per-step commits from `main`. Before deleting the
  session branch, tag its tip (`poker.N-steps`) and push the tag — or just keep the branch. That
  tag/branch is the only durable record of the step-by-step diffs.
- In committed docs, reference step numbers (`poker.N.m`), branch, or tag names — NOT raw commit
  hashes (squash/rebase invalidates hashes).
### main mirroring
- Keep local `main` a mirror of the remote: sync with `git pull --ff-only` (fast-forwards a
  lagging `main`; refuses if `main` diverged — a divergence means something landed on `main`
  that shouldn't have; investigate, don't force). After any squash-merge, `git rev-parse main`
  must equal `git rev-parse origin/main`.
### Reproducibility (per landed commit)
- Maintain `REBUILD.md` at repo root: how to rebuild non-git artifacts (data, caches, derived
  outputs); required credentials/env/services and where each goes; pinned params (date ranges,
  seeds, configs); how to verify a rebuild matches; non-determinism caveats.
- `.gitignore` must exclude bulk data / binary caches, credentials & secrets, build artifacts,
  logs. NEVER commit secrets or files over the size limit (10 MB). Leave human-maintained
  version files (e.g. `version.txt`) alone.
- Pin dependency versions (`requirements.txt` / `pyproject.toml` / `package.json` + lockfiles).
### Handoff (source of truth across sessions)
- Maintain the handoff doc (`*HANDOFF*`) with two sections:
  - **§Durable Knowledge** — cumulative load-bearing facts. Append/merge; NEVER wipe. Mark a
    fact `superseded by … (reason)` or correct one proven wrong (say why) — never silently drop.
  - **§Current state / in-progress** — a snapshot of "now"; rewrite each update.
- Commit handoff updates frequently.
- ON STARTUP / AFTER ANY CONTEXT COMPRESSION, before acting: re-read the latest `*HANDOFF*`
  (both sections). Conversation memory may be summarized lossily; the committed handoff + git
  history are the source of truth.