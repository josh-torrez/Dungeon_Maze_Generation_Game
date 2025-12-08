## How the Game Fits Together

This is the quick tour for anyone launching the dungeon crawler for the first time.

### Quick Start (Player View)

1. Run `main.py` with Python 3.12+.
2. **Move** with `WASD` or the arrow keys (movement is diagonal because of the isometric view).
3. **Attack** with the left mouse button.
4. **Special** with the right mouse button: you cast an AOE ability that damages nearby enemies, heals you for the damage dealt, and instantly refreshes if it kills something.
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
