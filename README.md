# Lecture Safe

OBS 강의 녹화 파일을 분석하고, 개별 압축하거나 수동 승인한 분할 파일을 병합·HEVC 변환하는 로컬 앱입니다. Python 표준 라이브러리와 FFmpeg/ffprobe를 사용하며 한국어 브라우저 대시보드를 제공합니다. 영상은 외부로 업로드하지 않습니다.

## 주요 기능

- MKV/MP4 하위 폴더 탐색, 스트림 메타데이터, 선택 파일/전체 파일의 총 재생시간
- 개별 압축: 선택 파일마다 각각 결과 1개 생성
- 병합 후 압축: 같은 강의의 분할 파일을 사용자가 순서 확인·승인한 뒤 결과 1개 생성
- FPS·오디오 구성이 다른 파일의 명시적 형식 통일 병합
- 짧은 미리보기, 동일 시점 PNG, SSIM, 샘플 크기 및 실측 속도/시간 추정
- VideoToolbox, x265, QuickSync, NVENC 선택
- 디스크 공간 확인, 영구 대기열, 진행률, 중지·재개, 작업 기록 제거, 실패 로그, CSV
- 결과 길이·스트림·전체 영상/오디오 디코딩 검증
- 완료 결과의 미검사/선택 재검사, SHA-256 기록 및 비교

## 독립 데스크톱 앱

Mac은 `Lecture Safe.app`, Windows는 배포 폴더의 `Lecture Safe.exe`를 실행합니다. Python과 FFmpeg/ffprobe가 포함되어 별도 설치가 필요 없습니다. 브라우저 대신 자체 창을 사용합니다. 새 Windows 배포본은 Qt WebEngine도 포함하며 Python.NET, .NET 또는 WebView2의 별도 설치나 명령 실행이 필요 없습니다.

배포본 빌드·실행과 지원 범위는 [DESKTOP.md](DESKTOP.md)를 참고하세요. 개발용 브라우저 실행 방식도 아래에 유지합니다.

## 설치

Python **3.10 이상**, FFmpeg와 ffprobe가 필요합니다. Python 패키지 설치는 필요 없습니다.

### Mac

[Python 공식 배포본](https://www.python.org/downloads/macos/) 또는 기존 Python을 사용합니다. Homebrew 사용 시:

```sh
brew install python ffmpeg
git clone https://github.com/free-rich/lecture-safe.git
cd lecture-safe
python3 launch.py
```

`start-mac.command`도 사용할 수 있습니다. Apple Silicon에서는 `hevc_videotoolbox`로 짧은 미리보기를 먼저 시험하세요.

### Windows

[Python](https://www.python.org/downloads/windows/)을 설치하고 [FFmpeg 공식 다운로드 안내](https://ffmpeg.org/download.html#build-windows)의 Windows 배포본에서 ffmpeg.exe와 ffprobe.exe를 설치합니다. 두 파일의 bin 폴더를 PATH에 추가한 뒤:

```powershell
git clone https://github.com/free-rich/lecture-safe.git
cd lecture-safe
py -3 launch.py
```

`start-windows.bat`도 사용할 수 있습니다. UHD 630은 `hevc_qsv`, GTX 1050은 `hevc_nvenc`를 선택하고 미리보기가 실제로 성공하는지 확인하세요. GPU 활성화와 해당 드라이버가 필요합니다. 실패하면 로그를 확인하고, 필요 시 CPU `libx265`를 직접 선택합니다. Windows 물리 장치 검증은 아직 수행하지 않았습니다.

### 경로 직접 지정

```sh
python3 app.py --ffmpeg /path/to/ffmpeg --ffprobe /path/to/ffprobe --state /path/to/app-state
```

환경변수 FFMPEG/FFPROBE도 지원합니다. ffmpeg/ffprobe는 같은 배포본을 사용하세요. launch.py는 PATH 및 도구 경로를 찾습니다. 초기 개발 환경의 임시 도구 폴더에 대한 fallback도 있으나 새 clone에서는 표준 설치를 사용하세요.

서버는 127.0.0.1의 임의 포트에서 실행되고 브라우저를 엽니다. 접근 토큰은 실행마다 새로 생성됩니다. 고정 포트는 `--port 58889`처럼 지정할 수 있으며 다음 포트도 재검사 서비스용으로 비어 있어야 합니다. 종료는 실행 터미널에서 Ctrl+C입니다.

## 사용 순서

1. 입력 폴더의 절대 경로를 입력해 **하위 폴더 분석**을 누릅니다. 파일을 체크하면 선택한 총 재생시간이 즉시 표시됩니다.
2. 입력과 서로 포함되지 않는 별도 출력 폴더를 지정합니다. 앱/상태 폴더도 입력 폴더 밖에 두세요.
3. **개별 압축** 또는 **병합 후 압축**을 고릅니다. 등록 전에 선택 파일 수와 생성될 작업/결과 개수를 확인합니다.
4. 병합은 같은 강의의 파일만 선택하고 순서·누락 여부를 확인한 뒤 승인합니다. 파일명·크기는 단서일 뿐 연속성을 증명하지 않습니다.
5. 스트림이 다르면 **형식을 맞춰 병합**을 선택합니다. 이는 첫 파일의 FPS/SAR, SDR BT.709, AAC 48 kHz 선택한 채널 구성으로 통일하는 방식이며 오디오를 재압축합니다. 같은 해상도의 영상 1개 + 오디오 1개 구성만 지원합니다.
6. 별도 **미리보기 파일** 목록에서 대표 영상 1개와 1–300초 구간을 정합니다. 입력 길이 안의 구간을 사용하세요. 미리보기 추가 후 대기열의 시작을 누릅니다. 미리보기만 오디오를 AAC 192 kbps로 변환합니다.
7. 원본/결과 이미지, SSIM, 실제 샘플 크기와 글자 가독성을 보고 설정을 결정합니다. 목표 kbps는 용량 상한이 아니며 SSIM은 사람의 판단을 대체하지 않습니다. x265는 CRF를 사용합니다.
8. 작업을 대기열에 추가하고 **시작 / 중단된 작업 재개**를 누릅니다. 서로 다른 강의는 개별 작업으로, 한 강의의 조각들은 병합 그룹 하나로 등록할 수 있습니다. 실행 도중 추가한 새 작업은 현재 실행이 끝난 뒤 다시 시작을 눌러 처리합니다.
9. 완료 영상은 자동 전체 검증 뒤에만 최종 이름으로 공개됩니다. 출력은 입력 형식과 무관하게 MKV입니다. 일반 변환은 오디오·자막·첨부를 복사합니다.
10. **5. 완료된 결과 재검사**에서 미검사만 검사하거나 원하는 결과에 체크하고 선택 재검사를 누릅니다. 이는 변환 직후 자동 검증과 별도의 추가 검사입니다. 미검사는 이력이 없거나 중단된 파일을 뜻하며, 통과/이상 발견/진행 중 파일은 자동 대상에서 제외됩니다. 이미 검사한 파일도 직접 선택할 수 있습니다.
11. CSV 결과와 작업별 로그를 확인합니다. 재검사 이력은 state/rechecks에 보관합니다.

## 원본 보호·재개·저장공간

원본을 수정하거나 자동 삭제하지 않습니다. 결과 파일도 덮어쓰지 않습니다. 대기열 제거는 기록만 지우고 원본·결과·미완료 파일을 보존합니다. 실행 중에는 중지 후 제거할 수 있습니다.

중지/강제 종료 후 재개는 현재 영상 또는 병합 작업을 **처음부터 다시 처리**합니다. 검증 완료 작업은 건너뜁니다. 실행 상태와 큐는 보존하지만, 서버 재시작 후 파일 목록은 재분석해야 합니다.

공간 예약은 같은 디스크의 대기열까지 합산합니다. 원본 크기와 목표 출력 크기 기반의 보수적 추정에 여유 공간을 더하며, 형식 통일 병합은 중간 파일 공간도 예약합니다. 출력 크기는 보장되지 않습니다. 부족해지면 중단합니다.

최종 공개에는 기존 파일을 덮어쓰지 않는 하드링크를 사용합니다. **APFS/HFS+/NTFS처럼 하드링크를 지원하는 출력 파일시스템이 필요합니다. exFAT/FAT 및 일부 NAS는 지원하지 않습니다.**

8-bit SDR 단일 영상이 대상이며 HDR/10-bit 이상, 여러 영상 스트림 및 데이터 스트림은 거부합니다. 정밀 HDR 처리나 자동 싱크 보정은 지원하지 않습니다. 전체 디코딩 검증은 정상 재생 가능성을 검사하지만 원본 자체의 강의 누락·중복이나 주관적 화질을 보장하지 않습니다. 재검사와 인코딩을 동시에 실행하면 자원 경합이 생길 수 있습니다.

## 개발·테스트

Codex 또는 Claude Code에서 저장소 폴더를 열고 **AGENTS.md와 DEVELOPMENT.md를 읽고 작업하도록 요청**하면 됩니다. 공통 규칙은 AGENTS.md, Claude용 진입 안내는 CLAUDE.md에 있습니다.

```sh
python3 -m unittest discover -s tests -v
node tests/test_verify_selection.cjs
```

Python 실행에는 Node가 필요 없으며 Node는 선택 로직 테스트용입니다. 통합 테스트용 FFmpeg에는 libx264/libx265/AAC가 있어야 합니다. 자세한 구조와 안전한 업데이트 방법은 [DEVELOPMENT.md](DEVELOPMENT.md), 실제 검증 범위는 [TEST-REPORT.md](TEST-REPORT.md)를 참고하세요.

녹화 파일, 상태, 토큰, 로그, 개인 경로가 포함된 스크린샷/측정 결과는 저장소에 포함하지 않습니다. Git 소스에는 FFmpeg 실행 파일을 넣지 않습니다. 독립 앱 배포본에는 FFmpeg/ffprobe와 해당 라이선스 안내를 포함합니다.

## 라이선스·참고

앱 소스는 MIT License입니다. FFmpeg는 별도 프로그램이며 배포본에 따라 라이선스가 다릅니다. [FFmpeg 실행 문서](https://ffmpeg.org/ffmpeg.html), [concat demuxer](https://ffmpeg.org/ffmpeg-formats.html#concat), [코덱 옵션](https://ffmpeg.org/ffmpeg-codecs.html), [FFmpeg 라이선스](https://ffmpeg.org/legal.html).

### 사운드 선택

원본 유지 / 스테레오(2채널) / 모노(1채널)를 선택할 수 있습니다. 개별 압축·미리보기·병합에 같은 설정을 적용합니다. 스테레오와 모노는 모든 오디오 트랙을 AAC 48 kHz, 각각 192/96 kbps로 다시 인코딩합니다. 없는 소리는 추가하지 않습니다. 모노를 스테레오로 바꾸어도 원본에 없던 공간 정보는 생기지 않습니다. 일반 작업의 원본 유지는 오디오를 그대로 복사하며, 형식 통일 병합의 원본 유지는 동일한 채널 수일 때만 허용하고 AAC로 재인코딩합니다. 이전 작업의 설정은 유지됩니다.

### Windows NVIDIA 압축

인코더 옆 **NVIDIA 사용 검사**를 누르면 사용자 영상 대신 생성한 프레임으로 HEVC NVENC를 시험합니다. 성공하면 **NVIDIA NVENC (HEVC)**가 선택됩니다. 먼저 실제 영상의 짧은 미리보기를 확인한 뒤 본 작업을 추가하세요. NVIDIA 그래픽 드라이버는 설치되어 있어야 하며 CUDA Toolkit이나 Python은 별도로 필요 없습니다. GTX 1050/Pascal 호환을 위해 HEVC B 프레임을 사용하지 않습니다. 검사 실패 시 상세 오류와 `nvidia-check.log`를 표시합니다. 작업 도중에는 검사를 실행하지 않습니다. 기존 대기열의 인코더 설정은 바뀌지 않습니다. 지원표: https://developer.nvidia.com/video-encode-decode-support-matrix

Windows 번들 FFmpeg는 GTX 1050/Pascal 호환을 위해 8.1.2로 고정합니다. 9.x 배포본으로 임의 교체하면 NVIDIA 드라이버 API 불일치가 발생할 수 있습니다.
