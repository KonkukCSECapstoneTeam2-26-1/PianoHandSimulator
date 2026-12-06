# 레거시 MIDI — 더 이상 활성 코퍼스가 아니다

2026-12-06 에 활성 코퍼스를 **실제 피아노 레퍼토리 4곡**으로 좁혔다.

| 활성 곡 | 작곡 | 음표 | 유실 |
|---|---|---|---|
| `deb_clai` | Debussy 달빛 | 1,491 | 0% |
| `prelude-bwv-846` | Bach 전주곡 1번 | 549 | 0% |
| `prelude-mi-mineur` | Chopin 전주곡 e단조 | 603 | 0.2% |
| `sonate-k331-theme` | Mozart K.331 주제 | 480 | 0% |

## 왜 옮겼나

**유실의 성격이 다르다.** 여기 있는 곡 대부분은 밴드/멀티트랙 편곡이라
드럼·베이스·보컬 트랙을 손에 배정할 수 없어 30~70% 를 버린다. 이것은 엔진
정확도가 아니라 **요구사항 2.3(피아노 트랙 자동 선별)이 미구현**이라서 나오는
수치인데, 지표에 섞여 들어와 엔진 변경의 효과를 가렸다. 활성 4곡은 원래
피아노 독주 악보라 1,632음 중 1음만 빠진다.

| 곡 | 원본 | 유지 | 유실 | 비고 |
|---|---|---|---|---|
| `Queen - Bohemian Rhapsody` | 5,925 | 3,439 | 42.0% | 밴드 편곡 |
| `nds-mkds-titlescreen` | 3,532 | 1,607 | 54.5% | 게임 멀티트랙 |
| `wii-wiisports-titlescreen` | 3,823 | 2,007 | 47.5% | 게임 멀티트랙 |
| `cac_kbo_bar` | 1,932 | 1,056 | 45.3% | 밴드 편곡 |
| `nds-acww-0600` | 732 | 406 | 44.5% | 게임 멀티트랙 |
| `cac_am3_gm` | 476 | 307 | 35.5% | 밴드 편곡 |
| `Driftveil_City_BW` | 1,377 | 939 | 31.8% | 게임 멀티트랙 |
| `anicro_am1` | 507 | 154 | 69.6% | 밴드 편곡 |
| `Super Mario 64 - Medley` | 5,435 | 5,402 | 0.6% | 피아노 편곡. 대형 부하 샘플 |
| `complex_test` · `test` · `v2_test` | 20 | 20 | 0% | 개발용 극소 샘플 |

`Super Mario 64 - Medley` 는 유실이 없으므로 **성능·확장성 회귀**를 재야 할 때
되살릴 가치가 있다 (5,402음 · 817초 — 활성 4곡 전부를 합친 것보다 크다).

## 되살리는 방법

`assets/midi/` 로 옮기고 `tools/run_batch.py` 를 돌리면 된다. 도구의 `QUICK`
목록이 활성 4곡을 가리키도록 바뀌었으니(`measure_finger_balance.py` ·
`measure_wrist_fit.py` · `measure_connection_decay.py` ·
`measure_finger_weights.py` · `v5_polyphonic/visualizer.py`) 그쪽도 함께 볼 것.

## 옮기지 않은 것

**기준 코퍼스 `assets/midi/reference/` (ref_01~12, 3,052음) 는 그대로 둔다.**
곡이 아니라 측정 도구다 — 교재 표준 운지 정답을 보유하고 있어서 스윕의 주
지표(`Mgen` · `최저손` · `최저층`)가 전부 여기서 나오고,
`tests/test_reference_corpus.py` · `tests/test_pig_match.py` 가 이것을 읽는다.
