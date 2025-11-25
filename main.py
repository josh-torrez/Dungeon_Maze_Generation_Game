# main.py — classic Diablo-style test harness

import os
import math

import pygame
from pygame.locals import *

from OpenGL.GL import *
from PIL import Image

from classic_dungeon import generate_classic_level
from classic_adapter import build_voxel_dungeon_from_classic
from perspective import ViewState, IsometricCamera
from player import Player, SpriteLoader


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
    glEnable(GL_DEPTH_TEST)
    glDepthFunc(GL_LEQUAL)
    glClearColor(0.05, 0.05, 0.08, 1.0)


# ====================================================
#   CLASSIC DUNGEON RENDERER
# ====================================================

def draw_classic_dungeon_gl(dungeon):
    """
    Render the classic dungeon grid.

    dungeon.grid[y][z][x] is expected to contain:
        "FLOOR", "WALL", "DOOR", "STAIRS", or None
    dungeon.voxel_scale = (vx, vy, vz)
    """
    vx, vy, vz = dungeon.voxel_scale
    height = len(dungeon.grid)
    depth = len(dungeon.grid[0])
    width = len(dungeon.grid[0][0])

    # ---------- COLORED TILES (DEBUG) ----------
    glDisable(GL_LIGHTING)
    glBegin(GL_QUADS)

    for z in range(depth):
        for x in range(width):
            cell = dungeon.grid[0][z][x]
            if cell is None:
                continue

            # Pick a color based on tile type
            if cell == "FLOOR":
                glColor3f(0.20, 0.20, 0.25)   # dark floor
            elif cell == "WALL":
                glColor3f(0.35, 0.35, 0.40)   # slightly lighter
            elif cell == "DOOR":
                glColor3f(0.0, 1.0, 0.0)      # bright green
            elif cell == "STAIRS":
                glColor3f(1.0, 1.0, 0.0)      # bright yellow
            else:
                glColor3f(1.0, 0.0, 1.0)      # unknown → magenta

            base_x = x * vx
            base_z = z * vz
            y = 0.0

            x1 = base_x
            x2 = base_x + vx
            z1 = base_z
            z2 = base_z + vz

            glVertex3f(x1, y, z1)
            glVertex3f(x2, y, z1)
            glVertex3f(x2, y, z2)
            glVertex3f(x1, y, z2)
    glEnd()

    # -------- WALLS (light grey boxes) --------
    glEnable(GL_LIGHTING)
    glColor3f(0.60, 0.60, 0.70)
    wall_height = vy * 3.0

    glBegin(GL_QUADS)
    for z in range(depth):
        for x in range(width):
            cell = dungeon.grid[0][z][x]
            if cell != "WALL":
                continue

            base_x = x * vx
            base_z = z * vz
            y0 = 0.0
            y1 = wall_height
            x1 = base_x
            x2 = base_x + vx
            z1 = base_z
            z2 = base_z + vz

            # +X
            glNormal3f(1, 0, 0)
            glVertex3f(x2, y0, z1)
            glVertex3f(x2, y0, z2)
            glVertex3f(x2, y1, z2)
            glVertex3f(x2, y1, z1)

            # -X
            glNormal3f(-1, 0, 0)
            glVertex3f(x1, y0, z2)
            glVertex3f(x1, y0, z1)
            glVertex3f(x1, y1, z1)
            glVertex3f(x1, y1, z2)

            # +Z
            glNormal3f(0, 0, 1)
            glVertex3f(x1, y0, z2)
            glVertex3f(x2, y0, z2)
            glVertex3f(x2, y1, z2)
            glVertex3f(x1, y1, z2)

            # -Z
            glNormal3f(0, 0, -1)
            glVertex3f(x2, y0, z1)
            glVertex3f(x1, y0, z1)
            glVertex3f(x1, y1, z1)
            glVertex3f(x2, y1, z1)
    glEnd()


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
    classic = generate_classic_level(width=80, height=80)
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

    # Quick sanity check – how many doors / stairs?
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

    # Make sprite big & obvious while debugging (set texture to None for cube)
    player = Player(
        player_x,
        1.0,          # y = 1 unit above the floor
        player_z,
        None,         # use the green cube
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
        zoom_tiles=40.0,      # how many tiles from center to edge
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
            move_z += 1.0    # forward
        if keys[K_s]:
            move_z -= 1.0    # back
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

        draw_classic_dungeon_gl(dungeon)
        player.render()

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()