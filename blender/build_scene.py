"""
Exemple : une petite scène animée, rendue en 1920x1080 (séquence PNG).

Exécution (Blender ouvert, addon MCP démarré) :
    python blender/blender_bridge.py --run blender/build_scene.py

Les images sont écrites dans OUTPUT_DIR, un chemin lu par Blender lui-même :
il doit exister sur la machine où tourne Blender. Pour un MP4 :
    ffmpeg -framerate 30 -i OUTPUT_DIR/frame_%04d.png -c:v libx264 -pix_fmt yuv420p out.mp4

Le script est exécuté dans l'espace de noms de l'addon, où `bpy` est déjà disponible.
"""

import math
import os

import bpy

OUTPUT_DIR = os.path.join(os.path.expanduser("~"), "blender_frames")
FRAMES = 90          # 3 s à 30 fps
FPS = 30
SAMPLES = 32         # Cycles : plus bas = plus rapide, plus bruité

os.makedirs(OUTPUT_DIR, exist_ok=True)

# Repart d'une scène vide (les objets, pas les réglages de l'addon).
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()

# Sol
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
ground = bpy.context.active_object
mat = bpy.data.materials.new("Sol")
mat.diffuse_color = (0.8, 0.8, 0.8, 1.0)
ground.data.materials.append(mat)

# Sphère qui décrit un cercle
bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0, 0, 1))
ball = bpy.context.active_object
ball_mat = bpy.data.materials.new("Balle")
ball_mat.diffuse_color = (0.9, 0.2, 0.1, 1.0)
ball.data.materials.append(ball_mat)
for frame in range(1, FRAMES + 1):
    angle = 2 * math.pi * (frame - 1) / FRAMES
    ball.location = (2.5 * math.cos(angle), 2.5 * math.sin(angle), 1.0)
    ball.keyframe_insert(data_path="location", frame=frame)

# Lumière et caméra
bpy.ops.object.light_add(type="SUN", location=(4, -4, 8))
bpy.context.active_object.data.energy = 3.0
bpy.ops.object.camera_add(location=(7, -7, 4), rotation=(math.radians(70), 0, math.radians(45)))
bpy.context.scene.camera = bpy.context.active_object

# Réglages de rendu
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = SAMPLES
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
