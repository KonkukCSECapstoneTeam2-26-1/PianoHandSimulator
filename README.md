# PianoHandSimulator — 피아노 연주 시뮬레이션 및 고정밀 렌더링 시스템

건국대학교 컴퓨터공학부 2026 졸업프로젝트 2팀의 저장소입니다.
MIDI 파일 하나를 넣으면 다음 순서로 처리해 Unreal Engine 5.6에서 두 손이 피아노를 치는 장면을 실시간으로 재생합니다.

1. 운지법을 계산합니다.
2. 양손 IK 모션을 만듭니다.
3. 음원을 합성합니다.
4. 커스텀 GPU 스키닝과 Chaos Flesh로 피부를 표현합니다.

| 폴더 | 내용 | 담당 |
|---|---|---|
| `02_Implementation/01_Fingering` | MIDI → 운지법 결정 엔진 (Python, DP) | 정근녕 |
| `02_Implementation/02_IK` | 운지 → 양손 관절 각도 (C++, Weighted DLS IK, `ik_export`) | 한승현 |
| `06_Project/pianohand_simulator/Source/.../Skinning`, `Shaders` | 커스텀 GPU 스키닝·텐션맵·주름 셰이딩 | 이수민 |
| `06_Project/pianohand_simulator/Source/.../Flesh`, `Piano`, `Motion`, `Song`, `Lighting`, `Camera`, `Scripts/song_pipeline` | Chaos Flesh 연동, UE 통합·재생, 곡 파이프라인 | 곽경민 |
| `01_Design`, `03_Reports` | 설계 문서, 보고서 | 공통 |

---

# 부록 1. 사용자 설명서

## 1. 무엇을 할 수 있나

- **곡 추가**: 에디터 메뉴에서 MIDI를 고르면 운지, IK, 음원, UE 임포트까지 자동으로 처리하고 바로 재생합니다.
- **곡 전환**: 재생 중에 `Tab`을 누르면 곡 목록이 뜹니다. 곡을 고르면 장면 전체가 그 곡으로 다시 시작합니다.
- **연출 변경**: 조명 프리셋 5종과 카메라 3종을 키 하나로 바꿉니다.
- **표현**: 양손 재생, 건반 누름, 손목 이동, 피부 주름과 살 눌림이 모두 같은 시계로 맞춰 움직입니다.

## 2. 처음 실행하기

1. `06_Project/pianohand_simulator/pianohand_simulator.uproject`를 엽니다. 처음 열거나 코드를 받은 뒤에는 빌드가 필요합니다(부록 2 참조).
2. 콘텐츠 브라우저에서 `/Game/PianoHand/Maps/L_PianoHandFinal`을 엽니다.
3. 툴바의 **Play**를 누릅니다. 지정한 곡이 없으면 곡 목록의 첫 곡이 재생됩니다.

## 3. 곡 추가하기 (에디터 메뉴 `PianoHand`)

에디터 상단 메인 메뉴에 `PianoHand`가 있습니다. 에디터를 켤 때 `Content/Python/init_unreal.py`가 이 메뉴를 등록합니다.

| 메뉴 | 동작 |
|---|---|
| **Add song (choose MIDI)...** | MIDI 파일을 고르면 운지 → IK(양손) → 음원 → UE 임포트를 거쳐 그 곡으로 Play합니다. |
| **Add songs from Inbox** | `Data/Songs/Inbox/`에 넣어 둔 MIDI를 모두 처리합니다. |
| **Add the repertoire (4 songs)** | 기본 레퍼토리 4곡을 처리합니다: 드뷔시 「달빛」, 바흐 BWV 846, 쇼팽 전주곡 e단조, 모차르트 K.331. |
| **Play song...** | 만든 곡 중 하나를 골라 Play합니다. |
| **Set up song director** | 레벨에 곡 디렉터를 배치합니다. 처음 한 번만 실행하면 되고, `L_PianoHandFinal`에는 이미 배치되어 있습니다. |
| **Open Data/Songs folder** | 곡 데이터 폴더를 탐색기로 엽니다. |

- 처리 시간은 4분짜리 곡 기준 약 10초입니다. IK 프로그램을 처음 빌드할 때는 1분 정도 더 걸립니다.
- 진행 상황은 진행 표시줄과 출력 로그에 나옵니다.
- 실패하면 `Data/Songs/<곡 id>/pipeline.log`를 확인하세요.
- 만든 데이터의 위치:
  - CSV와 `song.json`: `Data/Songs/<id>/`
  - UE 에셋: `/Game/PianoHand/Songs/<id>/`
    - `A_Song_<id>_R`, `A_Song_<id>_L`: 양손 애니메이션
    - `SW_Song_<id>`: 음원
    - `DA_Song_<id>`: 곡 데이터 에셋
- 곡을 추가해도 레벨은 바뀌지 않습니다. 디렉터가 Play 때마다 곡 폴더를 검색합니다.

## 4. 재생 중 조작 키

| 키 | 기능 |
|---|---|
| `Tab` | 곡 목록을 열고 닫습니다(화면 왼쪽). 곡을 클릭하면 장면 전체가 그 곡으로 다시 시작합니다. |
| `L` | 조명 프리셋을 순환합니다: Day → Room(시작 조명, 부드러운 천장 조명) → Concert → Film → Warm Side. 전환할 때 1초 동안 부드럽게 바뀝니다. |
| `1` | 기본 카메라(연주자 뒤 위쪽) |
| `2` | 옆 카메라, 왼손이 화면 앞쪽. 두 손이 모두 보입니다. |
| `3` | 옆 카메라, 오른손이 화면 앞쪽. 두 손이 모두 보입니다. |
| `M` | IK 손목 이동을 켜고 끕니다. |
| `P` | 건반 누름 방식을 바꿉니다: Schedule(운지 시간표대로) ↔ Contact(손끝이 실제로 닿은 만큼) |

- 음원은 오른손 애니메이션 시각에 맞춰 재생됩니다. 0.12초 넘게 어긋나면 다시 맞추고, 애니메이션이 멈추면 소리도 멈춥니다.
- 모든 키는 각 액터의 Details 패널에서 바꿀 수 있습니다. 해당 액터는 `PH_SongDirector`, `PH_LightingRig`, `PH_ViewSwitcher`, `PH_Piano`입니다.

## 5. 자주 묻는 것

- **곡 목록이 안 보여요.** 게임 화면(뷰포트)을 한 번 클릭해 입력을 준 뒤 `Tab`을 누르세요. 목록은 화면 왼쪽에 뜹니다.
- **손이 이상한 자세로 멈춰 있어요.** 그 곡의 애니메이션이 오래된 IK로 만들어졌을 수 있습니다. `Add the repertoire`나 `Add song`으로 다시 만드세요.
- **곡을 바꿨더니 화면이 잠깐 끊겨요.** 곡을 바꾸면 레벨을 다시 엽니다. 손목 배치, 건반, Flesh 솔버를 새 곡 기준으로 초기화하기 때문이며 정상 동작입니다.

---

# 부록 2. 컴파일, 설치, 실행 설명서

## 1. 필요 환경

| 항목 | 버전 / 비고 |
|---|---|
| OS | Windows 10/11 (개발·시험 환경). macOS는 에디터 실행만 확인했습니다. |
| Unreal Engine | **5.6** (Epic Games Launcher) |
| Visual Studio | 2022 또는 18, **"C++를 사용한 데스크톱 개발"** 워크로드. UE 모듈 빌드와 `ik_export` 빌드에 씁니다. 함께 설치되는 CMake를 사용합니다. |
| Python | 3.10 이상(시스템 Python). 패키지: `mido`, `numpy`. `soundfile`은 선택이며, 없으면 표준 `wave` 모듈로 WAV를 씁니다. |
| 인터넷 | `ik_export`를 처음 빌드할 때 GLM 라이브러리를 내려받습니다(CMake FetchContent). |
| UE 플러그인 | ChaosFlesh, DeformerGraph, ComputeFramework, PythonScriptPlugin, GeometryScripting, MetaHumanCharacter, MetaHumanCoreTech. `.uproject`에서 자동으로 켜집니다. |
| (선택) Vulkan SDK | IK 화면 확인 앱(`Vulkan_IK_Tutorial`)에만 필요합니다. 없으면 `ik_export`만 빌드됩니다. |

## 2. 받기

```bash
git clone https://github.com/KonkukCSECapstoneTeam2-26-1/PianoHandSimulator.git
cd PianoHandSimulator
pip install --user mido numpy
```

저장소에 없는 것과 다시 만드는 방법은 아래와 같습니다.

- `Data/Songs/*/*.wav`: 곡 파이프라인이 다시 만듭니다. UE에는 `SW_Song_*` 에셋으로 이미 들어 있습니다.
- `Content/PianoHand/FleshAssets/GC_*.uasset`: 100 MB를 넘는 Flesh 녹화 결과라 뺐습니다. 재생에는 필요 없습니다.

## 3. Unreal 프로젝트 빌드

**방법 1. 에디터에서**
`pianohand_simulator.uproject`를 더블클릭하고, "모듈을 다시 빌드하시겠습니까?"에 **예**를 누릅니다.

**방법 2. 명령줄에서** (에디터를 닫은 상태)

```bat
"C:\Program Files\Epic Games\UE_5.6\Engine\Build\BatchFiles\Build.bat" ^
  pianohand_simulatorEditor Win64 Development ^
  -Project="<저장소>\06_Project\pianohand_simulator\pianohand_simulator.uproject" -WaitMutex
```

마지막 줄에 `Result: Succeeded`가 나오면 성공입니다.

> **주의.** `git pull`로 C++(`Source/`)나 셰이더(`Shaders/`)가 바뀌었다면 **반드시 다시 빌드한 뒤** 에디터를 여세요.
> 이전 DLL로 열면 새 셰이더 파라미터를 찾지 못해 시작할 때 크래시가 납니다.
> 로그에는 `Shader parameter ... could not be bound` 같은 메시지가 남습니다.

## 4. IK 명령줄 프로그램 (`ik_export`)

곡 파이프라인이 **자동으로** 빌드합니다. 실행 파일이 없거나 소스보다 오래되었으면 Visual Studio의 CMake로 Release 빌드를 합니다.
직접 빌드할 때는 다음과 같이 합니다.

```bash
cd 02_Implementation/02_IK
cmake -S . -B build -DPH_BUILD_VIEWER=OFF
cmake --build build --config Release --target ik_export
# 결과: build/Release/ik_export.exe
./build/Release/ik_export.exe --fingering <운지 CSV> --out <출력 폴더> --name <곡 이름>
```

설정은 `PH_*` 환경 변수로 바꿉니다. 목록은 `02_Implementation/02_IK/IK_Export_Manual.md`를 보세요.
곡 파이프라인은 저장소 기본값을 쓰기 위해 `PH_*` 변수를 지우고 실행합니다.

## 5. 곡 파이프라인을 명령줄에서 실행 (UE 없이)

```bash
cd 06_Project/pianohand_simulator
python Scripts/song_pipeline/pipeline_cli.py <MIDI 경로> [--id <곡 id>] [--name <표시 이름>] [--no-audio]
```

- 출력 폴더는 `Data/Songs/<id>/`입니다.
  - 운지: `<id>_polyphonic_result.json`, `<id>_datatable.csv`
  - IK: `<id>_joints.csv`, `<id>_wrist.csv`, `<id>_L_joints.csv`, `<id>_L_as_r_joints.csv`, `<id>_L_wrist.csv`
  - 음원: `<id>.wav`
  - 기록: `song.json`(운지·IK 커밋 해시 포함), `pipeline.log`
- UE로 가져오기는 에디터 메뉴 `PianoHand`에서 합니다(부록 1의 3절).

## 6. 모듈 단독 실행 (개발용)

| 모듈 | 명령 |
|---|---|
| 운지법 일괄 처리 | `cd 02_Implementation/01_Fingering && python tools/run_batch.py` |
| 운지법 단위 테스트 | `cd 02_Implementation/01_Fingering && PYTHONIOENCODING=utf-8 python tests/test_<이름>.py` (15개 파일, 각각 실행, `FAIL 0건`이면 통과). Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8`이 없으면 출력 단계에서 실패합니다. |
| UE DataTable 변환 | `python tools/export_datatable.py <결과 JSON> <CSV>` |
| 음원 합성 | `python tools/render_audio.py deb_clai --stereo` (곡 이름, `--all` = 기준 코퍼스까지) |
| IK CSV 검증 | `python 06_Project/pianohand_simulator/Scripts/check_ik_csv.py <joints.csv>` → `RESULT: OK` |
| IK 화면 확인 (Vulkan) | `cmake -S . -B build && cmake --build build --config Release` 후 `Vulkan_IK_Tutorial.exe` |

## 7. 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| 에디터 시작 시 셰이더 오류로 크래시 | DLL이 소스보다 오래됨 → 3절의 빌드를 하세요. |
| `PianoHand` 메뉴가 없음 | PythonScriptPlugin이 꺼짐, 또는 `init_unreal.py` 오류 → 출력 로그에서 `ue_song_tools`를 검색하세요. |
| 곡 추가가 `CMake not found`로 실패 | Visual Studio C++ 워크로드를 설치하거나 `cmake`를 PATH에 넣으세요. |
| 곡 추가가 `No module named mido`로 실패 | `pip install --user mido numpy` |
| `git pull`이 `unable to unlink ... .umap`으로 실패 | 에디터가 레벨 파일을 잠그고 있음 → 에디터를 닫고 다시 하세요. |
| Python 스크립트가 `UnicodeEncodeError: 'cp949'`로 실패 | Windows 콘솔 인코딩 문제 → `PYTHONIOENCODING=utf-8`을 설정하세요. |
| 피부 주름 돌기가 보이지 않음 | `Content/PianoHand/Textures/Scan/` 스캔 텍스처가 없으면 이 기능은 자동으로 꺼집니다. |
