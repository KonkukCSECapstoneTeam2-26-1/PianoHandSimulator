"""Wire the left hand (mirrored PH_MH_Hand_L + HandFleshAsset_L) to the left-hand IK in the CURRENT level.

    exec(open(unreal.Paths.project_dir() + 'Scripts/setup_left_hand_ik.py').read())

Needs A_IK_DebClai_L (Scripts/run_ik_import_deb_clai_L.py) and the mirrored left hand (Scripts/mirror_left_hand.py).
  - left hand + left Flesh skinned mesh play A_IK_DebClai_L (both must play the same clip)
  - left wrist motion: deb_clai_L_wrist.csv, placed in the right hand's IK frame (IkFrameSource = PH_MH_Hand), moves
    only the left Flesh actor; same toggle key and on/off state as the right hand
  - right wrist motion: moves only the right Flesh actor (by default it moves every Flesh actor, the left one too)
  - keyboard: left-hand notes on, left fingertips in Contact mode
Undo with Ctrl+Z. Refuses to run in L_PianoHandFinal. Saves the level.
"""
import unreal

ANIM_L = '/Game/Characters/MetaHumanHand/A_IK_DebClai_L'
WRIST_L = 'Data/IKExport/deb_clai_L_wrist.csv'

EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)


def log(msg):
    unreal.log('[LeftHandIK] ' + msg)


world = UES.get_editor_world()
if 'L_PianoHandFinal' in world.get_path_name():
    raise RuntimeError('refusing to change L_PianoHandFinal - open the test level (L_LeftHandTest)')
anim = unreal.load_asset(ANIM_L)
if anim is None:
    raise RuntimeError(ANIM_L + ' not found - run Scripts/run_ik_import_deb_clai_L.py first')

actors = EAS.get_all_level_actors()
by_label = {a.get_actor_label(): a for a in actors}
for need in ('PH_MH_Hand', 'PH_MH_Hand_L', 'HandFleshAsset_L', 'PH_Piano'):
    if need not in by_label:
        raise RuntimeError(need + ' not found in ' + world.get_path_name())
hand, hand_l, flesh_l, piano = by_label['PH_MH_Hand'], by_label['PH_MH_Hand_L'], by_label['HandFleshAsset_L'], by_label['PH_Piano']
flesh_r = next((a for a in actors if a is not flesh_l and a.get_component_by_class(unreal.PianoHandFleshInputComponent)), None)
if flesh_r is None:
    raise RuntimeError('right-hand Flesh actor (with PianoHandFleshInputComponent) not found')
wm_r = hand.get_component_by_class(unreal.PianoHandWristMotionComponent)
wm_l = hand_l.get_component_by_class(unreal.PianoHandWristMotionComponent)
if wm_r is None or wm_l is None:
    raise RuntimeError('wrist motion component missing (right %s, left %s)' % (wm_r, wm_l))

with unreal.ScopedEditorTransaction('Left hand IK setup'):
    for a in (hand_l, flesh_l, hand, flesh_r, piano):
        a.modify()

    # 1. left clip on every skinned mesh of the left hand and the left Flesh actor
    for a in (hand_l, flesh_l):
        for c in a.get_components_by_class(unreal.SkeletalMeshComponent):
            c.modify()
            ad = c.get_editor_property('animation_data')
            cur = ad.anim_to_play if ad else None
            pd = unreal.SingleAnimationPlayData()
            pd.set_editor_property('anim_to_play', anim)
            pd.set_editor_property('saved_looping', True)
            pd.set_editor_property('saved_playing', True)
            c.set_editor_property('animation_data', pd)
            log('%s.%s: %s -> %s' % (a.get_actor_label(), c.get_name(), cur.get_name() if cur else None, anim.get_name()))

    # 2. wrist motion: each hand moves only its own Flesh actor
    wm_r.modify()
    wm_l.modify()
    wm_r.set_editor_property('move_flesh_actors', False)
    wm_r.set_editor_property('move_with', [flesh_r])
    wm_l.set_editor_property('move_flesh_actors', False)
    wm_l.set_editor_property('move_with', [flesh_l])
    wm_l.set_editor_property('wrist_csv', WRIST_L)
    wm_l.set_editor_property('ik_frame_source', hand)
    wm_l.set_editor_property('toggle_key', wm_r.get_editor_property('toggle_key'))
    wm_l.set_editor_property('enabled', wm_r.get_editor_property('enabled'))
    for p in ('motion_scale', 'smoothing_seconds', 'origin_at_first_frame'):
        wm_l.set_editor_property(p, wm_r.get_editor_property(p))
    log('wrist: right moves %s, left moves %s, left csv %s, frame of %s, enabled %s (key %s)' % (
        flesh_r.get_actor_label(), flesh_l.get_actor_label(), WRIST_L, hand.get_actor_label(),
        wm_l.get_editor_property('enabled'), wm_l.get_editor_property('toggle_key').get_editor_property('key_name')))

    # 3. keyboard: left-hand notes and fingertips
    piano.set_editor_property('left_hand_actor', hand_l)
    piano.set_editor_property('press_left_hand', True)
    log('keyboard: left_hand_actor %s, press_left_hand on' % hand_l.get_actor_label())

ok = unreal.EditorLoadingAndSavingUtils.save_map(world, world.get_path_name().split('.')[0])
log('saved %s: %s. Play: M = wrist motion (both hands), P = Schedule / Contact.' % (world.get_path_name().split('.')[0], ok))
