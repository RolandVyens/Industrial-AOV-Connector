# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with Blender -b --factory-startup --python-exit-code 1 -P this_file -- addon_dir."""
import importlib
from pathlib import Path
import sys

import addon_utils
import bpy

root = Path(sys.argv[-1]).resolve()
sys.path.insert(0, str(root.parent))
assert addon_utils.enable(root.name, default_set=True)
ops = importlib.import_module(root.name + ".operators.data_layer_ops")
ctx = bpy.context
layers = ctx.scene.view_layers
base = ctx.view_layer
base.name = "fg"
base.use_pass_normal = True
base.samples = 11
base.lightgroups.add(name="key")
base.aovs.add().name = "mask"
base.layer_collection.children[0].exclude = True
bg = layers.new("bg")
bg.use = False
bg.samples = 22
bg.use_pass_position = True
layers.new("existing")
existing = layers.new("-_-exP_existing_DATA")
existing.samples = 33
dedicated = layers.new("-_-exP_Dedicated_DATA")
first = layers.new("长" * 20 + "A")
second = layers.new("长" * 20 + "B")
ctx.window.view_layer = dedicated
count = len(layers)
assert bpy.ops.viewlayer.make_all_data_layers() == {"FINISHED"}
assert len(layers) == count + 4 and ctx.window.view_layer == dedicated
fg_data = layers["-_-exP_fg_DATA"]
bg_data = layers["-_-exP_bg_DATA"]
assert fg_data.samples == 11 and fg_data.use_pass_normal
assert fg_data.layer_collection.children[0].exclude
assert "mask" in fg_data.aovs and "key" in fg_data.lightgroups
assert bg_data.samples == 22 and bg_data.use_pass_position
assert not bg_data.layer_collection.children[0].exclude
assert existing.samples == 33 and not bg.use
names = {ops._data_layer_name(v.name) for v in (first, second)}
assert len(names) == 2 and all(n.endswith("_DATA") and n in layers for n in names)
fg_data.samples = 55
ctx.window.view_layer = bg
assert bpy.ops.viewlayer.make_all_data_layers() == {"FINISHED"}
assert len(layers) == count + 4 and fg_data.samples == 55
assert ctx.window.view_layer == bg and base.samples == 11
print("PASS batch copy, exclusions, passes, existing layers, long names and idempotence", bg_data.use)
