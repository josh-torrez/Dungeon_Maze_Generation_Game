# tile_atlas.py

from __future__ import annotations
from dataclasses import dataclass
import os


@dataclass
class AtlasRegion:
    """UV region inside the atlas (OpenGL texture coords)."""
    u0: float
    v0: float
    u1: float
    v1: float


@dataclass
class DungeonAtlas:
    texture_id: int

    # floor-ish tiles
    floor: AtlasRegion
    stairs: AtlasRegion
    pillar_floor: AtlasRegion

    # walls
    wall_left: AtlasRegion
    wall_right: AtlasRegion
    wall_corner: AtlasRegion

    # doors
    door_left: AtlasRegion
    door_right: AtlasRegion

    # logical tile footprint on screen (for iso mapping)
    tile_w: float
    tile_h: float


TEX_W, TEX_H   = 1920.0, 1080.0
CELL_W, CELL_H = 128.0, 144.0


def _cell_uv(col: int, row: int) -> AtlasRegion:
    """
    Return UVs for a full 128x144 cell at (col,row).
    We assume the texture is uploaded unflipped, so V grows down.
    If your image appears upside-down, swap v0/v1.
    """
    x0 = col * CELL_W
    y0 = row * CELL_H
    x1 = x0 + CELL_W
    y1 = y0 + CELL_H

    u0 = x0 / TEX_W
    u1 = x1 / TEX_W
    v0 = y0 / TEX_H
    v1 = y1 / TEX_H

    return AtlasRegion(u0, v0, u1, v1)


def load_dungeon_atlas(load_texture_func, image_path: str | None = None) -> DungeonAtlas:
    """
    Layout (rows from TOP, 0-based):

        r0: c0 wall_l,  c1 wall_r,  c2 wall_corner
        r1: c0 floor
        r2: c0 floor_stairs
        r3: c0 pillar_floor
        r4: c0 door_l,  c1 door_r
    """
    if image_path is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        image_path = os.path.join(base_dir, "Assets", "atlas.png")

    tex_id = load_texture_func(image_path)

    # row indices
    ROW_WALLS   = 0
    ROW_FLOOR   = 1
    ROW_STAIRS  = 2
    ROW_PILLAR  = 3
    ROW_DOORS   = 4

    # full-cell regions (we rely on alpha for padding)
    wall_left   = _cell_uv(0, ROW_WALLS)
    wall_right  = _cell_uv(1, ROW_WALLS)
    wall_corner = _cell_uv(2, ROW_WALLS)

    floor        = _cell_uv(0, ROW_FLOOR)
    stairs       = _cell_uv(0, ROW_STAIRS)
    pillar_floor = _cell_uv(0, ROW_PILLAR)

    door_left    = _cell_uv(0, ROW_DOORS)  # NW door
    door_right   = _cell_uv(1, ROW_DOORS)  # NE door

    # logical tile footprint based on the actual diamond (0..128, 81..144)
    tile_w = 128.0
    tile_h = 63.0

    return DungeonAtlas(
        texture_id=tex_id,
        floor=floor,
        stairs=stairs,
        pillar_floor=pillar_floor,
        wall_left=wall_left,
        wall_right=wall_right,
        wall_corner=wall_corner,
        door_left=door_left,
        door_right=door_right,
        tile_w=tile_w,
        tile_h=tile_h,
    )
