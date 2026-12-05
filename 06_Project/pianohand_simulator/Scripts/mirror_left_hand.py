"""Mirror the hand-made left-hand pair (PH_MH_Hand_L + HandFleshAsset_L) into a left hand, in place.

    exec(open(unreal.Paths.project_dir() + 'Scripts/mirror_left_hand.py').read())

Only transforms change (no Flesh / solver wiring): both actors are reflected across the plane through the VISIBLE left
hand's centre with normal = the keyboard's lateral axis (PH_Piano +Y). So the hand stays where it is on screen and only
turns into its mirror image. Both actors get the same reflection, so the Flesh stays on its hand.
Reflection F = I - 2nn^T: location reflected about the plane, rotation F R F, local Y scale negated.
Run it again to flip back. Ctrl+Z undoes it. Refuses to run in L_PianoHandFinal. Save the level yourself (Ctrl+S).
"""
import unreal

EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
ML = unreal.MathLibrary


def log(msg):
    unreal.log('[MirrorLeft] ' + msg)


def reflect(v, n):
    return v - n * (2.0 * ML.dot_vector_vector(v, n))


world = UES.get_editor_world()
if 'L_PianoHandFinal' in world.get_path_name():
    raise RuntimeError('refusing to change L_PianoHandFinal - open the test level')

actors = {a.get_actor_label(): a for a in EAS.get_all_level_actors()}
for need in ('PH_MH_Hand_L', 'HandFleshAsset_L', 'PH_Piano'):
    if need not in actors:
        raise RuntimeError(need + ' not found in ' + world.get_path_name())
hand, flesh, piano = actors['PH_MH_Hand_L'], actors['HandFleshAsset_L'], actors['PH_Piano']

d = hand.get_actor_location() - flesh.get_actor_location()
if d.length() > 0.1:
    log('WARNING: hand and Flesh are %.1f cm apart before mirroring - copy the hand Transform to the Flesh actor first' % d.length())

n = ML.normal(piano.get_actor_right_vector())
center, _ = hand.get_actor_bounds(False)          # centre of the visible hand mesh (not the actor pivot)

with unreal.ScopedEditorTransaction('Mirror left hand'):
    for a in (hand, flesh):
        a.modify()
        loc = a.get_actor_location()
        new_loc = center + reflect(loc - center, n)
        x = reflect(a.get_actor_forward_vector(), n)
        z = reflect(a.get_actor_up_vector(), n)
        s = a.get_actor_scale3d()
        a.set_actor_location_and_rotation(new_loc, ML.make_rot_from_xz(x, z), False, False)
        a.set_actor_scale3d(unreal.Vector(s.x, -s.y, s.z))
        log('%s: location %s rotation %s scale %s' % (a.get_actor_label(), a.get_actor_location(),
                                                      a.get_actor_rotation(), a.get_actor_scale3d()))

c2, _ = hand.get_actor_bounds(False)
log('visible hand centre before %s after %s (should be about the same). Save with Ctrl+S, then Play.' % (center, c2))
