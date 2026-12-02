"""One-liner runner: IK export of deb_clai (248 s) -> AnimSequence A_IK_DebClai.

In the editor Output Log (Cmd: Python):
    exec(open(r'<project>/Scripts/run_ik_import_deb_clai.py').read())

CSV 위치: git 으로 받는 Data/IKExport/ 를 먼저 쓰고, 없으면 예전 위치 Saved/IKExport/(git 무시)를 쓴다.
IK 쪽이 새로 내보낸 CSV 를 Data/IKExport/ 에 커밋하면 pull 후 이 한 줄만 실행하면 된다.
"""
import os

import unreal

PROJECT_DIR = unreal.Paths.project_dir()
_IK_DIR = os.path.join(PROJECT_DIR, 'Data', 'IKExport')
if not os.path.exists(os.path.join(_IK_DIR, 'deb_clai_joints.csv')):
    _IK_DIR = os.path.join(PROJECT_DIR, 'Saved', 'IKExport')
IK_JOINTS_CSV = os.path.join(_IK_DIR, 'deb_clai_joints.csv')
IK_WRIST_CSV = os.path.join(_IK_DIR, 'deb_clai_wrist.csv')
unreal.log('IK import: ' + IK_JOINTS_CSV)
IK_ANIM_NAME = 'A_IK_DebClai'
exec(open(os.path.join(PROJECT_DIR, 'Scripts', 'import_ik_csv_to_anim.py')).read())
