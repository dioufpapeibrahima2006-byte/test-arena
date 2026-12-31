"""
Animation verticale de 60 s (720x1280, 24 fps) : des sphères colorées traversent
des anneaux posés sur des panneaux sombres. Chaque traversée déclenche un flash
et une légère secousse de caméra. Style « short » : aplats, émissions, fond noir.

Rendu avec le module bpy (voir blender/run_headless.py). Variables d'environnement :
  SHORT_OUT          dossier des PNG (défaut ~/blender_shorts)
  SHORT_FIRST/END    plage de frames à rendre (test rapide)
  SHORT_SAMPLES      échantillons Cycles (défaut 2)
"""

import math
import os
import random

import bpy
from mathutils import Vector

OUT = os.environ.get("SHORT_OUT", os.path.join(os.path.expanduser("~"), "blender_shorts"))
FIRST = int(os.environ.get("SHORT_FIRST", "1"))
END = int(os.environ.get("SHORT_END", "0"))
SAMPLES = int(os.environ.get("SHORT_SAMPLES", "2"))

W, H, FPS = 720, 1280, 24
TOTAL = FPS * 60          # 1440 frames
BEAT = 36                 # 1,5 s par beat
START = 12
N_BEATS = 38
PALETTE = [(1.0, 0.25, 0.45), (0.2, 0.85, 1.0), (1.0, 0.85, 0.25),
           (0.55, 1.0, 0.45), (0.8, 0.45, 1.0), (1.0, 0.55, 0.15)]
random.seed(7)

os.makedirs(OUT, exist_ok=True)
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = False
scene.render.resolution_x = W
scene.render.resolution_y = H
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = FIRST
scene.frame_end = END or TOTAL
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "Standard"   # couleurs saturées, sans courbe de tonalité
scene.render.filepath = os.path.join(OUT, "f_")

world = bpy.data.worlds.new("Fond")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.02, 0.02, 0.04, 1.0)
scene.world = world


def emit_mat(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat, em


cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 50
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
CAM_HOME = Vector((0.0, -14.0, 0.0))
cam.location = CAM_HOME
cam.rotation_euler = (math.radians(90), 0.0, 0.0)   # regarde vers +Y
scene.camera = cam

panel_mat, _ = emit_mat("Panneau", (0.12, 0.12, 0.2), 0.6)


def key_loc(obj, frame, loc):
    obj.location = Vector(loc)
    obj.keyframe_insert(data_path="location", frame=frame)


def key_scale(obj, frame, s):
    obj.scale = (s, s, s)
    obj.keyframe_insert(data_path="scale", frame=frame)


def key_strength(em, frame, value):
    em.inputs["Strength"].default_value = value
    em.inputs["Strength"].keyframe_insert(data_path="default_value", frame=frame)


def add_beat(i):
    f0 = START + i * BEAT
    fi = f0 + 24                              # instant de l'impact
    color = PALETTE[i % len(PALETTE)]
    hx, hz = random.uniform(-1.4, 1.4), random.uniform(-1.4, 1.4)

    # Panneau
    bpy.ops.mesh.primitive_plane_add(size=7, location=(0, 0, 0))
    panel = bpy.context.active_object
    panel.name = f"Panneau_{i}"
    panel.rotation_euler = (math.radians(90), 0, 0)
    panel.data.materials.append(panel_mat)
    key_scale(panel, f0 - 6, 0.001)
    key_scale(panel, f0, 1.0)
    key_scale(panel, fi - 1, 1.0)
    key_scale(panel, fi + 2, 1.07)
    key_scale(panel, fi + 6, 1.0)
    key_scale(panel, f0 + BEAT - 7, 1.0)
    key_scale(panel, f0 + BEAT - 6, 0.001)

    # Anneau autour du trou
    ring_mat, ring_em = emit_mat(f"Anneau_{i}", color, 1.0)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.1, minor_radius=0.07,
                                     location=(hx, 0.0, hz))
    ring = bpy.context.active_object
    ring.name = f"Anneau_{i}"
    ring.rotation_euler = (math.radians(90), 0, 0)
    ring.data.materials.append(ring_mat)
    key_scale(ring, f0 - 6, 0.001)
    key_scale(ring, f0, 1.0)
    key_scale(ring, f0 + BEAT - 7, 1.0)
    key_scale(ring, f0 + BEAT - 6, 0.001)
    key_strength(ring_em, f0, 1.0)
    key_strength(ring_em, fi + 2, 2.5)
    key_strength(ring_em, fi + 9, 1.0)

    # Sphère qui traverse
    sph_mat, _ = emit_mat(f"Boule_{i}", color, 1.2)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=32, ring_count=16,
                                         location=(hx * 1.8, -9.0, hz * 1.8))
    ball = bpy.context.active_object
    ball.name = f"Boule_{i}"
    ball.data.materials.append(sph_mat)
    key_scale(ball, f0 - 1, 0.001)
    key_scale(ball, f0, 0.5)
    key_scale(ball, fi + 6, 0.5)
    key_scale(ball, fi + 12, 0.001)
    key_loc(ball, f0, (hx * 1.8, -9.0, hz * 1.8))
    key_loc(ball, fi, (hx, 0.0, hz))
    key_loc(ball, fi + 12, (hx * 1.3, 6.0, hz * 1.3))

    # Secousse de caméra à l'impact
    shake = Vector((random.uniform(-0.2, 0.2), 0.0, random.uniform(-0.2, 0.2)))
    key_loc(cam, fi - 1, CAM_HOME)
    key_loc(cam, fi + 2, CAM_HOME + shake)
    key_loc(cam, fi + 8, CAM_HOME)


for i in range(N_BEATS):
    add_beat(i)

print(f"Scène prête : {N_BEATS} beats, frames {scene.frame_start}-{scene.frame_end}")
print("Rendu ...")
bpy.ops.render.render(animation=True)
print("Terminé.")
