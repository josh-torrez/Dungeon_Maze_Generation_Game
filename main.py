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
                glColor3f(0.20, 0.20, 0.25)
            elif cell == "WALL":
                glColor3f(0.35, 0.35, 0.40)
            elif cell == "DOOR":
                glColor3f(0.0, 1.0, 0.0)
            elif cell == "STAIRS":
                glColor3f(1.0, 1.0, 0.0)
            elif cell == "PILLAR":
                glColor3f(0.8, 0.6, 0.2)
            else:
                glColor3f(1.0, 0.0, 1.0) # unknown → magenta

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


    def debug_draw_atlas_raw(atlas, screen_w: int, screen_h: int) -> None:
        """Draw the entire atlas texture stretched to the screen."""
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_LIGHTING)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

        glBindTexture(GL_TEXTURE_2D, atlas.texture_id)
        glColor4f(1.0, 1.0, 1.0, 1.0)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0, screen_w, screen_h, 0, -1, 1)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glBegin(GL_QUADS)
        # NOTE: if this looks upside-down, swap v0/v1 (0 ↔ 1)
        glTexCoord2f(0.0, 0.0);
        glVertex2f(0.0, 0.0)
        glTexCoord2f(1.0, 0.0);
        glVertex2f(screen_w, 0.0)
        glTexCoord2f(1.0, 1.0);
        glVertex2f(screen_w, screen_h)
        glTexCoord2f(0.0, 1.0);
        glVertex2f(0.0, screen_h)
        glEnd()

        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)

        glDepthMask(True)
        glDisable(GL_BLEND)
        glEnable(GL_DEPTH_TEST)

    # ------------------------------------------------------------------
    # WALLS – Diablo-style floor+wall tiles
    #   Draw ONLY on the north edge of rooms (north-east / north-west /
    #   corner), based on surrounding FLOOR cells, not WALL cells.
    # ------------------------------------------------------------------
    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, atlas.texture_id)
    glColor4f(1.0, 1.0, 1.0, 1.0)

    def is_floorlike(xx: int, zz: int) -> bool:
        if xx < 0 or xx >= width or zz < 0 or zz >= depth:
            return False
        c = grid[0][zz][xx]
        return c in FLOORLIKE

    glBegin(GL_QUADS)
    for z in range(depth):
        for x in range(width):
            cell = grid[0][z][x]
            # Only tiles that are actually walkable / interior
            if cell not in FLOORLIKE:
                continue

            # We only want *north* walls of rooms, like Diablo.
            north_solid = is_floorlike(x, z - 1)
            if north_solid:
                continue  # not a north edge, no wall here

            west_solid = is_floorlike(x - 1, z)
            east_solid = is_floorlike(x + 1, z)

            void_west = not west_solid
            void_east = not east_solid

            # Choose which sprite: corner vs left vs right
            if void_west and void_east and atlas.wall_corner is not None:
                region = atlas.wall_corner
            elif void_west:
                # open to the west, so visible face is “pointing” north-west
                region = atlas.wall_left
            elif void_east:
                # open to the east, so visible face is “pointing” north-east
                region = atlas.wall_right
            else:
                # corridor end: north is void but there are tiles on both sides
                # pick whichever of left/right matches your art better
                region = atlas.wall_left

            u0, v0, u1, v1 = region.u0, region.v0, region.u1, region.v1

            base_x = x * vx
            base_z = z * vz

            # Draw on the same tile as the floor, but nudged up slightly in Y
            # to avoid z-fighting with the plain floor.
            y = 0.01

            x1 = base_x
            x2 = base_x + vx
            z1 = base_z
            z2 = base_z + vz

            glTexCoord2f(u0, v0);
            glVertex3f(x1, y, z1)
            glTexCoord2f(u1, v0);
            glVertex3f(x2, y, z1)
            glTexCoord2f(u1, v1);
            glVertex3f(x2, y, z2)
            glTexCoord2f(u0, v1);
            glVertex3f(x1, y, z2)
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
        sprite_size=2.0,  # no longer used for size, but keep for now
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
        #draw_classic_dungeon_gl(dungeon)
        player.render_iso_2d(view, dungeon, SCREEN_WIDTH, SCREEN_HEIGHT)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()