# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the VS Edit Builder one-folder Windows app.

Build with:  .venv\Scripts\python.exe -m PyInstaller --noconfirm --clean VSEditBuilder.spec
"""

from pathlib import Path

ROOT = Path(SPECPATH)

a = Analysis(
    ['app.py'],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / 'assets'), 'assets'),
        (str(ROOT / 'CHANGELOG.md'), '.'),
        (str(ROOT / 'THIRD_PARTY_NOTICES.txt'), '.'),
        (str(ROOT / 'licenses'), 'licenses'),
    ],
    hiddenimports=[
        'librosa',
        'soundfile',
        'sounddevice',
        'imageio_ffmpeg',
        'tkinterdnd2',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib',
        'pandas',
        'IPython',
        'notebook',
        'pytest',
        'torch',
        'tensorflow',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VSEditBuilder',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / 'assets' / 'icon.ico'),
    version=str(ROOT / 'version_info.txt'),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='VSEditBuilder',
)
