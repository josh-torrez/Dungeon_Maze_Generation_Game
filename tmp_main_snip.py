from pathlib import Path
lines = Path('main.py').read_text().splitlines()
for i in range(110, 150):
    print(f'{i+1:04d}: {lines[i]}')
