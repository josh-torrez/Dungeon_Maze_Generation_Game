# perspective.py

from dataclasses import dataclass
from typing import Tuple

from OpenGL.GL import (
    glMatrixMode,
    glLoadIdentity,
    glOrtho,
    glRotatef,
    glTranslatef,
    GL_PROJECTION,
    GL_MODELVIEW,
)

import math


# ====================================================
#   VIEW STATE (TILE-SPACE CAMERA CENTER)
# ====================================================

@dataclass
class ViewState:
    """
    Camera center in tile coordinates.

    tile_x, tile_y are "dungeon tile" coordinates, like Diablo's ViewX/ViewY.
    We convert these to world XZ using the tile_size in the camera.
    """
    tile_x: float = 0.0
    tile_y: float = 0.0


# ====================================================
#   SCROLLRT-STYLE ISOMETRIC CAMERA
# ====================================================

class IsometricCamera:
    """
    ScrollRT-style isometric orthographic camera.

    Geometry:
    - Orthographic projection
    - Yaw = -45°  → world X/Z become a diamond on screen
    - Pitch ≈ 35.264° = atan(1 / sqrt(2)) → true 2:1 isometric

    World model:
    - Tiles live on the XZ plane (Y is up).
    - Each tile is `tile_size` units wide and deep.
    - Camera looks down with fixed yaw/pitch.
    - We center the view on ViewState.tile_x/tile_y converted to world.
    """

    def __init__(
            self,
            tile_size: float = 1.0,
            camera_height: float = 16.0,
            yaw_deg: float = -45.0,
            pitch_deg: float = 35.2643897,  # ≈ atan(1/sqrt(2)) in degrees
            zoom_tiles: float = 40.0,
    ) -> None:
        self.tile_size = tile_size
        self.camera_height = camera_height
        self.yaw_deg = yaw_deg
        self.pitch_deg = pitch_deg
        self.zoom_tiles = zoom_tiles

        # Compatibility fields in case other code expects them
        self.yaw = yaw_deg
        self.pitch = pitch_deg
        self.height_offset = camera_height

        self._screen_width = 1
        self._screen_height = 1

    # ---------- tile ↔ world helpers ----------

    def tile_to_world(self, tile_x: float, tile_y: float) -> Tuple[float, float]:
        """
        Convert tile coordinates (x, y) to world XZ coordinates.

        We center the camera on the middle of the tile by adding +0.5.
        """
        world_x = (tile_x + 0.5) * self.tile_size
        world_z = (tile_y + 0.5) * self.tile_size
        return world_x, world_z

    # ---------- projection ----------

    def set_projection(self, screen_width: int, screen_height: int) -> None:
        """
        Set an orthographic projection based on zoom_tiles and tile_size.

        Call this once at startup and again on window resize.
        """
        self._screen_width = max(1, screen_width)
        self._screen_height = max(1, screen_height)

        aspect = self._screen_height / self._screen_width

        half_width_world = self.zoom_tiles * self.tile_size
        half_height_world = half_width_world * aspect

        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        glOrtho(
            -half_width_world,
            +half_width_world,
            -half_height_world,
            +half_height_world,
            -1000.0,
            +1000.0,
        )
        glMatrixMode(GL_MODELVIEW)

    # ---------- view transform ----------

    def apply(self, view: ViewState, target_y: float = 0.0) -> None:
        """
        Apply the camera view transform for the current frame.

        - view: tile-space center (ViewState)
        - target_y: ground height in world units (usually 0)
        """
        center_x, center_z = self.tile_to_world(view.tile_x, view.tile_y)

        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()

        # Camera position in world space
        cam_x = center_x
        cam_y = target_y + self.camera_height
        cam_z = center_z

        # Standard OpenGL "camera" transform:
        # rotate by NEGATIVE camera angles, then translate by NEGATIVE camera pos.
        glRotatef(-self.pitch_deg, 1.0, 0.0, 0.0)  # look down
        glRotatef(-self.yaw_deg,   0.0, 1.0, 0.0)  # yaw
        glTranslatef(-cam_x, -cam_y, -cam_z)


# ====================================================
#   OPTIONAL EDGE-SCROLLING (NOT USED IN NEW MAIN)
# ====================================================

def update_edge_scroll(
        view: ViewState,
        mouse_x: int,
        mouse_y: int,
        screen_width: int,
        screen_height: int,
        dungeon_min_x: int,
        dungeon_min_y: int,
        dungeon_max_x: int,
        dungeon_max_y: int,
        edge_pixels: int = 20,
        scroll_speed_tiles: float = 0.25,
) -> bool:
    """
    Scroll the view when the mouse is near the screen edges.
    Returns True if view changed.

    This is handy if you later want a free-scrolling camera like Diablo.
    """
    changed = False

    # Left
    if mouse_x < edge_pixels:
        new_x = max(dungeon_min_x, view.tile_x - scroll_speed_tiles)
        if new_x != view.tile_x:
            view.tile_x = new_x
            changed = True

    # Right
    if mouse_x > screen_width - edge_pixels:
        new_x = min(dungeon_max_x, view.tile_x + scroll_speed_tiles)
        if new_x != view.tile_x:
            view.tile_x = new_x
            changed = True

    # Top
    if mouse_y < edge_pixels:
        new_y = max(dungeon_min_y, view.tile_y - scroll_speed_tiles)
        if new_y != view.tile_y:
            view.tile_y = new_y
            changed = True

    # Bottom
    if mouse_y > screen_height - edge_pixels:
        new_y = min(dungeon_max_y, view.tile_y + scroll_speed_tiles)
        if new_y != view.tile_y:
            view.tile_y = new_y
            changed = True

    return changed