"""Blender integration helpers for scene generation and rendering."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Iterable

from engine.system import find_blender


BLENDER_SCRIPT = r'''
import bpy
import sys
import json

config = json.loads(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = int(config.get("width", 1920))
scene.render.resolution_y = int(config.get("height", 1080))
scene.render.resolution_percentage = 100
scene.render.fps = int(config.get("fps", 24))
scene.frame_start = 1
scene.frame_end = int(config.get("frames", 24))

scene.render.engine = "BLENDER_EEVEE_NEXT" if hasattr(bpy.types, "RenderSettings") and "BLENDER_EEVEE_NEXT" in dir(bpy.types.RenderSettings) else "BLENDER_EEVEE"
world = bpy.data.worlds.new("SovereignWorld")
world.use_nodes = False
world.color = (0.035, 0.045, 0.08)
scene.world = world

bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
subject = bpy.context.object
subject.name = "SovereignOriginalCharacter"
subject.scale = (0.65, 0.65, 1.25)
subject.data.materials.append(bpy.data.materials.new(name="CharacterMaterial"))
subject.data.materials[0].diffuse_color = (0.20, 0.55, 0.75, 1)

bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -1.25))

bpy.ops.object.light_add(type="AREA", location=(4, -4, 6))
key = bpy.context.object
key.data.energy = 800
key.data.size = 5

bpy.ops.object.camera_add(location=(7, -9, 5))
camera = bpy.context.object
camera.rotation_euler = (0.72, 0, 0.65)
scene.camera = camera

output_dir = config["output_dir"].replace("\\\\", "/")
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = output_dir + "/frame_"
bpy.ops.wm.save_as_mainfile(filepath=config["blend_path"])
bpy.ops.render.render(write_still=True)
'''


def render_preview(output_dir: str, width: int = 1920, height: int = 1080, frames: int = 24) -> dict:
    blender = find_blender()
    if not blender:
        return {"ok": False, "error": "Blender tidak ditemukan. Pasang Blender atau set SOVEREIGN_STUDIO_BLENDER."}
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    config = {
        "width": width,
        "height": height,
        "fps": 24,
        "frames": frames,
        "output_dir": str(target),
        "blend_path": str(target / "sovereign_preview.blend"),
    }
    script_path = target / "_sovereign_blender_preview.py"
    script_path.write_text(BLENDER_SCRIPT, encoding="utf-8")
    proc = subprocess.run(
        [blender, "-b", "--python", str(script_path), "--", json.dumps(config)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "log": (proc.stdout or "")[-5000:],
        "blend": str(target / "sovereign_preview.blend"),
    }
