"""UE5 DataTable CSV 열 계약 검증 — IK 가 열 번호로 읽는다.

## 왜 필요한가

`02_IK` 의 `loadFingeringCsv()` 는 CSV 를 **열 이름이 아니라 번호**로 읽는다.

```cpp
note.pitch        = std::stoi(cols[1]);
note.wrist_yaw_deg = std::stof(cols[11]);
note.key_hold_ms   = std::stof(cols[13]);
```

그래서 운지법이 열을 추가·삭제·재배치하면 **IK 가 조용히 엉뚱한 값을 읽는다.**
예외도 나지 않는다. 숫자 열끼리 자리가 바뀌면 파싱은 성공하기 때문이다.

2026-11-30 에 건반 좌표 4열(TargetXMm/TargetYMm/TargetZMm/WristXMm)을 뺐다
(`01_Design/17_Keyboard_Interface_Request.md` 요청 C, C-1 채택).
네 열이 모두 13번 뒤에 있어 IK 가 쓰는 인덱스는 그대로였지만, 다음에 또
열을 건드릴 때 같은 운이 따르리라는 보장이 없다.

이 테스트는 두 가지를 고정한다.

  1. IK 가 읽는 인덱스에 기대한 열이 와 있는가
  2. IK 소스가 실제로 읽는 인덱스가 그 범위 안에 있는가 (C++ 를 직접 파싱)

실행: python tests/test_datatable_contract.py
"""
import os
import re
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "tools"))
sys.path.insert(0, FINGERING_DIR)

import export_datatable as EX  # noqa: E402

IK_SOURCE = os.path.abspath(os.path.join(
    FINGERING_DIR, "..", "02_IK", "src", "Vulkan_IK_Tutorial.cpp"))

#: IK 가 번호로 읽는 열. 이 표가 두 모듈 사이의 계약이다.
#: 값을 바꾸려면 IK 의 loadFingeringCsv() 도 같이 고쳐야 한다.
IK_COLUMN_CONTRACT = {
    1: "Pitch",
    2: "StartMs",
    3: "DurationMs",
    4: "Hand",
    6: "Finger",
    7: "Pressure",
    11: "WristYawDeg",
    12: "WristRollDeg",
    13: "KeyHoldMs",
    # 18번은 조건부다. IK 는 `PH_WRIST_X_FINGERING=1` 일 때만 쓰고, 열이 없으면
    # NaN 으로 두고 손목 좌우 위치를 자체 계산한다. 즉 없어도 기본 동작은 멀쩡하다.
    # 2026-11-30 C-1 결정으로 뺐다가 IK 의 비교 실험 요청으로 되살린 열이라,
    # 자리를 다시 옮기면 그 실험이 조용히 엉뚱한 값을 읽는다.
    18: "WristXMm",
}

#: IK 는 `cols.size() < 14` 인 행을 버린다.
IK_MIN_COLUMNS = 14


def build_full_header():
    """모든 선택 열이 있을 때의 헤더. 실제 내보내기와 같은 경로로 만든다."""
    optional = EX.OPTIONAL_COLUMNS
    return EX.build_header(optional)


def check_contract(header):
    print("1. IK 가 번호로 읽는 열의 위치")
    print("-" * 70)
    print(f"  {'번호':>4}  {'기대':<22}{'실제':<22}")
    failures = []
    for idx, expected in sorted(IK_COLUMN_CONTRACT.items()):
        actual = header[idx] if idx < len(header) else "(없음)"
        ok = actual == expected
        print(f"  {'OK  ' if ok else 'FAIL'} {idx:>2}  {expected:<22}{actual:<22}")
        if not ok:
            failures.append(f"열 {idx}: 기대 {expected} vs 실제 {actual}")
    return failures


def check_min_columns(header):
    print()
    print("2. 최소 열 수")
    print("-" * 70)
    ok = len(header) >= IK_MIN_COLUMNS
    print(f"  {'OK  ' if ok else 'FAIL'} 열 {len(header)}개 "
          f"(IK 는 {IK_MIN_COLUMNS}개 미만인 행을 버린다)")
    return [] if ok else [
        f"열이 {len(header)}개뿐 — IK 가 전 행을 버린다"]


def check_ik_source_indices():
    """IK 소스가 실제로 읽는 cols[N] 을 뽑아 계약과 대조한다."""
    print()
    print("3. IK 소스가 읽는 인덱스 (C++ 직접 파싱)")
    print("-" * 70)
    if not os.path.exists(IK_SOURCE):
        print(f"  [건너뜀] IK 소스를 찾을 수 없음: {IK_SOURCE}")
        return []
    with open(IK_SOURCE, encoding="utf-8", errors="replace") as f:
        src = f.read()
    m = re.search(r"bool\s+loadFingeringCsv\s*\(.*?\n\}", src, re.S)
    if not m:
        print("  [건너뜀] loadFingeringCsv() 를 찾지 못함 (형식 변경?)")
        return []
    used = sorted({int(n) for n in re.findall(r"cols\[\s*(\d+)\s*\]", m.group(0))})
    print(f"  IK 가 읽는 인덱스: {used}")
    print(f"  계약에 적힌 인덱스: {sorted(IK_COLUMN_CONTRACT)}")
    failures = []
    extra = set(used) - set(IK_COLUMN_CONTRACT)
    missing = set(IK_COLUMN_CONTRACT) - set(used)
    if extra:
        failures.append(
            f"IK 가 계약에 없는 열 {sorted(extra)} 를 읽는다 — 계약표를 갱신할 것")
    if missing:
        failures.append(
            f"계약에 있으나 IK 가 읽지 않는 열 {sorted(missing)} — 계약표를 줄일 것")
    print(f"  {'OK' if not failures else 'FAIL'}")
    return failures


def main():
    print("=" * 70)
    print(" UE5 DataTable CSV 열 계약")
    print("=" * 70)
    header = build_full_header()
    print(f"현재 헤더 ({len(header)}열):")
    for i, name in enumerate(header):
        print(f"  {i:>2} {name}")
    print()

    failures = []
    failures += check_contract(header)
    failures += check_min_columns(header)
    failures += check_ik_source_indices()

    print()
    print("=" * 70)
    print(f"FAIL {len(failures)}건")
    for f in failures:
        print(f"  - {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
