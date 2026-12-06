"""Song pipeline, the part outside Unreal: MIDI -> fingering -> both-hand IK -> audio, into Data/Songs/<id>/.

    python Scripts/song_pipeline/pipeline_cli.py <song.mid> [--id <id>] [--name "<display name>"] [--no-audio]

Run with the system Python (3.10+, packages mido and numpy), from anywhere. The editor menu (PianoHand > Add song)
runs this, then imports the result in Unreal (ue_song_tools.py). Stages, each one the teammate's own code, unchanged:

  1. fingering  02_Implementation/01_Fingering  engine.analyze_polyphonic(output_dir=song folder) + export_datatable
  2. IK         02_Implementation/02_IK          build/Release/ik_export.exe (built with CMake if missing or older
                                                 than its sources). PH_* environment variables are removed, so the
                                                 repository's default IK settings are used
  3. audio      01_Fingering/tools/render_audio.py render_result (stereo: left hand left), written as 16-bit WAV
  4. the left joints CSV with _l bone names -> _r (the left hand plays on the mirrored right skeleton)

Output in 06_Project/pianohand_simulator/Data/Songs/<id>/:
  <id>.mid, <id>_polyphonic_result.json, <id>_datatable.csv (keyboard), <id>_joints.csv / _wrist.csv (right),
  <id>_L_joints.csv / _L_wrist.csv (left), <id>_L_as_r_joints.csv (left, for the importer), <id>.wav,
  song.json (what was made, from which commits), pipeline.log (every stage's output)

Prints '[stage] ...' progress lines. Exit code 0 = all done, 1 = a stage failed (see pipeline.log), 2 = bad arguments,
3 = missing tool or package.
"""
import argparse
import contextlib
import datetime
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import types
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, '..', '..'))
REPO = os.path.abspath(os.path.join(PROJECT, '..', '..'))
FINGERING_DIR = os.path.join(REPO, '02_Implementation', '01_Fingering')
IK_DIR = os.path.join(REPO, '02_Implementation', '02_IK')
IK_EXE = os.path.join(IK_DIR, 'build', 'Release', 'ik_export.exe')
SONGS_DIR = os.path.join(PROJECT, 'Data', 'Songs')
FPS = 30


class StageError(RuntimeError):
    pass


def song_id_from(path):
    """Asset-safe id: letters, digits, '_' (Unreal asset names), from the file name."""
    stem = os.path.splitext(os.path.basename(path))[0]
    sid = re.sub(r'[^A-Za-z0-9_]+', '_', stem).strip('_')
    if not sid:
        sid = 'song_%d' % (abs(hash(stem)) % 100000)
    if sid[0].isdigit():
        sid = 's_' + sid
    return sid


class Log:
    def __init__(self, path):
        self.f = io.open(path, 'w', encoding='utf-8')

    def stage(self, msg):
        line = '[stage] ' + msg
        print(line, flush=True)
        self.f.write(line + '\n')
        self.f.flush()

    def info(self, msg):
        print('        ' + msg, flush=True)
        self.f.write('        ' + msg + '\n')
        self.f.flush()

    def raw(self, text):
        self.f.write(text)
        if not text.endswith('\n'):
            self.f.write('\n')
        self.f.flush()


def git_head(path):
    try:
        return subprocess.run(['git', 'log', '-1', '--format=%h', '--', path], cwd=REPO, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return ''


# ---------------------------------------------------------------- 1. fingering
def run_fingering(midi, out_dir, sid, log):
    sys.path.insert(0, os.path.join(FINGERING_DIR, 'v5_polyphonic'))
    sys.path.insert(0, os.path.join(FINGERING_DIR, 'tools'))
    import piano_fingering_engine as engine      # noqa: E402  (01_Fingering)
    import export_datatable                      # noqa: E402

    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            json_path = engine.analyze_polyphonic(midi, output_dir=out_dir)
    finally:
        log.raw(buf.getvalue())
    if not json_path or not os.path.exists(json_path):
        raise StageError('fingering engine wrote no result')
    with io.open(json_path, encoding='utf-8') as f:
        notes = json.load(f)
    if not notes:
        raise StageError('fingering result is empty (no playable notes in %s)' % os.path.basename(midi))

    csv_path = os.path.join(out_dir, sid + '_datatable.csv')
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        export_datatable.export(json_path, csv_path, FPS)
    log.raw(buf.getvalue())
    hands = {}
    for n in notes:
        hands[n.get('hand', '?')] = hands.get(n.get('hand', '?'), 0) + 1
    end_s = max(n['start_ms'] + n.get('duration_ms', 0) for n in notes) / 1000.0
    log.info('%d notes (%s), %.1f s -> %s' % (len(notes), ', '.join('%s %d' % kv for kv in sorted(hands.items())),
                                             end_s, os.path.basename(csv_path)))
    return json_path, csv_path, len(notes), end_s


# ---------------------------------------------------------------- 2. IK
def find_cmake():
    exe = shutil.which('cmake')
    if exe:
        return exe
    vswhere = os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'),
                           'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
    if os.path.exists(vswhere):
        r = subprocess.run([vswhere, '-latest', '-prerelease', '-find', r'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if os.path.exists(line.strip()):
                return line.strip()
    for c in glob.glob(r'C:\Program Files\Microsoft Visual Studio\*\*\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'):
        return c
    return None


def ik_env():
    return {k: v for k, v in os.environ.items() if not k.upper().startswith('PH_')}


def ensure_ik_export(log):
    sources = [os.path.join(IK_DIR, 'src', n) for n in ('ik_core.hpp', 'ik_export.cpp')] + [os.path.join(IK_DIR, 'CMakeLists.txt')]
    newest = max(os.path.getmtime(p) for p in sources if os.path.exists(p))
    if os.path.exists(IK_EXE) and os.path.getmtime(IK_EXE) >= newest:
        log.info('ik_export.exe up to date')
        return
    cmake = find_cmake()
    if not cmake:
        raise StageError('CMake not found (install Visual Studio "Desktop development with C++" or put cmake on PATH)')
    log.info('building ik_export (Release) with ' + cmake + ' - first time takes a minute, needs internet for GLM')
    build = os.path.join(IK_DIR, 'build')
    for args in ([cmake, '-S', IK_DIR, '-B', build, '-DPH_BUILD_VIEWER=OFF'],
                 [cmake, '--build', build, '--config', 'Release', '--target', 'ik_export']):
        r = subprocess.run(args, cwd=IK_DIR, capture_output=True, text=True, errors='replace')
        log.raw(r.stdout + r.stderr)
        if r.returncode != 0:
            raise StageError('ik_export build failed (%s) - see pipeline.log' % ' '.join(args[1:3]))
    if not os.path.exists(IK_EXE):
        raise StageError('ik_export.exe not found after the build: ' + IK_EXE)


def run_ik(csv_path, out_dir, sid, log):
    ensure_ik_export(log)
    p = subprocess.Popen([IK_EXE, '--fingering', csv_path, '--out', out_dir, '--name', sid], cwd=IK_DIR, env=ik_env(),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    last = 0.0
    for line in p.stdout:
        log.raw(line.rstrip('\n'))
        m = re.search(r'\[Export( L)?\] (\d+)/(\d+)', line)
        if m and time.time() - last > 0.5:
            last = time.time()
            print('[progress] IK %s %s/%s' % ('left' if m.group(1) else 'right', m.group(2), m.group(3)), flush=True)
    if p.wait() != 0:
        raise StageError('ik_export exit code %d - see pipeline.log' % p.returncode)
    files = {k: os.path.join(out_dir, sid + suffix) for k, suffix in
             (('joints_r', '_joints.csv'), ('wrist_r', '_wrist.csv'), ('joints_l', '_L_joints.csv'), ('wrist_l', '_L_wrist.csv'))}
    for k, f in files.items():
        if not os.path.exists(f) or os.path.getsize(f) == 0:
            raise StageError('IK output missing: ' + f)

    # left hand on the mirrored right skeleton: only the bone names change (_l -> _r), like run_ik_import_deb_clai_L.py
    files['joints_l_as_r'] = os.path.join(out_dir, sid + '_L_as_r_joints.csv')
    with io.open(files['joints_l'], encoding='utf-8') as fi, io.open(files['joints_l_as_r'], 'w', encoding='utf-8', newline='') as fo:
        for i, line in enumerate(fi):
            if i > 0:
                parts = line.split(',', 3)                 # frame,time_ms,bone,...
                if len(parts) == 4 and parts[2].endswith('_l'):
                    parts[2] = parts[2][:-2] + '_r'
                line = ','.join(parts)
            fo.write(line)
    with io.open(files['wrist_r'], encoding='utf-8') as f:
        frames = sum(1 for _ in f) - 1
    log.info('%d frames per hand -> %s_joints / _wrist / _L_joints / _L_wrist .csv' % (frames, sid))
    return files, frames


# ---------------------------------------------------------------- 3. audio
def run_audio(json_path, out_dir, sid, log):
    sys.path.insert(0, os.path.join(FINGERING_DIR, 'tools'))
    try:
        import soundfile  # noqa: F401
    except ImportError:
        # render_audio imports soundfile at the top but render_result does not use it; we write the WAV ourselves
        sys.modules['soundfile'] = types.ModuleType('soundfile')
    import numpy as np                     # noqa: E402
    import render_audio                    # noqa: E402  (01_Fingering)
    buf, n = render_audio.render_result(json_path, stereo=True)
    if buf is None:
        raise StageError('no notes to render')
    pcm = (np.clip(buf, -1.0, 1.0) * 32767.0).astype('<i2')
    wav_path = os.path.join(out_dir, sid + '.wav')
    with wave.open(wav_path, 'wb') as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(render_audio.SAMPLE_RATE)
        w.writeframes(pcm.tobytes())
    secs = pcm.shape[0] / float(render_audio.SAMPLE_RATE)
    log.info('%d notes, %.1f s, %d Hz stereo -> %s' % (n, secs, render_audio.SAMPLE_RATE, os.path.basename(wav_path)))
    return wav_path, secs


# ---------------------------------------------------------------- main
def check_tools():
    missing = []
    for mod in ('mido', 'numpy'):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print('[error] missing Python packages: %s - run: "%s" -m pip install --user %s'
              % (', '.join(missing), sys.executable, ' '.join(missing)), flush=True)
        return False
    if sys.version_info < (3, 10):
        print('[error] Python 3.10+ needed, this is ' + sys.version.split()[0], flush=True)
        return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description='MIDI -> fingering -> IK -> audio for the Unreal song list')
    ap.add_argument('midi')
    ap.add_argument('--id', help='song id (asset names); default: from the file name')
    ap.add_argument('--name', help='display name; default: the file name')
    ap.add_argument('--no-audio', action='store_true')
    args = ap.parse_args(argv)

    midi = os.path.abspath(args.midi)
    if not os.path.isfile(midi):
        print('[error] no such file: ' + midi, flush=True)
        return 2
    if not check_tools():
        return 3
    sid = args.id or song_id_from(midi)
    out_dir = os.path.join(SONGS_DIR, sid)
    os.makedirs(out_dir, exist_ok=True)
    log = Log(os.path.join(out_dir, 'pipeline.log'))
    print('[song] %s -> %s' % (sid, out_dir), flush=True)

    song_midi = os.path.join(out_dir, sid + '.mid')          # the engine names its result after the MIDI file
    if os.path.normcase(song_midi) != os.path.normcase(midi):
        shutil.copyfile(midi, song_midi)

    manifest = {
        'id': sid,
        'name': args.name or os.path.splitext(os.path.basename(midi))[0],
        'source_midi': midi,
        'made': datetime.datetime.now().isoformat(timespec='seconds'),
        'commits': {'fingering': git_head(FINGERING_DIR), 'ik': git_head(IK_DIR)},
        'fps': FPS,
    }
    t0 = time.time()
    try:
        log.stage('1/3 fingering')
        json_path, csv_path, notes, end_s = run_fingering(song_midi, out_dir, sid, log)
        log.stage('2/3 IK (both hands)')
        files, frames = run_ik(csv_path, out_dir, sid, log)
        wav, audio_s = None, 0.0
        if not args.no_audio:
            log.stage('3/3 audio')
            wav, audio_s = run_audio(json_path, out_dir, sid, log)
    except StageError as e:
        print('[error] ' + str(e), flush=True)
        log.raw('ERROR: ' + str(e))
        return 1
    except Exception as e:                       # a teammate's stage raising: report it, keep the log
        import traceback
        log.raw(traceback.format_exc())
        print('[error] %s: %s - see %s' % (type(e).__name__, e, os.path.join(out_dir, 'pipeline.log')), flush=True)
        return 1

    rel = lambda p: os.path.relpath(p, PROJECT).replace('\\', '/') if p else ''
    manifest.update({
        'notes': notes,
        'length_s': round(frames / float(FPS), 2),
        'music_end_s': round(end_s, 2),
        'fingering_csv': rel(csv_path),
        'right_joints_csv': rel(files['joints_r']), 'right_wrist_csv': rel(files['wrist_r']),
        'left_joints_csv': rel(files['joints_l_as_r']), 'left_wrist_csv': rel(files['wrist_l']),
        'audio_wav': rel(wav), 'audio_s': round(audio_s, 2),
        'seconds': round(time.time() - t0, 1),
    })
    with io.open(os.path.join(out_dir, 'song.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print('[done] %s: %d notes, %.1f s, %.1f s to make' % (sid, notes, manifest['length_s'], manifest['seconds']), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
