# Windows 오류 수정 작업 인계

작성: 2026-10-25 (한국 시간). Windows의 Codex/Claude Code에서 이 파일부터 읽으세요. 이전 채팅 없이 이어서 개발할 수 있도록 정리했습니다.

## 1. 지금 이어서 할 일

사용자가 Windows에서 오류가 발생해 **Windows PC에서 소스를 받아 직접 재현·수정**하려고 합니다. 이번에 새로 발생한 오류의 메시지·발생 화면·재현 순서는 아직 전달받지 않았습니다. 아래 과거 문제 중 하나라고 단정하지 말고, 먼저 현재 설치 버전과 새 오류 내용을 확인하세요.

1. `AGENTS.md`, `README.md`, `DEVELOPMENT.md`, `DESKTOP.md`를 읽습니다.
2. 현재 설치 버전, 자체 창/외부 브라우저 여부, 누른 버튼, 기대/실제 결과, 오류 전문을 확보합니다.
3. 별도 테스트 상태 폴더와 합성 영상으로 재현합니다. 기존 운영 상태를 초기화하거나 대기열을 지우지 않습니다.
4. 원인을 수정하고 관련 검사, Windows 패키지 및 설치 후 재현 검사를 수행합니다.
5. 변경·검사·남은 한계를 보고하고 소스와 설치본을 전달합니다. 코드 변경 시 버전과 릴리스 설명도 갱신합니다.

## 2. 반드시 최신 작업 브랜치에서 시작

- 비공개 저장소: https://github.com/free-rich/lecture-safe
- **handoff 포함 브랜치: `feature/catalog-cleanup`**
- 최신 앱 배포: `v0.6.4-catalog-preview`
- 해당 앱 코드 커밋: `26a8216a911e85c53c009660637a217c5b169a11`
- 이 문서는 그 코드 위에 추가된 문서 커밋입니다. **태그만 체크아웃하면 이 handoff는 없습니다.**
- 기본 브랜치에 최신 변경이 모두 병합되었다고 가정하지 마세요. 인계는 위 브랜치 기준입니다.

처음 받을 때 PowerShell:

```powershell
git clone --branch feature/catalog-cleanup https://github.com/free-rich/lecture-safe.git
cd lecture-safe
git switch -c fix/windows-followup
```

이미 clone한 작업 폴더라면 먼저 `git status`로 미커밋 변경을 확인하세요. 변경을 덮어쓰거나 `reset --hard`하지 말고 보존합니다. 깨끗한 작업 폴더에서:

```powershell
git fetch origin --tags
git switch feature/catalog-cleanup
git pull --ff-only origin feature/catalog-cleanup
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

## 7. 검증된 기준점

- v0.6.4 코드: `26a8216a911e85c53c009660637a217c5b169a11`.
- Windows CI: https://github.com/free-rich/lecture-safe/actions/runs/40122538412
- Windows Python 145개(143.972초), Node 이름 입력 8개 통과. 설치된 4,148개 파일 누락/해시 검사와 Qt 자체 창 검사 통과.
- Mac 총 145개 통과: 최초 111개 성공, 실행 경로 문제로 로드되지 않았던 34개를 올바른 경로에서 보완해 통과. 이름 입력/재검사 선택 Node 각각 8개 통과.
- 합성 영상 실제 병합·전체 디코딩 검증 후 대기열 제거, 완료 제외 옵션 켬/끔, 목록 제거/재분석 복원을 실제 브라우저에서 확인했습니다. 원본 해시 유지.
- Mac 패키지와 Windows 설치 후 `catalog_controls`, `close_ui_responsive`, `backend_stopped_on_close` 검사 통과.
- PR 체인(병합 여부는 다시 확인): #9 폴더/이름 입력, #10 종료, #11 목록 정리. 이 브랜치에는 해당 코드가 모두 포함됩니다.

배포: https://github.com/free-rich/lecture-safe/releases/tag/v0.6.4-catalog-preview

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
