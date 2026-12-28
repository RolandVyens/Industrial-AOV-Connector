# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) Roland Vyens
"""Basic operators for Industrial AOV Connector."""

import bpy
import os
import shutil

from ..handy_functions import (
    BlenderCompat,
    CompositorHelper,
    DataLayerHelper,
    has_subfolder,
)
from ..renderpath_preset import TokenReplacer
from ..constants import TRASH_OUTPUT_FOLDER



class Compositor_OT_enable_use_nodes(bpy.types.Operator):
    bl_idname = "compositor.use_nodes"
    bl_label = "Use Nodes"
    bl_description = "Turn on use nodes"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        CompositorHelper.enable(bpy.context.scene)
        return {"FINISHED"}


def _static_hidden(item):
    # Viewport hiding does not affect renders. Animated objects may reappear.
    return item.hide_render and getattr(item, "animation_data", None) is None


def _instance_references(obj, visited_trees):
    """Conservatively follow possible render sources, including off-layer IDs."""
    if obj.instance_type == "COLLECTION" and obj.instance_collection:
        yield obj.instance_collection
    if obj.instance_type in {"FACES", "VERTS"}:
        yield from obj.children
    for system in obj.particle_systems:
        settings = system.settings
        if settings:
            yield settings.instance_object
            yield settings.instance_collection
    trees = []
    for mod in obj.modifiers:
        if mod.type == "NODES" and mod.node_group:
            trees.append(mod.node_group)
            inputs = getattr(getattr(mod, "properties", None), "inputs", None)
            for item in mod.node_group.interface.items_tree:
                if getattr(item, "socket_type", None) not in {"NodeSocketObject", "NodeSocketCollection"}:
                    continue
                if item.in_out != "INPUT":
                    continue
                if inputs is None:
                    yield mod.get(item.identifier)
                else:
                    prop = getattr(inputs, item.identifier, None)
                    yield getattr(prop, "value", None)
                yield getattr(item, "default_value", None)
    while trees:
        tree = trees.pop()
        if tree in visited_trees:
            continue
        visited_trees.add(tree)
        for node in tree.nodes:
            if node.type == "GROUP" and node.node_tree:
                trees.append(node.node_tree)
            # Standalone Object and Collection nodes store the ID directly.
            elif node.bl_idname == "GeometryNodeInputObject":
                yield node.object
            elif node.bl_idname == "GeometryNodeInputCollection":
                yield node.collection
            for socket in node.inputs:
                if socket.type in {"OBJECT", "COLLECTION"}:
                    yield getattr(socket, "default_value", None)


def unused_lightgroups(scene, layer):
    """Return groups with no potential render source in this ViewLayer."""
    used = set()
    world = getattr(layer, "world_override", None) or scene.world
    if world:
        used.add(world.lightgroup)

    # Walk every collection path. A multiply linked light can be excluded
    # through one parent and still contribute through another.
    branches = [layer.layer_collection]
    objects = set()
    background = scene.background_set
    while background:
        objects.update(background.objects)
        background = background.background_set
    while branches:
        branch = branches.pop()
        if branch.exclude or _static_hidden(branch.collection):
            continue
        branches.extend(branch.children)
        objects.update(obj for obj in branch.collection.objects if not _static_hidden(obj))

    visited_trees = set()
    visited_objects = set()
    visited_collections = set()
    while objects:
        obj = objects.pop()
        if obj in visited_objects:
            continue
        visited_objects.add(obj)
        for ref in _instance_references(obj, visited_trees):
            if isinstance(ref, bpy.types.Object):
                objects.add(ref)
            elif isinstance(ref, bpy.types.Collection) and ref not in visited_collections:
                visited_collections.add(ref)
                objects.update(ref.all_objects)

        group = obj.lightgroup or (obj.parent.lightgroup if obj.parent else "")
        if group:
            used.add(group)

    return [group.name for group in layer.lightgroups if group.name not in used]


def lightgroup_cleanup_plan(scene):
    """Freeze independent per-layer decisions before modifying any lists."""
    plan = {}
    for layer in scene.view_layers:
        if layer.lightgroups:
            names = unused_lightgroups(scene, layer)
            if names:
                plan[layer.name] = (layer.as_pointer(), names)
    return plan


_PREVIEW_ROWS = 14


def _clamp_preview_page(props, context):
    if props.page > props.page_count:
        props.page = props.page_count


class IDS_OT_Clean_Lightgroups(bpy.types.Operator):
    bl_idname = "viewlayer.iac_clean_lightgroups"
    bl_label = "Clean Light Groups in All View Layers"
    bl_description = "Check each view layer separately. Remove only unused list entries in this scene"
    bl_options = {"REGISTER", "UNDO"}

    page_count: bpy.props.IntProperty(min=1, default=1, options={"SKIP_SAVE", "HIDDEN"})
    page: bpy.props.IntProperty(
        name="Preview Page", min=1, default=1, options={"SKIP_SAVE", "HIDDEN"},
        update=_clamp_preview_page,
    )

    @classmethod
    def poll(cls, context):
        scene = context.scene
        return scene is not None and scene.is_editable and any(v.lightgroups for v in scene.view_layers)

    def invoke(self, context, event):
        self._preview = lightgroup_cleanup_plan(context.scene)
        if not self._preview:
            self.report({"INFO"}, bpy.app.translations.pgettext("No unused light groups found"))
            return {"CANCELLED"}
        # Limit dialog height even when a scene contains hundreds of groups.
        self._rows = []
        for layer, (_, names) in self._preview.items():
            line = ""
            for name in names:
                if line and len((line + ", " + name).encode("utf-8")) > 50:
                    self._rows.append((layer, line))
                    line = ""
                line = f"{line}, {name}" if line else name
            self._rows.append((layer, line))
        self.page_count = (len(self._rows) + _PREVIEW_ROWS - 1) // _PREVIEW_ROWS
        self.page = 1
        return context.window_manager.invoke_props_dialog(self, width=680)

    def draw(self, context):
        if not hasattr(self, "_preview"):
            return
        tr = bpy.app.translations.pgettext_iface
        count = sum(len(names) for _, names in self._preview.values())
        self.layout.label(text=tr("Remove {count} entries across {layers} view layers").format(
            count=count, layers=len(self._preview)), icon="RENDERLAYERS", translate=False)
        size = _PREVIEW_ROWS
        pages = self.page_count
        page = self.page
        if pages > 1:
            self.layout.prop(self, "page", text=tr("Preview page (1–{pages})").format(pages=pages),
                             translate=False)
        box = self.layout.box().column(align=True)
        for layer, names in self._rows[(page - 1) * size:page * size]:
            row = box.split(factor=0.32)
            row.label(text=layer, translate=False)
            row.label(text=names, translate=False)
        self.layout.label(text="Object and world assignments will be kept", icon="INFO")

    def execute(self, context):
        scene = context.scene
        tr = bpy.app.translations.pgettext
        plan = lightgroup_cleanup_plan(scene)
        if hasattr(self, "_preview") and plan != self._preview:
            self.report({"WARNING"}, tr("Light groups changed. Preview again"))
            return {"CANCELLED"}
        if not plan:
            self.report({"INFO"}, tr("No unused light groups found"))
            return {"CANCELLED"}
        removed = 0
        for layer_name, (_, names) in plan.items():
            layer = scene.view_layers[layer_name]
            for name in names:
                layer.lightgroups.remove(layer.lightgroups[name])
            removed += len(names)
            layer.update_render_passes()
        scene.update_tag()
        self.report({"INFO"}, tr("Removed {count} entries across {layers} view layers").format(
            count=removed, layers=len(plan)))
        return {"FINISHED"}


class IDS_OT_Turn_Denoise(bpy.types.Operator):
    bl_idname = "rendering.use_denoise_passes"
    bl_label = "Turn On Denoise For All Layers"
    bl_description = "Turn on denoise for all viewlayers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        if bpy.context.scene.render.engine == "CYCLES":
            for viewlayer in bpy.context.scene.view_layers:
                viewlayer.cycles.denoising_store_passes = True

        return {"FINISHED"}


class IDS_OT_CloudMode(bpy.types.Operator):
    bl_idname = "compositor.cloudmodeids"
    bl_label = "Renderfarm Prepare"
    bl_description = "Toggle: Replace naming presets for render farm / Restore original paths"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        replacer = TokenReplacer()
        if context.scene.IDS_CloudModeActive:
            replacer.restore()
            context.scene.IDS_CloudModeActive = False
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Restored all naming presets")
            )
        else:
            replacer.replace()
            context.scene.IDS_CloudModeActive = True
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Pre-replaced all naming presets")
            )

        return {"FINISHED"}


class IDS_OT_Delete_Trash(bpy.types.Operator):
    bl_idname = "render.delete_trashoutput"
    bl_label = "Delete Useless Default Renders"
    bl_description = "Delete the folder called 'trash_output' which contains the default render of blender, safe to perform because valid output paths generated by the addon will always locate out of the 'trash_output' folder"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        preferences = bpy.context.preferences
        addon_prefs = preferences.addons[BlenderCompat.addon_package].preferences

        return addon_prefs.Show_QuickDel

    def execute(self, context):
        current_render_path = bpy.context.scene.render.filepath
        trash_folder_pattern = f"{TRASH_OUTPUT_FOLDER}\\\\"
        if (
            trash_folder_pattern in current_render_path
            and os.path.exists(current_render_path)
            and has_subfolder(current_render_path) is False
        ):
            shutil.rmtree(current_render_path)
            self.report({"INFO"}, bpy.app.translations.pgettext("Deleted"))
        elif (
            trash_folder_pattern in current_render_path
            and os.path.exists(current_render_path)
            and has_subfolder(current_render_path) is True
        ):
            self.report(
                {"WARNING"},
                "Danger file detected, interrupted",
            )
        else:
            self.report(
                {"INFO"},
                bpy.app.translations.pgettext("There is no trash_output folder"),
            )

        return {"FINISHED"}


class IDS_OT_Set_Material_AOV(bpy.types.Operator):
    bl_idname = "scene.setmaterialaov"
    bl_label = "Auto Set Shader AOV"
    bl_description = "Auto gather and set shader AOV for all viewlayers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        DataLayerHelper.auto_set_aov()

        return {"FINISHED"}
