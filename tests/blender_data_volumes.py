# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --factory-startup --python-exit-code 1 -P this_file -- addon_dir."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import addon_utils
import bpy

root = Path(sys.argv[-1]).resolve()
sys.path.insert(0, str(root.parent))
assert addon_utils.enable(root.name, default_set=True)
ctx = bpy.context
scene = ctx.scene
scene.render.engine = "CYCLES"
scene.IDS_AdvMode = scene.IDS_UseDATALayer = True
scene.IDS_SetupOptimize = False
layers = scene.view_layers
base = ctx.view_layer
base.name = "hero"
base.use_volumes = True
base.cycles.use_pass_volume_direct = True
base.cycles.use_pass_volume_indirect = True
world = scene.world
world.lightgroup = "sky"
world.name = "World--exP"  # Simulate a user-owned name collision.
tree = world.node_tree
out = next(n for n in tree.nodes if n.type == "OUTPUT_WORLD")
scatter = tree.nodes.new("ShaderNodeVolumeScatter")
tree.links.new(scatter.outputs[0], out.inputs["Volume"])
override = world.copy()
override.lightgroup = "other"
base.world_override = override
layers.new("a")
layers.new("b")
op = bpy.ops.viewlayer.setup_data_layers
assert op() == {"FINISHED"}
d = layers["-_-exP_hero_DATA"]
a = layers["-_-exP_a_DATA"]
b = layers["-_-exP_b_DATA"]


def linked(w, socket):
    return next(n for n in w.node_tree.nodes if n.type == "OUTPUT_WORLD").inputs[socket].is_linked


def check(v):
    assert not v.use_volumes and not v.cycles.use_pass_volume_direct
    assert not v.cycles.use_pass_volume_indirect
    assert v.world_override not in (world, override, None)
    assert not linked(v.world_override, "Volume") and linked(v.world_override, "Surface")


for layer in (d, a, b):
    check(layer)
assert a.world_override == b.world_override == d.world_override
blank = d.world_override
assert blank["_iac_blank_world"] == 1 and not blank.lightgroup
bg = next(n for n in blank.node_tree.nodes if n.type == "BACKGROUND")
assert not any(bg.inputs["Color"].default_value[:3]) and bg.inputs["Strength"].default_value == 0
assert world.lightgroup == "sky" and override.lightgroup == "other"
assert base.use_volumes and base.cycles.use_pass_volume_direct and base.cycles.use_pass_volume_indirect
assert scene.world == world and base.world_override == override
assert linked(world, "Volume") and linked(override, "Volume")
count = len(bpy.data.worlds)
d.use_volumes = True
a.use_volumes = True
assert op(current_only=True) == {"FINISHED"}
assert a.use_volumes and not d.use_volumes
assert op() == {"FINISHED"}
check(d)
assert not a.use_volumes and len(bpy.data.worlds) == count
assert ctx.view_layer == base
assert bpy.ops.viewlayer.makedatalayernew() == {"FINISHED"}
check(ctx.view_layer)
ctx.window.view_layer = base
assert bpy.ops.viewlayer.makedatalayercopy() == {"FINISHED"}
check(ctx.view_layer)
ctx.window.view_layer = layers.new("convert")
assert bpy.ops.viewlayer.convertdatalayer() == {"FINISHED"}
check(ctx.view_layer)
assert override.users == 1 and base.world_override == override
print("PASS DATA volumes, world isolation, shared blank preset, repeated setup, legacy creation")

# A marked preset can look black on the current frame and light up later.
for frame, value in ((10, 1.0), (1, 0.0)):
    for socket, setting in ((bg.inputs["Strength"], value), (bg.inputs["Color"], (value,) * 3 + (1,))):
        socket.default_value = setting
        socket.keyframe_insert("default_value", frame=frame)
scene.frame_set(1)
assert op() == {"FINISHED"}
fresh = d.world_override
assert fresh != blank and fresh == a.world_override
scene.frame_set(10)
assert bg.inputs["Strength"].default_value == 1
assert next(n for n in fresh.node_tree.nodes if n.type == "BACKGROUND").inputs["Strength"].default_value == 0
if bpy.app.version < (5, 0, 0):
    fresh.use_nodes = False
    fresh.color = (1, 1, 1)
    assert op() == {"FINISHED"}
    assert d.world_override != fresh and d.world_override.use_nodes
print("PASS animated and disabled World presets")

# Native COPY can share a World without adding a user. Exercise both paths
# with a preset already loaded, so no unrelated material append repairs it.
scene.IDS_SetupMaterial = False
count = len(bpy.data.worlds)
for name in ("native", "convert_native"):
    source = layers.new(name)
    ctx.window.view_layer = source
    original = bpy.data.worlds.new(name)
    source.world_override = original
    assert bpy.ops.scene.view_layer_add(type="COPY") == {"FINISHED"}
    target = ctx.view_layer
    if name == "native":
        target.name = "-_-exP_native_DATA"
        assert op(current_only=True) == {"FINISHED"}
    else:
        assert bpy.ops.viewlayer.convertdatalayer() == {"FINISHED"}
    assert original.users == 1 and source.world_override == original
    assert target.world_override == d.world_override
assert len(bpy.data.worlds) == count + 2
with TemporaryDirectory() as directory:
    path = str(Path(directory) / "world.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    for name in ("native", "convert_native"):
        assert bpy.context.scene.view_layers[name].world_override == bpy.data.worlds[name]
print("PASS native COPY source World overrides survive save and reopen")
