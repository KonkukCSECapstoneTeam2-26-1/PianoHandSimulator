"""Point the DirectionalLight of L_PianoHandFinal almost straight down onto the keyboard and save the level.

    exec(open(r'<project>/Scripts/set_overhead_light.py').read())

PH_LIGHT_ELEVATION (deg, 90 = straight down, default 78): the light leans the rest of the way from the player's side
toward the keyboard (along PH_Piano's depth axis), so the back of the hand and the key tops face it.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
ELEVATION = globals().get('PH_LIGHT_ELEVATION', 78.0)

EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
A = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
light, piano = A['DirectionalLight'], A['PH_Piano']

depth = piano.get_actor_forward_vector()
heading = unreal.MathLibrary.make_rot_from_x(unreal.Vector(depth.x, depth.y, 0.0).normal()).yaw
before = light.get_actor_rotation()
light.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-ELEVATION, yaw=heading), False)
print('[light] %s -> %s, forward %s' % (before, light.get_actor_rotation(), light.get_actor_forward_vector()))
print('[light] SAVE_MAP %s' % unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP))
