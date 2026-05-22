# Isometric Dungeon Crawler

Real-time isometric roguelike built with Python, Pygame, and OpenGL.

## Setup

Requires **Python 3.12+**.

```bash
pip install -r requirements.txt
python main.py
```

Optional: use the classic dungeon generator instead of the default hybrid mode:

```bash
DUNGEON_GEN_MODE=classic python main.py
```

## Project Structure

```
├── main.py                 # Entry point
├── requirements.txt
├── Assets/                 # Sprite atlases and GLSL shaders
└── game/
    ├── paths.py            # Project root and asset directory helpers
    ├── app/                # Main game loop and runtime
    ├── generation/         # Dungeon layout and procedural generators
    ├── rendering/          # Isometric draw pipeline, shaders, camera
    ├── entities/           # Player, enemies, projectiles
    ├── assets_loaders/     # Sprite and tile atlas loading
    └── systems/            # Fog of war and lighting
```

## How It Works

Quick start guide to how the game works.

### Quick Start (Player View)

1. Run `python main.py`.
2. **Move** with `WASD` or the arrow keys (movement is diagonal because of the isometric view).
3. **Attack** with the left mouse button.
4. **Special** with the right mouse button: you cast an Area of Effect (AoE) ability that damages nearby enemies, heals you for the damage dealt, and instantly refreshes if it kills something.
5. **Map** Press `TAB` to show the map of the dungeon revealing more areas as you explore
6. **Debugging** While your map is open, `TAB`, press `` ~ `` to reveal the entire dungeon and allow you character to not take damage until toggled off

### Engine Overview

1. `HybridDungeonGenerator` (or the fallback classic generator) creates a `DungeonLayout` that describes every tile plus metadata such as wall bands and stair locations.
2. `classic_adapter.build_voxel_dungeon_from_classic()` turns that layout into voxel/grid data and sprite keys so the renderer knows what to draw.
3. `draw_dungeon_iso_2d()` paints ground and walls, `render_enemies_iso()` draws each enemy, and the player renderer sits on top. Fog of war, lighting, and the map overlay all read from the same layout metadata.

### Gameplay Loop

- Read keyboard/mouse input and convert it into diagonal movement.
- Move the player using `Player.move()` (collision-aware) and update their animation.
- Let every `Enemy.update()` decide whether to idle, chase, or swing.
- Reveal fog around the player, keep the camera centered, redraw everything, and repeat ~60 times each second while you search for the exit stairs.
- Tap `TAB` for the fullscreen map, press `` ~ `` to toggle debug fog reveal.

### Player & Abilities

- **Movement**: WASD/arrows. The sprite faces whichever direction you pressed last.
- **Basic attack**: Left click, single-target, follows the enemy archetype rules for damage.
- **Special**: Right click fires the lifesteal shockwave (area damage, self-heal, cooldown refund on kill).
- **Awareness tools**: The cursor highlights enemies/exits, fog distinguishes explored from unknown areas, and lighting helps you tell bright cleared regions from dark unexplored ones.

## Resume (ATS-Friendly)

Use this section when describing the project on a resume or LinkedIn.

**Project title:** Isometric Dungeon Crawler — Python Game Engine

**One-line summary:** Developed a real-time isometric roguelike in Python using Pygame and OpenGL, featuring procedural dungeon generation, sprite-atlas animation, fog of war, and combat systems.

**Bullet points:**

- Architected and refactored a modular Python game codebase by organizing 20+ modules into a layered `game/` package (generation, rendering, entities, systems) and establishing project standards (`.gitignore`, `requirements.txt`, documented setup).
- Built procedural dungeon generation combining hybrid room-based and classic tile algorithms with shared layout metadata for rendering, fog of war, and map overlay.
- Implemented isometric 2.5D rendering pipeline with OpenGL shaders, sprite atlases, dynamic lighting, and per-tile visibility (fog of war).
- Developed player and enemy entity systems with 8-direction sprite animation, collision-aware movement, projectile combat, and AI state machines (idle, chase, attack).
- Integrated pygame input loop at ~60 FPS with HUD, fullscreen map overlay, debug tooling, and multi-floor dungeon progression.

**Skills (keyword line):** Python, Pygame, OpenGL, Pillow, procedural generation, game loops, sprite atlases, 2D/2.5D graphics, software architecture, refactoring, Git
