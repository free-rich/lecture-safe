# Mac·Windows 작업 인계

최신 통합: 2026-10-27 (한국 시간). Windows의 Codex/Claude Code에서 이 파일부터 읽으세요. 이전 채팅 없이 이어서 개발할 수 있도록 정리했습니다.

## 추가 인계: NVENC 화질(CQ) · 1080p 제한

2026-10-30, `feature/nvenc-cq-1080p`: 수동 설정에 `hevc_cq_nvenc`(NVENC HEVC, VBR CQ 32, p5)를 추가했습니다. 1920x1080보다 큰 원본은 비율 유지 축소, CUDA 디코딩 우선(실패 시 CPU), 공간 예약 1.25배입니다. 기존 `hevc_nvenc` 비트레이트 작업과 스마트 모드는 바뀌지 않습니다. 검증: Linux FFmpeg 합성 영상으로 전체 Python 209개(최초 커밋 기준)(Windows 전용 2개 건너뜀)·Node 4개 통과. 실제 GTX 1660 SUPER에서 이 프로필의 본 작업은 아직 실행하지 않았습니다. Mac용 `hevc_quality_videotoolbox`(VideoToolbox `-q:v`, 기본 55, 1080p 제한, VideoToolbox 디코딩)도 같은 브랜치에 추가했습니다. 실제 M4 Mac에서의 화질·속도는 아직 측정하지 않았으며 q:v 기본값 55는 2026-10-31 M4 5분 미리보기(02. ChatGPT 왕초보 강의, 원본 약 220 MiB)로 정했습니다: q:v 50=36.7, 55=39.8, 60=46.1, 65=53.8, 70=68.4 MiB, 인코딩 33초/5분(약 9배속), 검증 8~11초. PC NVENC CQ32는 같은 구간 23.8 MiB(인코딩 47초, 검증 30초)로 Mac이 약 1.9배 큽니다. 검증 수치는 전체 211개(Windows 전용 2개 건너뜀)로 갱신됐습니다. 사용자의 별도 수동 시험(5분 조각, `-cq 32`)에서는 원본 대비 21~43%(1440p 25%) 크기였습니다.

### FFmpeg 번들과 NVIDIA 드라이버 (2026-10-31 실측)

GTX 1660 SUPER · 드라이버 591.86에서 번들 Gyan **8.1.2 essentials**의 `hevc_nvenc`가 `Driver does not support the required nvenc API version. Required: 13.1 Found: 13.0` / `minimum required Nvidia driver for nvenc is 610.00`으로 실패했습니다. 같은 PC에서 WinGet Gyan **8.1 full_build**는 `hevc_nvenc -rc vbr -cq 32`가 동작했습니다. 따라서 CI 주석의 “8.1.2는 Pascal/구형 드라이버 호환” 가정은 이 환경에서 성립하지 않습니다. 로컬 빌드는 동작이 확인된 FFmpeg를 번들하고, CI 번들 버전 변경은 실제 구형 드라이버 PC에서 확인한 뒤 결정하세요.

## 추가 인계: 스케줄 새 작업

2026-10-27, `feature/new-schedule-work`: 스케줄 영역 제목 바로 아래 **이전 스케줄 비우고 새 작업** 추가. 확인 후 이전 일정·후보·저장 그룹·ledger와 화면 입력/선택/자르기 초안을 비우고 pending인 스케줄 작업만 cancelled로 전환합니다. 실행 중·수동 대기열·완료 이력·미디어는 유지합니다. 기존 schedule_origin은 유지하되 ignored_job_ids로 재시작 때 이전 claim 복구만 제외합니다. 코덱과 출력 폴더는 유지합니다. 분석/준비 중에는 거절하고 입력을 보존합니다.

검증: Python 204개(Windows 전용 2개 건너뜀), Node 4개 스크립트, 소스·패키지 Cocoa smoke와 ZIP 재추출 서명 검사가 통과했습니다.

실제 실행 중 앱에는 초기화 요청이나 교체를 하지 않았습니다. 새 Mac 패키지는 별도로 빌드하고 임시 테스트 상태로 검증합니다. Windows는 공통 소스에 반영되며 이번 Mac 환경에서 Windows 실행파일을 빌드하거나 실제 Windows 실행을 검증하지 않았습니다.

## 추가 인계: 작은 영상의 승인된 끝부분 복사 자르기

2026-10-25, `fix/compact-tail-copy`: 자동 모드에서 이미 작은 호환 영상의 시작 0초·끝부분 편집은 원본 스트림을 복사합니다. 여러 파일은 각 승인 prefix를 임시 MKV로 remux하고 길이·signature를 확인한 뒤 복사 병합합니다. 시작점 이동·오디오 변경·서로 다른 스트림은 이 예외에 포함하지 않습니다. 최종 전체 디코딩·원본 fingerprint·배타적 출력을 유지합니다. 스마트 캐시 정책은 4로 올렸습니다.

Mac FFmpeg 합성 영상 전체 164개 테스트가 301.087초에 통과했습니다. 추가 검사는 단독 prefix의 압축 패킷 보존, 병합 prefix의 디코딩 프레임 일치·scratch 정리·원본 불변·전체 디코딩입니다. 새 Mac 앱의 Cocoa 네이티브 smoke와 종료 검사도 통과했습니다. Windows 실제 패키지/하드웨어 검사는 이번 변경에 대해 수행하지 않았습니다. 이전 v0.7.0 릴리스에 이 수정이 포함됐다고 가정하지 마세요.

사용자가 승인한 실제 녹화 처리는 저장소 밖 별도 상태의 독립 앱으로 진행하며, 소스·원본·출력은 분리합니다. 개인 경로/그룹/로그/스크린샷/진행 보고서는 Git에 포함하지 않습니다. 실행 작업을 배포 목적으로 중단하거나 같은 상태에 두 번째 Engine을 만들지 마세요.

## 현재 동기화 기준: main (2026-10-27)

Mac `fix/compact-tail-copy`의 `01a3ebc`와 Windows `codex/schedule-feedback-mac-sync`의 `3ae5a67`을 통합했습니다. 두 플랫폼은 앞으로 `origin/main`을 공통 기준으로 사용합니다. 아래의 이전 작업 브랜치·릴리스·검사 기록은 당시의 이력이며 최신 체크아웃 안내보다 우선하지 않습니다.

기존 저장소는 먼저 `git status`로 작업을 확인·보존하고, 깨끗한 상태에서 `git fetch origin`, `git switch main`, `git pull --ff-only origin main`을 사용합니다. 새 수정은 main 기준 작업 브랜치에서 수행하고, 관련 검증을 마치면 AGENTS.md에 따라 커밋·푸시합니다. 기본 브랜치로의 병합은 사용자가 요청하거나 승인한 범위에서 수행합니다. 실행 중인 앱/인코더의 소스·설치본 교체를 위해 작업을 중단하지 않습니다.

## 1. 현재 작업과 다음 할 일

이번 요청은 **기존 수동 대기열을 스케줄이 건너뛰지 않게 하기, 자동 이어 처리, 동시 1개/2개 및 작업별 중지·재개**입니다. 구현과 검증을 진행했고 아래에 상세 동작을 기록했습니다. 코드 기준점은 `ab4c29d523ab4b2776c9a4fdbe46462efed66175`이며 이 인계 문서는 그 뒤의 문서 커밋입니다.

### 새 대기열 사용법

1. ‘4. 대기열 → 자동 처리 시작 / 중단된 작업 재개’를 누르면 수동·스케줄 작업을 공통 등록 순서로 처리합니다. 기본 동시 수는 1개입니다.
2. ‘대기열 자동 이어 처리’가 켜져 있으면 실행 중 추가한 작업, 비어 있던 대기열에 나중에 추가한 작업, 재시도 준비한 작업도 이어집니다.
3. 자동 끄기는 현재 작업을 유지하고 다음 변환 시작만 막습니다. 스케줄 폴링이 임의로 다시 켜지 않습니다. 스케줄을 명시적으로 실행/저장하고 실행하면 실행 의도를 다시 허용합니다.
4. 동시 작업 수 2개를 선택할 수 있습니다. 감소해도 실행 중 작업을 강제 종료하지 않습니다. 한 GPU에서 2개 인코더가 지원되는지와 실제 속도는 대표 미리보기 두 개로 확인하세요. 2배 속도를 보장하지 않습니다.
5. 각 행 ‘이 작업만 중지 / 이 작업만 재개’는 다른 작업을 유지합니다. 사용자 중지와 interrupted는 스케줄이 자동 재시작하지 않습니다. 전체 시작/재개는 명시적으로 재개합니다. 중지 처리 중이라면 완료 후 다시 시작합니다.
6. 전체 ‘중지’는 실행 작업 모두와 스케줄 자동화를 멈춥니다. ‘전체 자동화 일시정지’는 스케줄 준비만 멈추며 이미 등록된 대기열은 별도로 처리됩니다.
7. 재개는 파일/병합을 처음부터 처리합니다. done/failed/needs_review를 무조건 다시 실행하지 않습니다.
8. 진행률·소요·로그는 작업별입니다. 동시 처리 시간 합계는 겹친 시간을 포함하므로 벽시계 경과와 다릅니다. 모든 대상 작업에 동시 설정과 맞는 실측 자료가 있으면 현재 진행률과 FIFO 슬롯 배정으로 전체 남은 시간을 추정합니다. 자료가 없으면 미정이며 단순히 2로 나누지 않습니다.

### 배포 차단 사항 — 권한 변경 미승인

Windows CI에서 테스트·패키지·설치 검증은 통과했지만, **Actions 아티팩트 저장공간 한도**로 설치 파일 업로드가 실패했습니다. 기존 파일은 삭제하지 않았습니다.

설치본을 초안 릴리스에 직접 업로드하기 위한 Actions `contents: read` → `write` 확대가 **자동 승인 검토에서 거절**됐습니다. 이유는 지속적 저장소 쓰기 권한 확대의 범위가 사용자의 명시적 승인을 받지 않았다는 것입니다. **권한과 워크플로는 변경하지 않았고 현재 `contents: read` 그대로입니다.**

수동 배포용 Windows 작업에만 쓰기 권한을 부여하고 기존 초안 릴리스에 업로드하는 방안은 사용자 승인 대기입니다. 이 문서는 권한 승인이 아닙니다. 다른 토큰/비밀/간접 실행으로 거절을 우회하지 마세요. 로컬 Windows 빌드 자체는 기존 개발 절차대로 가능합니다. 현재 제공된 Windows 설치본의 버전과 새 0.7.0 소스를 혼동하지 마세요.

### 이전 Windows 오류 후속

사용자가 Windows에서 오류가 발생해 **Windows PC에서 소스를 받아 직접 재현·수정**하려고 합니다. 이번에 새로 발생한 오류의 메시지·발생 화면·재현 순서는 아직 전달받지 않았습니다. 아래 과거 문제 중 하나라고 단정하지 말고, 먼저 현재 설치 버전과 새 오류 내용을 확인하세요.

1. `AGENTS.md`, `README.md`, `DEVELOPMENT.md`, `DESKTOP.md`를 읽습니다.
2. 현재 설치 버전, 자체 창/외부 브라우저 여부, 누른 버튼, 기대/실제 결과, 오류 전문을 확보합니다.
3. 별도 테스트 상태 폴더와 합성 영상으로 재현합니다. 기존 운영 상태를 초기화하거나 대기열을 지우지 않습니다.
4. 원인을 수정하고 관련 검사, Windows 패키지 및 설치 후 재현 검사를 수행합니다.
5. 변경·검사·남은 한계를 보고하고 소스와 설치본을 전달합니다. 코드 변경 시 버전과 릴리스 설명도 갱신합니다.

## 2. 이전 개발 브랜치 기록 (현재 공통 기준은 위의 main 안내)

- 비공개 저장소: https://github.com/free-rich/lecture-safe
- **handoff 포함 브랜치: `feature/continuous-queue`**
- 새 소스/Mac 배포: `v0.7.0-queue-preview` (Windows 설치본 업로드는 위 차단 사항 참고)
- 해당 실행 코드 커밋: `ab4c29d523ab4b2776c9a4fdbe46462efed66175`
- 이 문서는 그 코드 위에 추가된 문서 커밋입니다. 최신 인계는 브랜치 기준으로 확인하세요.
- 기본 브랜치에 최신 변경이 모두 병합되었다고 가정하지 마세요. 인계는 위 브랜치 기준입니다.

처음 받을 때 PowerShell:

```powershell
git clone --branch feature/continuous-queue https://github.com/free-rich/lecture-safe.git
cd lecture-safe
git switch -c fix/windows-followup
```

이미 clone한 작업 폴더라면 먼저 `git status`로 미커밋 변경을 확인하세요. 변경을 덮어쓰거나 `reset --hard`하지 말고 보존합니다. 깨끗한 작업 폴더에서:

```powershell
git fetch origin --tags
git switch feature/continuous-queue
git pull --ff-only origin feature/continuous-queue
git switch -c fix/windows-followup
```

새 브랜치 이름이 이미 있으면 새 이름을 정하세요. 비공개 저장소 접근 권한이 있는 계정으로 로그인하며, 토큰을 문서/커밋/로그에 넣지 마세요. 실행만 하는 사용자는 Python이 필요 없지만 **개발에는 Python이 필요합니다.**

## 3. Windows 개발 환경과 격리 실행

CI 기준은 Python 3.12, pywebview + PySide6/Qt WebEngine입니다. Git, Python, Node.js(자바스크립트 검사), FFmpeg/ffprobe가 필요하며 설치본 생성에는 Inno Setup이 필요합니다. Python 3.10 이상을 지원하지만 재현 시 CI와 같은 3.12를 권장합니다.

**FFmpeg/ffprobe는 동일 배포본**을 사용하세요. 현재 CI는 FFmpeg **8.1.2 essentials**를 고정하고 다운로드 SHA256을 검사합니다. 정확한 URL/해시/설치 명령은 `.github/workflows/desktop-build.yml`을 참고하세요. GTX 1050/Pascal 드라이버 호환 때문에 무조건 최신 FFmpeg로 올리지 않았습니다. CUDA Toolkit은 앱 실행 요건이 아닙니다.

가상환경 활성화 없이 실행하면 PowerShell 실행 정책 변경이 필요 없습니다:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt

# 실제로 FFmpeg를 둔 경로로 바꾸세요. 아래 두 경로는 예시입니다.
$env:FFMPEG = 'C:\Tools\ffmpeg\bin\ffmpeg.exe'
$env:FFPROBE = 'C:\Tools\ffmpeg\bin\ffprobe.exe'
& $env:FFMPEG -version
& $env:FFPROBE -version

# 매 실행마다 새 테스트 상태를 만듭니다. 운영 상태를 지정하지 마세요.
$lectureTestState = Join-Path $env:TEMP ('lecture-safe-test-' + [guid]::NewGuid().ToString('N'))
.\.venv\Scripts\python.exe desktop.py --state $lectureTestState
```

자체 창과 외부 브라우저를 비교하려면 위 테스트 앱을 정상 종료한 뒤 **다른 새 상태 폴더**로 실행합니다:

```powershell
$lectureWebState = Join-Path $env:TEMP ('lecture-safe-web-' + [guid]::NewGuid().ToString('N'))
.\.venv\Scripts\python.exe launch.py --state $lectureWebState
```

초기 입력은 작은 합성 MKV/MP4만 사용하세요. 데이터가 없는 새 상태로 한 번, 테스트 상태에 완료/중단/스케줄 이력이 쌓인 상태로 한 번 재현하는 것이 유용합니다. 이미 앱이 실행 중인 상태 폴더로 다시 실행하면 기존 인스턴스의 브라우저 화면이 열릴 수 있습니다. 자체 창 오류 재현과 혼동하지 마세요.

## 4. 운영 데이터 보호

- 원본 영상 수정/삭제 금지. 출력은 별도 폴더이며 입력 폴더 안의 별도 출력 하위 폴더는 지원합니다.
- 분할 영상 자동 병합 금지. 사용자가 순서와 병합 그룹을 승인해야 합니다.
- **실행 중인 상태에 두 번째 `Engine`을 만들면 안 됩니다.** 생성자가 중단 복구와 상태 쓰기를 수행합니다. 실행 중 앱 점검은 인증된 읽기 전용 `/state`를 사용하세요.
- Windows 운영 상태: `%LOCALAPPDATA%\Lecture Safe`; 기본 앱 설치: `%LOCALAPPDATA%\LS\Lecture Safe.exe`.
- Mac 운영 상태: `~/Library/Application Support/Lecture Safe`.
- 변경 배포를 위해 실제 변환·검사·스케줄을 중단하지 마세요. 작업 종료를 기다리고 앱을 닫은 뒤 교체합니다.
- 설치 폴더 안의 `r` 전체를 유지하세요. EXE만 복사하면 Qt/FFmpeg 등을 누락합니다.
- `connection.json`의 URL에는 인증 토큰이 있습니다. 출력·첨부·커밋 금지. 소스, 상태, 입력/출력 미디어를 분리하세요.
- 멈춘 앱의 상태를 조사할 때도 운영 파일을 편집/삭제하지 말고, 민감정보를 제거한 복사본과 별도 테스트 상태를 사용하세요.

## 5. 최근 변경과 미해결 사항

| 버전 | 변경 | 주 파일 / 검사 |
|---|---|---|
| 0.6.1 | 웹에서도 입력/출력 폴더와 영상 선택 버튼 표시. native bridge 실패 시 로컬 탐색기 fallback. Windows 드라이브, 검색, 페이지, 빈 폴더, 명시적 새 폴더 생성 | `local_picker.py`, `file-picker.js`, `app.py`, `tests/test_local_picker.py` |
| 0.6.2 | 이름 규칙 변수/괄호 삽입, 선택 글자 감싸기, 커서·포커스 유지, 초기화. `{name}`은 변수, 문자 중괄호는 `{{제목}}` | `dashboard.html`, `naming.py`, `tests/test_name_input.cjs`, `tests/test_naming.py` |
| 0.6.3 | 종료 확인·상태 확인·정리를 UI 종료 콜백 밖 worker로 이동. 취소/반복 클릭/실패 처리. 정리 후 최종 닫기 | `desktop.py`의 `CloseController`, `tests/test_desktop_close.py` |
| 0.6.4 | 선택 파일을 **분석 목록에서만 제거**, 재분석 복원. 완료 원본 제외 옵션과 대기열 제거 후 유지되는 이력 | `completed.py`, `engine.py`, `app.py`, `dashboard.html`, `tests/test_completed.py` |
| 0.7.0 | 공통 FIFO 자동 이어 처리, 동시 1개/2개, 작업별 중지·재개·진행률·시계·프로세스, 자동 끄기 존중 | `queue_runtime.py`, `engine.py`, `app.py`, `scheduling.py`, `timing.py`, `tests/test_queue_runtime.py` |

알려진 한계:

- **Windows 자체 창에서 `{}`, `()` 직접 키 입력 불가**를 사용자가 보고했습니다. 코드에 해당 문자 입력을 막는 필터는 찾지 못했고 사용자 PC의 키보드/IME 상태는 재현하지 못했습니다. 삽입 버튼은 검증된 우회 기능이며 **직접 키 입력 원인 해결을 주장하지 않습니다.** 자체 창/브라우저, 한글/영문 입력기, Shift 조합, 붙여넣기 등을 구분해 재현하세요.
- **장시간 실행 후 종료 시 응답 없음**은 Windows와 Mac 모두 보고됐습니다. 0.6.3에서 동기 종료 경로를 개선했고 네이티브/설치 후 UI 응답과 정리 완료를 검사했습니다. 사용자 PC의 수시간 실행 상태를 그대로 재현한 것은 아닙니다. 새 버전에서도 발생하면 스레드/프로세스 상태와 발생 당시 작업 종류를 확보하세요. 오류 시 테스트 상태의 `shutdown-error.txt`, 시작 실패 시 `%TEMP%\lecture-safe-startup-error.txt`를 확인합니다.
- 네이티브 smoke의 종료 확인은 자동 검사 콜백으로 UI 응답을 확인합니다. 실제 확인창을 사람이 열어 승인/취소하는 검사와 장시간 재현을 대체하지 않습니다.
- 완료 제외는 **원본과 결과의 크기·수정시각** 비교이며 해시/디코딩 재검사가 아닙니다. 미리보기·실패는 제외하지 않습니다. 결과가 없거나 변경됐으면 다시 분석합니다. `completed-sources.json`은 대기열에서 항목을 지워도 유지됩니다. 기록 없이 과거에 삭제한 대기열 작업은 판별하지 못합니다. 수동 분석 옵션이며 스케줄 규칙은 바꾸지 않았습니다.
- 목록 제거는 원본/대기열/저장 그룹을 지우지 않습니다. 다시 분석하면 복원합니다. 해당 파일이 포함된 병합 후보와 현재 선택·승인은 정리합니다.
- GPU 사용 가능/성능은 실제 PC에서 사용 검사와 짧은 미리보기로 확인해야 합니다. CI는 사용자 NVIDIA/QSV 하드웨어 속도를 측정한 것이 아닙니다.

과거에 처리한 오류를 되살리지 마세요:

- `Python.Runtime.Loader.Initialize` / `Python.Runtime.dll`: Windows는 Qt를 쓰며 CLR/pythonnet/winforms 경로를 패키지에서 제외합니다. 사용자에게 Python/.NET 명령을 매번 실행시키는 방식으로 해결하지 않습니다.
- Windows `Unrecognized option 'allow_sw'`: Apple VideoToolbox 옵션을 Windows에 적용한 사례입니다. 플랫폼/선택 인코더별 옵션을 유지하세요.
- 긴 경로로 압축 해제 파일 누락: 짧은 설치 경로와 Inno Setup, 설치 후 전체 파일 해시 비교를 유지하세요.

## 6. 검사 및 Windows 설치본 만들기

**반드시 저장소 루트에서** 실행하세요. 상위 폴더에서 discovery를 실행하면 일부 테스트의 import 경로가 누락됩니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/test_verify_selection.cjs
node tests/test_name_input.cjs

.\.venv\Scripts\python.exe packaging/build_desktop.py --ffmpeg $env:FFMPEG --ffprobe $env:FFPROBE
$lectureSmokeState = Join-Path $env:TEMP ('lecture-safe-smoke-' + [guid]::NewGuid().ToString('N'))
& '.\dist\Lecture Safe\Lecture Safe.exe' --gui-smoke-test --state $lectureSmokeState
```

GUI EXE는 PowerShell이 종료까지 기다리지 않을 수 있습니다. CI처럼 `Start-Process -PassThru`와 `WaitForExit`로 종료 코드와 타임아웃도 확인하세요. 자세한 방식은 워크플로의 PowerShell을 참고하세요.

```powershell
# Inno Setup의 ISCC.exe가 PATH에 있는 개발 환경에서 실행
ISCC.exe /DSourceDir="$PWD\dist\Lecture Safe" /DOutputDir="$PWD\dist\installer" packaging/windows.iss
```

정확한 명령·설치 후 전수 해시/GUI 검사는 `.github/workflows/desktop-build.yml`이 기준입니다.

GitHub Actions `Desktop builds`는 `workflow_dispatch`를 지원합니다. **새 수정 브랜치는 push 트리거 목록에 없을 수 있으므로 해당 브랜치로 수동 실행하거나 트리거를 갱신하세요.** 성공 아티팩트 `LS-Windows-Installer`가 설치본, `Lecture-Safe-Windows-x64`가 포터블 개발 패키지입니다. 자체 창(`--gui-smoke-test`)과 백엔드만(`--smoke-test`) 검사는 다릅니다.

## 7. 실행 구조와 API (0.7.0)

- 하나의 Engine/상태 폴더만 사용합니다. `engine.worker`는 디스패처이고 `_active`에 작업별 context/thread가 있습니다. 동시 실행을 위해 두 번째 Engine을 만들지 마세요.
- `queue_runtime.py`: FIFO 슬롯 배정, idle 이후 재시작, 자동 설정, 중지·재개. `stop/proc/progress/_clock`는 thread-local context에 속합니다. worker는 자기 job 복사본을 수정하고 Engine.lock 안에서 공유 job에 게시합니다.
- queue.json/timing.json/completed-sources.json/CSV와 smart-cache 쓰기는 공유 lock으로 직렬화합니다. 다른 worker의 프로세스/중지 신호/로그/중간 파일을 공유하지 않습니다. 추가 재검사 서비스도 독립 상태를 유지합니다.
- queue-settings.json에 automatic/parallel/paused를 보존합니다. 재실행 시 자동 켜짐이면 pending만 처리하고 interrupted/user_paused는 명시적 재개를 기다립니다.
- `/queue-settings`: automatic boolean / parallel 1 또는 2. `/stop-job`, `/resume-job`: id. 기존 `/start`는 공통 자동 처리, `/stop`은 전체 중지입니다. 기존 토큰/Host/Origin/loopback 보호를 유지합니다.
- `/state`: queue_control, active_progress, jobs[].timing. 기존 progress는 호환용 한 작업 표시이며 전체 병렬 상태는 active_progress로 확인합니다.
- 시간 참조는 concurrency 설정을 구분합니다. 실행 중 슬롯 수 변경은 mixed로 분류하고 보정 자료에서 제외합니다. 병렬 wall-clock ETA는 모든 실행/대기 작업의 실측이 있을 때 finish-time heap으로 추정합니다. 부족하면 미정이며 작업별 시간 합계를 보여줍니다. 자동 모드에서 명시적 재개를 기다리는 interrupted는 전체 ETA에서 제외합니다.
- 내부 `Engine.start(job_ids=...)`의 legacy snapshot 호출은 유지하지만 HTTP와 스케줄 자동 시작은 공통 FIFO를 씁니다.
- FIFO는 스케줄 정의를 저장한 시각이 아니라 실제 작업이 대기열에 등록된 순서입니다. 폴더 분석/스케줄 준비는 기존 worker/busy 정책으로 변환이 없는 시점에 진행합니다.
- 스케줄 auto_start는 공통 자동 처리를 켜는 역할입니다. 전역 자동 처리가 이미 켜져 있으면 등록된 pending은 출처와 무관하게 실행됩니다.
- ffprobe/파일시스템 I/O 중에는 중지 완료가 도구 반환까지 지연될 수 있습니다(기존 ffprobe timeout 120초). 현재 한 작업 중지/전체 중지의 실제 프로세스 격리 검증은 FFmpeg 경로를 대상으로 했습니다.

## 8. 최종 검증과 배포

인계 문서만 바뀐 커밋은 앱 바이너리 재빌드가 필요하지 않습니다. Windows에서 코드를 수정한 뒤에는 새 검사 결과와 미해결 사항을 이 문서에 이어 적어 주세요.


## Windows 후속 수정 v0.6.5

- 첨부 로그는 전체 디코딩 후 최종 공개를 수행하고 `.segments` 정리에서 PermissionError가 발생한 사례였습니다. 정리 실패가 이미 공개된 결과를 failed로 바꾸던 경로를 제거했습니다. 어떤 외부 프로세스/권한이 폴더 삭제를 막았는지는 첨부 로그만으로 확정하지 않았습니다.
- `scratch.py`의 실행별 고유 임시 폴더와 finally 정리를 자동 샘플/형식 통일/혼합 병합에 적용했습니다. 일시적 삭제 실패 재시도, 지속 실패 시 한국어 경고 및 로그를 남깁니다. 원본/최종 결과/기존 대기열/이전 버전 잔여 폴더는 수정하지 않습니다. 강제 종료 잔여물의 자동 회수는 지원하지 않습니다.
- Windows 실제 디렉터리 핸들 잠금으로 삭제 실패를 재현했습니다. 합성 병합의 정리 실패에서도 완료/전체 검증을 보존하고, 인코딩 실패/중단 시 임시 폴더를 정리하는 회귀 검사를 추가했습니다.
- 이번 로컬 빌드에서 PATH의 Poppler ICU가 PyInstaller에 혼입되어 QtCore 로딩이 실패했습니다. 빌드 subprocess의 PATH를 Python/Windows로 제한했습니다. 운영 설치를 변경하지 않는 `/DSmokeInstall` 검증 모드를 추가했습니다.
- Python 3.12에서 전체 합성 테스트 150개 통과. Node 재검사 선택/이름 입력 각각 8개 통과. Qt 렌더러에서 정리 경고 표시·HTML 이스케이프·완료 상태·결과 열기 버튼을 확인했습니다.

- 최종 Windows 설치본 v0.6.5: 격리 설치한 4,102개 파일의 SHA-256이 패키지와 모두 일치했습니다. 설치된 백엔드·Qt 자체 창·정상 종료 검사 통과. 설치된 EXE의 별도 임시 상태에서 합성 영상 2개 형식 통일 병합·전체 디코딩·원본 SHA-256 유지·임시 폴더 제거를 확인했습니다. 운영 앱은 종료/교체하지 않았습니다.

## Windows 자동 화질 검토 보완 v0.6.7

- 작업 브랜치: `codex/smart-quality-review-recovery`. x265 균형 기본 CRF 29/26/23이 모두 화질 미달이면 20/17을 추가 검사합니다. SSIM/윤곽 기준과 예상·실제 10% 절감 조건은 유지합니다. 성공한 기본 검사는 후보 3개로 유지합니다. 정책 버전 4로 기존 측정 캐시와 구분합니다.
- 편집된 병합에서 원본 복사로 전환할 수 없어 검토가 필요할 때도 측정 점수·기준·실패 사유를 작업 상세에 남깁니다. 실제 사진/얼굴 배경의 윤곽 점수는 글자 가독성과 다를 수 있으며, 국소 글자 검사·화면 대조에 따른 수동 설정을 자동 기준 통과로 기록하지 않습니다.
- Windows Python 154개 합성 회귀 검사 통과(323.644초). 새 패키지의 로컬 API, Qt 자체 창, 정상 종료 및 별도 합성 영상의 정책 v4 검사·안전한 원본 유지·전체 디코딩 검증 통과. Windows 하드웨어 인코더의 장치 사용 가능 여부를 새로 보증한 것은 아닙니다.
- `dist/installer-v0.6.7/LS-Setup.exe`와 SHA256.txt 생성. 실행 중인 인코더/검증기는 배포 때문에 중단하지 않습니다. 운영 적용과 개인 작업의 복구 기록은 Git 제외 영역에 보관하며, 유휴 상태와 실행 상태 잠금을 확인한 뒤에만 변경합니다.

## 완료 항목 정리·새로 시작 v0.6.8

- 브랜치 `codex/queue-clear-fresh-start`. 완료 항목만 대기열에서 제거하는 `/clear-completed`와 명시적 확인 후 앱 이력을 비우는 `/reset` 추가. 전자는 실행 중 다른 작업을 보존하고 완료 제외·스케줄 이력을 유지합니다. 후자는 활성 작업·분석·재검사 중 거부하며 작업을 중단하지 않습니다.
- 초기화는 그룹·스케줄·등록 이력, 완료 제외, 검사·시간·캐시·알려진 로그를 포함합니다. 원본·결과·미완료 영상과 알 수 없는 파일/폴더는 삭제하지 않습니다. 초기화 후 화면 재로드로 양식도 기본값으로 돌립니다. 설치만으로 기존 기록을 비우지 않습니다.
- Python 합성 회귀 165개 통과(267.145초). Node 재검사 선택·이름 입력 각각 8개와 초기화 확인 취소/오류 시 재로드 방지 검사 통과. 합성 상태를 브라우저에서 시각 확인했고, 새 패키지의 Qt 창·종료·버튼 표시 및 실제 API의 완료 제거·확인된 초기화·원본/결과 해시 보존을 검사했습니다. 운영 기록에는 초기화를 실행하지 않았습니다.
- 별도 설치본: `dist/installer-v0.6.8/LS-Setup.exe`. 원격의 병렬 대기열/끝부분 복사 브랜치는 이 작업에 병합하지 않았습니다.
- 운영 앱과 인코더가 닫혀 있음을 확인한 뒤 설치했습니다. 설치 EXE·관리 UI·매뉴얼 3개 파일이 패키지와 일치하고 기존 운영 상태 4개 파일의 SHA-256이 설치 전후 동일합니다. 앱을 자동으로 열거나 운영 초기화를 실행하지 않았습니다.
- 실행 코드 기준: ab4c29d523ab4b2776c9a4fdbe46462efed66175.
- Mac 최종 전체 162개, 267.966초 통과. Node 이름 입력/재검사 선택 각각 8개 통과. 최종 Cocoa 패키지 continuous_queue_controls/close_ui_responsive/backend_stopped_on_close 모두 true.
- Windows 최종 CI: https://github.com/free-rich/lecture-safe/actions/runs/40168265526
- Windows 162개, 113.105초 통과. Qt 패키지/설치 후 continuous_queue_controls=true, 4,148개 설치 파일 누락/해시 검사 통과. 실행 결과는 artifact quota로 실패 표시되며 테스트/설치 검증 실패가 아닙니다. Windows 설치본은 업로드되지 않았습니다.
- 실제 합성 영상 FFmpeg 2개 PID 중첩, 한 작업 중지 중 다른 작업 유지, 실행 중 추가/재개, 두 프로세스 전체 중지, 실패 격리와 전체 디코딩 완료 검사 통과. 원본 SHA256 유지.
- FIFO/자동 끄기·켜기/idle 깨우기/슬롯 감소/중지 중 재활성화/재시도 후 재시작 회귀 검사 통과.
- 실제 브라우저: 동시 2개, 자동 시작, 한 작업만 중지, 자동 끄기 확인. 실제 사용자 작업은 변경/중단하지 않았습니다.
- Node 이름 입력/재검사 선택 각각 8개 통과. 실제 사용자 GPU의 병렬 성능은 측정하지 않았습니다.
- PR #12가 이번 변경입니다. 이전 #9/#10/#11의 폴더·이름·종료·목록 정리 코드도 이 브랜치에 포함합니다. 병합 여부는 다시 확인하세요.

배포: https://github.com/free-rich/lecture-safe/releases/tag/v0.7.0-queue-preview

Windows에서 새 오류를 수정한 뒤 재현 절차·검사 결과·남은 한계를 갱신하고 커밋·푸시하세요. 상태/로그/개인 경로/토큰/영상은 커밋하지 않습니다.

Mac 배포 추가 확인: 동기화 폴더의 Finder 메타데이터/AppleDouble 보조 파일이 ZIP에서 앱 서명을 깨뜨리는 경우를 확인했습니다. packaging/build_desktop.py에서 staging의 AppleDouble 파일만 정리하고 --norsrc/--noextattr로 압축한 뒤, ZIP을 새 임시 경로에 실제 압축 해제해 codesign --verify --deep --strict까지 검사합니다. 이번 최종 ZIP은 이 압축 해제 후 검사도 통과했습니다. 자동 승인 검토에서 거절된 Windows 워크플로 쓰기 권한은 변경하지 않았습니다.


## 통합 수정 v0.7.1 (2026-10-27)

`codex/schedule-feedback-mac-sync`는 맥 `origin/fix/compact-tail-copy`의 01a3ebc까지와 Windows 0.6.5–0.6.8 수정을 통합합니다. 새 그룹 저장·적용/실행 버튼, 미리보기의 저장 안 함 표시, 삭제된 편집 대상 복구·구체적인 오류 안내를 포함합니다. 기존 스케줄/대기열/원본은 보존합니다. UI만 실행 중인 Windows 설치본에 갱신했으며 전체 엔진은 실행 중인 변환 때문에 재시작하지 않습니다. 새 설치본은 `dist/installer-v0.7.1/LS-Setup.exe`에 생성합니다. 운영 데이터·토큰·보조 실행 스크립트는 Git에 포함하지 않습니다.

### main 통합 검증 (2026-10-27, Mac)

- Windows 3ae5a67과 Mac 01a3ebc를 통합했습니다. 충돌은 없었습니다.
- 전체 Python 186개 검사: 184개 성공, Windows 전용 2개 제외, 80.654초. 로컬 HTTP 접근 가능한 격리 환경의 최종 전체 실행이 통과했습니다.
- Node 4개 검사 묶음 및 소스 Cocoa GUI의 관리/스케줄 피드백/병렬 대기열 버튼·정상 종료 검사 통과.
- 공유 기준은 main입니다. AGENTS.md의 완료·검증 후 자동 커밋·푸시 지침을 유지했습니다. 설치된 앱이나 운영 상태를 초기화하거나 교체하지 않았습니다.

### ExFAT·작업용 중복 사본 보완 (2026-10-27)

publication.py와 engine.py에서 하드링크를 지원하지 않는 출력 파일시스템에 배타적 생성·복사·SHA256 검증 후 부분 파일 정리를 적용했습니다. Mac/Windows 공통 코드이며 Windows ERROR_NOT_SUPPORTED 매핑도 단위 검사했습니다. 전체 합성 회귀 197건(Windows 전용 2건 제외), 최종 저장/정리 단위 12건, 실제 ExFAT 합성 영상 변환·전체 디코딩·직접 저장 검증 통과. 기존 목적지 덮어쓰기, 원본 삭제, 실행 작업 중단은 하지 않습니다.

실행 중인 구버전 Mac과 외부 SSD 전달 작업에는 사용자 승인하에 내부 중복 사본을 정리하고 작은 참조 링크를 남기는 이전용 도우미를 적용합니다. 원본 입력은 제외하고, 전달 이력과 새로 계산한 양쪽 SHA256이 맞는 작업용 파일만 대상입니다. 새 출력 코드는 선택한 출력 폴더에 직접 저장하며 소스 체크아웃을 작업용 영상 저장소로 사용하지 않습니다. 이 보완을 현재 구버전 실행파일에도 적용했다고 가정하지 마세요. 진행 작업이 끝난 뒤 새 빌드로 교체합니다.
