"""Place the 88-key keyboard (APianoKeyboardActor) under the hand in L_PianoHandFinal and save the level.

    exec(open(r'<project>/Scripts/add_piano_keyboard.py').read())

The keyboard follows the IK program's key layout and sits in the IK frame mapped onto PH_MH_Hand (same mapping as the
M-key wrist motion). In Play the right-hand keys go down while their notes are held (fingering DataTable CSV).
Running it again reuses the existing PH_Piano actor.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
HAND = 'PH_MH_Hand'
LABEL = 'PH_Piano'

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)

if 'L_PianoHandFinal' not in UES.get_editor_world().get_path_name():
    LES.load_level(MAP)
actors = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
hand = actors.get(HAND)
if hand is None or hand.get_component_by_class(unreal.PianoHandWristMotionComponent) is None:
    raise RuntimeError(HAND + ' with a PianoHandWristMotionComponent is needed (run add_wrist_motion.py first)')

piano = actors.get(LABEL)
if piano is None:
    piano = EAS.spawn_actor_from_class(unreal.PianoKeyboardActor, unreal.Vector(0, 0, 0))
    piano.set_actor_label(LABEL)
    print('[piano] spawned ' + LABEL)
piano.set_editor_property('hand_actor', hand)
piano.set_editor_property('place_under_hand', True)
piano.rebuild()

loc, rot = piano.get_actor_location(), piano.get_actor_rotation()
ok = unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP)
print('[piano] at %s rot %s, SAVE_MAP %s' % (loc, rot, ok))
