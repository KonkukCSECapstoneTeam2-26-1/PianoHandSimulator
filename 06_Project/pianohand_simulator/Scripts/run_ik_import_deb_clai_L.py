"""One-liner runner: LEFT-hand IK export of deb_clai -> AnimSequence A_IK_DebClai_L (for the mirrored hand PH_MH_Hand_L).

In the editor Output Log (Cmd: Python):
    exec(open(unreal.Paths.project_dir() + 'Scripts/run_ik_import_deb_clai_L.py').read())

The left hand is the right-hand mesh mirrored (Scale Y -1, Scripts/mirror_left_hand.py), so the left CSV is played on the
RIGHT skeleton: the IK side writes the left hand with the same anatomical signs as the right (flex + = closed,
abd + = thumb side, wrist yaw + = pinky side, roll + = thumb side up; IK afea5e4), so only the bone names change
(_l -> _r). That copy goes to Saved/IKExport/ (not in git), then the normal importer runs on it.
"""
import os

import unreal

PROJECT_DIR = unreal.Paths.project_dir()
_SRC = os.path.join(PROJECT_DIR, 'Data', 'IKExport', 'deb_clai_L_joints.csv')
_TMP_DIR = os.path.join(PROJECT_DIR, 'Saved', 'IKExport')
_TMP = os.path.join(_TMP_DIR, 'deb_clai_L_as_r_joints.csv')
if not os.path.exists(_SRC):
    raise RuntimeError('left-hand CSV not found: ' + _SRC)
os.makedirs(_TMP_DIR, exist_ok=True)
with open(_SRC, 'r', encoding='utf-8') as fi, open(_TMP, 'w', encoding='utf-8', newline='') as fo:
    for i, line in enumerate(fi):
        if i > 0:
            parts = line.split(',', 3)                 # frame,time_ms,bone,...
            if len(parts) == 4 and parts[2].endswith('_l'):
                parts[2] = parts[2][:-2] + '_r'
            line = ','.join(parts)
        fo.write(line)

IK_JOINTS_CSV = _TMP
IK_WRIST_CSV = os.path.join(PROJECT_DIR, 'Data', 'IKExport', 'deb_clai_L_wrist.csv')
IK_ANIM_NAME = 'A_IK_DebClai_L'
unreal.log('IK import (left, _l -> _r): ' + _SRC)
exec(open(os.path.join(PROJECT_DIR, 'Scripts', 'import_ik_csv_to_anim.py')).read())
