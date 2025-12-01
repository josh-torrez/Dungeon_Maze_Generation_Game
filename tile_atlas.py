# tile_atlas.py

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Dict

from PIL import Image

from diablo_tiles import required_sprite_key_map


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
    floor: AtlasRegion | None
    stairs: AtlasRegion | None
    pillar_floor: AtlasRegion | None

    # walls
    wall_left: AtlasRegion | None
    wall_right: AtlasRegion | None
    wall_corner: AtlasRegion | None

    # doors
    door_left: AtlasRegion | None
    door_right: AtlasRegion | None

    # logical tile footprint on screen (for iso mapping)
    tile_w: float
    tile_h: float
    sprite_regions: dict[str, AtlasRegion | None] = field(default_factory=dict)

    def region_for_sprite(self, key: str) -> AtlasRegion | None:
        return self.sprite_regions.get(key)


ATLAS_COLS = 20
ATLAS_ROWS = 11
ATLAS_PAD = 1  # 1px border between cells


def load_dungeon_atlas(load_texture_func, image_path: str | None = None) -> DungeonAtlas:
    if image_path is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        image_path = os.path.join(base_dir, "Assets", "tile_atlas.png")

    tex_id = load_texture_func(image_path)

    with Image.open(image_path) as atlas_img:
        img_w, img_h = atlas_img.size

    cell_w = ((img_w -1) - (ATLAS_COLS + 1) * ATLAS_PAD) / ATLAS_COLS
    cell_h = ((img_h - 10)- (ATLAS_ROWS + 1) * ATLAS_PAD) / ATLAS_ROWS

    def cell_uv(col: int, row: int) -> AtlasRegion:
        x0 = ATLAS_PAD + col * (cell_w + ATLAS_PAD)
        y0 = ATLAS_PAD + row * (cell_h + ATLAS_PAD)
        x1 = x0 + cell_w
        y1 = y0 + cell_h
        return AtlasRegion(x0 / img_w, y0 / img_h, x1 / img_w, y1 / img_h)

    default_floor = cell_uv(12, 0)
    default_stairs = cell_uv(12, 0)
    default_pillar = cell_uv(12, 0)
    default_wall_left = cell_uv(12, 0)
    default_wall_right = cell_uv(12, 0)
    default_corner = cell_uv(12, 0)
    default_door_left = cell_uv(9, 1)
    default_door_right = cell_uv(10, 1)

    tile_w = cell_w
    tile_h = cell_h
    
    sprite_coords: Dict[str, tuple[int, int]] = {
        "l1_wall_block_a": (0, 0),
        "l1_wall_block_b": (1, 0),
        "l1_wall_corner_a": (3, 0),
        "l1_wall_corner_b": (3, 0),
        "l1_wall_corner_c": (3, 0),
        "l1_stairs_down_step_a": (5, 3),
        "l1_stairs_down_step_b": (2, 3),
        "l1_stairs_down_riser_a": (3, 3),
        "l1_stairs_down_riser_b": (4, 3),
        "l1_stairs_down": (5, 3),
        "l1_stairs_down_piece_a": (16, 2),
        "l1_stairs_down_piece_b": (17, 2),
        "l1_stairs_down_piece_c": (18, 2),
        "l1_stairs_down_piece_d": (19, 2),
    }

    sprite_map: Dict[str, AtlasRegion | None] = {}
    for key in required_sprite_key_map().keys():
        col, row = sprite_coords.get(key, (12, 0))
        sprite_map[key] = cell_uv(col, row)
    _validate_sprite_map(sprite_map)

    floor = sprite_map.get("l1_floor_a", default_floor)
    stairs = sprite_map.get("l1_stairs_up", default_stairs)
    pillar_floor = sprite_map.get("l1_column", default_pillar)
    wall_left = sprite_map.get("l1_wall_block_a", default_wall_left)
    wall_right = sprite_map.get("l1_wall_block_b", default_wall_right)
    wall_corner = sprite_map.get("l1_wall_corner_a", default_corner)
    door_left = sprite_map.get("l1_door_left", default_door_left)
    door_right = sprite_map.get("l1_door_right", default_door_right)

    return DungeonAtlas(
        texture_id=tex_id,
        sprite_regions=sprite_map,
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


def _validate_sprite_map(sprite_map: dict[str, AtlasRegion | None]) -> None:
    required = required_sprite_key_map()
    missing = [key for key in required if key not in sprite_map]
    if missing:
        print(f"[atlas] Missing sprite mappings for keys: {missing}")
