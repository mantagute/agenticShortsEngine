"""Headless Blender 3D studio prototype for automated 9:16 Shorts.

Builds a procedural dark broadcast studio scene with 3 stylized 3D character
busts, glowing desk/monitor accents, 3-point + neon rim lighting, animated
lip-sync/blinking/head-nod keyframes, and multi-camera cuts — with zero
external assets required.

Usage:
    blender --background --python scripts/blender_3d_prototype.py -- \
        --output storage/blender_3d_test.mp4 --seconds 5 --fps 30
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path
from typing import Any

import bpy  # type: ignore[import-not-found]


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments passed after Blender's `--` separator."""
    argv = sys.argv
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="ASE Headless Blender 3D Prototype")
    parser.add_argument(
        "--output",
        default="storage/blender_3d_test.mp4",
        help="Output MP4 path.",
    )
    parser.add_argument("--seconds", type=float, default=5.0, help="Clip duration in seconds.")
    parser.add_argument("--fps", type=int, default=30, help="Frames per second.")
    parser.add_argument("--width", type=int, default=1080, help="Render width (px).")
    parser.add_argument("--height", type=int, default=1920, help="Render height (px).")
    return parser.parse_args(script_args)


def clear_scene() -> None:
    """Reset the Blender scene to a clean empty state."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(
    name: str,
    color: tuple[float, float, float, float],
    roughness: float = 0.42,
    metallic: float = 0.0,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
) -> Any:
    """Create a Principled BSDF material with optional emission glow."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        return mat
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission_color is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission_color
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def assign_material(obj: Any, mat: Any) -> None:
    """Assign a single material slot to a mesh object."""
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)


def set_smooth(obj: Any) -> None:
    """Apply smooth shading to polygons on a mesh object."""
    for poly in obj.data.polygons:
        poly.use_smooth = True


def configure_render(
    width: int,
    height: int,
    fps: int,
    total_frames: int,
    output_path: Path,
) -> str:
    """Configure EEVEE/Workbench renderer and H.264 MP4 output settings."""
    scene = bpy.context.scene
    render = scene.render
    render.resolution_x = width
    render.resolution_y = height
    render.resolution_percentage = 100
    render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames

    engine_items = [item.identifier for item in render.bl_rna.properties["engine"].enum_items]
    if "BLENDER_EEVEE_NEXT" in engine_items:
        render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in engine_items:
        render.engine = "BLENDER_EEVEE"
    else:
        render.engine = "BLENDER_WORKBENCH"

    if hasattr(scene, "eevee"):
        eevee = scene.eevee
        if hasattr(eevee, "taa_render_samples"):
            eevee.taa_render_samples = 16
        if hasattr(eevee, "use_bloom"):
            eevee.use_bloom = True

    output_path.parent.mkdir(parents=True, exist_ok=True)
    render.filepath = str(output_path.resolve())
    render.image_settings.file_format = "FFMPEG"
    render.ffmpeg.format = "MPEG4"
    render.ffmpeg.codec = "H264"
    render.ffmpeg.constant_rate_factor = "MEDIUM"
    render.ffmpeg.ffmpeg_preset = "REALTIME"

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.015, 0.02, 0.04, 1.0)
        bg.inputs["Strength"].default_value = 0.6

    return str(render.engine)


def add_light(
    name: str,
    light_type: str,
    location: tuple[float, float, float],
    energy: float,
    color: tuple[float, float, float],
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    size: float = 2.0,
) -> Any:
    """Create and position a studio light."""
    light_data = bpy.data.lights.new(name=name, type=light_type)
    light_data.energy = energy
    light_data.color = color
    if light_type == "AREA":
        light_data.size = size
    light_obj = bpy.data.objects.new(name=name, object_data=light_data)
    bpy.context.collection.objects.link(light_obj)
    light_obj.location = location
    light_obj.rotation_euler = tuple(math.radians(a) for a in rotation_deg)
    return light_obj


def build_studio_environment() -> None:
    """Build dark studio backdrop, monitor screen, broadcast desk, and neon edge."""
    backdrop_mat = make_material("BackdropMat", (0.025, 0.032, 0.06, 1.0), roughness=0.78)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=10.0, depth=12.0, location=(0.0, 0.0, 3.0)
    )
    backdrop = bpy.context.active_object
    backdrop.name = "StudioBackdrop"
    backdrop.scale = (1.1, 0.85, 1.0)
    set_smooth(backdrop)
    assign_material(backdrop, backdrop_mat)

    # Glowing background monitor panel behind the trio.
    frame_mat = make_material(
        "MonitorFrame", (0.04, 0.045, 0.07, 1.0), roughness=0.35, metallic=0.6
    )
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 3.4, 2.35))
    monitor_frame = bpy.context.active_object
    monitor_frame.name = "MonitorFrame"
    monitor_frame.scale = (4.6, 0.14, 2.55)
    assign_material(monitor_frame, frame_mat)

    screen_mat = make_material(
        "MonitorScreen",
        (0.05, 0.14, 0.34, 1.0),
        roughness=0.25,
        emission_color=(0.14, 0.38, 0.92, 1.0),
        emission_strength=1.4,
    )
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 3.24, 2.35))
    screen = bpy.context.active_object
    screen.name = "MonitorScreen"
    screen.rotation_euler = (math.radians(90), 0.0, 0.0)
    screen.scale = (4.25, 2.25, 1.0)
    assign_material(screen, screen_mat)

    # Broadcast desk and neon edge strip.
    desk_mat = make_material("DeskMat", (0.035, 0.038, 0.055, 1.0), roughness=0.28, metallic=0.25)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -0.55, 0.45))
    desk = bpy.context.active_object
    desk.name = "BroadcastDesk"
    desk.scale = (5.4, 1.2, 0.9)
    assign_material(desk, desk_mat)

    neon_mat = make_material(
        "DeskNeon",
        (1.0, 0.32, 0.34, 1.0),
        roughness=0.2,
        emission_color=(1.0, 0.25, 0.28, 1.0),
        emission_strength=6.0,
    )
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.16, 0.89))
    neon_strip = bpy.context.active_object
    neon_strip.name = "DeskNeonStrip"
    neon_strip.scale = (5.35, 0.03, 0.035)
    assign_material(neon_strip, neon_mat)

    # 3-point + dual neon rim lights.
    add_light(
        "KeyLight", "AREA", (0.0, -3.6, 3.4), 190.0, (1.0, 0.95, 0.90), (58, 0, 0), size=2.8
    )
    add_light(
        "FillLight", "AREA", (-3.2, -2.0, 2.2), 75.0, (0.55, 0.72, 1.0), (68, 0, -52), size=2.2
    )
    add_light(
        "RimWarm", "AREA", (2.8, 1.9, 2.7), 160.0, (1.0, 0.36, 0.30), (118, 0, 145), size=1.8
    )
    add_light(
        "RimCool", "AREA", (-2.8, 1.9, 2.7), 140.0, (0.28, 0.88, 0.80), (118, 0, -145), size=1.8
    )


def build_character_bust(
    name: str,
    x_pos: float,
    accent_color: tuple[float, float, float, float],
    skin_color: tuple[float, float, float, float],
    hair_color: tuple[float, float, float, float],
    speaking_start: int,
    speaking_end: int,
    total_frames: int,
) -> dict[str, Any]:
    """Create a stylized 3D character bust with animated mouth, eyes, and head nod."""
    root = bpy.data.objects.new(f"{name}_Root", None)
    bpy.context.collection.objects.link(root)
    root.location = (x_pos, 0.0, 1.0)

    skin_mat = make_material(f"{name}_Skin", skin_color, roughness=0.48)
    jacket_mat = make_material(f"{name}_Jacket", accent_color, roughness=0.55)
    hair_mat = make_material(f"{name}_Hair", hair_color, roughness=0.52)
    eye_white_mat = make_material(f"{name}_EyeWhite", (0.96, 0.97, 0.99, 1.0), roughness=0.2)
    pupil_mat = make_material(f"{name}_Pupil", (0.04, 0.04, 0.06, 1.0), roughness=0.12)
    mouth_mat = make_material(f"{name}_Mouth", (0.22, 0.05, 0.06, 1.0), roughness=0.6)
    mic_mat = make_material(f"{name}_Mic", (0.12, 0.13, 0.16, 1.0), roughness=0.35, metallic=0.8)

    # Torso / shoulders.
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=28, ring_count=20, radius=0.48, location=(0, 0, 0.18)
    )
    torso = bpy.context.active_object
    torso.name = f"{name}_Torso"
    torso.scale = (1.05, 0.62, 0.95)
    set_smooth(torso)
    assign_material(torso, jacket_mat)
    torso.parent = root

    # Head pivot for talking nod motion.
    head_pivot = bpy.data.objects.new(f"{name}_HeadPivot", None)
    bpy.context.collection.objects.link(head_pivot)
    head_pivot.location = (0.0, 0.0, 0.62)
    head_pivot.parent = root

    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=32, ring_count=24, radius=0.40, location=(0, 0, 0.36)
    )
    head = bpy.context.active_object
    head.name = f"{name}_Head"
    head.scale = (0.92, 0.96, 1.06)
    set_smooth(head)
    assign_material(head, skin_mat)
    head.parent = head_pivot

    # Stylized hair cap.
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=28, ring_count=18, radius=0.415, location=(0, 0.05, 0.48)
    )
    hair = bpy.context.active_object
    hair.name = f"{name}_Hair"
    hair.scale = (0.96, 1.02, 0.80)
    set_smooth(hair)
    assign_material(hair, hair_mat)
    hair.parent = head_pivot

    # Eyes & eyebrows (parented so blinking scales naturally).
    eye_pivots: list[Any] = []
    for side, sx in (("L", -0.145), ("R", 0.145)):
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=16, ring_count=12, radius=0.075, location=(sx, -0.34, 0.41)
        )
        eye = bpy.context.active_object
        eye.name = f"{name}_Eye_{side}"
        set_smooth(eye)
        assign_material(eye, eye_white_mat)
        eye.parent = head_pivot
        eye_pivots.append(eye)

        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=14, ring_count=10, radius=0.036, location=(sx, -0.405, 0.41)
        )
        pupil = bpy.context.active_object
        pupil.name = f"{name}_Pupil_{side}"
        set_smooth(pupil)
        assign_material(pupil, pupil_mat)
        pupil.parent = head_pivot

        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sx, -0.365, 0.505))
        brow = bpy.context.active_object
        brow.name = f"{name}_Brow_{side}"
        brow.scale = (0.13, 0.04, 0.026)
        brow.rotation_euler = (0.0, math.radians(-8 if side == "L" else 8), 0.0)
        assign_material(brow, hair_mat)
        brow.parent = head_pivot

    # Nose.
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=14, ring_count=12, radius=0.048, location=(0, -0.39, 0.32)
    )
    nose = bpy.context.active_object
    nose.name = f"{name}_Nose"
    set_smooth(nose)
    assign_material(nose, skin_mat)
    nose.parent = head_pivot

    # Animated mouth (lip-sync scale Z keyframes).
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, -0.36, 0.21))
    mouth = bpy.context.active_object
    mouth.name = f"{name}_Mouth"
    mouth.scale = (0.15, 0.05, 0.024)
    assign_material(mouth, mouth_mat)
    mouth.parent = head_pivot

    # Desk microphone in front of each host.
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=16, radius=0.022, depth=0.32, location=(x_pos, -0.78, 1.06)
    )
    mic_stand = bpy.context.active_object
    mic_stand.name = f"{name}_MicStand"
    assign_material(mic_stand, mic_mat)

    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=16, ring_count=12, radius=0.055, location=(x_pos, -0.72, 1.24)
    )
    mic_head = bpy.context.active_object
    mic_head.name = f"{name}_MicHead"
    mic_head.scale = (0.95, 1.35, 0.95)
    set_smooth(mic_head)
    assign_material(mic_head, mic_mat)

    # Keyframe lip-sync and subtle head-nod motion.
    for frame in range(1, total_frames + 1, 3):
        is_speaking = speaking_start <= frame <= speaking_end
        if is_speaking:
            phase = frame * 0.65
            open_amount = 0.024 + 0.068 * abs(math.sin(phase))
            nod_x = math.radians(4.5 * math.sin(frame * 0.28))
            nod_z = math.radians(3.5 * math.cos(frame * 0.16))
        else:
            open_amount = 0.020
            nod_x = math.radians(1.2 * math.sin(frame * 0.08 + x_pos))
            nod_z = math.radians(1.8 * math.cos(frame * 0.06))

        mouth.scale.z = open_amount
        mouth.keyframe_insert(data_path="scale", frame=frame)
        head_pivot.rotation_euler = (nod_x, 0.0, nod_z)
        head_pivot.keyframe_insert(data_path="rotation_euler", frame=frame)

    # Blink every ~65 frames.
    blink_frame = 32 + int(abs(x_pos) * 14)
    while blink_frame < total_frames - 4:
        for eye in eye_pivots:
            eye.scale.z = 1.0
            eye.keyframe_insert(data_path="scale", frame=blink_frame - 2)
            eye.scale.z = 0.12
            eye.keyframe_insert(data_path="scale", frame=blink_frame)
            eye.scale.z = 1.0
            eye.keyframe_insert(data_path="scale", frame=blink_frame + 2)
        blink_frame += 65

    return {"root": root, "head": head_pivot, "mouth": mouth}


def setup_animated_camera(total_frames: int) -> None:
    """Create a 9:16 camera with establishing push-in, close-up, and reaction cuts."""
    cam_data = bpy.data.cameras.new(name="StudioCamera")
    cam_data.lens = 42.0
    cam_obj = bpy.data.objects.new(name="StudioCamera", object_data=cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    target = bpy.data.objects.new("CameraTarget", None)
    bpy.context.collection.objects.link(target)
    target.location = (0.0, 0.0, 1.85)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    cut1 = max(1, total_frames // 3)
    cut2 = max(cut1 + 1, (2 * total_frames) // 3)

    # Shot 1: Wide establishing push-in on all 3 hosts.
    cam_obj.location = (0.0, -5.6, 2.05)
    target.location = (0.0, 0.0, 1.85)
    cam_obj.keyframe_insert(data_path="location", frame=1)
    target.keyframe_insert(data_path="location", frame=1)

    cam_obj.location = (0.0, -4.7, 2.02)
    target.location = (0.0, 0.0, 1.88)
    cam_obj.keyframe_insert(data_path="location", frame=cut1 - 1)
    target.keyframe_insert(data_path="location", frame=cut1 - 1)

    # Shot 2: Close-up on center speaker (River / Sol).
    cam_obj.location = (0.0, -2.85, 2.05)
    target.location = (0.0, 0.0, 1.98)
    cam_obj.keyframe_insert(data_path="location", frame=cut1)
    target.keyframe_insert(data_path="location", frame=cut1)

    cam_obj.location = (0.12, -2.65, 2.06)
    target.location = (0.0, 0.0, 1.98)
    cam_obj.keyframe_insert(data_path="location", frame=cut2 - 1)
    target.keyframe_insert(data_path="location", frame=cut2 - 1)

    # Shot 3: Reaction cut to right host (Steve / Carlão).
    cam_obj.location = (1.35, -3.15, 2.06)
    target.location = (1.18, 0.0, 1.95)
    cam_obj.keyframe_insert(data_path="location", frame=cut2)
    target.keyframe_insert(data_path="location", frame=cut2)

    cam_obj.location = (1.28, -2.90, 2.06)
    target.location = (1.18, 0.0, 1.95)
    cam_obj.keyframe_insert(data_path="location", frame=total_frames)
    target.keyframe_insert(data_path="location", frame=total_frames)

    # Make cut keyframes constant for crisp broadcast camera switching.
    for obj in (cam_obj, target):
        if obj.animation_data and obj.animation_data.action:
            for fcurve in obj.animation_data.action.fcurves:
                for kp in fcurve.keyframe_points:
                    if int(round(kp.co.x)) in {cut1 - 1, cut2 - 1}:
                        kp.interpolation = "CONSTANT"


def main() -> None:
    """Build the studio scene and render the benchmark clip."""
    args = parse_args()
    total_frames = max(15, int(round(args.seconds * args.fps)))
    output_path = Path(args.output)

    clear_scene()
    engine = configure_render(args.width, args.height, args.fps, total_frames, output_path)
    build_studio_environment()

    cut1 = max(1, total_frames // 3)
    cut2 = max(cut1 + 1, (2 * total_frames) // 3)

    # Left: Brad / Enzo (gold accent).
    build_character_bust(
        name="Brad_Enzo",
        x_pos=-1.18,
        accent_color=(0.96, 0.77, 0.26, 1.0),
        skin_color=(0.88, 0.70, 0.56, 1.0),
        hair_color=(0.14, 0.10, 0.08, 1.0),
        speaking_start=1,
        speaking_end=cut1 - 1,
        total_frames=total_frames,
    )
    # Center: River / Sol (crimson accent).
    build_character_bust(
        name="River_Sol",
        x_pos=0.0,
        accent_color=(0.96, 0.28, 0.30, 1.0),
        skin_color=(0.82, 0.62, 0.48, 1.0),
        hair_color=(0.18, 0.07, 0.09, 1.0),
        speaking_start=1,
        speaking_end=cut2 - 1,
        total_frames=total_frames,
    )
    # Right: Steve / Carlão (mint accent).
    build_character_bust(
        name="Steve_Carlao",
        x_pos=1.18,
        accent_color=(0.33, 0.94, 0.77, 1.0),
        skin_color=(0.76, 0.55, 0.42, 1.0),
        hair_color=(0.08, 0.08, 0.09, 1.0),
        speaking_start=cut2,
        speaking_end=total_frames,
        total_frames=total_frames,
    )

    setup_animated_camera(total_frames)

    started = time.perf_counter()
    bpy.ops.render.render(animation=True)
    elapsed = time.perf_counter() - started
    print(
        f"[ASE Blender Prototype] Rendered {total_frames} frames "
        f"({args.width}x{args.height} @ {args.fps}fps, engine={engine}) "
        f"to {output_path} in {elapsed:.2f}s"
    )


if __name__ == "__main__":
    main()
