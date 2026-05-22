# player.py

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence, Tuple, TYPE_CHECKING

from OpenGL.GL import *

from game.rendering.perspective import DIABLO_ISO_ASPECT, iso_half_extents
from game.rendering.shader_program import ShaderProgram
from game.assets_loaders.sprite_atlas import SpriteAtlas, SpriteAnimationSet

if TYPE_CHECKING:
    from game.entities.enemies import Enemy


class SpriteLoader:
    """
    Sprite animation helper that works with a SpriteAnimationSet containing
    8-direction atlases (idle/walk/attack, etc.).
    """

    def __init__(
        self,
        animations: SpriteAnimationSet,
        frames_per_second: float = 12.0,
        max_tick: float | None = None,
    ) -> None:
        self.animations = animations
        self.fps = frames_per_second
        self.frame_duration = 1.0 / max(1e-5, frames_per_second)
        self.max_tick = max_tick

        self.animation_time = 0.0
        self.current_frame = 0
        self.is_moving = False

        self.current_state: str = animations.default_state
        self.current_direction: str = self._current_atlas().default_direction
        self.hold_last_frame: bool = False

    def _current_atlas(self) -> SpriteAtlas:
        return self.animations.atlas(self.current_state)

    def get_state(self) -> str:
        return self.current_state

    def set_state(self, state: str, reset: bool = False, hold_last_frame: bool = False) -> None:
        resolved = self.animations.resolve_state(state)
        self.hold_last_frame = hold_last_frame
        if resolved == self.current_state:
            if reset:
                self.animation_time = 0.0
                self.current_frame = 0
            return
        self.current_state = resolved
        atlas = self._current_atlas()
        if self.current_direction not in atlas.directions:
            self.current_direction = atlas.default_direction
        if reset:
            self.animation_time = 0.0
            self.current_frame = 0

    def set_direction(self, direction: str) -> None:
        atlas = self._current_atlas()
        resolved = direction if direction in atlas.directions else atlas.default_direction
        if resolved == self.current_direction:
            return
        self.current_direction = resolved
        self.animation_time = 0.0
        self.current_frame = 0

    def update(self, dt: float, is_moving: bool) -> None:
        if self.max_tick is not None and self.max_tick > 0.0:
            dt = min(dt, self.max_tick)

        self.is_moving = is_moving
        atlas = self._current_atlas()
        frame_count = atlas.frame_count(self.current_direction)

        if frame_count <= 1:
            self.animation_time = 0.0
            self.current_frame = 0
            return

        if self.hold_last_frame and self.current_frame >= frame_count - 1:
            return

        self.animation_time += dt
        while self.animation_time >= self.frame_duration:
            self.animation_time -= self.frame_duration
            if self.hold_last_frame:
                if self.current_frame < frame_count - 1:
                    self.current_frame += 1
                if self.current_frame >= frame_count - 1:
                    self.current_frame = frame_count - 1
                    self.animation_time = 0.0
                    break
            else:
                self.current_frame = (self.current_frame + 1) % frame_count

    def get_current_uv(self) -> Tuple[float, float, float, float]:
        frame = self._current_atlas().get_frame(self.current_direction, self.current_frame)
        if frame is None:
            return 0.0, 0.0, 0.0, 0.0
        return frame.u0, frame.v0, frame.u1, frame.v1

    def get_current_texture_id(self) -> int | None:
        return self._current_atlas().texture_id

    def get_frame_pixel_size(self) -> tuple[int, int]:
        atlas = self._current_atlas()
        return atlas.frame_width, atlas.frame_height


@dataclass
class Player:
    x: float
    y: float
    z: float
    sprite_loader: SpriteLoader
    iso_tile_width: float = 128.0
    iso_aspect: float = DIABLO_ISO_ASPECT
    sprite_width_tiles: float = 0.8
    sprite_height_tiles: float = 1.6
    base_sprite_pixel_width: float = 96.0
    base_sprite_pixel_height: float = 96.0
    idle_face_delay_frames: int = 8
    max_health: float = 100.0
    health: float = 100.0
    attack_damage: tuple[int, int] = (6, 10)
    attack_radius: float = 8.0
    attack_cooldown: float = 0.6
    attack_animation_time: float = 0.32
    hit_animation_time: float = 0.4
    attack_timer: float = 0.0
    attack_animation_timer: float = 0.0
    hit_animation_timer: float = 0.0
    special_resource_max: float = 3.0
    special_resource: float = 3.0
    special_regen_rate: float = 0.15
    special_cost: float = 1.0

    COLLISION_PADDING: float = 0.30

    is_moving: bool = False
    _idle_counter: int = 0
    _last_direction: str = "S"
    invincible: bool = False

    def update_facing_direction(self, dx: float, dz: float) -> None:
        if dx == 0.0 and dz == 0.0:
            return

        screen_dx = dz - dx
        screen_dz = dx + dz
        if screen_dx == 0.0 and screen_dz == 0.0:
            return

        angle = math.degrees(math.atan2(-screen_dz, screen_dx))
        if angle < 0:
            angle += 360.0

        if 337.5 <= angle or angle < 22.5:
            direction = "W"
        elif 22.5 <= angle < 67.5:
            direction = "NW"
        elif 67.5 <= angle < 112.5:
            direction = "N"
        elif 112.5 <= angle < 157.5:
            direction = "NE"
        elif 157.5 <= angle < 202.5:
            direction = "E"
        elif 202.5 <= angle < 247.5:
            direction = "SE"
        elif 247.5 <= angle < 292.5:
            direction = "S"
        else:
            direction = "SW"

        self.sprite_loader.set_direction(direction)
        self._last_direction = direction
        self._idle_counter = self.idle_face_delay_frames

    def set_input_direction(self, direction: str | None) -> None:
        if direction:
            if direction != self._last_direction:
                self.sprite_loader.set_direction(direction)
            self._last_direction = direction
            self._idle_counter = 0
        else:
            if self._idle_counter < self.idle_face_delay_frames:
                self._idle_counter += 1
            if self._idle_counter >= self.idle_face_delay_frames:
                self.sprite_loader.set_direction(self._last_direction)

    def move(self, dx: float, dz: float, dungeon: Any, enemies: Sequence["Enemy"] | None = None) -> None:
        new_x = self.x + dx
        if not self.check_collision(new_x, self.z, dungeon) and not self._collides_with_enemies(new_x, self.z, enemies):
            self.x = new_x

        new_z = self.z + dz
        if not self.check_collision(self.x, new_z, dungeon) and not self._collides_with_enemies(self.x, new_z, enemies):
            self.z = new_z

    def check_collision(self, wx: float, wz: float, dungeon: Any) -> bool:
        return collides_with_world(wx, wz, dungeon, padding=self.COLLISION_PADDING)

    def _collides_with_enemies(
        self,
        wx: float,
        wz: float,
        enemies: Sequence["Enemy"] | None,
    ) -> bool:
        if not enemies:
            return False
        my_radius = self.COLLISION_PADDING * 0.95
        for enemy in enemies:
            if enemy is None or not enemy.is_alive():
                continue
            enemy_radius = getattr(enemy, "collision_padding", 0.28)
            distance = math.hypot(enemy.x - wx, enemy.z - wz)
            if distance < my_radius + enemy_radius:
                return True
        return False

    def tick_combat_timers(self, dt: float) -> None:
        if self.attack_timer > 0.0:
            self.attack_timer = max(0.0, self.attack_timer - dt)
        if self.attack_animation_timer > 0.0:
            self.attack_animation_timer = max(0.0, self.attack_animation_timer - dt)
        if self.hit_animation_timer > 0.0:
            self.hit_animation_timer = max(0.0, self.hit_animation_timer - dt)
        self.regen_special_resource(dt)

    def can_attack(self) -> bool:
        return (
            self.attack_timer <= 0.0
            and not self.is_hit_animating()
            and self.is_alive()
            and not self.is_moving
        )

    def start_attack_animation(self) -> None:
        self.attack_timer = self.attack_cooldown
        self.attack_animation_timer = self.attack_animation_time
        self.sprite_loader.set_state("attack", reset=True)

    def is_attack_animating(self) -> bool:
        return self.attack_animation_timer > 0.0

    def is_hit_animating(self) -> bool:
        return self.hit_animation_timer > 0.0

    def trigger_hit_reaction(self) -> None:
        if not self.is_alive():
            return
        self.hit_animation_timer = self.hit_animation_time
        self.attack_animation_timer = 0.0
        self.sprite_loader.set_state("hit", reset=True)

    def apply_damage(self, amount: float) -> None:
        if self.invincible:
            return
        amount = max(0.0, amount)
        if amount <= 0.0:
            return
        self.health = max(0.0, self.health - amount)
        if self.health > 0.0:
            self.trigger_hit_reaction()

    def heal(self, amount: float) -> None:
        amount = max(0.0, amount)
        if amount <= 0.0:
            return
        self.health = min(self.max_health, self.health + amount)

    def regen_special_resource(self, dt: float) -> None:
        if self.special_resource < self.special_resource_max:
            self.special_resource = min(
                self.special_resource_max,
                self.special_resource + self.special_regen_rate * dt,
            )

    def has_special_charge(self) -> bool:
        return self.special_resource >= self.special_cost

    def consume_special_charge(self) -> bool:
        if not self.has_special_charge():
            return False
        self.special_resource -= self.special_cost
        return True

    def is_alive(self) -> bool:
        return self.health > 0.0

    def render_iso_2d(
        self,
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        shader: ShaderProgram | None = None,
    ) -> None:
        texture_id = self.sprite_loader.get_current_texture_id()
        if texture_id is None:
            return

        vx, vy, vz = dungeon.voxel_scale
        center_tx = float(view.tile_x)
        center_tz = float(view.tile_y)

        tx = self.x / vx
        tz = self.z / vz

        center_sx = screen_w // 2
        center_sy = screen_h // 2

        tile_w = self.iso_tile_width
        half_w, half_h = iso_half_extents(tile_w, self.iso_aspect)
        tile_h = half_h * 2.0

        dx = tx - center_tx
        dz = tz - center_tz

        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h

        frame_w, frame_h = self.sprite_loader.get_frame_pixel_size()
        base_w = self.base_sprite_pixel_width if self.base_sprite_pixel_width > 0 else 1.0
        base_h = self.base_sprite_pixel_height if self.base_sprite_pixel_height > 0 else 1.0
        width_scale = frame_w / base_w
        height_scale = frame_h / base_h
        sprite_w = tile_w * self.sprite_width_tiles * width_scale
        sprite_h = tile_h * self.sprite_height_tiles * height_scale

        left = sx - sprite_w / 2.0
        right = sx + sprite_w / 2.0
        bottom = sy
        top = sy - sprite_h

        u0, v0, u1, v1 = self.sprite_loader.get_current_uv()

        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)

        glDisable(GL_LIGHTING)
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0, screen_w, screen_h, 0, -1, 1)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glBindTexture(GL_TEXTURE_2D, texture_id)
        occlusion_alpha = occlusion_alpha_for_tile(dungeon, (tx, tz))
        glColor4f(1.0, 1.0, 1.0, occlusion_alpha)

        if shader is not None:
            shader.use()
            shader.set_uniform_1i("u_texture", 0)
            shader.set_uniform_4f("u_tint", 1.0, 1.0, 1.0, 1.0)
        else:
            glUseProgram(0)

        glBegin(GL_QUADS)
        glTexCoord2f(u0, v0)
        glVertex2f(left, top)

        glTexCoord2f(u1, v0)
        glVertex2f(right, top)

        glTexCoord2f(u1, v1)
        glVertex2f(right, bottom)

        glTexCoord2f(u0, v1)
        glVertex2f(left, bottom)
        glEnd()

        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)

        if shader is not None:
            shader.stop()

        glPopAttrib()


def collides_with_world(wx: float, wz: float, dungeon: Any, padding: float = 0.30) -> bool:
    vx, _, vz = dungeon.voxel_scale
    nx, _, nz = dungeon.dungeon_size
    grid_y = 0
    offsets = [
        (-padding, -padding),
        (padding, -padding),
        (-padding, padding),
        (padding, padding),
    ]
    for ox, oz in offsets:
        check_x = wx + ox
        check_z = wz + oz
        grid_x = int(check_x / vx)
        grid_z = int(check_z / vz)
        if grid_x < 0 or grid_x >= nx or grid_z < 0 or grid_z >= nz:
            return True
        cell = dungeon.grid[grid_y][grid_z][grid_x]
        if cell is None or cell in ("WALL", "WALL_L", "WALL_R", "VOID", "STAIRS"):
            return True
    return False


OCCLUDER_CELLS = {"WALL", "WALL_L", "WALL_R"}
DOWN_STAIRS_KEYS = {
    "l1_stairs_down_piece_a",
    "l1_stairs_down_piece_b",
    "l1_stairs_down_piece_c",
    "l1_stairs_down_piece_d",
}


def _is_down_stair_tile(dungeon, tx: int, tz: int) -> bool:
    keys = getattr(dungeon, "tile_keys", None)
    if not keys:
        return False
    if not (0 <= tz < len(keys)):
        return False
    row = keys[tz]
    if not (0 <= tx < len(row)):
        return False
    return row[tx] in DOWN_STAIRS_KEYS


def _wall_fade_alpha(
    tx: float,
    tz: float,
    player_tile: tuple[float, float] | None,
    fade_distance: float = 3.5,
    lateral_threshold: float = 6.0,
) -> float:
    if player_tile is None:
        return 1.0
    px, pz = player_tile
    dz = tz - pz
    if dz <= 0:
        return 1.0
    if abs(tx - px) > lateral_threshold:
        return 1.0
    fade = min(1.0, dz / fade_distance)
    return max(0.2, 1.0 - fade)


def occlusion_alpha_for_tile(
    dungeon,
    tile: tuple[float, float],
    search_depth: int = 3,
) -> float:
    if dungeon is None or not hasattr(dungeon, "grid"):
        return 1.0
    grid = dungeon.grid[0]
    depth = len(grid)
    width = len(grid[0]) if depth else 0
    if depth == 0 or width == 0:
        return 1.0
    px, pz = tile
    pi_x = int(px)
    pi_z = int(pz)
    best = 1.0
    for offset in range(1, search_depth + 1):
        tz = pi_z + offset
        if tz < 0 or tz >= depth:
            continue
        for dx in (-1, 0, 1):
            tx = pi_x + dx
            if tx < 0 or tx >= width:
                continue
            cell = grid[tz][tx]
            tile_center_z = tz + 0.5
            if pz <= tile_center_z:
                continue
            scaled = 1.0
            if cell == "STAIRS":
                if not _is_down_stair_tile(dungeon, tx, tz):
                    continue
                scaled = 0.5
            elif cell not in OCCLUDER_CELLS:
                continue
            alpha = _wall_fade_alpha(tx, tz, tile) * scaled
            if alpha < best:
                best = alpha
    return best
