"""PianoHandSimulator — 엔진 결과 → WAV 음원 렌더러

**MIDI 가 아니라 `results/<곡>_polyphonic_result.json` 에서 합성한다.**
이유: 엔진은 손 배정 불가·5음 초과·순간 충돌로 음표를 제외한다(배치 합계 1,016개).
원본 MIDI 를 재생하면 시뮬레이션이 누르지 않는 음이 들린다 — 영상 검증에서
"손은 안 움직이는데 소리가 난다" 가 된다. 결과 JSON 에서 뽑으면 들리는 음과
움직이는 손가락이 1:1 로 대응한다.

음 길이는 `duration_ms`(소리)를 쓴다. `key_hold_ms`(손가락 점유)가 아니다 —
두 값은 다른 개념이고, 페달로 늘어난 소리는 손가락이 떠난 뒤에도 울린다
(`01_Design/09_Interface_Parameter_Decisions.md`).

음색은 가산 합성이다. 사운드폰트(SF2)는 제3자 저작물이라 저장소에 둘 수 없고,
fluidsynth 도 이 환경에 없다. 외부 의존 없이 numpy 로 배음 6개 + 지수 감쇠를
쌓는다 — 실제 피아노 음색은 아니지만 **타이밍 검증용**으로는 충분하다.
연주 표현이 필요하면 fluidsynth + SF2 로 따로 렌더링할 것.

출력은 **WAV 16-bit PCM** 이다. MP3 가 아니다 — UE5 는 MP3 임포트를 지원하지
않는다(지원: .wav/.ogg/.flac/.aiff). 44.1kHz 모노.

사용법
  python tools/render_audio.py                       # 전체 실곡
  python tools/render_audio.py deb_clai sonate-k331-theme
  python tools/render_audio.py --all                 # 기준 코퍼스까지
  python tools/render_audio.py deb_clai --stereo     # 손별 좌우 분리

Windows 콘솔(cp949)에서는 `PYTHONIOENCODING=utf-8` 을 지정하고 실행할 것.
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import soundfile as sf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FINGERING_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
RESULTS_DIR = os.path.join(FINGERING_DIR, "results")
AUDIO_DIR = os.path.join(FINGERING_DIR, "assets", "audio")

SAMPLE_RATE = 44100

# 배음 세기. 1차(기본음) 대비 비율. 피아노의 저차 배음 감쇠를 거칠게 모사한다.
HARMONICS = (1.0, 0.46, 0.22, 0.11, 0.055, 0.028)

ATTACK_MS = 4.0        # 어택이 0 이면 클릭 잡음이 난다
RELEASE_MS = 60.0      # 음 끝에서 꼬리를 남긴다 (페달 감쇠와 별개의 댐퍼 소리)
PEAK_TARGET = 0.89     # 정규화 목표 (약 -1 dBFS). 클리핑 여유를 둔다

# 감쇠 시간 상수. 낮은 음이 길게 울린다 — 60번(C4)에서 2.2초, 한 옥타브마다 x1.6.
DECAY_TAU_C4 = 2.2
DECAY_OCTAVE_RATIO = 1.6
DECAY_TAU_MIN, DECAY_TAU_MAX = 0.35, 12.0


def _tau(pitch):
    t = DECAY_TAU_C4 * (DECAY_OCTAVE_RATIO ** ((60 - pitch) / 12.0))
    return float(np.clip(t, DECAY_TAU_MIN, DECAY_TAU_MAX))


def render_note(pitch, duration_ms, pressure):
    """한 음의 파형. 길이는 duration_ms + RELEASE_MS."""
    freq = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
    total_ms = max(duration_ms, 1.0) + RELEASE_MS
    n = int(SAMPLE_RATE * total_ms / 1000.0)
    if n <= 1:
        return None
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    wave = np.zeros(n)
    for k, amp in enumerate(HARMONICS, start=1):
        if freq * k >= SAMPLE_RATE / 2:       # 나이퀴스트 넘는 배음은 앨리어싱만 만든다
            break
        wave += amp * np.sin(2.0 * np.pi * freq * k * t)
    wave /= sum(HARMONICS)

    env = np.exp(-t / _tau(pitch))

    a = max(1, int(SAMPLE_RATE * ATTACK_MS / 1000.0))
    if a < n:
        env[:a] *= np.linspace(0.0, 1.0, a)

    # duration_ms 지점부터 RELEASE_MS 동안 끈다 (댐퍼)
    off = int(SAMPLE_RATE * duration_ms / 1000.0)
    if 0 < off < n:
        env[off:] *= np.linspace(1.0, 0.0, n - off)

    # pressure 는 엔진이 내는 0~1 세기다. 결과 JSON 의 key_depth 와 같은 값이라
    # 소리 세기와 건반 깊이가 자동으로 일치한다.
    gain = 0.25 + 0.75 * float(np.clip(pressure, 0.0, 1.0))
    return wave * env * gain


def render_result(path, stereo=False):
    with open(path, encoding="utf-8") as f:
        notes = json.load(f)
    if not notes:
        return None, 0

    end_ms = max(n["start_ms"] + n.get("duration_ms", 0) for n in notes)
    total = int(SAMPLE_RATE * (end_ms + RELEASE_MS + 500) / 1000.0) + 1
    chans = 2 if stereo else 1
    buf = np.zeros((total, chans))

    for nt in notes:
        seg = render_note(nt["pitch"], nt.get("duration_ms", 0.0),
                          nt.get("pressure", 0.6))
        if seg is None:
            continue
        i = int(SAMPLE_RATE * nt["start_ms"] / 1000.0)
        j = min(i + len(seg), total)
        if j <= i:
            continue
        seg = seg[:j - i]
        if stereo:
            # 왼손을 왼쪽으로. 어느 손이 치는지 귀로 확인할 수 있게 한다.
            lr = 0.25 if nt.get("hand") == "Left" else 0.75
            buf[i:j, 0] += seg * (1.0 - lr)
            buf[i:j, 1] += seg * lr
        else:
            buf[i:j, 0] += seg

    peak = np.abs(buf).max()
    if peak > 0:
        buf *= PEAK_TARGET / peak
    return buf, len(notes)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="곡 이름 (생략하면 실곡 전체)")
    ap.add_argument("--all", action="store_true", help="기준 코퍼스(ref_*)까지 포함")
    ap.add_argument("--stereo", action="store_true", help="손별 좌우 분리")
    ap.add_argument("--out", default=AUDIO_DIR, help="출력 폴더")
    args = ap.parse_args()

    if args.names:
        targets = args.names
    else:
        targets = []
        for p in sorted(glob.glob(os.path.join(RESULTS_DIR,
                                               "*_polyphonic_result.json"))):
            nm = os.path.basename(p)[:-len("_polyphonic_result.json")]
            if not args.all and nm.startswith("ref_"):
                continue
            targets.append(nm)

    os.makedirs(args.out, exist_ok=True)
    print("출력: %s  (WAV 16-bit PCM · %d Hz · %s)"
          % (args.out, SAMPLE_RATE, "스테레오" if args.stereo else "모노"))
    print("-" * 68)
    ok = 0
    for nm in targets:
        src = os.path.join(RESULTS_DIR, nm + "_polyphonic_result.json")
        if not os.path.exists(src):
            print("  %-34s 결과 JSON 없음 — run_batch.py 를 먼저 돌릴 것" % nm)
            continue
        buf, cnt = render_result(src, stereo=args.stereo)
        if buf is None:
            print("  %-34s 음표 0개" % nm)
            continue
        dst = os.path.join(args.out, nm + ".wav")
        sf.write(dst, buf, SAMPLE_RATE, subtype="PCM_16")
        mb = os.path.getsize(dst) / 1048576.0
        print("  %-34s %5d음  %6.1fs  %6.1f MB" % (nm, cnt,
              len(buf) / SAMPLE_RATE, mb))
        ok += 1
    print("-" * 68)
    print("  %d개 렌더링" % ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
