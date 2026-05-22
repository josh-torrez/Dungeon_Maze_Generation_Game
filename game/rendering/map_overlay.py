from __future__ import annotations

from OpenGL.GL import (
    GL_BLEND,
    GL_COLOR_BUFFER_BIT,
    GL_ENABLE_BIT,
    GL_LIGHTING,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_MODELVIEW,
    GL_PROJECTION,
    GL_QUADS,
    GL_SRC_ALPHA,
    GL_TEXTURE_2D,
    GL_DEPTH_TEST,
    glBegin,
    glBlendFunc,
    glColor4f,
    glDisable,
    glEnable,
    glEnd,
    glLoadIdentity,
    glMatrixMode,
    glOrtho,
    glPopAttrib,
    glPopMatrix,
    glPushAttrib,
    glPushMatrix,
    glVertex2f,
)
from game.systems.fog_of_war import FogOfWar

FLOORISH = {"FLOOR", "PILLAR", "DOOR", "DOOR_L", "DOOR_R", "STAIRS"}
WALLISH = {"WALL", "WALL_L", "WALL_R"}
STAIR_CELLS = {"STAIRS"}
VOID_CELLS = {"VOID"}


def _cell_color(cell: str | None) -> tuple[float, float, float, float]:
    if not cell:
        return 0.0, 0.0, 0.0, 0.0
    cell_upper = cell.upper()
    if cell_upper in STAIR_CELLS:
        return 0.95, 0.85, 0.35, 0.85
    if cell_upper in {"DOOR", "DOOR_L", "DOOR_R"}:
        return 0.9, 0.65, 0.3, 0.65
    if cell_upper in FLOORISH:
        return 0.75, 0.75, 0.75, 0.35
    if cell_upper in WALLISH:
        return 0.2, 0.2, 0.2, 0.65
    if cell_upper in VOID_CELLS:
        return 0.05, 0.05, 0.05, 0.2
    return 0.45, 0.45, 0.45, 0.25


def _iso_coords(tx: float, tz: float) -> tuple[float, float]:
    """Return normalized isometric coordinates for the given tile location."""
    iso_x = tx - tz
    iso_y = (tx + tz) * 0.5
    return iso_x, iso_y


def _compute_bounds(width: int, depth: int) -> tuple[float, float, float, float]:
    corners = [
        _iso_coords(0.0, 0.0),
        _iso_coords(width, 0.0),
        _iso_coords(0.0, depth),
        _iso_coords(width, depth),
    ]
    min_x = min(ix for ix, _ in corners) - 1.0
    max_x = max(ix for ix, _ in corners) + 1.0
    min_y = min(iy for _, iy in corners) - 0.5
    max_y = max(iy for _, iy in corners) + 0.5
    return min_x, max_x, min_y, max_y


def draw_map_overlay(
    dungeon,
    player_tile: tuple[float, float] | None,
    screen_w: int,
    screen_h: int,
    padding_ratio: float = 0.08,
    fog: FogOfWar | None = None,
) -> None:
    grid = getattr(dungeon, "grid", None)
    if not grid:
        return
    layer = grid[0]
    depth = len(layer)
    if depth == 0:
        return
    width = len(layer[0])
    if width == 0:
        return

    min_tile_x = width
    max_tile_x = -1
    min_tile_z = depth
    max_tile_z = -1
    for tz in range(depth):
        for tx in range(width):
            cell = layer[tz][tx]
            if not cell or cell.upper() in VOID_CELLS:
                continue
            if tx < min_tile_x:
                min_tile_x = tx
            if tx > max_tile_x:
                max_tile_x = tx
            if tz < min_tile_z:
                min_tile_z = tz
            if tz > max_tile_z:
                max_tile_z = tz

    if max_tile_x < min_tile_x or max_tile_z < min_tile_z:
        return

    bounds_width = max_tile_x - min_tile_x + 1
    bounds_depth = max_tile_z - min_tile_z + 1

    min_iso_x, max_iso_x, min_iso_y, max_iso_y = _compute_bounds(bounds_width, bounds_depth)
    span_x = max_iso_x - min_iso_x
    span_y = max_iso_y - min_iso_y
    if span_x <= 0.0 or span_y <= 0.0:
        return

    usable_w = screen_w * (1.0 - padding_ratio * 2.0)
    usable_h = screen_h * (1.0 - padding_ratio * 2.0)
    if usable_w <= 0.0 or usable_h <= 0.0:
        return

    scale = min(usable_w / span_x, usable_h / span_y)
    scaled_w = span_x * scale
    scaled_h = span_y * scale
    origin_x = (screen_w - scaled_w) * 0.5
    origin_y = (screen_h - scaled_h) * 0.5

    def to_screen(tx: float, tz: float) -> tuple[float, float]:
        local_x = tx - min_tile_x
        local_z = tz - min_tile_z
        ix, iy = _iso_coords(local_x, local_z)
        sx = origin_x + (ix - min_iso_x) * scale
        sy = origin_y + (iy - min_iso_y) * scale
        return sx, sy

    glPushAttrib(GL_COLOR_BUFFER_BIT | GL_ENABLE_BIT)
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    glDisable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, screen_w, screen_h, 0, -1, 1)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    glBegin(GL_QUADS)
    for tz in range(min_tile_z, max_tile_z + 1):
        for tx in range(min_tile_x, max_tile_x + 1):
            cell = layer[tz][tx]
            if fog is not None and not fog.is_revealed(tx, tz):
                continue
            if cell and cell.upper() in VOID_CELLS:
                continue
            r, g, b, a = _cell_color(cell)
            if a <= 0.0:
                continue
            top = to_screen(tx + 0.5, tz)
            right = to_screen(tx + 1.0, tz + 0.5)
            bottom = to_screen(tx + 0.5, tz + 1.0)
            left = to_screen(tx, tz + 0.5)
            glColor4f(r, g, b, a)
            glVertex2f(*top)
            glVertex2f(*right)
            glVertex2f(*bottom)
            glVertex2f(*left)
    glEnd()

    if player_tile is not None:
        px, py = to_screen(player_tile[0], player_tile[1])
        marker_size = max(4.0, scale * 0.4)
        glBegin(GL_QUADS)
        glColor4f(0.95, 0.2, 0.2, 0.95)
        glVertex2f(px - marker_size, py - marker_size)
        glVertex2f(px + marker_size, py - marker_size)
        glVertex2f(px + marker_size, py + marker_size)
        glVertex2f(px - marker_size, py + marker_size)
        glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glPopAttrib()
