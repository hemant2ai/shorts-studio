"""Reusable Blender (bpy) helpers for importing, normalizing, and slicing GLB models."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import bpy
from mathutils import Vector


def import_glb(
    glb_path: str | Path,
    keep_keywords: Iterable[str] | None = None,
    collection_name: str | None = None,
) -> list[bpy.types.Object]:
    """Import a GLB file and optionally keep only objects matching keywords."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    imported = [o for o in bpy.data.objects if o not in before]

    keywords = [k.lower() for k in keep_keywords] if keep_keywords else None
    kept: list[bpy.types.Object] = []
    for obj in imported:
        if obj.type == "MESH" and (
            keywords is None or any(k in obj.name.lower() for k in keywords)
        ):
            kept.append(obj)
        elif obj.type == "ARMATURE" and keywords is None:
            kept.append(obj)
        else:
            bpy.data.objects.remove(obj, do_unlink=True)

    if collection_name:
        col = bpy.data.collections.get(collection_name) or bpy.data.collections.new(
            collection_name
        )
        if col.name not in bpy.context.scene.collection.children:
            bpy.context.scene.collection.children.link(col)
        for obj in kept:
            for old_col in list(obj.users_collection):
                old_col.objects.unlink(obj)
            col.objects.link(obj)

    return kept


def world_bounds(objs: Iterable[bpy.types.Object]) -> tuple[Vector, Vector, Vector, Vector]:
    """Return (min_vec, max_vec, center_vec, size_vec) across all mesh objects."""
    meshes = [o for o in objs if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx, (mn + mx) * 0.5, mx - mn


def clear_parent_keep_transform(objs: Iterable[bpy.types.Object]) -> None:
    """Bake world transforms and clear GLTF parent empties for clean direct positioning."""
    for obj in objs:
        mat_world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mat_world


def transform_group(
    objs: Iterable[bpy.types.Object],
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> None:
    """Translate by offset then uniformly scale around the origin."""
    off = Vector(offset)
    for obj in objs:
        obj.location = (obj.location + off) * scale
        obj.scale = obj.scale * scale


def set_smooth_and_material(
    objs: Iterable[bpy.types.Object],
    mat: bpy.types.Material,
) -> None:
    """Enable smooth shading and replace materials on all mesh objects."""
    for obj in objs:
        if obj.type != "MESH":
            continue
        for poly in obj.data.polygons:
            poly.use_smooth = True
        obj.data.materials.clear()
        obj.data.materials.append(mat)
