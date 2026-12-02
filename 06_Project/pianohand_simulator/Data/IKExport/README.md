# IK 내보내기 CSV (git 으로 받는 위치)

`Scripts/run_ik_import_deb_clai.py` 가 이 폴더의 CSV 를 먼저 읽는다(없으면 예전 위치 `Saved/IKExport/`).
pull 후 에디터 Output Log(Python)에서 아래 한 줄이면 `A_IK_DebClai` 가 다시 만들어진다.

```
exec(open(unreal.Paths.project_dir() + 'Scripts/run_ik_import_deb_clai.py').read())
```

| 파일 | 내용 |
|---|---|
| `deb_clai_joints.csv` | 손가락 관절 각도 (기준 자세 대비 변화량, 형식은 `Docs/Kyungmin/IK_Handoff_Format.md`) |
| `deb_clai_wrist.csv` | 손목 위치·회전 |

## 현재 버전 (2026-12-02, 2차)

- 엄지 MCP / IP 가 손등 쪽으로 젖혀져 UE 에서 역으로 꺾여 보이던 문제 수정
  - IK 엄지 MCP / IP 젖힘 한계 15 → 0도 (CMC 젖힘 25도는 유지)
  - 젖힘 프레임: 쉬는 엄지 MCP 71.3 / IP 74.3% → 0%, 누르는 엄지 17.7 / 34.1% → 0%
  - CSV 확인: UE 최종 각도(기준 자세 + CSV) thumb_02 / thumb_03 최솟값 0.00도
  - 엄지 흰 건반 1 cm 이내 72.9 → 76.9%, IK 미수렴 35.2 → 37.4%, 쉬는 엄지 높이 그대로(중앙값 1.86 cm)
  - 엄지 한 프레임 관절 변화 경고 감소: thumb_02 73.3 → 58.8도, thumb_03 47.0 → 32.0도

## 이전 버전 (2026-12-02, 1차)

- 생성: `02_Implementation/02_IK` Release, `PH_EXPORT_CSV=1 PH_EXPORT_ONLY=1` (deb_clai, 7447 프레임, 30 FPS)
- 변경: 쉬는 엄지가 스키닝 후 흰 건반에 파묻히던 문제 수정
  - 쉬는 엄지 뼈대 최저점(MCP/IP/끝)을 건반 위 1.8 cm 에 둠, 엄지 CMC 젖힘 한계 15 → 25도
  - 쉬는 엄지 뼈대 최저점 높이 중앙값 0.57 → 1.87 cm, 1 cm(피부 두께) 미만 프레임 85.8 → 0.8%
  - 엄지 흰 건반 1 cm 이내 74.3 → 72.9%, 전체 손끝 평균 오차 0.51 → 0.52 cm
- `Scripts/check_ik_csv.py`: RESULT OK
