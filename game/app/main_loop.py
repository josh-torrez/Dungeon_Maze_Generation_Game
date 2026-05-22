# game.app.main_loop

from __future__ import annotations

import math
import os
import random
import time
from dataclasses import dataclass

import pygame
from OpenGL.GL import *
from PIL import Image
from pygame.locals import *

from game.generation.classic_adapter import build_voxel_dungeon_from_classic
from game.generation.classic_dungeon import generate_classic_level
from game.rendering.cursor import CursorManager
from game.rendering.draw_dungeon import draw_dungeon_iso_2d
from game.generation.dungeon_layout import DungeonGenerationConfig, DungeonLayout
from game.entities.enemies import (
    Enemy,
    enemy_list,
    load_enemy_sprite_sets,
    pick_enemy_at_screen_pos,
    render_enemies_iso,
    spawn_enemies_in_rooms,
)
from game.systems.fog_of_war import FogOfWar
from game.generation.hybrid_generator import HybridDungeonGenerator
from game.systems.lighting import LightSource
from game.rendering.map_overlay import draw_map_overlay
from game.rendering.perspective import IsometricCamera, ViewState
from game.entities.player import Player, SpriteLoader, DOWN_STAIRS_KEYS
from game.entities.player_animations import load_player_animation_set
from game.entities.projectiles import (
    ArrowProjectile,
    load_arrow_sprite_set,
    render_projectiles,
    spawn_arrow_projectile,
    update_projectiles,
)
from game.rendering.shader_program import ShaderProgram, load_shader_program
from game.assets_loaders.tile_atlas import load_dungeon_atlas
from game.paths import ASSETS_DIR


@dataclass
class RuntimeDungeon:
    grid: list
    tile_keys: list | None
    edge_map: list
    wall_slots: set[tuple[int, int]]
    voxel_scale: tuple[float, float, float]
    dungeon_size: tuple[int, int, int]
    layout: DungeonLayout


def load_texture(image_path: str) -> int | None:
    try:
        img = Image.open(image_path).convert("RGBA")
        img_data = img.tobytes()
        width, height = img.size

        tex_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex_id)

        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

        glTexImage2D(
            GL_TEXTURE_2D,
            0,
            GL_RGBA,
            width,
            height,
            0,
            GL_RGBA,
            GL_UNSIGNED_BYTE,
            img_data,
        )

        print(f"Loaded texture from {image_path}: {width}x{height}, ID={tex_id}")
        return tex_id
    except Exception as e:
        print(f"Error loading texture {image_path}: {e}")
        return None


def init_opengl():
    glEnable(GL_DEPTH_TEST)
    glDepthFunc(GL_LEQUAL)
    glClearColor(0.05, 0.05, 0.08, 1.0)


def main():
    pygame.init()
    screen_size = (1280, 720)
    pygame.display.set_mode(screen_size, DOUBLEBUF | OPENGL)
    pygame.font.init()
    timer_font = pygame.font.SysFont("Arial", 18)
    pygame.mouse.set_visible(True)
    pygame.event.set_grab(False)
    init_opengl()
    shader_program = _load_iso_sprite_shader()
    SCREEN_WIDTH, SCREEN_HEIGHT = screen_size

    gen_mode = os.environ.get("DUNGEON_GEN_MODE", "hybrid").lower()
    config = DungeonGenerationConfig(width=80, height=80, enable_boss_room=True)
    voxel_scale = (2.0, 2.0, 2.0)

    assets_dir = str(ASSETS_DIR)
    atlas_path = os.path.join(assets_dir, "tile_atlas.png")
    atlas = load_dungeon_atlas(load_texture, atlas_path)

    sprite_set = load_player_animation_set(
        load_texture,
        assets_dir=assets_dir,
    )
    arrow_sprite_set = load_arrow_sprite_set(
        load_texture,
        assets_dir=assets_dir,
    )
    animation_tick_cap = 1.0 / 90.0
    sprite_loader = SpriteLoader(sprite_set, frames_per_second=30.0, max_tick=animation_tick_cap)
    enemy_sprite_sets = load_enemy_sprite_sets(
        load_texture,
        assets_dir=assets_dir,
    )

    enemy_roster = enemy_list()
    if "occult_mage" in enemy_roster:
        enemy_roster.pop("occult_mage")

    player = Player(
        0.0,
        0.0,
        0.0,
        sprite_loader,
        iso_tile_width=atlas.tile_w,
    )

    (
        dungeon,
        layout,
        enemies,
        cursor,
        fog_of_war,
        combat_rng,
        exit_zone,
        target_population,
    ) = _start_floor(
        level=1,
        gen_mode=gen_mode,
        config=config,
        voxel_scale=voxel_scale,
        player=player,
        enemy_roster=enemy_roster,
        enemy_sprite_sets=enemy_sprite_sets,
    )
    pending_attack_click: tuple[int, int] | None = None
    pending_special_attack: bool = False
    projectiles: list[ArrowProjectile] = []
    run_start_time = time.time()
    current_level = 1
    player_dead = False
    player_death_timer = 0.0

    vx, vy, vz = dungeon.voxel_scale
    view = ViewState(
        tile_x=player.x / vx,
        tile_y=player.z / vz,
    )

    camera = IsometricCamera(
        tile_size=vx,
        camera_height=16.0,
        yaw_deg=-45.0,
        pitch_deg=35.2643897,
        zoom_tiles=1.0,
    )
    camera.set_projection(SCREEN_WIDTH, SCREEN_HEIGHT)

    clock = pygame.time.Clock()
    running = True
    move_speed = 8.0
    map_overlay_enabled = False
    fog_debug_disabled = False
    stairs_hold_timer = 0.0
    stairs_hold_required = 1.0

    while running:
        dt = clock.tick(60) / 1000.0
        stairs_prompt_active = False
        stairs_transition_ready = False

        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            elif event.type == KEYDOWN:
                if event.key == K_ESCAPE:
                    running = False
                elif event.key == K_TAB and not getattr(event, "repeat", False):
                    map_overlay_enabled = not map_overlay_enabled
                elif event.key == K_BACKQUOTE and not getattr(event, "repeat", False):
                    fog_debug_disabled = not fog_debug_disabled
                    fog_of_war.set_full_reveal(fog_debug_disabled)
                    player.invincible = fog_debug_disabled
                    state_label = "disabled" if fog_debug_disabled else "enabled"
                    inv_label = "enabled" if player.invincible else "disabled"
                    print(f"[debug] Fog of war {state_label}; player invincibility {inv_label}")
            elif event.type == MOUSEBUTTONDOWN:
                if event.button == 1:
                    pending_attack_click = event.pos
                elif event.button == 3:
                    pending_special_attack = True

        keys = pygame.key.get_pressed()
        input_x = 0.0
        input_y = 0.0

        if keys[K_d]:
            input_x += 1.0
        if keys[K_a]:
            input_x -= 1.0
        if keys[K_s]:
            input_y += 1.0
        if keys[K_w]:
            input_y -= 1.0

        direction_input: str | None = None
        if input_x != 0.0 or input_y != 0.0:
            if input_x > 0.0:
                if input_y < 0.0:
                    direction_input = "NE"
                elif input_y > 0.0:
                    direction_input = "SE"
                else:
                    direction_input = "E"
            elif input_x < 0.0:
                if input_y < 0.0:
                    direction_input = "NW"
                elif input_y > 0.0:
                    direction_input = "SW"
                else:
                    direction_input = "W"
            else:
                direction_input = "N" if input_y < 0.0 else "S"

        if player.is_attack_animating():
            direction_input = None

        if not player_dead:
            player.set_input_direction(direction_input)
            player.tick_combat_timers(dt)
        else:
            direction_input = None

        is_moving = direction_input is not None and not player_dead
        if is_moving:
            world_dx = input_x + input_y
            world_dz = -input_x + input_y
            length = math.sqrt(world_dx * world_dx + world_dz * world_dz)
            if length > 0:
                world_dx /= length
                world_dz /= length
            dx = world_dx * move_speed * dt
            dz = world_dz * move_speed * dt
            player.move(dx, dz, dungeon, enemies)

        player.is_moving = is_moving if not player_dead else False
        if player_dead:
            if sprite_loader.get_state() != "death":
                sprite_loader.set_state("death", hold_last_frame=True)
        elif player.is_hit_animating():
            if sprite_loader.get_state() != "hit":
                sprite_loader.set_state("hit")
        elif player.is_attack_animating():
            if sprite_loader.get_state() != "attack":
                sprite_loader.set_state("attack")
        else:
            desired_state = "walk" if is_moving else "idle"
            if sprite_loader.get_state() != desired_state:
                sprite_loader.set_state(desired_state)

        if player_dead:
            sprite_loader.update(dt, False)
        else:
            allow_move_anim = is_moving and not player.is_attack_animating() and not player.is_hit_animating()
            sprite_loader.update(dt, allow_move_anim)

        for enemy in enemies:
            enemy.update(dt, (player.x, player.z), dungeon)
            if enemy.just_attacked and player.is_alive():
                damage = combat_rng.randint(*enemy.archetype.attack_damage)
                player.apply_damage(damage)
                print(
                    f"[combat] {enemy.archetype.name} strikes for {damage} damage. "
                    f"Player HP={player.health:.1f}/{player.max_health:.1f}"
                )
                if not player.is_alive() and not player_dead:
                    player_dead = True
                    player_death_timer = 2.5
                    _begin_player_death(player)
                    print("[combat] You have fallen in the dungeon...")
                    break

        if not player_dead and not player.is_alive():
            player_dead = True
            player_death_timer = 2.5
            _begin_player_death(player)
            print("[combat] You have fallen in the dungeon...")

        update_projectiles(projectiles, dt)
        projectiles = [proj for proj in projectiles if proj.active]

        player_tile_x = player.x / vx
        player_tile_z = player.z / vz
        fog_of_war.reveal(player_tile_x, player_tile_z, radius=7.5)
        view.tile_x = player_tile_x
        view.tile_y = player_tile_z
        camera.apply(view, target_y=0.0)

        mouse_pos = pygame.mouse.get_pos()
        cursor.update(
            enemies,
            view,
            dungeon,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            atlas.tile_w,
            player.iso_aspect,
            mouse_pos,
        )

        exit_tile = cursor.exit_tile
        if not player_dead and _player_on_exit_tile(player, dungeon, exit_tile, exit_zone):
            stairs_prompt_active = True
            if keys[K_e]:
                stairs_hold_timer = min(stairs_hold_required, stairs_hold_timer + dt)
                if stairs_hold_timer >= stairs_hold_required:
                    stairs_transition_ready = True
            else:
                stairs_hold_timer = 0.0
        else:
            stairs_hold_timer = 0.0

        if stairs_transition_ready:
            current_level += 1
            (
                dungeon,
                layout,
                enemies,
                cursor,
                fog_of_war,
                combat_rng,
                exit_zone,
                target_population,
            ) = _start_floor(
                level=current_level,
                gen_mode=gen_mode,
                config=config,
                voxel_scale=voxel_scale,
                player=player,
                enemy_roster=enemy_roster,
                enemy_sprite_sets=enemy_sprite_sets,
            )
            vx, vy, vz = dungeon.voxel_scale
            projectiles = []
            pending_attack_click = None
            pending_special_attack = False
            stairs_hold_timer = 0.0
            player_dead = False
            view.tile_x = player.x / vx
            view.tile_y = player.z / vz
            if fog_debug_disabled:
                fog_of_war.set_full_reveal(True)
            player.invincible = fog_debug_disabled
            continue

        if pending_attack_click is not None and player.is_alive():
            clicked_enemy = pick_enemy_at_screen_pos(
                enemies,
                view,
                dungeon,
                SCREEN_WIDTH,
                SCREEN_HEIGHT,
                atlas.tile_w,
                player.iso_aspect,
                pending_attack_click,
            )
            pending_attack_click = None
            if clicked_enemy is not None:
                _player_execute_target_attack(
                    player,
                    clicked_enemy,
                    combat_rng,
                    projectiles,
                    arrow_sprite_set,
                )
        else:
            pending_attack_click = None

        if pending_special_attack and player.is_alive():
            _player_execute_area_attack(player, enemies, combat_rng)
        pending_special_attack = False

        iso_lights = [
            LightSource(
                x=player_tile_x,
                z=player_tile_z,
                radius=8.0,
                intensity=1.0,
                falloff=1.5,
            )
        ]

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE, (0.9, 0.9, 0.9, 1.0))

        draw_dungeon_iso_2d(
            dungeon,
            atlas,
            view,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            shader=shader_program,
            draw_occluders_only=False,
            lights=iso_lights,
            ambient_light=0.2,
            player_tile=(player_tile_x, player_tile_z),
        )
        render_enemies_iso(
            enemies,
            view,
            dungeon,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            iso_tile_width=atlas.tile_w,
            highlight_enemy=cursor.hovered_enemy,
            highlight_shader=shader_program,
        )
        render_projectiles(
            projectiles,
            view,
            dungeon,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            atlas.tile_w,
            player.iso_aspect,
            shader_program,
        )
        player.render_iso_2d(view, dungeon, SCREEN_WIDTH, SCREEN_HEIGHT, shader=shader_program)
        cursor.render_exit_highlight(
            view,
            dungeon,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            atlas.tile_w,
            player.iso_aspect,
            shader_program,
        )
        draw_dungeon_iso_2d(
            dungeon,
            atlas,
            view,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            shader=shader_program,
            draw_occluders_only=True,
            lights=iso_lights,
            ambient_light=0.2,
            player_tile=(player_tile_x, player_tile_z),
        )
        render_player_hud(
            player,
            cursor.hovered_enemy,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
        )
        render_hud_damage_vignette(
            player.health,
            player.max_health,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
        )
        render_run_timer(
            run_start_time,
            current_level,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            timer_font,
        )
        render_stairs_prompt(
            stairs_prompt_active,
            stairs_hold_timer,
            stairs_hold_required,
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            timer_font,
        )
        if map_overlay_enabled:
            draw_map_overlay(
                dungeon,
                (player_tile_x, player_tile_z),
                SCREEN_WIDTH,
                SCREEN_HEIGHT,
                fog=fog_of_war,
            )

        if player_dead and player_death_timer > 0.0:
            player_death_timer = max(0.0, player_death_timer - dt)
            if player_death_timer <= 0.0:
                running = False

        pygame.display.flip()

    pygame.quit()


def _player_execute_target_attack(
    player: Player,
    enemy: Enemy,
    rng: random.Random,
    projectiles: list[ArrowProjectile],
    arrow_sprite_set,
) -> bool:
    if enemy is None or not enemy.is_alive():
        return False
    if not player.is_alive() or not player.can_attack():
        return False
    distance = math.hypot(enemy.x - player.x, enemy.z - player.z)
    if distance > player.attack_radius:
        return False

    player.is_moving = False
    facing_dx = enemy.x - player.x
    facing_dz = enemy.z - player.z
    player.update_facing_direction(facing_dx, facing_dz)
    player.start_attack_animation()
    min_damage, max_damage = player.attack_damage
    damage = rng.randint(int(min_damage), int(max_damage))
    projectile = spawn_arrow_projectile(
        player,
        enemy,
        damage,
        arrow_sprite_set,
    )
    if projectile is None:
        enemy.apply_damage(damage)
        print(
            f"[combat] Player hits {enemy.archetype.name} for {damage} damage. "
            f"Enemy HP={enemy.health:.1f}/{enemy.archetype.max_health:.1f}"
        )
    else:
        projectiles.append(projectile)
        print(f"[combat] Player fires an arrow at {enemy.archetype.name} for {damage} damage.")
    return True


def _player_execute_area_attack(player: Player, enemies: list[Enemy], rng: random.Random) -> bool:
    if not player.is_alive() or not player.can_attack():
        return False
    if not player.has_special_charge():
        print("[combat] Special attack unavailable (insufficient energy).")
        return False

    affected: list[tuple[Enemy, float]] = []
    for enemy in enemies:
        if not enemy.is_alive():
            continue
        distance = math.hypot(enemy.x - player.x, enemy.z - player.z)
        if distance <= player.attack_radius:
            affected.append((enemy, distance))

    if not affected:
        print("[combat] Special attack fizzles (no enemies in radius).")
        return False

    if not player.consume_special_charge():
        return False

    closest_enemy, _ = min(affected, key=lambda pair: pair[1])
    player.is_moving = False
    player.update_facing_direction(closest_enemy.x - player.x, closest_enemy.z - player.z)
    player.start_attack_animation()

    min_damage, max_damage = player.attack_damage
    total_damage = 0
    kills = 0
    for enemy, _ in affected:
        prev_health = enemy.health if enemy.health is not None else 0.0
        damage = rng.randint(int(min_damage), int(max_damage))
        enemy.apply_damage(damage)
        total_damage += damage
        if prev_health > 0.0 and enemy.health is not None and enemy.health <= 0.0:
            kills += 1
        print(
            f"[combat] Player unleashes a nova on {enemy.archetype.name} for {damage} damage. "
            f"Enemy HP={enemy.health:.1f}/{enemy.archetype.max_health:.1f}"
        )
    if total_damage > 0:
        player.heal(total_damage)
        print(f"[combat] Special nova restores {total_damage} health. Player HP={player.health:.1f}/{player.max_health:.1f}")
    if kills > 0:
        refund = min(kills * player.special_cost, player.special_cost)
        player.special_resource = min(player.special_resource_max, player.special_resource + refund)
        print(
            f"[combat] Special charge refunded by {refund:.1f} for {kills} kill(s). "
            f"Charge={player.special_resource:.2f}/{player.special_resource_max:.2f}"
        )
    return True


def _begin_player_death(player: Player) -> None:
    player.is_moving = False
    player.attack_timer = 0.0
    player.attack_animation_timer = 0.0
    player.hit_animation_timer = 0.0
    player.sprite_loader.set_state("death", reset=True, hold_last_frame=True)


def render_player_hud(
    player: Player,
    hovered_enemy: Enemy | None,
    screen_w: int,
    screen_h: int,
) -> None:
    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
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

    def _clamp_ratio(current: float, maximum: float) -> float:
        if maximum <= 0.0:
            return 0.0
        return max(0.0, min(1.0, current / maximum))

    margin = 18.0
    bar_height = 18.0
    bar_width = min(screen_w * 0.35, 320.0)
    player_x0 = margin
    player_y0 = screen_h - margin - bar_height
    player_x1 = player_x0 + bar_width
    player_y1 = player_y0 + bar_height
    ratio = _clamp_ratio(player.health, player.max_health)

    glColor4f(0.03, 0.03, 0.03, 0.85)
    glBegin(GL_QUADS)
    glVertex2f(player_x0, player_y0)
    glVertex2f(player_x1, player_y0)
    glVertex2f(player_x1, player_y1)
    glVertex2f(player_x0, player_y1)
    glEnd()

    fill_x = player_x0 + bar_width * ratio
    glColor4f(0.8, 0.15, 0.15, 0.95)
    glBegin(GL_QUADS)
    glVertex2f(player_x0, player_y0)
    glVertex2f(fill_x, player_y0)
    glVertex2f(fill_x, player_y1)
    glVertex2f(player_x0, player_y1)
    glEnd()

    glColor4f(0.95, 0.95, 0.95, 0.6)
    glBegin(GL_LINE_LOOP)
    glVertex2f(player_x0, player_y0)
    glVertex2f(player_x1, player_y0)
    glVertex2f(player_x1, player_y1)
    glVertex2f(player_x0, player_y1)
    glEnd()

    special_gap = 6.0
    special_height = 12.0
    special_y1 = player_y0 - special_gap
    special_y0 = special_y1 - special_height
    special_ratio = _clamp_ratio(player.special_resource, player.special_resource_max)
    glColor4f(0.03, 0.03, 0.03, 0.8)
    glBegin(GL_QUADS)
    glVertex2f(player_x0, special_y0)
    glVertex2f(player_x1, special_y0)
    glVertex2f(player_x1, special_y1)
    glVertex2f(player_x0, special_y1)
    glEnd()
    special_fill_x = player_x0 + bar_width * special_ratio
    glColor4f(0.2, 0.55, 0.95, 0.9)
    glBegin(GL_QUADS)
    glVertex2f(player_x0, special_y0)
    glVertex2f(special_fill_x, special_y0)
    glVertex2f(special_fill_x, special_y1)
    glVertex2f(player_x0, special_y1)
    glEnd()
    glColor4f(0.9, 0.9, 0.95, 0.5)
    glBegin(GL_LINE_LOOP)
    glVertex2f(player_x0, special_y0)
    glVertex2f(player_x1, special_y0)
    glVertex2f(player_x1, special_y1)
    glVertex2f(player_x0, special_y1)
    glEnd()

    if hovered_enemy is not None and hovered_enemy.is_alive():
        enemy_bar_height = 14.0
        enemy_bar_width = min(screen_w * 0.3, 260.0)
        enemy_x1 = screen_w - margin
        enemy_x0 = enemy_x1 - enemy_bar_width
        enemy_y0 = margin
        enemy_y1 = enemy_y0 + enemy_bar_height
        enemy_ratio = _clamp_ratio(hovered_enemy.health or 0.0, hovered_enemy.archetype.max_health)

        glColor4f(0.03, 0.03, 0.03, 0.8)
        glBegin(GL_QUADS)
        glVertex2f(enemy_x0, enemy_y0)
        glVertex2f(enemy_x1, enemy_y0)
        glVertex2f(enemy_x1, enemy_y1)
        glVertex2f(enemy_x0, enemy_y1)
        glEnd()

        fill_enemy_x = enemy_x0 + enemy_bar_width * enemy_ratio
        glColor4f(0.85, 0.6, 0.1, 0.9)
        glBegin(GL_QUADS)
        glVertex2f(enemy_x0, enemy_y0)
        glVertex2f(fill_enemy_x, enemy_y0)
        glVertex2f(fill_enemy_x, enemy_y1)
        glVertex2f(enemy_x0, enemy_y1)
        glEnd()

        glColor4f(0.95, 0.95, 0.95, 0.55)
        glBegin(GL_LINE_LOOP)
        glVertex2f(enemy_x0, enemy_y0)
        glVertex2f(enemy_x1, enemy_y0)
        glVertex2f(enemy_x1, enemy_y1)
        glVertex2f(enemy_x0, enemy_y1)
        glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glPopAttrib()


def render_hud_damage_vignette(
    health: float,
    max_health: float,
    screen_w: int,
    screen_h: int,
) -> None:
    if max_health <= 0.0:
        return
    health_ratio = max(0.0, min(1.0, health / max_health))
    damage_ratio = 1.0 - health_ratio
    if damage_ratio <= 0.01:
        return

    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT)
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

    center_x = screen_w * 0.5
    center_y = screen_h * 0.5
    outer_radius = math.hypot(screen_w, screen_h) * 0.55
    inner_radius = outer_radius * max(0.08, 1.0 - damage_ratio * 0.85)
    outer_alpha = 0.4 * damage_ratio
    inner_alpha = 0.0

    segments = 48
    glBegin(GL_TRIANGLE_STRIP)
    for i in range(segments + 1):
        angle = (2.0 * math.pi) * (i / segments)
        cos_a = math.cos(angle)
        sin_a = math.sin(angle)
        outer_x = center_x + cos_a * outer_radius
        outer_y = center_y + sin_a * outer_radius
        inner_x = center_x + cos_a * inner_radius
        inner_y = center_y + sin_a * inner_radius

        glColor4f(0.6, 0.05, 0.05, outer_alpha)
        glVertex2f(outer_x, outer_y)
        glColor4f(0.75, 0.1, 0.1, inner_alpha)
        glVertex2f(inner_x, inner_y)
    glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)
    glPopAttrib()


def _render_text_surface(
    surface: pygame.Surface,
    screen_w: int,
    screen_h: int,
    left: float,
    top: float,
) -> None:
    width, height = surface.get_size()
    if width <= 0 or height <= 0:
        return

    texture_data = pygame.image.tostring(surface, "RGBA", True)
    texture_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, texture_id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(
        GL_TEXTURE_2D,
        0,
        GL_RGBA,
        width,
        height,
        0,
        GL_RGBA,
        GL_UNSIGNED_BYTE,
        texture_data,
    )

    glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_TEXTURE_BIT)
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, screen_w, screen_h, 0, -1, 1)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    right = left + width
    bottom = top + height

    glBindTexture(GL_TEXTURE_2D, texture_id)
    glColor4f(1.0, 1.0, 1.0, 1.0)
    glBegin(GL_QUADS)
    glTexCoord2f(0.0, 1.0)
    glVertex2f(left, top)
    glTexCoord2f(1.0, 1.0)
    glVertex2f(right, top)
    glTexCoord2f(1.0, 0.0)
    glVertex2f(right, bottom)
    glTexCoord2f(0.0, 0.0)
    glVertex2f(left, bottom)
    glEnd()

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)

    glDeleteTextures([texture_id])
    glPopAttrib()


def render_run_timer(
    start_time: float,
    level: int,
    screen_w: int,
    screen_h: int,
    font: pygame.font.Font,
) -> None:
    elapsed = max(0.0, time.time() - start_time)
    minutes = int(elapsed // 60)
    seconds = int(elapsed % 60)
    centiseconds = int((elapsed - int(elapsed)) * 100)
    timer_label = f"{minutes:02d}:{seconds:02d}.{centiseconds:02d}"
    timer_surface = font.render(timer_label, True, (255, 255, 255))
    level_surface = font.render(f"Floor {level}", True, (255, 255, 255))

    padding = 12
    gap = 2
    level_left = screen_w / 2 - level_surface.get_width() / 2
    timer_left = screen_w / 2 - timer_surface.get_width() / 2
    level_top = padding
    timer_top = level_top + level_surface.get_height() + gap

    _render_text_surface(level_surface, screen_w, screen_h, level_left, level_top)
    _render_text_surface(timer_surface, screen_w, screen_h, timer_left, timer_top)


def render_stairs_prompt(
    visible: bool,
    hold_timer: float,
    hold_required: float,
    screen_w: int,
    screen_h: int,
    font: pygame.font.Font,
) -> None:
    if not visible:
        return
    remaining = max(0.0, hold_required - hold_timer)
    if remaining > 0.0:
        label = f"Hold E to descend ({remaining:.1f}s)"
    else:
        label = "Descending..."
    surface = font.render(label, True, (255, 255, 255))
    base_top = 12 + font.get_linesize() * 2 + 10
    left = screen_w / 2 - surface.get_width() / 2
    _render_text_surface(surface, screen_w, screen_h, left, base_top)


def _choose_layout(mode: str, config: DungeonGenerationConfig) -> DungeonLayout:
    if mode == "classic":
        layout = generate_classic_level(config=config)
        print(f"Classic dungeon: {layout.width}x{layout.height} tiles")
        return layout

    generator = HybridDungeonGenerator(config=config)
    layout = generator.generate()
    print(
        f"Hybrid dungeon (seed={layout.metadata.get('seed')}): "
        f"{layout.width}x{layout.height} tiles using {layout.metadata.get('templates')}"
    )
    if os.environ.get("DUNGEON_DEBUG_META", "0") == "1":
        _debug_print_hybrid_metadata(layout.metadata)
    return layout


def _build_runtime_dungeon(adapted: dict, layout: DungeonLayout) -> RuntimeDungeon:
    return RuntimeDungeon(
        grid=adapted["grid"],
        tile_keys=adapted.get("tile_keys"),
        edge_map=adapted["edge_map"],
        wall_slots=adapted.get("wall_slots", set()),
        voxel_scale=adapted["voxel_scale"],
        dungeon_size=adapted["dungeon_size"],
        layout=layout,
    )


def _player_on_exit_tile(
    player: Player,
    dungeon: RuntimeDungeon,
    exit_tile: tuple[int, int] | None,
    exit_zone: tuple[int, int, int, int] | None,
    radius: float = 0.65,
) -> bool:
    vx, _, vz = dungeon.voxel_scale
    player_tx = player.x / vx
    player_tz = player.z / vz
    player_ix = int(player_tx)
    player_iz = int(player_tz)

    if exit_zone is not None:
        x0, x1, z0, z1 = exit_zone
        if x0 <= player_ix <= x1 and z0 <= player_iz <= z1:
            return True

    if exit_tile is not None:
        if player_ix == exit_tile[0] and player_iz == exit_tile[1]:
            return True
    if _tile_is_down_stairs(dungeon, player_ix, player_iz):
        return True
    if exit_tile is None:
        return False

    exit_cx = exit_tile[0] + 0.5
    exit_cz = exit_tile[1] + 0.5
    return math.hypot(player_tx - exit_cx, player_tz - exit_cz) <= radius


def _tile_is_down_stairs(dungeon: RuntimeDungeon, tx: int, tz: int) -> bool:
    keys = getattr(dungeon, "tile_keys", None)
    if not keys:
        return False
    if tz < 0 or tz >= len(keys):
        return False
    row = keys[tz]
    if tx < 0 or tx >= len(row):
        return False
    return row[tx] in DOWN_STAIRS_KEYS


def _reset_player_for_floor(player: Player, dungeon: RuntimeDungeon, spawn_tile: tuple[int, int]) -> None:
    vx, _, vz = dungeon.voxel_scale
    spawn_tx, spawn_tz = spawn_tile
    player.x = spawn_tx * vx + vx * 0.5
    player.z = spawn_tz * vz + vz * 0.5
    player.y = 0.0
    player.is_moving = False
    player.attack_timer = 0.0
    player.attack_animation_timer = 0.0
    player.hit_animation_timer = 0.0
    player.sprite_loader.set_state("idle", reset=True, hold_last_frame=False)
    player.sprite_loader.set_direction("S")
    player.health = player.max_health
    player.special_resource = player.special_resource_max


def _compute_exit_zone(layout: DungeonLayout) -> tuple[int, int, int, int] | None:
    rooms = layout.metadata.get("rooms", [])
    end_room = None
    for room in rooms:
        if room.get("source") == "end":
            end_room = room
            break
    if end_room is None:
        return None

    origin = end_room.get("origin")
    size = end_room.get("size")
    if not origin or not size:
        return None
    ox, oz = origin
    width, height = size
    if width <= 0 or height <= 0:
        return None

    inner_margin = max(1, min(3, min(width, height) // 4))
    x0 = ox + inner_margin
    x1 = ox + width - inner_margin - 1
    z0 = oz + inner_margin
    z1 = oz + height - inner_margin - 1

    if x0 > x1 or z0 > z1:
        cx = ox + width // 2
        cz = oz + height // 2
        return cx, cx, cz, cz
    return x0, x1, z0, z1


def _start_floor(
    *,
    level: int,
    gen_mode: str,
    config: DungeonGenerationConfig,
    voxel_scale: tuple[float, float, float],
    player: Player,
    enemy_roster: dict,
    enemy_sprite_sets,
) -> tuple[
    RuntimeDungeon,
    DungeonLayout,
    list[Enemy],
    CursorManager,
    FogOfWar,
    random.Random,
    tuple[int, int, int, int] | None,
    float,
]:
    layout = _choose_layout(gen_mode, config)
    adapted = build_voxel_dungeon_from_classic(layout, height=3, voxel_scale=voxel_scale)
    dungeon = _build_runtime_dungeon(adapted, layout)

    cx, cz = layout.width // 2, layout.height // 2
    start_stairs = layout.metadata.get("start_stairs")
    spawn_tx = start_stairs[0] if start_stairs else cx
    spawn_tz = start_stairs[1] if start_stairs else cz
    _reset_player_for_floor(player, dungeon, (spawn_tx, spawn_tz))
    print(
        f"[floor] Entering level {level} at tile ({spawn_tx}, {spawn_tz}) "
        f"world=({player.x:.1f}, {player.y:.1f}, {player.z:.1f})"
    )

    desired_population = (75.0 * (1.5 ** (level - 1)))
    enemies: list[Enemy] = spawn_enemies_in_rooms(
        enemy_roster,
        dungeon,
        layout,
        spawn_tile=(spawn_tx, spawn_tz),
        sprite_sets=enemy_sprite_sets,
        desired_population=desired_population,
    )
    if enemies:
        print(f"[floor] Spawned {len(enemies)} enemies on level {level}.")

    cursor = CursorManager(exit_tile=layout.metadata.get("end_stairs"))
    fog_of_war = FogOfWar.create(layout.width, layout.height)
    rng_seed = layout.metadata.get("seed")
    combat_rng = random.Random(rng_seed if rng_seed is not None else None)
    exit_zone = _compute_exit_zone(layout)
    return dungeon, layout, enemies, cursor, fog_of_war, combat_rng, exit_zone, desired_population


def _load_iso_sprite_shader() -> ShaderProgram | None:
    shader_dir = str(ASSETS_DIR / "shaders")
    vertex_path = os.path.join(shader_dir, "iso_sprite.vert")
    fragment_path = os.path.join(shader_dir, "iso_sprite.frag")

    if not os.path.exists(vertex_path) or not os.path.exists(fragment_path):
        print(f"[shader] Missing iso shader sources in {shader_dir}")
        return None

    uniform_names = ("u_texture", "u_tint", "u_alpha_only")
    try:
        shader = load_shader_program("iso_sprite", vertex_path, fragment_path, uniform_names)
        shader.use()
        shader.set_uniform_1i("u_alpha_only", 0)
        shader.stop()
        print(f"[shader] Loaded iso sprite shader (program={shader.program_id})")
        return shader
    except Exception as exc:
        print(f"[shader] Failed to load iso sprite shader: {exc}")
        return None


def _debug_print_hybrid_metadata(metadata: dict) -> None:
    rooms = metadata.get("rooms", [])
    stats = metadata.get("placement_stats", {})
    corridors = metadata.get("corridors", [])
    start_room = metadata.get("start_room")
    end_room = metadata.get("end_room")

    placed = stats.get("placed", len(rooms))
    skipped = stats.get("skipped", 0)
    print(f"Hybrid placement: placed={placed}, skipped={skipped}, total_templates={len(rooms)}")
    if start_room:
        print(f"  start room at {start_room.get('origin')} size {start_room.get('size')}")
    if end_room:
        print(f"  end room at {end_room.get('origin')} size {end_room.get('size')}")
    for room in rooms:
        name = room.get("template")
        origin = room.get("origin")
        source = room.get("source")
        size = room.get("size")
        print(f"  - {source.upper()} room '{name}' at {origin} size {size}")

    for idx, corr in enumerate(corridors):
        path = corr.get("path", [])
        doorways = corr.get("doorways")
        print(f"  corridor {idx}: {len(path)} steps, doorways={doorways}")


if __name__ == "__main__":
    main()
