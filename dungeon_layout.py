from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


class TileType(Enum):
    """
    High-level surface classification for a dungeon tile.

    These values are consumed by the rendering adapter to decide which sprite/
    mesh family to use when projecting dungeon data into the voxel scene.
    """

    VOID = auto()
    FLOOR = auto()
    WALL = auto()
    DOOR = auto()
    STAIRS_UP = auto()
    STAIRS_DOWN = auto()
    PILLAR = auto()


@dataclass(frozen=True)
class DungeonLayout:
    """
    Immutable description of a generated dungeon floor.

    The rendering stack currently depends on each of the attributes below:
        - width / height: tile dimensions for the floor grid.
        - tiles: numeric tile IDs. These are kept raw to preserve fidelity with
          source algorithms pulled from Diablo or SimpleDungeons.
        - classes: TileType classifications for every tile. Renderer logic uses
          these to pick the right sprite/mesh families without having to know
          about concrete tile IDs.
        - edge_map: a 2D grid of bitmasks where N=1, W=2, S=4, E=8. Used for
          wall band placement when adapting to voxels.
        - wall_slots: optional (x, z) pairs earmarked for explicit wall actors.
        - metadata: grab bag for generator specific annotations.
    """

    width: int
    height: int
    tiles: List[List[int]]
    classes: List[List[TileType]]
    edge_map: List[List[int]]
    wall_slots: Set[Tuple[int, int]]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def as_size(self) -> Tuple[int, int]:
        """Convenience helper for code that just needs the 2D bounds."""
        return self.width, self.height


@dataclass
class DungeonGenerationConfig:
    """
    Shared configuration scaffold for the hybrid generator.

    Only a subset of these options are consumed by today's classic layout
    builder, but defining them now locks in the knobs the new system must honor:
        - seed: RNG seed (None => random).
        - width/height: tile grid extents.
        - enable_boss_room: keep existing boss/quest terminus behavior.
        - enable_quest_rooms: allow Diablo set pieces to spawn.
        - quest_flags: optional quest identifiers to force into the layout.
        - simple_room_weight / diablo_room_weight: weighting when mixing
          SimpleDungeons prefabs with Diablo cathedral rooms.
        - allow_boss_overwrite: whether late-phase rooms can overwrite the boss
          slot (useful for debugging).
    """

    width: int = 30
    height: int = 30
    enable_boss_room: bool = False
    enable_quest_rooms: bool = False
    quest_flags: Sequence[str] = ()
    simple_room_weight: float = 0.5
    diablo_room_weight: float = 0.5
    allow_boss_overwrite: bool = False
    seed: Optional[int] = None

    def normalized_room_weights(self) -> Tuple[float, float]:
        """Return the blended weights clamped to a stable range."""
        simple = max(0.0, self.simple_room_weight)
        diablo = max(0.0, self.diablo_room_weight)
        total = simple + diablo
        if total <= 0:
            return 0.5, 0.5
        return simple / total, diablo / total

