# classic_adapter.py

from __future__ import annotations
from typing import Any

from classic_dungeon import TileType
from diablo_tiles import describe_tile
from dungeon_layout import DungeonLayout


def build_voxel_dungeon_from_classic(
    classic: DungeonLayout,
    height: int,
    voxel_scale: tuple[float, float, float],
) -> dict[str, Any]:
    """
    Convert a DungeonLayout into a render-ready structure:
        - grid: 3D voxel grid [y][z][x] with movement categories ("FLOOR", "DOOR", etc.)
        - tile_keys: 2D sprite-key map [z][x] for rendering
        - edge_map / wall_slots: carried over from layout
        - voxel_scale, dungeon_size: passthrough metadata
    """
    width, depth = classic.width, classic.height

    grid: list[list[list[Any]]] = [
        [[None for _ in range(width)] for _ in range(depth)]
        for _ in range(height)
    ]
    tile_keys: list[list[str | None]] = [
        [None for _ in range(width)] for _ in range(depth)
    ]

    for x in range(width):
        for z in range(depth):
            tile_id = classic.tiles[x][z]
            tile_def = describe_tile(tile_id)
            tile_keys[z][x] = tile_def.sprite_key
            tile_type = tile_def.tile_type

            if tile_type == TileType.VOID:
                grid[0][z][x] = "VOID"
            elif tile_type == TileType.DOOR:
                if tile_def.sprite_key in ("l1_door_right", "l1_door_plug_v"):
                    grid[0][z][x] = "DOOR_R"
                else:
                    grid[0][z][x] = "DOOR_L"
            elif tile_type in (TileType.STAIRS_UP, TileType.STAIRS_DOWN):
                grid[0][z][x] = "STAIRS"
            elif tile_type == TileType.PILLAR:
                grid[0][z][x] = "PILLAR"
            elif tile_type == TileType.WALL:
                grid[0][z][x] = "WALL"
            else:
                grid[0][z][x] = "FLOOR"

    dungeon_size = (width, height, depth)

    return {
        "grid": grid,
        "tile_keys": tile_keys,
        "edge_map": classic.edge_map,
        "wall_slots": classic.wall_slots,
        "voxel_scale": voxel_scale,
        "dungeon_size": dungeon_size,
    }
