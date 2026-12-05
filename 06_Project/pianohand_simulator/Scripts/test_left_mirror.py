"""SUPERSEDED (2026-12-06) - kept as a record. Use L_LeftHandTest + Scripts/mirror_left_hand.py instead.
This script puts the copied Flesh on the SAME solver as the right hand. In UE 5.6 that does not work: the XPBD branch of
FDeformableSolver::InitializeWeakConstraint does not offset the second object's position-target indices by its particle
range, so the second Flesh is not held by its bones and falls under gravity. Each Flesh needs its own
DeformableSolverActor. See Docs/Kyungmin/Left_Hand_IK_Export_Request.md.

Left-hand test A: mirror the right hand (skinned hand + Flesh actor) with a negative scale, in a COPY of the final level.

    exec(open(unreal.Paths.project_dir() + 'Scripts/test_left_mirror.py').read())

L_PianoHandFinal is never modified: it is saved as /Game/PianoHand/Maps/L_LeftMirrorTest and the copy is edited.
In the copy:
  - PH_MH_Hand and the Flesh actor (the one with PianoHandFleshInputComponent) are duplicated as *_L
  - the copies are mirrored across a plane perpendicular to the keyboard's lateral axis (PH_Piano +Y), placed
    MIRROR_GAP_CM toward the low keys, so the right-hand animation plays as a left hand
  - the Flesh copy's input component points at the hand copy, tip-error log on (to compare both hands)
  - the Flesh copy is registered with the solver (a duplicate is not, so it would never simulate)
  - the hand copy's wrist motion is off and its toggle key cleared; the right hand's wrist motion moves only the right
    Flesh actor (by default it moves every Flesh actor, the left one too)
PH_MIRROR = False before exec: control test with an unmirrored copy (does a second Flesh run at all?).
Play, then check the Output Log for both actors: '[FleshInput] ... deviation from rest', '[FleshTip]', and look at
the left hand. Exploding / inside-out Flesh = mirrored (inverted) tetrahedra are not supported -> plan C.
"""
import unreal

SRC_MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
DST_MAP = '/Game/PianoHand/Maps/L_LeftMirrorTest'
MIRROR_GAP_CM = globals().get('PH_MIRROR_GAP_CM', 12.0)   # mirror plane this far from the right hand -> hands 2x apart
MIRROR = globals().get('PH_MIRROR', True)                 # False = control test: unmirrored copy (does a 2nd Flesh run at all?)

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
ML = unreal.MathLibrary


def log(msg):
    unreal.log('[LeftMirror] ' + msg)
    print('[LeftMirror] ' + msg)


def reflect(v, n):
    return v - n * (2.0 * ML.dot_vector_vector(v, n))


def mirror_actor(actor, n, plane_point):
    """World reflection F = I - 2nn^T applied to the actor: location reflected about the plane, rotation F R F,
    local Y scale negated (F R S = (F R F)(F S) with F S = S with -Y when expressed in the reflected basis)."""
    loc = actor.get_actor_location()
    new_loc = plane_point + reflect(loc - plane_point, n)
    x = reflect(actor.get_actor_forward_vector(), n)
    z = reflect(actor.get_actor_up_vector(), n)
    rot = ML.make_rot_from_xz(x, z)            # proper rotation; the reflected Y axis is taken by the -Y scale
    s = actor.get_actor_scale3d()
    actor.set_actor_location_and_rotation(new_loc, rot, False, False)
    if MIRROR:
        actor.set_actor_scale3d(unreal.Vector(s.x, -s.y, s.z))
    else:                                       # control: plain copy, moved by the same offset, no reflection
        actor.set_actor_location_and_rotation(loc - n * (2.0 * MIRROR_GAP_CM), actor.get_actor_rotation(), False, False)


LES.load_level(SRC_MAP)
world = UES.get_editor_world()
if not unreal.EditorLoadingAndSavingUtils.save_map(world, DST_MAP):
    raise RuntimeError('could not save ' + DST_MAP)
LES.load_level(DST_MAP)
world = UES.get_editor_world()
if 'L_LeftMirrorTest' not in world.get_path_name():
    raise RuntimeError('the editor is not in the copy - refusing to touch ' + world.get_path_name())
log('working in ' + world.get_path_name())

actors = EAS.get_all_level_actors()
hand = next((a for a in actors if a.get_actor_label() == 'PH_MH_Hand'), None)
piano = next((a for a in actors if a.get_actor_label() == 'PH_Piano'), None)
flesh = next((a for a in actors if a.get_component_by_class(unreal.PianoHandFleshInputComponent) is not None), None)
for name, a in (('PH_MH_Hand', hand), ('PH_Piano', piano), ('Flesh actor', flesh)):
    if a is None:
        raise RuntimeError(name + ' not found in ' + SRC_MAP)
log('hand %s, flesh %s, piano %s' % (hand.get_actor_label(), flesh.get_actor_label(), piano.get_actor_label()))

lateral = ML.normal(piano.get_actor_right_vector())                 # piano +Y = IK lateral (+ = higher keys)
plane_point = hand.get_actor_location() - lateral * MIRROR_GAP_CM   # the left hand goes toward the low keys

hand_l = EAS.duplicate_actor(hand, world, unreal.Vector(0, 0, 0))
flesh_l = EAS.duplicate_actor(flesh, world, unreal.Vector(0, 0, 0))
hand_l.set_actor_label('PH_MH_Hand_L')
flesh_l.set_actor_label(flesh.get_actor_label() + '_L')
mirror_actor(hand_l, lateral, plane_point)
mirror_actor(flesh_l, lateral, plane_point)
log('mirrored: %s at %s scale %s' % (hand_l.get_actor_label(), hand_l.get_actor_location(), hand_l.get_actor_scale3d()))
log('mirrored: %s at %s scale %s' % (flesh_l.get_actor_label(), flesh_l.get_actor_location(), flesh_l.get_actor_scale3d()))

# A duplicated Flesh component keeps the solver pointer but is NOT in the solver's ConnectedObjects list (that list is
# only filled by the editor when the solver is picked by hand), so the solver never simulates it. Register it.
tet_l = flesh_l.get_component_by_class(unreal.DeformableTetrahedralComponent)
tet_r = flesh.get_component_by_class(unreal.DeformableTetrahedralComponent)
solver = tet_r.get_editor_property('primary_solver_component') if tet_r else None
if tet_l is None or solver is None:
    raise RuntimeError('Flesh component or its solver not found (tet %s, solver %s)' % (tet_l, solver))
# Register the way the editor does when the solver is picked in the Details panel (AFleshActor::PostEditChangeProperty:
# sets the component's solver + adds it to ConnectedObjects). set_editor_property sends the edit notifications.
# Not enable_simulation(): that also creates a solver proxy in the EDITOR world, and the copy then started its Play
# simulation away from its hand (57 cm, run of 2026-12-06).
solver_actor = solver.get_owner()
flesh_l.set_editor_property('primary_solver', None)
flesh_l.set_editor_property('primary_solver', solver_actor)
n = len(solver.get_editor_property('connected_objects').get_editor_property('deformable_components'))
log('registered %s with solver %s (%d connected)' % (flesh_l.get_actor_label(), solver.get_owner().get_actor_label(), n))

fi = flesh_l.get_component_by_class(unreal.PianoHandFleshInputComponent)
fi.set_editor_property('skinned_actor', hand_l)
fi.set_editor_property('log_tip_error', True)
fi.set_editor_property('log_diagnostics', True)
fi_r = flesh.get_component_by_class(unreal.PianoHandFleshInputComponent)
fi_r.set_editor_property('log_tip_error', True)                     # same log on the right hand, for comparison
fi_r.set_editor_property('log_diagnostics', True)
if fi_r.get_editor_property('skinned_actor') is None:
    fi_r.set_editor_property('skinned_actor', hand)                 # the copy must not grab the left hand by accident

# The right hand's wrist motion moves EVERY actor with a Flesh input (bMoveFleshActors), which would drag the left Flesh
# away from the left hand. Move only the right Flesh actor with it.
wm_r = hand.get_component_by_class(unreal.PianoHandWristMotionComponent)
if wm_r is not None:
    wm_r.set_editor_property('move_flesh_actors', False)
    with_r = list(wm_r.get_editor_property('move_with'))
    if flesh not in with_r:
        with_r.append(flesh)
    wm_r.set_editor_property('move_with', with_r)
    log('right wrist motion: moves %s only (not the left Flesh)' % flesh.get_actor_label())

wm = hand_l.get_component_by_class(unreal.PianoHandWristMotionComponent)
if wm is not None:
    wm.set_editor_property('enabled', False)
    wm.set_editor_property('move_flesh_actors', False)
    wm.set_editor_property('toggle_key', unreal.Key())
    log('wrist motion on the copy: off')

if not unreal.EditorLoadingAndSavingUtils.save_map(world, DST_MAP):
    raise RuntimeError('could not save ' + DST_MAP)
log('saved %s. Play and compare the two hands ([FleshInput] deviation, [FleshTip]).' % DST_MAP)
