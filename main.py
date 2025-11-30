# main.py

from __future__ import annotations

import math
import os
from dataclasses import dataclass

import pygame
from OpenGL.GL import *
from PIL import Image
from pygame.locals import *

from classic_adapter import build_voxel_dungeon_from_classic
from classic_dungeon import generate_classic_level
from draw_dungeon import draw_dungeon_iso_2d
from dungeon_layout import DungeonGenerationConfig, DungeonLayout
from hybrid_generator import HybridDungeonGenerator
from perspective import IsometricCamera, ViewState
from player import Player, SpriteLoader
from sprite_atlas import SpriteAnimationSet, SpriteAtlas, load_sprite_atlas
from tile_atlas import load_dungeon_atlas


@dataclass
class RuntimeDungeon:
    grid: list
    tile_keys: list | None
    edge_map: list
    wall_slots: set[tuple[int, int]]
    voxel_scale: tuple[float, float, float]
    dungeon_size: tuple[int, int, int]
    layout: DungeonLayout


# ====================================================
#   TEXTURE + GL INIT
# ====================================================


def load_texture(image_path: str) -> int | None:
    """Load a texture from an image file and return the OpenGL texture ID."""
    try:
        img = Image.open(image_path).convert("RGBA")
        img_data = img.tobytes()
        width, height = img.size

        tex_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex_id)

        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

        glTexImage2D(
            GL_TEXTURE_2D,
            0,
            GL_RGBA,
            width,
            height,
            0,
            GL_RGBA,
            GL_UNSIGNED_BYTE,
            img_data,
        )

        print(f"Loaded texture from {image_path}: {width}x{height}, ID={tex_id}")
        return tex_id
    except Exception as e:
        print(f"Error loading texture {image_path}: {e}")
        return None


def init_opengl():
    """Initialize OpenGL state."""
    glEnable(GL_DEPTH_TEST)
    glDepthFunc(GL_LEQUAL)
    glClearColor(0.05, 0.05, 0.08, 1.0)


# ====================================================
#   MAIN
# ====================================================


def main():
    pygame.init()
    screen_size = (1280, 720)
    pygame.display.set_mode(screen_size, DOUBLEBUF | OPENGL)
    pygame.mouse.set_visible(True)
    pygame.event.set_grab(False)
    init_opengl()
    SCREEN_WIDTH, SCREEN_HEIGHT = screen_size

    gen_mode = os.environ.get("DUNGEON_GEN_MODE", "hybrid").lower()
    config = DungeonGenerationConfig(width=80, height=80, enable_boss_room=True)
    layout = _choose_layout(gen_mode, config)
    voxel_scale = (2.0, 2.0, 2.0)
    adapted = build_voxel_dungeon_from_classic(layout, height=3, voxel_scale=voxel_scale)
    dungeon = _build_runtime_dungeon(adapted, layout)

    atlas_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Assets", "tile_atlas.png")
    atlas = load_dungeon_atlas(load_texture, atlas_path)

    animation_defs = {
        "idle": ("sprite_atlas_idle.png", 8),
        "walk": ("player_atlas_walk.png", 8),
        "attack": ("player_atlas_attack.png", 18),
    }
    player_direction_order: tuple[str, ...] = (
        "W",
        "SW",
        "S",
        "NW",
        "N",
        "NE",
        "E",
        "SE",
    )
    script_dir = os.path.dirname(os.path.abspath(__file__))
    player_states: dict[str, SpriteAtlas] = {}
    for state, (filename, frames) in animation_defs.items():
        image_path = os.path.join(script_dir, "Assets", filename)
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Missing sprite atlas for '{state}': {image_path}")
        player_states[state] = load_sprite_atlas(
            load_texture,
            image_path,
            frames_per_direction=frames,
            row_padding=1,
            direction_order=player_direction_order,
        )

    sprite_set = SpriteAnimationSet(states=player_states, default_state="idle")
    animation_tick_cap = 1.0 / 90.0
    sprite_loader = SpriteLoader(sprite_set, frames_per_second=30.0, max_tick=animation_tick_cap)

    vx, vy, vz = dungeon.voxel_scale
    cx, cz = layout.width // 2, layout.height // 2
    start_stairs = layout.metadata.get("start_stairs")
    spawn_tx = start_stairs[0] if start_stairs else cx
    spawn_tz = start_stairs[1] if start_stairs else cz
    player_x = spawn_tx * vx + vx * 0.5
    player_y = 0.2
    player_z = spawn_tz * vz + vz * 0.5
    print(
        f"Player spawn tile: ({spawn_tx}, {spawn_tz}) world=({player_x:.1f}, {player_y:.1f}, {player_z:.1f})"
    )

    player = Player(
        player_x,
        0.0,
        player_z,
        sprite_loader,
        iso_tile_width=atlas.tile_w,
        sprite_width_tiles=(0.85 / 3.0) * 1.25,
        sprite_height_tiles=(2.1 / 3.0) * 1.25,
    )

    view = ViewState(
        tile_x=player.x / vx,
        tile_y=player.z / vz,
    )

    camera = IsometricCamera(
        tile_size=vx,
        camera_height=16.0,
        yaw_deg=-45.0,
        pitch_deg=35.2643897,
        zoom_tiles=1.0,
    )
    camera.set_projection(SCREEN_WIDTH, SCREEN_HEIGHT)

    clock = pygame.time.Clock()
    running = True
    move_speed = 8.0

    while running:
        dt = clock.tick(60) / 1000.0

        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            elif event.type == KEYDOWN and event.key == K_ESCAPE:
                running = False

        keys = pygame.key.get_pressed()
        input_x = 0.0
        input_y = 0.0

        if keys[K_d]:
            input_x += 1.0
        if keys[K_a]:
            input_x -= 1.0
        if keys[K_s]:
            input_y += 1.0
        if keys[K_w]:
            input_y -= 1.0

        is_moving = bool(input_x or input_y)
        if is_moving:
            world_dx = input_x + input_y
            world_dz = -input_x + input_y
            length = math.sqrt(world_dx * world_dx + world_dz * world_dz)
            if length > 0:
                world_dx /= length
                world_dz /= length
            dx = world_dx * move_speed * dt
            dz = world_dz * move_speed * dt
            player.move(dx, dz, dungeon)

        desired_state = "walk" if is_moving else "idle"
        if sprite_loader.get_state() != "attack":
            sprite_loader.set_state(desired_state)
        player.is_moving = is_moving
        sprite_loader.update(dt, is_moving)

        view.tile_x = player.x / vx
        view.tile_y = player.z / vz
        camera.apply(view, target_y=0.0)

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE, (0.9, 0.9, 0.9, 1.0))

        draw_dungeon_iso_2d(dungeon, atlas, view, SCREEN_WIDTH, SCREEN_HEIGHT)
        player.render_iso_2d(view, dungeon, SCREEN_WIDTH, SCREEN_HEIGHT)

        pygame.display.flip()

    pygame.quit()


def _choose_layout(mode: str, config: DungeonGenerationConfig) -> DungeonLayout:
    if mode == "classic":
        layout = generate_classic_level(config=config)
        print(f"Classic dungeon: {layout.width}x{layout.height} tiles")
        return layout

    generator = HybridDungeonGenerator(config=config)
    layout = generator.generate()
    print(
        f"Hybrid dungeon (seed={layout.metadata.get('seed')}): "
        f"{layout.width}x{layout.height} tiles using {layout.metadata.get('templates')}"
    )
    if os.environ.get("DUNGEON_DEBUG_META", "0") == "1":
        _debug_print_hybrid_metadata(layout.metadata)
    return layout


def _build_runtime_dungeon(adapted: dict, layout: DungeonLayout) -> RuntimeDungeon:
    return RuntimeDungeon(
        grid=adapted["grid"],
        tile_keys=adapted.get("tile_keys"),
        edge_map=adapted["edge_map"],
        wall_slots=adapted.get("wall_slots", set()),
        voxel_scale=adapted["voxel_scale"],
        dungeon_size=adapted["dungeon_size"],
        layout=layout,
    )


def _debug_print_hybrid_metadata(metadata: dict) -> None:
    rooms = metadata.get("rooms", [])
    stats = metadata.get("placement_stats", {})
    corridors = metadata.get("corridors", [])
    start_room = metadata.get("start_room")
    end_room = metadata.get("end_room")

    placed = stats.get("placed", len(rooms))
    skipped = stats.get("skipped", 0)
    print(f"Hybrid placement: placed={placed}, skipped={skipped}, total_templates={len(rooms)}")
    if start_room:
        print(f"  start room at {start_room.get('origin')} size {start_room.get('size')}")
    if end_room:
        print(f"  end room at {end_room.get('origin')} size {end_room.get('size')}")
    for room in rooms:
        name = room.get("template")
        origin = room.get("origin")
        source = room.get("source")
        size = room.get("size")
        print(f"  - {source.upper()} room '{name}' at {origin} size {size}")

    for idx, corr in enumerate(corridors):
        path = corr.get("path", [])
        doorways = corr.get("doorways")
        print(f"  corridor {idx}: {len(path)} steps, doorways={doorways}")


if __name__ == "__main__":
    main()
