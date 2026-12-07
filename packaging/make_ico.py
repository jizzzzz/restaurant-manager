"""Writes packaging/icon.ico from the PNG icon (needs Pillow). Used by the Windows build."""
import os

from PIL import Image

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
img = Image.open(os.path.join(root, "restomgr", "assets", "icon.png"))
img.save(os.path.join(root, "packaging", "icon.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
