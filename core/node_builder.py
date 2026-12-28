# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) Roland Vyens
"""Node building functions for Industrial AOV Connector.

This module contains all functions for creating, connecting, and arranging
compositor nodes.
"""

from collections import defaultdict

import bpy

from .node_registry import NodeRegistry, identity, output_slot_name
from ..sort_passes import PassSorter
from ..handy_functions import (
    BlenderCompat,
    CompositorHelper,
    arrange_list,
    sorting_data,
)
from ..path_modify_v2 import PathManager
from ..constants import (
    NODE_LOCATION_DENOISE,
    NODE_LOCATION_BREAK,
    NODE_LOCATION_COMBINE,
    NODE_LOCATION_INVERT,
    NODE_LOCATION_OUTPUT,
    NODE_LOCATION_NORMALIZE,
    NODE_LOCATION_VECTOR_IN,
    NODE_LOCATION_VECTOR_OUT,
    EXR_CODEC_DEFAULT,
    EXR_COLOR_DEPTH_RGBA,
    EXR_COLOR_DEPTH_DATA,
    DENOISE_EXCLUDE_PASSES,
    DATA_LAYER_PREFIX,
    DATA_LAYER_SUFFIX,
    OUTPUT_SUFFIX_RGBA,
    OUTPUT_SUFFIX_DATA,
    OUTPUT_SUFFIX_CRYPTO,
    OUTPUT_SUFFIX_ALL,
    OUTPUT_SUFFIX_DEEP,
    LABEL_SUFFIX_RGBA,
    LABEL_SUFFIX_DATA,
    LABEL_SUFFIX_CRYPTO,
    LABEL_SUFFIX_ALL,
    LABEL_SUFFIX_DEEP,
    DEEP_OUTPUT_X_OFFSET,
    AOV_CATEGORY_POSITION,
    AOV_CATEGORY_NORMAL,
)


def get_addon_prefs():
    preferences = bpy.context.preferences
    return preferences.addons[BlenderCompat.addon_package].preferences


# =============================================================================
# Helper Functions (Refactored to reduce duplicate code)
# =============================================================================

def is_data_layer(layer_name: str) -> bool:
    """Check if a view layer is a DATA/export layer.
    
    Args:
        layer_name: Name of the view layer to check
        
    Returns:
        bool: True if layer starts with DATA_LAYER_PREFIX or contains DATA_LAYER_SUFFIX
    """
    return layer_name.startswith(DATA_LAYER_PREFIX) or DATA_LAYER_SUFFIX in layer_name


def supports_viewlayer_deep_toggle() -> bool:
    """Return True when the custom Blender branch exposes ViewLayer.use_deep."""
    return "use_deep" in bpy.types.ViewLayer.bl_rna.properties


def supports_multilayer_output_media_type() -> bool:
    """Return True when File Output EXRs are controlled by media_type."""
    media_type_prop = bpy.types.ImageFormatSettings.bl_rna.properties.get("media_type")
    if not media_type_prop:
        return False
    file_format_prop = bpy.types.ImageFormatSettings.bl_rna.properties.get("file_format")
    if not file_format_prop:
        return False
    enum_ids = {item.identifier for item in file_format_prop.enum_items}
    return "OPEN_EXR_MULTILAYER" not in enum_ids


def supports_deep_output() -> bool:
    """Require native per-layer Deep support, never a saved scene property."""
    if not supports_viewlayer_deep_toggle():
        return False
    if supports_multilayer_output_media_type():
        return True
    file_format_prop = bpy.types.ImageFormatSettings.bl_rna.properties.get("file_format")
    return bool(file_format_prop and any(
        item.identifier == "DEEP_EXR" for item in file_format_prop.enum_items
    ))


def is_deep_enabled(scene, view_layer_name: str) -> bool:
    """Silently skip Deep on unsupported builds, including saved legacy intent."""
    if not supports_deep_output():
        return False
    view_layer = scene.view_layers.get(view_layer_name)
    return bool(view_layer and getattr(view_layer, "use_deep", False))


def configure_deep_output_node(node):
    """Apply branch-specific settings for the deep output File Output node."""
    if hasattr(node.format, "exr_codec"):
        node.format.exr_codec = "ZIPS"
    node.format.color_depth = "16"

    if supports_multilayer_output_media_type():
        if hasattr(node.format, "media_type"):
            node.format.media_type = "MULTI_LAYER_IMAGE"
        return

    if hasattr(node.format, "media_type"):
        node.format.media_type = "IMAGE"
    node.format.file_format = "DEEP_EXR"


def get_material_aovs():
    """Collect all material AOVs from all scenes/layers."""
    material_aovs = set()
    for scene in bpy.data.scenes:
        for layer in scene.view_layers:
            for aov in layer.aovs:
                material_aovs.add(aov.name)
    return material_aovs


def should_create_denoise_node(socket, material_aovs, denoise_col=False):
    """Determine if a socket needs a denoise node.
    
    Args:
        socket: The pass/socket name to check
        material_aovs: Set of material AOV names to exclude
        denoise_col: If True, include color passes (DiffCol, GlossCol, TransCol)
    
    Returns:
        bool: True if a denoise node should be created for this socket
    """
    if socket in ("Image", "Shadow Catcher"):
        return False
    if socket in material_aovs:
        return False
    if not denoise_col and socket in (
        BlenderCompat.diffuse_color_name,
        BlenderCompat.glossy_color_name,
        BlenderCompat.transmission_color_name,
    ):
        return False
    return True


def create_denoise_nodes(registry, view_layer, color_sockets, material_aovs, denoise_col):
    """Create denoise nodes for eligible color sockets.
    
    Args:
        registry: Node registry for this build
        view_layer: Name of the view layer
        color_sockets: List of color pass names
        material_aovs: Set of material AOV names to exclude
        denoise_col: If True, include color passes in denoising
    """
    denoise_nodes = {}
    for socket in color_sockets:
        if should_create_denoise_node(socket, material_aovs, denoise_col):
            dn = registry.ensure(view_layer, f"{socket}_Dn", "CompositorNodeDenoise")
            if dn not in registry.reused:
                dn.label = f"{view_layer}_{socket}_DN"
                dn.location = 600, 0
                dn.hide = True
            denoise_nodes[socket] = dn
    return denoise_nodes


def create_vector_conversion_nodes(registry, view_layer, vector_sockets):
    """Create Break, Combine and Invert nodes for vector passes.
    
    Args:
        registry: Node registry for this build
        view_layer: Name of the view layer
        vector_sockets: List of vector pass names (will be modified to remove Denoising Normal)
    """
    if not vector_sockets:
        return
    
    # Remove Denoising Normal if present
    if "Denoising Normal" in vector_sockets:
        vector_sockets.remove("Denoising Normal")
    
    for socket in vector_sockets:
        # Break node (Separate XYZ)
        brk = registry.ensure(view_layer, f"{socket}_Break", BlenderCompat.separate_xyz_node_id)
        brk.label = f"{view_layer}_{socket}_BREAK"
        brk.hide = True
        brk.location = 500, 0
        
        # Combine node (Combine XYZ)
        comb = registry.ensure(view_layer, f"{socket}_Combine", BlenderCompat.combine_xyz_node_id)
        comb.label = f"{view_layer}_{socket}_COMBINE"
        comb.hide = True
        comb.location = 820, 0
        
        # Invert node (Math multiply by -1)
        inv = registry.ensure(view_layer, f"{socket}_Inv", BlenderCompat.math_node_id)
        inv.label = f"{view_layer}_{socket}_INVERT"
        inv.operation = "MULTIPLY"
        inv.inputs[1].default_value = -1
        inv.hide = True
        inv.location = 660, 0


def connect_vector_nodes(node_tree, nodes, socket, output_node_name):
    """Connect vector Break/Combine/Inv nodes with XYZ remapping.
    
    Performs coordinate system conversion from Blender to Nuke:
    - X -> X (unchanged)
    - Z -> Y  
    - Y -> -Z (inverted)
    
    Args:
        node_tree: The compositor node tree
        nodes: Registry entries for the view layer
        socket: Name of the vector pass
        output_node_name: Name of the output node to connect to
    """
    links = node_tree.links
    
    brk_name = f"{socket}_Break"
    comb_name = f"{socket}_Combine"
    inv_name = f"{socket}_Inv"
    
    # Input: RenderLayer output -> Break input
    links.new(nodes["render"].outputs[socket], nodes[brk_name].inputs["Vector"])
    # Output: Combine output -> FileOutput input
    links.new(nodes[comb_name].outputs["Vector"], nodes[output_node_name].inputs[socket])
    
    # XYZ remapping for Blender -> Nuke coordinate system
    # Only apply to Normal and Position category passes
    if socket in AOV_CATEGORY_NORMAL or socket in AOV_CATEGORY_POSITION:
        links.new(nodes[brk_name].outputs["X"], nodes[comb_name].inputs["X"])
        links.new(nodes[brk_name].outputs["Z"], nodes[comb_name].inputs["Y"])
        links.new(nodes[brk_name].outputs["Y"], nodes[inv_name].inputs[0])
        links.new(nodes[inv_name].outputs[0], nodes[comb_name].inputs["Z"])
    else:
        # Standard connection for other vector passes
        links.new(nodes[brk_name].outputs["X"], nodes[comb_name].inputs["X"])
        links.new(nodes[brk_name].outputs["Y"], nodes[comb_name].inputs["Y"])
        links.new(nodes[brk_name].outputs["Z"], nodes[comb_name].inputs["Z"])


def create_output_file_node(registry, view_layer, name_suffix, label_suffix,
                            color_depth="16", codec=None):
    """Create a file output node with common settings.
    
    Args:
        registry: Node registry for this build
        view_layer: Name of the view layer
        name_suffix: Suffix for node name (e.g., "RgBA", "DaTA", "CryptoMaTTe")
        label_suffix: Suffix for node label (e.g., "RGBA", "DATA", "CryptoMatte")
        color_depth: EXR color depth ("16" or "32")
        codec: EXR compression codec (e.g., "ZIPS")
    
    Returns:
        The created file output node
    """
    fo_node = registry.ensure(view_layer, name_suffix, "CompositorNodeOutputFile")
    if fo_node in registry.reused:
        return fo_node
    fo_node.label = f"{view_layer}_{label_suffix}"
    fo_node.location = 1200, 0
    if supports_multilayer_output_media_type():
        if hasattr(fo_node.format, "media_type"):
            fo_node.format.media_type = "MULTI_LAYER_IMAGE"
    else:
        fo_node.format.file_format = "OPEN_EXR_MULTILAYER"
    fo_node.format.color_depth = color_depth
    if codec:
        fo_node.format.exr_codec = codec
    fo_node.inputs.clear()
    return fo_node


def connect_denoise_passes(node_tree, nodes, denoise_nodes, output_node_name):
    """Connect denoise nodes for a view layer.
    
    Sets up connections: RenderLayer -> Denoise -> FileOutput
    Also connects auxiliary denoising inputs (Normal, Albedo) for Cycles.
    
    Args:
        node_tree: The compositor node tree
        nodes: Registry entries for the view layer
        denoise_nodes: Mapping from pass names to the created denoise nodes
        output_node_name: Name of the output node to connect to
    """
    links = node_tree.links
    is_cycles = bpy.context.scene.render.engine == "CYCLES"
    
    for pass_name, dn in denoise_nodes.items():
        # RenderLayer output -> Denoise input
        links.new(nodes["render"].outputs[pass_name], dn.inputs["Image"])
        # Denoise auxiliary inputs (Cycles only)
        if is_cycles:
            links.new(
                nodes["render"].outputs["Denoising Normal"],
                dn.inputs["Normal"],
            )
            links.new(
                nodes["render"].outputs["Denoising Albedo"],
                dn.inputs["Albedo"],
            )
        # Denoise output -> FileOutput input
        links.new(dn.outputs["Image"], nodes[output_node_name].inputs[pass_name])


# =============================================================================
# Class-based API (Recommended)
# =============================================================================

class TreeBuilder:
    """负责创建和更新 compositor 节点树"""
    
    def __init__(self, scene=None):
        self.scene = scene or bpy.context.scene
        self.addon_prefs = get_addon_prefs()
        self.tree = CompositorHelper.get_node_tree(self.scene)
        self.material_aovs = get_material_aovs()
        # Blender can truncate or uniquify node names. Keep the actual nodes per build.
        self.denoise_nodes = defaultdict(dict)
    
    def _prepare_current(self, layer, passes):
        # Rebuild output slots for changed passes, preserving active denoiser settings.
        keep = set()
        if self.scene.IDS_UsedN and self.scene.render.engine == "CYCLES" and not (
            self.scene.IDS_AdvMode and self.scene.IDS_UseDATALayer and is_data_layer(layer)
        ):
            keep = {
                f"{name}_Dn" for name in passes.get(f"{layer}Color", [])
                if should_create_denoise_node(name, self.material_aovs, self.addon_prefs.Denoise_Col)
            }
        for node in list(self.tree.nodes):
            owner, role = identity(node)
            if owner == layer and node.type != "R_LAYERS" and role not in keep:
                self.tree.nodes.remove(node)
        self.registry = NodeRegistry(self.tree)

    def build_all(self):
        """Create compositor nodes for all view layers."""
        viewlayer_full, viewlayers = PassSorter().sort()

        if self.scene.IDS_DelNodE:
            for node in list(self.tree.nodes):
                if node.type != "R_LAYERS":
                    self.tree.nodes.remove(node)
        self.registry = NodeRegistry(self.tree)

        if self.scene.IDS_ConfIg == "OPTION1" or self.scene.IDS_AdvMode is True:
            self._build_separate_config(viewlayer_full, viewlayers)
        elif self.scene.IDS_ConfIg == "OPTION2":
            self._build_all_in_one_config(viewlayer_full, viewlayers)

        return viewlayer_full, viewlayers
    
    def build_current(self):
        """Create compositor nodes for the current view layer only."""
        viewlayer_full, viewlayers = PassSorter().sort()
        view_layer = bpy.context.view_layer.name

        self._prepare_current(view_layer, viewlayer_full)

        if self.scene.IDS_ConfIg == "OPTION1" or self.scene.IDS_AdvMode is True:
            self._build_single_layer_separate(viewlayer_full, view_layer)
        elif self.scene.IDS_ConfIg == "OPTION2":
            self._build_single_layer_all_in_one(viewlayer_full, view_layer)

        return viewlayer_full, viewlayers
    
    def _build_separate_config(self, viewlayer_full, viewlayers):
        """Build Config 1: Separate RGBA and DATA files for all layers"""
        for view_layer in viewlayers:
            self._build_single_layer_separate(viewlayer_full, view_layer)
    
    def _build_all_in_one_config(self, viewlayer_full, viewlayers):
        """Build Config 2: All in one file for all layers"""
        for view_layer in viewlayers:
            self._build_single_layer_all_in_one(viewlayer_full, view_layer)
    
    def _build_single_layer_separate(self, viewlayer_full, view_layer):
        """Build separate RGBA/DATA files for a single layer"""
        for node in self.tree.nodes:
            if node.type == "R_LAYERS" and node.layer == view_layer:
                codec = "ZIPS" if not self.scene.IDS_AdvMode else self.scene.IDS_RGBACompression
                FO_RGB_node = create_output_file_node(self.registry, view_layer, OUTPUT_SUFFIX_RGBA, LABEL_SUFFIX_RGBA, "16", codec)
                self.registry.set_output_path(FO_RGB_node, PathManager().create_final_path(view_layer, "RGBA"))
                for input in viewlayer_full[f"{view_layer}Color"]:
                    self.registry.add_slot(FO_RGB_node, f"{input}")
                if is_deep_enabled(self.scene, view_layer) and not is_data_layer(view_layer):
                    self._create_deep_output_node(view_layer)

                if self.scene.IDS_UsedN is True and self.scene.render.engine == "CYCLES":
                    self.denoise_nodes[view_layer] = create_denoise_nodes(
                        self.registry, view_layer, viewlayer_full.get(f"{view_layer}Color", []),
                        self.material_aovs, self.addon_prefs.Denoise_Col
                    )

                if viewlayer_full.get(f"{view_layer}Data") or (viewlayer_full.get(f"{view_layer}Crypto") and not self.scene.IDS_SepCryptO):
                    self._create_data_nodes(view_layer, viewlayer_full)

                vector_sockets = viewlayer_full.get(f"{view_layer}Vector", [])
                if vector_sockets:
                    create_vector_conversion_nodes(self.registry, view_layer, vector_sockets)

                if viewlayer_full.get(f"{view_layer}Crypto"):
                    self._create_crypto_nodes(view_layer, viewlayer_full)
    
    def _build_single_layer_all_in_one(self, viewlayer_full, view_layer):
        """Build all-in-one file for a single layer"""
        for node in self.tree.nodes:
            if node.type == "R_LAYERS" and node.layer == view_layer:
                FO_RGB_node = create_output_file_node(self.registry, view_layer, OUTPUT_SUFFIX_ALL, LABEL_SUFFIX_ALL, "32", "ZIPS")
                self.registry.set_output_path(FO_RGB_node, PathManager().create_final_path(view_layer, "All"))
                for input in viewlayer_full[f"{view_layer}Color"]:
                    self.registry.add_slot(FO_RGB_node, f"{input}")
                if is_deep_enabled(self.scene, view_layer) and not is_data_layer(view_layer):
                    self._create_deep_output_node(view_layer)

                if self.scene.IDS_UsedN is True and self.scene.render.engine == "CYCLES":
                    self.denoise_nodes[view_layer] = create_denoise_nodes(
                        self.registry, view_layer, viewlayer_full.get(f"{view_layer}Color", []),
                        self.material_aovs, self.addon_prefs.Denoise_Col
                    )

                if viewlayer_full.get(f"{view_layer}Data"):
                    datatemp = sorting_data(viewlayer_full[f"{view_layer}Data"][:])
                    for input in datatemp:
                        self.registry.add_slot(FO_RGB_node, f"{input}")
                    self._create_auxiliary_nodes(view_layer, viewlayer_full)

                vector_sockets = viewlayer_full.get(f"{view_layer}Vector", [])
                if vector_sockets:
                    create_vector_conversion_nodes(self.registry, view_layer, vector_sockets)

                if viewlayer_full.get(f"{view_layer}Crypto"):
                    for input in viewlayer_full[f"{view_layer}Crypto"]:
                        self.registry.add_slot(FO_RGB_node, f"{input}")
    
    def _create_data_nodes(self, view_layer, viewlayer_full):
        """Create DATA output nodes and auxiliary nodes"""
        data_codec = "ZIPS" if not self.scene.IDS_AdvMode else self.scene.IDS_DATACompression
        FO_DATA_node = create_output_file_node(self.registry, view_layer, OUTPUT_SUFFIX_DATA, LABEL_SUFFIX_DATA, "32", data_codec)
        self.registry.set_output_path(FO_DATA_node, PathManager().create_final_path(view_layer, "DATA"))
        self.registry.add_slot(FO_DATA_node, "Image")
        datatemp = sorting_data(viewlayer_full.get(f"{view_layer}Data", [])[:])
        for input in datatemp:
            self.registry.add_slot(FO_DATA_node, f"{input}")
        self._create_auxiliary_nodes(view_layer, viewlayer_full)
        # Add Cryptomatte slots when separate crypto output is disabled
        if not self.scene.IDS_SepCryptO and viewlayer_full.get(f"{view_layer}Crypto"):
            for input in viewlayer_full[f"{view_layer}Crypto"]:
                self.registry.add_slot(FO_DATA_node, f"{input}")
        return FO_DATA_node

    def _create_deep_output_node(self, view_layer):
        """Create alpha-only Deep EXR output node for a regular view layer."""
        fo_deep_node = create_output_file_node(
            self.registry,
            view_layer,
            OUTPUT_SUFFIX_DEEP,
            LABEL_SUFFIX_DEEP,
            "16",
            "ZIPS",
        )
        configure_deep_output_node(fo_deep_node)
        self.registry.set_output_path(
            fo_deep_node, PathManager().create_final_path(view_layer, "Deep")
        )
        self.registry.add_slot(fo_deep_node, "alpha")
        return fo_deep_node
    
    def _create_auxiliary_nodes(self, view_layer, viewlayer_full):
        """Create Normalize and Vector conversion nodes"""
        if self.scene.IDS_ArtDepth == True:
            norm = self.registry.ensure(view_layer, "Denoising Depth_Normalize", "CompositorNodeNormalize")
            norm.label = f"{view_layer}_Denoising Depth_Normalize"
            norm.hide = True
            norm.location = 660, 0
        if "Vector" in viewlayer_full.get(f"{view_layer}Data", []):
            vin = self.registry.ensure(view_layer, "Vector_VectorIn", "CompositorNodeSeparateColor")
            vin.label = f"{view_layer}_Vector_VECTORIN"
            vin.hide = True
            vin.location = 550, 0
            vout = self.registry.ensure(view_layer, "Vector_VectorOut", "CompositorNodeCombineColor")
            vout.label = f"{view_layer}_Vector_VECTOROUT"
            vout.hide = True
            vout.location = 780, 0
    
    def _create_crypto_nodes(self, view_layer, viewlayer_full):
        """Create Cryptomatte output nodes"""
        if self.scene.IDS_SepCryptO is True:
            crypto_codec = "ZIPS" if not self.scene.IDS_AdvMode else self.scene.IDS_CryptoCompression
            FO_Crypto_node = create_output_file_node(self.registry, view_layer, OUTPUT_SUFFIX_CRYPTO, LABEL_SUFFIX_CRYPTO, "32", crypto_codec)
            self.registry.set_output_path(FO_Crypto_node, PathManager().create_final_path(view_layer, "Cryptomatte"))
            self.registry.add_slot(FO_Crypto_node, "Image")
            for input in viewlayer_full[f"{view_layer}Crypto"]:
                self.registry.add_slot(FO_Crypto_node, f"{input}")
    
    def build_all_adv(self):
        """Create compositor nodes for all view layers in advanced mode.
        
        Advanced mode adds:
        - Path handling with -_-exP_ prefix stripping
        - Separate handling of DATA layers  
        - Advanced Cryptomatte options (IDS_UseAdvCrypto)
        - Fake Deep node for depth antialiasing
        """
        addon_prefs = get_addon_prefs()
        viewlayer_full, viewlayers = PassSorter().sort()
        
        if self.scene.IDS_DelNodE:
            for node in list(self.tree.nodes):
                if node.type != "R_LAYERS":
                    self.tree.nodes.remove(node)
        self.registry = NodeRegistry(self.tree)

        for view_layer in viewlayers:
            for node in self.tree.nodes:
                if node.type == "R_LAYERS" and node.layer == view_layer:
                    is_data_or_exp_layer = is_data_layer(node.layer)
                    
                    if not is_data_or_exp_layer:
                        self._build_adv_regular_layer(view_layer, viewlayer_full, addon_prefs)
                    else:
                        self._build_adv_data_layer(view_layer, viewlayer_full, addon_prefs)

        return viewlayer_full, viewlayers
    
    def _build_adv_regular_layer(self, view_layer, viewlayer_full, addon_prefs):
        """Build nodes for regular view layers in advanced mode"""
        # Create RGBA output node
        FO_RGB_node = create_output_file_node(
            self.registry, view_layer, OUTPUT_SUFFIX_RGBA, LABEL_SUFFIX_RGBA, "16",
            self.scene.IDS_RGBACompression
        )
        self.registry.set_output_path(
            FO_RGB_node,
            PathManager().create_final_path(view_layer, "RGBA"),
        )
        for input in viewlayer_full[f"{view_layer}Color"]:
            self.registry.add_slot(FO_RGB_node, f"{input}")
        if is_deep_enabled(self.scene, view_layer):
            self._create_deep_output_node(view_layer)

        # Create denoise nodes if enabled
        if self.scene.IDS_UsedN is True and self.scene.render.engine == "CYCLES":
            color_sockets = viewlayer_full.get(f"{view_layer}Color", [])
            self.denoise_nodes[view_layer] = create_denoise_nodes(
                self.registry, view_layer, color_sockets,
                self.material_aovs, addon_prefs.Denoise_Col
            )

        # Create Cryptomatte output for advanced crypto mode
        if self.scene.IDS_UseAdvCrypto is True and viewlayer_full.get(f"{view_layer}Crypto"):
            if self.scene.IDS_SepCryptO is True:
                FO_Crypto_node = create_output_file_node(
                    self.registry, view_layer, OUTPUT_SUFFIX_CRYPTO, LABEL_SUFFIX_CRYPTO, "32",
                    self.scene.IDS_CryptoCompression
                )
                base_path = PathManager().create_final_path(view_layer, "Cryptomatte")
                self.registry.set_output_path(FO_Crypto_node, base_path.replace(DATA_LAYER_PREFIX, ""))
                self.registry.add_slot(FO_Crypto_node, "Image")
                for input in viewlayer_full[f"{view_layer}Crypto"]:
                    self.registry.add_slot(FO_Crypto_node, f"{input}")
    
    def _build_adv_data_layer(self, view_layer, viewlayer_full, addon_prefs):
        """Build nodes for DATA and -_-exP_ layers in advanced mode"""
        FO_DATA_node = None
        
        if viewlayer_full.get(f"{view_layer}Data") or (
            viewlayer_full.get(f"{view_layer}Crypto") and not self.scene.IDS_SepCryptO
        ):
            FO_DATA_node = create_output_file_node(
                self.registry, view_layer, OUTPUT_SUFFIX_DATA, LABEL_SUFFIX_DATA, "32",
                self.scene.IDS_DATACompression
            )
            base_path = PathManager().create_final_path(view_layer, "DATA")
            self.registry.set_output_path(FO_DATA_node, base_path.replace(DATA_LAYER_PREFIX, ""))
            self.registry.add_slot(FO_DATA_node, "Image")
            datatemp = sorting_data(viewlayer_full[f"{view_layer}Data"][:])
            for input in datatemp:
                self.registry.add_slot(FO_DATA_node, f"{input}")

            if self.scene.IDS_ArtDepth == True:
                Normalize_node = self.registry.ensure(view_layer, "Denoising Depth_Normalize", "CompositorNodeNormalize")
                Normalize_node.label = f"{view_layer}_Denoising Depth_Normalize"
                Normalize_node.hide = True
                Normalize_node.location = 660, 0

            # Create Fake Deep node for depth antialiasing
            if (
                self.scene.IDS_fakeDeep == True
                and self.scene.IDS_DataMatType in {
                    "Antialias Depth Material",
                    "Antialias Depth & Position Material",
                }
                and "Depth_AA$$aoP" in viewlayer_full[f"{view_layer}Data"]
            ):
                FakeDeep_node = self.registry.ensure(view_layer, "Depth_AA_Re", BlenderCompat.math_node_id)
                FakeDeep_node.label = f"{view_layer}_Depth_AA_Re"
                FakeDeep_node.operation = "DIVIDE"
                FakeDeep_node.inputs[0].default_value = 1
                FakeDeep_node.hide = True
                FakeDeep_node.location = 660, 0

            if "Vector" in viewlayer_full.get(f"{view_layer}Data", []):
                Vector_Con_node = self.registry.ensure(view_layer, "Vector_VectorIn", "CompositorNodeSeparateColor")
                Vector_Con_node.label = f"{view_layer}_Vector_VECTORIN"
                Vector_Con_node.hide = True
                Vector_Con_node.location = 550, 0
                Vector_Con_node = self.registry.ensure(view_layer, "Vector_VectorOut", "CompositorNodeCombineColor")
                Vector_Con_node.label = f"{view_layer}_Vector_VECTOROUT"
                Vector_Con_node.hide = True
                Vector_Con_node.location = 780, 0

        # Create vector conversion nodes
        vector_sockets = viewlayer_full.get(f"{view_layer}Vector", [])
        if vector_sockets:
            create_vector_conversion_nodes(self.registry, view_layer, vector_sockets)

        # Create Cryptomatte output for non-advanced crypto mode
        if self.scene.IDS_SepCryptO is True:
            if self.scene.IDS_UseAdvCrypto is False and viewlayer_full.get(f"{view_layer}Crypto"):
                FO_Crypto_node = create_output_file_node(
                    self.registry, view_layer, OUTPUT_SUFFIX_CRYPTO, LABEL_SUFFIX_CRYPTO, "32",
                    self.scene.IDS_CryptoCompression
                )
                base_path = PathManager().create_final_path(view_layer, "Cryptomatte")
                self.registry.set_output_path(FO_Crypto_node, base_path.replace(DATA_LAYER_PREFIX, ""))
                self.registry.add_slot(FO_Crypto_node, "Image")
                for input in viewlayer_full[f"{view_layer}Crypto"]:
                    self.registry.add_slot(FO_Crypto_node, f"{input}")
        elif FO_DATA_node:
            for input in viewlayer_full.get(f"{view_layer}Crypto", []):
                self.registry.add_slot(FO_DATA_node, f"{input}")
    
    def build_current_adv(self):
        """Create compositor nodes for current view layer in advanced mode.
        
        Works on one view layer at a time with advanced mode features like
        -_-exP_ path handling and FakeDeep node creation.
        """
        addon_prefs = get_addon_prefs()
        viewlayer_full, viewlayers = PassSorter().sort()
        view_layer = bpy.context.view_layer.name

        self._prepare_current(view_layer, viewlayer_full)

        for node in self.tree.nodes:
            if node.type == "R_LAYERS" and node.layer == view_layer:
                is_data_or_exp_layer = is_data_layer(node.layer)
                
                if not is_data_or_exp_layer:
                    self._build_adv_regular_layer(view_layer, viewlayer_full, addon_prefs)
                else:
                    self._build_adv_data_layer(view_layer, viewlayer_full, addon_prefs)

        return viewlayer_full, viewlayers



class NodeConnector:
    """负责连接各类节点"""
    
    def __init__(self, scene=None):
        self.scene = scene or bpy.context.scene
        self.addon_prefs = get_addon_prefs()
        self.node_tree = CompositorHelper.get_node_tree(self.scene)
    
    def connect_all(self):
        """Connect all compositor nodes for all view layers."""
        builder = TreeBuilder(self.scene)
        viewlayer_full, viewlayers = builder.build_all()
        node_tree = CompositorHelper.get_node_tree(self.scene)
        self.layers = builder.registry.layers
        denoise_nodes = builder.denoise_nodes

        if self.scene.IDS_ConfIg == "OPTION2" and self.scene.IDS_AdvMode is False:
            self._connect_all_in_one(node_tree, viewlayer_full, viewlayers, denoise_nodes)
        elif self.scene.IDS_ConfIg == "OPTION1" or self.scene.IDS_AdvMode is True:
            self._connect_separate(node_tree, viewlayer_full, viewlayers, denoise_nodes)
    
    def _connect_all_in_one(self, node_tree, viewlayer_full, viewlayers, denoise_nodes):
        """Connect nodes for Config 2: All in one file"""
        for view_layer in viewlayers:
            self._connect_current_all_in_one(node_tree, viewlayer_full, view_layer, denoise_nodes)
    
    def _connect_separate(self, node_tree, viewlayer_full, viewlayers, denoise_nodes):
        """Connect nodes for Config 1: Separate RGBA and DATA files"""
        for view_layer in viewlayers:
            self._connect_current_separate(node_tree, viewlayer_full, view_layer, denoise_nodes)
    
    def connect_current(self):
        """Connect compositor nodes for current view layer only."""
        view_layer = bpy.context.view_layer.name
        builder = TreeBuilder(self.scene)
        viewlayer_full, viewlayers = builder.build_current()
        node_tree = CompositorHelper.get_node_tree(self.scene)
        self.layers = builder.registry.layers
        denoise_nodes = builder.denoise_nodes

        if self.scene.IDS_ConfIg == "OPTION2" and self.scene.IDS_AdvMode is False:
            self._connect_current_all_in_one(node_tree, viewlayer_full, view_layer, denoise_nodes)
        elif self.scene.IDS_ConfIg == "OPTION1" or self.scene.IDS_AdvMode is True:
            self._connect_current_separate(node_tree, viewlayer_full, view_layer, denoise_nodes)
    
    def _connect_current_all_in_one(self, node_tree, viewlayer_full, view_layer, denoise_nodes):
        """Connect current view layer nodes for Config 2: All in one file"""
        nodes = self.layers[view_layer]
        output_node = OUTPUT_SUFFIX_ALL
        
        # Connect denoise passes
        connect_denoise_passes(node_tree, nodes, denoise_nodes[view_layer], output_node)
        
        # Connect non-denoise color passes
        for node in set(viewlayer_full[f"{view_layer}Color"]) - set(denoise_nodes[view_layer]):
            node_tree.links.new(
                nodes["render"].outputs[f"{node}"],
                nodes[output_node].inputs[f"{node}"],
            )

        self._connect_deep_alpha(node_tree, view_layer)
        
        # Connect Crypto and DATA passes
        if viewlayer_full[f"{view_layer}Crypto"] or viewlayer_full[f"{view_layer}Data"]:
            for node in viewlayer_full[f"{view_layer}Crypto"]:
                node_tree.links.new(
                    nodes["render"].outputs[f"{node}"],
                    nodes[output_node].inputs[f"{node}"],
                )
            for node in set(viewlayer_full[f"{view_layer}Data"]) - set(viewlayer_full[f"{view_layer}Vector"]):
                if node != "Vector" and node != "Denoising Depth":
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[output_node].inputs[f"{node}"],
                    )
                elif node == "Vector":
                    self._connect_vector_pass(node_tree, view_layer, output_node)
                elif node == "Denoising Depth":
                    self._connect_denoising_depth(node_tree, view_layer, output_node)
        
        # Connect vector passes (Normal, Position)
        if viewlayer_full[f"{view_layer}Vector"]:
            for node in viewlayer_full[f"{view_layer}Vector"]:
                connect_vector_nodes(node_tree, nodes, node, output_node)
    
    def _connect_current_separate(self, node_tree, viewlayer_full, view_layer, denoise_nodes):
        """Connect current view layer nodes for Config 1: Separate RGBA and DATA files"""
        nodes = self.layers[view_layer]
        rgba_output = OUTPUT_SUFFIX_RGBA
        data_output = OUTPUT_SUFFIX_DATA
        
        # Connect denoise passes to RGBA
        connect_denoise_passes(node_tree, nodes, denoise_nodes[view_layer], rgba_output)
        
        # Connect non-denoise color passes to RGBA
        for node in set(viewlayer_full[f"{view_layer}Color"]) - set(denoise_nodes[view_layer]):
            node_tree.links.new(
                nodes["render"].outputs[f"{node}"],
                nodes[rgba_output].inputs[f"{node}"],
            )

        self._connect_deep_alpha(node_tree, view_layer)
        
        # Connect DATA passes
        if (
            viewlayer_full.get(f"{view_layer}Crypto")
            and not self.scene.IDS_SepCryptO
        ) or viewlayer_full.get(f"{view_layer}Data"):
            node_tree.links.new(
                nodes["render"].outputs["Image"],
                nodes[data_output].inputs["Image"],
            )
            for node in set(viewlayer_full[f"{view_layer}Data"]) - set(viewlayer_full[f"{view_layer}Vector"]):
                if node != "Vector" and node != "Denoising Depth":
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[data_output].inputs[f"{node}"],
                    )
                elif node == "Vector":
                    self._connect_vector_pass(node_tree, view_layer, data_output)
                elif node == "Denoising Depth":
                    self._connect_denoising_depth(node_tree, view_layer, data_output)
        
        # Connect vector passes (Normal, Position)
        if viewlayer_full[f"{view_layer}Vector"]:
            for node in viewlayer_full[f"{view_layer}Vector"]:
                connect_vector_nodes(node_tree, nodes, node, data_output)
        
        # Connect Cryptomatte passes
        if viewlayer_full.get(f"{view_layer}Crypto"):
            for node in viewlayer_full[f"{view_layer}Crypto"]:
                if self.scene.IDS_SepCryptO is False:
                    node_tree.links.new(
                        nodes["render"].outputs["Image"],
                        nodes[data_output].inputs["Image"],
                    )
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[data_output].inputs[f"{node}"],
                    )
                else:
                    crypto_output = OUTPUT_SUFFIX_CRYPTO
                    node_tree.links.new(
                        nodes["render"].outputs["Image"],
                        nodes[crypto_output].inputs["Image"],
                    )
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[crypto_output].inputs[f"{node}"],
                    )
    
    def connect_all_adv(self):
        """Connect all compositor nodes for all view layers in advanced mode.
        
        Advanced mode adds:
        - Filtering of -_-exP_ and _DATA view layers for RGBA connections
        - IDS_UseAdvCrypto handling for Cryptomatte
        - Deep_From_Image_z connection for fake depth
        """
        builder = TreeBuilder(self.scene)
        viewlayer_full, viewlayers = builder.build_all_adv()
        node_tree = CompositorHelper.get_node_tree(self.scene)
        self.layers = builder.registry.layers
        denoise_nodes = builder.denoise_nodes

        for view_layer in viewlayers:
            if not is_data_layer(view_layer):
                self._connect_adv_regular_layer(node_tree, view_layer, viewlayer_full, denoise_nodes)
            else:
                self._connect_adv_data_layer(node_tree, view_layer, viewlayer_full)
    
    def _connect_adv_regular_layer(self, node_tree, view_layer, viewlayer_full, denoise_nodes):
        """Connect regular view layer nodes in advanced mode"""
        nodes = self.layers[view_layer]
        rgba_output = OUTPUT_SUFFIX_RGBA
        
        # Connect denoise passes
        connect_denoise_passes(node_tree, nodes, denoise_nodes[view_layer], rgba_output)
        
        # Connect non-denoise color passes
        for node in set(viewlayer_full[f"{view_layer}Color"]) - set(denoise_nodes[view_layer]):
            node_tree.links.new(
                nodes["render"].outputs[f"{node}"],
                nodes[rgba_output].inputs[f"{node}"],
            )

        self._connect_deep_alpha(node_tree, view_layer)
        
        # Connect Cryptomatte for advanced crypto mode
        if (
            self.scene.IDS_SepCryptO is True
            and self.scene.IDS_UseAdvCrypto is True
            and viewlayer_full.get(f"{view_layer}Crypto")
        ):
            crypto_output = OUTPUT_SUFFIX_CRYPTO
            for node in viewlayer_full[f"{view_layer}Crypto"]:
                node_tree.links.new(
                    nodes["render"].outputs["Image"],
                    nodes[crypto_output].inputs["Image"],
                )
                node_tree.links.new(
                    nodes["render"].outputs[f"{node}"],
                    nodes[crypto_output].inputs[f"{node}"],
                )
    
    def _connect_adv_data_layer(self, node_tree, view_layer, viewlayer_full):
        """Connect DATA and -_-exP_ layer nodes in advanced mode"""
        nodes = self.layers[view_layer]
        data_output = OUTPUT_SUFFIX_DATA
        
        if (
            viewlayer_full.get(f"{view_layer}Crypto")
            and not self.scene.IDS_SepCryptO
        ) or viewlayer_full.get(f"{view_layer}Data"):
            node_tree.links.new(
                nodes["render"].outputs["Image"],
                nodes[data_output].inputs["Image"],
            )
            for node in set(viewlayer_full[f"{view_layer}Data"]) - set(viewlayer_full[f"{view_layer}Vector"]):
                if node != "Vector" and node != "Denoising Depth" and node != "Deep_From_Image_z":
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[data_output].inputs[f"{node}"],
                    )
                elif node == "Vector":
                    self._connect_vector_pass(node_tree, view_layer, data_output)
                elif node == "Denoising Depth":
                    self._connect_denoising_depth(node_tree, view_layer, data_output)
                elif node == "Deep_From_Image_z":
                    # Connect Fake Deep node for depth antialiasing
                    node_tree.links.new(
                        nodes["render"].outputs["Depth_AA$$aoP"],
                        nodes["Depth_AA_Re"].inputs[1],
                    )
                    node_tree.links.new(
                        nodes["Depth_AA_Re"].outputs["Value"],
                        nodes[data_output].inputs["Deep_From_Image_z"],
                    )
        
        # Connect vector passes (Normal, Position)
        if viewlayer_full[f"{view_layer}Vector"]:
            for node in viewlayer_full[f"{view_layer}Vector"]:
                connect_vector_nodes(node_tree, nodes, node, data_output)
        
        # Connect Cryptomatte passes
        if viewlayer_full.get(f"{view_layer}Crypto"):
            for node in viewlayer_full[f"{view_layer}Crypto"]:
                if self.scene.IDS_SepCryptO is False:
                    node_tree.links.new(
                        nodes["render"].outputs["Image"],
                        nodes[data_output].inputs["Image"],
                    )
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[data_output].inputs[f"{node}"],
                    )
                elif self.scene.IDS_UseAdvCrypto is False:
                    crypto_output = OUTPUT_SUFFIX_CRYPTO
                    node_tree.links.new(
                        nodes["render"].outputs["Image"],
                        nodes[crypto_output].inputs["Image"],
                    )
                    node_tree.links.new(
                        nodes["render"].outputs[f"{node}"],
                        nodes[crypto_output].inputs[f"{node}"],
                    )
    
    def connect_current_adv(self):
        """Connect compositor nodes for current view layer in advanced mode.
        
        Works on one view layer at a time with advanced mode features like
        -_-exP_ handling and Deep_From_Image_z connections.
        """
        view_layer = bpy.context.view_layer.name
        builder = TreeBuilder(self.scene)
        viewlayer_full, viewlayers = builder.build_current_adv()
        node_tree = CompositorHelper.get_node_tree(self.scene)
        self.layers = builder.registry.layers
        denoise_nodes = builder.denoise_nodes
        
        if not is_data_layer(view_layer):
            self._connect_adv_regular_layer(node_tree, view_layer, viewlayer_full, denoise_nodes)
        else:
            self._connect_adv_data_layer(node_tree, view_layer, viewlayer_full)
    
    def _connect_vector_pass(self, node_tree, view_layer, output_node):
        """Helper to connect Vector pass through VectorIn/VectorOut nodes."""
        nodes = self.layers[view_layer]
        links = node_tree.links
        links.new(nodes["render"].outputs["Vector"], nodes["Vector_VectorIn"].inputs["Image"])
        links.new(nodes["Vector_VectorOut"].outputs["Image"], nodes[output_node].inputs["Vector"])
        links.new(nodes["Vector_VectorIn"].outputs["Green"], nodes["Vector_VectorOut"].inputs["Blue"])
        links.new(nodes["Vector_VectorIn"].outputs["Blue"], nodes["Vector_VectorOut"].inputs["Red"])
        links.new(nodes["Vector_VectorIn"].outputs["Blue"], nodes["Vector_VectorOut"].inputs["Alpha"])
        links.new(nodes["Vector_VectorIn"].outputs["Alpha"], nodes["Vector_VectorOut"].inputs["Green"])

    def _connect_denoising_depth(self, node_tree, view_layer, output_node):
        """Helper to connect Denoising Depth through Normalize node."""
        nodes = self.layers[view_layer]
        links = node_tree.links
        normalize_node = "Denoising Depth_Normalize"
        links.new(nodes["render"].outputs["Denoising Depth"], nodes[normalize_node].inputs["Value"])
        links.new(nodes[normalize_node].outputs["Value"], nodes[output_node].inputs["Denoising Depth"])

    def _connect_deep_alpha(self, node_tree, view_layer):
        """Connect RenderLayer Alpha to Deep output node when enabled."""
        nodes = self.layers[view_layer]
        if not is_deep_enabled(self.scene, view_layer):
            return
        deep_output = OUTPUT_SUFFIX_DEEP
        if (
            deep_output not in nodes
            or "alpha" not in nodes[deep_output].inputs
            or "Alpha" not in nodes["render"].outputs
        ):
            return
        node_tree.links.new(
            nodes["render"].outputs["Alpha"],
            nodes[deep_output].inputs["alpha"],
        )


class NodeArranger:
    """负责节点位置排列和布局"""
    
    def __init__(self, scene=None):
        self.scene = scene or bpy.context.scene
        self.addon_prefs = get_addon_prefs()
        self.node_tree = CompositorHelper.get_node_tree(self.scene)
    
    def arrange_all(self):
        """Arrange all connector nodes (master function)"""
        all_areas = bpy.context.screen.areas[:]
        area_types = [area.ui_type for area in all_areas]
        if self.scene.IDS_Autoarr is False or "CompositorNodeTree" not in area_types:
            self.frame_data_layers()
        else:
            if not bpy.app.background:
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            self.frame_data_layers()
            self.arrange_viewlayers()
            self.arrange_denoise()
            self.arrange_outputs()
            self.arrange_math()
            
            if self.addon_prefs.Horizontal_DATA_Arrange and self.scene.IDS_AdvMode:
                self.arrange_data_horizontal()
    
    def arrange_viewlayers(self):
        """Arrange view layer nodes vertically"""
        viewlayers_raw = [vl.name for vl in self.scene.view_layers]
        renderlayer_node_position = 0
        viewlayers = arrange_list(viewlayers_raw)
        layers = NodeRegistry(self.node_tree).layers
        for view_layer in viewlayers:
            node = layers[view_layer].get("render")
            if node:
                node.location = 0, renderlayer_node_position
                spacing = BlenderCompat.node_spacing
                renderlayer_node_position -= (
                    node.dimensions.y + spacing
                ) * self.addon_prefs.Arrange_Scale_Param
    
    def arrange_outputs(self):
        """Arrange output file nodes"""
        scale = self.addon_prefs.Arrange_Scale_Param
        for nodes in NodeRegistry(self.node_tree).layers.values():
            render = nodes.get("render")
            if not render:
                continue
            y = render.location.y
            for role in (OUTPUT_SUFFIX_RGBA, OUTPUT_SUFFIX_ALL, OUTPUT_SUFFIX_DATA, OUTPUT_SUFFIX_CRYPTO):
                output = nodes.get(role)
                if output:
                    output.location = 1200, y
                    output.width = 420
                    gap = 20 if role == OUTPUT_SUFFIX_DATA else 20 * scale
                    y -= output.dimensions.y * scale + gap
            deep = nodes.get(OUTPUT_SUFFIX_DEEP)
            if deep:
                deep.location = 1200 + DEEP_OUTPUT_X_OFFSET, render.location.y
                deep.width = 420

    def arrange_denoise(self):
        """Arrange denoise nodes"""
        viewlayers = [vl.name for vl in self.scene.view_layers]
        
        for view_layer in viewlayers:
            DN_location_y = 0
            DN_dimension_y = 0
            for node in self.node_tree.nodes:
                if node.type == "R_LAYERS" and node.layer == view_layer:
                    for node1 in self.node_tree.nodes:
                        if (
                            node1.type == "DENOISE"
                            and identity(node1)[0] == node.layer
                        ):
                            node1.location = 600, (
                                node.location.y - DN_location_y - DN_dimension_y
                            )
                            DN_dimension_y += (
                                node1.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                            )
                            DN_location_y += 10 * self.addon_prefs.Arrange_Scale_Param
                            node1.width = 260
    
    def arrange_math(self):
        """Arrange math nodes (Break, Combine, Invert, Normalize, etc.)
        
        Delegates to focused helper methods for each node type category.
        """
        viewlayers = [vl.name for vl in self.scene.view_layers]
        
        for view_layer in viewlayers:
            for node in self.node_tree.nodes:
                if node.type == "R_LAYERS" and node.layer == view_layer:
                    offset = 0
                    offset = self._arrange_depth_aa_nodes(self.node_tree, node, view_layer, offset)
                    offset = self._arrange_color_separation_nodes(self.node_tree, node, view_layer, offset)
                    offset = self._arrange_xyz_nodes(self.node_tree, node, view_layer, offset)
                    self._arrange_normalize_nodes(self.node_tree, node, view_layer, offset)
    
    def _arrange_depth_aa_nodes(self, node_tree, render_node, view_layer, y_offset):
        """Arrange Depth_AA_Re math nodes."""
        for node in reversed(node_tree.nodes):
            if identity(node) == (view_layer, "Depth_AA_Re"):
                node.location = 660, (
                    render_node.location.y
                    - render_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + y_offset
                )
                y_offset += (node.dimensions.y + 20) * self.addon_prefs.Arrange_Scale_Param
        return y_offset
    
    def _arrange_color_separation_nodes(self, node_tree, render_node, view_layer, y_offset):
        """Arrange Separate/Combine Color nodes."""
        for sep_node in reversed(node_tree.nodes):
            if (
                identity(sep_node)[0] == render_node.layer
                and sep_node.type == "SEPARATE_COLOR"
            ):
                sep_node.location = 550, (
                    render_node.location.y
                    - render_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + sep_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + y_offset
                )
                # Find matching Combine Color node
                for comb_node in reversed(node_tree.nodes):
                    if (
                        identity(comb_node)[0] == render_node.layer
                        and comb_node.type == "COMBINE_COLOR"
                    ):
                        comb_node.location = 780, sep_node.location.y
                y_offset += (sep_node.dimensions.y + 20) * self.addon_prefs.Arrange_Scale_Param
        return y_offset
    
    def _arrange_xyz_nodes(self, node_tree, render_node, view_layer, y_offset):
        """Arrange Separate/Combine XYZ and Math (Invert) nodes."""
        for sep_node in reversed(node_tree.nodes):
            if (
                identity(sep_node)[0] == render_node.layer
                and sep_node.type in ("SEPARATE_XYZ", "SEPXYZ")
            ):
                sep_node.location = 500, (
                    render_node.location.y
                    - render_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + sep_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + y_offset
                )
                socket = identity(sep_node)[1].removesuffix("_Break")
                for related_node in reversed(node_tree.nodes):
                    key = identity(related_node)
                    if key == (view_layer, f"{socket}_Inv"):
                        related_node.location = 660, sep_node.location.y
                    elif key == (view_layer, f"{socket}_Combine"):
                        related_node.location = 820, sep_node.location.y
                y_offset += (sep_node.dimensions.y + 20) * self.addon_prefs.Arrange_Scale_Param
        return y_offset
    
    def _arrange_normalize_nodes(self, node_tree, render_node, view_layer, y_offset):
        """Arrange Normalize nodes."""
        for node in reversed(node_tree.nodes):
            if (
                identity(node)[0] == render_node.layer
                and node.type == "NORMALIZE"
            ):
                node.location = 660, (
                    render_node.location.y
                    - render_node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + node.dimensions.y * self.addon_prefs.Arrange_Scale_Param
                    + y_offset
                )
    
    def arrange_data_horizontal(self):
        """Move DATA layer nodes to right side of non-DATA layers"""
        DATA_LAYER_X_OFFSET = 2070
        
        data_layers = [
            node for node in self.node_tree.nodes
            if node.type == "R_LAYERS" and is_data_layer(node.layer)
        ]
        
        y_position = 0
        spacing = BlenderCompat.node_spacing
        
        for render_node in data_layers:
            old_x, old_y = render_node.location.x, render_node.location.y
            render_node.location = DATA_LAYER_X_OFFSET, y_position
            
            x_offset = DATA_LAYER_X_OFFSET - old_x
            y_offset = y_position - old_y
            
            view_layer = render_node.layer
            for child in self.node_tree.nodes:
                if child.type != "R_LAYERS" and identity(child)[0] == view_layer:
                    child.location = (child.location.x + x_offset, child.location.y + y_offset)
            
            y_position -= (render_node.dimensions.y + spacing) * self.addon_prefs.Arrange_Scale_Param
    
    def frame_data_layers(self):
        """Create frame for DATA layers"""
        do = any(v.name.startswith(DATA_LAYER_PREFIX) for v in self.scene.view_layers)
        
        if do:
            label = f"Industrial AOV Connector DATA Layers{DATA_LAYER_PREFIX}"
            frame = next((n for n in self.node_tree.nodes
                          if n.type == "FRAME" and n.label == label), None)
            if frame is None:
                frame = self.node_tree.nodes.new("NodeFrame")
                frame.name = "DataFramE"
                frame.label = label
                frame.use_custom_color = True
                frame.color = (0.04, 0.04, 0.227)
            for node in self.node_tree.nodes:
                if (identity(node)[0] or "").startswith(DATA_LAYER_PREFIX) and node.parent != frame:
                    node.parent = frame
    
    def rename_outputs(self):
        """Rename output slots to Nuke-compatible names"""
        for node in self.node_tree.nodes:
            if node.type == "OUTPUT_FILE" and identity(node)[0] is not None:
                for slot in CompositorHelper.get_slots(node):
                    slot.name = output_slot_name(slot.name, self.addon_prefs.Use_Old_Layer_Naming)
