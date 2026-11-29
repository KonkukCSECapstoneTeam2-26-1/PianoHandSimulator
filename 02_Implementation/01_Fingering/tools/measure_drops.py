"""버려지는 음표의 성격 측정 — 선율인가 반주인가.

## 왜 필요한가

엔진은 음표를 세 단계에서 버린다.

| 단계 | 이름 | 사유 |
|---|---|---|
| 1 | `hand_split` | 화음이 두 손 연주 범위를 넘어 양손 어디에도 못 들어감 |
| 2 | `chord_trim` | 한 손 화음이 5음을 넘음 (손가락 5개 한계) |
| 3 | `instant_conflict` | 동시 타건끼리 충돌해 점유 단축으로 풀 수 없음 |

지금까지는 **개수만** 세고 있었다. 실곡 기준 734개가 버려지는데 그것이
선율인지 반주인지 알 수 없으면, 손실률이 줄었다는 수치만으로는 출력이
음악적으로 쓸 만해졌는지 말할 수 없다. 선율이 끊기면 손실률이 낮아도
결과물은 못 쓴다.

## 두 가지 지표를 따로 낸다

**(A) 저장된 성부 태그** — `note.role` (MELODY / BASS / INNER).
엔진이 버릴 음을 고를 때 쓰는 값이므로 "엔진이 의도대로 골랐는지"를 본다.
다만 이 태그는 파싱 시점에 원래 화음 기준으로 붙고, 이후 화음 병합·분리에서
**갱신되지 않는다.** 그래서 이 값만으로 음악적 판단을 하면 안 된다.

**(B) 그 순간의 최고음이었는지** — 태그와 무관하게 계산한다.
해당 음표의 타격 시점에 울리고 있던 **양손 전체** 음표 중 가장 높은 음이면
선율선으로 본다. 피아노 편곡에서 선율은 대개 최상성부이므로, 태그가 낡아도
이 지표는 흔들리지 않는다. (B) 가 선율 유실의 직접 지표다.

함께 (B) 의 보조로 "최고음과 몇 반음 아래였는지"도 낸다. 최고음이 아니어도
2~3반음 아래면 선율의 일부일 수 있다.

실행
  python tools/measure_drops.py              # 실곡
  python tools/measure_drops.py --all        # 실곡 + 기준 코퍼스
  python tools/measure_drops.py --examples   # 버려진 선율음 실례까지

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정할 것.
"""
import argparse
import contextlib
import glob
import io
import os
import sys
import tempfile
from collections import Counter, defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
sys.path.insert(0, os.path.join(FINGERING_DIR, "v5_polyphonic"))
sys.path.insert(0, FINGERING_DIR)

import piano_fingering_engine as engine  # noqa: E402

MIDI_DIR = os.path.join(FINGERING_DIR, "assets", "midi")
REFERENCE_DIR = os.path.join(MIDI_DIR, "reference")

STAGES = ("hand_split", "chord_trim", "instant_conflict")
STAGE_LABEL = {
    "hand_split": "양손 범위 초과",
    "chord_trim": "5음 초과",
    "instant_conflict": "동시 타건 충돌",
}
ROLES = ("MELODY", "BASS", "INNER")

# 합성 소품은 통계에 의미가 없다
SKIP = {"test.mid", "v2_test.mid", "complex_test.mid"}


def sounding_top_pitch(all_notes, t):
    """시각 t 에 울리고 있던 음표 중 최고 음높이. 양손 전체를 본다.

    '울리고 있다' 의 기준은 소리(duration_ms)다. 손가락 점유(key_hold_ms)가
    아니라 소리로 보는 이유는, 선율선의 연속성은 들리는 음으로 판단해야
    하기 때문이다.
    """
    top = None
    for n in all_notes:
        if n.start_ms <= t < n.start_ms + max(n.duration_ms, 1e-9):
            if top is None or n.pitch > top:
                top = n.pitch
    return top


def measure(path):
    """한 곡을 돌려 버려진 음표의 성격을 집계한다."""
    report = {}
    buf = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        with contextlib.redirect_stdout(buf):
            engine.analyze_polyphonic(path, output_dir=tmp, drop_report=report)

    dropped = []
    for stage in STAGES:
        dropped.extend(report.get(stage, []))
    kept = report.get("kept", [])
    # 최고음 판정의 모집단은 '버려지기 전 전체' 다. 버려진 음끼리도 서로
    # 울리고 있었으므로 함께 넣어야 그 순간의 실제 최고음이 나온다.
    universe = kept + dropped

    stats = {
        "total": len(universe),
        "dropped": len(dropped),
        "by_stage": Counter(),
        "by_stage_role": defaultdict(Counter),
        "top_voice": Counter(),          # stage -> 최고음이었던 개수
        "gap_hist": Counter(),           # 최고음과의 간격(반음) 구간
        "examples": [],
    }

    for n in dropped:
        stage = n.drop_stage or "unknown"
        stats["by_stage"][stage] += 1
        stats["by_stage_role"][stage][n.role] += 1

        top = sounding_top_pitch(universe, n.start_ms)
        if top is None:
            continue
        gap = top - n.pitch
        if gap <= 0:
            stats["top_voice"][stage] += 1
            bucket = "최고음"
            if len(stats["examples"]) < 6:
                stats["examples"].append(
                    f"t={n.start_ms:8.0f}ms pitch={n.pitch:3d} "
                    f"({n.role:6s}) {STAGE_LABEL.get(stage, stage)}")
        elif gap <= 3:
            bucket = "1~3반음 아래"
        elif gap <= 12:
            bucket = "4~12반음 아래"
        else:
            bucket = "13반음 이상 아래"
        stats["gap_hist"][bucket] += 1

    return stats


def collect(paths):
    rows = []
    for p in sorted(paths):
        if os.path.basename(p) in SKIP:
            continue
        rows.append((os.path.basename(p)[:-4], measure(p)))
    return rows


def print_stage_table(rows):
    print()
    print("=" * 88)
    print(" 1. 단계별 유실 개수")
    print("=" * 88)
    head = f"{'곡':<28}{'전체':>7}{'유실':>7}"
    for s in STAGES:
        head += f"{STAGE_LABEL[s]:>16}"
    print(head)
    print("-" * 88)
    tot = Counter()
    gtotal = gdropped = 0
    for name, st in rows:
        line = f"{name[:27]:<28}{st['total']:>7}{st['dropped']:>7}"
        for s in STAGES:
            line += f"{st['by_stage'].get(s, 0):>16}"
        print(line)
        gtotal += st["total"]
        gdropped += st["dropped"]
        for s in STAGES:
            tot[s] += st["by_stage"].get(s, 0)
    print("-" * 88)
    line = f"{'합계':<28}{gtotal:>7}{gdropped:>7}"
    for s in STAGES:
        line += f"{tot[s]:>16}"
    print(line)
    if gtotal:
        print(f"{'유실률':<28}{'':>7}{gdropped / gtotal * 100:>6.1f}%")
    return tot, gtotal, gdropped


def print_role_table(rows, stage_totals):
    print()
    print("=" * 88)
    print(" 2. (A) 저장된 성부 태그 분포 — 엔진이 무엇을 버리기로 골랐는가")
    print("=" * 88)
    print(" ※ 태그는 파싱 시점 기준이고 화음 병합 뒤 갱신되지 않음. 참고용.")
    print(f"{'단계':<20}{'MELODY':>10}{'BASS':>10}{'INNER':>10}{'합계':>10}")
    print("-" * 88)
    for s in STAGES:
        agg = Counter()
        for _, st in rows:
            agg.update(st["by_stage_role"].get(s, {}))
        total = sum(agg.values())
        print(f"{STAGE_LABEL[s]:<20}{agg.get('MELODY', 0):>10}"
              f"{agg.get('BASS', 0):>10}{agg.get('INNER', 0):>10}{total:>10}")


def print_top_voice_table(rows):
    print()
    print("=" * 88)
    print(" 3. (B) 선율 유실 직접 지표 — 버려진 음이 그 순간의 최고음이었는가")
    print("=" * 88)
    print(f"{'곡':<28}{'유실':>7}{'최고음':>9}{'비율':>8}")
    print("-" * 88)
    g_drop = g_top = 0
    worst = []
    for name, st in rows:
        top = sum(st["top_voice"].values())
        ratio = (top / st["dropped"] * 100) if st["dropped"] else 0.0
        print(f"{name[:27]:<28}{st['dropped']:>7}{top:>9}{ratio:>7.1f}%")
        g_drop += st["dropped"]
        g_top += top
        if top:
            worst.append((top, name))
    print("-" * 88)
    ratio = (g_top / g_drop * 100) if g_drop else 0.0
    print(f"{'합계':<28}{g_drop:>7}{g_top:>9}{ratio:>7.1f}%")

    print()
    print(f"{'최고음과의 간격':<24}{'개수':>9}{'비율':>8}")
    print("-" * 88)
    gap = Counter()
    for _, st in rows:
        gap.update(st["gap_hist"])
    total = sum(gap.values())
    for bucket in ("최고음", "1~3반음 아래", "4~12반음 아래", "13반음 이상 아래"):
        c = gap.get(bucket, 0)
        pct = (c / total * 100) if total else 0.0
        print(f"{bucket:<24}{c:>9}{pct:>7.1f}%")
    return g_top, worst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="기준 코퍼스까지 포함")
    ap.add_argument("--examples", action="store_true", help="버려진 최고음 실례 출력")
    args = ap.parse_args()

    targets = sorted(glob.glob(os.path.join(MIDI_DIR, "*.mid")))
    print(f"실곡 {len([t for t in targets if os.path.basename(t) not in SKIP])}곡 측정 중...")
    rows = collect(targets)

    ref_rows = []
    if args.all and os.path.isdir(REFERENCE_DIR):
        ref_targets = sorted(glob.glob(os.path.join(REFERENCE_DIR, "*.mid")))
        print(f"기준 코퍼스 {len(ref_targets)}곡 측정 중...")
        ref_rows = collect(ref_targets)

    print_stage_table(rows)
    print_role_table(rows, None)
    g_top, worst = print_top_voice_table(rows)

    if ref_rows:
        print()
        print("=" * 88)
        print(" 4. 기준 코퍼스 — 유실이 있으면 엔진 결함 신호")
        print("=" * 88)
        bad = [(n, s) for n, s in ref_rows if s["dropped"]]
        if not bad:
            print(f"  기준 코퍼스 {len(ref_rows)}곡 유실 0개 — 정상")
        else:
            for n, s in bad:
                print(f"  {n}: {s['dropped']}개 "
                      f"(최고음 {sum(s['top_voice'].values())}개)")

    if args.examples and worst:
        print()
        print("=" * 88)
        print(" 5. 버려진 최고음 실례")
        print("=" * 88)
        for name, st in rows:
            if st["examples"]:
                print(f"  [{name}]")
                for ex in st["examples"]:
                    print(f"    {ex}")

    print()
    if g_top == 0:
        print("판정: 버려진 음표 중 그 순간의 최고음은 없음 — 선율선은 보존됨.")
    else:
        print(f"판정: 그 순간의 최고음이 {g_top}개 버려짐 — 선율 유실 가능. 위 실례 확인 필요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
