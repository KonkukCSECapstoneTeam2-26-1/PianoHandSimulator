"""Add the IK wrist-motion toggle (UPianoHandWristMotionComponent) to PH_MH_Hand in L_PianoHandFinal and save the level.

    exec(open(r'<project>/Scripts/add_wrist_motion.py').read())

On by default: Play moves the hand (and the Flesh actor with it)
along the IK wrist path (Data/IKExport/deb_clai_wrist.csv). Press M in Play to turn it off / on.
Running it again only updates the settings below; the component is not added twice.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
HAND = 'PH_MH_Hand'
CAMERA = 'PH_PlayCamera'
SETTINGS = dict(
    enabled=True,
    wrist_csv='Data/IKExport/deb_clai_wrist.csv',     # git-tracked IK export (Data/IKExport/README.md)
    motion_scale=1.0,
    smoothing_seconds=0.0,
    camera_follow=globals().get('PH_WRIST_CAMERA_FOLLOW', 0.0),
)

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)

if 'L_PianoHandFinal' not in UES.get_editor_world().get_path_name():
    LES.load_level(MAP)
actors = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
hand = actors.get(HAND)
if hand is None:
    raise RuntimeError(HAND + ' not in ' + MAP)

comp = hand.get_component_by_class(unreal.PianoHandWristMotionComponent)
if comp is None:
    sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    handles = sds.k2_gather_subobject_data_for_instance(hand)
    params = unreal.AddNewSubobjectParams(parent_handle=handles[0],
                                          new_class=unreal.PianoHandWristMotionComponent,
                                          blueprint_context=None)
    new_handle, fail = sds.add_new_subobject(params)
    if not fail.is_empty():
        raise RuntimeError('could not add the component: ' + str(fail))
    comp = hand.get_component_by_class(unreal.PianoHandWristMotionComponent)
    print('[wrist motion] component added to ' + HAND)

for k, v in SETTINGS.items():
    comp.set_editor_property(k, v)
if CAMERA in actors:
    comp.set_editor_property('follow_camera', actors[CAMERA])

ok = unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP)
print('[wrist motion] settings %s, camera %s, SAVE_MAP %s' % (SETTINGS, CAMERA in actors, ok))
