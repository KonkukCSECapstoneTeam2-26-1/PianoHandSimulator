# IK 내보내기 CSV (git 으로 받는 위치)

`Scripts/run_ik_import_deb_clai.py` 가 이 폴더의 CSV 를 먼저 읽는다(없으면 예전 위치 `Saved/IKExport/`).
pull 후 에디터 Output Log(Python)에서 아래 한 줄이면 `A_IK_DebClai` 가 다시 만들어진다.

```
exec(open(unreal.Paths.project_dir() + 'Scripts/run_ik_import_deb_clai.py').read())
```

| 파일 | 내용 | UE 에서 읽는 곳 |
|---|---|---|
| `deb_clai_joints.csv` | 손가락 관절 각도 (기준 자세 대비 변화량, 형식은 `Docs/Kyungmin/IK_Handoff_Format.md`) | 위 임포트 스크립트 → `A_IK_DebClai` |
| `deb_clai_wrist.csv` | 손목 위치·회전 | 손목 회전: 임포트 스크립트 / 손목 위치: `PH_MH_Hand` 의 `PianoHandWristMotionComponent`(`WristCsv`) → 건반 배치·손목 이동 |

---

## 손목 위치: UE 에서 어떻게 반영되나

**손 액터는 옮기지 않는다. 건반이 손에 맞춰 스스로 자리를 잡는다.**

- `PH_Piano`(`APianoKeyboardActor`, `bPlaceUnderHand` 켜짐)는 Play 시작(`BeginPlay`)마다 `PlaceUnderHand()` 로 위치를 다시 잡는다.
  손이 놓인 자리 = IK 손목 경로의 **평균** 위치가 되도록 IK 좌표계(건반)를 손 아래에 놓는다
  (`UPianoHandWristMotionComponent::GetIkFrame`, `IkOrigin` = `deb_clai_wrist.csv` 평균).
- 그래서 IK 에서 손목을 올리거나 앞으로 옮기면, UE 에서는 **건반이 그만큼 아래·뒤로** 자동으로 옮겨져 손과 건반의 상대 위치가 IK 와 같아진다.
- 손목 이동(M 키, `bEnabled`)을 켜면 손과 Flesh 액터가 그 평균에서 IK 경로만큼 움직인다. 꺼도 건반 배치는 위처럼 맞춰진다.

**새 CSV 를 받았을 때 할 일**
1. pull
2. 위 한 줄로 `A_IK_DebClai` 재임포트 (관절 각도가 바뀌었으므로 필수)
3. Play. 건반은 Play 시작 때 새 `deb_clai_wrist.csv` 로 다시 놓인다.
   - 에디터 화면(Play 전)의 건반은 처음 읽은 손목 CSV 를 기억하고 있어 `Rebuild` 를 눌러도 그대로일 수 있다. 에디터 화면도 맞추려면 레벨(또는 에디터)을 다시 연다.
   - `bPlaceUnderHand` 를 끄고 건반을 손으로 옮겨 둔 경우에는 자동으로 맞춰지지 않는다. 아래 "평균 위치 변화"만큼 직접 옮긴다.

**UE 에서 손목 위치만 바꾸면 안 되는 이유:** 손가락 관절 각도는 IK 가 그 손목 높이·깊이에서 건반에 닿도록 푼 값이다.
UE 에서 손(또는 건반)만 옮기면 손끝이 같은 거리만큼 건반 위로 뜨거나 속으로 파고든다.
손목 위치를 바꾸려면 아래처럼 **IK 를 다시 내보낸다**(코드 수정 없이 환경 변수만 주면 된다).

## 손목 위치 바꾸기 (IK 재내보내기)

| 환경 변수 | 뜻 | 현재 기본값 | 바꾸면 |
|---|---|---|---|
| `PH_WRIST_HEIGHT_MM` | 손목 기본 높이 = 흰 건반 윗면 위 거리 (mm). 이동 중 아치·검은 건반 보정이 이 위에 더해져 실제 평균은 약 3 mm 더 높다 | 59 (예전 값은 43) | 높이면 손가락이 손목 위로 덜 올라오지만 짧은 손가락(새끼·검지)이 건반에 덜 닿는다 |
| `PH_WRIST_REACH_MM` | 손가락 뿌리 줄 → 누를 건반까지 앞쪽 거리 (mm) | 36 (예전 값은 61) | 줄이면 손목이 건반 쪽(앞)으로 간다. 너무 줄이면 손가락이 접혀 겹침이 늘어난다 |
| `PH_WRIST_YAW_BASE_DEG` | 운지법 손목 yaw 에 더하는 기본 각도 (도, + = 새끼 쪽으로 꺾음) | 6 (예전 0) | 키우면 엄지가 앞으로 나와 덜 뻗지만 약지·새끼 쪽이 뒤로 물러난다. 12 이상은 손목 각도 한계 25도에 자주 걸린다 |
| `PH_PINKY_SIDE_MM` | 새끼가 누르는 동안 손목을 새끼 쪽으로 옮기는 거리 (mm) | 10 (예전 0) | 새끼가 옆으로 덜 모자란다. 엄지·약지가 같이 누를 때는 그쪽이 덜 닿는다 |
| `PH_PINKY_DROP_MM` | 새끼가 누르는 동안 손목을 낮추는 거리 (mm) | 15 (예전 0) | 새끼가 뻗지 않고 굽는다. 그동안 다른 손가락 관절이 손목보다 위로 올라올 수 있다 |
| `PH_REST_DROP_MM` | 쉬는 손가락 대기 목표 높이를 엄지 포함 전부 낮추는 거리 (mm) | 3 (예전 0) | 키우면 쉬는 손가락이 건반에 가까워지지만 이웃 손가락 겹침이 늘고, 5 mm 면 새끼가 건반에 닿는다 |

1. IK 빌드 (Vulkan SDK 필요, `02_Implementation/02_IK/README.md`):
   ```
   cd 02_Implementation/02_IK
   cmake -S . -B build && cmake --build build --config Release
   ```
2. 내보내기 (`build/Release` 에서, Git Bash 기준):
   ```
   cd build/Release
   PH_WRIST_HEIGHT_MM=55 PH_WRIST_REACH_MM=40 PH_EXPORT_CSV=1 PH_EXPORT_ONLY=1 ./Vulkan_IK_Tutorial.exe
   ```
   PowerShell 이면 `$env:PH_WRIST_HEIGHT_MM=55; $env:PH_WRIST_REACH_MM=40; $env:PH_EXPORT_CSV=1; $env:PH_EXPORT_ONLY=1; .\Vulkan_IK_Tutorial.exe`
   (끝난 뒤 `Remove-Item Env:PH_*` 로 지운다).
3. 출력에서 확인할 줄
   - 첫 줄 `wrist base height ... mm above white keys, wrist reach ... mm`: 준 값이 들어갔는지
   - `WRIST height`: 손목의 건반 위 평균 높이, 손가락 관절이 손목보다 위로 올라온 프레임 비율
   - `thumb / index / ... : tip error >= 1 cm`, `KEY ...`: 손끝이 건반에 닿는 비율
4. `ik_joints.csv` / `ik_wrist.csv` 를 이 폴더의 `deb_clai_joints.csv` / `deb_clai_wrist.csv` 로 복사하고
   `python Scripts/check_ik_csv.py Data/IKExport/deb_clai_joints.csv Data/IKExport/deb_clai_wrist.csv` (RESULT OK 확인)
5. 위 "새 CSV 를 받았을 때 할 일" 그대로.

값별 비교(deb_clai 오른손, 높이는 예전 단위 0.35~0.65 = 약 43~59 mm, 앞쪽 거리 1.2~0.5 = 61~26 mm)는
`02_Implementation/02_IK/src/Vulkan_IK_Tutorial.cpp` 의 `baseWristY` / `wristReachMargin` 주석에 있다.

---

## 현재 버전 (2026-12-02, 5차) — 쉬는 약지를 중지 가까이

- 버그 수정: 쉬는 손가락 목표에 뿌리 좌우 위치가 두 번 더해져(`restTipAt`, `fea4c8a` 부터) 쉬는 검지·약지·소지가 뿌리 간격만큼 더 벌어졌다.
  약지는 그 자리까지 닿으려고 쭉 뻗었다.
- 쉬는 손가락 벌림을 중지 방향 기준으로 50% 만 남김 (`PH_REST_SPLAY_PCT`, 기본 50, 100 = MetaHuman 기준 자세 벌림 그대로)

| 쉬는 약지 (deb_clai 오른손) | 전 | 후 |
|---|---|---|
| 중지와 손끝 좌우 간격 (중지도 쉴 때, 뿌리 간격 1.87 cm) | 3.92 cm | 2.28 cm |
| 거의 다 편 프레임 (뿌리→손끝 > 길이의 0.9) | 50.9% | 24.1% |
| 벌림 | 23.4도 | 11.8도 |

- 쉬는 검지도 중지 쪽으로 (간격 4.17 → 2.11 cm). 누르는 손가락 정확도 그대로(전체 0.51 cm), 겹침 7.0 → 6.5%, IK 미수렴 28.8 → 26.7%
- `deb_clai_wrist.csv` 는 바뀌지 않음 (손목 경로 같음). 관절 CSV 만 바뀌었으므로 재임포트만 하면 된다
- 남은 문제: 쉬는 새끼는 여전히 85% 프레임에서 거의 다 펴져 있다(짧은 새끼 + 높은 손목)
- `Scripts/check_ik_csv.py`: RESULT OK

| 환경 변수 추가 | 뜻 | 기본값 |
|---|---|---|
| `PH_REST_SPLAY_PCT` | 쉬는 손가락 좌우 줄 벌림을 중지 기준으로 남기는 비율 (%) | 50 (0 = 나란히, 100 = 기준 자세 벌림) |

## 이전 버전 (2026-12-02, 4차) — 새끼 자세, 손목 기본 각도, 쉬는 높이

- **운지법이 바뀌었다** (`3fc7022`, 약지·소지 쏠림 해소). 아래 "전"은 새 운지법에 이번 설정을 모두 끈 값이다.
- 새끼가 막대처럼 뻗던 문제: 새끼가 누를 때 손목을 새끼 쪽 10 mm 옮기고 15 mm 낮춘다
  - 새끼 뿌리→목표 거리 / 손가락 길이 1.13 → 0.91, MCP/PIP/DIP 64/0/3 → 30/33/26도
  - 새끼 손끝 평균 오차 1.21 → 0.58 cm
- 손목 기본 각도 새끼 쪽 6도: 엄지가 앞으로 나와 덜 뻗는다
- 쉬는 손가락 대기 높이 3 mm 낮춤: 쉬는 중지 손끝 1.33 → 1.04 cm, 새끼 0.72 → 0.34 cm (흰 건반 위 중앙값)
- 고친 버그: 새끼 때문에 손목이 잠깐 낮아진 순간에 시작한 음은 낮은 손목 기준 타건 깊이로 고정되어 다른 손가락이 닿지 않았다
  (약지 실패 38 → 56%). 타건 깊이는 기본 높이 아래 손목으로 고르지 않게 했다.

| 지표 (deb_clai 오른손) | 전 | 후 |
|---|---|---|
| 손끝 오차 1 cm 이상: 엄지 / 검지 / 중지 / 약지 / 새끼 | 24.1 / 7.5 / 10.6 / 24.0 / 40.3% | 17.9 / 9.9 / 11.0 / **43.4** / 21.6% |
| 전체 손끝 평균 오차 | 0.59 cm | 0.51 cm |
| 손가락 관절이 손목 위인 프레임 | 0.6% | 26.4% (새끼가 누를 때 손목을 낮추므로) |
| 이웃 손가락 겹침 / IK 미수렴 | 4.7 / 31.5% | 7.0 / 28.8% |

- **약지가 나빠졌다.** 새 운지법에서 약지는 주로 검은 건반(1826 프레임 중 1627)을 누르는데, 손목을 새끼 쪽으로 꺾고(6도)
  새끼 쪽으로 옮기면(10 mm) 약지가 같이 끌려간다. `PH_PINKY_SIDE_MM=5` 면 약지 34.9% / 새끼 24.1% / 엄지 20.4%, 전체 0.53 cm.
- **평균 위치 변화** (`deb_clai_wrist.csv` 평균, IK 축): 앞 −0.08, 위 −0.41, 옆 −0.55 cm. 건반 자동 배치(`bPlaceUnderHand`)면 할 일 없음.
- 손목 yaw 범위 −8 ~ 14 → −2 ~ 20도.
- `Scripts/check_ik_csv.py`: RESULT OK

## 이전 버전 (2026-12-02, 3차) — 손목 높이·앞뒤

- 손목이 낮아 손가락 관절(주로 중지 PIP)이 손목보다 위로 올라오던 문제
  - 손목 기본 높이 43 → 59 mm (`baseWristY` 0.35 → 0.65 단위), 앞쪽 거리 61 → 36 mm (`wristReachMargin` 1.2 → 0.7 단위)
  - 손가락 관절이 손목보다 위인 프레임 72.8 → 0.3%, 손목의 흰 건반 위 평균 높이 4.68 → 6.21 cm
- **평균 위치 변화** (`deb_clai_wrist.csv` 평균, IK 축): 앞(x) **+2.00 cm**, 위(y) **+1.53 cm**, 옆(z) +0.04 cm.
  `bPlaceUnderHand` 가 켜져 있으면 건반이 자동으로 따라오므로 할 일 없음
- 정확도 (손끝 오차 1 cm 이상 비율, 엄지/검지/중지/약지/새끼): 38.1 / 4.7 / 6.1 / 15.2 / 32.5% → 25.8 / 8.9 / 6.4 / 18.4 / 40.5%
  - 엄지는 좋아지고 **새끼·검지는 나빠짐**(새끼는 가장 짧아 손목이 높으면 아래로 덜 닿음. 손목을 앞으로 옮겨도 회복 안 됨)
  - 전체 손끝 평균 오차 0.51 → 0.54 cm, IK 미수렴 37.4 → 30.5%, 이웃 겹침 3.6 → 5.1%
- `Scripts/check_ik_csv.py`: RESULT OK

## 이전 버전 (2026-12-02, 2차) — 엄지 MCP / IP 역꺾임

- 엄지 MCP / IP 가 손등 쪽으로 젖혀져 UE 에서 역으로 꺾여 보이던 문제 수정
  - IK 엄지 MCP / IP 젖힘 한계 15 → 0도 (CMC 젖힘 25도는 유지)
  - 젖힘 프레임: 쉬는 엄지 MCP 71.3 / IP 74.3% → 0%, 누르는 엄지 17.7 / 34.1% → 0%
  - CSV 확인: UE 최종 각도(기준 자세 + CSV) thumb_02 / thumb_03 최솟값 0.00도
  - 엄지 흰 건반 1 cm 이내 72.9 → 76.9%, IK 미수렴 35.2 → 37.4%, 쉬는 엄지 높이 그대로(중앙값 1.86 cm)
  - 엄지 한 프레임 관절 변화 경고 감소: thumb_02 73.3 → 58.8도, thumb_03 47.0 → 32.0도

## 이전 버전 (2026-12-02, 1차) — 쉬는 엄지 높이

- 생성: `02_Implementation/02_IK` Release, `PH_EXPORT_CSV=1 PH_EXPORT_ONLY=1` (deb_clai, 7447 프레임, 30 FPS)
- 변경: 쉬는 엄지가 스키닝 후 흰 건반에 파묻히던 문제 수정
  - 쉬는 엄지 뼈대 최저점(MCP/IP/끝)을 건반 위 1.8 cm 에 둠, 엄지 CMC 젖힘 한계 15 → 25도
  - 쉬는 엄지 뼈대 최저점 높이 중앙값 0.57 → 1.87 cm, 1 cm(피부 두께) 미만 프레임 85.8 → 0.8%
  - 엄지 흰 건반 1 cm 이내 74.3 → 72.9%, 전체 손끝 평균 오차 0.51 → 0.52 cm
- `Scripts/check_ik_csv.py`: RESULT OK
