# main.py

# Standard library
import os
import math

# Third-party
import pygame
from pygame.locals import *
from OpenGL.GL import *
from PIL import Image

# Local imports
from classic_dungeon import generate_classic_level
from classic_adapter import build_voxel_dungeon_from_classic
from perspective import ViewState, IsometricCamera
from player import Player, SpriteLoader
from tile_atlas import load_dungeon_atlas
from draw_dungeon import draw_dungeon_iso_2d

# ====================================================
#   TEXTURE + GL INIT
# ====================================================

def load_texture(image_path: str) -> int | None:
    """Load a texture from an image file and return the OpenGL texture ID."""
    try:
        img = Image.open(image_path)
        img_data = img.convert("RGBA").tobytes()
        width, height = img.size

        tex_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex_id)

        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

        glTexImage2D(
            GL_TEXTURE_2D, 0, GL_RGBA,
            width, height, 0,
            GL_RGBA, GL_UNSIGNED_BYTE, img_data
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
    pygame.mouse.set_visible(False)
    pygame.event.set_grab(True)

    init_opengl()
    SCREEN_WIDTH, SCREEN_HEIGHT = screen_size

    # ---------- Classic dungeon generation ----------
    classic = generate_classic_level(
        width=80,
        height=80,
        enable_boss_room=True,
    )
    print(f"Classic dungeon: {classic.width}x{classic.height} tiles")

    voxel_scale = (2.0, 2.0, 2.0)
    grid = build_voxel_dungeon_from_classic(classic, height=3, voxel_scale=voxel_scale)

    class SimpleDungeon:
        def __init__(self, grid, voxel_scale, classic):
            self.grid = grid
            self.voxel_scale = voxel_scale
            self.dungeon_size = (len(grid[0][0]), len(grid), len(grid[0]))
            self.classic = classic

    dungeon = SimpleDungeon(grid, voxel_scale, classic)

    atlas = load_dungeon_atlas(load_texture)

    #DEBUG DOORS AND STAIRS
    doors = sum(
        1 for z in range(len(grid[0])) for x in range(len(grid[0][0]))
        if grid[0][z][x] == "DOOR"
    )
    stairs = sum(
        1 for z in range(len(grid[0])) for x in range(len(grid[0][0]))
        if grid[0][z][x] == "STAIRS"
    )
    print(f"debug: doors={doors}, stairs={stairs}")

    # ---------- Player setup ----------
    script_dir = os.path.dirname(os.path.abspath(__file__))
    sprite_path = os.path.join(script_dir, "Assets", "player_atlas.png")
    player_texture = load_texture(sprite_path)

    sprite_loader = SpriteLoader(frames_per_second=30.0)

    vx, vy, vz = dungeon.voxel_scale
    cx, cz = classic.width // 2, classic.height // 2
    player_x = cx * vx + vx * 0.5
    player_y = 0.2
    player_z = cz * vz + vz * 0.5
    print(f"Player spawn: ({player_x:.1f}, {player_y:.1f}, {player_z:.1f})")

    player = Player(
        player_x,
        0.0,  # y is ignored for 2D render
        player_z,
        player_texture,  # use the sprite atlas
        sprite_loader,
        sprite_size=2.0,
    )

    # ---------- Camera / view ----------
    view = ViewState(
        tile_x=player.x / vx,
        tile_y=player.z / vz,
    )

    camera = IsometricCamera(
        tile_size=vx,
        camera_height=16.0,
        yaw_deg=-45.0,
        pitch_deg=35.2643897,
        zoom_tiles=1.0,      # how many tiles from center to edge
    )
    camera.set_projection(SCREEN_WIDTH, SCREEN_HEIGHT)

    clock = pygame.time.Clock()
    running = True
    move_speed = 8.0

    pygame.mouse.set_visible(True)
    pygame.event.set_grab(False)

    # ---------- Main loop ----------
    while running:
        dt = clock.tick(60) / 1000.0

        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            elif event.type == KEYDOWN and event.key == K_ESCAPE:
                running = False

        # --- WASD movement in world X/Z ---
        keys = pygame.key.get_pressed()
        move_x = 0.0
        move_z = 0.0

        if keys[K_w]:
            move_z -= 1.0    # forward
        if keys[K_s]:
            move_z += 1.0    # back
        if keys[K_a]:
            move_x -= 1.0    # left
        if keys[K_d]:
            move_x += 1.0    # right

        is_moving = bool(move_x or move_z)
        if is_moving:
            length = math.sqrt(move_x * move_x + move_z * move_z)
            if length > 0:
                move_x /= length
                move_z /= length

            dx = move_x * move_speed * dt
            dz = move_z * move_speed * dt
            player.move(dx, dz, dungeon)

        player.is_moving = is_moving
        sprite_loader.update(dt, is_moving)

        # Camera follows player in tile-space
        view.tile_x = player.x / vx
        view.tile_y = player.z / vz
        camera.apply(view, target_y=0.0)

        # --- Rendering ---
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE, (0.9, 0.9, 0.9, 1.0))

        draw_dungeon_iso_2d(dungeon, atlas, view, SCREEN_WIDTH, SCREEN_HEIGHT)
        player.render_iso_2d(view, dungeon, SCREEN_WIDTH, SCREEN_HEIGHT)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()