# classic_adapter.py

from __future__ import annotations
from typing import Any

from classic_dungeon import ClassicDungeon, TileType


def build_voxel_dungeon_from_classic(
    classic: ClassicDungeon,
    height: int,
    voxel_scale: tuple[float, float, float],
) -> list[list[list[Any]]]:
    """
    Convert a ClassicDungeon (2D tile map) into a 3D voxel grid:

        grid[y][z][x]

    where each cell in layer y=0 contains one of:
        "FLOOR", "WALL", "DOOR", "STAIRS", "PILLAR", or None

    Higher layers (y > 0) are initialized to None for now.
    """
    width, depth = classic.width, classic.height  # x = width, z = depth

    # Allocate empty 3D grid: [height][depth][width]
    grid: list[list[list[Any]]] = [
        [[None for _ in range(width)] for _ in range(depth)]
        for _ in range(height)
    ]

    # Fill y = 0 layer from classic.classes[x][z]
    for x in range(width):
        for z in range(depth):
            tile_type = classic.classes[x][z]

            if tile_type == TileType.VOID:
                continue  # leave as None

            if tile_type == TileType.FLOOR:
                grid[0][z][x] = "FLOOR"
            elif tile_type == TileType.WALL:
                grid[0][z][x] = "WALL"
            elif tile_type == TileType.DOOR:
                grid[0][z][x] = "DOOR"
            elif tile_type in (TileType.STAIRS_UP, TileType.STAIRS_DOWN):
                grid[0][z][x] = "STAIRS"
            elif tile_type == TileType.PILLAR:
                grid[0][z][x] = "PILLAR"

    return grid
