# enemies.py

from __future__ import annotations

import math
import os
import random
from dataclasses import dataclass, field
from typing import Sequence, Tuple

from OpenGL.GL import (
    GL_BLEND,
    GL_CURRENT_BIT,
    GL_DEPTH_BUFFER_BIT,
    GL_DEPTH_TEST,
    GL_ENABLE_BIT,
    GL_LIGHTING,
    GL_MODELVIEW,
    GL_ONE,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_PROJECTION,
    GL_QUADS,
    GL_SRC_ALPHA,
    GL_TEXTURE_2D,
    glBegin,
    glBlendFunc,
    glColor4f,
    glBindTexture,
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
    glTexCoord2f,
    glUseProgram,
    glVertex2f,
)
from PIL import Image

from game.generation.dungeon_layout import DungeonLayout, TileType
from game.rendering.perspective import DIABLO_ISO_ASPECT, iso_half_extents
from game.entities.player import SpriteLoader, collides_with_world, occlusion_alpha_for_tile
from game.rendering.shader_program import ShaderProgram
from game.paths import ASSETS_DIR
from game.assets_loaders.sprite_atlas import (
    DEFAULT_DIRECTION_ORDER,
    DirectionAnimation,
    SpriteAnimationSet,
    SpriteAtlas,
    SpriteFrame,
    load_sprite_atlas,
)


@dataclass(frozen=True)
class EnemyArchetype:
    key: str
    name: str
    description: str
    max_health: int
    move_speed: float
    attack_damage: tuple[int, int]
    attack_range: float
    attack_cooldown: float
    aggro_radius: float
    preferred_distance: float
    tint: tuple[float, float, float]
    tags: tuple[str, ...] = ()
    weapon: str = ""
    is_ranged: bool = False


@dataclass
class Enemy:
    archetype: EnemyArchetype
    x: float
    z: float
    health: float | None = None
    state: str = "idle"
    attack_timer: float = 0.0
    collision_padding: float = 0.28
    idle_anchor: tuple[float, float] | None = None
    idle_radius: float = 4.0
    idle_delay_range: Tuple[float, float] = (1.5, 3.25)
    idle_timer: float = 0.0
    wander_target: tuple[float, float] | None = None
    just_attacked: bool = field(default=False, init=False)
    sprite_loader: SpriteLoader | None = None
    sprite_width_tiles: float = 0.78
    sprite_height_tiles: float = 1.55
    _last_direction: str = "S"
    attack_animation_duration: float = 0.55
    attack_animation_timer: float = 0.0
    hit_animation_duration: float = 0.35
    hit_animation_timer: float = 0.0
    death_animation_duration: float = 1.4
    death_animation_timer: float = 0.0
    death_animation_started: bool = False

    def __post_init__(self) -> None:
        if self.health is None:
            self.health = float(self.archetype.max_health)
        if self.idle_anchor is None:
            self.idle_anchor = (self.x, self.z)
        if self.idle_timer <= 0.0:
            self.idle_timer = self._idle_pause()

    def is_alive(self) -> bool:
        return self.health is not None and self.health > 0.0

    def should_render(self) -> bool:
        return self.is_alive() or self.death_animation_timer > 0.0

    def tile_position(self, dungeon) -> tuple[float, float]:
        vx, _, vz = dungeon.voxel_scale
        return self.x / vx, self.z / vz

    def apply_damage(self, amount: float) -> float:
        if self.health is None or self.health <= 0.0:
            return 0.0
        self.health = max(0.0, self.health - max(0.0, amount))
        if self.health <= 0.0:
            self.state = "dead"
            self._begin_death_animation()
        else:
            self._trigger_hit_animation()
        return self.health

    def update(self, dt: float, player_pos: tuple[float, float], dungeon) -> None:
        self.attack_animation_timer = max(0.0, self.attack_animation_timer - dt)
        self.hit_animation_timer = max(0.0, self.hit_animation_timer - dt)
        if self.death_animation_timer > 0.0:
            self.death_animation_timer = max(0.0, self.death_animation_timer - dt)

        if not self.is_alive():
            self._animate(dt, False, None)
            return
        self.just_attacked = False
        self.attack_timer = max(0.0, self.attack_timer - dt)
        player_x, player_z = player_pos
        dx = player_x - self.x
        dz = player_z - self.z
        distance = math.hypot(dx, dz)
        if distance <= 1e-5:
            direction_x = direction_z = 0.0
        else:
            direction_x = dx / distance
            direction_z = dz / distance
        if distance <= self.archetype.aggro_radius:
            self._update_chase(dt, distance, direction_x, direction_z, dungeon)
        else:
            self._update_idle(dt, dungeon)

    def _move(self, dx: float, dz: float, dungeon) -> bool:
        moved = False
        new_x = self.x + dx
        if not collides_with_world(new_x, self.z, dungeon, padding=self.collision_padding):
            if new_x != self.x:
                moved = True
            self.x = new_x
        new_z = self.z + dz
        if not collides_with_world(self.x, new_z, dungeon, padding=self.collision_padding):
            if new_z != self.z:
                moved = True
            self.z = new_z
        return moved

    def _update_chase(
        self,
        dt: float,
        distance: float,
        direction_x: float,
        direction_z: float,
        dungeon,
    ) -> None:
        movement_dir = 0
        if distance > self.archetype.preferred_distance + 0.2:
            movement_dir = 1
        elif self.archetype.is_ranged and distance < self.archetype.preferred_distance - 0.25:
            movement_dir = -1

        self.wander_target = None
        is_moving = False
        facing_hint: tuple[float, float] | None = None
        if direction_x != 0.0 or direction_z != 0.0:
            facing_hint = (direction_x, direction_z)

        if movement_dir != 0 and (direction_x != 0.0 or direction_z != 0.0):
            move_vec = (direction_x * movement_dir, direction_z * movement_dir)
            step = self.archetype.move_speed * dt
            moved = self._move(move_vec[0] * step, move_vec[1] * step, dungeon)
            if moved:
                is_moving = True
                facing_hint = move_vec

        self.state = "moving" if is_moving else "idle"

        if distance <= self.archetype.attack_range and self.attack_timer <= 0.0:
            self.attack_timer = self.archetype.attack_cooldown
            self.state = "attacking"
            self.just_attacked = True
            is_moving = False
            self._start_attack_animation()

        self._animate(dt, is_moving, facing_hint)

    def _update_idle(self, dt: float, dungeon) -> None:
        if self.wander_target is None:
            self.idle_timer -= dt
            if self.idle_timer <= 0.0:
                if not self._pick_idle_target(dungeon):
                    self.idle_timer = self._idle_pause()
        if self.wander_target is None:
            self.state = "idle"
            return

        target_x, target_z = self.wander_target
        dx = target_x - self.x
        dz = target_z - self.z
        distance = math.hypot(dx, dz)
        if distance <= 0.1:
            self.wander_target = None
            self.idle_timer = self._idle_pause()
            self.state = "idle"
            return

        step = min(distance, self.archetype.move_speed * dt * 0.4)
        moved = False
        direction_hint: tuple[float, float] | None = None
        if distance > 1e-5:
            norm_x = dx / distance
            norm_z = dz / distance
            move_x = norm_x * step
            move_z = norm_z * step
            moved = self._move(move_x, move_z, dungeon)
            direction_hint = (norm_x, norm_z)
            if moved:
                self.state = "moving"
                self._animate(dt, True, direction_hint)
                return

        self.state = "idle"
        self._animate(dt, False, direction_hint)

    def _pick_idle_target(self, dungeon) -> bool:
        anchor_x, anchor_z = self.idle_anchor if self.idle_anchor else (self.x, self.z)
        attempts = 6
        for _ in range(attempts):
            angle = random.uniform(0.0, math.tau)
            radius = random.uniform(0.4, max(0.5, self.idle_radius))
            target_x = anchor_x + math.cos(angle) * radius
            target_z = anchor_z + math.sin(angle) * radius
            if not collides_with_world(
                target_x,
                target_z,
                dungeon,
                padding=self.collision_padding * 0.9,
            ):
                self.wander_target = (target_x, target_z)
                return True
        self.wander_target = None
        return False

    def _idle_pause(self) -> float:
        lo, hi = self.idle_delay_range
        hi = max(lo, hi)
        return random.uniform(lo, hi if hi > 0.0 else lo + 0.1)

    def _animate(self, dt: float, is_moving: bool, facing_hint: tuple[float, float] | None) -> None:
        if self.sprite_loader is None:
            return
        if facing_hint is not None:
            direction = _direction_from_vector(facing_hint[0], facing_hint[1])
            if direction:
                self.sprite_loader.set_direction(direction)
                self._last_direction = direction
        elif self._last_direction:
            self.sprite_loader.set_direction(self._last_direction)

        if not self.is_alive():
            if not self.death_animation_started:
                self._begin_death_animation()
            self.sprite_loader.update(dt, False)
            return

        if self.hit_animation_timer > 0.0:
            if self.sprite_loader.get_state() != "get_hit":
                self.sprite_loader.set_state("get_hit")
            self.sprite_loader.update(dt, False)
            return

        if self.attack_animation_timer > 0.0:
            if self.sprite_loader.get_state() != "attack":
                self.sprite_loader.set_state("attack")
            self.sprite_loader.update(dt, False)
            return

        desired_state = "walk" if is_moving else "idle"
        if self.sprite_loader.get_state() != desired_state:
            self.sprite_loader.set_state(desired_state)
        self.sprite_loader.update(dt, is_moving)

    def _start_attack_animation(self) -> None:
        self.attack_animation_timer = self.attack_animation_duration
        self.hit_animation_timer = 0.0
        if self.sprite_loader:
            self.sprite_loader.set_state("attack", reset=True)

    def _trigger_hit_animation(self) -> None:
        self.hit_animation_timer = self.hit_animation_duration
        self.attack_animation_timer = 0.0
        if self.sprite_loader:
            self.sprite_loader.set_state("get_hit", reset=True)

    def _begin_death_animation(self) -> None:
        self.attack_animation_timer = 0.0
        self.hit_animation_timer = 0.0
        self.death_animation_timer = max(self.death_animation_timer, self.death_animation_duration)
        if not self.death_animation_started and self.sprite_loader:
            self.sprite_loader.set_state("die", reset=True, hold_last_frame=True)
            self.death_animation_started = True


def _direction_from_vector(dx: float, dz: float) -> str | None:
    if dx == 0.0 and dz == 0.0:
        return None
    screen_dx = dz - dx
    screen_dz = dx + dz
    if screen_dx == 0.0 and screen_dz == 0.0:
        return None
    angle = math.degrees(math.atan2(-screen_dz, screen_dx))
    if angle < 0:
        angle += 360.0
    if 337.5 <= angle or angle < 22.5:
        return "E"
    if 22.5 <= angle < 67.5:
        return "NE"
    if 67.5 <= angle < 112.5:
        return "N"
    if 112.5 <= angle < 157.5:
        return "NW"
    if 157.5 <= angle < 202.5:
        return "W"
    if 202.5 <= angle < 247.5:
        return "SW"
    if 247.5 <= angle < 292.5:
        return "S"
    return "SE"


def render_enemies_iso(
    enemies: Sequence[Enemy],
    view,
    dungeon,
    screen_w: int,
    screen_h: int,
    iso_tile_width: float,
    iso_aspect: float = DIABLO_ISO_ASPECT,
    highlight_enemy: Enemy | None = None,
    highlight_shader: ShaderProgram | None = None,
) -> None:
    alive = [enemy for enemy in enemies if enemy.should_render()]
    if not alive:
        return

    vx, _, vz = dungeon.voxel_scale
    center_tx = float(view.tile_x)
    center_tz = float(view.tile_y)

    center_sx = screen_w // 2
    center_sy = screen_h // 2
    half_w, half_h = iso_half_extents(iso_tile_width, iso_aspect)
    tile_h = half_h * 2.0

    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)
    glDisable(GL_LIGHTING)
    glDisable(GL_DEPTH_TEST)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, screen_w, screen_h, 0, -1, 1)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    for enemy in alive:
        rect = _enemy_screen_rect(
            enemy,
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
        )
        if rect is None:
            continue
        left, top, right, bottom, tx, tz = rect
        alpha = occlusion_alpha_for_tile(dungeon, (tx, tz))
        texture_id = enemy.sprite_loader.get_current_texture_id() if enemy.sprite_loader else None
        is_highlight = highlight_enemy is not None and enemy is highlight_enemy

        if texture_id and is_highlight:
            sprite_w = right - left
            sprite_h = bottom - top
            pad = 4.0
            glow_left = left - pad
            glow_right = right + pad
            glow_top = top - pad
            glow_bottom = bottom + pad
            u0, v0, u1, v1 = enemy.sprite_loader.get_current_uv()
            glBlendFunc(GL_SRC_ALPHA, GL_ONE)
            if highlight_shader:
                highlight_shader.use()
                highlight_shader.set_uniform_1i("u_texture", 0)
                highlight_shader.set_uniform_1i("u_alpha_only", 1)
                highlight_shader.set_uniform_4f("u_tint", 1.0, 1.0, 1.0, 1.0)
            else:
                glUseProgram(0)
                glColor4f(1.0, 1.0, 1.0, 1.0)
            glEnable(GL_TEXTURE_2D)
            glBindTexture(GL_TEXTURE_2D, texture_id)
            glBegin(GL_QUADS)
            glTexCoord2f(u0, v0)
            glVertex2f(glow_left, glow_top)
            glTexCoord2f(u1, v0)
            glVertex2f(glow_right, glow_top)
            glTexCoord2f(u1, v1)
            glVertex2f(glow_right, glow_bottom)
            glTexCoord2f(u0, v1)
            glVertex2f(glow_left, glow_bottom)
            glEnd()
            if highlight_shader:
                highlight_shader.set_uniform_1i("u_alpha_only", 0)
                highlight_shader.stop()
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        if texture_id:
            glEnable(GL_TEXTURE_2D)
            glBindTexture(GL_TEXTURE_2D, texture_id)
            u0, v0, u1, v1 = enemy.sprite_loader.get_current_uv()
            glColor4f(1.0, 1.0, 1.0, alpha)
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
        else:
            glDisable(GL_TEXTURE_2D)
            r, g, b = enemy.archetype.tint
            glColor4f(r, g, b, alpha)
            glBegin(GL_QUADS)
            glVertex2f(left, top)
            glVertex2f(right, top)
            glVertex2f(right, bottom)
            glVertex2f(left, bottom)
            glEnd()

        health_ratio = max(0.0, min(1.0, enemy.health / enemy.archetype.max_health))
        bar_height = tile_h * 0.08
        bar_padding = tile_h * 0.05
        bar_left = left
        bar_right = right
        bar_top = top - bar_padding
        bar_bottom = bar_top + bar_height

        glDisable(GL_TEXTURE_2D)
        glColor4f(0.06, 0.06, 0.06, alpha)
        glBegin(GL_QUADS)
        glVertex2f(bar_left, bar_top)
        glVertex2f(bar_right, bar_top)
        glVertex2f(bar_right, bar_bottom)
        glVertex2f(bar_left, bar_bottom)
        glEnd()

        if health_ratio > 0.0:
            fill_right = bar_left + (bar_right - bar_left) * health_ratio
            glColor4f(0.1, 0.8, 0.2, alpha)
            glBegin(GL_QUADS)
            glVertex2f(bar_left, bar_top)
            glVertex2f(fill_right, bar_top)
            glVertex2f(fill_right, bar_bottom)
            glVertex2f(bar_left, bar_bottom)
            glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glPopAttrib()


def pick_enemy_at_screen_pos(
    enemies: Sequence[Enemy],
    view,
    dungeon,
    screen_w: int,
    screen_h: int,
    iso_tile_width: float,
    iso_aspect: float,
    mouse_pos: tuple[int, int],
) -> Enemy | None:
    mx, my = mouse_pos
    best_enemy: Enemy | None = None
    best_depth = float("-inf")
    for enemy in enemies:
        rect = _enemy_screen_rect(
            enemy,
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
        )
        if rect is None:
            continue
        left, top, right, bottom, _, _ = rect
        if mx < left or mx > right or my < top or my > bottom:
            continue
        if bottom > best_depth:
            best_enemy = enemy
            best_depth = bottom
    return best_enemy


def _enemy_screen_rect(
    enemy: Enemy,
    view,
    dungeon,
    screen_w: int,
    screen_h: int,
    iso_tile_width: float,
    iso_aspect: float,
) -> tuple[float, float, float, float, float, float] | None:
    if enemy.sprite_loader is None:
        return None
    vx, _, vz = dungeon.voxel_scale
    center_tx = float(view.tile_x)
    center_tz = float(view.tile_y)
    tx = enemy.x / vx
    tz = enemy.z / vz
    center_sx = screen_w // 2
    center_sy = screen_h // 2
    half_w, half_h = iso_half_extents(iso_tile_width, iso_aspect)
    tile_h = half_h * 2.0
    dx = tx - center_tx
    dz = tz - center_tz
    sx = center_sx + (dx - dz) * half_w
    sy = center_sy + (dx + dz) * half_h
    sprite_w = iso_tile_width * enemy.sprite_width_tiles
    sprite_h = tile_h * enemy.sprite_height_tiles
    left = sx - sprite_w * 0.5
    right = sx + sprite_w * 0.5
    bottom = sy
    top = sy - sprite_h
    return left, top, right, bottom, tx, tz


def enemy_list() -> dict[str, EnemyArchetype]:
    """Return the default enemy roster."""
    return {
        "skeleton_axe": EnemyArchetype(
            key="skeleton_axe",
            name="Bone Cleaver",
            description="A skeletal infantryman that closes distance quickly and swings a chipped axe.",
            max_health=24,
            move_speed=3.2,
            attack_damage=(4, 7),
            attack_range=1.35,
            attack_cooldown=1.4,
            aggro_radius=7.0,
            preferred_distance=0.9,
            tint=(0.85, 0.84, 0.74),
            tags=("undead", "melee"),
            weapon="double_hatchet",
            is_ranged=False,
        ),
        "goatman_bow": EnemyArchetype(
            key="goatman_bow",
            name="Hell Clan Ambusher",
            description="A goatman archer that fires barbed arrows while strafing to maintain distance.",
            max_health=32,
            move_speed=2.8,
            attack_damage=(5, 9),
            attack_range=6.0,
            attack_cooldown=2.1,
            aggro_radius=10.0,
            preferred_distance=4.5,
            tint=(0.58, 0.33, 0.18),
            tags=("demon", "ranged"),
            weapon="longbow",
            is_ranged=True,
        ),
        "occult_mage": EnemyArchetype(
            key="occult_mage",
            name="Vizier Magus",
            description="A cult mage that hovers within casting range and channels crackling blood magic.",
            max_health=20,
            move_speed=3.5,
            attack_damage=(4, 11),
            attack_range=7.5,
            attack_cooldown=1.1,
            aggro_radius=11.0,
            preferred_distance=5.5,
            tint=(0.55, 0.16, 0.72),
            tags=("caster", "elite"),
            weapon="hellfire_staff",
            is_ranged=True,
        ),
    }


ENEMY_ARCHETYPE_KEYS = ("skeleton_axe", "goatman_bow", "occult_mage")

ENEMY_SHEET_STATE_ORDER: tuple[str, ...] = (
    "attack",
    "die",
    "get_hit",
    "walk",
    "idle",
    "special",
)

# Default fallback per-state animations (uses player sheets) when a character-specific sheet
# is unavailable.
DEFAULT_ENEMY_ANIMATIONS: dict[str, tuple[str, int, int]] = {
    "idle": ("player_atlas_idle.png", 8, 1),
    "walk": ("player_atlas_walk.png", 8, 1),
}

# Character specific sprite sheet metadata. The `frames` dictionary declares how many frames
# each animation state exposes for the character (allowing mismatched counts).
ENEMY_SPRITE_SHEETS: dict[str, dict] = {
    "skeleton_axe": {
        "file": "enemy_atlas_skeleton.png",
        "cell_size": (128, 96),
        "directions": ("S", "NE", "E", "SE", "N", "SW", "W", "NW"),
        "frames": {
            "attack": 13,
            "die": 17,
            "get_hit": 6,
            "walk": 8,
            "idle": 12,
            "special": 16,
        },
        "header_padding": 0,
        "row_gap": 0,
        "frame_gap": 0,
        "state_header_padding": 0,
        "flipped_directions": (),
    },
    "goatman_bow": {
        "file": "enemy_atlas_goatman.png",
        "cell_size": (128, 128),
        "directions": ("S", "NE", "E", "SE", "N", "SW", "W", "NW"),
        "frames": {
            "attack": 16,
            "die": 20,
            "get_hit": 6,
            "walk": 8,
            "idle": 12,
        },
        "header_padding": 0,
        "row_gap": 0,
        "frame_gap": 0,
        "state_header_padding": 0,
        "flipped_directions": (),
    },
    "occult_mage": {
        "file": "enemy_atlas_mage.png",
        "cell_size": (128, 128),
        "directions": ("S", "NE", "E", "SE", "N", "SW", "W", "NW"),
        "frames": {
            "attack": 20,
            "die": 28,
            "get_hit": 8,
            "walk": 20,
            "idle": 12,
        },
        "header_padding": 0,
        "row_gap": 1,
        "frame_gap": 0,
        "state_header_padding": 0,
        "flipped_directions": (),
        "state_directions": {"die": ("S",)},
    },
}


def spawn_enemies_in_rooms(
    roster: dict[str, EnemyArchetype],
    dungeon,
    layout: DungeonLayout,
    spawn_tile: tuple[int, int],
    rng_seed: int | None = None,
    sprite_sets: dict[str, SpriteAnimationSet] | None = None,
    ensure_start_pack: bool = True,
    desired_population: float | None = None,
) -> list[Enemy]:
    metadata = getattr(layout, "metadata", {}) or {}
    rooms = list(metadata.get("rooms") or [])
    spawnable = [room for room in rooms if _room_spawnable(room)]
    priority = [room for room in spawnable if room.get("source") != "start"]
    room_pool = priority or spawnable
    rng = random.Random(rng_seed if rng_seed is not None else metadata.get("seed"))

    enemies: list[Enemy] = []
    total_spawned = 0
    target_population = desired_population or 0
    if room_pool:
        group_count = max(3, min(len(room_pool), int(len(room_pool) * 0.7)))
        chosen_rooms = rng.sample(room_pool, k=group_count)
        for room in chosen_rooms:
            spawn_tiles = _room_walkable_tiles(layout, room)
            if not spawn_tiles:
                continue
            rng.shuffle(spawn_tiles)
            base = max(2, int(len(spawn_tiles) * 0.2))
            spawn_count = min(len(spawn_tiles), base + rng.randint(1, 3))
            if target_population > 0 and total_spawned + spawn_count > target_population:
                spawn_count = max(0, int(target_population - total_spawned))
            idle_radius = _room_idle_radius(room, dungeon)
            for tile in spawn_tiles[:spawn_count]:
                archetype = _choose_archetype(roster, rng)
                enemies.append(_spawn_enemy_at_tile(archetype, tile, dungeon, idle_radius, sprite_sets))
            total_spawned += spawn_count
            if target_population > 0 and total_spawned >= target_population:
                break

    if ensure_start_pack and spawn_tile:
        enemies.extend(
            _spawn_pack_near_tile(
                roster,
                dungeon,
                layout,
                spawn_tile,
                rng,
                sprite_sets,
            )
        )

    if enemies:
        return enemies
    return _spawn_pack_near_tile(roster, dungeon, layout, spawn_tile, rng, sprite_sets)


def _choose_archetype(roster: dict[str, EnemyArchetype], rng: random.Random) -> EnemyArchetype:
    if not roster:
        raise ValueError("Enemy roster is empty; unable to spawn enemies.")
    weight_profile = {
        "skeleton_axe": 0.5,
        "goatman_bow": 0.35,
        "occult_mage": 0.2,
    }
    archetypes = []
    weights = []
    for key, archetype in roster.items():
        archetypes.append(archetype)
        weights.append(max(0.05, weight_profile.get(key, 0.25)))
    return rng.choices(archetypes, weights=weights, k=1)[0]


def _room_spawnable(room: dict) -> bool:
    size = room.get("size")
    if not size or len(size) != 2:
        return False
    width, height = size
    return width >= 3 and height >= 3


def _room_walkable_tiles(layout: DungeonLayout, room: dict) -> list[tuple[int, int]]:
    origin = room.get("origin")
    size = room.get("size")
    if not origin or not size:
        return []
    ox, oz = origin
    width, height = size
    min_x = ox + 1
    max_x = ox + width - 1
    min_z = oz + 1
    max_z = oz + height - 1
    tiles: list[tuple[int, int]] = []
    for tx in range(min_x, max_x):
        for tz in range(min_z, max_z):
            if _is_walkable_tile(layout, tx, tz):
                tiles.append((tx, tz))
    return tiles


def _room_idle_radius(room: dict, dungeon) -> float:
    size = room.get("size")
    width, height = size if size else (0, 0)
    interior_w = max(1, width - 2)
    interior_h = max(1, height - 2)
    tile_radius = max(1.25, min(interior_w, interior_h) * 0.45)
    vx, _, vz = dungeon.voxel_scale
    return tile_radius * max(vx, vz)


def _spawn_enemy_at_tile(
    archetype: EnemyArchetype,
    tile: tuple[int, int],
    dungeon,
    idle_radius: float,
    sprite_sets: dict[str, SpriteAnimationSet] | None,
) -> Enemy:
    vx, _, vz = dungeon.voxel_scale
    tx, tz = tile
    world_x = tx * vx + vx * 0.5
    world_z = tz * vz + vz * 0.5
    sprite_loader = None
    if sprite_sets:
        sprite_set = sprite_sets.get(archetype.key) or sprite_sets.get("default")
        if sprite_set is not None:
            sprite_loader = SpriteLoader(sprite_set, frames_per_second=18.0, max_tick=1.0 / 90.0)
    enemy = Enemy(
        archetype=archetype,
        x=world_x,
        z=world_z,
        idle_anchor=(world_x, world_z),
        idle_radius=idle_radius,
        sprite_loader=sprite_loader,
    )
    _sync_enemy_animation_durations(enemy)
    return enemy


def _spawn_pack_near_tile(
    roster: dict[str, EnemyArchetype],
    dungeon,
    layout: DungeonLayout,
    spawn_tile: tuple[int, int],
    rng: random.Random,
    sprite_sets: dict[str, SpriteAnimationSet] | None,
) -> list[Enemy]:
    placements = [
        ("skeleton_axe", (spawn_tile[0] + 5, spawn_tile[1] + 2)),
        ("goatman_bow", (spawn_tile[0] - 4, spawn_tile[1] + 4)),
        ("occult_mage", (spawn_tile[0] + 1, spawn_tile[1] + 7)),
    ]
    enemies: list[Enemy] = []
    for key, (tx, tz) in placements:
        archetype = roster.get(key)
        if archetype is None:
            continue
        snap_x, snap_z = _find_walkable_tile(layout, tx, tz)
        enemy = _spawn_enemy_at_tile(
            archetype,
            (snap_x, snap_z),
            dungeon,
            idle_radius=2.5,
            sprite_sets=sprite_sets,
        )
        jitter_x = rng.uniform(-0.2, 0.2) * dungeon.voxel_scale[0]
        jitter_z = rng.uniform(-0.2, 0.2) * dungeon.voxel_scale[2]
        enemy.x += jitter_x
        enemy.z += jitter_z
        enemy.idle_anchor = (enemy.x, enemy.z)
        enemies.append(enemy)
    return enemies


def _sync_enemy_animation_durations(enemy: Enemy) -> None:
    loader = enemy.sprite_loader
    if loader is None:
        return

    def _state_duration(state: str, fallback: float) -> float:
        try:
            atlas = loader.animations.atlas(state)
        except KeyError:
            return fallback
        direction = loader.current_direction if loader.current_direction in atlas.directions else atlas.default_direction
        frames = atlas.frame_count(direction)
        if frames <= 0:
            return fallback
        return frames * loader.frame_duration

    enemy.attack_animation_duration = _state_duration("attack", enemy.attack_animation_duration)
    enemy.hit_animation_duration = _state_duration("get_hit", enemy.hit_animation_duration)
    enemy.death_animation_duration = _state_duration("die", enemy.death_animation_duration)


def _find_walkable_tile(layout: DungeonLayout, tx: int, tz: int, max_radius: int = 6) -> tuple[int, int]:
    if _is_walkable_tile(layout, tx, tz):
        return tx, tz
    for radius in range(1, max_radius + 1):
        for offset_x in range(-radius, radius + 1):
            for offset_z in range(-radius, radius + 1):
                nx = tx + offset_x
                nz = tz + offset_z
                if _is_walkable_tile(layout, nx, nz):
                    return nx, nz
    clamped_x = min(max(0, tx), layout.width - 1)
    clamped_z = min(max(0, tz), layout.height - 1)
    return clamped_x, clamped_z


def _is_walkable_tile(layout: DungeonLayout, tx: int, tz: int) -> bool:
    if not (0 <= tx < layout.width and 0 <= tz < layout.height):
        return False
    if not layout.classes or tx >= len(layout.classes):
        return False
    column = layout.classes[tx]
    if tz >= len(column):
        return False
    tile_type = column[tz]
    return tile_type in {
        TileType.FLOOR,
        TileType.PILLAR,
        TileType.DOOR,
        TileType.STAIRS_UP,
        TileType.STAIRS_DOWN,
    }


def load_enemy_sprite_sets(
    load_texture_func,
    assets_dir: str | None = None,
) -> dict[str, SpriteAnimationSet]:
    """
    Load reusable sprite animation sets for every enemy archetype.
    """

    if assets_dir is None:
        base_dir = str(ASSETS_DIR)
    else:
        base_dir = assets_dir

    sprite_sets: dict[str, SpriteAnimationSet] = {}
    fallback_cache: dict[str, SpriteAnimationSet] = {}

    def _fallback_set() -> SpriteAnimationSet:
        cached = fallback_cache.get("default")
        if cached is not None:
            return cached
        states: dict[str, SpriteAtlas] = {}
        for state, (filename, frames, padding) in DEFAULT_ENEMY_ANIMATIONS.items():
            image_path = os.path.join(base_dir, filename)
            if not os.path.exists(image_path):
                raise FileNotFoundError(f"Missing fallback enemy sprite atlas: {image_path}")
            states[state] = load_sprite_atlas(
                load_texture_func,
                image_path,
                frames_per_direction=frames,
                row_padding=padding,
                direction_order=DEFAULT_DIRECTION_ORDER,
            )
        fallback = SpriteAnimationSet(states=states, default_state="idle")
        fallback_cache["default"] = fallback
        return fallback

    sprite_sets["default"] = _fallback_set()

    for key in ENEMY_ARCHETYPE_KEYS:
        sheet_def = ENEMY_SPRITE_SHEETS.get(key)
        if sheet_def:
            try:
                sheet_path = os.path.join(base_dir, sheet_def["file"])
                sprite_sets[key] = _load_enemy_sheet_sprite_set(
                    load_texture_func,
                    sheet_path,
                    sheet_def["frames"],
                    direction_order=sheet_def.get("directions", DEFAULT_DIRECTION_ORDER),
                    header_padding=sheet_def.get("header_padding", 4),
                    row_gap=sheet_def.get("row_gap", 1),
                    frame_gap=sheet_def.get("frame_gap", 1),
                    state_order=sheet_def.get("state_order", ENEMY_SHEET_STATE_ORDER),
                    columns_count=sheet_def.get("columns"),
                    state_header_padding=sheet_def.get("state_header_padding", sheet_def.get("header_padding", 0)),
                    flipped_directions=set(sheet_def.get("flipped_directions", ())),
                    cell_size=sheet_def.get("cell_size"),
                    state_directions=sheet_def.get("state_directions"),
                )
                continue
            except Exception as exc:
                print(f"[enemy_sprites] Failed to load sheet for '{key}': {exc}")
        sprite_sets[key] = sprite_sets["default"]
    return sprite_sets


def _load_enemy_sheet_sprite_set(
    load_texture_func,
    sheet_path: str,
    frames_per_state: dict[str, int],
    *,
    direction_order: Sequence[str],
    header_padding: int,
    row_gap: int,
    frame_gap: int,
    state_order: Sequence[str],
    columns_count: int | None,
    state_header_padding: int,
    flipped_directions: set[str],
    cell_size: tuple[int, int] | None,
    state_directions: dict[str, tuple[str, ...]] | None,
) -> SpriteAnimationSet:
    if not os.path.exists(sheet_path):
        raise FileNotFoundError(f"Missing enemy sprite sheet: {sheet_path}")

    texture_id = load_texture_func(sheet_path)
    if texture_id is None:
        raise RuntimeError(f"Failed to upload texture for enemy sprites: {sheet_path}")

    with Image.open(sheet_path) as img:
        width, height = img.size

    atlas_states = _slice_enemy_sheet(
        texture_id=texture_id,
        image_size=(width, height),
        frames_per_state=frames_per_state,
        direction_order=direction_order,
        header_padding=header_padding,
        row_gap=row_gap,
        frame_gap=frame_gap,
        state_order=state_order,
        columns_count=columns_count,
        state_header_padding=state_header_padding,
        cell_size=cell_size,
        flipped_directions=flipped_directions,
        state_directions=state_directions or {},
    )
    if not atlas_states:
        raise RuntimeError(f"No valid states found in enemy sprite sheet: {sheet_path}")

    default_state = "idle" if "idle" in atlas_states else next(iter(atlas_states))
    return SpriteAnimationSet(states=atlas_states, default_state=default_state)


def _slice_enemy_sheet(
    *,
    texture_id: int,
    image_size: tuple[int, int],
    frames_per_state: dict[str, int],
    direction_order: Sequence[str],
    header_padding: int,
    row_gap: int,
    frame_gap: int,
    state_order: Sequence[str],
    columns_count: int | None,
    state_header_padding: int,
    cell_size: tuple[int, int] | None,
    flipped_directions: set[str],
    state_directions: dict[str, tuple[str, ...]],
) -> dict[str, SpriteAtlas]:
    width, height = image_size
    direction_count = len(direction_order)
    state_count = len(state_order)
    if direction_count <= 0 or state_count <= 0:
        return {}

    if cell_size is not None:
        frame_width, frame_height = cell_size
        states: dict[str, SpriteAtlas] = {}
        current_y = header_padding
        for state in state_order:
            frames = frames_per_state.get(state)
            if not frames or frames <= 0:
                continue
            dirs_for_state = state_directions.get(state, direction_order)
            atlas = _build_enemy_state_atlas(
                texture_id=texture_id,
                image_size=image_size,
                direction_order=dirs_for_state,
                frames_per_direction=frames,
                start_y=current_y,
                row_height=frame_height,
                frame_width=frame_width,
                row_gap=row_gap,
                frame_gap=frame_gap,
                flipped_directions=flipped_directions,
            )
            states[state] = atlas
            dir_count = len(dirs_for_state)
            total_rows_height = dir_count * frame_height + max(dir_count - 1, 0) * row_gap
            current_y += total_rows_height + state_header_padding
        return states

    per_state_header = max(state_header_padding, 0)
    per_state_row_gap_total = max(direction_count - 1, 0) * max(row_gap, 0)
    usable_height = height - header_padding - state_count * per_state_header - state_count * per_state_row_gap_total
    if usable_height <= 0:
        raise ValueError("Enemy sprite sheet height is too small for declared layout.")
    row_height = usable_height // (state_count * direction_count)
    if row_height <= 0:
        raise ValueError("Enemy sprite sheet row height computed as zero or negative.")

    valid_frame_counts = [count for count in frames_per_state.values() if count and count > 0]
    if not valid_frame_counts:
        return {}
    max_frames = max(valid_frame_counts)
    columns = columns_count or max_frames
    columns = max(columns, max_frames)
    usable_width = width - frame_gap * (columns - 1)
    frame_width = usable_width // columns
    if frame_width <= 0:
        raise ValueError("Enemy sprite sheet frame width computed as zero or negative.")

    states: dict[str, SpriteAtlas] = {}
    current_y = header_padding
    for state in state_order:
        frames = frames_per_state.get(state)
        if not frames or frames <= 0:
            continue
        if frames > columns:
            raise ValueError(f"State '{state}' declares {frames} frames but only {columns} columns are available.")
        current_y += per_state_header
        atlas = _build_enemy_state_atlas(
            texture_id=texture_id,
            image_size=image_size,
            direction_order=direction_order,
            frames_per_direction=frames,
            start_y=current_y,
            row_height=row_height,
            frame_width=frame_width,
            row_gap=row_gap,
            frame_gap=frame_gap,
            flipped_directions=flipped_directions,
        )
        states[state] = atlas
        current_y += direction_count * row_height + per_state_row_gap_total
    return states


def _build_enemy_state_atlas(
    *,
    texture_id: int,
    image_size: tuple[int, int],
    direction_order: Sequence[str],
    frames_per_direction: int,
    start_y: int,
    row_height: int,
    frame_width: int,
    row_gap: int,
    frame_gap: int,
    flipped_directions: set[str],
) -> SpriteAtlas:
    if frames_per_direction <= 0:
        raise ValueError("frames_per_direction must be positive.")
    directions: dict[str, DirectionAnimation] = {}
    for direction_idx, direction in enumerate(direction_order):
        y0 = start_y + direction_idx * (row_height + row_gap)
        y1 = y0 + row_height
        frames: list[SpriteFrame] = []
        for frame_idx in range(frames_per_direction):
            x0 = frame_idx * (frame_width + frame_gap)
            x1 = x0 + frame_width
            if direction in flipped_directions:
                u0, u1 = x1 / image_size[0], x0 / image_size[0]
            else:
                u0, u1 = x0 / image_size[0], x1 / image_size[0]
            frames.append(
                SpriteFrame(
                    direction=direction,
                    index=frame_idx,
                    u0=u0,
                    v0=y0 / image_size[1],
                    u1=u1,
                    v1=y1 / image_size[1],
                    pixel_bounds=(x0, y0, x1, y1),
                )
            )
        directions[direction] = DirectionAnimation(direction=direction, frames=frames)

    return SpriteAtlas(
        texture_id=texture_id,
        image_size=image_size,
        frames_per_direction=frames_per_direction,
        direction_order=list(direction_order),
        directions=directions,
        default_direction=direction_order[0],
        frame_width=frame_width,
        frame_height=row_height,
        row_padding=row_gap,
    )
