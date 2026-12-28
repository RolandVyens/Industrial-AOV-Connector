# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify connector nodes independently of Blender's display name limits."""

from collections import defaultdict

from ..constants import (
    LABEL_SUFFIX_ALL, LABEL_SUFFIX_CRYPTO, LABEL_SUFFIX_DATA, LABEL_SUFFIX_DEEP,
    LABEL_SUFFIX_RGBA, OUTPUT_SUFFIX_ALL, OUTPUT_SUFFIX_CRYPTO, OUTPUT_SUFFIX_DATA,
    OUTPUT_SUFFIX_DEEP, OUTPUT_SUFFIX_RGBA,
)
from ..handy_functions import CompositorHelper

_OUTPUT_LABELS = {
    OUTPUT_SUFFIX_ALL: LABEL_SUFFIX_ALL,
    OUTPUT_SUFFIX_CRYPTO: LABEL_SUFFIX_CRYPTO,
    OUTPUT_SUFFIX_DATA: LABEL_SUFFIX_DATA,
    OUTPUT_SUFFIX_DEEP: LABEL_SUFFIX_DEEP,
    OUTPUT_SUFFIX_RGBA: LABEL_SUFFIX_RGBA,
}
_LEGACY_SUFFIXES = {
    "DENOISE": ("_DN", "_Dn"),
    "SEPARATE_XYZ": ("_BREAK", "_Break"),
    "SEPXYZ": ("_BREAK", "_Break"),
    "COMBINE_XYZ": ("_COMBINE", "_Combine"),
    "COMBXYZ": ("_COMBINE", "_Combine"),
    "MATH": ("_INVERT", "_Inv"),
    "SEPARATE_COLOR": ("_VECTORIN", "_VectorIn"),
    "COMBINE_COLOR": ("_VECTOROUT", "_VectorOut"),
    "NORMALIZE": ("_Normalize", "_Normalize"),
}


def identity(node):
    """Read saved ownership, with a conservative fallback for pre-tag projects."""
    if node.type == "R_LAYERS":
        return node.layer, "render"
    if "_iac_layer" in node and "_iac_role" in node:
        return node["_iac_layer"], node["_iac_role"]
    layer, sep, _ = node.name.partition("--")
    if not sep or not node.label:
        return None, None
    # A layer itself may contain "--". Check all possible boundaries.
    while True:
        prefix = layer + "_"
        if node.label.startswith(prefix):
            label = node.label[len(prefix):]
            role = None
            if node.type == "OUTPUT_FILE":
                role = next((k for k, v in _OUTPUT_LABELS.items() if v == label), None)
            elif node.type == "MATH" and label == "Depth_AA_Re":
                role = label
            elif node.type in _LEGACY_SUFFIXES:
                suffix, replacement = _LEGACY_SUFFIXES[node.type]
                if label.endswith(suffix):
                    role = label[:-len(suffix)] + replacement
            if role:
                expected = layer + "--" + role
                truncated = expected.encode("utf8")[:63].decode("utf8", "ignore")
                if node.name in (expected, truncated):
                    return layer, role
        end = node.name.find("--", len(layer) + 2)
        if end < 0:
            return None, None
        layer = node.name[:end]


def output_slot_name(name, old_naming):
    """Apply the same Nuke aliases when creating and reusing file slots."""
    if name != "Deep_From_Image_z":
        name = name.replace("Image", "rgba")
    name = name.replace("Combined", "RGBA").replace("$$aoP", "")
    if not old_naming:
        name = name.replace("Position", "Pworld")
        if name != "Artistic_Depth":
            name = name.replace("Depth", "z")
        name = name.replace("Denoising z", "Artistic_Depth")
    return name


class NodeRegistry:
    """One index per build. Only layer and role strings persist on generated nodes."""

    def __init__(self, tree):
        self.tree = tree
        self.layers = defaultdict(dict)
        self.reused = set()
        for node in tree.nodes:
            layer, role = identity(node)
            if layer is not None:
                self.layers[layer].setdefault(role, node)

    def ensure(self, layer, role, node_id):
        node = self.layers[layer].get(role)
        if node is None or node.bl_idname != node_id:
            node = self.tree.nodes.new(node_id)
            node.name = f"{layer}--{role}"
            self.layers[layer][role] = node
        else:
            self.reused.add(node)
        node["_iac_layer"] = layer
        node["_iac_role"] = role
        return node

    def set_output_path(self, node, path):
        if node not in self.reused:
            CompositorHelper.set_output_path(node, path)

    def add_slot(self, node, name):
        if node in self.reused:
            if name in node.inputs:
                return
            # Cook renames sockets after wiring. Restore their source names
            # temporarily without clearing user-added sockets or their links.
            for old_naming in (False, True):
                alias = output_slot_name(name, old_naming)
                if alias in node.inputs:
                    for slot in CompositorHelper.get_slots(node):
                        if slot.name == alias:
                            slot.name = name
                            return
        CompositorHelper.add_slot(node, name)
