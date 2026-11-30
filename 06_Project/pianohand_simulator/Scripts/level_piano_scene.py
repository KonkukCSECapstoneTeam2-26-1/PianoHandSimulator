"""Level the piano scene in L_PianoHandFinal: rotate the hand (PH_MH_Hand), the Flesh actor and the keyboard together about
the wrist so the keyboard top is horizontal, then put the camera behind and above the right hand (like the IK program's
camera) and the backdrop behind the keyboard.

    exec(open(r'<project>/Scripts/level_piano_scene.py').read())

Camera offset is in the keyboard frame (cm): depth (- = toward the player), lateral (+ = higher keys), height.
Override before running: PH_CAM_OFFSET = (-24, 6, 20)
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
GROUP = ('PH_MH_Hand', 'HandFleshAsset', 'GC_HandFlesh_Dense')
CAM_OFFSET = globals().get('PH_CAM_OFFSET', (-24.0, 6.0, 20.0))
BACKDROP_BEHIND = 90.0

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
ML = unreal.MathLibrary

if 'L_PianoHandFinal' not in UES.get_editor_world().get_path_name():
    LES.load_level(MAP)
A = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
piano, hand = A['PH_Piano'], A['PH_MH_Hand']
skm = hand.get_component_by_class(unreal.SkeletalMeshComponent)

# 1. rotation that takes the keyboard frame to a level one (keep its heading)
up = unreal.Vector(0, 0, 1)
qc = piano.get_actor_rotation().quaternion()
x = qc.get_axis_x()
x_flat = unreal.Vector(x.x, x.y, 0.0)
if x_flat.length() < 1e-3:
    raise RuntimeError('keyboard depth axis is vertical - cannot keep its heading')
qt = ML.make_rot_from_zx(up, x_flat.normal()).quaternion()
dq = qt.multiply(qc.inversed())
pivot = skm.get_socket_location('hand_r')
print('[level] tilt to remove %.1f deg about the wrist %s' % (qc.get_axis_z().dot(up) and ML.radians_to_degrees(
    ML.acos(max(-1.0, min(1.0, qc.get_axis_z().dot(up))))), pivot))

for label in GROUP:
    a = A.get(label)
    if a is None:
        continue
    loc = pivot + dq.rotate_vector(a.get_actor_location() - pivot)
    a.set_actor_location_and_rotation(loc, dq.multiply(a.get_actor_rotation().quaternion()).rotator(), False, True)
    print('[level] rotated ' + label)

# 2. the keyboard re-places itself from the hand
piano.rebuild()
pq = piano.get_actor_rotation().quaternion()
print('[level] keyboard up . world up = %.4f (1 = level)' % pq.get_axis_z().dot(up))

# 3. camera behind / above the right hand, looking at the knuckles, no roll
pt = piano.get_actor_transform()
target = skm.get_socket_location('middle_01_r')
t_local = pt.inverse_transform_location(target)
cam_local = unreal.Vector(t_local.x + CAM_OFFSET[0], t_local.y + CAM_OFFSET[1], t_local.z + CAM_OFFSET[2])
cam_pos = pt.transform_location(cam_local)
look = (target - cam_pos).normal()
cam = A.get('PH_PlayCamera')
if cam:
    cam.set_actor_location_and_rotation(cam_pos, ML.make_rot_from_x(look), False, True)
    print('[level] camera at %s, %.1f cm from the knuckles' % (cam_pos, (target - cam_pos).length()))

# 4. backdrop behind the keyboard, facing the camera
bd = A.get('PH_Backdrop')
if bd:
    bd_pos = target + look * BACKDROP_BEHIND
    bd.set_actor_location_and_rotation(bd_pos, ML.make_rot_from_z(look * -1.0), False, True)
    print('[level] backdrop at %s' % bd_pos)

ok = unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP)
print('[level] SAVE_MAP %s' % ok)
