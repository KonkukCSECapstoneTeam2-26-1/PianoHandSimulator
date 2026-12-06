"""Put the lighting of L_PianoHandFinal in its own sublevel and add the preset rig (APianoLightingRig).

    exec(open(unreal.Paths.project_dir() + 'Scripts/add_lighting_rig.py').read())

  - creates /Game/PianoHand/Maps/L_PianoHandFinal_Lighting (always loaded) under L_PianoHandFinal
  - moves DirectionalLight / SkyLight / SkyAtmosphere / ExponentialHeightFog (if present) into it
  - spawns PH_LightingRig there, wired to the sun and sky light (same sublevel; the hand and piano are found at Play)
  - saves both levels
Lighting work then only touches L_PianoHandFinal_Lighting, so it does not collide with edits to the main level.
Run once; a second run stops if a rig already exists. In Play: L cycles Day / Concert / Film / Warm Side.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
SUB = '/Game/PianoHand/Maps/L_PianoHandFinal_Lighting'
MOVE = ('DirectionalLight', 'SkyLight', 'SkyAtmosphere', 'ExponentialHeightFog')

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
EAS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)


def log(msg):
    unreal.log('[LightingRig] ' + msg)


world = UES.get_editor_world()
if not world.get_path_name().startswith(MAP + '.'):
    LES.load_level(MAP)
    world = UES.get_editor_world()
if not world.get_path_name().startswith(MAP + '.'):
    raise RuntimeError('could not open ' + MAP)

actors = EAS.get_all_level_actors()
if any(isinstance(a, unreal.PianoLightingRig) for a in actors):
    raise RuntimeError('a PianoLightingRig is already in the level - nothing to do')

by_label = {a.get_actor_label(): a for a in actors}
to_move = [by_label[n] for n in MOVE if n in by_label]
log('moving: ' + ', '.join(a.get_actor_label() for a in to_move))

streaming = unreal.EditorLevelUtils.create_new_streaming_level(unreal.LevelStreamingAlwaysLoaded, SUB, False)
if streaming is None:
    raise RuntimeError('could not create ' + SUB)
moved = unreal.EditorLevelUtils.move_actors_to_level(to_move, streaming, True, True)
log('created %s, moved %d actors' % (SUB, moved))

unreal.EditorLevelUtils.make_level_current(streaming)
actors = EAS.get_all_level_actors()
sun = next((a for a in actors if isinstance(a, unreal.DirectionalLight)), None)
sky = next((a for a in actors if isinstance(a, unreal.SkyLight)), None)
rig = EAS.spawn_actor_from_class(unreal.PianoLightingRig, unreal.Vector(0, 0, 0))
rig.set_actor_label('PH_LightingRig')
if sun is not None:
    rig.set_editor_property('sun', sun)
if sky is not None:
    rig.set_editor_property('sky', sky)
log('rig %s in %s, sun %s, sky %s' % (rig.get_actor_label(), rig.get_level().get_outermost().get_name(),
                                       sun.get_actor_label() if sun else None, sky.get_actor_label() if sky else None))
for a in (sun, sky):
    if a is not None:
        comp = a.get_component_by_class(unreal.LightComponentBase)
        if comp is not None and comp.get_editor_property('mobility') == unreal.ComponentMobility.STATIC:
            log('WARNING: %s is Static - its intensity cannot change in Play. Set Mobility to Movable.' % a.get_actor_label())

unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, False)
log('saved. Play: L cycles the presets (Day / Concert / Film).')
