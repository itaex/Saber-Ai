"""Convert the supplied square portrait to a multi-resolution Windows icon."""
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from companion.artwork import render_sprites

source = ROOT / 'animations' / 'icon-portrait.jpg'
sizes = (16, 24, 32, 48, 64, 128, 256)
images = [render_sprites(source, (size, size), ROOT / 'data' / 'icon-build' / str(size), grid=1)[0].read_bytes() for size in sizes]
offset = 6 + 16 * len(images)
entries = []
for size, data in zip(sizes, images):
    entries.append(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
    offset += len(data)
(ROOT / 'animations' / 'saber.ico').write_bytes(struct.pack('<HHH', 0, 1, len(images)) + b''.join(entries) + b''.join(images))
print('Created seven-resolution Saber icon.')
(ROOT / 'animations' / 'saber-portrait.ico').write_bytes((ROOT / 'animations' / 'saber.ico').read_bytes())
