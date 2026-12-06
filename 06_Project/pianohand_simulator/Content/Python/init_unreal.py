"""Runs at editor start (Unreal runs Content/Python/init_unreal.py): adds the PianoHand song menu.

The code is in Scripts/song_pipeline/ue_song_tools.py (kept next to the other project scripts).
"""
import os
import sys

import unreal

_dir = os.path.join(os.path.abspath(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())), 'Scripts', 'song_pipeline')
if _dir not in sys.path:
    sys.path.append(_dir)
try:
    import ue_song_tools
    ue_song_tools.register_menu()
except Exception as e:                      # never block the editor start
    unreal.log_warning('[Song] PianoHand menu not added: %s' % e)
