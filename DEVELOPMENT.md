# Development and handoff

Mac·Windows에서 이어서 개발하려면 [작업 인계 문서](HANDOFF.md)를 먼저 읽으세요. 최신 작업 브랜치·격리 실행·미해결 사항을 포함합니다.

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
- QueueRuntime dispatches FIFO into 1/2 slots. Automatic mode drains newly appended pending work; legacy Engine.start() without automatic keeps snapshot semantics for callers/tests. HTTP Start and schedule auto-start explicitly enable the common queue.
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


## History maintenance (v0.6.8)

POST /clear-completed removes only done rows under Engine.lock, capturing completion fingerprints before removal. Media, scheduler ledger, completion exclusions, timing and independent recheck history survive. It is safe while another job runs; active/pending/failed/interrupted rows retain identity.

POST /reset requires literal confirmed=true and the normal token/Host/Origin validation. maintenance.py acquires the preparation lock without waiting, then scheduler/verifier/main-engine/verifier-engine locks, and rejects any active encoder, subprocess, tail analysis, codec check, schedule preparation or verifier. No stop method is called. Verifier.enqueue holds its lock around both the main snapshot and enqueue so stale pre-reset jobs cannot reappear afterward. Reset empties queue, timing, catalog, completion fingerprints, destinations, tail/smart caches, groups/schedules/ledger and both verifier state stores. Only recognized app log/manifest/preview filenames in the exact state roots are unlinked; symlinks, media references, unknown files/folders and all recording/output media are preserved. Live discovery, app lock and installation identity remain valid. Locked log cleanup is reported separately. Browser reload returns form/default selections to initial state.

maintenance-ui.js provides separate confirmation prompts and buttons; initial reset availability waits for recheck-service state. Never exercise these endpoints on a user's production state just to test/deploy the feature. Validate with isolated synthetic state, restart persistence and authentication tests; frozen GUI smoke checks both controls.

## Scheduling service

`scheduling.py` owns `schedules.json`, stable-file observations, explicit ordered review groups and a durable fingerprint ledger. A shared preparation lock serializes scans/enqueues with scheduler preparation; it reuses the single Engine and restores its interactive catalog after preparing jobs. Watch scans wait for every same-day sibling to settle. Date grouping uses filenames and the immediate parent directory. No date means an individual job; late segments remain under review. An optional custom group preserves the selected file order across dates.

Queue entries carry `schedule_origin` before Engine.save, so startup can recover an enqueue claim if scheduling state was not saved. The ledger survives queue and schedule removal. A changed approved source fails registration; groups never silently refresh an approval. Per-file enqueue success is committed before the next file. No automatic failed/interrupted retry. Legacy `Engine.start(job_ids=...)` can restrict an internal finite run, but schedule auto-start and HTTP Start now drain the common FIFO with automatic=True; resume_interrupted=False protects user-stopped jobs. A stop request pauses the scheduling service to avoid immediate restart. Runtime JSON and discovery tokens must not enter Git.

The existing loopback token/Host/Origin checks protect `/schedules`, `/schedules/save`, `/schedules/run`, `/schedules/approve`, `/schedules/toggle`, `/schedules/remove`, `/schedules/pause`. Mutations use JSON POST with X-Token. Read definitions with GET /schedules. Save fields are name/folders/files/output/options/mode/at/auto_start/custom_merge; `mode` is manual/once/watch, `at` is a local ISO datetime. Approval requires sid, group, ordered paths, merge, approved, normalize. Endpoint details are implemented in Scheduler.create/action; never send private tokens to a remote automation service.

For a standalone headless service, run the packaged desktop executable with `--background` (no Python installation required); discover its tokenized localhost URL through the state directory's connection.json. For source development: `python desktop.py --background --state /dedicated/state`. Keep the process alive and host awake; no OS scheduler is installed. The headless flag suppresses the native window but uses the same guard/state/API. Windows installer includes an explicit Background shortcut. Closing a browser tab does not stop the headless service. GUI closing warns when schedules exist. Run `python -m unittest discover -s tests` plus the Node selection tests; the frozen GUI smoke includes scheduling controls and native multi-file picker bridge.


## Smart compression policy

`smart_compression.py` provides optional per-job `strategy=smart|copy|manual` and `smart_quality=text|balanced`. HTTP enqueue and new schedule endpoints default to smart/text; direct Engine.enqueue and previously persisted jobs/schedules without strategy retain manual compatibility. Existing jobs are never rewritten during upgrade. The UI defaults to smart/text and saves both fields in new schedules.

Classification is intentionally conservative. Compact files use stream copy only when exact stream signatures match, whole duration is selected and original audio is preserved. All-large jobs calibrate full-resolution samples on three frame-aligned windows and three quality levels, using normal and edge SSIM. These metrics are proxies, never OCR guarantees. Use actual encoder quality controls (VT -q:v, x265 -crf, NVENC VBR CQ with b:v 0, QSV global_quality with b:v 0), not a shared fixed bitrate. Chosen trials must pass every window and forecast at least 10% savings. The full output is checked again; poor savings fall back to stream copy when permitted or ReviewRequired otherwise. Final ordinary validation still decodes the entire result.

Compatible H.264 mixed groups retain compact original segments and encode only the large members with corresponding H.264 quality settings, then concatenate by stream copy. No forced normalization or small-file reencoding occurs. Require original signatures, original audio and no cuts; other mixed groups become needs_review. Verify compact decoded frames remain identical in hybrid tests. Review failures do not stop unrelated queue entries and are not automatically retried. Full-file hashes/fingerprints and exclusive publication rules remain unchanged.

Calibration shares the encoding worker and cancellation event (no background encoder racing with active user work); standalone result rechecks remain independent. Cache identities include source fingerprints, policy version, environment, encoder/GPU, quality tier, preset, audio, trim and normalization. Store metrics in smart-cache.json and queue.json; dashboard snapshots omit detailed sample arrays to keep frequent polls smaller. Timing profiles distinguish smart strategy/action/rate from old fixed-rate jobs. Scratch clips are generated one at a time under registered output directories and removed after metrics. Needs-review outputs are not published. All-cache and sample policies are optional fields for old queue compatibility.

Policy v4 extends only x265/balanced calibration with CRF 20/17 when all initial 29/26/23 candidates fail quality. It does not lower SSIM/edge thresholds or relax the 10% projected/actual savings guards. It leaves ordinary successful calibration at three candidates. Record trials and thresholds before attempting preservation, so an edited merge that cannot be copied retains diagnostic scores with action=review. Do not deploy by restarting a live worker; existing packaged processes retain their loaded policy until a safe restart.

Tests cover packet preservation in single compact copies, decoded-frame identity and 44.1kHz audio preservation in compact merges, compatible hybrid groups, review-and-continue for incompatible groups, cache reuse, per-encoder quality arguments, real calibration scores and actual-size fallback. Synthetic text/motion matrices on Mac must be reported separately from untested Windows hardware performance.


## Editable automation groups (v0.6)

`automation.py` owns durable virtual definitions in schedules.json.library; `automation-ui.js` supplies folder/file selection, group CRUD/split/combine and schedule editing. No source file moves. A revision change invalidates ordered membership approval; existing queued/running snapshots remain unchanged. Scheduler group_ids reference definitions but materialize fingerprinted candidate snapshots. Legacy schedules without optional keys retain previous behavior.

Schedule definitions carry normalization, grouping, tail policy and output-tree preservation. Explicit groups override folder-derived classification; repeated library membership is rejected. Folder/date/chapter buckets are proposals, not implicit approval. Preparation serializes with tool/scan analysis and stops before starting each next group when auto-start is enabled. Tail review records preserve per-source duration and allow explicit range approval; automatic policy only uses eligible trailing freeze+all-audio-silence candidates. Filter cuts to the actual batch before enqueueing, and prioritize existing explicit user cuts.

Edits affect future plans only; deletion preserves jobs/media. Explicit pending cancellation runs under Engine.lock, marks cancelled and releases those pending ledger claims. Worker status checks and transition to encoding also use that lock. Cancelled claims must not be recovered on startup. Reprocessing requires explicit confirmation, rejects active/pending/interrupted duplicates, and supersedes prior candidate claims. Failed candidate approvals can be corrected in place. Missing/changed sources cannot silently inherit old approval.

Automatic smart compression now calibrates compact trimmed/audio-converted/normalized groups rather than unconditionally rejecting them. Exact copy/hybrid remains preferred when eligible; existing pixel-format/fps/quality/savings checks and actual-size guard remain in force. No promise that arbitrary low-bitrate edits can safely become smaller.

`manual.html` and `manual-images/` are bundled and served by authenticated /manual and strict PNG routes. The guide's screenshots use synthetic recordings only and contain no session URLs/tokens. They are documentation assets explicitly requested by the user, not production screenshots. Keep the illustrated manual and real controls synchronized.


## Browser-compatible local picker (v0.6.1)

`local_picker.py` lists only immediate directory entries and optional supported media names; `file-picker.js` provides a modal with local roots/drives, parent/path navigation, search/pagination, multiple-file selection, cancellation and explicit non-overwriting child-folder creation. POST /browse and /create-folder retain token/Host/Origin checks. No media bytes are uploaded or returned. These metadata operations do not acquire/stop the encoding worker. Folder buttons must remain visible without a pywebviewready event; prefer native dialogs when the bridge is available and fall back after bridge failure. Native smoke tests assert picker methods plus visible input/output buttons.

Name template quick insertion buttons use selectionStart/selectionEnd and setRangeText; keep caret/focus, paired selection wrapping, and dispatch input for preview. Literal braces retain Python Formatter escaping (`{{`/`}}`). Do not silently reinterpret unknown fields or weaken portable filename sanitization. Run `node tests/test_name_input.cjs` and `python -m unittest tests.test_naming` for this flow.

Desktop closing handlers must return immediately. CloseController performs activity checks, confirmation and backend shutdown on its worker, then permits the final destroy event. Never invoke a blocking native confirmation API or server shutdown from events.closing. Native smoke checks service evaluate_js from the confirmation worker and require backend completion on close; unit tests cover cancel/retry, coalescing and cleanup errors.

Completed.capture persists successful non-preview full-decode job source fingerprints and output fingerprints to completed-sources.json separately from queue lifetime; scan opt-in exclusion checks both filesystem fingerprints before skipping ffprobe. Missing/changed source/result stays visible. Catalog removal only prunes current rows and whole candidate groups; never modify jobs, media or group library. Dashboard reconciliation clears removed selections/cuts and merge approval.


## Windows scratch cleanup (v0.6.5)

`scratch.workspace` owns a unique mkdtemp directory beneath the registered output directory per attempt. Calibration, normalized merge and hybrid merge use finally-based cleanup on success, review, failure and stop. Directory removal retries transient OSError four times; persistent failure becomes an optional cleanup_warnings job field shown in the dashboard and log. It must not replace encoding/validation errors or turn a verified publication into a failed job. Never adopt or recursively delete a legacy folder based solely on a name. Existing queues, outputs and scratch folders are unchanged. Crash recovery of abandoned scratch is not automatic.

Regression coverage includes synthetic normalized merge with cleanup denied, failure/stop cleanup, transient retry, legacy-folder preservation, and an actual Win32 CreateFile directory handle without FILE_SHARE_DELETE. Run all Python tests with FFmpeg/ffprobe and inspect the frozen dashboard with GUI smoke. Installation verification uses a separate temporary installation/state, never the active production installation.


Windows packaging limits the PyInstaller subprocess PATH to the selected Python interpreter/base and Windows directories. Qt hooks supply binding-specific DLL directories. A globally available Poppler/Conda ICU can otherwise be bundled in place of Windows ICU and cause QtCore DLL procedure lookup failures in frozen apps while source execution works. Do not copy unrelated ICU DLLs into the distribution. `/DSmokeInstall` builds an isolated installer without uninstall registration or shortcuts, for testing without changing an existing installation. Ship the ordinary installer, never the smoke installer.


### Windows 읽기 전용 임시 폴더 (v0.6.6)

Windows에서 앱이 생성한 임시 폴더에도 읽기 전용 속성이 붙으면 빈 폴더의 삭제가 WinError 5로 실패할 수 있습니다. v0.6.6은 해당 실행이 소유한 임시 트리를 정리할 때 PermissionError와 읽기 전용 속성을 확인하고, 그 속성만 해제한 뒤 삭제를 다시 시도합니다. 심볼릭 링크·재분석 지점은 따라가지 않으며 원본·최종 결과·기존 폴더를 정리 대상으로 채택하지 않습니다. 실제 잠금/권한 문제의 재시도와 정리 경고는 유지합니다. 합성 읽기 전용 파일·디렉터리 삭제 검사와 기존 잠금·실패·중단·정상 병합 회귀 검사를 수행합니다. 실행 중인 앱은 새 빌드 적용을 위해 중단하지 않습니다.
## Continuous queue execution

queue_runtime.py owns the dispatcher and thread-local execution contexts (stop/proc/progress/clock). There is still exactly one Engine and one shared state lock. Workers mutate a private job copy and publish under Engine.lock in save(), preserving server-side user_paused state. Shared smart cache reads/mutations and persistence use the same lock. CSV, queue, timing and completed history are serialized. Each job owns its log, scratch/output paths and process; verification service remains independent.

Idle dispatchers exit so scan and schedule preparation can run. Enqueue under lock restarts automatic dispatch without an exit/enqueue lost-wakeup race. Settings distinguish default off from user-paused off, so schedule polling cannot silently reactivate user-paused dispatch. Explicit schedule run clears that veto; it never auto-resumes interrupted/user-paused jobs. Global HTTP Start explicitly resumes those jobs. Slot reductions only affect new dispatch. Timing profiles distinguish concurrency configuration; mixed runs do not calibrate ETA. Parallel wall-clock ETA uses a FIFO finish-time heap only when every included job has a measured remaining estimate; otherwise it stays unknown. It never divides single-job speed by slot count.

Compact prefix preservation: smart.can_copy accepts approved zero-start tail cuts only for compact sources with identical signatures and original audio. Engine.enqueue permits this narrow smart merge without normalization. copy_prefix_merge remuxes each trimmed prefix, verifies its signature/duration, concatenates the original/remuxed streams, and always removes its owned scratch clips. The final ordinary full decode and exclusive publication still apply. Start cuts, incompatible streams, audio conversion, previews and explicit strategy=copy editing retain prior restrictions. Copy growth guard uses original total bytes for variable-bitrate prefixes, not a duration-proportional estimate. Policy cache version 4 invalidates prior edited decisions.

Mac archive delivery: remove only AppleDouble sidecars from the staged bundle before signing, exclude resource-fork/extended-attribute preservation when zipping, and verify the app after extracting the produced ZIP. A signed pre-archive staging bundle alone is insufficient: Finder metadata/sidecars from a synced workspace can invalidate extracted nested framework seals. Application source/media/state are not removed by this staging cleanup.


## Schedule feedback and Mac integration (v0.7.1)

Missing schedule/library IDs raise actionable ValueError instead of empty StopIteration. Group and schedule edits supersede unqueued tail_review snapshots as well as review/approved/failed. The group apply button saves the revision then requests linked schedules; without links it creates a group-only manual schedule after clearing unrelated draft inputs. Existing queue snapshots/ledger remain immutable. Browser reconciliation preserves draft inputs when a deleted editor target disappears. Preview never mutates state. Run node tests/test_automation_ui.cjs as well as existing Node checks. Windows scratch ownership/cleanup and history maintenance coexist with QueueRuntime; reset also restores queue dispatcher settings. Compact prefix merge uses owned scratch.workspace, never adopts a legacy copy-segments directory.

Combined smart policy uses cache version 5 so neither platform's version-4 decisions are reused under the merged policy.


## Direct output on exFAT and legacy staging retirement

publication.publish keeps the hard-link publication path on supported filesystems. On unsupported-link errors it exclusively creates the destination, streams from the already validated .partial, fsyncs and verifies size/SHA-256 before removing the partial. Existing targets are never replaced. Failure/cancellation preserves the part and best-effort removes only the incomplete destination inode created by this attempt. Cleanup failure after successful publication is a warning, not a failed valid result. The fallback is not atomic against power loss: a visible name is complete only once the queue records done. Scratch media stays beside the explicitly selected output, with no checkout staging fallback on Mac or Windows.

retire_staging_copy is an explicit migration helper for a legacy Mac app plus an external delivery workflow. It allows only configured staging/output roots, excludes supplied input paths, freshly hashes both copies, checks fingerprints, and atomically replaces only the redundant staging copy with a tiny reference link. It never deletes the SSD destination or active encoder files. The helper is not the Windows publication path and needs symlink support. Production use requires user authorization and a verified delivered-job manifest. Result hash mismatches preserve the staging copy. A legacy metadata-only completed-file index may need a recheck after relocation because the target filesystem can have different timestamp precision.

## Schedule fresh workspace

POST /schedules/new-work requires confirmed=true and the existing authenticated loopback checks. It acquires the preparation and engine locks, clears schedule/library/ledger state, cancels only pending schedule-origin jobs, and preserves active workers, manual jobs, history and media. Persisted ignored_job_ids prevent old queue origins from restoring cleared claims on restart; new job claims still recover normally. The dashboard clears drafts only after API success and retains codec/output settings. Never exercise this action against production state for testing.


## Illustrated mixed schedule guide

The manual chapter mixed-schedule demonstrates one individual source and two explicitly approved merge sources from the same folder, two saved groups and one group-only schedule. The 10–18 mixed PNG assets are user-requested documentation screenshots of disposable synthetic media, with no personal recording paths or session URLs. Keep Markdown image paths relative to docs/ and HTML image paths relative to the root manual. Group-file rows wrap buttons and reserve a readable filename width on narrow windows; no scheduling behavior changes. Validate the real isolated UI flow produces exactly one schedule and two full-decode-verified outputs, and inspect both the new images and bundled /manual rendering. Do not run resets on production to demonstrate this guide.


## NVENC quality profile with 1080p ceiling

`hevc_cq_nvenc` is a separate codec_presets key (FFmpeg encoder `hevc_nvenc`, rate-control kind `cq`, default CQ 32, preset p5). Keeping it separate from `hevc_nvenc` leaves persisted bitrate jobs untouched. Profiles may declare `max_size` and `hwaccel`. For manual jobs with `max_size`, enqueue stores optional `scale_to` (even size fitted into 1920x1080, or 1080x1920 for portrait) and the expected video size, so ordinary validation checks the downscaled result. Mixed fitted resolutions in one merge are rejected. The scale filter is applied to ordinary encodes, normalized merge parts and preview SSIM (source scaled to the result size). `-hwaccel cuda` is added only for profiles declaring it, without forcing GPU frame output, so CPU filters and software-decoder fallback keep working. Full post-encode validation still decodes on the CPU. Space reservation for `cq` uses 1.25x source bytes instead of the CRF 2x reserve. Tests: `tests/test_nvenc_cq.py` (options, fitting, command construction, and a real x265 run through the same scale/validation path; NVENC itself requires a physical NVIDIA device).

`hevc_quality_videotoolbox` is the Mac counterpart: FFmpeg `hevc_videotoolbox`, kind `vtq` (`-q:v` 1–100 stored in the existing `crf` field, default 55), hardware only (`-allow_sw 0`), `-hwaccel videotoolbox`, same `max_size`. The default q:v is a starting point, not calibrated against NVENC CQ 32; measure on the target Mac. Windows enqueue still rejects VideoToolbox profiles.

## Automatic merge planning

`merge_planner.py` is pure (no I/O): it parses OBS start times from file names, adds real durations, and classifies clusters as single/auto/review. `plan_import.py` reads the analysis CSV (배치, 카테고리, 강의, 원본경로, 길이(분), 해상도, 출력폴더), optionally remaps paths for another computer (Mac shared drive), and saves library groups: auto clusters `approved=True`, review clusters `approved=False`, singles as one non-merge group per output folder, plus one manual schedule per batch with the device's encoder preset. Endpoints: `/plan/preview`, `/plan/import`. Tests: `tests/test_merge_planner.py` (synthetic files only). The dashboard's 경로 매핑 textarea (`qcMap` in `queue-control-ui.js`) sends `path_map` as `[[from,to],...]` (one `from => to` per line; `->` and `→` also accepted), applied to source paths and output folders; the text is remembered in localStorage only. Test: `node tests/test_queue_control_ui.cjs`. When a path map is given, `plan_import.fit_unicode` keeps a path whose spelling exists and otherwise tries the NFD/NFC form, because a Windows share mounted on a Mac can open Korean names only in NFD while CSV text is NFC (46 of 72 sampled paths). Unknown paths are left unchanged. `pathfit.py` rebuilds each component from the folder listing (whose NFC form matches), because which spelling a Mac SMB mount accepts changes with the client's name cache; it does this component by component and `make_dirs` replaces `Path.mkdir(parents=True)` when `Engine.enqueue` creates the output folder: without it a Mac could not create or reuse Korean folders on the share ("File exists"/ENOENT after creating them). Low-bitrate policy: `plan_import.is_low_bitrate` (<= `LOW_BITRATE_KBPS_1080P` = 1300 kbit/s at 1080p30, scaled by pixel count, unknown size/duration never low) marks single files and merge groups made only of such files; `apply` saves them with `strategy=copy`, `audio_mode=preserve` and a supported HEVC encoder key, so they are copied or merged without re-encoding (a quality-targeted encode made two 1 Mbit/s lecture files 17% larger). Mixed groups and everything else keep the device preset. Copy merges need identical stream signatures; otherwise the job asks for review instead of re-encoding.

## Whole-queue pause and progress export

`suspend.py` freezes/thaws child processes. `QueueRuntime.pause_all(mode)` sets `hold` (persisted in queue-settings.json as optional keys) and, for `suspend`, freezes every active FFmpeg; `run_process` freezes processes spawned while `_frozen`, and `Engine.terminate` thaws before SIGTERM so stop works on a frozen job. `_dispatch` starts nothing while `hold`. `set_watch_apps` starts a watcher thread (`_watch`) that pauses only when it sees a listed program and resumes only its own pause. Endpoints: `/queue/pause`, `/queue/resume`, `/queue/watch`. `progress_export.py` writes `<device>.json` to a shared folder (`/progress/config`) and `/live`, `/live/status` render all devices. Tests: `tests/test_queue_pause.py` (Linux /proc process state; Windows NtSuspendProcess and macOS need physical-device checks), `tests/test_progress_export.py`. UI: `queue-control-ui.js`.

## Tail check for plan imports (freeze + silence)
- `plan_import.apply` now creates schedules with `tail_policy='auto'` (override with `tail_policy` in `/plan/import`). Cuts are applied automatically only when video freeze and all audio tracks are silent to the end; a single signal goes to tail review.
- `editing.analyze` widens the lookback (x2, up to the whole file) while a freeze/silence reaches the window start, so multi-hour dead tails are found. Windows over 3600 s read key frames only (`-skip_frame nokey`) and accept a freeze end within 30 s of EOF.
- `strategy='copy'` accepts approved tail cuts (start must be 0). The cut is done inside the concat step with `outpoint`, so MP4 and MKV inputs are never mixed (mixed time bases broke concat timestamps). It may drop the last few reordered frames at a cut.

Second launch: when the instance guard is held, `desktop.py` only checks that the running instance answers and exits. It does not open the default browser, so the native window stays the only control surface on a queue. Set `LECTURE_SAFE_OPEN_BROWSER=1` to restore the old behavior.

Stall watchdog: `Engine.run_process` watches the FFmpeg `-progress` output. FFmpeg prints about twice a second, so 10 minutes without any line (default; `LECTURE_SAFE_STALL_SECONDS`, 0 disables) means a hung encoder or decoder. The process is terminated, `STALL` is written to the job log and the job fails with a 'FFmpeg 정체' message so the queue continues; retry is manual. Time frozen by the whole-queue pause or while stopping does not count. A real hang at 99.9% once blocked a queue for four hours.
