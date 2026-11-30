"""Give L_PianoHandFinal a GameMode that spawns no player pawn.

    exec(open(r'<project>/Scripts/set_no_pawn_gamemode.py').read())

Without a GameMode override, Play spawns the engine DefaultPawn (a 35 cm grey sphere) at the editor viewport camera
when the level has no PlayerStart, and it can sit right in front of PH_PlayCamera. BP_PianoHandGameMode is a
GameModeBase with DefaultPawnClass = None; the player controller still exists, so the M key (wrist motion) still works.
"""
import unreal

MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
BP_DIR, BP_NAME = '/Game/PianoHand', 'BP_PianoHandGameMode'
BP_PATH = BP_DIR + '/' + BP_NAME

LES = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
UES = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
EAL = unreal.EditorAssetLibrary

if EAL.does_asset_exist(BP_PATH):
    bp = unreal.load_asset(BP_PATH)
else:
    f = unreal.BlueprintFactory()
    f.set_editor_property('parent_class', unreal.GameModeBase)
    bp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(BP_NAME, BP_DIR, unreal.Blueprint, f)
    print('[gamemode] created ' + BP_PATH)
cls = unreal.load_class(None, BP_PATH + '.' + BP_NAME + '_C')
cdo = unreal.get_default_object(cls)
cdo.set_editor_property('default_pawn_class', None)
unreal.BlueprintEditorLibrary.compile_blueprint(bp)
EAL.save_asset(BP_PATH)

if 'L_PianoHandFinal' not in UES.get_editor_world().get_path_name():
    LES.load_level(MAP)
ws = UES.get_editor_world().get_world_settings()
ws.set_editor_property('default_game_mode', cls)
ok = unreal.EditorLoadingAndSavingUtils.save_map(UES.get_editor_world(), MAP)
print('[gamemode] %s default pawn %s, level override set, SAVE_MAP %s' % (
    BP_NAME, unreal.get_default_object(cls).get_editor_property('default_pawn_class'), ok))
