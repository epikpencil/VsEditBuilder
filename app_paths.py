"""Paths for source runs and the PyInstaller-frozen Windows app.

Resources (assets, CHANGELOG.md, third-party notices) come from the bundle
folder. User data (settings.json with clips, characters and presets) is kept
in %APPDATA%\\VSEditBuilder and never in the install folder.
"""

from __future__ import annotations

import os
import sys

APP_USER_MODEL_ID = "VSEditBuilder.AfterEffects2020"
APP_FOLDER_NAME = "VSEditBuilder"

FROZEN = bool(getattr(sys, "frozen", False))
# Folder that holds the exe (frozen) or this source file.
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
# Folder that holds bundled data files (PyInstaller _internal or source dir).
RESOURCE_DIR = os.path.abspath(
    getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
)
ASSETS_DIR = os.path.join(RESOURCE_DIR, "assets")
ICON_ICO = os.path.join(ASSETS_DIR, "icon.ico")
ICON_PNG = os.path.join(ASSETS_DIR, "icon.png")
CHANGELOG_PATH = os.path.join(RESOURCE_DIR, "CHANGELOG.md")
THIRD_PARTY_NOTICES_PATH = os.path.join(RESOURCE_DIR, "THIRD_PARTY_NOTICES.txt")


def _appdata_base() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or ""
        if base:
            return base
    return os.path.join(os.path.expanduser("~"), ".config")


USER_DATA_DIR = os.path.join(_appdata_base(), APP_FOLDER_NAME)
SETTINGS_PATH = os.path.join(USER_DATA_DIR, "settings.json")


def default_output_dir() -> str:
    """Return an existing folder for new .aep files (never the install folder)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            shell32 = ctypes.windll.shell32
            shell32.SHGetFolderPathW.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.LPWSTR,
            ]
            shell32.SHGetFolderPathW.restype = ctypes.c_long
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (My Documents, follows OneDrive redirection).
            if shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                documents = buf.value
                if documents and os.path.isdir(documents):
                    return os.path.normpath(documents)
        except Exception:
            pass
    profile = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    for candidate in (
        os.path.join(profile, "Documents"),
        os.path.join(profile, "OneDrive", "Documents"),
        profile,
    ):
        if candidate and os.path.isdir(candidate):
            return os.path.normpath(candidate)
    return os.path.normpath(profile or _appdata_base())
