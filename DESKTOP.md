# Lecture Safe Desktop

## 사용자 실행

- **Mac Apple Silicon**: ZIP을 풀고 `Lecture Safe.app`을 실행합니다. 필요하면 Applications 폴더로 복사합니다.
- **Windows x64**: `LS-Setup.exe`로 설치한 뒤 시작 메뉴/바탕화면의 Lecture Safe를 실행합니다. ZIP을 받았다면 `LS-Win.zip` 안의 `Setup.exe`를 실행하세요. 기본 설치 경로를 권장합니다. 개발용 포터블 폴더를 직접 사용할 때만 `Lecture Safe.exe`와 `r` 폴더 전체를 함께 유지해야 합니다.
- Python과 FFmpeg/ffprobe는 배포본에 포함됩니다. 외부 브라우저를 열지 않고 앱 자체 창을 사용합니다.
- 새 Windows 배포본은 Qt WebEngine을 포함합니다. Python, .NET/Python.NET 또는 WebView2를 따로 설치하거나 명령을 입력할 필요가 없습니다. 이전 버전과 섞이지 않도록 새 폴더에 압축을 푸세요.
- 현 단계 빌드는 개발용 로컬 서명/미인증 배포본입니다. Apple Developer 공증 및 Windows Authenticode 서명은 포함하지 않습니다. OS 경고가 발생할 수 있으며 배포 전에 본인의 신뢰할 수 있는 빌드인지 확인하세요.

## 데이터와 이전 앱

Mac 기본 상태 폴더는 `~/Library/Application Support/Lecture Safe`, Windows는 `%LOCALAPPDATA%/Lecture Safe`입니다. 기존 브라우저 실행 서버의 대기열/작업은 독립 앱과 별개로 유지됩니다. 사용 중인 상태 폴더를 두 프로세스에 동시에 연결하지 마세요.

앱의 폴더 선택 버튼으로 입력·출력 경로를 선택합니다. 원본 유지/스테레오/모노 설정을 작업 등록 전에 지정하세요. 채널 변경은 모든 오디오 트랙에 적용되고, 스테레오는 AAC 192 kbps, 모노는 AAC 96 kbps, 48 kHz로 변환합니다. 무음 영상에는 새 음성을 만들지 않습니다. 원본 파일은 유지됩니다.

진행 중 창을 닫으면 중단 여부를 확인합니다. 종료하면 인코딩/재검사 프로세스를 정리하고, 다음 실행에서 중단 작업을 처음부터 재개할 수 있습니다.

## 빌드 (개발자)

각 OS에서 빌드해야 합니다. Mac에서 Windows 실행 파일을 교차 빌드하지 않습니다.

```sh
python -m venv .venv
# Mac: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -r requirements-desktop.txt
python packaging/build_desktop.py --ffmpeg /path/to/ffmpeg --ffprobe /path/to/ffprobe
```

FFmpeg/ffprobe는 동일한 배포본의 해당 OS/아키텍처 실행 파일이어야 합니다. 빌드 결과는 dist, 임시 자료는 build에 저장하며 모두 Git에서 제외됩니다. 포함된 도구 버전·빌드 옵션·라이선스 출력은 앱의 licenses 폴더에 기록합니다. 외부 배포 시 포함한 FFmpeg 배포본과 의존 라이브러리에 대한 라이선스 및 해당 소스 제공 의무를 충족해야 합니다. 출처: https://ffmpeg.org/legal.html .

Windows 빌드는 GitHub Actions의 **Desktop builds**에서 수행합니다. 성공한 실행의 **Lecture-Safe-Windows-x64** 아티팩트를 다운로드하세요. 워크플로는 테스트, 패키징, 패키지에 포함된 FFmpeg/ffprobe와 로컬 서버의 실행 검사를 수행합니다. Windows GPU 인코딩과 사용자의 실제 Windows 환경에서 GUI를 실행하는 검증은 별도로 필요합니다.

패키지의 백엔드/도구 검증:

```sh
# Mac (state는 테스트용 새 폴더)
"dist/Lecture Safe.app/Contents/MacOS/Lecture Safe" --smoke-test --state /tmp/lecture-safe-smoke
```

Windows에서도 exe에 동일한 인자를 사용합니다. 결과는 테스트 상태 폴더의 smoke-test.json에 저장됩니다. `--smoke-test`는 네이티브 창을 띄우지 않으므로 GUI 실행 테스트를 대체하지 않습니다.

Windows는 pywebview Qt/PySide6 렌더러를 사용하며 CLR 관련 모듈을 배포에서 제외합니다. CI는 실제 네이티브 창, 대시보드 JavaScript 실행과 폴더 선택 브리지 등록까지 검사합니다 (`--gui-smoke-test`). 아이콘 원본은 `assets/lecture-safe.png`, ICO/ICNS이며 `packaging/make_icons.py`로 재생성합니다(개발용 Pillow 필요).

최신 Windows 배포는 Inno Setup 설치본을 기본으로 제공합니다. ZIP에는 설치 EXE 하나와 안내만 있어 탐색기의 긴 파일명 건너뛰기를 피합니다. 설치 경로는 기본값 `{localappdata}\LS`를 권장하며 100자 이하로 제한합니다. 내부 파일은 짧은 `r` 폴더에 포함됩니다. 설치는 현재 작업을 자동 종료하지 않습니다. 설치 검증은 원본 패키지와 설치된 파일을 전수 해시 비교하고 설치 위치에서 GUI를 실행합니다.
