from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
DOWNLOADS = ROOT / 'build' / 'downloads'
DOWNLOADS.mkdir(parents=True, exist_ok=True)
HEADERS = {'User-Agent': 'LightCeiling-image-builder/1.0'}

def download(item):
    name, url = item
    target = DOWNLOADS / name
    if target.exists() and target.stat().st_size:
        print(f'Cached: {name}', flush=True)
        return target
    temporary = target.with_suffix(target.suffix + '.partial')
    print(f'Downloading {name}', flush=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=90) as response, temporary.open('wb') as output:
        total = int(response.headers.get('Content-Length', 0))
        received = 0
        reported_at = time.monotonic()
        while block := response.read(1024 * 1024):
            output.write(block)
            received += len(block)
            if time.monotonic() - reported_at > 20:
                print(f'{name}: {received / 1024**2:.0f} MB' + (f' / {total / 1024**2:.0f} MB' if total else ''), flush=True)
                reported_at = time.monotonic()
        if total and received != total:
            raise RuntimeError(f'Incomplete download: {name}')
    temporary.replace(target)
    print(f'Ready: {name} ({target.stat().st_size / 1024**2:.1f} MB)', flush=True)
    return target

items = [
    ('armbian-lepotato.img.xz', 'https://dl.armbian.com/lepotato/Trixie_current_minimal'),
    ('armbian-lepotato.img.xz.sha', 'https://dl.armbian.com/lepotato/Trixie_current_minimal.sha'),
    ('qemu-windows.exe', 'https://qemu.weilnetz.de/w64/qemu-w64-setup-20260811.exe'),
    ('qemu-windows.sha512', 'https://qemu.weilnetz.de/w64/qemu-w64-setup-20260811.sha512'),
    ('7zip-x64.msi', 'https://github.com/ip7z/7zip/releases/download/26.04/7z2604-x64.msi'),
]
for name in ['vmlinuz-virt', 'initramfs-virt', 'modloop-virt']:
    items.append((name, f'https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/x86_64/netboot/{name}'))
    items.append((name + '-arm64', f'https://mirror.math.princeton.edu/pub/alpinelinux/v3.22/releases/aarch64/netboot/{name}'))
api_url = 'https://api.github.com/repos/multiarch/qemu-user-static/releases/tags/v7.2.0-1'
with urllib.request.urlopen(urllib.request.Request(api_url, headers=HEADERS), timeout=90) as response:
    release = json.load(response)
asset = next(asset for asset in release['assets'] if asset['name'] == 'qemu-aarch64-static')
items.append(('qemu-aarch64-static', asset['browser_download_url']))
with ThreadPoolExecutor(max_workers=5) as pool:
    for result in pool.map(download, items):
        pass
for name, digest_file, algorithm in [('armbian-lepotato.img.xz', 'armbian-lepotato.img.xz.sha', 'sha256'), ('qemu-windows.exe', 'qemu-windows.sha512', 'sha512')]:
    expected = re.search(r'\b[0-9a-fA-F]{' + str(hashlib.new(algorithm).digest_size * 2) + r'}\b', (DOWNLOADS / digest_file).read_text()).group(0).lower()
    with (DOWNLOADS / name).open('rb') as image:
        actual = hashlib.file_digest(image, algorithm).hexdigest()
    assert actual == expected, f'{name}: checksum mismatch'
    print(f'Checksum verified: {name}', flush=True)
(ROOT / 'build' / 'downloads.json').write_text(json.dumps(dict(items), indent=2) + '\n')
print('Image and portable build downloads are ready.', flush=True)
