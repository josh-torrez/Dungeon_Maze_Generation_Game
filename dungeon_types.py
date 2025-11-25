# dungeon_types.py
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import List, Tuple, Optional


class Direction(Enum):
    POS_X = auto()
    NEG_X = auto()
    POS_Z = auto()
    NEG_Z = auto()


DIR_VECTORS = {
    Direction.POS_X: (1, 0, 0),
    Direction.NEG_X: (-1, 0, 0),
    Direction.POS_Z: (0, 0, 1),
    Direction.NEG_Z: (0, 0, -1),
}


@dataclass
class DoorInstance:
    gx: int
    gy: int
    gz: int
    lx: float
    ly: float
    lz: float
    direction: Direction
    target_type: str          # "CORRIDOR" or "ROOM"
    target_room: Optional["PlacedRoomGL"] = None


@dataclass
class RoomPrefabGL:
    name: str
    size_voxels: Tuple[int, int, int]
    doors: List["DoorInstance"] = field(default_factory=list)
    min_count: int = 0
    max_count: int = 3
    is_stair_room: bool = False
    is_starting_room: bool = False  # Flag to mark the starting room


@dataclass
class PlacedRoomGL:
    prefab: RoomPrefabGL
    grid_x: int
    grid_y: int
    grid_z: int
    doors: List[DoorInstance] = field(default_factory=list)

    def iter_voxels(self):
        """
        Yield all voxel grid positions occupied by this room.
        """
        sx, sy, sz = self.prefab.size_voxels
        for y in range(sy):
            for z in range(sz):
                for x in range(sx):
                    yield self.grid_x + x, self.grid_y + y, self.grid_z + z

    def world_position(self, voxel_scale):
        """
        Convert room grid origin to world coordinates.
        """
        vx, vy, vz = voxel_scale
        return self.grid_x * vx, self.grid_y * vy, self.grid_z * vz