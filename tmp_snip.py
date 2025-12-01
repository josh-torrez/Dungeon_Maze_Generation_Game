from pathlib import Path
lines = Path('player.py').read_text().splitlines()
for i in range(70, 120):
    print(f'{i+1:04d}: {lines[i]}')
