"""
Exemple : une sphère métallique animée sur un sol, rendue en 1920x1080 (séquence PNG).

Exécution avec Blender ouvert et l'addon MCP démarré :
    python blender/blender_bridge.py --run blender/build_scene.py

Exécution sans interface (module bpy) :
    python blender/run_headless.py blender/build_scene.py

Les images sont écrites dans OUTPUT_DIR, un chemin lu par Blender lui-même.
Pour un MP4 :
    ffmpeg -framerate 30 -i OUTPUT_DIR/frame_%04d.png -c:v libx264 -pix_fmt yuv420p out.mp4

Le script est exécuté dans l'espace de noms de Blender, où `bpy` est déjà disponible.
"""

import math
import os

import bpy

OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "blender_frames")
FRAMES = 48          # 1,6 s à 30 fps (rendu CPU)
FPS = 30
SAMPLES = 8          # Cycles : plus haut = plus propre, plus lent

os.makedirs(OUTPUT_DIR, exist_ok=True)

# Repart d'une scène vide.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()


def material(name, color, metallic=0.0, roughness=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


# Sol
bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
ground = bpy.context.active_object
ground.data.materials.append(material("Sol", (0.85, 0.85, 0.88), roughness=0.9))

# Sphère métallique qui décrit un cercle
bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=96, ring_count=48, location=(0, 0, 1))
ball = bpy.context.active_object
bpy.ops.object.shade_smooth()
ball.data.materials.append(material("Metal", (0.95, 0.55, 0.25), metallic=1.0, roughness=0.18))
for frame in range(1, FRAMES + 1):
    angle = 2 * math.pi * (frame - 1) / FRAMES
    ball.location = (2.5 * math.cos(angle), 2.5 * math.sin(angle), 1.0)
    ball.keyframe_insert(data_path="location", frame=frame)

# Lumières
bpy.ops.object.light_add(type="SUN", location=(4, -4, 8))
bpy.context.active_object.data.energy = 4.0
bpy.context.active_object.rotation_euler = (math.radians(50), math.radians(10), math.radians(30))
bpy.ops.object.light_add(type="AREA", location=(-5, 5, 6))
bpy.context.active_object.data.energy = 300.0
bpy.context.active_object.data.size = 6.0

# Caméra qui vise toujours le centre de la scène
bpy.ops.object.empty_add(location=(0, 0, 1))
target = bpy.context.active_object
bpy.ops.object.camera_add(location=(8, -8, 5))
camera = bpy.context.active_object
track = camera.constraints.new(type="TRACK_TO")
track.target = target
track.track_axis = "TRACK_NEGATIVE_Z"
track.up_axis = "UP_Y"
bpy.context.scene.camera = camera

# Fond : dégradé sombre
world = bpy.data.worlds.new("Fond")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.05, 0.06, 0.1, 1.0)
bpy.context.scene.world = world

# Réglages de rendu
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.render.resolution_x = 1920
scene.render.resolution_y = 1080
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = FRAMES
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = os.path.join(OUTPUT_DIR, "frame_")

print(f"Rendu de {FRAMES} images dans {OUTPUT_DIR} ...")
bpy.ops.render.render(animation=True)
print("Terminé.")
