# ik_export 사용 설명서

운지법 CSV 를 받아 양손 IK 를 풀고, UE 가 임포트하는 관절 각도 · 손목 CSV 를 만드는 명령줄 프로그램입니다.
**Vulkan SDK 가 없어도 됩니다.** 화면 앱(`Vulkan_IK_Tutorial`)의 `PH_EXPORT_CSV=1` 내보내기와 결과가 바이트 단위로 같습니다.

```
운지 결과 JSON ──export_datatable.py──> 운지 CSV ──ik_export──> deb_clai_joints.csv · _wrist.csv · _L_joints.csv · _L_wrist.csv ──> UE 임포트
 (01_Fingering)                          (DataTable)              (이 문서)                       (Data/IKExport)
```

## 1. 준비물

| 필요한 것 | 비고 |
|---|---|
| CMake 3.21 이상 | Visual Studio 설치에 들어 있는 것도 됩니다 |
| C++23 컴파일러 | Visual Studio 2022 의 "C++를 사용한 데스크톱 개발" |
| git, 인터넷 | 처음 구성할 때 CMake 가 GLM(수학 라이브러리)을 받습니다 |

Vulkan SDK · GLFW 는 필요 없습니다. 만든 `ik_export.exe` 는 Visual C++ 런타임만 씁니다.

## 2. 빌드

`02_Implementation/02_IK` 에서:

```
cmake -S . -B build
cmake --build build --config Release --target ik_export
```

- 결과: `build/Release/ik_export.exe`
- Vulkan SDK 가 없으면 구성 단계에 `Vulkan SDK (or glslc) not found: building ik_export only` 가 나오고 화면 앱은 건너뜁니다. 정상입니다.
- Vulkan SDK 가 있는데도 화면 앱을 빼고 싶으면 `cmake -S . -B build -DPH_BUILD_VIEWER=OFF`.
- **Release 로 빌드하세요.** Debug 는 수십 배 느립니다. Release 는 deb_clai(3분 48초 곡) 양손이 약 5초입니다.
- IK 코드를 고친 뒤에는 두 번째 줄만 다시 실행하면 됩니다.

## 3. 실행

```
ik_export [--fingering <운지 CSV>] [--out <폴더>] [--name <이름>]
```

| 인자 | 뜻 | 생략하면 |
|---|---|---|
| `--fingering` | 01_Fingering 이 만든 UE5 DataTable CSV (`*_polyphonic_result_datatable.csv`) | 환경 변수 `PH_FINGERING_CSV`, 그것도 없으면 `01_Fingering/results/ue5/deb_clai_polyphonic_result_datatable.csv` |
| `--out` | CSV 를 쓸 폴더. 없으면 만듭니다 | 현재 폴더 |
| `--name` | 파일 이름 앞부분 | 화면 앱과 같은 `ik_joints.csv`, `ik_wrist.csv`, `ik_joints_L.csv`, `ik_wrist_L.csv` |
| `-h`, `--help` | 사용법 출력 | |

`--name deb_clai` 이면 `Data/IKExport` 의 이름 규칙대로 씁니다.

| 손 | 관절 각도 | 손목 |
|---|---|---|
| 오른손 | `deb_clai_joints.csv` | `deb_clai_wrist.csv` |
| 왼손 | `deb_clai_L_joints.csv` | `deb_clai_L_wrist.csv` |

### 예: deb_clai 를 UE 폴더에 바로 쓰기

Git Bash (`02_Implementation/02_IK` 에서):
```
./build/Release/ik_export.exe --out ../../06_Project/pianohand_simulator/Data/IKExport --name deb_clai
```

PowerShell:
```
.\build\Release\ik_export.exe --out ..\..\06_Project\pianohand_simulator\Data\IKExport --name deb_clai
```

### 예: 다른 곡

운지 결과 JSON 이 있으면 DataTable CSV 로 바꾼 뒤 넣습니다 (`02_Implementation/01_Fingering` 에서).
```
python tools/export_datatable.py results/prelude-bwv-846_polyphonic_result.json -o ../02_IK/build/prelude-bwv-846.csv
cd ../02_IK
./build/Release/ik_export.exe --fingering build/prelude-bwv-846.csv --out build/out --name prelude-bwv-846
```
건반 좌표는 C4(60번 음) 기준으로 고정이라, 곡의 음역이 달라도 IK 좌표계(= UE 배치)는 같습니다.

### 종료 코드

| 코드 | 뜻 |
|---|---|
| 0 | 네 파일 모두 썼음 |
| 1 | 운지 CSV 를 못 읽음, 출력 폴더를 못 만듦, 또는 출력 파일이 비어 있음 |
| 2 | 인자 오류 (모르는 인자, 값이 빠진 인자) |

운지 CSV 를 못 읽으면 **아무것도 쓰지 않고** 멈춥니다. (화면 앱은 이때 모의 데이터로 대신하지만, 내보내기에서 그러면 엉뚱한 CSV 가 생기므로.)

## 4. 설정 바꾸기 (환경 변수)

IK 설정은 화면 앱과 같은 환경 변수로 바꿉니다. 아무것도 주지 않으면 저장소의 현재 기본값(`Data/IKExport/README.md` 의 최신 차수)입니다.
자주 쓰는 것만 적습니다. 전체 목록과 측정 근거는 `src/ik_core.hpp` 앞부분 주석에 있습니다.

| 환경 변수 | 뜻 | 기본값 |
|---|---|---|
| `PH_WRIST_HEIGHT_MM` | 손목 기본 높이 = 흰 건반 윗면 위 거리 (mm) | 59 |
| `PH_WRIST_REACH_MM` | 손가락 뿌리 줄 → 누를 건반까지 앞쪽 거리 (mm) | 36 |
| `PH_WRIST_YAW_BASE_DEG` | 손목 yaw 기본 각도 (도, + = 새끼 쪽) | 6 |
| `PH_LOOKAHEAD_MS` | 다음 음을 미리 보는 시간 (ms, 0 = 끔) | 250 |
| `PH_REACH_FIX` | 손목 도달 범위 보정 (roll 포함, 0 = 끔) | 1 |
| `PH_IK_DUAL` | 두 출발점 IK (0 끔, 1 모든 손가락, 2 엄지만) | 2 |
| `PH_ABD_DIFF` | 이웃 손가락 벌림 차이 제한 (0 = 끔) | 1 |
| `PH_REST_BETWEEN` | 양옆이 누르는 쉬는 손가락을 두 이웃 사이(손가락 순서대로)에 둠 (0 = 자기 줄) | 1 |
| `PH_REST_EXTEND` | 양옆이 누르는 쉬는 손가락을 곧게 뻗어 건반에서 띄움 (`PH_REST_EXTEND_PCT` 길이 %, `PH_REST_EXTEND_LIFT_MM` 높이) | 1 (92 %, 15 mm) |
| `PH_REST_DIP_PCT` | 쉬는 손가락 끝마디 연동 DIP = PIP x % (0 = 끔) | 67 |
| `PH_REST_BLEND_MS` | 위 목표 · 연동이 바뀔 때 섞는 시간 (ms) | 120 |
| `PH_FINGERING_CSV` | `--fingering` 과 같음 (인자가 우선) | |

Git Bash: `PH_WRIST_HEIGHT_MM=55 ./build/Release/ik_export.exe --out ...`
PowerShell: `$env:PH_WRIST_HEIGHT_MM=55; .\build\Release\ik_export.exe --out ...` (끝나면 `Remove-Item Env:PH_*`)

설정을 바꿔 만든 CSV 를 저장소에 올릴 때는 `Data/IKExport/README.md` 에 차수를 새로 적어 주세요.

## 5. 출력 확인

실행 중에 진행률(`[Export] 300/7447 (4%)`)이, 끝나면 진단이 나옵니다. 오른손은 `[Export] `, 왼손은 `[Export L] ` 로 시작합니다.

| 줄 | 보는 것 |
|---|---|
| `[Fingering] N notes loaded (skipped 0), length ..s, keys a~b` | 곡이 맞게 읽혔는지. skipped 가 0 이 아니면 운지 CSV 를 확인 |
| `wrist base height ... mm above white keys, wrist reach ... mm` | 환경 변수가 들어갔는지 |
| `thumb / index / ... : tip error >= 1 cm` | 손가락별로 손끝이 목표에서 1 cm 넘게 벗어난 누름 프레임 비율 |
| `IK not converged in 40 iterations` | 참고용. 도달 범위 끝 목표가 많으면 높아집니다 |
| `max joint angle change between frames` | 프레임 사이 큰 각도 변화 (튐) |

형식 검증 (`06_Project/pianohand_simulator` 에서):
```
python Scripts/check_ik_csv.py Data/IKExport/deb_clai_joints.csv Data/IKExport/deb_clai_wrist.csv
```
`RESULT: OK` 를 확인합니다. 검증기는 오른손 뼈 이름(`_r`)만 알아서, 왼손은 `_l,` 을 `_r,` 로 바꾼 사본으로 검사합니다
(Git Bash: `mkdir -p Saved && sed 's/_l,/_r,/' Data/IKExport/deb_clai_L_joints.csv > Saved/l_as_r.csv`, 그다음
`python Scripts/check_ik_csv.py Saved/l_as_r.csv Data/IKExport/deb_clai_L_wrist.csv`. `Saved/` 는 git 에 올라가지 않습니다).
떨림은 `python Scripts/ik_jitter_report.py` 로 차수 사이를 비교합니다.

CSV 형식(열, 부호 규약, 단위)은 `06_Project/pianohand_simulator/Docs/Kyungmin/IK_Handoff_Format.md` 를 보세요.

## 6. 문제 해결

| 증상 | 원인 · 해결 |
|---|---|
| `cannot load fingering CSV` (종료 코드 1) | 경로 확인. 상대 경로는 실행한 폴더 기준입니다 |
| 구성 단계에서 GLM 을 못 받음 | git · 인터넷 연결 확인. 한 번 받으면 `build/_deps` 에 남습니다 |
| `warning C4819` 후 이상한 구문 오류 | 소스가 BOM 없는 UTF-8 로 저장된 경우입니다. `src/*.cpp`, `src/*.hpp` 는 **UTF-8 (BOM 포함)** 으로 저장해 주세요 |
| 매우 느림 | Debug 빌드입니다. `--config Release` |
| 화면 앱 결과와 다름 | 같은 커밋 · 같은 환경 변수인지 확인. 남은 `PH_*` 환경 변수가 있으면 결과가 바뀝니다 |

## 7. 코드 구조 (IK 를 고칠 때)

| 파일 | 내용 |
|---|---|
| `src/ik_core.hpp` | IK 전체: 상수 · 환경 변수, 운지 CSV 읽기, 손 모델(`initHand`), 손목 배치와 IK 풀이(`updateJacobianKinematics`), CSV 내보내기 · 진단(`exportJointAnglesCsv`) |
| `src/ik_export.cpp` | 명령줄 인자 처리와 `IkCore` 실행만 |
| `src/Vulkan_IK_Tutorial.cpp` | 화면 앱. `IkCore` 를 상속하고 렌더링만 담당 |

IK 를 고치면 `ik_core.hpp` 한 곳만 고치면 두 프로그램에 같이 들어갑니다.
`ik_core.hpp` 는 전역 정의를 담고 있어 실행 파일마다 `.cpp` 하나에서만 include 합니다.
