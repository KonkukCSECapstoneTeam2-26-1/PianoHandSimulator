"""Place the side-view camera switch (APianoViewSwitcher, 'PH_ViewSwitcher') in L_PianoHandFinal and save the level.

    exec(open(r'<project>/Scripts/add_view_switcher.py').read())

In Play: 2 = side camera following the right hand (from the thumb side, low over the keys), 1 = back to PH_PlayCamera.
Running it again reuses the existing actor and re-applies the references.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
LABEL = 'PH_ViewSwitcher'

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)

if 'L_PianoHandFinal' not in UES.get_editor_world().get_path_name():
    LES.load_level(MAP)
A = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
for need in ('PH_MH_Hand', 'PH_Piano', 'PH_PlayCamera'):
    if need not in A:
        raise RuntimeError(need + ' is not in ' + MAP)

sw = A.get(LABEL)
if sw is None:
    sw = EAS.spawn_actor_from_class(unreal.PianoViewSwitcher, A['PH_MH_Hand'].get_actor_location())
    sw.set_actor_label(LABEL)
    print('[view] spawned ' + LABEL)
sw.set_editor_property('hand_actor', A['PH_MH_Hand'])
sw.set_editor_property('piano_actor', A['PH_Piano'])
sw.set_editor_property('main_camera', A['PH_PlayCamera'])
ok = unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP)
print('[view] %s: side key %s, main key %s, SAVE_MAP %s' % (
    LABEL, sw.get_editor_property('side_view_key').export_text(), sw.get_editor_property('main_view_key').export_text(), ok))
