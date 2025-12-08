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

# Base 2:1 isometric tile dimensions.
DIABLO_BASE_TILE_WIDTH = 64.0
DIABLO_BASE_TILE_HEIGHT = 32.0
DIABLO_ISO_ASPECT = DIABLO_BASE_TILE_HEIGHT / DIABLO_BASE_TILE_WIDTH


def iso_tile_height(tile_width_pixels: float, iso_aspect: float = DIABLO_ISO_ASPECT) -> float:
    """Return the on-screen height of an isometric tile footprint."""
    return tile_width_pixels * iso_aspect


def iso_half_extents(
    tile_width_pixels: float,
    iso_aspect: float = DIABLO_ISO_ASPECT,
) -> Tuple[float, float]:
    """Return (half_width_px, half_height_px) for the projection."""
    half_w = tile_width_pixels * 0.5
    half_h = iso_tile_height(tile_width_pixels, iso_aspect) * 0.5
    return half_w, half_h


@dataclass
class ViewState:
    """Tile-space camera center."""
    tile_x: float = 0.0
    tile_y: float = 0.0


class IsometricCamera:
    """Orthographic camera for the 2:1 isometric projection."""

    def __init__(
            self,
            tile_size: float = 1.0,
            camera_height: float = 16.0,
            yaw_deg: float = -45.0,
            pitch_deg: float = 35.2643897,  # atan(1/sqrt(2)) in degrees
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

    def tile_to_world(self, tile_x: float, tile_y: float) -> Tuple[float, float]:
        """Convert tile coordinates to world XZ coordinates (tile center)."""
        world_x = (tile_x + 0.5) * self.tile_size
        world_z = (tile_y + 0.5) * self.tile_size
        return world_x, world_z

    def set_projection(self, screen_width: int, screen_height: int) -> None:
        """Set an orthographic projection based on zoom_tiles and tile_size."""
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

    def apply(self, view: ViewState, target_y: float = 0.0) -> None:
        """Apply the camera transform for the current frame."""
        center_x, center_z = self.tile_to_world(view.tile_x, view.tile_y)

        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()

        cam_x = center_x
        cam_y = target_y + self.camera_height
        cam_z = center_z

        glRotatef(-self.pitch_deg, 1.0, 0.0, 0.0)
        glRotatef(-self.yaw_deg, 0.0, 1.0, 0.0)
        glTranslatef(-cam_x, -cam_y, -cam_z)
