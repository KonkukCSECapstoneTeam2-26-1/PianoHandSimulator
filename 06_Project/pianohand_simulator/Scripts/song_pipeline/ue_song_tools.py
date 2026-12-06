"""Song pipeline, the Unreal part: editor menu PianoHand, song import, song director, Play.

Loaded at editor start by Content/Python/init_unreal.py (menu PianoHand on the main menu bar). By hand:
    import ue_song_tools as st; st.add_song_dialog()

  Add song (choose MIDI)...   file dialog -> for each MIDI: pipeline_cli.py with the system Python (fingering -> IK ->
                              audio into Data/Songs/<id>/), then import here: A_Song_<id>_R / _L (the IK importer),
                              SW_Song_<id> (audio), DA_Song_<id> (UPianoSongAsset) in /Game/PianoHand/Songs/<id>/,
                              then Play L_PianoHandFinal with that song
  Add songs from Inbox        the same for every MIDI in Data/Songs/Inbox/ (moved into Data/Songs/<id>/ when done)
  Add the repertoire          the same for 02_Implementation/01_Fingering/assets/midi/*.mid (the active corpus)
  Play song...                list the song assets, Play the chosen one
  Set up song director        once: PH_SongDirector in L_PianoHandFinal, wired to both hands, both Flesh actors, PH_Piano
  Open Data/Songs folder

In Play: Tab = song list (click a song: the level restarts with it), plus M / P / L / 1 2 3 as before.
System Python: PH_SYSTEM_PYTHON environment variable, else 'py -3', else 'python' on PATH (needs mido, numpy).
"""
import ctypes
import ctypes.wintypes as wt
import glob
import io
import json
import os
import shutil
import subprocess

import unreal

PROJECT = os.path.abspath(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()))
HERE = os.path.join(PROJECT, 'Scripts', 'song_pipeline')
CLI = os.path.join(HERE, 'pipeline_cli.py')
IMPORTER = os.path.join(PROJECT, 'Scripts', 'import_ik_csv_to_anim.py')
SONGS_DIR = os.path.join(PROJECT, 'Data', 'Songs')
INBOX = os.path.join(SONGS_DIR, 'Inbox')
REPERTOIRE = os.path.abspath(os.path.join(PROJECT, '..', '..', '02_Implementation', '01_Fingering', 'assets', 'midi'))
ASSET_ROOT = '/Game/PianoHand/Songs'
FINAL_MAP = '/Game/PianoHand/Maps/L_PianoHandFinal'
DIRECTOR_LABEL = 'PH_SongDirector'


def log(msg):
    unreal.log('[Song] ' + msg)


def warn(msg):
    unreal.log_warning('[Song] ' + msg)


def message(title, text):
    unreal.EditorDialog.show_message(title, text, unreal.AppMsgType.OK)


# ------------------------------------------------------------------ system Python + pipeline_cli.py
def system_python():
    env = os.environ.get('PH_SYSTEM_PYTHON')
    if env:
        return [env]
    if shutil.which('py'):
        return ['py', '-3']
    exe = shutil.which('python') or shutil.which('python3')
    if exe:
        return [exe]
    raise RuntimeError('no system Python found - install Python 3.10+ or set PH_SYSTEM_PYTHON')


def child_env():
    env = {k: v for k, v in os.environ.items() if k.upper() not in ('PYTHONHOME', 'PYTHONPATH')}
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'
    return env


def run_pipeline(midi, task=None):
    """pipeline_cli.py for one MIDI. Returns (song id, output lines). Raises with the error lines on failure."""
    cmd = system_python() + [CLI, midi]
    log('running ' + ' '.join(cmd))
    p = subprocess.Popen(cmd, cwd=PROJECT, env=child_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding='utf-8', errors='replace', creationflags=0x08000000)   # no console window
    sid, lines = None, []
    for line in p.stdout:
        line = line.rstrip()
        lines.append(line)
        if line.startswith('[song] '):
            sid = line[7:].split(' -> ')[0].strip()
        if line.startswith(('[stage]', '[done]', '[error]', '[song]')) or line.startswith('        '):
            log(line.strip())
        if task is not None and line.startswith(('[stage]', '[progress]')):
            task.enter_progress_frame(0.0, '%s: %s' % (os.path.basename(midi), line.split('] ', 1)[-1]))
            if task.should_cancel():
                p.kill()
                raise RuntimeError('cancelled')
    code = p.wait()
    if code != 0 or not sid:
        errors = [l for l in lines if l.startswith('[error]')] or lines[-8:]
        raise RuntimeError('pipeline failed (exit %d) for %s:\n%s' % (code, midi, '\n'.join(errors)))
    return sid, lines


# ------------------------------------------------------------------ import into Unreal
def import_anim(csv_joints, csv_wrist, folder, name):
    g = {'__name__': '__song_import__', 'IK_JOINTS_CSV': csv_joints, 'IK_WRIST_CSV': csv_wrist,
         'IK_DST_DIR': folder, 'IK_ANIM_NAME': name}
    with io.open(IMPORTER, encoding='utf-8') as f:
        exec(compile(f.read(), IMPORTER, 'exec'), g)
    return unreal.load_asset(folder + '/' + name)


def import_audio(wav, folder, name):
    t = unreal.AssetImportTask()
    t.set_editor_property('filename', wav)
    t.set_editor_property('destination_path', folder)
    t.set_editor_property('destination_name', name)
    t.set_editor_property('replace_existing', True)
    t.set_editor_property('automated', True)
    t.set_editor_property('save', True)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([t])
    return unreal.load_asset(folder + '/' + name)


def song_asset(folder, name):
    path = folder + '/' + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.load_asset(path)
    factory = unreal.DataAssetFactory()
    factory.set_editor_property('data_asset_class', unreal.PianoSongAsset)
    return unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.PianoSongAsset, factory)


def import_song(sid):
    """Data/Songs/<sid>/song.json -> assets in /Game/PianoHand/Songs/<sid>/. Returns the UPianoSongAsset."""
    out = os.path.join(SONGS_DIR, sid)
    with io.open(os.path.join(out, 'song.json'), encoding='utf-8') as f:
        m = json.load(f)
    full = lambda rel: os.path.join(PROJECT, rel) if rel else ''
    folder = ASSET_ROOT + '/' + sid
    right = import_anim(full(m['right_joints_csv']), full(m['right_wrist_csv']), folder, 'A_Song_%s_R' % sid)
    left = import_anim(full(m['left_joints_csv']), full(m['left_wrist_csv']), folder, 'A_Song_%s_L' % sid)
    audio = import_audio(full(m['audio_wav']), folder, 'SW_Song_%s' % sid) if m.get('audio_wav') else None

    da = song_asset(folder, 'DA_Song_' + sid)
    da.set_editor_property('display_name', m.get('name', sid))
    da.set_editor_property('right_anim', right)
    da.set_editor_property('left_anim', left)
    da.set_editor_property('right_wrist_csv', m['right_wrist_csv'])
    da.set_editor_property('left_wrist_csv', m['left_wrist_csv'])
    da.set_editor_property('fingering_csv', m['fingering_csv'])
    da.set_editor_property('audio', audio)
    info = {'length_seconds': float(m.get('length_s', 0.0)), 'note_count': int(m.get('notes', 0)),
            'source': '%s | %s | fingering %s, IK %s' % (os.path.basename(m.get('source_midi', '')), m.get('made', ''),
                                                        m['commits'].get('fingering', '?'), m['commits'].get('ik', '?'))}
    for k, v in info.items():                            # information only: never fail the import on it
        try:
            da.set_editor_property(k, v)
        except Exception as e:
            warn('%s: %s not set (%s)' % (sid, k, e))
    unreal.EditorAssetLibrary.save_loaded_asset(da)
    log('imported %s: %s, %s, %s, %s' % (sid, right.get_name() if right else None, left.get_name() if left else None,
                                        audio.get_name() if audio else 'no audio', da.get_name()))
    return da


def add_songs(midis, play=True):
    """Pipeline + import for each MIDI; Play the last one. Returns {midi path: song id} of those that worked."""
    done, failed = {}, []
    with unreal.ScopedSlowTask(len(midis) * 2, 'Adding songs') as task:
        task.make_dialog(True)
        for midi in midis:
            try:
                task.enter_progress_frame(1, os.path.basename(midi) + ': fingering, IK, audio')
                sid, _ = run_pipeline(midi, task)
                task.enter_progress_frame(1, sid + ': importing animations and audio')
                import_song(sid)
                done[midi] = sid
            except Exception as e:
                failed.append('%s: %s' % (os.path.basename(midi), e))
                warn(failed[-1])
                if str(e) == 'cancelled':
                    break
    if failed:
        message('PianoHand songs', 'Added: %s\n\nFailed:\n%s\n\n(details: Output Log, Data/Songs/<id>/pipeline.log)'
                % (', '.join(done.values()) or '-', '\n'.join(failed)))
    if done and play:
        play_song(list(done.values())[-1])
    return done


def add_song(midi, play=True):
    return add_songs([midi], play)


# ------------------------------------------------------------------ menu actions
def choose_midi_files():
    """Windows file dialog (several files allowed). Returns a list of paths."""
    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [('lStructSize', wt.DWORD), ('hwndOwner', wt.HWND), ('hInstance', wt.HINSTANCE),
                    ('lpstrFilter', wt.LPCWSTR), ('lpstrCustomFilter', wt.LPWSTR), ('nMaxCustFilter', wt.DWORD),
                    ('nFilterIndex', wt.DWORD), ('lpstrFile', wt.LPWSTR), ('nMaxFile', wt.DWORD),
                    ('lpstrFileTitle', wt.LPWSTR), ('nMaxFileTitle', wt.DWORD), ('lpstrInitialDir', wt.LPCWSTR),
                    ('lpstrTitle', wt.LPCWSTR), ('Flags', wt.DWORD), ('nFileOffset', wt.WORD),
                    ('nFileExtension', wt.WORD), ('lpstrDefExt', wt.LPCWSTR), ('lCustData', wt.LPARAM),
                    ('lpfnHook', ctypes.c_void_p), ('lpTemplateName', wt.LPCWSTR), ('pvReserved', ctypes.c_void_p),
                    ('dwReserved', wt.DWORD), ('FlagsEx', wt.DWORD)]
    buf = ctypes.create_unicode_buffer(65536)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = ctypes.windll.user32.GetForegroundWindow()
    ofn.lpstrFilter = 'MIDI (*.mid, *.midi)\0*.mid;*.midi\0All files\0*.*\0\0'
    ofn.lpstrFile = ctypes.cast(buf, wt.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrInitialDir = REPERTOIRE if os.path.isdir(REPERTOIRE) else PROJECT
    ofn.lpstrTitle = 'PianoHand - add songs (MIDI)'
    ofn.Flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000200 | 0x00000008   # EXPLORER FILEMUSTEXIST PATHMUSTEXIST ALLOWMULTISELECT NOCHANGEDIR
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    parts = []
    i = 0
    while True:                                         # dir\0file1\0file2\0\0, or one full path\0\0
        j = i
        while buf[j] != '\0':
            j += 1
        if j == i:
            break
        parts.append(buf[i:j])
        i = j + 1
    if len(parts) == 1:
        return parts
    return [os.path.join(parts[0], p) for p in parts[1:]]


def add_song_dialog():
    files = choose_midi_files()
    if files:
        add_songs(files)


def add_inbox():
    os.makedirs(INBOX, exist_ok=True)
    files = sorted(glob.glob(os.path.join(INBOX, '*.mid')) + glob.glob(os.path.join(INBOX, '*.midi')))
    if not files:
        message('PianoHand songs', 'No MIDI files in\n' + INBOX)
        return []
    done = add_songs(files)
    for f in done:                                      # processed: the copy in Data/Songs/<id>/ is the source now
        os.remove(f)
    return done


def add_repertoire():
    files = sorted(glob.glob(os.path.join(REPERTOIRE, '*.mid')))
    return add_songs(files) if files else []


def song_ids():
    ar = unreal.AssetRegistryHelpers.get_asset_registry()
    found = ar.get_assets(unreal.ARFilter(package_paths=[ASSET_ROOT], recursive_paths=True,
                                          class_paths=[unreal.TopLevelAssetPath('/Script/pianohand_simulator', 'PianoSongAsset')]))
    return sorted(str(a.asset_name)[len('DA_Song_'):] for a in found)


def open_final_level():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    if not world.get_path_name().startswith(FINAL_MAP + '.'):
        les.load_level(FINAL_MAP)


def director():
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    return next((a for a in eas.get_all_level_actors() if isinstance(a, unreal.PianoSongDirector)), None)


def play_song(sid):
    """Open L_PianoHandFinal and Play it with this song."""
    unreal.PianoSongDirector.set_next_song(sid)
    open_final_level()
    if director() is None:
        message('PianoHand songs', 'L_PianoHandFinal has no song director yet.\nRun PianoHand > Set up song director once, then Play.')
        return
    log('Play with song ' + sid)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_begin_play()


def play_song_menu():
    ids = song_ids()
    if not ids:
        message('PianoHand songs', 'No songs yet - PianoHand > Add song.')
        return
    current = unreal.PianoSongDirector.get_next_song()
    nxt = ids[(ids.index(current) + 1) % len(ids)] if current in ids else ids[0]
    text = 'Songs: %s\n\nPlay "%s"?\n(No = cancel. In Play, Tab shows the song list.)' % (', '.join(ids), nxt)
    if unreal.EditorDialog.show_message('PianoHand songs', text, unreal.AppMsgType.YES_NO) == unreal.AppReturnType.YES:
        play_song(nxt)


def setup_director():
    """Once: PH_SongDirector in L_PianoHandFinal, wired to both hands, both Flesh actors and PH_Piano. Saves the level."""
    open_final_level()
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    actors = eas.get_all_level_actors()
    by_label = {a.get_actor_label(): a for a in actors}
    for need in ('PH_MH_Hand', 'PH_Piano'):
        if need not in by_label:
            raise RuntimeError(need + ' not in ' + FINAL_MAP)
    hand, piano = by_label['PH_MH_Hand'], by_label['PH_Piano']
    hand_l, flesh_l = by_label.get('PH_MH_Hand_L'), by_label.get('HandFleshAsset_L')
    flesh_r = next((a for a in actors if a is not flesh_l and a.get_component_by_class(unreal.PianoHandFleshInputComponent)), None)
    with unreal.ScopedEditorTransaction('Set up song director'):
        d = director()
        if d is None:
            d = eas.spawn_actor_from_class(unreal.PianoSongDirector, hand.get_actor_location())
            d.set_actor_label(DIRECTOR_LABEL)
        d.modify()
        d.set_editor_property('right_hand_actors', [a for a in (hand, flesh_r) if a])
        d.set_editor_property('left_hand_actors', [a for a in (hand_l, flesh_l) if a])
        d.set_editor_property('keyboard', piano)
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    ok = unreal.EditorLoadingAndSavingUtils.save_map(world, FINAL_MAP)
    log('%s: right %s, left %s, keyboard %s, saved %s' % (
        d.get_actor_label(), [a.get_actor_label() for a in d.get_editor_property('right_hand_actors')],
        [a.get_actor_label() for a in d.get_editor_property('left_hand_actors')], piano.get_actor_label(), ok))
    if not hand_l:
        warn('no PH_MH_Hand_L in the level - songs play on the right hand only')


def open_songs_folder():
    os.makedirs(INBOX, exist_ok=True)
    os.startfile(SONGS_DIR)


# ------------------------------------------------------------------ menu
def register_menu():
    menus = unreal.ToolMenus.get()
    main = menus.find_menu('LevelEditor.MainMenu')
    if main is None:
        warn('LevelEditor.MainMenu not found - menu not added')
        return
    menu = main.add_sub_menu('PianoHand', 'PianoHandSongs', 'PianoHand', 'PianoHand', 'PianoHand song pipeline')
    items = (
        ('Songs', 'AddSong', 'Add song (choose MIDI)...', 'MIDI -> fingering -> IK -> audio -> import, then Play', 'st.add_song_dialog()'),
        ('Songs', 'AddInbox', 'Add songs from Inbox', 'Every MIDI in Data/Songs/Inbox', 'st.add_inbox()'),
        ('Songs', 'AddRepertoire', 'Add the repertoire (4 songs)', '02_Implementation/01_Fingering/assets/midi/*.mid', 'st.add_repertoire()'),
        ('Songs', 'PlaySong', 'Play song...', 'Play L_PianoHandFinal with a song (Tab = song list in Play)', 'st.play_song_menu()'),
        ('Setup', 'SetupDirector', 'Set up song director', 'Once: PH_SongDirector in L_PianoHandFinal', 'st.setup_director()'),
        ('Setup', 'OpenFolder', 'Open Data/Songs folder', 'Song outputs and the Inbox', 'st.open_songs_folder()'),
    )
    for section, name, label, tip, cmd in items:
        e = unreal.ToolMenuEntry(name=name, type=unreal.MultiBlockType.MENU_ENTRY)
        e.set_label(label)
        e.set_tool_tip(tip)
        e.set_string_command(unreal.ToolMenuStringCommandType.PYTHON, '', 'import ue_song_tools as st; ' + cmd)
        menu.add_menu_entry(section, e)
    menus.refresh_all_widgets()
    log('menu PianoHand ready')
