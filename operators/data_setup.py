# SPDX-License-Identifier: GPL-3.0-or-later
"""Manual DATA setup. These functions never build compositor nodes."""

from collections import Counter
from pathlib import Path
from uuid import uuid4
from zlib import crc32

import bpy

from ..constants import DATA_LAYER_PREFIX, DATA_LAYER_SUFFIX
from ..core.node_builder import is_data_layer


MATERIALS = {
    "Pure Diffuse Material": ("override--exP", {}),
    "Antialias Depth Material": ("Depth_AA--exP", {"Depth_AA$$aoP": "VALUE"}),
    "Antialias Position Material": ("Position_AA--exP", {"Position_AA$$aoP": "COLOR"}),
    "Antialias Depth & Position Material": (
        "PositionDepth_AA--exP", {"Depth_AA$$aoP": "VALUE", "Position_AA$$aoP": "COLOR"}
    ),
}
SOURCE_ID = "_iac_source_id"
OWNER_ID = "_iac_owner_id"
LAST_SOURCE = "_iac_source_name"


def data_layer_name(source):
    name = DATA_LAYER_PREFIX + source + DATA_LAYER_SUFFIX
    # The generic "Brand New DATA Viewlayer" command reserves Dedicated.
    if source != "Dedicated" and len(name.encode("utf-8")) <= 63:
        return name
    raw = source.encode("utf-8")
    tail = f"_{crc32(raw):08x}{DATA_LAYER_SUFFIX}"
    limit = 63 - len((DATA_LAYER_PREFIX + tail).encode("utf-8"))
    return DATA_LAYER_PREFIX + raw[:limit].decode("utf-8", "ignore") + tail


def load_material(kind):
    name = MATERIALS[kind][0]
    material = bpy.data.materials.get(name)
    if material is None:
        path = Path(__file__).resolve().parents[1] / "asset.blend"
        with bpy.data.libraries.load(str(path), link=False) as (available, requested):
            if name not in available.materials:
                raise ValueError(f"{name} missing from {path}")
            requested.materials = [name]
        material = requested.materials[0]
    if material is None:
        raise ValueError(f"Cannot load {name}")
    return material


def configure_aovs(layer, kind):
    wanted = {"Pref": "COLOR", **MATERIALS[kind][1]}
    for aov in list(layer.aovs):
        if aov.name in {"Depth_AA$$aoP", "Position_AA$$aoP"} and aov.name not in wanted:
            layer.aovs.remove(aov)
    for name, data_type in wanted.items():
        aov = layer.aovs.get(name)
        if aov is None:
            aov = layer.aovs.add()
            aov.name = name
        aov.type = data_type


def sync_collections(source, target):
    # Parent exclusion can propagate down the tree. Apply children afterwards.
    children = {child.collection: child for child in target.children}
    for src in source.children:
        dst = children.get(src.collection)
        if dst is None:
            continue
        for attr in ("exclude", "holdout", "indirect_only", "hide_viewport"):
            value = getattr(src, attr)
            if getattr(dst, attr) != value:
                setattr(dst, attr, value)
        sync_collections(src, dst)


def _world_users_missing():
    # Native View Layer COPY can leave a World with fewer users than actual
    # scene references. Replacing an override could then orphan the original.
    refs = Counter()
    for scene in bpy.data.scenes:
        refs[scene.world] += 1
        refs.update(layer.world_override for layer in scene.view_layers)
    return any(w and w.users < count + int(w.use_fake_user) for w, count in refs.items())


def load_data_world():
    """Reuse a local IAC preset without claiming a user's identically named World."""
    for world in bpy.data.worlds:
        if world.library or world.get("_iac_blank_world") != 1 or world.lightgroup:
            continue
        if world.animation_data or (bpy.app.version < (5, 0, 0) and not world.use_nodes):
            continue
        tree = world.node_tree
        if not tree or tree.animation_data or len(tree.nodes) != 2 or len(tree.links) != 1:
            continue
        link = tree.links[0]
        bg = link.from_node
        if (bg.type == "BACKGROUND" and link.to_node.type == "OUTPUT_WORLD"
                and not (bg.mute or link.is_muted or link.to_node.mute)
                and link.to_socket.identifier == "Surface"
                and bg.inputs["Strength"].default_value == 0
                and not any(bg.inputs["Color"].default_value[:3])):
            if _world_users_missing():
                # A real library append rebuilds ID user counts in 4.5 and
                # ICP 5.3. Keep the existing preset, discard only our import.
                temporary = _append_data_world()
                bpy.data.worlds.remove(temporary, do_unlink=False)
            return world
    return _append_data_world()


def _append_data_world():
    path = Path(__file__).resolve().parents[1] / "asset.blend"
    with bpy.data.libraries.load(str(path), link=False) as (available, requested):
        if "World--exP" not in available.worlds:
            raise ValueError(f"World--exP missing from {path}")
        requested.worlds = ["World--exP"]
    world = requested.worlds[0]
    if world is None:
        raise ValueError("Cannot load World--exP")
    if _world_users_missing():
        bpy.data.worlds.remove(world, do_unlink=False)
        raise RuntimeError("World reference counts are inconsistent. Save and reopen the file.")
    return world


def disable_data_volumes(target, world=None):
    """Disable grid volumes, volume passes and World fog only for the DATA layer."""
    target.world_override = world if world is not None else load_data_world()
    target.use_volumes = False
    for prop in (
        "use_pass_atmosphere", "use_pass_volume_direct", "use_pass_volume_indirect",
        "use_pass_volume_scatter", "use_pass_volume_transmit", "use_pass_volume_majorant",
    ):
        if getattr(target.cycles, prop, False):
            setattr(target.cycles, prop, False)


def optimize_passes(scene, source, target):
    # Preserve Combined and technical passes used by the DATA output.
    for suffix in (
        "ambient_occlusion", "emit", "environment", "shadow",
        "diffuse_direct", "diffuse_indirect", "diffuse_color",
        "glossy_direct", "glossy_indirect", "glossy_color",
        "transmission_direct", "transmission_indirect", "transmission_color",
        "subsurface_direct", "subsurface_indirect", "subsurface_color",
    ):
        prop = "use_pass_" + suffix
        if getattr(target, prop, False):
            setattr(target, prop, False)
    for prop in (
        "use_lightgroup_light_pass_aovs", "use_pass_shadow_catcher", "use_denoising",
        "denoising_store_motion_passes",
    ):
        if getattr(target.cycles, prop, False):
            setattr(target.cycles, prop, False)
    if not scene.IDS_ArtDepth:
        target.cycles.denoising_store_passes = False
    if hasattr(target, "use_deep"):
        target.use_deep = False
    for group in list(target.lightgroups):
        target.lightgroups.remove(group)
    crypto_on_rgba = scene.IDS_SepCryptO and scene.IDS_UseAdvCrypto
    for channel in ("object", "material", "asset"):
        prop = "use_pass_cryptomatte_" + channel
        setattr(target, prop, not crypto_on_rgba and getattr(source, prop))


def _pairs(layers):
    """Pair by saved identity first. Only adopt an unmarked exact name."""
    sources = [v for v in layers if not is_data_layer(v.name)]
    targets = [v for v in layers if is_data_layer(v.name)]
    used = set()
    result = []
    for source in sources:
        uid = source.get(SOURCE_ID)
        matches = [d for d in targets if uid and d.get(OWNER_ID) == uid]
        # Blender COPY also copies custom properties. Resolve duplicates only
        # when the previous source name identifies the original unambiguously.
        if matches and sum(v.get(SOURCE_ID) == uid for v in sources) > 1:
            matches = [d for d in matches if d.get(LAST_SOURCE) == source.name]
        expected = data_layer_name(source.name)
        exact = layers.get(expected)
        if len(matches) > 1:
            matches = [d for d in matches if d.name == expected]
            if not matches:
                result.append((source, None, True))
                continue
        target = matches[0] if matches else exact
        conflict = (
            (target is not None and target.get(OWNER_ID) and not matches)
            or (exact is not None and target != exact)
            or expected in used
        )
        used.add(expected)
        result.append((source, target, bool(conflict)))
    return result


def copy_layer(window, source):
    window.view_layer = source
    # Native COPY on 4.5 and ICP 5.3 copies the World pointer without
    # incrementing its users. Assign it through RNA on both layers instead.
    world = source.world_override
    if world:
        source.world_override = None
    try:
        result = bpy.ops.scene.view_layer_add(type="COPY")
    finally:
        if world:
            source.world_override = world
    if "FINISHED" not in result or window.view_layer == source:
        raise RuntimeError(f"Cannot copy {source.name}")
    if world:
        window.view_layer.world_override = world
    return window.view_layer


def setup_layers(context, current_only, report):
    scene = context.scene
    window = context.window
    original = window.view_layer
    pairs = _pairs(scene.view_layers)
    if current_only:
        pairs = [(s, d, c) for s, d, c in pairs if original in (s, d)]
        if len(pairs) != 1:
            report({"WARNING"}, bpy.app.translations.pgettext("No matching source view layer"))
            return {"CANCELLED"}

    translate = bpy.app.translations.pgettext
    pending = []
    for source, target, conflict in pairs:
        if conflict:
            report({"WARNING"}, f"DATA layer conflict: {source.name}")
            continue
        if target is not None:
            # A renamed source and a COPY whose original was deleted can
            # carry identical metadata. Require a DATA-side update to rebind.
            if target.get(LAST_SOURCE, source.name) != source.name and not (
                current_only and original == target
            ):
                message = translate("Source changed. Run Update Current on {layer} to pair with {source}")
                report({"WARNING"}, message.format(layer=target.name, source=source.name))
                continue
        pending.append((source, target))

    created = updated = 0
    if not pending:
        if not pairs:
            report({"WARNING"}, translate("No matching source view layer"))
        return {"CANCELLED"}
    changed = False
    try:
        world = load_data_world()
        material = load_material(scene.IDS_DataMatType) if scene.IDS_SetupMaterial else None
        for source, target in pending:
            expected = data_layer_name(source.name)
            if target is None:
                target = copy_layer(window, source)
                changed = True
                created += 1
                if SOURCE_ID in target:
                    del target[SOURCE_ID]
            else:
                updated += 1
            changed = True
            if target.name != expected:
                target.name = expected
            uid = target.get(OWNER_ID) or uuid4().hex
            source[SOURCE_ID] = uid
            target[OWNER_ID] = uid
            target[LAST_SOURCE] = source.name
            disable_data_volumes(target, world)
            if scene.IDS_SetupCollections:
                sync_collections(source.layer_collection, target.layer_collection)
            if material is not None:
                target.material_override = material
            if scene.IDS_SetupAOVs:
                configure_aovs(target, scene.IDS_DataMatType)
            if scene.IDS_SetupOptimize:
                optimize_passes(scene, source, target)
            if scene.IDS_SetupSamples:
                target.samples = scene.IDS_SetupSampleCount
            target.update_render_passes()
    except (RuntimeError, ValueError, TypeError, OSError, AttributeError) as exc:
        # Retain undo for partial batches, including changes to pre-existing layers.
        report({"WARNING" if changed else "ERROR"}, f"DATA setup stopped: {exc}")
        return {"FINISHED"} if changed else {"CANCELLED"}
    finally:
        if window.view_layer != original:
            window.view_layer = original

    message = translate("DATA layers created: {created}, updated: {updated}, skipped: {skipped}")
    report({"INFO"}, message.format(created=created, updated=updated, skipped=len(pairs) - len(pending)))
    return {"FINISHED"}
