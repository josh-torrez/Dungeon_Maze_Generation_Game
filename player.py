# player.py

from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Tuple, Any

import math
from OpenGL.GL import *


# ====================================================
#   SPRITE LOADER
# ====================================================

class SpriteLoader:
    """
    Minimal sprite loader for an 8-direction animated atlas.

    Assumes:
    - Atlas is ATLAS_COLS x ATLAS_ROWS grid of frames.
    - Each direction uses one row with a fixed frame_count.
    """

    ATLAS_COLS = 30
    ATLAS_ROWS = 8

    # direction -> (row_index, frame_count)
    DIRECTION_ROWS: Dict[str, Tuple[int, int]] = {
        "S":  (0, 29),
        "SW": (1, 29),
        "W":  (2, 29),
        "NW": (3, 29),
        "N":  (4, 29),
        "NE": (5, 29),
        "E":  (6, 29),
        "SE": (7, 29),
    }

    def __init__(self, frames_per_second: float = 12.0) -> None:
        self.fps = frames_per_second
        self.frame_duration = 1.0 / frames_per_second

        self.animation_time = 0.0
        self.current_frame = 0
        self.is_moving = False

        # Current facing direction
        self.current_direction: str = "S"

    def set_direction(self, direction: str) -> None:
        """Change facing direction and keep animation continuous."""
        if direction == self.current_direction:
            return
        if direction not in self.DIRECTION_ROWS:
            direction = "S"
        self.current_direction = direction
        # Option: reset animation when direction changes
        self.animation_time = 0.0
        self.current_frame = 0

    def update(self, dt: float, is_moving: bool) -> None:
        """Advance animation if moving; otherwise stick to first frame."""
        self.is_moving = is_moving
        row, frame_count = self.DIRECTION_ROWS.get(self.current_direction, (0, 1))

        if not is_moving or frame_count <= 1:
            self.animation_time = 0.0
            self.current_frame = 0
            return

        self.animation_time += dt
        while self.animation_time >= self.frame_duration:
            self.animation_time -= self.frame_duration
            self.current_frame = (self.current_frame + 1) % frame_count

    def get_current_uv(self) -> Tuple[float, float, float, float]:
        """
        Get UV coords (u0, v0, u1, v1) for the current frame/direction.
        """
        direction = self.current_direction
        row, frame_count = self.DIRECTION_ROWS.get(direction, (0, 1))

        frame_index = self.current_frame % max(1, frame_count)
        col = frame_index

        u0 = col / self.ATLAS_COLS
        v0 = row / self.ATLAS_ROWS
        u1 = (col + 1) / self.ATLAS_COLS
        v1 = (row + 1) / self.ATLAS_ROWS
        return u0, v0, u1, v1


# ====================================================
#   PLAYER
# ====================================================

@dataclass
class Player:
    """
    Simple player character with optional sprite atlas.
    If sprite_texture_id is None, we draw a green cube as a fallback.
    """

    x: float
    y: float
    z: float
    sprite_texture_id: int | None
    sprite_loader: SpriteLoader
    sprite_size: float = 4.0

    # Collision radius (world units) around center
    COLLISION_PADDING: float = 0.30

    # Current state
    is_moving: bool = False

    def update_facing_direction(self, dx: float, dz: float) -> None:
        """Map movement vector (dx, dz) to one of 8 directions."""
        if dx == 0.0 and dz == 0.0:
            return  # keep current direction

        angle = math.degrees(math.atan2(dz, dx))  # atan2(z, x)

        # Convert to 0..360
        if angle < 0:
            angle += 360.0

        # 8-way split (N, NE, E, SE, S, SW, W, NW)
        if 337.5 <= angle or angle < 22.5:
            direction = "E"
        elif 22.5 <= angle < 67.5:
            direction = "NE"
        elif 67.5 <= angle < 112.5:
            direction = "N"
        elif 112.5 <= angle < 157.5:
            direction = "NW"
        elif 157.5 <= angle < 202.5:
            direction = "W"
        elif 202.5 <= angle < 247.5:
            direction = "SW"
        elif 247.5 <= angle < 292.5:
            direction = "S"
        else:
            direction = "SE"

        self.sprite_loader.set_direction(direction)

    # ------------------------------
    #   Movement & collision
    # ------------------------------

    def move(self, dx: float, dz: float, dungeon: Any) -> None:
        """
        Move the player with simple collision detection against dungeon walls.
        Dungeon is expected to have:
            - dungeon.voxel_scale = (vx, vy, vz)
            - dungeon.dungeon_size = (nx, ny, nz)
            - dungeon.grid[y][z][x] with "FLOOR"/"WALL"/"DOOR"/"STAIRS"/None
        """
        # Move in X
        new_x = self.x + dx
        if not self.check_collision(new_x, self.z, dungeon):
            self.x = new_x

        # Move in Z
        new_z = self.z + dz
        if not self.check_collision(self.x, new_z, dungeon):
            self.z = new_z

        # Update facing based on move direction
        self.update_facing_direction(dx, dz)

    def check_collision(self, wx: float, wz: float, dungeon: Any) -> bool:
        """
        Check collision at world position (wx, wz).

        Any tile with:
            - None
            - "WALL"
        is considered solid. "DOOR" and "STAIRS" are walkable for now.
        """
        vx, vy, vz = dungeon.voxel_scale
        nx, ny, nz = dungeon.dungeon_size
        grid_y = 0  # ground layer

        offsets = [
            (-self.COLLISION_PADDING, -self.COLLISION_PADDING),
            ( self.COLLISION_PADDING, -self.COLLISION_PADDING),
            (-self.COLLISION_PADDING,  self.COLLISION_PADDING),
            ( self.COLLISION_PADDING,  self.COLLISION_PADDING),
        ]

        for ox, oz in offsets:
            check_x = wx + ox
            check_z = wz + oz

            grid_x = int(check_x / vx)
            grid_z = int(check_z / vz)

            # Out of bounds ⇒ collision
            if grid_x < 0 or grid_x >= nx or grid_z < 0 or grid_z >= nz:
                return True

            cell = dungeon.grid[grid_y][grid_z][grid_x]

            # None or explicit wall is solid
            if cell is None or cell == "WALL":
                return True

        return False

    # ------------------------------
    #   Rendering
    # ------------------------------

    def render(self) -> None:
        """
        Render the player:

        - If sprite_texture_id is None → draw a green cube above the floor.
        - Else → draw a textured vertical quad (not perfect billboard yet, but visible).
        """
        if self.sprite_texture_id is None:
            self._draw_fallback_cube()
            return

        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)
        glDisable(GL_LIGHTING)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        glDepthMask(GL_TRUE)  # write to depth buffer (we render after the floor)

        glBindTexture(GL_TEXTURE_2D, self.sprite_texture_id)
        glColor4f(1.0, 1.0, 1.0, 1.0)

        u0, v0, u1, v1 = self.sprite_loader.get_current_uv()

        glPushMatrix()
        glTranslatef(self.x, self.y, self.z)

        # Simple upright quad facing +Z in local space
        half_w = self.sprite_size * 0.5
        height = self.sprite_size

        glBegin(GL_QUADS)
        # Bottom-left
        glTexCoord2f(u0, v1)
        glVertex3f(-half_w, 0.0, 0.0)
        # Bottom-right
        glTexCoord2f(u1, v1)
        glVertex3f(half_w, 0.0, 0.0)
        # Top-right
        glTexCoord2f(u1, v0)
        glVertex3f(half_w, height * 2.0, 0.0)
        # Top-left
        glTexCoord2f(u0, v0)
        glVertex3f(-half_w, height * 2.0, 0.0)
        glEnd()

        glPopMatrix()
        glPopAttrib()

    def _draw_fallback_cube(self) -> None:
        """
        Draw a simple colored cube clearly ABOVE the floor.
        """
        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)
        glDisable(GL_TEXTURE_2D)
        glEnable(GL_LIGHTING)
        glDepthMask(GL_TRUE)

        glColor3f(0.2, 0.8, 0.2)  # bright green

        glPushMatrix()

        # Center cube around (x, y) so it clearly floats above y=0 floor.
        glTranslatef(self.x, self.y, self.z)

        size = self.sprite_size * 0.5  # half-size in world units

        glBegin(GL_QUADS)
        # Top
        glNormal3f(0, 1, 0)
        glVertex3f(-size, size, -size)
        glVertex3f( size, size, -size)
        glVertex3f( size, size,  size)
        glVertex3f(-size, size,  size)

        # Bottom
        glNormal3f(0, -1, 0)
        glVertex3f(-size, -size, -size)
        glVertex3f( size, -size, -size)
        glVertex3f( size, -size,  size)
        glVertex3f(-size, -size,  size)

        # Front (+Z)
        glNormal3f(0, 0, 1)
        glVertex3f(-size, -size, size)
        glVertex3f( size, -size, size)
        glVertex3f( size,  size, size)
        glVertex3f(-size,  size, size)

        # Back (-Z)
        glNormal3f(0, 0, -1)
        glVertex3f(-size, -size, -size)
        glVertex3f( size, -size, -size)
        glVertex3f( size,  size, -size)
        glVertex3f(-size,  size, -size)

        # Right (+X)
        glNormal3f(1, 0, 0)
        glVertex3f(size, -size, -size)
        glVertex3f(size, -size,  size)
        glVertex3f(size,  size,  size)
        glVertex3f(size,  size, -size)

        # Left (-X)
        glNormal3f(-1, 0, 0)
        glVertex3f(-size, -size, -size)
        glVertex3f(-size,  size, -size)
        glVertex3f(-size,  size,  size)
        glVertex3f(-size, -size,  size)
        glEnd()

        glPopMatrix()
        glPopAttrib()

    # ------------------------------
    #   2D ISOMETRIC RENDER (DIABLO STYLE)
    # ------------------------------

    def render_iso_2d(self, view, dungeon, screen_w: int, screen_h: int) -> None:
        """
        Diablo-style 2D isometric rendering.

        - Uses the same tile-space center as draw_dungeon_iso_2d (ViewState).
        - Converts player world (x, z) to tile coords, then to screen (sx, sy).
        - Draws a screen-aligned sprite with bottom-center anchored on the tile.
        """
        # If we don't have a sprite texture yet, just bail (or call _draw_fallback_cube())
        if self.sprite_texture_id is None:
            # Optional: comment this line in if you want a simple 2D debug marker
            # self._draw_fallback_cube()
            return

        vx, vy, vz = dungeon.voxel_scale
        center_tx = float(view.tile_x)
        center_tz = float(view.tile_y)

        # Player's tile coordinates (fractional is fine)
        tx = self.x / vx
        tz = self.z / vz

        # Screen center in pixels
        center_sx = screen_w // 2
        center_sy = screen_h // 2

        # Same tile footprint as draw_dungeon_iso_2d
        tile_w = 128
        tile_h = 64
        half_w = tile_w // 2
        half_h = tile_h // 2

        # Offset from camera center in tile space
        dx = tx - center_tx
        dz = tz - center_tz

        # Isometric mapping to screen space
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h

        # Sprite size on screen (in pixels)
        # Roughly one tile wide, ~3 tiles tall → Diablo-ish proportions.
        sprite_w = tile_w * 0.8
        sprite_h = tile_h * 3.0

        # Anchor bottom-center of sprite on (sx, sy)
        left   = sx - sprite_w / 2.0
        right  = sx + sprite_w / 2.0
        bottom = sy
        top    = sy - sprite_h

        # UVs from the 8-direction animation atlas
        u0, v0, u1, v1 = self.sprite_loader.get_current_uv()

        # 2D orthographic, no depth
        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)

        glDisable(GL_LIGHTING)
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

        # Set up pixel-space orthographic projection
        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0, screen_w, screen_h, 0, -1, 1)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glBindTexture(GL_TEXTURE_2D, self.sprite_texture_id)
        glColor4f(1.0, 1.0, 1.0, 1.0)

        # Draw sprite quad (top-left origin in screen space)
        glBegin(GL_QUADS)
        # top-left
        glTexCoord2f(u0, v0)
        glVertex2f(left, top)
        # top-right
        glTexCoord2f(u1, v0)
        glVertex2f(right, top)
        # bottom-right
        glTexCoord2f(u1, v1)
        glVertex2f(right, bottom)
        # bottom-left
        glTexCoord2f(u0, v1)
        glVertex2f(left, bottom)
        glEnd()

        # Restore matrices and GL state
        glPopMatrix()  # MODELVIEW
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)

        glPopAttrib()