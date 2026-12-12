"""True 3D animated Blender engineering story for the 1,800-year-old Kallanai Dam.

Features:
- Riverbed geological cutaway (dark firm bedrock + golden shifting sand + green banks)
- Animated failing straight wall collapsing on shifting sand (Beat 3)
- Rolling granite boulders splashing into the river & sinking down through sand to bedrock (Beats 4-5)
- Interlocking dry-stone curved 329m dam assembly (Beat 6)
- Hydraulic split flow: emerald irrigation water to delta farms vs flood spillway (Beats 7-8)
- Rigged Chola engineer mannequin (Xbot_mannequin.glb) surveying the river (Beat 2)

Run via:
  blender -b --gpu-backend opengl --python kallanai_3d.py -- <timeline.json> <frames_dir> [preview]
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

THIS_DIR = Path(__file__).resolve().parent
PIPELINE_DIR = THIS_DIR.parent
STUDIO_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from model_tools import import_glb

FPS = 20


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(
    name: str,
    color: tuple[float, float, float],
    roughness: float = 0.5,
    emission: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
    metallic: float = 0.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
    bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def _set_smooth(obj: bpy.types.Object) -> None:
    for p in obj.data.polygons:
        p.use_smooth = True


def _add_box(
    name: str,
    loc: tuple[float, float, float],
    scale: tuple[float, float, float],
    mat: bpy.types.Material,
    rot_z: float = 0.0,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.rotation_euler = (0.0, 0.0, rot_z)
    obj.data.materials.append(mat)
    return obj


def _add_boulder(
    name: str,
    loc: tuple[float, float, float],
    radius: float,
    mat: bpy.types.Material,
    seed: int = 1,
) -> bpy.types.Object:
    rng = random.Random(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=radius, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    for v in obj.data.vertices:
        jitter = 0.82 + 0.34 * rng.random()
        v.co *= jitter
    obj.scale = (
        0.9 + 0.25 * rng.random(),
        0.9 + 0.25 * rng.random(),
        0.68 + 0.22 * rng.random(),
    )
    obj.rotation_euler = (
        rng.uniform(0, 3.14),
        rng.uniform(0, 3.14),
        rng.uniform(0, 3.14),
    )
    obj.data.materials.append(mat)
    return obj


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

    # Warm golden-twilight sky backdrop
    world = bpy.data.worlds.new("KallanaiWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.075, 0.125, 1.0)
        bg.inputs["Strength"].default_value = 1.0

    # Cinematic 3-point + sun lighting
    sun_data = bpy.data.lights.new("SunKey", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = (1.0, 0.90, 0.72)
    sun = bpy.data.objects.new("SunKey", sun_data)
    sun.rotation_euler = (math.radians(48), math.radians(-22), math.radians(32))
    bpy.context.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("SkyFill", type="AREA")
    fill_data.energy = 240
    fill_data.color = (0.45, 0.78, 1.0)
    fill_data.size = 6.0
    fill = bpy.data.objects.new("SkyFill", fill_data)
    fill.location = (-4.5, -5.0, 5.5)
    fill.rotation_euler = (math.radians(45), 0.0, math.radians(-35))
    bpy.context.collection.objects.link(fill)

    # Materials
    bedrock_mat = make_mat("BedrockMat", (0.14, 0.15, 0.18), roughness=0.85)
    sand_mat = make_mat("SandMat", (0.78, 0.62, 0.36), roughness=0.78)
    grass_mat = make_mat("GrassMat", (0.16, 0.44, 0.20), roughness=0.68)
    farm_mat = make_mat("FarmGreenMat", (0.22, 0.62, 0.24), roughness=0.60)
    granite_mat = make_mat("GraniteMat", (0.46, 0.45, 0.43), roughness=0.65)
    granite_dark_mat = make_mat("GraniteDarkMat", (0.34, 0.33, 0.32), roughness=0.70)
    test_wall_mat = make_mat("TestWallMat", (0.74, 0.56, 0.44), roughness=0.55)
    water_mat = make_mat(
        "WaterMat",
        (0.08, 0.48, 0.72),
        roughness=0.12,
        emission=(0.05, 0.30, 0.50),
        emission_strength=0.30,
    )
    if hasattr(water_mat, "surface_render_method"):
        water_mat.surface_render_method = "BLENDED"
    water_mat.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.62
    foam_mat = make_mat(
        "FoamMat",
        (0.65, 0.92, 1.0),
        roughness=0.18,
        emission=(0.45, 0.88, 1.0),
        emission_strength=1.8,
    )
    canal_flow_mat = make_mat(
        "CanalFlowMat",
        (0.22, 0.88, 0.58),
        roughness=0.15,
        emission=(0.18, 0.85, 0.52),
        emission_strength=2.0,
    )
    king_gold_mat = make_mat("CholaGoldMat", (0.85, 0.64, 0.24), roughness=0.28, metallic=0.65)
    king_cloth_mat = make_mat("CholaClothMat", (0.68, 0.16, 0.18), roughness=0.45)

    # 1. Geological Cutaway Diorama Base (front cutaway face at y = -1.35, leaving front boulders half-exposed!)
    _add_box("BedrockLayer", (0.0, 1.55, -1.25), (14.0, 5.8, 0.70), bedrock_mat)
    _add_box("SandLayer", (0.0, 1.55, -0.55), (14.0, 5.8, 0.72), sand_mat)

    # Far lush riverbank (+Y) and downstream split delta farms (+X, +Y)
    _add_box("NorthBank", (-1.5, 3.15, 0.12), (11.0, 2.8, 0.65), grass_mat)
    _add_box("DeltaDividerIsland", (3.8, -0.1, 0.08), (4.6, 1.25, 0.55), grass_mat)
    _add_box("DeltaFarmPatch1", (4.5, 3.15, 0.16), (4.5, 2.8, 0.68), farm_mat)
    _add_box("DeltaFarmPatch2", (4.6, 3.15, 0.26), (3.8, 2.1, 0.52), farm_mat)

    # River Water Sheet + Split Streams
    _add_box("RiverWater", (-0.8, 0.20, -0.02), (12.4, 3.1, 0.24), water_mat)
    _add_box("CanalWater", (3.6, 1.35, -0.04), (5.2, 1.5, 0.22), water_mat, rot_z=math.radians(16))
    _add_box("SpillwayWater", (3.6, -0.95, -0.06), (5.2, 1.3, 0.22), water_mat, rot_z=math.radians(-14))

    b1_s, b1_e = b_range("beat_01")
    b2_s, b2_e = b_range("beat_02")
    b3_s, b3_e = b_range("beat_03")
    b4_s, b4_e = b_range("beat_04")
    b5_s, b5_e = b_range("beat_05")
    b6_s, b6_e = b_range("beat_06")
    b7_s, b7_e = b_range("beat_07")
    b8_s, b8_e = b_range("beat_08")

    # 2. Chola King / Engineer Mannequin on the North Bank (Beat 2)
    xbot_glb = STUDIO_ROOT / "models" / "characters" / "Xbot_mannequin.glb"
    xbot_objs = import_glb(xbot_glb, collection_name="CholaKing")
    arm = next((o for o in xbot_objs if o.type == "ARMATURE"), None)
    for o in list(xbot_objs):
        if o.type == "MESH" and "icosphere" in o.name.lower():
            bpy.data.objects.remove(o, do_unlink=True)
            xbot_objs.remove(o)
    if arm:
        arm.location = (-2.6, 2.15, 0.45)
        arm.rotation_euler = (0.0, 0.0, math.radians(-125))
        arm.scale = (0.58, 0.58, 0.58)
        for o in xbot_objs:
            if o.type == "MESH":
                o.data.materials.clear()
                o.data.materials.append(king_cloth_mat if "surface" in o.name.lower() else king_gold_mat)

    # 3. Failing Straight Test Wall on Shifting Sand (Beat 3)
    test_blocks = []
    for i in range(4):
        blk = _add_box(
            f"TestWall_{i}",
            (-1.2, -0.75 + i * 0.50, 0.14),
            (0.45, 0.46, 0.72),
            test_wall_mat,
        )
        blk.scale = (0.001, 0.001, 0.001)
        blk.keyframe_insert(data_path="scale", frame=1)
        blk.keyframe_insert(data_path="scale", frame=max(1, b3_s - 4))
        blk.scale = (0.45, 0.46, 0.72)
        blk.keyframe_insert(data_path="scale", frame=b3_s + 4)
        blk.keyframe_insert(data_path="location", frame=b3_s + 12)
        blk.keyframe_insert(data_path="rotation_euler", frame=b3_s + 12)
        # Undercut and topple downstream (+X)
        blk.location = (-0.55 + i * 0.08, -0.75 + i * 0.50, -0.22)
        blk.rotation_euler = (0.12 * (i - 1.5), math.radians(68), 0.25)
        blk.keyframe_insert(data_path="location", frame=b3_e - 4)
        blk.keyframe_insert(data_path="rotation_euler", frame=b3_e - 4)
        blk.scale = (0.001, 0.001, 0.001)
        blk.keyframe_insert(data_path="scale", frame=min(total_frames, b3_e + 4))
        test_blocks.append(blk)

    # 4. Curved Kallanai Foundation Boulders (front boulder sits right on y=-1.38 cutaway slice!)
    num_boulders = 11
    boulders = []
    for i in range(num_boulders):
        frac = i / (num_boulders - 1)
        y_pos = -1.38 + frac * 3.15
        x_curve = 0.25 + 0.60 * math.sin(frac * math.pi)
        b = _add_boulder(f"FoundBoulder_{i}", (x_curve - 0.5, 2.5, 0.9), 0.36, granite_mat, seed=10 + i)

        b.location = (x_curve, y_pos, -0.58)
        b.scale = (1.05, 1.05, 0.85)
        b.keyframe_insert(data_path="location", frame=1)
        b.keyframe_insert(data_path="scale", frame=1)
        b.keyframe_insert(data_path="location", frame=b1_e)
        b.keyframe_insert(data_path="scale", frame=b1_e)

        b.scale = (0.001, 0.001, 0.001)
        b.keyframe_insert(data_path="scale", frame=b2_s)
        b.keyframe_insert(data_path="scale", frame=b3_e)

        # Beat 4: Roll off far bank (+Y) into rushing water
        roll_f = min(total_frames, b4_s + i * 3)
        b.location = (x_curve - 0.35, 2.35, 0.85)
        b.scale = (1.05, 1.05, 0.85)
        b.keyframe_insert(data_path="location", frame=roll_f)
        b.keyframe_insert(data_path="scale", frame=roll_f)
        b.location = (x_curve, y_pos, -0.05)
        b.rotation_euler = (1.2, 2.1, 0.8)
        b.keyframe_insert(data_path="location", frame=min(total_frames, roll_f + 14))
        b.keyframe_insert(data_path="rotation_euler", frame=min(total_frames, roll_f + 14))

        # Beat 5: Sink down through golden sand until locked on dark bedrock (-0.58)
        b.keyframe_insert(data_path="location", frame=b5_s)
        b.location = (x_curve, y_pos, -0.58)
        b.keyframe_insert(data_path="location", frame=min(total_frames, b5_s + 26 + (i % 4) * 4))
        boulders.append((b, x_curve, y_pos))

    # 5. Upper Interlocking Dry-Stone Barrage (tall curved dam rising cleanly above water)
    for layer in range(3):
        for i in range(14):
            frac = i / 13.0
            y_pos = -1.38 + frac * 3.18
            x_curve = 0.25 + 0.60 * math.sin(frac * math.pi) + (0.14 if layer == 0 else -0.04 * layer)
            z_final = -0.16 + layer * 0.24
            mat = granite_dark_mat if (i + layer) % 2 == 0 else granite_mat
            st = _add_boulder(f"WedgeStone_{layer}_{i}", (x_curve, y_pos, z_final), 0.26, mat, seed=100 + layer * 20 + i)

            # Beat 1 hero shot: dam already standing
            st.keyframe_insert(data_path="location", frame=1)
            st.keyframe_insert(data_path="scale", frame=1)
            st.keyframe_insert(data_path="scale", frame=b1_e)

            # Hidden during Beats 2-5
            st.scale = (0.001, 0.001, 0.001)
            st.keyframe_insert(data_path="scale", frame=b2_s)
            st.keyframe_insert(data_path="scale", frame=max(1, b6_s - 2))

            # Beat 6: Drop & wedge tightly onto sunken boulders
            drop_f = min(total_frames - 2, b6_s + layer * 10 + i * 2)
            st.location = (x_curve, y_pos, z_final + 1.35)
            st.scale = (0.85, 0.92, 0.65)
            st.keyframe_insert(data_path="location", frame=drop_f)
            st.keyframe_insert(data_path="scale", frame=drop_f)
            st.location = (x_curve, y_pos, z_final)
            st.keyframe_insert(data_path="location", frame=min(total_frames, drop_f + 11))

    # 6. Animated Flowing Water & Split-Canal Droplets (continuous life across entire video!)
    for d_idx in range(28):
        lane = (d_idx % 7) - 3
        y0 = lane * 0.48
        is_farm = d_idx % 2 == 0
        bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.075, location=(-5.0, y0, 0.16))
        drop = bpy.context.active_object
        drop.name = f"FlowDrop_{d_idx}"
        drop.data.materials.append(canal_flow_mat if is_farm else foam_mat)
        drop.scale = (1.8, 0.85, 0.55)

        period = 44
        phase = (d_idx * 7) % period
        for f in range(1, total_frames + 1, 4):
            t_cycle = ((f + phase) % period) / float(period)
            x_val = -5.2 + t_cycle * 10.6
            if x_val < 0.8:
                y_val = y0 + 0.12 * math.sin(t_cycle * 6.28 + d_idx)
                z_val = 0.18
            elif is_farm:
                # Nudged gently left into green delta canals
                progress = (x_val - 0.8) / 4.6
                y_val = y0 * (1.0 - 0.5 * progress) + progress * 1.45
                z_val = 0.15
            else:
                # Spills safely right into Kollidam flood channel
                progress = (x_val - 0.8) / 4.6
                y_val = y0 * (1.0 - 0.5 * progress) - progress * 1.65
                z_val = 0.14
            drop.location = (x_val, y_val, z_val)
            drop.keyframe_insert(data_path="location", frame=f)

    # 7. Continuous 3D Camera Choreography across all 8 Beats
    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    cam_data = bpy.data.cameras.new("MainCam")
    cam_data.lens = 40.0
    cam = bpy.data.objects.new("MainCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    choreo = [
        ("beat_01", (-3.8, -4.6, 2.2), (-2.2, -3.8, 1.5), (0.4, 0.0, 0.1)),
        ("beat_02", (-4.4, 0.5, 1.55), (-3.7, 1.2, 1.35), (-2.5, 2.0, 0.95)),
        ("beat_03", (-1.4, -3.5, 0.55), (-0.7, -3.1, 0.40), (-0.9, 0.0, -0.15)),
        ("beat_04", (-1.6, -4.4, 1.95), (-0.4, -4.1, 1.35), (0.3, 0.4, 0.25)),
        ("beat_05", (-0.2, -4.1, -0.35), (0.6, -3.8, -0.45), (0.25, -1.1, -0.45)),
        ("beat_06", (1.6, -3.8, 1.35), (2.4, -3.3, 1.75), (0.5, 0.0, 0.05)),
        ("beat_07", (0.8, -5.8, 5.2), (1.8, -5.0, 5.6), (2.2, 0.0, 0.0)),
        ("beat_08", (-2.6, -5.4, 2.8), (-4.2, -5.8, 3.4), (1.0, 0.0, 0.15)),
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

    frames_dir.mkdir(parents=True, exist_ok=True)
    if preview_only:
        sample_frames = [f_at(1.5), f_at(13.5), f_at(26.5), f_at(40.0)]
        for idx, fr in enumerate(sample_frames, 1):
            scene.frame_set(fr)
            scene.render.filepath = str(frames_dir / f"preview_k_{idx:02d}.png")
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
