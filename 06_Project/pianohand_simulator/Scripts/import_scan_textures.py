"""Import the scan-derived skin maps into /Game/PianoHand/Textures/Scan (optional layer).

The maps are baked from a purchased hand scan pack whose licence forbids redistribution, so neither
the source PNGs nor the imported .uasset files belong in the public repository: the PNGs live
outside the repo and /Content/PianoHand/Textures/Scan/ is git-ignored. Everything downstream
(create_skin_material.py) treats the layer as optional - without these assets the material is
built exactly as before.

Source directory: environment variable PH_SCAN_BAKED, else ~/Downloads/Ultimate_Male_Hand_Pack/_baked

  T_PH_ScanColor_<part>   sRGB colour, alpha = coverage mask of the part (0 outside)
  T_PH_ScanNormal_<part>  tangent-space normal in OUR mesh's UV tangent frame, BC5 (only the relief finer
                          than the mesh's vertex spacing - the rest is real geometry, see below)
  T_PH_ScanHeight_<part>  16 bit, RGBA16F: R open-hand height, G fist height, B coverage. Read by the skin
                          deformer's DisplaceCS (UPianoHandSkinDeformer::ScanHeightMap), not by the material.

Run inside the editor, before create_skin_material.py:
    exec(open('<project>/Scripts/import_scan_textures.py').read())
"""
import glob
import os
import unreal

SRC_DIR = os.environ.get('PH_SCAN_BAKED') or os.path.expanduser('~/Downloads/Ultimate_Male_Hand_Pack/_baked')
DST = '/Game/PianoHand/Textures/Scan'

eal = unreal.EditorAssetLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()

found = []
for kind in ('Color', 'Normal', 'Height'):
    for png in sorted(glob.glob(os.path.join(SRC_DIR, 'T_PH_Scan%s_*.png' % kind))):
        found.append((kind, os.path.splitext(os.path.basename(png))[0], png))

if not found:
    print('scan textures: none in', SRC_DIR, '- skipped (the material is built without the scan layer)')
else:
    if not eal.does_directory_exist(DST):
        eal.make_directory(DST)
    tasks = []
    for kind, name, png in found:
        t = unreal.AssetImportTask()
        t.set_editor_property('filename', png)
        t.set_editor_property('destination_path', DST)
        t.set_editor_property('destination_name', name)
        t.set_editor_property('automated', True)
        t.set_editor_property('replace_existing', True)
        t.set_editor_property('save', True)
        tasks.append(t)
    tools.import_asset_tasks(tasks)
    for kind, name, png in found:
        tex = unreal.load_asset(DST + '/' + name)
        if tex is None:
            print('import failed:', name)
            continue
        if kind == 'Normal':
            tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_NORMALMAP)
            tex.set_editor_property('srgb', False)
            tex.set_editor_property('flip_green_channel', False)
        elif kind == 'Height':
            # data for a compute shader: keep the 16 bits, and keep every mip resident (it is sampled at mip 0)
            tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_HDR)
            tex.set_editor_property('srgb', False)
            tex.set_editor_property('never_stream', True)
        else:
            tex.set_editor_property('compression_settings', unreal.TextureCompressionSettings.TC_DEFAULT)
            tex.set_editor_property('srgb', True)
        tex.set_editor_property('address_x', unreal.TextureAddress.TA_CLAMP)
        tex.set_editor_property('address_y', unreal.TextureAddress.TA_CLAMP)
        eal.save_loaded_asset(tex)
        print('%-26s %dx%d  %s' % (name, tex.blueprint_get_size_x(), tex.blueprint_get_size_y(), kind))
    print('scan textures ready:', DST)
