# Development instructions

Read README.md and DEVELOPMENT.md before editing. These rules apply to all contributors and coding agents, including Codex and Claude Code.

## Protect recordings and active work

- Never modify or delete input media. Never automatically delete final output media.
- Do not use the source checkout as a default production media staging area. After user-authorized delivery, retire only explicitly allowlisted redundant staging copies whose destination has just passed a fresh checksum comparison; exclude original inputs and active files, preserve the final destination, and retain an app reference if the running version needs it.
- Keep originals outside the output directory and runtime state separate. A dedicated output subdirectory beneath the scanned input root is supported; prune registered output directories during scans and reject selecting files inside the output directory. Preserve the explicit merge approval requirement.
- Never restart or stop a running encoder or verifier merely to deploy a source change. Check the live status first. Prefer dashboard-only updates that require only a browser reload. If backend changes require a restart, wait for active work to finish or obtain the user's instruction to stop it.
- Never initialize a second Engine against an active encoder state directory: initialization performs crash recovery and writes queue.json. Use read-only HTTP /state to inspect a running instance.
- Use temporary synthetic media for tests. Do not scan a user's recording library or run expensive checks on their recordings unless authorized.
- Exclude video files, personal paths, session tokens, logs, live state, and screenshots from commits. Do not print authentication tokens.

## Implementation

- Python 3.10+. Browser runtime uses the standard library; desktop builds additionally use pywebview/PyInstaller and bundle FFmpeg/ffprobe. Keep desktop dependencies in requirements-desktop.txt.
- Bind to 127.0.0.1 only and retain token, Host and Origin validation. No cloud uploads.
- Separate independent encoding, normalized merge and additional recheck state. Do not reuse one subprocess/stop event across encoding and rechecks.
- Preserve previous queues and optional-key compatibility when changing the job schema.
- Merge remains opt-in and ordered by the user. Normalization is separately explicit; do not silently drop audio/subtitle/attachment tracks.
- Final publication must not overwrite existing files. Keep the filesystem limitations documented.
- Show user-facing messages in clear Korean. Explain individual compression versus merge compression and show output counts before enqueueing.

## Validation and delivery

- Run the relevant existing tests. For engine changes run the Python suite with working FFmpeg/ffprobe; for selection logic run the Node test; inspect dashboard changes in a browser when available.
- Keep tests deterministic, short and isolated. Distinguish synthetic tests from real recordings, and actual hardware measurements from untested Windows hardware support.
- Summarize behavior changed, validation and limitations. Update README.md/DEVELOPMENT.md when usage or architecture changes.
- Use origin/main as the shared Mac/Windows integration baseline. Use a task branch for later changes and small descriptive commits. Do not push unrelated changes or publish private artifacts.
- After completing work and the relevant validation, commit the task's changes and push the task branch to origin without waiting for another request. Report the branch, commit and push result. Never include recordings, runtime state, tokens, logs, screenshots or private artifacts. If validation or push is blocked, report the reason and preserve the work; never force-push unless explicitly requested.
