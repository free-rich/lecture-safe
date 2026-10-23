# Development and handoff

## Open in Codex, Claude Code or another editor

Clone the repository, open its root directory, and ask the coding agent to read AGENTS.md and this document before working. The complete application lives in this repository; the original chat is not required.

```sh
git clone https://github.com/free-rich/lecture-safe.git
cd lecture-safe
git switch -c feature/describe-the-change
python3 launch.py
```

Private repository access requires your own authorized GitHub account. Use the normal GitHub login or SSH setup on the new machine; never put access tokens in project files. Install Python and FFmpeg/ffprobe using README.md. No Python runtime packages are required.

## Files

| File | Responsibility |
|---|---|
| engine.py | Metadata scan, split candidates, ordered/manual queue, FFmpeg encoding, normalized merge, disk checks, stop/restart and full validation |
| app.py | Token-protected loopback HTTP dashboard/API, process lock, verifier startup |
| dashboard.html | Korean UI, individual vs merge modes, preview selection, selected duration totals, queue and selective rechecks |
| verifier.py | Independent read-only rechecks and hash history, separate worker/state, HTTP on main port + 1 |
| launch.py | FFmpeg discovery and portable Python launcher |
| tests/test_engine.py | Synthetic FFmpeg integration and safety checks |
| tests/test_verifier.py | Independent recheck state and failure handling |
| tests/test_verify_selection.cjs | Browser selection eligibility logic |

## Important runtime behavior

- Encoder queue: state/queue.json, per-job logs and results.csv. Engine initialization recovers in-flight jobs; do not point a second Engine at live state.
- Rechecks: state/rechecks/checks.json, independent worker, logs and SHA-256 history.
- Current input catalog and selection are not persisted on the server; re-scan after a backend restart.
- Stop/resume restarts the current video or merge job from the beginning; completed jobs are skipped.
- The encoder processes a snapshot of the queue when Start is clicked. Jobs appended during a run require another Start after it finishes.
- Normal merge uses FFmpeg concat only when stream signatures match. Explicit normalized merge encodes each input to common FPS/SAR, SDR BT.709 and AAC 48 kHz stereo, then concatenates without an extra video encode. Full output validation follows.
- Normalization supports equal-resolution 8-bit SDR with exactly one video and one audio stream. Do not relax track checks by silently dropping streams.
- Final publication uses an exclusive hardlink. APFS/HFS+/NTFS are supported targets; exFAT/FAT and some network filesystems may fail. Partials remain on failures.
- Selective recheck eligibility is calculated by dashboard.html and submitted through the existing single-job /start endpoint. “Unchecked” means no additional recheck history or interrupted, not “no automatic post-encode validation”.
- A completed decode is not proof of lecture continuity, subjective readability or source completeness. Preserve human merge approval and preview comparisons.

## Tests

```sh
python3 -m unittest discover -s tests -v
node tests/test_verify_selection.cjs
```

FFmpeg must include libx264, libx265 and AAC for integration tests. Override tool paths using FFMPEG and FFPROBE. Node is needed only for the JavaScript test, not for running the app.

For a syntax check of the inline dashboard script:

```sh
python3 -c "from pathlib import Path; s=Path('dashboard.html').read_text(); Path('/tmp/lecture-safe-dashboard.js').write_text(s.split('<script>')[1].split('</script>')[0])"
node --check /tmp/lecture-safe-dashboard.js
```

Use temporary synthetic fixtures. macOS VideoToolbox and Windows QSV/NVENC availability must be confirmed on actual hardware with a short preview; an encoder listed by FFmpeg is not sufficient.

## Maintainability and remaining work

- Add input-catalog/form restoration without restoring stale merge approvals.
- Improve aggregate progress across per-file normalization, final merge and full decode stages.
- Consider persistent queue scheduling for jobs added during a run.
- Add durable cancellation/removal history, and review interrupted publication recovery.
- Test UHD 630 QuickSync and GTX 1050 NVENC on physical Windows devices.
- Consider a safe publication strategy for filesystems without hardlinks.
- Add automated browser workflow checks; the present UI was checked manually.

These are follow-up ideas, not permission to change active jobs or expand scope without the user requesting the change.

## Git workflow

```sh
git status
git switch -c fix/describe-the-fix
# edit and test
git diff
git add <specific-files>
git commit -m "Describe the resulting behavior"
git push -u origin HEAD
```

Open a pull request for review when requested. Keep the default branch runnable. Review staged files for local paths, session tokens, media and generated artifacts before every push.

## Desktop distribution

`desktop.py` embeds the same local dashboard in pywebview. `packaging/build_desktop.py` uses PyInstaller on the target OS and includes FFmpeg/ffprobe and notices. `requirements-desktop.txt` pins build/runtime GUI dependencies. The standard-library browser entry point remains available. See DESKTOP.md. The desktop runtime uses its own per-user data directory and process lock, independent of a browser-mode development server. Frozen smoke tests support `--smoke-test --state <temporary-directory>`. Audio mode defaults to preserve for new jobs; old persisted jobs without audio_mode retain previous behavior. Explicit mono/stereo changes expected validation metadata as well as FFmpeg encoding flags.

Windows 기본 인코더는 libx265이며 VideoToolbox 선택은 UI 및 작업 추가 시 차단합니다. QSV/NVENC는 장치별 미리보기로 확인합니다.

Windows desktop uses bundled PySide6/Qt WebEngine, not Python.NET/WinForms. Keep CLR excluded from packaged output. Both backend and native GUI smoke checks must pass. macOS retains Cocoa. Icon resources are in assets; Pillow is only needed to regenerate them.

NVIDIA check runs generated 720p frames through the bundled hevc_nvenc with a timeout, logs failures and exposes results via snapshot. It shares the server's analysis mutex and cannot run during encoding. NVENC jobs use p4 with HEVC B frames disabled for Pascal compatibility; decoding remains FFmpeg's default CPU path.

Windows CI pins Gyan FFmpeg 8.1.2 with a verified SHA-256 so Pascal/GTX 1050 legacy drivers are not excluded by FFmpeg 9.x builds requiring NVENC API 13.1. Do not upgrade this bundle without checking legacy GPU compatibility.

Timing: timing.py indexes successful measured profiles (effective encoder quality, audio, source codec/resolution/fps, normalization) and keeps the last 8 matches. timing.json stores per-attempt processing clocks and calibration records independently of queue deletion. Elapsed processing uses monotonic time, checkpoints at FFmpeg progress at most every 5 seconds, and excludes offline/wait time. Legacy records and crash recovery are explicitly approximate. snapshot computes dynamic ETA and queue prefix waits without persisting UI-only values.

Hardware profiles now include per-installation hardware/driver/FFmpeg identity, selected NVENC GPU and output filesystem device. Never infer the running GPU from prior user examples. Legacy measurements without environment identity are not used for new forecasts.

Range edits require explicit per-source approval and preserve original metadata/fingerprints. Trimmed merges additionally require explicit normalization; segment durations use kept ranges. Tail analysis is a separate cancellable process and only proposes manual candidates; it cannot enqueue/cut/delete. Editing rejects unsupported subtitle/attachment configurations.

Windows releases use an Inno Setup per-user short-path installer, no force-close of active apps. Keep relative bundled paths <=140 characters and install-root <=100; verify all installed file hashes plus the installed GUI in CI. Deliver a short-name EXE (or a ZIP with only that EXE), not a deeply nested portable tree to general users.

Tail batches use the existing separate stop event/subprocess, sequential per-file scans, and atomic tail-checks.json cache keyed by source size/mtime, scan settings and analysis version. A user-selected global automatic-approval policy produces approved keep ranges only for trailing freeze plus silence across all audio tracks, min_idle >=60 seconds, >=60 seconds retained. Manual ranges take precedence. Batch results never enqueue or merge automatically. HTTP requests allow up to 5 MB for large path selections.

Dedicated output subdirectories inside the scan root are supported. output-folders.json persists registered destinations; scans also derive destinations from existing queues for compatibility and prune these directories before probing. Scan accepts an optional output path so old results are excluded before the first enqueue. Resolve symlinks before checking boundaries. Same-root/ancestor outputs and selected files inside output remain rejected. Runtime state stays separate and final publication remains exclusive/no overwrite.

Output naming is handled by naming.py. New jobs default to source stem (plus readable merge/preview suffix for the default template). Validated {name}/{n}/{mode} templates and an explicit per-selection index support batch names. Normalize portable invalid/reserved names and length limits; allocate collision numbers considering directory entries, queue reservations and legacy sidecars. Final publication remains exclusive and fails if a file appears after enqueue. Existing queue output paths are unchanged. /output-names previews allocations without reserving or writing files.

codec_presets.py is the shared profile registry for codec/implementation, platform, rate-control defaults, accepted presets, pixel format, container and FFmpeg options. Apple VT software variants explicitly require software; hardware variants prohibit software fallback. Profiles expose build/platform availability; per-selection bounded synthetic checks detect driver/device failures. New job fields preset/prores_profile/codec/container are optional for existing queues. Timing matches presets and ProRes profiles. ProRes uses MOV/PCM, profile-dependent pixel formats and a resolution/FPS/profile-based disk reserve; unsupported MOV subtitle/attachment combinations fail before enqueue. Compression outputs are SDR 8-bit, HDR conversion remains rejected.


## Scheduling service

`scheduling.py` owns `schedules.json`, stable-file observations, explicit ordered review groups and a durable fingerprint ledger. A shared preparation lock serializes scans/enqueues with scheduler preparation; it reuses the single Engine and restores its interactive catalog after preparing jobs. Watch scans wait for every same-day sibling to settle. Date grouping uses filenames and the immediate parent directory. No date means an individual job; late segments remain under review. An optional custom group preserves the selected file order across dates.

Queue entries carry `schedule_origin` before Engine.save, so startup can recover an enqueue claim if scheduling state was not saved. The ledger survives queue and schedule removal. A changed approved source fails registration; groups never silently refresh an approval. Per-file enqueue success is committed before the next file. No automatic failed/interrupted retry. `Engine.start(job_ids=...)` restricts auto-start to the schedule's own pending jobs, whereas manual start retains its previous all-pending behavior. A stop request pauses the scheduling service to avoid immediate restart. Runtime JSON and discovery tokens must not enter Git.

The existing loopback token/Host/Origin checks protect `/schedules`, `/schedules/save`, `/schedules/run`, `/schedules/approve`, `/schedules/toggle`, `/schedules/remove`, `/schedules/pause`. Mutations use JSON POST with X-Token. Read definitions with GET /schedules. Save fields are name/folders/files/output/options/mode/at/auto_start/custom_merge; `mode` is manual/once/watch, `at` is a local ISO datetime. Approval requires sid, group, ordered paths, merge, approved, normalize. Endpoint details are implemented in Scheduler.create/action; never send private tokens to a remote automation service.

For a standalone headless service, run the packaged desktop executable with `--background` (no Python installation required); discover its tokenized localhost URL through the state directory's connection.json. For source development: `python desktop.py --background --state /dedicated/state`. Keep the process alive and host awake; no OS scheduler is installed. The headless flag suppresses the native window but uses the same guard/state/API. Windows installer includes an explicit Background shortcut. Closing a browser tab does not stop the headless service. GUI closing warns when schedules exist. Run `python -m unittest discover -s tests` plus the Node selection tests; the frozen GUI smoke includes scheduling controls and native multi-file picker bridge.
