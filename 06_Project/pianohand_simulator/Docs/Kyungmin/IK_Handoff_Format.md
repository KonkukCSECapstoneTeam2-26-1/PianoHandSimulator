# IK → Flesh/스키닝 인계 형식 (v1 초안)

02_IK가 계산한 손가락 관절 각도를 UE5 손(MetaHuman)에 넘기는 형식이다. IK 쪽은 UE 없이 **CSV 두 개**만 내보내면 되고, `AnimSequence` 변환은 `Scripts/import_ik_csv_to_anim.py`가 한다.

```
IK 프로그램 ──▶ joints.csv + wrist.csv ──▶ check_ik_csv.py (검증) ──▶ import_ik_csv_to_anim.py ──▶ AnimSequence ──▶ Flesh / 스키닝
```

## 1. 파일

| 파일 | 내용 | 행 단위 |
|---|---|---|
| `*_joints.csv` | 손가락 관절 각도 (필수) | 프레임 × 뼈 |
| `*_wrist.csv` | 손목 위치·회전 (선택) | 프레임 |

오른손만 먼저 받는다. 스키닝 쪽에는 오른손 메시(`SKM_MH_Hand_R`)만 있다.

**왼손 (2026-12-06 추가)**: IK 는 `ik_joints_L.csv` / `ik_wrist_L.csv` 도 함께 내보낸다. 열은 같고 뼈 이름 끝만 `_l` 이다(`hand[0..4]`, 엄지→소지).
IK 왼손은 오른손을 좌우(z)로 뒤집은 거울상이라, 내보낼 때 `abd_deg` · `twist_deg` 부호를 뒤집어 **오른손과 같은 해부학 부호**(abd + = 엄지 쪽)로 맞췄다.
`flex_deg` 와 손목 `yaw_deg` · `roll_deg` 는 원래 같은 부호다. 손목 `x/y/z_cm` 은 오른손처럼 IK 축 그대로(왼손은 z 가 음수 쪽).
`check_ik_csv.py` 는 `_r` 이름만 알아서, 검증하려면 `_l,` 을 `_r,` 로 바꾼 사본에 돌린다.

## 2. 열

**joints.csv**: `frame,time_ms,bone,flex_deg,abd_deg,twist_deg`

| 열 | 뜻 |
|---|---|
| `frame` | 0부터 연속 정수 |
| `time_ms` | `frame × 1000 / 30` (±1 ms) |
| `bone` | 아래 19개 뼈 이름 중 하나 |
| `flex_deg` | 굴곡. **닫히는 방향이 +** |
| `abd_deg` | 벌림(외전·내전). 손가락을 옆으로 벌리는 회전 |
| `twist_deg` | 손가락 축을 도는 회전 |

각도는 **기준 자세 대비 변화량(도)** 이다. 기준 자세(손가락이 거의 펴진 MetaHuman 기본 자세)에서 0이다.

**wrist.csv**: `frame,time_ms,x_cm,y_cm,z_cm,yaw_deg,pitch_deg,roll_deg`

## 3. 뼈 이름 (IK가 채우는 15개 + 선택 4개)

IK 프로그램(`Vulkan_IK_Tutorial.cpp`, `initHand`)은 손가락마다 관절 4개(`joints[0..3]`)를 두고, **앞의 3개만 각도(`angle`)를 가진다.** `joints[3]`은 손가락 끝 위치일 뿐이다. 그래서 대응은 이렇다.

| 손가락 | IK `joints[j]` | UE 뼈 |
|---|---|---|
| 엄지 | `[0]`, `[1]`, `[2]` | `thumb_01_r`, `thumb_02_r`, `thumb_03_r` |
| 검지·중지·약지·소지 | `[0]` (MCP) | `<finger>_01_r` |
| | `[1]` (PIP) | `<finger>_02_r` |
| | `[2]` (DIP) | `<finger>_03_r` |
| | 없음 | `<finger>_metacarpal_r` (선택, 생략하면 기준 자세 유지) |

`<finger>` = `index`, `middle`, `ring`, `pinky`. IK의 `hand[5..9]`가 오른손(엄지→소지 순)이다.

IK 모델에는 중수골(metacarpal) 관절이 없어서, `metacarpal` 뼈 4개는 보내지 않아도 된다(검증기가 경고만 한다).

## 4. 검증

보내기 전에 아래를 실행한다. UE는 필요 없다.

```
python Scripts/check_ik_csv.py joints.csv [wrist.csv]
```

- **ERROR**: 헤더, 뼈 이름, 프레임 번호, `time_ms`, 프레임 수가 규칙에 안 맞음. 임포트가 막힌다.
- **WARN**: 각도 범위를 벗어났거나(부호·단위 실수 의심) 한 프레임에 크게 튐(연속성 의심). 임포트는 되지만 확인이 필요하다.

## 5. 가져오기 (UE 에디터)

```python
IK_JOINTS_CSV = r'C:/path/to/joints.csv'
IK_WRIST_CSV  = r'C:/path/to/wrist.csv'
IK_ANIM_NAME  = 'A_IK_Import'
exec(open(r'<project>/Scripts/import_ik_csv_to_anim.py').read())
```

손목 위치는 기본으로 적용되지 않는다(IK 축과 UE 축이 달라서). 시험하려면 `IK_APPLY_WRIST_TRANSLATION = True`를 먼저 지정한다. IK 프로그램에서 이 CSV를 뽑는 방법은 `IK_Export_Patch.md`에 있다.

결과는 `/Game/Characters/MetaHumanHand/<IK_ANIM_NAME>`. 임포터가 맞는지는 `Scripts/test_ik_import.py`로 확인한다. 샘플 CSV는 `A_MH_Hand_Cycle`과 같은 동작이라, 가져온 결과가 그 애니메이션과 같아야 한다.

## 6. 샘플

`Docs/Kyungmin/samples/ik_sample_joints.csv`, `ik_sample_wrist.csv` (4초 쥐었다 펴기, 121프레임). 생성: `python Scripts/make_sample_ik_csv.py`.

## 7. 미확정 사항

| # | 항목 | 현재 가정 | 확인할 곳 |
|---|---|---|---|
| 1 | `flex_deg` 부호 | 닫힘 = +. **코드로 확인됨**: IK는 굴곡을 음수로 저장한다(`flexionExtension.x = -굴곡한계`, 단위 라디안) | 내보낼 때 `flex_deg = -degrees(angle.x)` |
| 2 | `abd_deg`, `twist_deg`의 부호와 축 | `abd_deg = degrees(angle.y)`, `twist_deg = degrees(angle.z)`를 그대로 pitch, roll로 적용 | **abd 확인됨(2026-11-27)**: IK abd +는 엄지 쪽(+y축 회전, 엄지가 −z), MetaHuman 손가락 뿌리 pitch +는 새끼 쪽(`Scripts/check_ik_abd_sign.py`, 네 손가락 모두)이라 `SIGN['abd'] = -1`로 바꿈. 엄지는 굽힘 평면 문제(11번)가 남아 `THUMB_ABD_SIGN = +1` 유지. twist는 미확인 |
| 3 | 손목 위치의 단위·축 | IK는 cm가 아니라 자체 단위(흰 건반 폭 0.45 = 실제 2.3 cm, 약 5.1배)이고 x=앞뒤, y=높이, z=좌우. UE는 Z-up 왼손 좌표계 | 단위는 내보낼 때 환산. 축 변환은 아직 없어서 **임포터는 손목 위치를 기본으로 적용하지 않는다** |
| 4 | 손목 회전 | **2026-11-29 반영**: IK가 운지법 `WristYawDeg`·`WristRollDeg`를 읽어 손목을 돌린다(yaw 그대로 ±25° 제한, roll 절반, 지수 보간 + 최대 120°/s). `wrist.csv`의 `yaw_deg`·`roll_deg`는 운지법과 같은 **해부학 부호**(yaw + = 새끼 쪽으로 돌림, roll + = 엄지 쪽 들림), `pitch_deg`는 0. **관절 각도는 손 좌표계 기준**이라 손목 회전이 빠져 있다 | **2026-11-30 임포터 반영**(`WRIST_RETARGET`): `hand_r`에 로컬 축을 그대로 쓰지 않고 손 기준 축으로 넣는다. yaw = 손바닥 법선(손가락 방향 × 검지→소지) 축, roll = 손가락 방향(중지 01→02) 축, 부호는 기준 자세에서 돌려 보고 정함. 확인 로그: yaw +10 → 중지 뿌리 1.25 cm 새끼 쪽, roll +10 → 검지 뿌리 0.49 cm 위·소지 뿌리 0.47 cm 아래. deb_clai yaw ±15°, roll ±6°. 끄려면 임포트 전에 `IK_WRIST_RETARGET = False` |
| 5 | 손목 위치 처리 | 미정 | `hand_r` 트랙으로 넣을지 컴포넌트 이동으로 처리할지 팀에서 결정 |
| 6 | 프레임 연속성 | **점프 위험이 코드로 확인됨**: 매 타임스텝마다 관절 각도를 0으로 초기화하고 최대 40회 반복해서 푼다. 웜스타트는 국소해에 고착되어 의도적으로 뺐다(코드 주석) | 검증기가 경고함. 초기값은 건드리지 말고 기록한 각도를 시간 방향으로 평활화하는 것을 검토 |
| 7 | 손가락 비율 | IK의 마디 비율은 모든 손가락 공통 1 : 0.5 : 0.25, 손바닥 없음 | 각도만 넘기면 MetaHuman 손의 마디 길이가 달라 손끝이 건반 위치에 정확히 안 닿을 수 있음. 실측(`Scripts/dump_hand_proportions.py`, cm): 근위/중간 = 검지 4.01/1.96, 중지 4.33/2.56, 약지 3.74/2.84, 소지 2.55/1.56. 엄지는 MetaHuman에 손허리뼈 전용 뼈가 없어 `thumb_01`이 손허리뼈라서 손허리뼈/첫마디 = 4.08/2.39(같은 열이지만 한 칸 밀린 값). IK 엄지 뿌리는 MCP 줄에서 4.5 cm 뒤(해부학 추정, `thumb_01` 위치 실측 후 교체)에 두고, 엄지는 건반 앞쪽을 누른다(흰 건반 0.2, 검은 건반 0.3 IK 단위 앞). 손바닥(손목→MCP) 7.2~8.1, 손가락 뿌리 간격 1.9~2.1. 원위 마디는 뼈가 없어 정점으로 잰 값(검지 약 2.1)을 쓴다. 손가락마다 길이가 달라 공통 비율로는 완전히 맞지 않음 |
| 8 | 왼손 | **CSV 는 내보냄**(`ik_joints_L.csv` / `ik_wrist_L.csv`, 1절). 임포터는 아직 `_r` 만 다룬다 | UE 왼손은 오른손 거울(Scale Y −1, `Left_Hand_IK_Export_Request.md`)이라 `_l` → 거울 손의 `_r` 뼈로 매핑 예정. IK 왼손 엄지 CMC twist 한계(0~15도)가 거울상이 아니라 왼손 엄지 twist 는 해부학적으로 반대쪽(CSV −15~0도)으로 돈다 |
| 9 | 손가락 움직임의 프레임 속도 의존 | 손가락 타겟 보간이 호출 1회당 고정 비율(0.25)이라 갱신 속도에 따라 움직임이 달라짐 | 내보내기는 60 Hz로 계산해 30 FPS로 기록(패치에 반영). 근본 해결은 `dt` 기반 보간 |
| 10 | IK의 "손목" 위치 | **2026-11-29 반영**: IK에 손바닥(손목→MCP 7.6 cm, 실측 7.2~8.1의 중간)이 생겨 `wrist.csv`의 `x/y/z_cm`은 손가락 뿌리 줄이 아니라 **진짜 손목(`hand_r`) 위치**다. 이전 CSV보다 x가 약 7.6 cm 작다(손목 쪽). 손목 앞뒤 이동 범위 0.8 → 2.6 cm | 손바닥 길이는 손가락 공통값이라 손가락별 실측값과는 차이가 남. 손목 위치 적용은 3·5번(축·처리 방식) 결정 후 |
| 11 | 엄지 기준 자세와 굽힘 축 | **엄지는 위 2절의 "MetaHuman 기준 자세 대비 변화량"이 아니다.** IK 엄지의 0도는 세 마디가 일자로 펴져 다른 손가락과 나란히 정면(+x)을 보는 자세(맞섬 없음)이고, flex는 다른 손가락과 같은 평면(IK z축 회전)에서 잰다. `joints[0..2]` = CMC / MCP / IP = `thumb_01/02/03`(어긋남 없음). MetaHuman 엄지는 굽는 평면이 다르므로 임포터가 flex를 엄지 로컬 yaw에 그대로 넣으면 방향이 맞지 않는다 | 임포터 엄지 매핑(방향 리타깃 등)을 정할 것. 2026-11-22 IK 수정: 엄지 대기 타겟과 관절 한계를 고쳐 MCP 94도 갈고리 자세를 없앰(deb_clai 중앙값 −38/93/32 → −12/34/28도). 2026-11-27 재내보내기·`A_IK_DebClai` 재임포트(`3349a59`)로 UE 엄지 끝 조임 해소. 2026-11-27 임포터 엄지 리타깃: `thumb_01`(CMC)만 손 기준 축(굽힘 = 손바닥 쪽, 벌림 = 손가락에서 멀어지는 쪽)으로 넣고 `thumb_02/03`(경첩 관절)은 로컬 yaw 유지. 세 마디 모두 리타깃하면 경첩이 못 굽는 방향으로 꺾여 보였음. 근본 한계는 IK 손목 회전·앞뒤 이동·손바닥 부재(4·10번) |
