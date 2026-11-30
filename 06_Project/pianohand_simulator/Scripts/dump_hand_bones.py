"""Measure the right-hand asset for the IK program: segment lengths and reference-pose joint angles of all five fingers.

Run in the editor (Output Log > Python):
    exec(open(r'<project>/Scripts/dump_hand_bones.py').read())

Writes Saved/hand_bones.json (all numbers) and prints a summary.

Hand frame (component space, reference pose of SKM_MH_Hand_R_Dense):
    fwd    = hand_r -> middle_01_r (along the hand toward the fingers)
    across = index_01_r -> pinky_01_r, made orthogonal to fwd (toward the pinky)
    palm   = palmar normal: fwd x across, flipped if needed so it points to the palm side
             (decided by the middle finger's tip: a relaxed finger curls toward the palm)
Angles:
    flex   = bend at a joint between the incoming and outgoing segment, + = toward the palm (closing)
    abd    = direction of a segment in the palm plane against fwd, + = toward the pinky
    elev   = angle of a segment out of the palm plane, + = toward the back of the hand
Distal phalanx: there is no tip bone, so its length is the farthest mesh vertex along the 03 bone's own X axis that
lies within 1.0 cm of that axis (nail tip), measured from the 03 joint. The same axis gives the DIP / IP rest flex.
Every bone's X axis is also checked against its child joint (bone_axis_vs_segment_deg) to confirm bones point along X.
"""
import json
import math
import os

import unreal

REF_MESH = '/Game/Characters/MetaHumanHand/SKM_MH_Hand_R_Dense'
FINGERS = ['thumb', 'index', 'middle', 'ring', 'pinky']
TIP_AXIS_RADIUS = 1.0
ML = unreal.MathLibrary


def v3(v):
    return [round(v.x, 4), round(v.y, 4), round(v.z, 4)]


def load():
    mesh = unreal.load_asset(REF_MESH)
    dyn = unreal.DynamicMesh()
    lod = unreal.GeometryScriptMeshReadLOD()
    lod.set_editor_property('lod_index', 0)
    dyn, _ = unreal.GeometryScript_AssetUtils.copy_mesh_from_skeletal_mesh(
        mesh, dyn, unreal.GeometryScriptCopyMeshFromAssetOptions(), lod)
    _, bones = unreal.GeometryScript_BoneWeights.get_all_bones_info(dyn)
    pts = unreal.GeometryScript_MeshQueries.get_all_vertex_positions(dyn, False)
    if isinstance(pts, tuple):
        pts = next(x for x in pts if isinstance(x, unreal.GeometryScriptVectorList))
    verts = list(pts.convert_vector_list_to_array())
    return {str(b.name): b for b in bones}, verts


def run():
    bones, verts = load()
    by_index = {b.index: b for b in bones.values()}

    def glob(name):
        cur, chain = bones[name], []
        while cur is not None:
            chain.append(cur)
            cur = by_index.get(cur.parent_index) if cur.parent_index >= 0 else None
        t = unreal.Transform()
        for b in chain:
            t = ML.compose_transforms(t, b.local_transform)
        return t

    def pos(name):
        return glob(name).translation

    hand = pos('hand_r')
    fwd = (pos('middle_01_r') - hand).normal()
    across = pos('pinky_01_r') - pos('index_01_r')
    across = (across - fwd * across.dot(fwd)).normal()
    palm = fwd.cross(across)

    def tip_of(f):
        a, b = pos('%s_02_r' % f), pos('%s_03_r' % f)
        # distal direction = the 03 bone's own X axis (bones point along X), signed to continue away from 02
        d = glob('%s_03_r' % f).rotation.get_axis_x().normal()
        if d.dot(b - a) < 0.0:
            d = d * -1.0
        best = 0.0
        for p in verts:
            r = p - b
            t = r.dot(d)
            if t <= 0.0 or t > 4.0:
                continue
            if (r - d * t).length() <= TIP_AXIS_RADIUS and t > best:
                best = t
        return b + d * best, best

    # palm side: the reference-pose middle finger is slightly curled, so its tip sits on the palm side of the 01 joint
    mtip, _ = tip_of('middle')
    if (mtip - pos('middle_01_r')).dot(palm) < 0.0:
        palm = palm * -1.0

    def to_hand(v):
        return [round(v.dot(fwd), 3), round(v.dot(across), 3), round(v.dot(palm), 3)]

    def deg(x):
        return round(math.degrees(x), 2)

    def seg_angles(s):
        n = s.normal()
        f, c, p = n.dot(fwd), n.dot(across), n.dot(palm)
        return {'abd_deg': deg(math.atan2(c, f)), 'elev_deg': deg(math.atan2(-p, math.hypot(f, c)))}

    def flex(s_in, s_out):
        """bend from s_in to s_out about the finger's bend axis, + = toward the palm"""
        a, b = s_in.normal(), s_out.normal()
        axis = a.cross(b)
        ang = math.atan2(axis.length(), max(-1.0, min(1.0, a.dot(b))))
        # sign: closing if the outgoing segment turns toward the palm relative to the incoming one
        side = (b - a * a.dot(b)).dot(palm)
        return deg(ang if side >= 0.0 else -ang)

    out = {'mesh': REF_MESH, 'units': 'cm, deg',
           'hand_frame': {'origin_hand_r': v3(hand), 'fwd': v3(fwd), 'across_to_pinky': v3(across), 'palm': v3(palm)},
           'fingers': {}}

    for f in FINGERS:
        names = ['%s_01_r' % f, '%s_02_r' % f, '%s_03_r' % f]
        meta = '%s_metacarpal_r' % f
        has_meta = meta in bones
        joints = ([('hand_r', hand)] + ([(meta, pos(meta))] if has_meta else []) +
                  [(n, pos(n)) for n in names])
        tip, tip_len = tip_of(f)
        joints.append(('tip(vertex)', tip))
        segs = []
        for (na, pa), (nb, pb) in zip(joints, joints[1:]):
            s = pb - pa
            segs.append({'from': na, 'to': nb, 'length_cm': round(s.length(), 3), 'vec': s, **seg_angles(s)})
        flexes = []
        for s_in, s_out in zip(segs, segs[1:]):
            flexes.append({'joint': s_in['to'], 'flex_deg': flex(s_in['vec'], s_out['vec'])})
        rot = {}
        chain = ([meta] if has_meta else []) + names
        for n, child in zip(chain, chain[1:]):
            x = glob(n).rotation.get_axis_x().normal()
            s = (pos(child) - pos(n)).normal()
            rot.setdefault(n, {})['bone_axis_vs_segment_deg'] = deg(math.acos(max(-1.0, min(1.0, abs(x.dot(s))))))
        for n in chain:
            r = bones[n].local_transform.rotation.rotator()
            rot.setdefault(n, {}).update({'roll': round(r.roll, 3), 'pitch': round(r.pitch, 3), 'yaw': round(r.yaw, 3),
                                          'local_translation': v3(bones[n].local_transform.translation)})
        for s in segs:
            s.pop('vec')
        out['fingers'][f] = {
            'has_metacarpal_bone': has_meta,
            'joints_in_hand_frame': {n: to_hand(p - hand) for n, p in joints},
            'segments': segs,
            'rest_flex': flexes,
            'bone_local_rotation': rot,
        }

    # knuckle line and spacing
    ks = {f: pos('%s_01_r' % f) for f in FINGERS[1:]}
    out['knuckle_gap_cm'] = {'%s-%s' % (a, b): round((ks[a] - ks[b]).length(), 3)
                             for a, b in zip(FINGERS[1:], FINGERS[2:])}

    # proportion scales on any skin deformer in the open level (identity = mesh as authored)
    props = []
    try:
        subsys = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        for a in subsys.get_all_level_actors():
            for c in a.get_components_by_class(unreal.SkinnedMeshComponent):
                d = unreal.PianoHandSkinningLibrary.get_custom_skin_deformer(c)
                if d:
                    p = d.get_editor_property('proportions')
                    props.append({'actor': a.get_actor_label(), 'overall': p.overall_scale,
                                  'palm_length': p.palm_length, 'palm_width': p.palm_width,
                                  'fingers': {f: [getattr(p, f).proximal, getattr(p, f).middle, getattr(p, f).distal]
                                              for f in FINGERS}})
    except Exception as e:  # noqa: BLE001
        props.append({'error': str(e)})
    out['level'] = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_path_name()
    out['deformer_proportions'] = props

    path = os.path.join(unreal.Paths.project_saved_dir(), 'hand_bones.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)
    for f in FINGERS:
        d = out['fingers'][f]
        print('%-7s %s | flex %s' % (f, ' '.join('%s->%s %.2f' % (s['from'], s['to'], s['length_cm'])
                                               for s in d['segments']),
                                    ' '.join('%s %.1f' % (x['joint'], x['flex_deg']) for x in d['rest_flex'])))
    print('-> ' + path)


run()
