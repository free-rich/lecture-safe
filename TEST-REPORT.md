# Validation record

Initial development validation: 2026-10-22 (Asia/Seoul).

## Executed checks

- 30 Python tests passed using Python 3.14 and FFmpeg/ffprobe 7.0 arm64 on Mac mini M4, 24 GB memory.
- Engine tests use temporary synthetic video. They cover 105-file MKV/MP4 scanning, x265 encode, explicit merge approval, Unicode/quoted paths, stream incompatibility, normalized mixed FPS/audio/SAR/container merge, multiple audio/subtitle preservation, output collision, free-space checks, input mutation detection, corrupt/truncated outputs and stop/restart recovery.
- Independent verifier tests cover output/encoder-queue preservation, changed size, hash mismatch, incomplete-job rejection and decode errors.
- 8 JavaScript selection tests passed: untested/interrupted-only filtering, explicit passed/failed selection, active/incomplete exclusion, duplicates and empty cases.
- Live HTTP checks covered token protection, allowed state access, foreign Origin rejection, stop, removal endpoint and duplicate-instance locking.
- Dashboard workflows were checked manually: individual/merge modes and output counts, previews, manual merge approval, queue removal, selective rechecks and selected-duration totals.

## Hardware observations

Mac mini M4 VideoToolbox HEVC succeeded with software fallback disabled. A synthetic 1080p30 20-second excerpt took about 3.42 seconds to encode and 2.24 seconds to validate. x265 medium (4-worker pool), CRF 26 took about 50.65 seconds to encode and 2.22 seconds to validate. These are short synthetic measurements, not a throughput guarantee.

A separate short test using copied excerpts from four locally authorized inputs confirmed normalized merging of approximately 23.976 fps mono MKV and 24 fps stereo MP4 with differing SAR metadata. The merged output passed full decode validation. No private media, filenames, paths, hashes or screenshots are included in this repository.

## Limits

A full library of thousands of recordings has not been processed as an endurance test. Windows UHD 630 QSV and GTX 1050 NVENC have not been validated on physical Windows devices. exFAT/NAS publication is unsupported where hardlinks are unavailable. HDR/10-bit input is rejected. Browser UI checks are manual, not an automated end-to-end suite.

Re-run the documented tests on your machine. Generated local test results are intentionally ignored by Git.

## Native desktop and audio channels

macOS Apple Silicon package: Python and FFmpeg/ffprobe embedded with pywebview; native window and folder-selection buttons verified. A packaged-app API test encoded temporary synthetic video using VideoToolbox with mono and stereo, confirmed 1/2 channels at 48 kHz, passed full decode validation, and preserved input SHA-256. Python suite: 33 passed on Mac; JavaScript selection suite: 8 passed. The final Mac ZIP was unpacked and its signature and frozen backend/tool smoke test passed.

Windows CI exposed locale-dependent decoding of FFprobe output and persisted JSON with Korean paths; both now use explicit UTF-8. Windows build status and downloadable artifacts are recorded in the associated GitHub Actions run. Physical UHD 630/GTX 1050 and interactive Windows GUI remain unverified on the user's laptop.

Windows CI run 39700927672 completed successfully: all 33 Python tests passed on Windows x64/Python 3.12, the executable was packaged, and the frozen backend/bundled-tools smoke test reported platform=win32, frozen=true and server_ok=true. The distributable artifact was produced. This does not replace an interactive UI or physical GPU test on the user's Windows laptop.
