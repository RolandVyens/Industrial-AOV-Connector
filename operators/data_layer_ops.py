# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) Roland Vyens
"""DATA layer operators for Industrial AOV Connector."""

import bpy
from bpy.types import Operator

from ..handy_functions import extract_string_between_patterns
from ..core.node_builder import is_data_layer
from .data_setup import (
    configure_aovs, copy_layer, data_layer_name as _data_layer_name,
    disable_data_volumes, load_data_world, load_material, setup_layers,
)


def _prepare_world(operator):
    try:
        return load_data_world()
    except (RuntimeError, ValueError, OSError) as error:
        operator.report({"ERROR"}, str(error))
        return None


class IDS_OT_Make_DatalayerNew(Operator):
    bl_idname = "viewlayer.makedatalayernew"
    bl_label = "Brand New DATA Viewlayer"
    bl_description = "make a data exclusive viewlayer with all collections turned on, without any data passes"
    bl_options = {"REGISTER"}

    def execute(self, context):
        world = _prepare_world(self)
        if world is None:
            return {"CANCELLED"}
        bpy.ops.scene.view_layer_add(type="NEW")  # (type='NEW','COPY','EMPTY')
        newlayer = bpy.context.view_layer
        newlayer.name = "-_-exP_Dedicated_DATA"
        disable_data_volumes(newlayer, world)
        newlayer.cycles.denoising_store_passes = True
        self.report({"INFO"}, bpy.app.translations.pgettext("New DATA Layer Created"))

        return {"FINISHED"}


class IDS_OT_Make_DatalayerCopy(Operator):
    bl_idname = "viewlayer.makedatalayercopy"
    bl_label = "New DATA Viewlayer Based On Current Viewlayer"
    bl_description = "make a data exclusive viewlayer that copys current viewlayer settings and passes"
    bl_options = {"REGISTER"}

    def execute(self, context):
        world = _prepare_world(self)
        if world is None:
            return {"CANCELLED"}
        current_viewlayers = bpy.context.scene.view_layers[:]
        viewlayer_names = []
        for viewlayer in current_viewlayers:
            viewlayer_names.append(viewlayer.name)
        current_layer_name = bpy.context.view_layer.name
        if (
            extract_string_between_patterns(current_layer_name, "-_-exP_", "_DATA")
            not in viewlayer_names
            and current_layer_name != "-_-exP_Dedicated_DATA"
        ):
            newlayer = copy_layer(context.window, context.view_layer)
            newlayer.name = _data_layer_name(current_layer_name)
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Copy DATA Layer Created")
            )
        elif current_layer_name == "-_-exP_Dedicated_DATA":
            newlayer = copy_layer(context.window, context.view_layer)
            newlayer.name = "-_-exP_Dedicated_DATA"
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Copy DATA Layer Created")
            )
        elif (
            extract_string_between_patterns(current_layer_name, "-_-exP_", "_DATA")
            in viewlayer_names
            and current_layer_name != "-_-exP_Dedicated_DATA"
        ):
            newlayer = copy_layer(context.window, context.view_layer)
            newlayer.name = current_layer_name
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Copy DATA Layer Created")
            )

        disable_data_volumes(newlayer, world)
        return {"FINISHED"}


class IDS_OT_Make_DatalayerAll(Operator):
    bl_idname = "viewlayer.make_all_data_layers"
    bl_label = "Create DATA Layers for All View Layers"
    bl_description = "Copy each regular view layer to a DATA layer, skipping existing layers"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.window is not None and context.scene is not None and context.scene.is_editable

    def execute(self, context):
        layers = context.scene.view_layers
        window = context.window
        original = window.view_layer
        sources = [layer for layer in layers if not is_data_layer(layer.name)]
        created = []
        world = None
        translate = bpy.app.translations.pgettext
        try:
            for source in sources:
                target = _data_layer_name(source.name)
                if layers.get(target) is not None:
                    continue
                if world is None:
                    world = load_data_world()
                # Use Blender's native copy to carry over collection exclusions,
                # passes, light groups and per-layer render settings.
                copy = copy_layer(window, source)
                created.append(copy)
                copy.name = target
                if copy.name != target:
                    raise RuntimeError("Unexpected view layer name")
                disable_data_volumes(copy, world)
        except (RuntimeError, TypeError, ValueError, OSError) as error:
            window.view_layer = original
            for layer in reversed(created):
                layers.remove(layer)
            message = translate("Could not create DATA layer for {layer}").format(layer=source.name)
            self.report({"ERROR"}, f"{message} ({error})")
            return {"CANCELLED"}
        finally:
            if window.view_layer != original:
                window.view_layer = original

        message = translate("DATA layers created: {created}, already present: {skipped}")
        self.report({"INFO"}, message.format(created=len(created), skipped=len(sources) - len(created)))
        return {"FINISHED"}


class IDS_OT_Convert_DATALayer(Operator):
    bl_idname = "viewlayer.convertdatalayer"
    bl_label = "Convert To DATA Layer"
    bl_description = "Convert current viewlayer to DATA layer"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        newlayer = bpy.context.view_layer
        current_layer_name = bpy.context.view_layer.name
        if current_layer_name[:7] != "-_-exP_" and "_DATA" not in current_layer_name:
            world = _prepare_world(self)
            if world is None:
                return {"CANCELLED"}
            newlayer.name = "-_-exP_" + current_layer_name + "_DATA"
            disable_data_volumes(newlayer, world)
            self.report(
                {"INFO"},
                bpy.app.translations.pgettext(
                    "Current layer has been converted to DATA Layer"
                ),
            )
        else:
            self.report(
                {"INFO"}, bpy.app.translations.pgettext("Current layer is DATA Layer")
            )

        return {"FINISHED"}


class IDS_OT_Override_DATAMaTadv(Operator):
    bl_idname = "viewlayer.overridedatamat"
    bl_label = "Override And Create AOVs"
    bl_description = (
        "Override Layer material to selected type, then create necessary AOV for output"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        kind = context.scene.IDS_DataMatType
        context.view_layer.material_override = load_material(kind)
        configure_aovs(context.view_layer, kind)
        return {"FINISHED"}


class IDS_OT_Setup_DataLayers(Operator):
    bl_idname = "viewlayer.setup_data_layers"
    bl_label = "Setup All DATA Layers"
    bl_description = "Create or update matching DATA layers without building compositor nodes"
    bl_options = {"REGISTER", "UNDO"}

    current_only: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.window is not None and context.scene is not None and context.scene.is_editable

    @classmethod
    def description(cls, context, properties):
        if properties.current_only:
            return bpy.app.translations.pgettext("Set up only the current source and DATA pair")
        return bpy.app.translations.pgettext(cls.bl_description)

    def execute(self, context):
        return setup_layers(context, self.current_only, self.report)


class IDS_MT_Make_DatalayerMenu(bpy.types.Menu):
    bl_label = "Make DATA Exclusive Viewlayer"
    bl_idname = "VIEWLAYER_MT_Makedatalayer"

    def draw(self, context):
        layout = self.layout
        layout.operator(IDS_OT_Make_DatalayerAll.bl_idname)
        layout.operator(
            IDS_OT_Make_DatalayerCopy.bl_idname, text=IDS_OT_Make_DatalayerCopy.bl_label
        )
        layout.operator(
            IDS_OT_Make_DatalayerNew.bl_idname, text=IDS_OT_Make_DatalayerNew.bl_label
        )


class IDS_OT_Draw_DataMenu(Operator):
    bl_idname = "wm.drawdatalayermenu"
    bl_label = "Make A DATA Layer"
    bl_description = "make a data exclusive viewlayer. the addon recognize data layer by naming, and supports multiple data layers. this button is actually a modified 'add viewlayer' button"
    bl_options = {"REGISTER"}

    def execute(self, context):
        bpy.ops.wm.call_menu(name=IDS_MT_Make_DatalayerMenu.bl_idname)

        return {"FINISHED"}
