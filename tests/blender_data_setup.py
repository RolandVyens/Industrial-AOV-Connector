# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --factory-startup --python-exit-code 1 -P this_file -- addon_dir."""
import importlib
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy

root = Path(sys.argv[-1]).resolve()
sys.path.insert(0, str(root.parent))
addon = addon_utils.enable(root.name, default_set=True)
assert addon and addon.bl_info["version"] >= (6, 0, 0)
setup = importlib.import_module(root.name + ".operators.data_setup")
ctx = bpy.context
scene = ctx.scene
scene.render.engine = "CYCLES"
scene.IDS_AdvMode = scene.IDS_UseDATALayer = True
scene.IDS_SetupSampleCount = 17
scene.IDS_ArtDepth = False
layers = scene.view_layers
fg = ctx.view_layer
fg.name = "fg"
fg.samples = 64
fg.use_pass_normal = fg.use_pass_diffuse_direct = True
fg.use_pass_cryptomatte_object = True
fg.cycles.denoising_store_passes = True
fg.lightgroups.add(name="key")
fg.aovs.add().name = "keep"
bg = layers.new("bg")
other = layers.new("-_-exP_Dedicated_DATA")
other.samples = 73
nested = bpy.data.collections.new("Nested")
fg.layer_collection.children[0].collection.children.link(nested)
op = bpy.ops.viewlayer.setup_data_layers
assert op(current_only=True) == {"FINISHED"}
assert len(layers) == 4 and ctx.view_layer == fg
d = layers["-_-exP_fg_DATA"]
assert d.samples == 17 and fg.samples == 64
assert fg.use_pass_diffuse_direct and not d.use_pass_diffuse_direct and d.use_pass_normal
assert fg.cycles.denoising_store_passes and not d.cycles.denoising_store_passes
assert len(fg.lightgroups) == 1 and not d.lightgroups
assert fg.material_override is None and d.material_override.name == "PositionDepth_AA--exP"
assert set(d.aovs.keys()) == {"Pref", "Depth_AA$$aoP", "Position_AA$$aoP", "keep"}
assert list(fg.aovs.keys()) == ["keep"] and other.samples == 73
assert not bg.get(setup.SOURCE_ID)
ctx.window.view_layer = d
fg.layer_collection.children[0].children[0].exclude = True
scene.IDS_SepCryptO = scene.IDS_UseAdvCrypto = True
for kind, (mat, wanted) in setup.MATERIALS.items():
    scene.IDS_DataMatType = kind
    assert op(current_only=True) == {"FINISHED"}
    assert d.material_override.name == mat and ctx.view_layer == d
    assert set(d.aovs.keys()) == {"Pref", "keep", *wanted}
    assert not d.use_pass_cryptomatte_object and fg.use_pass_cryptomatte_object
    assert d.layer_collection.children[0].children[0].exclude
assert len(layers) == 4
d.IDS_DataLocked = True
d.samples = 91
assert op(current_only=True) == {"CANCELLED"}
assert op() == {"FINISHED"}
assert len(layers) == 5 and d.samples == 91 and ctx.view_layer == d
bgdata = layers["-_-exP_bg_DATA"]
bgdata.samples = 22
d.IDS_DataLocked = False
fg.name = "renamed"
scene.IDS_UseAdvCrypto = False
scene.IDS_SetupSampleCount = 13
assert op(current_only=True) == {"FINISHED"}
assert d.samples == 13 and d.name == "-_-exP_renamed_DATA" and d.use_pass_cryptomatte_object
assert bgdata.samples == 22 and other.samples == 73
ctx.window.view_layer = other
assert op(current_only=True) == {"CANCELLED"}
assert ctx.view_layer == other
for attr in ("Material", "AOVs", "Collections", "Optimize", "Samples"):
    setattr(scene, "IDS_Setup" + attr, False)
scene.IDS_DataMatType = "Pure Diffuse Material"
d.use_pass_diffuse_direct = True
fg.layer_collection.children[0].children[0].exclude = False
assert op() == {"FINISHED"}
assert len(layers) == 5 and d.use_pass_diffuse_direct and bgdata.samples == 22
assert d.layer_collection.children[0].children[0].exclude
assert d.material_override.name == "PositionDepth_AA--exP" and "Depth_AA$$aoP" in d.aovs
assert not bpy.data.node_groups.get("Compositing")
with tempfile.TemporaryDirectory() as temp:
    path = str(Path(temp) / "layers.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    layers = ctx.scene.view_layers
    ctx.window.view_layer = layers["renamed"]
    ctx.view_layer.name = "长" * 20
    assert op(current_only=True) == {"CANCELLED"}
    ctx.window.view_layer = layers["-_-exP_renamed_DATA"]
    assert op(current_only=True) == {"FINISHED"}
    assert len(layers) == 5 and setup.data_layer_name("长" * 20) in layers
    dedicated = layers.new("Dedicated")
    ctx.window.view_layer = dedicated
    assert op(current_only=True) == {"FINISHED"}
    assert layers["-_-exP_Dedicated_DATA"].samples == 73
    assert setup.data_layer_name("Dedicated") != "-_-exP_Dedicated_DATA"
    legacy = layers.new("-_-exP_legacy_DATA")
    legacy.samples = 78
    ctx.window.view_layer = layers.new("legacy")
    ctx.scene.IDS_SetupSamples = True
    assert op(current_only=True) == {"CANCELLED"} and legacy.samples == 78
    legacy.IDS_DataLocked = False
    assert op(current_only=True) == {"FINISHED"} and legacy.samples == 13
    assert bpy.ops.scene.view_layer_add(type="COPY") == {"FINISHED"}
    ctx.view_layer.name = "replacement"
    layers.remove(layers["legacy"])
    legacy.samples = 89
    assert op(current_only=True) == {"CANCELLED"} and legacy.samples == 89
print("PASS manual DATA All/Current, locks, material/AOV modes, isolation, rename and reload")
