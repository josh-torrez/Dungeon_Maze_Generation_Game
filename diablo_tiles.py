from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping

from dungeon_layout import TileType


@dataclass(frozen=True)
class DiabloTileDef:
    """
    Metadata describing a Diablo L1 tile ID.

    sprite_key values are placeholders that the renderer can hook into once the
    proper textures/meshes are imported. Using explicit keys now makes it easy
    to search for missing assets later.
    """

    tile_id: int
    name: str
    tile_type: TileType
    sprite_key: str
    notes: str = ""


# Placeholder sprite identifiers that the renderer should support.  The actual
# atlas/mesh imports will happen once the hybrid generator is complete.
REQUIRED_SPRITE_KEYS: Mapping[str, str] = {
    "l1_wall_block_a": "Default cathedral wall",
    "l1_wall_block_b": "Vertical wall slab / column",
    "l1_wall_corner_a": "Wall tee / outer corner",
    "l1_wall_corner_b": "Wall inner corner",
    "l1_wall_corner_c": "Wall exterior cap",
    "l1_stairs_down_step_a": "Stair segment A",
    "l1_stairs_down_step_b": "Stair segment B",
    "l1_stairs_down_riser_a": "Stair riser A",
    "l1_stairs_down_riser_b": "Stair riser B",
    "l1_stairs_down": "Single-piece stairs down placeholder",
}


# Minimal subset of L1 tiles required for early layout recreation. We can extend
# this dictionary as more minisets are ported from drlg_l1.cpp.
DIABLO_L1_TILES: Dict[int, DiabloTileDef] = {
    0: DiabloTileDef(0, "VOID", TileType.VOID, "l1_floor_void", notes="Treat as empty/skip when stamping prefabs."),
    2: DiabloTileDef(2, "WALL_A", TileType.WALL, "l1_wall_block_a"),
    8: DiabloTileDef(8, "WALL_TEE", TileType.WALL, "l1_wall_corner_a"),
    9: DiabloTileDef(9, "WALL_CORNER_INNER", TileType.WALL, "l1_wall_corner_b"),
    10: DiabloTileDef(10, "WALL_CORNER_OUTER", TileType.WALL, "l1_wall_corner_c"),
    57: DiabloTileDef(57, "STAIRS_SEG_A", TileType.STAIRS_UP, "l1_stairs_down_step_a"),
    58: DiabloTileDef(58, "STAIRS_SEG_B", TileType.STAIRS_UP, "l1_stairs_down_step_b"),
    59: DiabloTileDef(59, "STAIRS_SEG_C", TileType.STAIRS_UP, "l1_stairs_down_riser_a"),
    60: DiabloTileDef(60, "STAIRS_SEG_D", TileType.STAIRS_UP, "l1_stairs_down_riser_b"),
    62: DiabloTileDef(62, "STAIRS_DOWN", TileType.STAIRS_DOWN, "l1_stairs_down"),
}


FALLBACK_TILE_DEF = DiabloTileDef(
    tile_id=-1,
    name="FLOOR_FALLBACK",
    tile_type=TileType.FLOOR,
    sprite_key="l1_floor_a",
    notes="Automatically used when an unknown tile ID is encountered.",
)


def describe_tile(tile_id: int) -> DiabloTileDef:
    """
    Return the descriptor for a Diablo tile ID.

    Unknown IDs resolve to a floor placeholder so early testing still renders.
    """

    return DIABLO_L1_TILES.get(tile_id, FALLBACK_TILE_DEF)


def required_sprite_key_map() -> Dict[str, str]:
    """Expose the placeholder sprite requirements for validation/UI output."""

    return dict(REQUIRED_SPRITE_KEYS)
