"""Where do the fingertips land on the piano? Run while L_PianoHandFinal is PLAYING (PIE).

    exec(open(r'<project>/Scripts/measure_fingertips.py').read())

Samples the right hand every SAMPLE_DT seconds of animation time for DURATION seconds (on the hand's own clock, so it
matches the IK export and the fingering), then logs a summary to the Output Log ('[Fingertip]') and writes every sample
to Saved/IKExport/fingertip_samples.csv.

Fingertip (nail tip) = <finger>_03 joint + measured distal length (Docs/Kyungmin/Hand_Asset_Measurements.md) along the
_03 bone axis. Measured in the piano actor's local frame: X = depth from the white key front edge, Y = lateral,
Z = height. Key centres come from the piano layout (WhiteKeyWidthCm, BlackKeyBiasScale), key tops from the IK press heights.

Pressed = a right-hand note of that finger is held (StartMs .. StartMs + KeyHoldMs) and started >= SETTLE s ago
(the finger needs time to arrive; the IK export's own accuracy check uses 150 ms as well).
"""
import csv
import os
import statistics

import unreal

SAMPLE_DT = globals().get('FT_SAMPLE_DT', 0.2)       # s of animation time between samples
DURATION = globals().get('FT_DURATION', 120.0)       # s of animation time to sample
SETTLE = 0.15
PROJECT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
FINGERING = os.path.normpath(os.path.join(
    PROJECT, '..', '..', '02_Implementation', '01_Fingering', 'results', 'ue5', 'deb_clai_polyphonic_result_datatable.csv'))
OUT = os.path.join(PROJECT, 'Saved', 'IKExport', 'fingertip_samples.csv')

FINGERS = {1: 'thumb', 2: 'index', 3: 'middle', 4: 'ring', 5: 'pinky'}
DISTAL_CM = {'thumb': 2.59, 'index': 2.13, 'middle': 1.98, 'ring': 1.80, 'pinky': 1.92}
CM_PER_IK = 2.3 / 0.45                                   # PianoKeyboardActor CmPerIkUnit
TOP = {False: -0.5 * CM_PER_IK, True: -0.35 * CM_PER_IK}  # key top height (actor local Z) for white / black
BLACK = {1, 3, 6, 8, 10}
LATERAL_SIGN = globals().get('FT_LATERAL_SIGN', 1.0)    # '[PianoKeyboard] built ... lateral sign +1' in the log


def is_black(p):
    return (p % 12) in BLACK


def _game_world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def _find(world):
    hand = piano = None
    for a in unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Actor):
        cls = a.get_class().get_name()
        if piano is None and 'PianoKeyboardActor' in cls:
            piano = a
        if hand is None and (a.get_actor_label() == 'PH_MH_Hand' or a.get_name().startswith('PH_MH_Hand')):
            hand = a
    if hand is None or piano is None:
        raise RuntimeError('[Fingertip] PH_MH_Hand or the piano actor not found - is the level playing?')
    comp = hand.get_component_by_class(unreal.SkeletalMeshComponent)
    keys = {}
    for c in piano.get_components_by_class(unreal.StaticMeshComponent):
        n = c.get_name()
        if n.startswith('Key_'):
            keys[int(n[4:])] = c
    return comp, piano, keys


def _load_notes():
    notes = []
    with open(FINGERING, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['Hand'] != 'Right':
                continue
            s = float(r['StartMs']) / 1000.0
            notes.append((s, s + float(r['KeyHoldMs']) / 1000.0, int(r['Pitch']), int(r['Finger'])))
    return notes


class FingertipSampler:
    def __init__(self):
        self.notes = _load_notes()
        self.rows = []
        self.comp = None
        self.start_t = None
        self.next_t = None
        self.last_t = None
        self.wait_ticks = 0
        self.handle = unreal.register_slate_post_tick_callback(self.tick)
        if _game_world() is None:
            unreal.log('[Fingertip] waiting for Play (PIE) to start - press Play now')

    def attach(self, world):
        """first tick with a game world: find the hand and the piano (they may need a few ticks to exist)"""
        try:
            self.comp, self.piano, self.keys = _find(world)
        except RuntimeError:
            self.wait_ticks += 1
            if self.wait_ticks > 600:
                raise
            return False
        unreal.log('[Fingertip] sampling every %.2f s for %.0f s of animation, %d right-hand notes, %d keys, piano scale %s'
                   % (SAMPLE_DT, DURATION, len(self.notes), len(self.keys), self.piano.get_actor_scale3d()))
        return True

    def stop(self, why):
        unreal.unregister_slate_post_tick_callback(self.handle)
        unreal.log('[Fingertip] stopped (%s), %d samples' % (why, len(self.rows)))
        self.report()

    def key_lateral(self, pitch):
        """key centre (actor local Y), the actor's own PianoKeys::Lateral() with its layout settings. (Reading the
        Key_<pitch> components gave a constant ~28 cm offset on 2026-12-01 - their names do not map to pitches reliably
        after rebuilds - so the layout is recomputed here. Lateral sign +1 as logged by the actor.)"""
        w = self.piano.get_editor_property('white_key_width_cm')
        bias = self.piano.get_editor_property('black_key_bias_scale')
        white_index = (0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6)
        black_bias = (0, -0.15, 0, 0.15, 0, 0, -0.15, 0, 0, 0, 0.15, 0)
        semi = pitch - 60
        octave = semi // 12
        n = semi - octave * 12
        z = (octave * 7 + white_index[n]) * w
        if is_black(pitch):
            z += w * (0.5 + black_bias[n] * bias)
        return LATERAL_SIGN * z

    def tip(self, finger):
        b3 = unreal.Name(finger + '_03_r')
        b2 = unreal.Name(finger + '_02_r')
        t3 = self.comp.get_socket_transform(b3, unreal.RelativeTransformSpace.RTS_WORLD)
        p2 = self.comp.get_socket_location(b2)
        p3 = t3.translation
        # the _03 bone axis that points along the finger (the one most parallel to _02 -> _03), outward
        ML = unreal.MathLibrary
        seg = p3 - p2
        q = t3.rotation
        axes = [q.rotate_vector(unreal.Vector(1.0, 0.0, 0.0)), q.rotate_vector(unreal.Vector(0.0, 1.0, 0.0)),
                q.rotate_vector(unreal.Vector(0.0, 0.0, 1.0))]
        axis = max(axes, key=lambda a: abs(ML.dot_vector_vector(a, seg)))
        if ML.dot_vector_vector(axis, seg) < 0:
            axis = axis * -1.0
        return p3 + axis * DISTAL_CM[finger]

    def tick(self, _dt):
        try:
            world = _game_world()
            if world is None:
                if self.comp is not None:
                    self.stop('Play ended')
                return                                           # still waiting for Play
            if self.comp is None and not self.attach(world):
                return
            t = self.comp.get_position()
            if self.start_t is None:
                self.start_t, self.next_t = t, t
            if self.last_t is not None and t < self.last_t - 0.2:
                if self.last_t - self.start_t < 5.0:
                    # the Flesh calibration (first 1.5 s of Play, hand held at the reference pose) restarts the clip
                    unreal.log('[Fingertip] clip restarted at %.2f s (Flesh calibration) - sampling from the start' % self.last_t)
                    self.rows, self.start_t, self.next_t, self.last_t = [], t, t, t
                    return
                self.stop('animation looped')
                return
            self.last_t = t
            if t - self.start_t > DURATION:
                self.stop('duration reached')
                return
            if t < self.next_t:
                return
            self.next_t = t + SAMPLE_DT
            self.sample(t)
        except Exception as e:                                   # never leave a broken callback registered
            unreal.log_error('[Fingertip] %s' % e)
            self.stop('error')

    def sample(self, t):
        xf = self.piano.get_actor_transform()
        pressed = {}
        for s, e, p, f in self.notes:
            if s + SETTLE <= t < e and f in FINGERS:
                pressed[f] = p
        for f, name in FINGERS.items():
            local = xf.inverse_transform_location(self.tip(name))
            row = {'t': round(t, 3), 'finger': name, 'pressed': f in pressed, 'pitch': pressed.get(f, ''),
                   'depth': local.x, 'lat': local.y, 'height': local.z}
            p = pressed.get(f)
            if p is not None:
                row['black'] = is_black(p)
                row['lat_err'] = abs(local.y - self.key_lateral(p))
                row['height_above_top'] = local.z - TOP[is_black(p)]
            self.rows.append(row)

    def report(self):
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        cols = ['t', 'finger', 'pressed', 'pitch', 'black', 'depth', 'lat', 'height', 'lat_err', 'height_above_top']
        with open(OUT, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
            w.writeheader()
            w.writerows(self.rows)
        pressed = [r for r in self.rows if 'lat_err' in r]
        unreal.log('[Fingertip] %d pressed samples written to %s' % (len(pressed), OUT))
        unreal.log('[Fingertip] lateral distance nail tip -> key centre, median cm (n) | white | black')
        for name in FINGERS.values():
            parts = []
            for black in (False, True):
                v = [r['lat_err'] for r in pressed if r['finger'] == name and r['black'] == black]
                parts.append('%.2f (%d)' % (statistics.median(v), len(v)) if v else '- (0)')
            unreal.log('[Fingertip]   %-6s | %s | %s' % (name, parts[0], parts[1]))
        for black in (False, True):
            h = [r['height_above_top'] for r in pressed if r['black'] == black]
            d = [r['depth'] for r in pressed if r['black'] == black]
            if h:
                unreal.log('[Fingertip] %s pressed: height above key top median %+.2f cm, depth from front edge median %.1f cm (n %d)'
                           % ('black' if black else 'white', statistics.median(h), statistics.median(d), len(h)))


if globals().get('_fingertip_sampler') is not None:
    try:
        unreal.unregister_slate_post_tick_callback(_fingertip_sampler.handle)
    except Exception:
        pass
_fingertip_sampler = FingertipSampler()
