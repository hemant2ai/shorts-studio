"""True 3D animated Blender scene using real anatomical GLB models.

Imports real anatomical skull + teeth (skull_and_teeth.glb) and CC0 sculpted
brain (brain.glb), cuts away the camera-side cranial wall, and animates blood
vessel constriction/dilation, pressure rings, trigeminal nerve pulses, frost
crystals, and tongue motion synced to timeline.json.

Run via:
  blender -b --gpu-backend opengl --python brain_freeze_3d.py -- <timeline.json> <frames_dir> [preview]
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

THIS_DIR = Path(__file__).resolve().parent
PIPELINE_DIR = THIS_DIR.parent
STUDIO_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from model_tools import (
    clear_parent_keep_transform,
    import_glb,
    set_smooth_and_material,
    transform_group,
)

FPS = 20


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_principled_mat(
    name: str,
    color: tuple[float, float, float],
    roughness: float = 0.35,
    emission: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
    coat: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = coat
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_smooth_curve(
    name: str,
    points: list[tuple[float, float, float]],
    bevel_depth: float,
    mat: bpy.types.Material,
) -> bpy.types.Object:
    curve_data = bpy.data.curves.new(name=name, type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.resolution_u = 16
    curve_data.bevel_depth = bevel_depth
    curve_data.bevel_resolution = 6
    curve_data.use_fill_caps = True

    spline = curve_data.splines.new("NURBS")
    spline.points.add(len(points) - 1)
    for idx, p in enumerate(points):
        spline.points[idx].co = (p[0], p[1], p[2], 1.0)
    spline.use_endpoint_u = True

    obj = bpy.data.objects.new(name, curve_data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def _set_smooth(obj: bpy.types.Object) -> None:
    for poly in obj.data.polygons:
        poly.use_smooth = True


def _eval_catmull(points: list[Vector], t: float) -> Vector:
    if len(points) < 2:
        return points[0]
    t = max(0.0, min(1.0, t))
    segs = len(points) - 1
    scaled = t * segs
    idx = min(segs - 1, int(scaled))
    lt = scaled - idx
    p0 = points[max(0, idx - 1)]
    p1 = points[idx]
    p2 = points[min(segs, idx + 1)]
    p3 = points[min(segs, idx + 2)]
    lt2 = lt * lt
    lt3 = lt2 * lt
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * lt
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * lt2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * lt3
    )


def build_scene(timeline_path: Path, frames_dir: Path, preview_only: bool = False) -> None:
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    total_dur = float(timeline["total_duration"])
    total_frames = max(20, int(math.ceil(total_dur * FPS)))
    beats_by_id = {b["id"]: b for b in timeline["beats"]}

    def f_at(sec: float) -> int:
        return max(1, min(total_frames, int(round(sec * FPS)) + 1))

    def b_range(bid: str) -> tuple[int, int]:
        b = beats_by_id[bid]
        return f_at(float(b["start"])), f_at(float(b["end"]))

    clear_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 540
    scene.render.resolution_y = 960
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.image_settings.file_format = "PNG"

    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 4
        scene.eevee.use_raytracing = False
        scene.eevee.use_shadows = False

    # Deep dark slate studio backdrop
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.012, 0.020, 0.038, 1.0)
        bg.inputs["Strength"].default_value = 1.0

    # High-contrast 3-point studio lighting
    def add_light(
        name: str,
        loc: tuple[float, float, float],
        rot_deg: tuple[float, float, float],
        energy: float,
        color: tuple[float, float, float],
        size: float,
    ) -> None:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = loc
        lobj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        bpy.context.collection.objects.link(lobj)

    add_light("KeyLight", (-3.8, -4.2, 3.6), (55, 0, -40), 340, (0.96, 0.98, 1.0), 3.0)
    add_light("RimCyan", (4.2, 2.8, 2.4), (72, 0, 128), 260, (0.25, 0.80, 1.0), 2.8)
    add_light("FillWarm", (2.8, -3.5, -1.6), (108, 0, 38), 115, (1.0, 0.78, 0.65), 3.0)

    # Materials
    bone_mat = make_principled_mat("BoneMat", (0.86, 0.83, 0.76), roughness=0.42, coat=0.10)
    teeth_mat = make_principled_mat("TeethMat", (0.96, 0.95, 0.90), roughness=0.18, coat=0.35)
    brain_mat = make_principled_mat("BrainMat", (0.93, 0.50, 0.56), roughness=0.34, coat=0.20)
    stem_mat = make_principled_mat("StemMat", (0.88, 0.62, 0.64), roughness=0.38)
    palate_mat = make_principled_mat("PalateMat", (0.88, 0.36, 0.42), roughness=0.32, coat=0.15)
    tongue_mat = make_principled_mat(
        "TongueMat",
        (0.96, 0.48, 0.28),
        roughness=0.28,
        emission=(1.0, 0.44, 0.16),
        emission_strength=0.25,
    )
    vessel_mat = make_principled_mat(
        "VesselMat",
        (0.88, 0.06, 0.10),
        roughness=0.20,
        emission=(0.95, 0.08, 0.10),
        emission_strength=0.55,
        coat=0.40,
    )
    blood_mat = make_principled_mat(
        "BloodSurgeMat",
        (1.0, 0.14, 0.12),
        roughness=0.12,
        emission=(1.0, 0.20, 0.12),
        emission_strength=4.0,
    )
    ice_mat = make_principled_mat(
        "IceMat",
        (0.30, 0.90, 1.0),
        roughness=0.10,
        emission=(0.24, 0.88, 1.0),
        emission_strength=2.8,
    )
    nerve_mat = make_principled_mat(
        "NerveMat",
        (1.0, 0.85, 0.10),
        roughness=0.18,
        emission=(1.0, 0.84, 0.10),
        emission_strength=1.8,
    )
    nerve_pulse_mat = make_principled_mat(
        "NervePulseMat",
        (1.0, 0.95, 0.35),
        roughness=0.10,
        emission=(1.0, 0.90, 0.20),
        emission_strength=6.5,
    )
    pressure_mat = make_principled_mat(
        "PressureMat",
        (1.0, 0.20, 0.16),
        roughness=0.18,
        emission=(1.0, 0.16, 0.12),
        emission_strength=4.2,
    )
    forehead_pain_mat = make_principled_mat(
        "ForeheadPainMat",
        (1.0, 0.26, 0.08),
        roughness=0.30,
        emission=(1.0, 0.24, 0.08),
        emission_strength=0.0,
    )

    # 1. Import Real Anatomical Skull + Teeth (scaled 10x, centered at origin)
    skull_glb = STUDIO_ROOT / "models" / "anatomy" / "skull_and_teeth.glb"
    skull_raw = import_glb(skull_glb, collection_name="Skull")
    clear_parent_keep_transform(skull_raw)

    # Drop facial muscles and hide left-side (-X) cranial wall to create clean 3D cutaway
    cutaway_hide = {"parietal bone.001", "temporal bone.001", "zygomatic bone.001", "sphenoid bone.l"}
    skull_bones = []
    teeth_objs = []
    for o in skull_raw:
        low = o.name.lower()
        if "muscle" in low or low in cutaway_hide:
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        if any(t in low for t in ("incisor", "canine", "premolar", "molar")):
            teeth_objs.append(o)
        else:
            skull_bones.append(o)

    all_skull = skull_bones + teeth_objs
    transform_group(all_skull, offset=(0.0, 0.0, -1.601), scale=10.0)
    set_smooth_and_material(skull_bones, bone_mat)
    set_smooth_and_material(teeth_objs, teeth_mat)

    # Smooth low-poly bone facets with Subdivision Surface (level 1)
    for o in skull_bones:
        sub = o.modifiers.new("BoneSubsurf", type="SUBSURF")
        sub.levels = 1
        sub.render_levels = 1

    # Slightly open the lower jaw (Mandible + lower teeth) so the mouth cutaway & tongue stay clear
    lower_jaw = [o for o in all_skull if "mandible" in o.name.lower() or o.name.lower().startswith("lower ")]
    for o in lower_jaw:
        o.location.z -= 0.14
        o.location.y -= 0.04

    # Slice the left (-X) side of Frontal Bone slightly so brain & forehead nerve are clear from -X camera
    for o in skull_bones:
        if "frontal bone" in o.name.lower():
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.mesh.bisect(
                plane_co=(-0.05, 0.0, 0.0),
                plane_no=(1.0, 0.0, 0.0),
                clear_inner=True,
                use_fill=False,
            )
            bpy.ops.object.mode_set(mode="OBJECT")

    # 2. Import Real CC0 Sculpted Brain (aligned inside cranial vault)
    brain_glb = STUDIO_ROOT / "models" / "anatomy" / "brain.glb"
    brain_objs = import_glb(brain_glb, collection_name="Brain")
    clear_parent_keep_transform(brain_objs)
    transform_group(brain_objs, offset=(0.0, 0.008, -0.025), scale=9.2)
    cereb = [o for o in brain_objs if "cerebral" in o.name.lower() or "cerebellar" in o.name.lower()]
    stems = [o for o in brain_objs if o not in cereb]
    set_smooth_and_material(cereb, brain_mat)
    set_smooth_and_material(stems, stem_mat)

    # 3. Coral Palate Tissue Pad + Animated Tongue inside Jaw (real-skull scaled coordinates)
    # Palatine bone is at y=-0.43, z=-0.37; Mandible at y=-0.43, z=-0.63
    palate = add_smooth_curve(
        "PalateTissue",
        [(0.0, -0.78, -0.44), (0.0, -0.52, -0.34), (0.0, -0.26, -0.36), (0.0, -0.10, -0.46)],
        bevel_depth=0.14,
        mat=palate_mat,
    )
    palate.scale = (1.35, 1.0, 0.45)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.22, location=(0.0, -0.48, -0.66))
    tongue = bpy.context.active_object
    tongue.name = "Tongue"
    tongue.scale = (0.78, 1.38, 0.34)
    tongue.rotation_euler = (math.radians(14), 0.0, 0.0)
    _set_smooth(tongue)
    tongue.data.materials.append(tongue_mat)

    b1_s, _ = b_range("beat_01")
    b2_s, b2_e = b_range("beat_02")
    b4_s, _ = b_range("beat_04")
    b5_s, _ = b_range("beat_05")
    b6_s, b6_e = b_range("beat_06")
    b7_s, _ = b_range("beat_07")
    b8_s, b8_e = b_range("beat_08")
    b9_s, b9_e = b_range("beat_09")

    tongue.keyframe_insert(data_path="location", frame=1)
    tongue.keyframe_insert(data_path="rotation_euler", frame=1)
    tongue.keyframe_insert(data_path="location", frame=max(1, b9_s - 3))
    tongue.keyframe_insert(data_path="rotation_euler", frame=max(1, b9_s - 3))
    tongue.location = (0.0, -0.46, -0.39)
    tongue.rotation_euler = (math.radians(-4), 0.0, 0.0)
    tongue.keyframe_insert(data_path="location", frame=min(total_frames, b9_s + 18))
    tongue.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, b9_s + 18))

    # 4. Palate Ice Crystals (appear in Beat 1, melt away in Beat 9)
    palate_ice_pts = [
        (0.0, -0.62, -0.44),
        (-0.14, -0.50, -0.43),
        (0.14, -0.48, -0.43),
        (-0.08, -0.34, -0.42),
        (0.10, -0.34, -0.42),
        (0.0, -0.42, -0.41),
    ]
    for idx, loc in enumerate(palate_ice_pts):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.052, location=loc)
        ice = bpy.context.active_object
        ice.name = f"PalateIce_{idx}"
        ice.scale = (0.001, 0.001, 0.001)
        ice.keyframe_insert(data_path="scale", frame=1)
        ice.scale = (1.0, 1.0, 1.0)
        ice.keyframe_insert(data_path="scale", frame=min(total_frames, b1_s + 12))
        ice.keyframe_insert(data_path="scale", frame=max(1, b9_s))
        ice.location = (loc[0], loc[1], loc[2] - 0.12)
        ice.scale = (0.001, 0.001, 0.001)
        ice.keyframe_insert(data_path="scale", frame=min(total_frames, b9_s + 20))
        ice.keyframe_insert(data_path="location", frame=min(total_frames, b9_s + 20))
        ice.data.materials.append(ice_mat)

    # Orbiting Brain Ice Crystals (Beat 2)
    for idx in range(10):
        ang = (idx / 10.0) * 2.0 * math.pi
        r = 0.92
        base_loc = (math.cos(ang) * r * 0.82, math.sin(ang) * r * 1.02, 0.56 + 0.18 * math.sin(idx * 1.7))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.048, location=base_loc)
        crys = bpy.context.active_object
        crys.name = f"BrainCrystal_{idx}"
        crys.scale = (0.001, 0.001, 0.001)
        crys.keyframe_insert(data_path="scale", frame=max(1, b2_s - 4))
        crys.scale = (1.0, 1.0, 1.0)
        crys.keyframe_insert(data_path="scale", frame=b2_s + 6)
        crys.keyframe_insert(data_path="location", frame=b2_s)
        crys.location = (base_loc[0] * 1.18, base_loc[1] * 1.18, base_loc[2] + 0.14)
        crys.rotation_euler = (1.5, 2.0, 1.2)
        crys.keyframe_insert(data_path="location", frame=b2_e)
        crys.keyframe_insert(data_path="rotation_euler", frame=b2_e)
        crys.scale = (0.001, 0.001, 0.001)
        crys.keyframe_insert(data_path="scale", frame=min(total_frames, b2_e + 6))
        crys.data.materials.append(ice_mat)

    # 5. Two Animated Arterial Blood Vessels Behind Palate up into Brain
    vessel_paths = [
        [(-0.10, -0.26, -0.52), (-0.11, -0.24, -0.20), (-0.09, -0.14, 0.08), (-0.14, -0.04, 0.36)],
        [(0.10, -0.26, -0.52), (0.11, -0.24, -0.20), (0.09, -0.14, 0.08), (0.14, -0.04, 0.36)],
    ]
    for idx, pts in enumerate(vessel_paths):
        v = add_smooth_curve(f"Artery_{idx}", pts, bevel_depth=0.036, mat=vessel_mat)
        v.data.keyframe_insert(data_path="bevel_depth", frame=1)
        v.data.keyframe_insert(data_path="bevel_depth", frame=max(1, b4_s - 3))
        v.data.bevel_depth = 0.010
        v.data.keyframe_insert(data_path="bevel_depth", frame=min(total_frames, b4_s + 14))
        v.data.keyframe_insert(data_path="bevel_depth", frame=max(1, b5_s - 2))
        v.data.bevel_depth = 0.072
        v.data.keyframe_insert(data_path="bevel_depth", frame=min(total_frames, b5_s + 12))
        v.data.bevel_depth = 0.038
        v.data.keyframe_insert(data_path="bevel_depth", frame=min(total_frames, b9_s + 12))

    for v_idx, pts in enumerate(vessel_paths):
        vec_pts = [Vector(p) for p in pts]
        for s_idx in range(7):
            bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.042, location=pts[0])
            bead = bpy.context.active_object
            bead.name = f"BloodBead_{v_idx}_{s_idx}"
            bead.data.materials.append(blood_mat)
            bead.scale = (0.001, 0.001, 0.001)
            sf = min(total_frames - 2, b5_s + s_idx * 6)
            ef = min(total_frames, sf + 18)
            bead.keyframe_insert(data_path="scale", frame=max(1, sf - 1))
            bead.scale = (1.15, 1.15, 1.35)
            bead.keyframe_insert(data_path="scale", frame=sf + 2)
            for step in range(8):
                frac = step / 7.0
                cf = min(total_frames, int(round(sf + frac * (ef - sf))))
                bead.location = _eval_catmull(vec_pts, frac)
                bead.keyframe_insert(data_path="location", frame=cf)
            bead.scale = (0.001, 0.001, 0.001)
            bead.keyframe_insert(data_path="scale", frame=min(total_frames, ef + 2))

    # 6. Concentric Red Pressure Rings Inside Skull (Beat 6)
    for r_idx in range(3):
        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.14,
            minor_radius=0.018,
            location=(-0.12, -0.10, 0.28),
            rotation=(0.0, math.radians(78), 0.0),
        )
        ring = bpy.context.active_object
        ring.name = f"PressureRing_{r_idx}"
        ring.data.materials.append(pressure_mat)
        ring.scale = (0.001, 0.001, 0.001)
        rf_s = min(total_frames - 2, b6_s + r_idx * 8)
        rf_e = min(total_frames, rf_s + 22)
        ring.keyframe_insert(data_path="scale", frame=max(1, rf_s - 1))
        ring.scale = (0.4, 0.4, 0.4)
        ring.keyframe_insert(data_path="scale", frame=rf_s + 2)
        ring.scale = (3.4, 3.4, 1.4)
        ring.keyframe_insert(data_path="scale", frame=rf_e)
        ring.scale = (0.001, 0.001, 0.001)
        ring.keyframe_insert(data_path="scale", frame=min(total_frames, rf_e + 2))

    # 7. Trigeminal Nerve on -X (Camera) Side + Traveling Pulses (Beats 7-8)
    nerve_branches = [
        [(-0.24, -0.24, -0.36), (-0.34, -0.34, -0.12), (-0.32, -0.56, 0.24), (-0.22, -0.76, 0.60)],
        [(-0.24, -0.24, -0.36), (-0.38, -0.44, -0.20), (-0.36, -0.68, -0.06)],
        [(-0.24, -0.24, -0.36), (-0.36, -0.42, -0.48), (-0.28, -0.64, -0.60)],
    ]
    for n_idx, pts in enumerate(nerve_branches):
        add_smooth_curve(f"Trigeminal_{n_idx}", pts, bevel_depth=0.015, mat=nerve_mat)

    main_nerve_pts = [Vector(p) for p in nerve_branches[0]]
    for p_idx in range(6):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=8, radius=0.036, location=nerve_branches[0][0])
        pulse = bpy.context.active_object
        pulse.name = f"NervePulse_{p_idx}"
        pulse.data.materials.append(nerve_pulse_mat)
        pulse.scale = (0.001, 0.001, 0.001)
        pf_s = min(total_frames - 2, b7_s + p_idx * 13)
        pf_e = min(total_frames, pf_s + 22)
        pulse.keyframe_insert(data_path="scale", frame=max(1, pf_s - 1))
        pulse.scale = (1.2, 1.2, 1.2)
        pulse.keyframe_insert(data_path="scale", frame=pf_s + 2)
        for step in range(8):
            frac = step / 7.0
            cf = min(total_frames, int(round(pf_s + frac * (pf_e - pf_s))))
            pulse.location = _eval_catmull(main_nerve_pts, frac)
            pulse.keyframe_insert(data_path="location", frame=cf)
        pulse.scale = (0.001, 0.001, 0.001)
        pulse.keyframe_insert(data_path="scale", frame=min(total_frames, pf_e + 2))

    # Forehead Pain Glow Halo (Beat 8)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=14, radius=0.26, location=(-0.12, -0.78, 0.58))
    halo = bpy.context.active_object
    halo.name = "ForeheadHalo"
    halo.scale = (0.001, 0.001, 0.001)
    halo.data.materials.append(forehead_pain_mat)
    forehead_em = forehead_pain_mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    halo.keyframe_insert(data_path="scale", frame=1)
    forehead_em.default_value = 0.0
    forehead_em.keyframe_insert(data_path="default_value", frame=max(1, b8_s - 3))
    halo.keyframe_insert(data_path="scale", frame=max(1, b8_s - 3))
    halo.scale = (1.0, 0.55, 0.80)
    halo.keyframe_insert(data_path="scale", frame=b8_s + 13)
    forehead_em.default_value = 3.5
    forehead_em.keyframe_insert(data_path="default_value", frame=b8_s + 13)
    halo.scale = (0.001, 0.001, 0.001)
    halo.keyframe_insert(data_path="scale", frame=min(total_frames, b8_e + 3))

    # 8. Smooth Continuous 3D Camera Choreography (facing open -X cutaway side)
    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    cam_data = bpy.data.cameras.new("MainCam")
    cam_data.lens = 45.0
    cam = bpy.data.objects.new("MainCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    choreo = [
        ("beat_01", (-3.1, -2.2, 0.15), (-2.5, -1.9, 0.10), (0.0, -0.15, 0.02)),
        ("beat_02", (-2.2, -1.8, 0.85), (-2.5, 1.4, 0.95), (0.0, 0.05, 0.42)),
        ("beat_03", (-1.8, -1.7, -0.32), (-1.4, -1.4, -0.38), (0.0, -0.45, -0.46)),
        ("beat_04", (-1.05, -0.95, -0.24), (-0.88, -0.78, -0.18), (0.0, -0.22, -0.24)),
        ("beat_05", (-0.92, -0.82, -0.14), (-1.35, -1.15, 0.12), (0.0, -0.14, 0.06)),
        ("beat_06", (-1.65, -1.35, 0.40), (-1.85, -1.45, 0.48), (-0.05, -0.05, 0.28)),
        ("beat_07", (-2.4, -1.7, 0.15), (-2.1, -2.2, 0.42), (-0.22, -0.42, 0.08)),
        ("beat_08", (-1.9, -2.2, 0.65), (-1.3, -2.5, 0.72), (-0.10, -0.52, 0.50)),
        ("beat_09", (-1.6, -1.5, -0.38), (-3.0, -2.2, 0.12), (0.0, -0.42, -0.48)),
    ]

    for bid, c_start, c_end, tgt in choreo:
        fs, fe = b_range(bid)
        cam.location = c_start
        cam.keyframe_insert(data_path="location", frame=fs)
        target.location = tgt
        target.keyframe_insert(data_path="location", frame=fs)
        cam.location = c_end
        cam.keyframe_insert(data_path="location", frame=fe)
        target.location = tgt
        target.keyframe_insert(data_path="location", frame=fe)

    for offset in range(2, min(12, b6_e - b6_s), 2):
        cf = b6_s + offset
        cam.location = (-1.70 + 0.04 * math.sin(offset * 2.1), -1.40, 0.44 + 0.04 * math.cos(offset * 2.7))
        cam.keyframe_insert(data_path="location", frame=cf)

    frames_dir.mkdir(parents=True, exist_ok=True)
    if preview_only:
        sample_frames = [f_at(1.2), f_at(12.2), f_at(18.8), f_at(30.5)]
        for idx, fr in enumerate(sample_frames, 1):
            scene.frame_set(fr)
            scene.render.filepath = str(frames_dir / f"preview3d_real_{idx:02d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        scene.render.filepath = str(frames_dir / "frame_")
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("Pass -- <timeline.json> <frames_dir> [preview]")
    args = argv[argv.index("--") + 1 :]
    t_path = Path(args[0]).resolve()
    f_dir = Path(args[1]).resolve()
    prev = len(args) > 2 and args[2] == "preview"
    build_scene(t_path, f_dir, preview_only=prev)
