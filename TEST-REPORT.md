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

## 2026-10-23 — Windows CLR 제거 및 아이콘

- Windows GUI를 WinForms/Python.NET에서 번들 PySide6/Qt WebEngine으로 변경. Python.Runtime.dll 및 clr/pythonnet 모듈 제외를 빌드 단계에서 확인.
- GitHub Windows 빌드 39878756790 (f4cf751): 테스트 34개, 실행 파일 패키징, 번들 FFmpeg/ffprobe 및 백엔드 검사 통과.
- Frozen native GUI smoke check passed: 실제 창과 페이지 로딩, JavaScript 대시보드, 폴더 선택 API 등록, Windows 기본 libx265 및 clr 미로드 확인. CI에서 화면 엔진 가속은 --disable-gpu 사용. 사용자 PC의 하드웨어 인코딩은 별도 확인 필요.
- Mac arm64: 새 ICNS 포함, 압축 해제 후 codesign 검증 및 실제 Cocoa 창/JS 브리지 검사 통과.
- 원본 영상, 진행 중 작업 및 기존 상태 폴더에 변경 없음.

## 2026-10-23 — NVIDIA NVENC / GTX 1050 호환 배포

- NVIDIA 사용 검사: 생성한 720p 프레임 12개를 HEVC NVENC로 인코딩, 30초 제한, 실패 상세/로그 표시, 성공 시 UI 인코더 선택. 원본 영상과 대기열은 변경하지 않음.
- Pascal 호환 옵션 p4/bf=0. Windows 번들을 SHA-256 검증한 Gyan FFmpeg 8.1.2로 고정하여 9.x의 NVENC API 13.1 요구를 피함.
- 로컬/Windows Python 테스트 37개 통과. 드라이버 검사 성공/실패/시간초과, 미포함 인코더 및 작업 중 차단은 모의 테스트. JS 선택 검사 8개 통과.
- Windows CI 39889236958 (2869754): 패키징, 번들 도구/백엔드 실행, 실제 Qt 창/대시보드/폴더 선택 API 등록 및 NVIDIA 버튼/옵션 표시 검사 통과.
- 실제 NVIDIA GPU 인코딩은 이 환경에서 측정하지 않음. 사용자 PC에서 NVIDIA 사용 검사와 실제 영상 미리보기로 검증해야 함.

## 2026-10-23 — 예상 시간 및 누적 소요 기록

- 선택 파일/설정으로 등록 전 예상 시간 조회. 등록 시·시작 시 예상값을 별도 보존하여 완료 소요와 비교. 같은 실측 프로필 최근 최대 8개를 사용하며 자료 없으면 미측정 표시.
- 인코딩/검증/미리보기 비교 포함, 대기/앱 종료 시간 제외. 중지·실패·재시도 시간 누적, timing.json을 통해 대기열 제거 후에도 전체 기록/보정 자료 보존. 강제 종료는 마지막 저장 시점까지의 하한 기록이며 추정 표시.
- 로컬 및 Windows Python 테스트 45개 통과. 프로필 구분, 가중 추정, 이력 제거 후 보존, 이전 버전 중복 없는 복원, 재시도 및 오프라인 시간 제외, 부분 미측정 대기열 테스트 포함. JS 검사 8개 통과.
- Windows CI 39892312875 (e23c47f): 번들 도구/백엔드와 실제 Qt 창/대시보드/시간 영역 검사 통과. Mac 배포 ZIP codesign 및 실제 Cocoa 창/시간 영역 검사 통과.
- 격리된 합성 30초 영상 브라우저 실측: 등록 전 예상 약 22초, 실제 전체 처리 약 20초, 미리보기 포함 누적 약 27초. 진행 중 소요 증가/남은 시간 감소 확인. 최종 보완 후 별도 화면에서 등록 시 예상값 보존 확인. 이는 테스트 영상 결과이며 실제 강의 속도는 사용자 PC의 미리보기로 측정해야 함.
- 기존 원본/실행 중 서버는 변경하거나 재시작하지 않았으며 별도 테스트 상태만 사용.

## 2026-10-23 — 실제 환경/구간 편집/짧은 Windows 설치본

- GTX 1050은 초기 사용자 사양의 호환 기준이며 감지 결과로 간주하지 않음. CPU/GPU/드라이버·FFmpeg 조회, 복수 NVIDIA 장치 선택, PC/장치/입출력 디스크별 실측 프로필 구분. Windows 복수 GPU 조회는 모의 데이터로 검증, Mac 화면에서 Apple M4 실제 표시 확인. 실제 다른 NVIDIA 하드웨어의 속도는 측정하지 않았음.
- 시작/종료 유지 구간은 파일별 명시 승인. 편집 병합은 형식 통일도 별도 승인. 합성 영상으로 단독 구간 및 두 파일 편집 병합의 길이/스트림/전체 디코딩을 확인하고 원본 해시 불변 확인. 끝부분 후보 검사는 정지·첫 오디오 무음 신호를 사용하며 자동 자르기/등록/삭제 없음.
- 브라우저 실측: 14.021초 원본에서 승인한 9.021667초 유지, 결과 9.043초 및 전체 디코딩 검사 통과. 미승인 등록 거부 확인. 최종 화면에서 원본 14초/유지 9초 및 예상 시간의 유지 길이 일치 확인.
- 로컬 및 Windows 테스트 53개 통과. 기존 JS 선택 검사 8개 및 전체 JS 구문/시각 입력 검사 통과.
- Windows CI 39896638800 (61c289e): 패키징/백엔드/네이티브 GUI, Inno Setup 생성, 실제 설치 후 4,136개 파일 전수 SHA-256 비교 및 설치 위치의 GUI 실행 통과. 내부 상대 경로 최대 120자. 설치 기본 경로는 사용자 LocalAppData/LS이고 설치 경로 선택은 100자 이하로 제한. 사용자용 ZIP은 짧은 Setup.exe/Readme.txt만 포함.
- Mac 최종 ZIP codesign 및 실제 Cocoa 창/환경·편집 컨트롤 검사 통과. 모든 검사는 별도 테스트 상태/합성 영상만 사용했고 기존 작업을 재시작하지 않았음.

## 2026-10-23 — 일괄 끝부분 검사와 자동 구간 승인

- 선택 파일 전체 순차 검사, 원본 크기/수정시각·설정·검사 버전별 완료 결과 재사용, 중지 후 재개, tail-checks.json 영속 저장. 모든 오디오 트랙의 무음을 검사해 다른 트랙에 소리가 있으면 자동 승인하지 않음.
- 명시적 자동 일괄 승인 옵션은 영상 정지+모든 오디오 무음, 최소 지속 60초 이상, 유지 길이 60초 이상만 적용. 나머지는 검토/후보 없음/실패로 분류. 수동 구간 우선, 자동 등록/병합/삭제 없음.
- Python 57개, JS 선택 8개 및 구문 검사 통과. 캐시 재사용/변경 원본 거부/중지·재개/영속 캐시/짧은 설정 자동 승인 거부 및 복수 오디오 신호 확인 포함.
- 별도 합성 영상 두 개: 각각 180.064초 → 자동 구간 75.064초, 브라우저 일괄 승인 및 두 파일 개별 압축 모두 duration+streams+full_decode 통과. 재실행 시 두 파일 모두 캐시 재사용 확인. 개인 영상은 사용하지 않음.
- Mac 새 독립앱 빌드/서명/실제 Cocoa 창 및 새 일괄 컨트롤 검사 통과. Windows CI 결과는 해당 커밋의 Actions 기록에서 확인.

## 2026-10-23 — 입력 안의 전용 출력 하위 폴더

- 입력 루트 아래 `변환` 같은 전용 출력 하위 폴더를 허용. output-folders.json의 등록 위치와 기존 대기열 출력 위치를 분석에서 제외하며, 출력 먼저 지정 후 분석하면 기존 결과도 탐색 전에 건너뜀. 입력과 같은 출력/입력 상위 출력/출력 안의 입력 파일/상태 폴더 충돌은 거부.
- Mac Python 59개 및 JS 8개/구문 검사 통과. 하위 출력 실제 x265 인코딩·전체 디코딩, 원본 SHA 보존, 재분석 제외, 영속 등록 위치, 기존 대기열 호환, 심볼릭 링크 경계 포함. Windows 테스트용 한글 registry 읽기도 UTF-8을 명시.
- 별도 합성 영상 UI에서 원본/변환에 결과를 저장하고 duration+streams+full_decode 통과. 기존 결과와 새 결과가 존재하는 상태에서 재분석은 원본 1개만 표시함. Mac 독립앱 빌드/서명/네이티브 GUI 통과. 기존 사용자의 실행 중 작업은 변경하지 않았음.

## 2026-10-23 — 읽기 쉬운 저장 이름과 사용자 규칙

- 신규 작업의 기본 이름을 날짜 여부와 무관하게 원본 파일명으로 유지하고 작업 ID 접미사를 제거. 기본 병합/미리보기는 읽을 수 있는 작업 단어만 추가. {name}/{n}/{mode} 규칙 및 직접 이름, 등록 전 이름 조회, 대기열 파일명 강조 표시.
- 기존 파일·대기열 예약·이전 부분/세그먼트 파일까지 고려해 (2), (3) 번호로 중복 회피. Windows 금지 문자·예약어와 긴 이름 조정. 최종 파일이 등록 후 생기면 기존 exclusive publication이 실패해 덮어쓰기를 방지. 기존 작업/파일 이름은 변경하지 않음.
- Mac Python 63개, JS 8개 및 구문 검사 통과. 원본 날짜/한글 이름, 사용자 규칙, 중복·예약·대소문자·부분 파일, 잘못된 규칙 및 실제 변환/병합/원본 불변 포함.
- 별도 합성 영상 UI에서 기존 동명 파일을 보존하고 'AI 마케팅 강의 (2).mkv'와 'AI 마케팅 강의_압축완료.mkv' 두 결과를 생성해 모두 duration+streams+full_decode 통과. 직접 지정한 이름의 등록 전 표시도 확인.
- Mac 독립앱 빌드/서명/실제 Cocoa GUI 및 이름 필드 검사 통과. Windows CI 39923116957의 테스트/설치 검증 기록 참조. 개인 영상과 기존 실행 중 작업은 사용·변경하지 않음.

## 2026-10-23 — OBS 영상 코덱 계열과 자동 설정

- 중앙 codec_presets.py로 코덱/FFmpeg 구현/OS/기본 비트레이트·CRF/속도/픽셀 형식/컨테이너를 공유. Mac VT H.264 HW/SW, HEVC HW, ProRes HW/SW, x264/x265, AOM/SVT AV1, FFmpeg ProRes. Windows NVENC/QSV/AMF의 H.264/HEVC/AV1은 빌드별 표시와 실제 장치 검사로 판단. 실제 Windows GPU 성능/호환 여부는 이 Mac에서 측정하지 않음.
- 선택 시 맞는 컨트롤/기본값으로 전환하며 2프레임 합성 사용 검사. 빠른 전환 시 검사 요청을 이어 처리하고 이전 코덱 결과를 현재 결과처럼 표시하지 않음. HW는 software fallback 금지, VT SW는 software 강제.
- ProRes MOV/PCM, Proxy/LT/422/HQ/4444/XQ, 프로파일별 공간 추정, MOV 이름/중간 병합/최종 검사 지원. H.264/HEVC/AV1은 MKV/SDR 8-bit, SDR 10-bit 입력은 변환하며 HDR 자동 톤매핑은 거부. ProRes MOV 자막/첨부 구성은 유실 대신 등록 거부.
- Python 67개, JS 8개/구문 검사 통과. 새로운 H.264/AV1/ProRes software 실제 roundtrip, ProRes 편집 병합·MOV 입력, 플랫폼/인코더 옵션 포함.
- Mac M4 실제 인코더 10종과 ProRes 3개 구현 × 6개 프로파일 포함 총 25개 합성 영상 변환 모두 duration+streams+full_decode 및 원본 SHA 불변 통과. VT ProRes 프로파일의 실제 결과 Proxy/LT/Standard/HQ/4444/XQ, 422 10-bit 및 4444 12-bit 표시 확인.
- 실제 UI에서 H.264 비트레이트 6000, AOM AV1 CRF32/cpu-used6, ProRes HQ 프로파일/PCM/MOV 자동 전환과 실제 MOV 변환·전체 디코딩 확인. Mac 최종 독립앱 빌드/서명/네이티브 GUI 및 새 컨트롤 확인. Windows 최종 CI 39941497705 기록 참조.
- 기존 원본·대기열·진행 중 작업을 변경하거나 재시작하지 않음. 개인 영상은 사용하지 않았음.


## Windows v0.6.5 regression validation

- Synthetic fixtures and separate temporary state only; no recording-library scans or production queue changes.
- Python 3.12: 150 tests passed (148.415 seconds). The installed Python 3.14 environment also passed the original 149-test run, followed by all three scratch tests and 19 smart-compression tests after the final assertions were added.
- Node: verification selection 8 passed; name-input controls 8 passed.
- Actual Win32 directory handle without FILE_SHARE_DELETE reproduced cleanup denial. Verified synthetic normalized merge remains done with a cleanup warning. Failure/stop cleanup, transient retry, primary-error preservation and legacy-folder ownership are covered.
- Qt source renderer: warning visible, HTML escaped, completed state and result button retained. Final frozen app (Python 3.14, Qt) passed backend and native GUI smoke, including responsive close and stopped backend; no CLR loaded.
- Initial frozen builds exposed foreign Poppler ICU DLL pickup from PATH; clean dependency discovery fixed Qt import. A separate attempt using the tool runtime's embedded Python 3.12 exposed OpenSSL initialization failure; this runtime was not used for the delivered app.
- No GPU performance measurements, long-duration recording runs or forced-power-loss cleanup claims.

- 최종 Windows 설치본 v0.6.5: 격리 설치한 4,102개 파일의 SHA-256이 패키지와 모두 일치했습니다. 설치된 백엔드·Qt 자체 창·정상 종료 검사 통과. 설치된 EXE의 별도 임시 상태에서 합성 영상 2개 형식 통일 병합·전체 디코딩·원본 SHA-256 유지·임시 폴더 제거를 확인했습니다. 운영 앱은 종료/교체하지 않았습니다.


### Windows 읽기 전용 임시 폴더 (v0.6.6)

Windows에서 앱이 생성한 임시 폴더에도 읽기 전용 속성이 붙으면 빈 폴더의 삭제가 WinError 5로 실패할 수 있습니다. v0.6.6은 해당 실행이 소유한 임시 트리를 정리할 때 PermissionError와 읽기 전용 속성을 확인하고, 그 속성만 해제한 뒤 삭제를 다시 시도합니다. 심볼릭 링크·재분석 지점은 따라가지 않으며 원본·최종 결과·기존 폴더를 정리 대상으로 채택하지 않습니다. 실제 잠금/권한 문제의 재시도와 정리 경고는 유지합니다. 합성 읽기 전용 파일·디렉터리 삭제 검사와 기존 잠금·실패·중단·정상 병합 회귀 검사를 수행합니다. 실행 중인 앱은 새 빌드 적용을 위해 중단하지 않습니다.


v0.6.6 targeted validation: four scratch tests passed (read-only tree, actual Win32 directory lock, transient retry/ownership, original-error preservation). Three synthetic engine regressions passed (verified merge with cleanup denied, failure/stop cleanup, mixed-FPS/audio normalized merge). Separate frozen backend and Qt native GUI smoke passed, including responsive close and stopped backend. No active user encoder/verifier was stopped to deploy this change; the new installer is kept separate for installation after active work finishes.


## Windows integration and schedule feedback — 2026-10-27

Integrated origin/fix/compact-tail-copy (01a3ebc) with the Windows scratch cleanup, calibrated x265 fallback and history maintenance changes. Python 3.12 with bundled FFmpeg/ffprobe: 186 isolated tests passed in 303.060 seconds. Existing Node selection/name tests (8 each), maintenance UI guards and new automation UI scenarios passed. An additional HTTP regression verified actionable 400 messages for deleted schedule update/run/remove targets. Source Qt smoke verified maintenance and continuous queue controls together, native close responsiveness and backend shutdown. These are synthetic tests, not GPU throughput or user recording quality measurements. Production frontend-only replacement preserved running status and queue IDs; new backend deployment waits for an idle application.

Final v0.7.1 packaging verification: smart policy version 5 confirmed from the bundled bytecode; bundled dashboard/automation/manual/maintenance assets matched source. Frozen package and isolated installed copy both passed API and Qt smoke checks, including schedule feedback, history maintenance, continuous queue controls and coordinated close. All 4,103 installed files matched the package SHA-256. The ordinary installer is dist/installer-v0.7.1/LS-Setup.exe with SHA256.txt; production backend was not restarted.

## Shared main integration — Mac validation, 2026-10-27

Integrated Windows `codex/schedule-feedback-mac-sync` (`3ae5a67`, already including Mac `01a3ebc`) and established `main` as the shared source baseline. Mac Python 3.14 with the existing FFmpeg/ffprobe: 186 isolated tests in 80.654 seconds, OK with two Windows-only scratch semantics tests skipped (184 executed successfully). The first sandboxed suite could not start the local HTTP fixture; its isolated recheck and the final complete suite with loopback access both passed. Four Node suites passed: automation feedback, maintenance guards, name insertion and verification selection. Source Cocoa smoke passed maintenance/schedule-feedback/continuous-queue controls, responsive close and backend shutdown. No production reset, media mutation, installer replacement or GPU benchmark was performed by this integration. Earlier Windows package/installer evidence is recorded above; Windows execution was not repeated on this Mac.

## ExFAT output and redundant staging retirement — 2026-10-27

Added exclusive copy/hash publication when hard links are unavailable, including Windows unsupported-filesystem error mappings. The complete synthetic suite passed 197 tests in 119.714 seconds with two Windows-only tests skipped on Mac. The final publication/retirement module's 12 tests passed: hard-link and fallback success, existing-target preservation, cancellation, hash failure, cleanup-warning behavior, Windows error mapping, verified reference replacement, original-input exclusion, root containment and change detection. A separate real ExFAT SSD test used only a unique temporary folder and a two-second synthetic video: engine conversion, duration/streams/full decode, direct ExFAT publication, input SHA-256 preservation and .partial removal all passed. No Windows physical-device run was performed for this change.

Legacy Mac delivery retirement is separately user-authorized operational work; its file manifests, paths, logs, hashes and reclaimed-byte reports remain outside Git. It replaces only freshly hash-matched redundant staging media with reference links so a running older application can still open its delivered results. Inputs, SSD destination videos and active encoders are preserved. New native builds must be created to use direct ExFAT publication; existing running encoders are not restarted for deployment.


## 2026-10-27 — Fresh schedule workspace

- Python/FFmpeg regression suite: 204 tests in 165.182 s, OK, 2 Windows-only filesystem checks skipped on Mac.
- Four Node test scripts passed, including new-work confirmation cancellation, server rejection preserving drafts, successful input clearing and codec/output preservation.
- Six isolated scheduler tests cover confirmation, busy/preparation rejection, active/manual/history/media preservation, restart without old claim recovery, new claim recovery and same-file fresh scheduling.
- HTTP coverage includes token/Origin rejection and explicit confirmation on /schedules/new-work.
- Source and frozen Mac Cocoa smoke passed: new control/function present, native bridge loaded, responsive close and backend shutdown. New ZIP passed strict deep codesign verification after extraction; bundled manual includes usage instructions.
- No reset, app replacement or worker interruption was performed on production state. Windows binary build and physical Windows execution were not repeated on this Mac.


## Windows installer from commit 83c1178 — 2026-10-28

Built the committed main source in a fresh PyInstaller cache/work directory. This includes direct exFAT publication and the confirmed new schedule workspace. Python 3.12/bundled FFmpeg synthetic suite: 204 tests in 262.752 seconds, OK with 5 Mac-only migration tests skipped. Automation/maintenance UI and selection/name Node tests passed. Bundled source assets, smart policy version 5 and the publication module were verified. Frozen and isolated installed API/Qt smoke tests passed, including the new-work button, continuous queue and maintenance controls, responsive close and backend shutdown. All 4,103 installed files matched the package hashes. The smoke installer used identical payload files with compression disabled; the delivered installer retains the repository's normal compression settings.

Delivery: `dist/installer-83c1178/LS-Setup.exe`, with SHA256.txt and BUILD-INFO.json. SHA-256: `cb81251b696d95aac673bdf8e46a3bc2d1fd856d33295bad7793698d6f852b8e`. Installer application version remains 0.7.1 as committed; the artifact directory and manifest identify source commit 83c1178. No production app restart, history reset or media mutation was performed. exFAT tests simulate unsupported hard links; these tests do not claim a physical Windows exFAT hardware measurement.


## Illustrated mixed schedule walkthrough — 2026-10-28

Created three disposable 4-second synthetic clips in one test folder and used the real browser dashboard to save one individual group and one approved, normalized merge group. Selected both groups and saved/ran exactly one schedule with no folder or loose-file inputs. Confirmed two done jobs with source counts 1 and 2, two output media files and duration+streams+full_decode verification; original fingerprints were unchanged. Captured and visually inspected 11 documentation PNGs with no personal recording paths or session URLs. Markdown/HTML image paths and the chapter anchor passed static checks; the bundled manual was inspected in the browser. Standalone HTML/assets and the installed manual match the repository copies. Automation/maintenance UI and name-input Node checks passed. Fixed filename/button wrapping on narrow group editor rows and verified the actual layout before recapturing images. No production queue reset, encoder restart or media changes were used for this work.
