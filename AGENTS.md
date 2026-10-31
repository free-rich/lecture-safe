# Development instructions

Read README.md and DEVELOPMENT.md before editing. These rules apply to all contributors and coding agents, including Codex and Claude Code.

## Protect recordings and active work

- Never modify or delete input media. Never automatically delete final output media.
- Do not use the source checkout as a default production media staging area. After user-authorized delivery, retire only explicitly allowlisted redundant staging copies whose destination has just passed a fresh checksum comparison; exclude original inputs and active files, preserve the final destination, and retain an app reference if the running version needs it.
- Keep originals outside the output directory and runtime state separate. A dedicated output subdirectory beneath the scanned input root is supported; prune registered output directories during scans and reject selecting files inside the output directory. Merge approval is explicit unless it comes from the documented automatic merge plan (`merge_planner.py`, `plan_import.py`); originals stay untouched either way.
- Never restart or stop a running encoder or verifier merely to deploy a source change. Check the live status first. Prefer dashboard-only updates that require only a browser reload. If backend changes require a restart, wait for active work to finish or obtain the user's instruction to stop it.
- Never initialize a second Engine against an active encoder state directory: initialization performs crash recovery and writes queue.json. Use read-only HTTP /state to inspect a running instance.
- Use temporary synthetic media for tests. Do not scan a user's recording library or run expensive checks on their recordings unless authorized.
- Exclude video files, personal paths, session tokens, logs, live state, and screenshots from commits. Do not print authentication tokens.

## Implementation

- Python 3.10+. Browser runtime uses the standard library; desktop builds additionally use pywebview/PyInstaller and bundle FFmpeg/ffprobe. Keep desktop dependencies in requirements-desktop.txt.
- Bind to 127.0.0.1 only and retain token, Host and Origin validation. No cloud uploads.
- Separate independent encoding, normalized merge and additional recheck state. Do not reuse one subprocess/stop event across encoding and rechecks.
- Preserve previous queues and optional-key compatibility when changing the job schema.
- Merge is opt-in per group. Manually created groups need the user's approval. The automatic merge plan (user policy 2026-10-31: automate everything except ambiguous cases) may pre-approve a group only when every adjacent pair is clearly continuous: next start within 15 min after the previous end, a midnight crossing within that gap, or a same-day break up to 120 min, with identical resolution/codec and a total under 12 h. Overlaps, long same-day gaps, files with no time of day, format mismatches and over-long results stay unapproved for a person. Merged output is still fully decoded and verified. Normalization is separately explicit; do not silently drop audio/subtitle/attachment tracks.
- 병합 그룹은 달력 날짜만으로 나누지 않습니다. 사용자가 같은 강의라고 지정한 파일은 날짜가 달라도 지정 순서대로 하나의 병합 그룹에 포함합니다. 자동 후보를 판단할 때는 같은 강의/폴더 맥락, 파일명에 기록된 시작 일시, 앞 파일의 실제 원본 재생시간과 다음 파일의 시작 일시를 함께 확인합니다. 원본 재생시간으로 계산한 종료 시각에서 자정을 넘어 다음 파일이 이어지면 같은 강의의 병합 후보로 취급합니다. 끝부분 자르기 후 길이로 녹화 연속성을 계산하지 않습니다. 날짜가 같다는 이유만으로 합치거나 날짜가 다르다는 이유만으로 분리하지 않습니다. 예: 2026-05-09 23:40 시작 + 40분 → 2026-05-10 00:20 시작은 연속 후보입니다. 하루 이상 간격이나 시각 불일치만으로 연속성을 확정하지 말고, 사용자 지정 그룹·확인 가능한 강의 연속성 근거를 따릅니다. 기존 병합 승인·형식 통일 승인과 진행/등록된 작업 보존 규칙은 유지합니다.
- Final publication must not overwrite existing files. Keep the filesystem limitations documented.
- Show user-facing messages in clear Korean. Explain individual compression versus merge compression and show output counts before enqueueing.

## Validation and delivery

- Run the relevant existing tests. For engine changes run the Python suite with working FFmpeg/ffprobe; for selection logic run the Node test; inspect dashboard changes in a browser when available.
- Keep tests deterministic, short and isolated. Distinguish synthetic tests from real recordings, and actual hardware measurements from untested Windows hardware support.
- Summarize behavior changed, validation and limitations. Update README.md/DEVELOPMENT.md when usage or architecture changes.
- Use origin/main as the shared Mac/Windows integration baseline. Use a task branch for later changes and small descriptive commits. Do not push unrelated changes or publish private artifacts.
- After completing work and the relevant validation, commit the task's changes and push the task branch to origin without waiting for another request. Report the branch, commit and push result. Never include recordings, runtime state, tokens, logs, screenshots or private artifacts. If validation or push is blocked, report the reason and preserve the work; never force-push unless explicitly requested.
