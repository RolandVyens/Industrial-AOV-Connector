# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in Blender with -b --factory-startup --python-exit-code 1 -P this_file -- addon_dir."""
import importlib
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy

root = Path(sys.argv[-1]).resolve()
sys.path.insert(0, str(root.parent))
assert addon_utils.enable(root.name, default_set=True)
m = importlib.import_module(root.name + ".core.node_builder")
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.render.filepath = "//tmp/"
m.CompositorHelper.enable(scene)
scene.IDS_AdvMode = False
scene.IDS_ConfIg = "OPTION1"
scene.IDS_UsedN = True
scene.IDS_DelNodE = False
layer = bpy.context.view_layer
layer.name = "shot--" + "x" * 52
layer.use_pass_diffuse_direct = True
layer.use_pass_diffuse_indirect = True
layer.use_pass_normal = True
layer.use_pass_position = True
layer.use_pass_vector = True
layer.cycles.denoising_store_passes = True
layer.lightgroups.add(name="key--left")
owner = layer.name
tree = m.CompositorHelper.get_node_tree(scene)
user = tree.nodes.new("CompositorNodeOutputFile")
user.name = owner + "--own"
other = scene.view_layers.new("other")
other.cycles.denoising_store_passes = True
other.use_pass_diffuse_direct = True


def cook(current=False):
    connector = m.NodeConnector()
    if current:
        connector.connect_current()
    else:
        connector.connect_all()
    arranger = m.NodeArranger()
    arranger.arrange_viewlayers()
    arranger.arrange_outputs()
    arranger.arrange_denoise()
    arranger.arrange_math()
    arranger.rename_outputs()
    nodes = m.NodeRegistry(tree).layers[owner]
    output = nodes[m.OUTPUT_SUFFIX_RGBA]
    assert output.width == 420
    assert any("--left" in key for key in nodes), list(nodes)
    for key, node in nodes.items():
        if node.type == "DENOISE":
            assert node.width == 260
            assert node.inputs["Image"].links[0].from_socket.name == key[:-3]
            assert node.outputs["Image"].links[0].to_node == output
        if node.type == "OUTPUT_FILE":
            assert all(i.is_linked for i in node.inputs if i.name), list(node.inputs.keys())
    return nodes


nodes = cook()
dn_role = "Diffuse Direct_Dn" if "Diffuse Direct_Dn" in nodes else "DiffDir_Dn"
dn = nodes[dn_role]
dn.mute = True
dn.label = 'custom settings'
dn.name = "custom denoiser"
output = nodes[m.OUTPUT_SUFFIX_RGBA]
output.name = "custom output"
total = len(tree.nodes)
slots = list(output.inputs.keys())
foreign = m.NodeRegistry(tree).layers["other"][dn_role]
for key in ("_iac_layer", "_iac_role"):
    del foreign[key]  # Simulate an untagged legacy node.
foreign.mute = True
assert cook()[dn_role] == dn
assert len(tree.nodes) == total
assert list(output.inputs.keys()) == slots
assert foreign["_iac_layer"] == "other" and foreign.mute
assert cook(current=True)[dn_role] == dn
assert dn.mute and dn.label == "custom settings" and foreign.mute and user.name in tree.nodes
assert len(tree.nodes) == total
print("PASS repeated cook, legacy reuse, layer update, layout and user nodes")
with tempfile.TemporaryDirectory() as temp:
    path = str(Path(temp) / "registry.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    tree = m.CompositorHelper.get_node_tree(bpy.context.scene)
    assert cook()[dn_role].mute and len(tree.nodes) == total
    print("PASS saved ownership and mute")
