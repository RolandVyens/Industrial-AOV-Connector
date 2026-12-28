# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender -b --factory-startup --python-exit-code 1 -P this_file -- addon_dir."""
from pathlib import Path
import importlib
import sys

import addon_utils
import bpy

root = Path(sys.argv[-1]).resolve()
sys.path.insert(0, str(root.parent))
assert addon_utils.enable(root.name, default_set=True)
ops = importlib.import_module(root.name + ".operators.basic_ops")
scene = bpy.context.scene
layer = bpy.context.view_layer
other = scene.view_layers.new("Other")
world = scene.world
world.lightgroup = "sky"
bpy.data.objects["Cube"].lightgroup = "mesh"
bpy.data.objects["Light"].lightgroup = "key"


def light(name, collection):
    obj = bpy.data.objects.new(name, bpy.data.lights.new(name, "POINT"))
    obj.data.energy = 10
    obj.lightgroup = name
    collection.objects.link(obj)
    return obj


def branch(name):
    col = bpy.data.collections.new(name)
    scene.collection.children.link(col)
    return col


omitted = branch("omitted")
light("excluded", omitted)
multi = light("multi", omitted)
scene.collection.objects.link(multi)
layer.layer_collection.children[omitted.name].exclude = True
hidden = branch("hidden")
light("hidden", hidden)
hidden.hide_render = True
light("viewport", scene.collection).hide_viewport = True
light("off", scene.collection).hide_render = True
light("zero", scene.collection).data.energy = 0
light("black", scene.collection).data.color = (0, 0, 0)
animated = light("animated", scene.collection)
animated.data.energy = 0
animated.data.keyframe_insert(data_path="energy", frame=1)
animated.data.energy = 5
animated.data.keyframe_insert(data_path="energy", frame=10)
scene.frame_set(1)
instance = bpy.data.objects.new("instance", None)
instance.instance_type = "COLLECTION"
instance.instance_collection = bpy.data.collections.new("detached")
light("instance light", instance.instance_collection)
scene.collection.objects.link(instance)
cube = bpy.data.objects["Cube"]
group = bpy.data.node_groups.new("instances", "GeometryNodeTree")
group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
group.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
sock = group.interface.new_socket(name="source", in_out="INPUT", socket_type="NodeSocketObject")
group_input = group.nodes.new("NodeGroupInput")
group_output = group.nodes.new("NodeGroupOutput")
info = group.nodes.new("GeometryNodeObjectInfo")
info.inputs["As Instance"].default_value = True
group.links.new(group_input.outputs["source"], info.inputs["Object"])
join = group.nodes.new("GeometryNodeJoinGeometry")
group.links.new(info.outputs["Geometry"], join.inputs[0])
group.links.new(join.outputs[0], group_output.inputs["Geometry"])
mod = cube.modifiers.new(name="test", type="NODES")
mod.node_group = group
via_nodes = light("gn", omitted)
if hasattr(getattr(mod, "properties", None), "inputs"):
    getattr(mod.properties.inputs, sock.identifier).value = via_nodes
else:
    mod[sock.identifier] = via_nodes

for kind in ("Object", "Collection"):
    remote = bpy.data.collections.new("remote" + kind)
    lamp = light(kind, remote)
    source = group.nodes.new("GeometryNodeInput" + kind)
    if kind == "Object":
        source.object = lamp
    else:
        source.collection = remote
    instance_info = group.nodes.new("GeometryNode" + kind + "Info")
    if kind == "Object":
        instance_info.inputs["As Instance"].default_value = True
    group.links.new(source.outputs[0], instance_info.inputs[0])
    group.links.new(instance_info.outputs[0], join.inputs[0])

keep = {"sky", "mesh", "key", "multi", "viewport", "animated", "instance light", "gn", "zero", "black",
        "Object", "Collection"}
remove = {"off", "excluded", "hidden", "empty"}
for name in sorted(keep | remove):
    layer.lightgroups.add(name=name)
    other.lightgroups.add(name=name)
if hasattr(layer, "world_override"):
    layer.world_override = bpy.data.worlds.new("local")
    layer.world_override.lightgroup = "empty"
    assert set(ops.unused_lightgroups(scene, layer)) == (remove - {"empty"}) | {"sky"}
    keep, remove = (keep - {"sky"}) | {"empty"}, (remove - {"empty"}) | {"sky"}
other.use = False
untouched = bpy.data.scenes.new("Unrelated")
untouched.view_layers[0].lightgroups.add(name="off")
active = scene.view_layers.new("No groups")
bpy.context.window.view_layer = active
members = [(obj, obj.lightgroup) for obj in bpy.data.objects]
assert set(ops.unused_lightgroups(scene, layer)) == remove, ops.unused_lightgroups(scene, layer)
assert bpy.ops.viewlayer.iac_clean_lightgroups() == {"FINISHED"}
assert set(layer.lightgroups.keys()) == keep
assert set(other.lightgroups.keys()) == (keep | remove) - {"empty", "off", "hidden"}
assert bpy.context.view_layer == active
assert list(untouched.view_layers[0].lightgroups.keys()) == ["off"]
assert all(o.lightgroup == group for o, group in members) and world.lightgroup == "sky"
assert bpy.ops.viewlayer.iac_clean_lightgroups() == {"CANCELLED"}
print("PASS all layers, disabled layer, different memberships, active layer, unrelated scene and assignments")

props = bpy.context.window_manager.operator_properties_last("viewlayer.iac_clean_lightgroups")
props.page_count = 3
for requested, expected in ((2, 2), (999, 3), (0, 1)):
    props.page = requested
    assert props.page == expected, (requested, props.page)
print("PASS preview page bounds")
