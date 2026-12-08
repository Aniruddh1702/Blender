# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
This file does not run anything, its methods are accessed for tests by ``run_blender_setup.py``.
"""
import modules.ui_test_utils as ui

# -----------------------------------------------------------------------------
# Viewport Rendering


def _interactive_rendering(engine):
    import bpy
    e, _, window = ui.test_window()

    rd = window.scene.render
    rd.engine = engine

    # Set up shading workspace with material editor and rendered viewport
    window.workspace = bpy.data.workspaces.get("Shading")
    yield
    properties_area = ui.get_window_area_by_type(window, 'PROPERTIES')
    properties_area.spaces.active.context = 'MATERIAL'
    view3d_area = ui.get_window_area_by_type(window, 'VIEW_3D')
    view3d_area.spaces.active.shading.type = 'RENDERED'
    yield

    # A few editing actions.
    def action_move():
        e.cursor_position_set(*ui.get_area_center(view3d_area), move=True)
        yield e.g().x().text("0.5").ret()

    def action_add_cube():
        e.cursor_position_set(*ui.get_area_center(view3d_area), move=True)
        bpy.ops.mesh.primitive_cube_add()
        yield

    def action_delete():
        e.cursor_position_set(*ui.get_area_center(view3d_area), move=True)
        yield e.delete().ret()

    def action_undo():
        yield e.ctrl.z()

    def action_redo():
        yield e.ctrl.shift.z()

    def action_add_node():
        ob = bpy.context.active_object
        tree = ob.active_material.node_tree
        tree.nodes.new(type="ShaderNodeMix")
        yield

    def action_unassign_material():
        ob = bpy.context.active_object
        ob.data.materials.pop()
        yield

    def action_assign_material():
        mat = bpy.data.materials.new(name="Test Material")
        ob = bpy.context.active_object
        ob.data.materials.append(mat)
        yield

    action_sequence = [
        action_move,
        action_add_cube,
        action_undo,
        action_redo,
        action_assign_material,
        action_add_node,
        action_unassign_material,
        action_delete,
    ]

    # Run actions one by one, for each giving a bit of time for
    # the interactive render to do some work.
    for action in action_sequence:
        yield from action()
        yield from ui.idle_until(lambda: False, timeout=0.2)


def interactive_rendering_cycles():
    yield from _interactive_rendering('CYCLES')


def interactive_rendering_eevee():
    yield from _interactive_rendering('BLENDER_EEVEE')

# -----------------------------------------------------------------------------
# Animation Rendering and Player


def _test_animation_player(t, window):
    # Launch animation player and verify it starts without crashing. It
    # doesn't support event simulation so not much we can test beyond that.
    import bpy
    import gpu
    import subprocess

    scene = window.scene
    rd = scene.render
    frame_path = rd.frame_path(frame=scene.frame_start)
    frame_path = bpy.path.abspath(frame_path)

    cmd = [
        bpy.app.binary_path,
        "--gpu-backend", gpu.platform.backend_type_get().lower(),
        "-a",
        "-f", str(rd.fps), str(rd.fps_base),
        "-s", str(scene.frame_start),
        "-e", str(scene.frame_end),
        "-j", str(scene.frame_step),
        frame_path,
    ]

    player_process = subprocess.Popen(cmd)

    # Wait a moment to verify it starts without immediately crashing.
    yield from ui.idle_until(lambda: False, timeout=2.0)
    t.assertIsNone(player_process.poll(), "Animation player process exited unexpectedly")

    # Terminate the player.
    player_process.terminate()
    try:
        player_process.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        player_process.kill()


def _animation_rendering_and_player(temp_dir):
    import bpy
    from pathlib import Path
    e, t, window = ui.test_window()

    # Change engine to Cycles and make it render quick.
    scene = window.scene
    rd = scene.render
    rd.engine = 'CYCLES'
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    rd.resolution_x = 128
    rd.resolution_y = 128
    scene.frame_start = 1
    scene.frame_end = 20

    # Keyframe cube in two different locations.
    cube = bpy.data.objects.get("Cube")
    scene.frame_set(1)
    cube.location = (0, 0, 0)
    cube.keyframe_insert(data_path="location", frame=1)
    scene.frame_set(20)
    cube.location = (5, 5, 5)
    cube.keyframe_insert(data_path="location", frame=20)
    yield

    # Render animation and cancel after a few frames.
    rd.filepath = str(Path(temp_dir) / "final_")
    start_path = Path(bpy.path.abspath(rd.frame_path(frame=scene.frame_start)))

    render_stats = []

    def render_stats_handler(stats):
        render_stats.append(stats)

    bpy.app.handlers.render_stats.append(render_stats_handler)
    try:
        bpy.ops.render.render('INVOKE_DEFAULT', animation=True)
        yield
        yield from ui.idle_until(
            lambda: start_path.exists() and scene.frame_current > 2,
            timeout=20.0)
        yield e.esc()
        yield from ui.idle_until(
            lambda: not bpy.app.is_job_running('RENDER'),
            timeout=20.0)

        t.assertTrue(render_stats, "Render stats handler was not called")
    finally:
        bpy.app.handlers.render_stats.remove(render_stats_handler)

    t.assertTrue(start_path.exists(), "Start frame was not rendered")

    # In 3D viewport, render complete playblast.
    rd.filepath = str(Path(temp_dir) / "playblast_")
    start_path = Path(bpy.path.abspath(rd.frame_path(frame=scene.frame_start)))
    end_path = Path(bpy.path.abspath(rd.frame_path(frame=scene.frame_end)))

    view3d_area = ui.get_window_area_by_type(window, 'VIEW_3D')
    e.cursor_position_set(*ui.get_area_center(view3d_area), move=True)
    yield from ui.call_menu(e, "Render Playblast")
    yield from ui.idle_until(
        lambda: end_path.exists() and not bpy.app.is_job_running('RENDER'),
        timeout=20.0)

    t.assertTrue(start_path.exists(), "Start frame was not rendered")
    t.assertTrue(end_path.exists(), "End frame was not rendered")

    # Test animation player.
    yield from _test_animation_player(t, window)
    yield


def animation_rendering_and_player():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="blender_test_render_") as temp_dir:
        yield from _animation_rendering_and_player(temp_dir)


def _viewport_render_without_view_context(temp_dir):
    import bpy
    from pathlib import Path

    _, t, window = ui.test_window()
    scene = window.scene
    rd = scene.render
    rd.resolution_x = 64
    rd.resolution_y = 64
    rd.resolution_percentage = 100
    rd.image_settings.media_type = 'IMAGE'
    rd.image_settings.file_format = 'PNG'
    rd.image_settings.color_mode = 'RGBA'

    world = scene.world
    world.use_nodes = False
    world.color = (0.0, 0.0, 1.0)

    # Set distinct 3D Viewport settings to ensure view_context=False ignores them.
    view3d_area = ui.get_window_area_by_type(window, 'VIEW_3D')
    v3d = view3d_area.spaces.active
    v3d.shading.type = 'SOLID'
    v3d.shading.light = 'FLAT'
    v3d.shading.color_type = 'SINGLE'
    v3d.shading.single_color = (0.0, 0.0, 1.0)
    v3d.shading.background_type = 'VIEWPORT'
    v3d.shading.background_color = (0.0, 0.0, 1.0)
    yield

    def render_and_sample(name):
        filepath = Path(temp_dir) / f"{name}.png"
        rd.filepath = str(filepath)
        bpy.ops.render.opengl(write_still=True, view_context=False)
        t.assertTrue(filepath.exists(), f"Output image not written for {name}")
        img = bpy.data.images.load(str(filepath))
        try:
            px = img.pixels[:]
            corner = px[0:4]
            center_idx = (32 * 64 + 32) * 4
            center = px[center_idx:center_idx + 4]
        finally:
            bpy.data.images.remove(img)
        return corner, center

    # 1. Solid mode with scene single color (red) and viewport background (green).
    shading = scene.display.shading
    shading.type = 'SOLID'
    shading.light = 'FLAT'
    shading.color_type = 'SINGLE'
    shading.single_color = (1.0, 0.0, 0.0)
    shading.background_type = 'VIEWPORT'
    shading.background_color = (0.0, 1.0, 0.0)
    corner, center = render_and_sample("solid_viewport_bg")
    t.assertGreater(corner[1], corner[0] + 0.2)
    t.assertGreater(corner[1], corner[2] + 0.2)
    t.assertGreater(center[0], center[1] + 0.4)

    # 2. Solid mode with world background (blue).
    shading.background_type = 'WORLD'
    corner, center = render_and_sample("solid_world_bg")
    t.assertGreater(corner[2], corner[0] + 0.4)
    t.assertGreater(corner[2], corner[1] + 0.2)
    t.assertGreater(center[0], center[1] + 0.4)

    # 3. Wireframe mode should not fill the cube center with solid red.
    shading.type = 'WIREFRAME'
    shading.background_type = 'VIEWPORT'
    shading.background_color = (0.0, 1.0, 0.0)
    corner, center = render_and_sample("wireframe")
    t.assertGreater(corner[1], corner[0] + 0.2)
    t.assertGreater(center[1], 0.4)

    # 4. Workbench Rendered mode inherits scene shading and viewport background.
    rd.engine = 'BLENDER_WORKBENCH'
    shading.type = 'RENDERED'
    corner, center = render_and_sample("workbench_rendered")
    t.assertGreater(corner[1], corner[0] + 0.2)
    t.assertGreater(center[0], center[1] + 0.4)

    # 5. Material Preview mode inherits scene.display.shading (non-black with studio light).
    rd.engine = 'BLENDER_EEVEE'
    shading.type = 'MATERIAL'
    shading.use_scene_lights = False
    shading.use_scene_world = False
    corner, center = render_and_sample("material_preview")
    t.assertGreater(max(center[0], center[1], center[2]), 0.1)

    # 6. EEVEE Rendered mode inherits render_pass from scene.display.shading.
    shading.type = 'RENDERED'
    shading.render_pass = 'AO'
    corner, center = render_and_sample("eevee_ao")
    t.assertLess(max(corner[0], corner[1], corner[2]), 0.05)
    t.assertGreater(center[0], 0.5)

    # 7. Rendering without any VIEW_3D area in the screen uses scene settings.
    for area in window.screen.areas:
        if area.type == 'VIEW_3D':
            area.type = 'PROPERTIES'
    yield
    shading.type = 'SOLID'
    shading.background_type = 'VIEWPORT'
    shading.background_color = (0.0, 1.0, 0.0)
    corner, center = render_and_sample("no_view3d_area")
    t.assertGreater(corner[1], corner[0] + 0.2)
    t.assertGreater(center[0], center[1] + 0.4)
    yield


def viewport_render_without_view_context():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="blender_test_viewport_render_") as temp_dir:
        yield from _viewport_render_without_view_context(temp_dir)
