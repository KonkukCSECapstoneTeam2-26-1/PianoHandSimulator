"""Switch the IK animation the hand plays in L_PianoHandFinal, to compare IK export variants.

    PH_ANIM = 'A_IK_DebClai_AbdDiff1'      # or 'A_IK_DebClai' (default export)
    exec(open(r'<project>/Scripts/set_hand_anim.py').read())

Sets the clip on BOTH skinned meshes that play it: PH_MH_Hand (the visible hand) and the Flesh actor's SKM_MH_Hand_R
(drives the Flesh simulation) - they must play the same clip. The level is NOT saved unless PH_SAVE = True, so the
default clip stays A_IK_DebClai for everyone else; press Play after running it.
Wrist motion and the keyboard key presses read their own CSVs, which are the same for both variants.
"""
import unreal

ANIM_DIR = '/Game/Characters/MetaHumanHand/'
NAME = globals().get('PH_ANIM', 'A_IK_DebClai')
SAVE = globals().get('PH_SAVE', False)

anim = unreal.load_asset(ANIM_DIR + NAME)
if anim is None:
    raise RuntimeError('no animation ' + ANIM_DIR + NAME)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
changed = []
for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
    for c in a.get_components_by_class(unreal.SkeletalMeshComponent):
        ad = c.get_editor_property('animation_data')
        cur = ad.anim_to_play if ad else None
        if cur is not None and cur.get_name().startswith('A_IK_DebClai'):
            ad.set_editor_property('anim_to_play', anim)
            c.set_editor_property('animation_data', ad)
            changed.append('%s.%s (%s -> %s)' % (a.get_actor_label(), c.get_name(), cur.get_name(), NAME))
print('[anim] ' + ('\n[anim] '.join(changed) if changed else 'nothing played an A_IK_DebClai clip'))
if SAVE:
    print('[anim] SAVE_MAP %s' % unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), UES.get_editor_world().get_path_name().split('.')[0]))
