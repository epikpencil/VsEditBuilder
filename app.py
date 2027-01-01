"""VS Edit Builder for After Effects 2020.

Lightweight tkinter UI. Deterministic Python + ExtendScript. No runtime AI.
Builds every edit in a new empty project with values from style_spec.py.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk

try:
    import tkinterdnd2  # type: ignore
    DND_FILES = tkinterdnd2.DND_FILES
except Exception:  # drag and drop is optional
    tkinterdnd2 = None
    DND_FILES = "DND_Files"

import app_paths as paths
import beat_detector as bd
import jsx_generator as jg
import style_spec
import updater
from version import APP_VERSION

APP_NAME = "VS Edit Builder - After Effects 2020"
APP_DIR = paths.APP_DIR
RESOURCE_DIR = paths.RESOURCE_DIR
SETTINGS_PATH = paths.SETTINGS_PATH
LOGS_FOLDER_NAME = "VS_Edit_Logs"
ICON_ICO = paths.ICON_ICO
ICON_PNG = paths.ICON_PNG
OFFSET_FPS = 60.0

DEFAULT_CATEGORIES = [
    "Strength", "Speed", "Durability", "IQ", "Battle IQ", "Combat Skill", "Combat Speed",
    "Overall Skills", "Attack Potency", "Destructive Capability", "Power", "Abilities", "Hax",
    "Feats", "Statements", "Scaling",
]
DIFFICULTY_TIERS = [
    "NO DIFFICULTY", "LOW DIFFICULTY", "LOW-MID DIFFICULTY", "MID DIFFICULTY",
    "MID-HIGH DIFFICULTY", "HIGH DIFFICULTY", "EXTREME DIFFICULTY",
]
DIFFICULTY_LABEL_BY_SANITIZED = {
    "LOW MID DIFFICULTY": "LOW-MID DIFFICULTY",
    "MID HIGH DIFFICULTY": "MID-HIGH DIFFICULTY",
}


def difficulty_label(text):
    """Match a saved difficulty value to a dropdown option."""
    clean = jg.sanitize_difficulty(text or "MID DIFFICULTY")
    return DIFFICULTY_LABEL_BY_SANITIZED.get(clean, clean)
SCORE_ORDER_LABELS = {
    "a_first": "A first: ( Score A - Score B )",
    "winner_first": "Winner first: ( Winner - Other )",
}
CLIP_ROLES = [
    ("intro", "Intro clips"),
    ("split1", "Split Phase 1 clips"),
    ("split2", "Split Phase 2 clips"),
    ("win1", "Winclips Phase 1"),
    ("win2", "Winclips Phase 2"),
    ("outro", "Outro (Winner) Clip"),
]
WINNER_CYCLE = {"A": "B", "B": "A"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".wmv", ".mpg", ".mpeg"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}


def _registry_afterfx_paths():
    """Return AfterFX.exe paths recorded by Windows App Paths."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except Exception:
        return []
    found = []
    key_paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\AfterFX.exe"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\AfterFX.exe"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\AfterFX.exe"),
    ]
    for hive, subkey in key_paths:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value = winreg.QueryValue(key, None)
        except OSError:
            continue
        if value and os.path.isfile(str(value)):
            found.append(os.path.normpath(str(value)))
    return found


def default_ae_path() -> str:
    """Auto-detect After Effects 2020 AfterFX.exe. Returns '' when not found."""
    env = os.environ.get("VS_EDIT_AE", "").strip()
    if env and os.path.isfile(env):
        return os.path.normpath(env)
    candidates = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            candidates.append(os.path.join(base, "Adobe", "Adobe After Effects 2020",
                                           "Support Files", "AfterFX.exe"))
    candidates.extend([
        r"C:\Program Files\Adobe\Adobe After Effects 2020\Support Files\AfterFX.exe",
        r"C:\Program Files (x86)\Adobe\Adobe After Effects 2020\Support Files\AfterFX.exe",
    ])
    candidates.extend(_registry_afterfx_paths())
    seen = set()
    for path in candidates:
        norm = os.path.normcase(os.path.normpath(path))
        if norm in seen:
            continue
        seen.add(norm)
        if os.path.isfile(path):
            return os.path.normpath(path)
    return ""


def missing_required_fonts():
    """Return labels of required fonts missing from the Windows font registry.

    Returns [] on other systems or when the registry cannot be read, so the
    in-After Effects preflight stays the final check.
    """
    if os.name != "nt":
        return []
    try:
        import winreg
    except Exception:
        return []
    entries = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                index = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    entries.append((str(name), str(value)))
                    index += 1
        except OSError:
            pass
    if not entries:
        return []
    text = "\n".join((name + " " + value).lower() for name, value in entries)
    missing = []
    for font in getattr(style_spec, "FONTS", []):
        family = str(font.get("family") or "")
        style = str(font.get("style") or "")
        ps_name = str(font.get("postscript_name") or "")
        needle = (family + " " + style).lower() + " ("
        if needle not in text:
            label = "%s %s" % (family, style)
            if ps_name:
                label += " (%s)" % ps_name
            missing.append(label.strip())
    return missing


def natural_key(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


def list_videos_in_folder(folder: str):
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    files = []
    for name in names:
        full = os.path.join(folder, name)
        if os.path.isfile(full) and os.path.splitext(name)[1].lower() in VIDEO_EXTS:
            files.append(full)
    files.sort(key=lambda p: natural_key(os.path.basename(p)))
    return files


def shorten_path(path: str, limit: int = 70) -> str:
    if len(path) <= limit:
        return path
    return "..." + path[-(limit - 3):]


def enable_drag_and_drop(root: tk.Tk) -> bool:
    """Load the tkdnd extension into a Tk root. Returns True when drops work."""
    if tkinterdnd2 is None:
        return False
    try:
        tkinterdnd2.TkinterDnD._require(root)
        return True
    except Exception:
        return False


def unique_output_path(path: str, avoid: str = "") -> str:
    """Return path, or 'name (1).aep', 'name (2).aep' ... if it already exists."""
    avoid_norm = os.path.normcase(os.path.abspath(avoid)) if avoid else ""

    def taken(candidate: str) -> bool:
        if os.path.exists(candidate):
            return True
        return bool(avoid_norm) and os.path.normcase(os.path.abspath(candidate)) == avoid_norm

    if not taken(path):
        return path
    base, ext = os.path.splitext(path)
    # Drop an existing " (1)", " (2)", ... suffix so numbering never nests
    # into "name (1) (1).aep"; pick the first free number instead.
    core = re.sub(r"(\s+\(\d+\))+$", "", base)
    n = 1
    while n < 1000:
        cand = "%s (%d)%s" % (core, n, ext)
        if not taken(cand):
            return cand
        n += 1
    return "%s (%d)%s" % (core, int(time.time()), ext)


class VsEditApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("%s v%s" % (APP_NAME, APP_VERSION))
        self.root.geometry("1140x900")
        self.root.minsize(1000, 760)
        self._set_window_icon()
        self.dnd_enabled = enable_drag_and_drop(root)

        self.settings = self._load_settings()
        self.mapping = None
        self.mapping_error = ""
        self.audio_info = None
        self.raw_audio_info = None
        self.audio_path = ""
        self.playhead_time = 0.0
        self.player = bd.AudioPreviewPlayer()
        self.clip_lists = {"A": {}, "B": {}}
        for side in ("A", "B"):
            for role, _ in CLIP_ROLES:
                self.clip_lists[side][role] = []
        saved_clips = self.settings.get("clips") or {}
        for side in ("A", "B"):
            saved_side = saved_clips.get(side) or {}
            for role, _ in CLIP_ROLES:
                vals = saved_side.get(role) or []
                if not vals and role in ("win1", "win2"):
                    # Backward compatibility: older settings stored one "win" list.
                    vals = saved_side.get("win") or []
                if isinstance(vals, list):
                    self.clip_lists[side][role] = [str(p) for p in vals if str(p).strip()]

        self.categories = self._load_saved_categories()
        self.saved_characters = self._load_saved_characters()
        self.category_presets = self._load_category_presets()
        self.ui_queue = queue.Queue()
        self._closing = False
        self._busy = False
        self._update_check_running = False
        self._analyzing = False
        self._audio_token = 0
        self._drag_marker = None
        self._playhead_item = None
        self.flasher_canvas = None
        self._flasher_parity = None
        self._canvas_geom = (14, 14, 24, 24)
        self._updating_ui = False

        self._init_vars()
        self._build_ui()
        self._restore_ui_from_settings()
        self._bind_events()
        self._refresh_all()
        self._log_startup_info()
        self._poll_queue()
        self._tick_playback()
        self._check_updates_on_start()

    def _log_startup_info(self):
        self.log("Settings: %s" % SETTINGS_PATH)
        if self.dnd_enabled:
            try:
                ver = str(self.root.tk.call("package", "present", "tkdnd"))
            except Exception:
                ver = ""
            self.log("Drag and drop ready%s." % (" (tkdnd %s)" % ver if ver else ""))
        else:
            self.log("Drag and drop is not available in this build.", "warn")
        ae = self.ae_exe_var.get().strip()
        if ae and os.path.isfile(ae):
            self.log("After Effects 2020 detected: %s" % ae)
        else:
            self.log("After Effects 2020 was not found. Install it or set the AfterFX.exe path in Project & Output.", "warn")

    # ------------------------------------------------------------------ setup
    def _set_window_icon(self):
        """Use assets/icon.ico (multi-size, built from the attached PNG) as the
        window and taskbar icon. Falls back to the PNG if the .ico is missing."""
        ico_ok = False
        if os.path.isfile(ICON_ICO):
            try:
                self.root.iconbitmap(default=ICON_ICO)
                ico_ok = True
            except tk.TclError:
                pass
            try:
                self.root.iconbitmap(ICON_ICO)
                ico_ok = True
            except tk.TclError:
                pass
        if ico_ok:
            return
        try:
            if os.path.isfile(ICON_PNG):
                self._icon_image = tk.PhotoImage(file=ICON_PNG)
                self.root.iconphoto(True, self._icon_image)
        except tk.TclError:
            pass

    def _load_settings(self):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _load_saved_categories(self):
        raw = self.settings.get("categories")
        cats = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                winner = "B" if str(item.get("winner") or "A").upper() == "B" else "A"
                if name:
                    cats.append({"name": name, "winner": winner})
        if not cats:
            cats = [{"name": n, "winner": "A"} for n in DEFAULT_CATEGORIES]
        return cats

    def _clean_clips_map(self, raw):
        out = {}
        src = raw if isinstance(raw, dict) else {}
        for role, _ in CLIP_ROLES:
            vals = src.get(role) or []
            if not vals and role in ("win1", "win2"):
                vals = src.get("win") or []
            if isinstance(vals, list):
                out[role] = [str(p) for p in vals if str(p).strip()]
            else:
                out[role] = []
        return out

    def _load_saved_characters(self):
        """Saved characters: name, form/version and clips for every role."""
        raw = self.settings.get("saved_characters")
        saved = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                name = jg.clean_spaces(item.get("name", ""))
                if not name:
                    continue
                saved.append({
                    "name": name,
                    "form": jg.clean_spaces(item.get("form", "")),
                    "clips": self._clean_clips_map(item.get("clips")),
                })
        if not saved:
            # First run: seed from the current A/B characters and clips so the
            # existing setup is already available in the dropdown.
            chars = self.settings.get("characters") or {}
            for side in ("A", "B"):
                info = chars.get(side) or {}
                name = jg.clean_spaces(info.get("name", ""))
                if not name:
                    continue
                clips = self._clean_clips_map(self.clip_lists[side])
                if not any(clips.values()):
                    continue
                if any(os.path.normcase(c["name"]) == os.path.normcase(name) for c in saved):
                    continue
                saved.append({"name": name, "form": jg.clean_spaces(info.get("form", "")), "clips": clips})
            saved.sort(key=lambda c: (c["name"].lower(), c["form"].lower()))
        return saved

    def _clean_preset_categories(self, raw):
        """Preset categories: names only. Winners and points stay out of presets."""
        names = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    name = jg.clean_spaces(item.get("name", ""))
                elif isinstance(item, str):
                    name = jg.clean_spaces(item)
                else:
                    continue
                if name:
                    names.append(name)
        return names

    def _load_category_presets(self):
        raw = self.settings.get("category_presets")
        presets = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                name = jg.clean_spaces(item.get("name", ""))
                names = self._clean_preset_categories(item.get("categories"))
                if not name or not names:
                    continue
                presets.append({
                    "name": name,
                    "categories": [{"name": n} for n in names],
                })
        return presets

    def _empty_plan(self):
        """Return the baked built-in edit plan (root comp, geometry, phase split)."""
        return jg.load_builtin_plan()

    def _load_builtin_plan(self, quiet=False):
        try:
            self.mapping = self._empty_plan()
            self.mapping_error = ""
        except Exception as exc:
            self.mapping = None
            self.mapping_error = str(exc)
            if not quiet:
                self.log("Built-in edit plan error: %s" % exc, "error")
            self._refresh_builtin_info()
            return False
        self._refresh_builtin_info()
        return True

    def _init_vars(self):
        self.empty_stage_var = tk.StringVar(
            value="New empty project: %s." % style_spec.EMPTY_STAGE_LABEL)
        self.builtin_info_var = tk.StringVar(value="Built-in edit plan (1440p vertical).")
        self.ae_exe_var = tk.StringVar()
        self.out_aep_var = tk.StringVar()
        self.name_var = {"A": tk.StringVar(), "B": tk.StringVar()}
        self.form_var = {"A": tk.StringVar(), "B": tk.StringVar()}
        self.saved_char_var = {"A": tk.StringVar(), "B": tk.StringVar()}
        self.saved_char_combo = {}
        self.preset_var = tk.StringVar()
        self.preset_combo = None
        self.watermark_var = tk.StringVar(value="")
        self.auto_brightness_var = tk.BooleanVar(value=self._auto_brightness_enabled())
        self.clip_summary_var = {}
        for side in ("A", "B"):
            for role, _ in CLIP_ROLES:
                self.clip_summary_var[(side, role)] = tk.StringVar(value="0 clips")
        self.audio_var = tk.StringVar()
        self.audio_status_var = tk.StringVar(value="No audio loaded.")
        self.density_var = tk.StringVar(value=bd.DENSITY_LABELS["every_2_beats"])
        self.offset_var = tk.StringVar(value="0")
        self.time_var = tk.StringVar(value="00:00.00 / 00:00.00")
        self.counter_var = tk.StringVar(value="Load audio to count beat slots.")
        self.win_count_var = tk.StringVar(value="Category wins: -")
        self.overall_var = tk.StringVar(value="Auto (category wins)")
        self.difficulty_var = tk.StringVar(value="MID DIFFICULTY")
        self.score_order_var = tk.StringVar(value=SCORE_ORDER_LABELS["a_first"])
        self.btn_win_a = None
        self.btn_win_b = None

    def _build_ui(self):
        style = ttk.Style()
        try:
            style.configure("Treeview", rowheight=22)
        except Exception:
            pass
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=(8, 4))

        self.tab_project = ttk.Frame(self.notebook, padding=12)
        self.tab_chars = ttk.Frame(self.notebook, padding=12)
        self.tab_audio = ttk.Frame(self.notebook, padding=12)
        self.tab_cats = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(self.tab_project, text="1. Project & Output")
        self.notebook.add(self.tab_chars, text="2. Characters & Clips")
        self.notebook.add(self.tab_audio, text="3. Audio & Beat Timing")
        self.notebook.add(self.tab_cats, text="4. Categories & Winners")
        self._build_tab_project()
        self._build_tab_chars()
        self._build_tab_audio()
        self._build_tab_cats()
        self._build_bottom_bar()

    def _build_tab_project(self):
        t = self.tab_project
        t.columnconfigure(1, weight=1)

        mode_box = ttk.LabelFrame(t, text="Build method", padding=10)
        mode_box.grid(row=0, column=0, columnspan=3, sticky="ew")
        ttk.Label(mode_box, text="New empty project (style_spec.py)",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ttk.Label(mode_box, textvariable=self.empty_stage_var, foreground="#333333").pack(anchor="w", pady=(4, 0))

        preset_box = ttk.LabelFrame(t, text="Built-in Edit Plan (1440p vertical)", padding=10)
        preset_box.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        preset_box.columnconfigure(0, weight=1)
        tk.Label(preset_box, textvariable=self.builtin_info_var, anchor="w", justify="left",
                 wraplength=920).grid(row=0, column=0, sticky="ew")
        fx_box = ttk.LabelFrame(t, text="BCC Brightness / Contrast", padding=10)
        fx_box.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Checkbutton(fx_box, text="Auto-adjust BCC Brightness per clip",
                        variable=self.auto_brightness_var).pack(anchor="w")

        ttk.Label(t, text="AfterFX.exe (AE 2020)").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Entry(t, textvariable=self.ae_exe_var).grid(row=3, column=1, sticky="ew", padx=6)
        ttk.Button(t, text="Browse...", command=self._browse_ae_exe).grid(row=3, column=2)

        ttk.Label(t, text="Output .aep (new file)").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Entry(t, textvariable=self.out_aep_var).grid(row=4, column=1, sticky="ew", padx=6)
        out_btns = ttk.Frame(t)
        out_btns.grid(row=4, column=2, sticky="ew")
        ttk.Button(out_btns, text="Browse...", command=self._browse_out_aep).pack(side="left")


    def _clip_row(self, parent, side, role, label, row):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(6, 0))
        frame = ttk.Frame(parent)
        frame.grid(row=row + 1, column=0, sticky="ew")
        frame.columnconfigure(0, weight=1)
        entry = ttk.Entry(frame, textvariable=self.clip_summary_var[(side, role)], state="readonly")
        entry.grid(row=0, column=0, sticky="ew")
        self._make_clip_drop_target(entry, side, role)
        ttk.Button(frame, text="Files...", width=7,
                   command=lambda s=side, r=role: self._add_clip_files(s, r)).grid(row=0, column=1, padx=(4, 0))
        ttk.Button(frame, text="Folder...", width=7,
                   command=lambda s=side, r=role: self._add_clip_folder(s, r)).grid(row=0, column=2, padx=(2, 0))
        ttk.Button(frame, text="Clear", width=5,
                   command=lambda s=side, r=role: self._clear_clips(s, r)).grid(row=0, column=3, padx=(2, 0))

    # ----------------------------------------------------- saved characters
    def _saved_char_label(self, item):
        form = str(item.get("form") or "").strip()
        return "%s | %s" % (item["name"], form) if form else item["name"]

    def _saved_char_options(self):
        labels = []
        lookup = {}
        for item in self.saved_characters:
            base = self._saved_char_label(item)
            label = base
            n = 2
            while label.lower() in lookup:
                label = "%s (%d)" % (base, n)
                n += 1
            lookup[label.lower()] = item
            labels.append(label)
        return labels, lookup

    def _refresh_saved_char_combos(self):
        labels, lookup = self._saved_char_options()
        for side in ("A", "B"):
            combo = self.saved_char_combo.get(side)
            if combo is None:
                continue
            try:
                combo.configure(values=labels)
            except tk.TclError:
                pass
            name = self.name_var[side].get().strip().lower()
            form = self.form_var[side].get().strip().lower()
            match = ""
            for label in labels:
                item = lookup[label.lower()]
                if item["name"].lower() == name and item["form"].lower() == form:
                    match = label
                    break
            self.saved_char_var[side].set(match)

    def _find_saved_character(self, side):
        label = self.saved_char_var[side].get().strip().lower()
        if not label:
            return None
        _, lookup = self._saved_char_options()
        return lookup.get(label)

    def _apply_character_to_side(self, side, name, form, clips):
        self.name_var[side].set(name)
        self.form_var[side].set(form)
        for role, _ in CLIP_ROLES:
            self.clip_lists[side][role] = list((clips or {}).get(role) or [])
            self._update_clip_summary(side, role)

    def _load_saved_character(self, side):
        item = self._find_saved_character(side)
        if item is None:
            return
        self._apply_character_to_side(side, item["name"], item.get("form", ""), item.get("clips") or {})
        self._refresh_categories_ui()
        self._save_settings()
        self.log("Character %s loaded: %s." % (side, self._saved_char_label(item)), "success")

    def _new_character(self, side):
        self.saved_char_var[side].set("")
        self._apply_character_to_side(side, "", "", {})
        self._refresh_categories_ui()
        self.log("Character %s cleared. Enter the name, version and clips, then click Save." % side)

    def _save_character(self, side):
        name = jg.clean_spaces(self.name_var[side].get())
        if not name:
            entered = simpledialog.askstring("Save character", "Character name:", parent=self.root)
            if not entered or not entered.strip():
                return
            name = jg.clean_spaces(entered)
            self.name_var[side].set(name)
        form = jg.clean_spaces(self.form_var[side].get())
        entry = {
            "name": name,
            "form": form,
            "clips": {role: list(self.clip_lists[side][role]) for role, _ in CLIP_ROLES},
        }
        target = None
        for item in self.saved_characters:
            if item["name"].lower() == name.lower() and item["form"].lower() == form.lower():
                target = item
                break
        if target is None:
            current = self._find_saved_character(side)
            if current is not None:
                target = current  # renamed in place
        if target is not None:
            self.saved_characters[self.saved_characters.index(target)] = entry
        else:
            self.saved_characters.append(entry)
        self.saved_characters.sort(key=lambda c: (c["name"].lower(), c["form"].lower()))
        self._refresh_saved_char_combos()
        self._save_settings()
        filled = sum(1 for role, _ in CLIP_ROLES if entry["clips"][role])
        self.log("Character %s saved: %s (%d clip group(s) filled)." % (side, self._saved_char_label(entry), filled), "success")

    def _delete_character(self, side):
        item = self._find_saved_character(side)
        if item is None:
            messagebox.showinfo("Delete character", "Select a saved character in the dropdown first.")
            return
        label = self._saved_char_label(item)
        if not messagebox.askyesno("Delete character", "Delete the saved character '%s'?\nThe A/B fields and clips stay as they are." % label):
            return
        self.saved_characters.remove(item)
        self.saved_char_var[side].set("")
        self._refresh_saved_char_combos()
        self._save_settings()
        self.log("Deleted saved character: %s." % label)

    def _build_tab_chars(self):
        t = self.tab_chars
        t.columnconfigure(0, weight=1, uniform="chars")
        t.columnconfigure(1, weight=1, uniform="chars")
        swap_bar = ttk.Frame(t)
        swap_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(swap_bar, text="Swap Character A / B", command=self._swap_characters).pack(side="left")
        for col, side in enumerate(("A", "B")):
            title = "Character A (top split)" if side == "A" else "Character B (bottom split)"
            box = ttk.LabelFrame(t, text=title, padding=10)
            box.grid(row=1, column=col, sticky="nsew", padx=(0, 6) if side == "A" else (6, 0))
            box.columnconfigure(0, weight=1)
            ttk.Label(box, text="Saved character").grid(row=0, column=0, sticky="w")
            char_row = ttk.Frame(box)
            char_row.grid(row=1, column=0, sticky="ew", pady=(1, 8))
            char_row.columnconfigure(0, weight=1)
            combo = ttk.Combobox(char_row, textvariable=self.saved_char_var[side], state="readonly", width=22)
            combo.grid(row=0, column=0, sticky="ew")
            combo.bind("<<ComboboxSelected>>", lambda e, s=side: self._load_saved_character(s))
            self.saved_char_combo[side] = combo
            ttk.Button(char_row, text="New", width=5,
                       command=lambda s=side: self._new_character(s)).grid(row=0, column=1, padx=(4, 0))
            ttk.Button(char_row, text="Save", width=5,
                       command=lambda s=side: self._save_character(s)).grid(row=0, column=2, padx=(2, 0))
            ttk.Button(char_row, text="Delete", width=6,
                       command=lambda s=side: self._delete_character(s)).grid(row=0, column=3, padx=(2, 0))
            ttk.Label(box, text="Name").grid(row=2, column=0, sticky="w")
            ttk.Entry(box, textvariable=self.name_var[side]).grid(row=3, column=0, sticky="ew", pady=(1, 8))
            ttk.Label(box, text="Form / Version").grid(row=4, column=0, sticky="w")
            ttk.Entry(box, textvariable=self.form_var[side]).grid(row=5, column=0, sticky="ew", pady=(1, 8))
            phase_row = ttk.Frame(box)
            phase_row.grid(row=6, column=0, sticky="ew", pady=(0, 6))
            ttk.Button(phase_row, text="Swap Split Phase 1 / 2",
                       command=lambda s=side: self._swap_phase_pairs(s, "split1", "split2", "split")).pack(side="left")
            ttk.Button(phase_row, text="Swap Winclips Phase 1 / 2",
                       command=lambda s=side: self._swap_phase_pairs(s, "win1", "win2", "winclips")).pack(side="left", padx=(4, 0))
            for i, (role, label) in enumerate(CLIP_ROLES):
                self._clip_row(box, side, role, label, 7 + i * 2)
        wm_row = ttk.Frame(t)
        wm_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Label(wm_row, text="Intro watermark text").pack(side="left")
        ttk.Entry(wm_row, textvariable=self.watermark_var, width=34).pack(side="left", padx=(6, 0))

    def _build_tab_audio(self):
        t = self.tab_audio
        t.columnconfigure(1, weight=1)
        ttk.Label(t, text="Audio file (MP3 / WAV / FLAC / M4A)").grid(row=0, column=0, sticky="w")
        audio_entry = ttk.Entry(t, textvariable=self.audio_var)
        audio_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self._make_audio_drop_target(audio_entry)
        btns = ttk.Frame(t)
        btns.grid(row=0, column=2, sticky="ew")
        ttk.Button(btns, text="Browse...", command=self._browse_audio).pack(side="left")
        ttk.Button(btns, text="Re-analyze", command=self._reanalyze_audio).pack(side="left", padx=(4, 0))

        ttk.Label(t, textvariable=self.audio_status_var, foreground="#333333").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(4, 6))

        self.canvas = tk.Canvas(t, height=228, bg="#1d2229", highlightthickness=1,
                                highlightbackground="#444444", cursor="crosshair")
        self.canvas.grid(row=2, column=0, columnspan=3, sticky="ew")
        self._make_audio_drop_target(self.canvas)
        ttk.Label(t, text="Drag DROP / OUTRO markers. Click to seek. Drop an audio file here to load it.",
                  foreground="#555555").grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 6))

        transport = ttk.Frame(t)
        transport.grid(row=4, column=0, columnspan=3, sticky="ew")
        self.btn_play = ttk.Button(transport, text="Play", width=8, command=self._toggle_play)
        self.btn_play.pack(side="left")
        ttk.Button(transport, text="Stop", width=8, command=self._stop_playback).pack(side="left", padx=(4, 0))
        self.flasher_canvas = tk.Canvas(transport, width=20, height=20, bg="#000000",
                                        highlightthickness=1, highlightbackground="#888888")
        self.flasher_canvas.pack(side="left", padx=(10, 0))
        ttk.Label(transport, text="Beat flash", foreground="#555555").pack(side="left", padx=(4, 0))
        ttk.Label(transport, textvariable=self.time_var).pack(side="left", padx=(12, 0))
        ttk.Button(transport, text="Add Beat at Playhead", command=self._add_beat_at_playhead).pack(side="left", padx=(16, 0))
        ttk.Button(transport, text="Remove Nearest Beat", command=self._remove_beat_at_playhead).pack(side="left", padx=(4, 0))
        ttk.Button(transport, text="Reset Beat List", command=self._reset_beats_kept).pack(side="left", padx=(4, 0))

        opts = ttk.Frame(t)
        opts.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Label(opts, text="Beat density").pack(side="left")
        density_combo = ttk.Combobox(opts, textvariable=self.density_var, state="readonly", width=16,
                                     values=[bd.DENSITY_LABELS[d] for d in bd.DENSITIES])
        density_combo.pack(side="left", padx=(6, 14))
        density_combo.bind("<<ComboboxSelected>>", lambda e: self._on_density_change())
        ttk.Label(opts, text="Global offset (frames @ 60 fps)").pack(side="left")
        offset_spin = ttk.Spinbox(opts, from_=-600, to=600, increment=1, width=7, textvariable=self.offset_var,
                                  command=self._on_offset_change)
        offset_spin.pack(side="left", padx=(6, 14))
        offset_spin.bind("<FocusOut>", lambda e: self._on_offset_change())
        offset_spin.bind("<Return>", lambda e: self._on_offset_change())

        counter_row = ttk.Frame(t)
        counter_row.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        self.lbl_counter = tk.Label(counter_row, textvariable=self.counter_var, anchor="w",
                                    font=("Segoe UI", 10, "bold"), fg="#333333")
        self.lbl_counter.pack(side="left")
        self.btn_edit_cats = ttk.Button(counter_row, text="Edit Categories", command=lambda: self.notebook.select(self.tab_cats))
        self.btn_edit_cats.pack(side="right")
        self.btn_match_cats = ttk.Button(counter_row, text="Match Categories", command=self._match_categories)
        self.btn_match_cats.pack(side="right", padx=(0, 4))
        self.btn_match = ttk.Button(counter_row, text="Match Subdivision", command=self._match_subdivision)
        self.btn_match.pack(side="right", padx=(0, 4))
        self.btn_fit = ttk.Button(counter_row, text="Fit Outro", command=self._fit_outro)
        self.btn_fit.pack(side="right", padx=(0, 4))

    def _build_tab_cats(self):
        t = self.tab_cats
        t.columnconfigure(0, weight=1)
        t.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(t)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Button(toolbar, text="Add", width=7, command=self._cat_add).pack(side="left")
        ttk.Button(toolbar, text="Rename", width=8, command=self._cat_rename).pack(side="left", padx=(4, 0))
        ttk.Button(toolbar, text="Remove", width=8, command=self._cat_remove).pack(side="left", padx=(4, 0))
        ttk.Button(toolbar, text="Move Up", width=9, command=lambda: self._cat_move(-1)).pack(side="left", padx=(4, 0))
        ttk.Button(toolbar, text="Move Down", width=10, command=lambda: self._cat_move(1)).pack(side="left", padx=(4, 0))
        ttk.Button(toolbar, text="Reset Defaults", command=self._cat_reset).pack(side="left", padx=(12, 0))
        ttk.Button(toolbar, text="Delete Preset", command=self._preset_delete).pack(side="right")
        ttk.Button(toolbar, text="Save Preset", command=self._preset_save).pack(side="right", padx=(4, 0))
        self.preset_combo = ttk.Combobox(toolbar, textvariable=self.preset_var, state="readonly", width=24)
        self.preset_combo.pack(side="right")
        self.preset_combo.bind("<<ComboboxSelected>>", lambda e: self._preset_selected())
        ttk.Label(toolbar, text="Preset").pack(side="right", padx=(12, 4))

        table_frame = ttk.Frame(t)
        table_frame.grid(row=1, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = ("num", "category", "winner", "score", "phase")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse", height=12)
        headings = [("num", "#", 40, "center"), ("category", "Category", 300, "w"),
                    ("winner", "Winner", 150, "center"), ("score", "Running score", 150, "center"),
                    ("phase", "Split phase", 100, "center")]
        for key, text, width, anchor in headings:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=width, anchor=anchor, stretch=(key == "category"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_winner_buttons())
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        win_row = ttk.Frame(t)
        win_row.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Label(win_row, text="Set winner for selected row:").pack(side="left")
        self.btn_win_a = ttk.Button(win_row, text="A", width=22, command=lambda: self._cat_set_winner("A"))
        self.btn_win_a.pack(side="left", padx=(8, 0))
        self.btn_win_b = ttk.Button(win_row, text="B", width=22, command=lambda: self._cat_set_winner("B"))
        self.btn_win_b.pack(side="left", padx=(4, 0))

        bottom = ttk.LabelFrame(t, text="Overall winner and output text", padding=10)
        bottom.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        bottom.columnconfigure(1, weight=1)
        bottom.columnconfigure(3, weight=1)
        tk.Label(bottom, textvariable=self.win_count_var, anchor="w", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))
        ttk.Label(bottom, text="Overall Winner").grid(row=1, column=0, sticky="w")
        self.overall_combo = ttk.Combobox(bottom, textvariable=self.overall_var, state="readonly", width=26,
                                          values=["Auto (category wins)", "Character A", "Character B"])
        self.overall_combo.grid(row=1, column=1, sticky="w", padx=(6, 16))
        self.overall_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_categories_ui())
        ttk.Label(bottom, text="Difficulty tier").grid(row=1, column=2, sticky="w")
        self.difficulty_combo = ttk.Combobox(bottom, textvariable=self.difficulty_var, width=26,
                                             values=DIFFICULTY_TIERS)
        self.difficulty_combo.grid(row=1, column=3, sticky="w", padx=(6, 0))
        self.difficulty_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_categories_ui())
        ttk.Label(bottom, text="Score format").grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.score_order_combo = ttk.Combobox(bottom, textvariable=self.score_order_var, state="readonly", width=36,
                                              values=list(SCORE_ORDER_LABELS.values()))
        self.score_order_combo.grid(row=2, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=(8, 0))
        self.score_order_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_categories_ui())
        self._refresh_categories_ui()

    def _build_bottom_bar(self):
        bar = ttk.Frame(self.root, padding=(8, 4, 8, 8))
        bar.pack(fill="both", expand=False)
        row = ttk.Frame(bar)
        row.pack(fill="x")
        self.btn_generate = ttk.Button(row, text="Generate .aep in AE 2020", command=self._on_generate)
        self.btn_generate.pack(side="left", ipady=3)
        self.btn_export = ttk.Button(row, text="Export .jsx Only", command=self._on_export_jsx)
        self.btn_export.pack(side="left", padx=(6, 0), ipady=3)
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(row, textvariable=self.status_var, foreground="#333333").pack(side="left", padx=(12, 0))
        ttk.Button(row, text="Clear Log", command=self._clear_log).pack(side="right")
        ttk.Button(row, text="Version History", command=self._show_version_history).pack(side="right", padx=(0, 6))
        log_frame = ttk.Frame(bar)
        log_frame.pack(fill="both", expand=True, pady=(6, 0))
        self.log_text = tk.Text(log_frame, height=7, wrap="word", state="disabled",
                                font=("Consolas", 9), background="#f7f7f7", relief="solid", borderwidth=1)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.tag_configure("info", foreground="#222222")
        self.log_text.tag_configure("warn", foreground="#9a5b00")
        self.log_text.tag_configure("error", foreground="#b00020")
        self.log_text.tag_configure("success", foreground="#116b2f")

    def _restore_ui_from_settings(self):
        s = self.settings
        saved_ae = str(s.get("ae_exe") or "").strip()
        if not saved_ae or not os.path.isfile(saved_ae):
            detected_ae = default_ae_path()
            if detected_ae:
                saved_ae = detected_ae
        self.ae_exe_var.set(saved_ae)
        self.out_aep_var.set(str(s.get("output_aep") or ""))
        self.overall_var.set(str(s.get("overall_winner_label") or "Auto (category wins)"))
        self.difficulty_var.set(difficulty_label(s.get("difficulty") or "MID DIFFICULTY"))
        self.score_order_var.set(SCORE_ORDER_LABELS.get(str(s.get("score_order") or "a_first"), SCORE_ORDER_LABELS["a_first"]))
        self.audio_var.set(str(s.get("audio_path") or ""))
        self.audio_path = self.audio_var.get().strip()
        self.density_var.set(bd.DENSITY_LABELS.get(str(s.get("density") or "every_2_beats"), bd.DENSITY_LABELS["every_2_beats"]))
        if "offset_frames" in s:
            self.offset_var.set(str(s.get("offset_frames") or 0))
        else:
            try:
                legacy = float(s.get("offset_ms") or 0.0) * OFFSET_FPS / 1000.0
            except Exception:
                legacy = 0.0
            self.offset_var.set(str(int(round(legacy))))
        chars = s.get("characters") or {}
        for side in ("A", "B"):
            self.name_var[side].set(str((chars.get(side) or {}).get("name") or ""))
            self.form_var[side].set(str((chars.get(side) or {}).get("form") or ""))
        self.watermark_var.set(str(s.get("watermark_text") if s.get("watermark_text") is not None else ""))
        saved_info = s.get("audio_info")
        if isinstance(saved_info, dict) and saved_info.get("beats") and saved_info.get("path") == self.audio_path:
            if os.path.isfile(self.audio_path):
                self.audio_info = saved_info
                self.audio_status_var.set(bd.analysis_summary(saved_info) +
                                          " | Drop %.2fs | Outro %.2fs" % (float(saved_info.get("drop", 0.0)), float(saved_info.get("outro", 0.0))))
        self._load_builtin_plan(quiet=True)
        self._refresh_saved_char_combos()
        self._refresh_preset_combo()
        self._auto_name_output()

    def _bind_events(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.name_var["A"].trace_add("write", lambda *a: self._on_character_name_changed())
        self.name_var["B"].trace_add("write", lambda *a: self._on_character_name_changed())
        self.canvas.bind("<Configure>", lambda e: self._draw_waveform())
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.canvas.bind("<Double-Button-1>", self._on_canvas_double)
        self.offset_var.trace_add("write", lambda *a: self._on_offset_change())
        self._make_audio_drop_target(self.tab_audio)

    # ------------------------------------------------------------- persistence
    def _auto_brightness_enabled(self):
        fx = self.settings.get("fx_settings")
        if not isinstance(fx, dict) or "auto_brightness" not in fx:
            return True
        val = fx.get("auto_brightness")
        if isinstance(val, str):
            return val.strip().lower() not in ("0", "false", "no", "off", "")
        return bool(val)

    def _fx_settings(self):
        fx = dict(self.settings.get("fx_settings") or {})
        fx["auto_brightness"] = bool(self.auto_brightness_var.get())
        return fx

    def _save_settings(self):
        data = {
            "ae_exe": self.ae_exe_var.get().strip(),
            "output_aep": self.out_aep_var.get().strip(),
            "characters": {side: {"name": self.name_var[side].get().strip(), "form": self.form_var[side].get().strip()}
                           for side in ("A", "B")},
            "saved_characters": [
                {"name": c["name"], "form": c.get("form", ""),
                 "clips": {role: list((c.get("clips") or {}).get(role) or []) for role, _ in CLIP_ROLES}}
                for c in self.saved_characters
            ],
            "category_presets": [
                {"name": p["name"], "categories": [{"name": x["name"]} for x in (p.get("categories") or [])]}
                for p in self.category_presets
            ],
            "watermark_text": self.watermark_var.get().strip(),
            "clips": self.clip_lists,
            "audio_path": self.audio_var.get().strip(),
            "audio_info": self.audio_info,
            "density": self._density_key(),
            "offset_frames": self._offset_frames(),
            "offset_ms": self._offset_ms(),
            "categories": [dict(c) for c in self.categories],
            "overall_winner_label": self.overall_var.get(),
            "difficulty": self.difficulty_var.get(),
            "score_order": self._score_order_key(),
            "fx_settings": self._fx_settings(),
        }
        try:
            os.makedirs(os.path.dirname(SETTINGS_PATH), exist_ok=True)
            tmp_path = SETTINGS_PATH + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
            os.replace(tmp_path, SETTINGS_PATH)
            self.settings = data
        except Exception as exc:
            self.log("Could not save settings: %s" % exc, "warn")

    def _on_close(self):
        self._closing = True
        try:
            self.player.shutdown()
        except Exception:
            pass
        self._save_settings()
        self.root.destroy()

    # -------------------------------------------------------------------- log
    def log(self, message, tag="info"):
        stamp = time.strftime("%H:%M:%S")
        if not self._closing:
            try:
                self.log_text.configure(state="normal")
                self.log_text.insert("end", "[%s] %s\n" % (stamp, message), tag)
                self.log_text.see("end")
                self.log_text.configure(state="disabled")
            except tk.TclError:
                pass

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _set_status(self, text):
        self.status_var.set(text)

    # ------------------------------------------------------------- edit plan
    def _refresh_builtin_info(self):
        preset = jg.BUILTIN_PRESET
        root = ""
        if isinstance(self.mapping, dict):
            root = str(self.mapping.get("root_comp") or "")
        self.builtin_info_var.set(
            "%s | root comp: %s | %dx%d @ %d fps"
            % (preset["name"], root or "(built-in plan)", preset["width"], preset["height"], preset["fps"]))

    # -------------------------------------------------------------- paths/AE
    def _browse_ae_exe(self):
        path = filedialog.askopenfilename(title="Select AfterFX.exe",
                                          filetypes=[("AfterFX.exe", "AfterFX.exe"), ("Executable", "*.exe"), ("All files", "*.*")])
        if path:
            self.ae_exe_var.set(os.path.normpath(path))

    def _browse_out_aep(self):
        initial = self.out_aep_var.get().strip()
        initial_dir = os.path.dirname(initial) if initial else paths.default_output_dir()
        path = filedialog.asksaveasfilename(title="Save new .aep as", defaultextension=".aep",
                                            initialdir=initial_dir or paths.default_output_dir(),
                                            filetypes=[("After Effects project", "*.aep")])
        if path:
            self.out_aep_var.set(os.path.normpath(path))

    def _auto_name_output(self):
        """Keep the Output .aep name matched to the character names."""
        out = self.out_aep_var.get().strip()
        folder = os.path.dirname(out) if out else ""
        if not folder or not os.path.isdir(folder):
            folder = paths.default_output_dir()
        a = re.sub(r"[^A-Za-z0-9]+", "_", self.name_var["A"].get().strip()).strip("_") or "CharA"
        b = re.sub(r"[^A-Za-z0-9]+", "_", self.name_var["B"].get().strip()).strip("_") or "CharB"
        candidate = os.path.join(folder, "%s_vs_%s.aep" % (a, b))
        try:
            candidate = unique_output_path(candidate)
        except Exception:
            pass
        self.out_aep_var.set(candidate)

    def _on_character_name_changed(self):
        self._refresh_categories_ui()
        self._auto_name_output()

    # ---------------------------------------------------------------- clips
    def _update_clip_summary(self, side, role):
        files = self.clip_lists[side][role]
        if not files:
            self.clip_summary_var[(side, role)].set("0 clips")
            return
        first = os.path.basename(files[0])
        suffix = "" if len(files) == 1 else " (+%d more)" % (len(files) - 1)
        self.clip_summary_var[(side, role)].set("%d clips | %s%s" % (len(files), shorten_path(first, 46), suffix))

    def _set_clips(self, side, role, files):
        existing = self.clip_lists[side][role]
        seen = {os.path.normcase(os.path.abspath(p)) for p in existing}
        added = 0
        for path in files:
            path = os.path.normpath(path)
            key = os.path.normcase(os.path.abspath(path))
            if key not in seen:
                seen.add(key)
                existing.append(path)
                added += 1
        self._update_clip_summary(side, role)
        if added:
            self.log("Character %s / %s: added %d clip(s), total %d." % (side, role, added, len(existing)))

    def _add_clip_files(self, side, role):
        files = filedialog.askopenfilenames(
            title="Select clips for Character %s - %s" % (side, role),
            filetypes=[("Video files", "*.mp4 *.mov *.m4v *.mkv *.avi *.webm *.wmv *.mpg *.mpeg"), ("All files", "*.*")])
        if files:
            self._set_clips(side, role, list(files))

    def _add_clip_folder(self, side, role):
        folder = filedialog.askdirectory(title="Select clip folder for Character %s - %s" % (side, role))
        if not folder:
            return
        files = list_videos_in_folder(folder)
        if not files:
            messagebox.showinfo("Add Folder", "No video files were found in that folder.")
            return
        self._set_clips(side, role, files)

    def _make_clip_drop_target(self, widget, side, role):
        if not self.dnd_enabled:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", lambda event, s=side, r=role: self._on_clip_drop(event, s, r))
        except Exception as exc:
            self.log("Drag and drop could not be enabled: %s" % exc, "warn")

    def _on_clip_drop(self, event, side, role):
        action = getattr(event, "action", "") or "copy"
        try:
            raw = self.root.tk.splitlist(event.data)
        except Exception:
            raw = [str(event.data)]
        files = []
        for item in raw:
            path = str(item).strip()
            if not path:
                continue
            if os.path.isdir(path):
                files.extend(list_videos_in_folder(path))
            elif os.path.splitext(path)[1].lower() in VIDEO_EXTS:
                files.append(os.path.normpath(path))
        if files:
            self._set_clips(side, role, files)
        else:
            self.log("Drop on Character %s / %s: no video files found." % (side, role), "warn")
        return action

    def _clear_clips(self, side, role):
        self.clip_lists[side][role] = []
        self._update_clip_summary(side, role)

    def _swap_phase_pairs(self, side, role1, role2, kind_label):
        """Swap the Phase 1 and Phase 2 clip lists of one character."""
        self.clip_lists[side][role1], self.clip_lists[side][role2] = (
            self.clip_lists[side][role2], self.clip_lists[side][role1])
        self._update_clip_summary(side, role1)
        self._update_clip_summary(side, role2)
        self._save_settings()
        self.log("Character %s: swapped Phase 1 and Phase 2 %s clips." % (side, kind_label), "success")

    def _swap_characters(self):
        """Swap Character A and B: names, forms, clips, and A/B winners."""
        for var_map in (self.name_var, self.form_var):
            a_val, b_val = var_map["A"].get(), var_map["B"].get()
            var_map["A"].set(b_val)
            var_map["B"].set(a_val)
        self.clip_lists["A"], self.clip_lists["B"] = self.clip_lists["B"], self.clip_lists["A"]
        for side in ("A", "B"):
            for role, _ in CLIP_ROLES:
                self._update_clip_summary(side, role)
        flip = {"A": "B", "B": "A"}
        for cat in self.categories:
            cat["winner"] = flip.get(cat["winner"], "A")
        current = self.overall_var.get()
        if current.startswith("Character A"):
            self.overall_var.set("Character B")
        elif current.startswith("Character B"):
            self.overall_var.set("Character A")
        self._refresh_saved_char_combos()
        self._refresh_categories_ui()
        self._save_settings()
        self.log("Swapped Character A and Character B (names, forms, clips, category winners).", "success")

    # ---------------------------------------------------------------- audio
    def _audio_duration(self):
        if self.audio_info:
            return float(self.audio_info.get("duration") or 0.0)
        return 0.0

    def _browse_audio(self):
        path = filedialog.askopenfilename(title="Select audio (MP3 / WAV)",
                                          filetypes=[("Audio files", "*.mp3 *.wav *.flac *.m4a *.ogg *.aac"), ("All files", "*.*")])
        if path:
            self.audio_var.set(os.path.normpath(path))
            self._start_audio_analysis(os.path.normpath(path))

    def _make_audio_drop_target(self, widget):
        if not self.dnd_enabled:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_audio_drop)
        except Exception as exc:
            self.log("Drag and drop could not be enabled for audio: %s" % exc, "warn")

    def _on_audio_drop(self, event):
        action = getattr(event, "action", "") or "copy"
        try:
            raw = self.root.tk.splitlist(event.data)
        except Exception:
            raw = [str(event.data)]
        for item in raw:
            path = str(item).strip()
            if not path or os.path.isdir(path):
                continue
            if os.path.splitext(path)[1].lower() in AUDIO_EXTS and os.path.isfile(path):
                path = os.path.normpath(path)
                self.audio_var.set(path)
                self._start_audio_analysis(path)
                return action
        self.log("Drop an audio file (MP3 / WAV / FLAC / M4A / OGG / AAC) here.", "warn")
        return action

    def _reanalyze_audio(self):
        path = self.audio_var.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showerror("Audio", "Select an existing audio file first.")
            return
        self._start_audio_analysis(os.path.normpath(path))

    def _start_audio_analysis(self, path):
        if not os.path.isfile(path):
            messagebox.showerror("Audio", "Audio file not found:\n%s" % path)
            return
        self._stop_playback()
        self._audio_token += 1
        token = self._audio_token
        self.audio_info = None
        self.audio_path = path
        self.playhead_time = 0.0
        self.audio_status_var.set("Analyzing audio...")
        self._analyzing = True
        self._update_counter()
        self._draw_waveform()
        self._set_status("Analyzing audio...")
        self.log("Analyzing audio: %s" % path)
        threading.Thread(target=self._analyze_worker, args=(token, path), daemon=True).start()

    def _analyze_worker(self, token, path):
        try:
            info = bd.analyze_audio(path)
        except Exception as exc:
            if token == self._audio_token:
                self.ui_queue.put(lambda e=exc, t=token: self._on_analysis_done(t, None, str(e), None))
            return
        player_err = None
        if token == self._audio_token:
            try:
                self.player.load(path)
            except Exception as exc:
                player_err = str(exc)
        if token == self._audio_token:
            self.ui_queue.put(lambda: self._on_analysis_done(token, info, None, player_err))

    def _on_analysis_done(self, token, info, error, player_err):
        if token != self._audio_token:
            return
        self._analyzing = False
        if error:
            self.audio_status_var.set("Analysis failed: %s" % error)
            self._set_status("Audio analysis failed.")
            self.log("Audio analysis failed: %s" % error, "error")
            messagebox.showerror("Audio analysis failed", error)
            return
        self.audio_info = info
        try:
            self.raw_audio_info = json.loads(json.dumps(info))
        except Exception:
            self.raw_audio_info = None
        self.audio_path = info.get("path") or self.audio_var.get().strip()
        self.audio_status_var.set(
            "%.2f BPM | %.2f s | %d beats | Drop %.2fs | Outro %.2fs%s" % (
                float(info["bpm"]), float(info["duration"]), len(info["beats"]),
                float(info["drop"]), float(info["outro"]),
                " | BEAT FALLBACK" if info.get("beat_fallback") else ""))
        self._set_status("Audio analyzed.")
        self.log("Audio analyzed: " + bd.analysis_summary(info) +
                 " | Drop %.2fs | Outro %.2fs" % (float(info["drop"]), float(info["outro"])), "success")
        if info.get("beat_method"):
            self.log("Beat detection: %s (tempo estimate %.1f BPM)." %
                     (info["beat_method"], float(info.get("tempo_prior") or 0.0)))
        if info.get("beat_fallback"):
            self.log("Beat tracker fell back to a fixed tempo grid. Check the markers and add/remove beats if needed.", "warn")
        if player_err:
            self.log("Audio preview unavailable: %s" % player_err, "warn")
        self._refresh_audio_ui()
        self._save_settings()

    def _audio_ready(self):
        return bool(self.audio_info and not self._analyzing)

    def _beats(self):
        if not self.audio_info:
            return []
        return [float(b) for b in self.audio_info.get("beats") or []]

    def _density_key(self):
        return bd.DENSITY_BY_LABEL.get(self.density_var.get(), "every_2_beats")

    def _drop_snap_candidates(self, beats, dur):
        """Snap points for the DROP marker: raw beats, plus half-beat
        midpoints between them when Half-Beats density is selected."""
        candidates = list(beats)
        if self._density_key() == "half_beats":
            for a, b in zip(beats, beats[1:]):
                candidates.append((a + b) * 0.5)
        return [c for c in candidates if 0.0 <= c <= dur]

    def _offset_frames(self):
        try:
            value = float(str(self.offset_var.get()).strip() or 0.0)
        except Exception:
            value = 0.0
        value = max(-600.0, min(600.0, value))
        return round(value, 4)

    def _offset_ms(self):
        # Offset is entered in frames on a 60 fps timeline (1 frame = 16.7 ms).
        return self._offset_frames() * 1000.0 / OFFSET_FPS

    def _score_order_key(self):
        for key, label in SCORE_ORDER_LABELS.items():
            if label == self.score_order_var.get():
                return key
        return "a_first"

    def _effective_timing(self):
        """Return (beats, drop, outro, duration) with global offset applied."""
        info = self.audio_info
        if not info:
            return [], 0.0, 0.0, 0.0
        duration = float(info.get("duration") or 0.0)
        offset = self._offset_ms() / 1000.0
        drop = min(max(float(info.get("drop") or 0.0) + offset, 0.0), duration)
        outro = min(max(float(info.get("outro") or 0.0) + offset, 0.0), duration)
        raw_beats = sorted(min(max(float(b) + offset, 0.0), duration) for b in (info.get("beats") or []))
        beats = []
        for b in raw_beats:
            if not beats or abs(b - beats[-1]) > 1e-4:
                beats.append(b)
        return beats, drop, outro, duration

    def _grid_tol(self):
        fps = float((self.mapping or {}).get("comp_info", {}).get("fps") or 0.0)
        return (0.51 / fps) if fps > 0 else 0.02

    def _preview_fps(self):
        fps = float((self.mapping or {}).get("comp_info", {}).get("fps") or 0.0)
        return fps if fps > 0 else OFFSET_FPS

    def _preview_plan(self):
        """Beat grid with the same offset and frame snapping that AE gets."""
        plan = self._plan_counts()
        if not plan:
            return None
        fps = self._preview_fps()
        drop_f = int(round(plan["drop"] * fps))
        outro_f = int(round(plan["outro"] * fps))
        grid_f = [int(round(g * fps)) for g in plan["grid"]]
        bounds_f = [int(round(b * fps)) for b in plan["bounds"]]
        if bounds_f:
            bounds_f[0] = drop_f
            bounds_f[-1] = outro_f
        plan = dict(plan)
        plan.update({"fps": fps, "drop_f": drop_f, "outro_f": outro_f,
                     "grid_f": grid_f, "bounds_f": bounds_f})
        return plan

    def _plan_counts(self):
        if not self._audio_ready():
            return None
        beats, drop, outro, duration = self._effective_timing()
        density = self._density_key()
        grid = bd.derive_beat_grid(beats, density, drop, duration)
        bounds = bd.grid_between(grid, drop, outro)
        slots = max(0, len(bounds) - 1) if bounds else 0
        tol = self._grid_tol()
        on_grid = bool(grid) and bd.is_on_grid(outro, grid, tol=tol) and abs((bounds[-1] if bounds else -1) - outro) <= tol
        return {"beats": beats, "drop": drop, "outro": outro, "duration": duration, "grid": grid,
                "bounds": bounds, "slots": slots, "on_grid": on_grid, "required": 2 * len(self.categories),
                "density": density}

    def _update_counter(self):
        plan = self._plan_counts()
        if not plan:
            self.counter_var.set("Load audio to count beat slots.")
            self.lbl_counter.configure(fg="#333333")
            return
        required = plan["required"]
        slots = plan["slots"]
        text = "%d categories need %d slots | %d beat slots detected" % (len(self.categories), required, slots)
        if not plan["on_grid"]:
            text += " | OUTRO OFF BEAT"
            self.lbl_counter.configure(fg="#b00020")
        elif slots == required:
            text += " | OK"
            self.lbl_counter.configure(fg="#116b2f")
        else:
            text += " | MISMATCH"
            self.lbl_counter.configure(fg="#b00020")
        self.counter_var.set(text)

    def _on_density_change(self):
        self._refresh_audio_ui()
        self._save_settings()

    def _on_offset_change(self):
        self._update_counter()
        self._draw_waveform()

    def _fit_outro(self):
        plan = self._plan_counts()
        if not plan:
            messagebox.showinfo("Fit Outro", "Load audio first.")
            return
        target = bd.fit_outro_to_count(plan["required"], plan["grid"], plan["drop"], plan["duration"])
        if target is None:
            messagebox.showwarning("Fit Outro", "The track does not have enough beat slots for %d categories (%d slots needed). "
                                   "Change Beat density or remove categories." % (len(self.categories), plan["required"]))
            self.log("Fit Outro: not enough beat slots for %d categories." % len(self.categories), "warn")
            return
        offset = self._offset_ms() / 1000.0
        raw_outro = target - offset
        raw_outro = min(max(raw_outro, float(self.audio_info["drop"]) + 0.05), float(self.audio_info["duration"]))
        self.audio_info["outro"] = round(raw_outro, 6)
        self.log("Fit Outro: moved Outro to %.3fs for %d slots." % (target, plan["required"]), "success")
        self._refresh_audio_ui()
        self._save_settings()

    def _match_categories(self):
        """Set the category count to beat slots / 2 (one split + one win slot)."""
        plan = self._plan_counts()
        if not plan:
            messagebox.showinfo("Match Categories", "Load audio first.")
            return
        slots = int(plan["slots"])
        if slots <= 0:
            messagebox.showinfo("Match Categories", "No beat slots were detected between Drop and Outro.")
            return
        target = slots // 2
        if target < 1:
            messagebox.showinfo("Match Categories", "Not enough beat slots for a category (need at least 2 slots).")
            return
        odd = bool(slots % 2)
        if len(self.categories) == target and not odd:
            self.log("Categories already match the beat slots: %d categories = %d slots." % (target, slots), "success")
            return
        if len(self.categories) > target:
            self.categories = self.categories[:target]
        else:
            existing = {c["name"].lower() for c in self.categories}
            n = len(self.categories) + 1
            while len(self.categories) < target:
                name = "Category %d" % n
                while name.lower() in existing:
                    n += 1
                    name = "Category %d" % n
                existing.add(name.lower())
                self.categories.append({"name": name, "winner": "A"})
                n += 1
        self._refresh_categories_ui()
        self._save_settings()
        self.log("Matched categories to beat slots: %d categories for %d beat slots" % (target, slots)
                 + (" (%d slot is odd; it stays unused)." % slots if odd else "."),
                 "success" if not odd else "warn")

    def _match_subdivision(self):
        plan = self._plan_counts()
        if not plan:
            messagebox.showinfo("Match Subdivision", "Load audio first.")
            return
        required = plan["required"]
        order = [plan["density"]] + [d for d in ("every_2_beats", "every_beat", "half_beats") if d != plan["density"]]
        for density in order:
            grid = bd.derive_beat_grid(plan["beats"], density, plan["drop"], plan["duration"])
            slots = bd.count_slots(grid, plan["drop"], plan["outro"])
            if slots == required and bd.is_on_grid(plan["outro"], grid, tol=self._grid_tol()):
                self.density_var.set(bd.DENSITY_LABELS[density])
                self.log("Match Subdivision: selected %s (%d slots)." % (bd.DENSITY_LABELS[density], slots), "success")
                self._refresh_audio_ui()
                self._save_settings()
                return
        messagebox.showinfo("Match Subdivision",
                            "No subdivision gives exactly %d slots with the current Drop/Outro. "
                            "Use Fit Outro or drag the Outro marker." % required)
        self.log("Match Subdivision: no density matches %d slots." % required, "warn")

    # -------------------------------------------------------------- playback
    def _toggle_play(self):
        if not self._audio_ready():
            return
        if self.player.is_playing():
            self.player.pause()
            self.btn_play.configure(text="Play")
            return
        path = self.audio_path or self.audio_var.get().strip()
        try:
            if not self.player.has_audio():
                self._set_status("Loading audio preview...")
                self.player.load(path)
            if self.playhead_time >= self._audio_duration() - 0.02:
                self.playhead_time = 0.0
            self.player.play(self.playhead_time)
            self.btn_play.configure(text="Pause")
            self._set_status("Playing preview...")
        except Exception as exc:
            self.log("Audio preview unavailable: %s" % exc, "warn")
            self._set_status("Preview unavailable (no output device or missing sounddevice).")

    def _stop_playback(self):
        try:
            self.player.stop()
        except Exception:
            pass
        self.playhead_time = 0.0
        try:
            self.btn_play.configure(text="Play")
        except Exception:
            pass
        self._draw_waveform()

    def _tick_playback(self):
        if self._closing:
            return
        if self.player.is_playing():
            t = self.player.get_time()
            self.playhead_time = t
            self._position_playhead_line()
            self._update_time_label()
        elif self.btn_play.cget("text") == "Pause":
            self.btn_play.configure(text="Play")
            self._update_time_label()
        self._update_beat_flasher()
        self.root.after(16, self._tick_playback)

    def _update_time_label(self):
        dur = self._audio_duration()
        t = max(0.0, self.playhead_time)
        self.time_var.set("%02d:%05.2f / %02d:%05.2f" % (int(t // 60), t % 60, int(dur // 60), dur % 60))

    def _canvas_time_bounds(self):
        width = max(200, self.canvas.winfo_width())
        left, right, top, bottom = self._canvas_geom
        return left, max(left + 10, width - right), top, max(top + 20, int(self.canvas.winfo_height()) - bottom)

    def _time_to_x(self, t):
        dur = self._audio_duration()
        left, right, _, _ = self._canvas_time_bounds()
        if dur <= 0:
            return left
        return left + (min(max(t, 0.0), dur) / dur) * (right - left)

    def _x_to_time(self, x):
        dur = self._audio_duration()
        left, right, _, _ = self._canvas_time_bounds()
        if dur <= 0 or right <= left:
            return 0.0
        return min(max((x - left) / float(right - left), 0.0), 1.0) * dur

    # -------------------------------------------------------------- waveform
    def _draw_waveform(self):
        if not hasattr(self, "canvas"):
            return
        c = self.canvas
        try:
            c.delete("all")
        except tk.TclError:
            return
        self._playhead_item = None
        width = max(200, c.winfo_width())
        height = max(120, c.winfo_height())
        left, right, top, bottom = 14, max(24, width - 14), 24, max(44, height - 24)
        c.create_rectangle(left, top, right, bottom, outline="#39424d", fill="#151a20")
        if not self.audio_info:
            c.create_text(width // 2, height // 2, text="Load an audio file to detect beats",
                          fill="#9aa5b1", font=("Segoe UI", 10))
            return
        dur = self._audio_duration()
        mid = (top + bottom) / 2.0
        half = (bottom - top) * 0.44
        peaks = self.audio_info.get("waveform") or []
        if peaks and dur > 0:
            n = len(peaks)
            top_pts, bot_pts = [], []
            for i, val in enumerate(peaks):
                x = left + (i / float(max(1, n - 1))) * (right - left)
                y = half * max(0.0, min(1.0, float(val)))
                top_pts.extend((x, mid - y))
            # Add the bottom half right to left as coordinate pairs. A flat
            # bot_pts.reverse() would also swap X and Y and draw a diagonal.
            for i in range(n - 1, -1, -1):
                x = left + (i / float(max(1, n - 1))) * (right - left)
                y = half * max(0.0, min(1.0, float(peaks[i])))
                bot_pts.extend((x, mid + y))
            try:
                c.create_polygon(*(top_pts + bot_pts), fill="#334e68", outline="")
            except tk.TclError:
                pass

        raw_beats = self._beats()
        plan = self._preview_plan()

        # Raw beat ticks along the bottom (audio beat positions, without offset).
        for b in raw_beats:
            x = self._time_to_x(b)
            c.create_line(x, bottom - 14, x, bottom, fill="#7b8794", width=1)

        if plan:
            fps = plan["fps"]
            drop_t = plan["drop_f"] / fps
            outro_t = plan["outro_f"] / fps
            # Cut grid exactly as AE builds it: offset applied and frame snapped.
            for gf in plan["grid_f"]:
                x = self._time_to_x(gf / fps)
                c.create_line(x, top, x, bottom, fill="#3f6f8f", width=1, dash=(2, 4))
        else:
            drop_t = float(self.audio_info.get("drop") or 0.0)
            outro_t = float(self.audio_info.get("outro") or 0.0)

        for label, value, color in (("DROP", drop_t, "#37d67a"), ("OUTRO", outro_t, "#ff9f43")):
            x = self._time_to_x(value)
            c.create_line(x, top, x, bottom, fill=color, width=2)
            anchor = "nw" if x < right - 90 else "ne"
            tx = x + 4 if anchor == "nw" else x - 4
            c.create_text(tx, top + 4, text="%s %.2fs" % (label, value), fill=color, anchor=anchor,
                          font=("Segoe UI", 9, "bold"))
        # Playhead.
        px = self._time_to_x(self.playhead_time)
        self._playhead_item = c.create_line(px, top, px, bottom, fill="#ffffff", width=1)
        self._update_time_label()
        self._update_beat_flasher()

    def _update_beat_flasher(self):
        """Black/white square that toggles on every active beat marker.
        It uses the effective timing (beat grid + global offset + density),
        so nudging the offset or subdivision changes the flash at once."""
        canvas = self.flasher_canvas
        if canvas is None:
            return
        state = None
        plan = self._preview_plan()
        if plan:
            fps = plan["fps"]
            bounds_f = plan["bounds_f"]
            frame = self.playhead_time * fps + 1e-6
            if len(bounds_f) >= 2 and frame >= bounds_f[0] and frame < bounds_f[-1]:
                idx = 0
                for i in range(len(bounds_f) - 1):
                    if bounds_f[i] <= frame:
                        idx = i
                    else:
                        break
                state = idx
        color = "#ffffff" if (isinstance(state, int) and state >= 0 and state % 2 == 0) else "#000000"
        if state != self._flasher_parity:
            self._flasher_parity = state
            try:
                canvas.configure(bg=color)
            except tk.TclError:
                pass

    def _position_playhead_line(self):
        if not self.audio_info:
            return
        if self._playhead_item is not None:
            try:
                _, _, top, bottom = self._canvas_time_bounds()
                x = self._time_to_x(self.playhead_time)
                self.canvas.coords(self._playhead_item, x, top, x, bottom)
                return
            except tk.TclError:
                return
        self._draw_waveform()

    def _marker_hit(self, x):
        if not self._audio_info_ready():
            return None
        plan = self._preview_plan()
        if not plan:
            return None
        drop_x = self._time_to_x(plan["drop_f"] / plan["fps"])
        outro_x = self._time_to_x(plan["outro_f"] / plan["fps"])
        d_drop, d_outro = abs(x - drop_x), abs(x - outro_x)
        if min(d_drop, d_outro) > 9:
            return None
        if d_drop <= d_outro:
            return "drop" if d_drop <= 9 else "outro"
        return "outro" if d_outro <= 9 else "drop"

    def _audio_info_ready(self):
        return bool(self.audio_info and not self._analyzing)

    def _on_canvas_press(self, event):
        if not self._audio_info_ready():
            return
        hit = self._marker_hit(event.x)
        if hit:
            self._drag_marker = hit
            self.canvas.configure(cursor="sb_h_double_arrow")
            return
        t = self._x_to_time(event.x)
        self.playhead_time = t
        if self.player.has_audio():
            self.player.seek(t)
            if self.player.is_playing():
                self.player.play(t)
        self._draw_waveform()

    def _on_canvas_drag(self, event):
        if not self._drag_marker or not self._audio_info_ready():
            return
        # Markers are shown at their effective (offset) position, so remove
        # the offset to edit the raw marker time.
        t = self._x_to_time(event.x) - self._offset_ms() / 1000.0
        dur = self._audio_duration()
        if self._drag_marker == "drop":
            beats = self._drop_snap_candidates(self._beats(), dur)
            snapped = bd.snap_to_grid(t, beats, max_distance=dur)
            if snapped is None:
                snapped = round(t, 3)
            outro = float(self.audio_info.get("outro") or dur)
            snapped = min(snapped, max(0.0, outro - 0.05))
            self.audio_info["drop"] = round(snapped, 6)
        else:
            drop = float(self.audio_info.get("drop") or 0.0)
            grid = bd.derive_beat_grid(self._beats(), self._density_key(), drop, dur)
            candidates = [g for g in grid if g > drop + 0.04]
            snapped = bd.snap_to_grid(t, candidates, max_distance=dur) if candidates else None
            if snapped is None:
                snapped = round(min(max(t, drop + 0.05), dur), 3)
            self.audio_info["outro"] = round(snapped, 6)
        self._update_counter()
        self._draw_waveform()

    def _on_canvas_release(self, event):
        if self._drag_marker:
            self._drag_marker = None
            self.canvas.configure(cursor="crosshair")
            self._refresh_audio_ui()
            self._save_settings()

    def _on_canvas_double(self, event):
        if not self._audio_info_ready():
            return
        info = self.audio_info
        dur = self._audio_duration()
        t = self._x_to_time(event.x)
        beats = self._beats()
        nearest = min(beats, key=lambda b: abs(b - t)) if beats else None
        if nearest is not None and abs(self._time_to_x(nearest) - event.x) <= 7:
            if len(beats) <= 2:
                self.log("Keep at least two beat markers.", "warn")
                return
            beats.remove(nearest)
            info["beats"] = sorted(beats)
            self.log("Removed beat at %.3fs." % nearest)
        else:
            if not (0.0 < t < dur):
                return
            if any(abs(b - t) < 0.02 for b in beats):
                return
            beats.append(round(t, 4))
            info["beats"] = sorted(beats)
            self.log("Added beat at %.3fs." % t)
        drop = float(info.get("drop") or 0.0)
        outro = float(info.get("outro") or 0.0)
        info["drop"] = min(max(drop, 0.0), dur)
        info["outro"] = min(max(outro, info["drop"] + 0.05), dur)
        self._refresh_audio_ui()
        self._save_settings()

    def _add_beat_at_playhead(self):
        if not self._audio_info_ready():
            return
        t = round(max(0.0, min(self.playhead_time, self._audio_duration())), 4)
        beats = self._beats()
        if any(abs(b - t) < 0.02 for b in beats):
            self.log("A beat marker already exists at %.3fs." % t, "warn")
            return
        beats.append(t)
        self.audio_info["beats"] = sorted(beats)
        self.log("Added beat at playhead %.3fs." % t)
        self._refresh_audio_ui()
        self._save_settings()

    def _remove_beat_at_playhead(self):
        if not self._audio_info_ready():
            return
        beats = self._beats()
        nearest = min(beats, key=lambda b: abs(b - self.playhead_time)) if beats else None
        if nearest is None or abs(nearest - self.playhead_time) > 0.15:
            self.log("No beat marker is near the playhead.", "warn")
            return
        if len(beats) <= 2:
            self.log("Keep at least two beat markers.", "warn")
            return
        beats.remove(nearest)
        self.audio_info["beats"] = sorted(beats)
        self.log("Removed beat at %.3fs." % nearest)
        self._refresh_audio_ui()
        self._save_settings()

    def _reset_beats_kept(self):
        if not self.audio_info:
            return
        if not self.raw_audio_info:
            self.log("No automatic beat list is cached. Use Re-analyze to restore it.", "warn")
            return
        for key in ("beats", "drop", "outro", "duration", "bpm"):
            if key in self.raw_audio_info:
                self.audio_info[key] = json.loads(json.dumps(self.raw_audio_info[key]))
        self.log("Reset beat list, Drop, and Outro to the automatic analysis.", "success")
        self._refresh_audio_ui()
        self._save_settings()

    def _refresh_audio_ui(self):
        self._update_counter()
        self._draw_waveform()
        self._update_time_label()

    # ------------------------------------------------------------ categories
    def _cat_display_name(self, side):
        name = self.name_var[side].get().strip()
        return name.upper() if name else ("CHAR A" if side == "A" else "CHAR B")

    def _winner_text(self, winner):
        if winner == "B":
            return self._cat_display_name("B")
        return self._cat_display_name("A")

    def _selected_category_index(self):
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            idx = int(sel[0])
            return idx if 0 <= idx < len(self.categories) else None
        except Exception:
            return None

    def _refresh_categories_ui(self):
        if not hasattr(self, "tree") or self._updating_ui:
            return
        self._updating_ui = True
        try:
            selected = self._selected_category_index()
            for item in self.tree.get_children():
                self.tree.delete(item)
            order = self._score_order_key()
            try:
                scores = jg.compute_scores(self.categories, order)
                cats = scores["categories"]
            except Exception:
                scores = None
                cats = [{"display_name": c["name"].upper(), "winner": c["winner"], "score_text": "-"} for c in self.categories]
            phase_ratio = float((self.mapping or {}).get("phase_ratio", 0.5))
            for i, cat in enumerate(cats):
                phase = jg._phase_for_category(i, len(cats), phase_ratio) + 1
                self.tree.insert("", "end", iid=str(i), values=(
                    "%d" % (i + 1), self.categories[i]["name"], self._winner_text(self.categories[i]["winner"]),
                    cat["score_text"], "Phase %d" % phase))
            if selected is not None and 0 <= selected < len(self.categories):
                self.tree.selection_set(str(selected))
                self.tree.see(str(selected))

            # Winner buttons use current character names.
            if self.btn_win_a is not None:
                self.btn_win_a.configure(text="A: %s" % self._cat_display_name("A"))
                self.btn_win_b.configure(text="B: %s" % self._cat_display_name("B"))

            # Overall winner labels and tally.
            a_name, b_name = self._cat_display_name("A"), self._cat_display_name("B")
            current = self.overall_var.get()
            auto_label = "Auto (category wins)"
            self.overall_combo.configure(values=[auto_label, "Character A", "Character B"])
            if current.startswith("Character A"):
                self.overall_var.set("Character A")
            elif current.startswith("Character B"):
                self.overall_var.set("Character B")
            else:
                self.overall_var.set(auto_label)
            if scores:
                a_txt = "%d" % scores["wins_a"]
                b_txt = "%d" % scores["wins_b"]
                auto_side = scores["auto_winner"]
                if auto_side:
                    auto_txt = "%s (%s)" % (a_name if auto_side == "A" else b_name, "A" if auto_side == "A" else "B")
                else:
                    auto_txt = "tied - pick an override"
                self.win_count_var.set("Category wins: %s %s - %s %s | Auto winner: %s" % (
                    a_name, a_txt, b_txt, b_name, auto_txt))
            else:
                self.win_count_var.set("Category wins: -")
            self._update_counter()
        finally:
            self._updating_ui = False
        self._update_winner_buttons()

    def _update_winner_buttons(self):
        if self.btn_win_a is None:
            return
        self.btn_win_a.configure(text="A: %s" % self._cat_display_name("A"))
        self.btn_win_b.configure(text="B: %s" % self._cat_display_name("B"))

    def _cat_set_winner(self, winner):
        idx = self._selected_category_index()
        if idx is None:
            messagebox.showinfo("Categories", "Select a category row first.")
            return
        self.categories[idx]["winner"] = "B" if winner == "B" else "A"
        self._refresh_categories_ui()

    def _cat_add(self):
        name = simpledialog.askstring("Add Category", "Category name:", parent=self.root)
        if name and name.strip():
            self.categories.append({"name": jg.clean_spaces(name), "winner": "A"})
            self._refresh_categories_ui()
            idx = len(self.categories) - 1
            self.tree.selection_set(str(idx))
            self.tree.see(str(idx))
            self._save_settings()

    def _cat_rename(self):
        idx = self._selected_category_index()
        if idx is None:
            messagebox.showinfo("Categories", "Select a category row first.")
            return
        name = simpledialog.askstring("Rename Category", "Category name:", initialvalue=self.categories[idx]["name"],
                                      parent=self.root)
        if name and name.strip():
            self.categories[idx]["name"] = jg.clean_spaces(name)
            self._refresh_categories_ui()
            self._save_settings()

    def _cat_remove(self):
        idx = self._selected_category_index()
        if idx is None:
            messagebox.showinfo("Categories", "Select a category row first.")
            return
        if len(self.categories) <= 1:
            messagebox.showwarning("Categories", "Keep at least one category.")
            return
        del self.categories[idx]
        self._refresh_categories_ui()
        self._save_settings()

    def _cat_move(self, delta):
        idx = self._selected_category_index()
        if idx is None:
            return
        other = idx + delta
        if not (0 <= other < len(self.categories)):
            return
        self.categories[idx], self.categories[other] = self.categories[other], self.categories[idx]
        self._refresh_categories_ui()
        self.tree.selection_set(str(other))
        self.tree.see(str(other))
        self._save_settings()

    def _cat_reset(self):
        if not messagebox.askyesno("Reset Categories", "Replace the category list with the 16 default categories?"):
            return
        self.categories = [{"name": n, "winner": "A"} for n in DEFAULT_CATEGORIES]
        self._refresh_categories_ui()
        self._save_settings()

    def _on_tree_double_click(self, event):
        row = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not row:
            return
        idx = int(row)
        if col == "#3":
            self.tree.selection_set(row)
            cur = self.categories[idx]["winner"]
            self.categories[idx]["winner"] = WINNER_CYCLE.get(cur, "A")
            self._refresh_categories_ui()
            self._save_settings()
        elif col == "#2":
            self.tree.selection_set(row)
            self._cat_rename()

    def _overall_key(self):
        value = self.overall_var.get()
        if value.startswith("Character A"):
            return "A"
        if value.startswith("Character B"):
            return "B"
        return "auto"

    # ---------------------------------------------------- category presets
    def _refresh_preset_combo(self):
        if self.preset_combo is None:
            return
        labels = [p["name"] for p in self.category_presets]
        try:
            self.preset_combo.configure(values=labels)
        except tk.TclError:
            pass
        if self.preset_var.get() not in labels:
            self.preset_var.set("")

    def _find_category_preset(self, name):
        key = str(name or "").strip().lower()
        if not key:
            return None
        for preset in self.category_presets:
            if preset["name"].lower() == key:
                return preset
        return None

    def _collect_preset_state(self, name):
        return {
            "name": name,
            "categories": [{"name": c["name"]} for c in self.categories],
        }

    def _preset_save(self):
        name = simpledialog.askstring("Save category preset", "Preset name:", initialvalue=self.preset_var.get() or "",
                                      parent=self.root)
        if not name or not jg.clean_spaces(name):
            return
        name = jg.clean_spaces(name)
        entry = self._collect_preset_state(name)
        existing = self._find_category_preset(name)
        if existing is not None:
            if not messagebox.askyesno("Save category preset", "A preset named '%s' already exists. Overwrite it?" % existing["name"]):
                return
            self.category_presets[self.category_presets.index(existing)] = entry
            self.log("Category preset updated: %s (%d categories)." % (name, len(self.categories)), "success")
        else:
            self.category_presets.append(entry)
            self.log("Category preset saved: %s (%d categories)." % (name, len(self.categories)), "success")
        self.category_presets.sort(key=lambda p: p["name"].lower())
        self.preset_var.set(name)
        self._refresh_preset_combo()
        self._save_settings()

    def _preset_delete(self):
        preset = self._find_category_preset(self.preset_var.get())
        if preset is None:
            messagebox.showinfo("Delete preset", "Select a saved preset in the dropdown first.")
            return
        if not messagebox.askyesno("Delete preset", "Delete the category preset '%s'?" % preset["name"]):
            return
        self.category_presets.remove(preset)
        self.preset_var.set("")
        self._refresh_preset_combo()
        self._save_settings()
        self.log("Category preset deleted: %s." % preset["name"])

    def _apply_preset_state(self, preset):
        names = self._clean_preset_categories(preset.get("categories"))
        if not names:
            return False
        # Presets change only the category count and names. Keep the current
        # winners, overall winner, difficulty, and score format untouched.
        old_winners = {c["name"].lower(): c["winner"] for c in self.categories}
        self.categories = [{"name": n, "winner": old_winners.get(n.lower(), "A")} for n in names]
        return True

    def _preset_selected(self):
        preset = self._find_category_preset(self.preset_var.get())
        if preset is None:
            return
        if not self._apply_preset_state(preset):
            return
        self._refresh_categories_ui()
        self._save_settings()
        self.log("Category preset loaded: %s (%d categories)." % (preset["name"], len(self.categories)), "success")

    # ------------------------------------------------------------- job build
    def collect_data(self):
        score_order = self._score_order_key()
        offset_cats = [{"name": c["name"], "winner": c["winner"]} for c in self.categories]
        chars = {}
        for side in ("A", "B"):
            raw_name = jg.clean_spaces(self.name_var[side].get())
            raw_form = jg.clean_spaces(self.form_var[side].get())
            chars[side] = {"name": raw_name, "form": raw_form,
                           "clips": {role: list(self.clip_lists[side][role]) for role, _ in CLIP_ROLES}}
        audio = None
        if self.audio_info:
            audio = dict(self.audio_info)
            audio["path"] = self.audio_path or self.audio_var.get().strip()
            audio["density"] = self._density_key()
        return {
            "output_aep": self.out_aep_var.get().strip(),
            "characters": chars,
            "watermark_text": self.watermark_var.get().strip(),
            "clips": {side: dict(chars[side]["clips"]) for side in ("A", "B")},
            "audio": audio,
            "offset_frames": self._offset_frames(),
            "offset_ms": self._offset_ms(),
            "categories": offset_cats,
            "overall_winner": self._overall_key(),
            "difficulty": self.difficulty_var.get(),
            "score_order": score_order,
            "fx_settings": self._fx_settings(),
        }

    def _preflight(self):
        self._empty_plan()
        try:
            style_spec.validate_assets()
        except Exception as exc:
            raise jg.BuildError(str(exc))
        out = self.out_aep_var.get().strip()
        if not out:
            raise jg.BuildError("Set an Output .aep path in Project & Output (or click Browse...).")
        if not out.lower().endswith(".aep"):
            raise jg.BuildError("Output file must end with .aep.")
        out_dir = os.path.dirname(os.path.abspath(out))
        if not os.path.isdir(out_dir):
            raise jg.BuildError("Output folder does not exist: %s" % out_dir)
        if not self.audio_info or self._analyzing:
            raise jg.BuildError("Audio is not analyzed yet. Load an MP3/WAV in Audio & Beat Timing and wait for analysis.")
        plan = self._plan_counts()
        if plan is not None:
            if not plan["on_grid"]:
                raise jg.BuildError("Outro is not on the selected beat grid. Drag Outro to a beat, change Beat density, or click Fit Outro in Audio & Beat Timing.")
            if plan["slots"] != plan["required"]:
                raise jg.BuildError(
                    "%d categories need %d beat slots, but %d beat slots were detected. "
                    "Click Match Categories in Audio & Beat Timing (or Fit Outro / edit categories) so the counts match."
                    % (len(self.categories), plan["required"], plan["slots"]))
        # Never replace an existing project: use 'name (1).aep', 'name (2).aep' ...
        out = unique_output_path(out)
        return out, out_dir

    def _show_text_window(self, title, header, path, footer="", extra_buttons=None):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry("780x640")
        win.minsize(540, 400)
        try:
            if os.path.isfile(ICON_ICO):
                win.iconbitmap(ICON_ICO)
        except tk.TclError:
            pass
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=header, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True, pady=(8, 0))
        text = tk.Text(body, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1,
                       padx=8, pady=8)
        scroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except Exception as exc:
            content = "Could not read %s.\n\n%s" % (os.path.basename(path), exc)
        text.insert("1.0", content)
        text.configure(state="disabled")
        if footer:
            ttk.Label(frame, text=footer, foreground="#555555", wraplength=720).pack(anchor="w", pady=(6, 0))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")
        extra_widgets = []
        for label, command in (extra_buttons or []):
            button = ttk.Button(buttons, text=label, command=command)
            button.pack(side="left", padx=(0, 6))
            extra_widgets.append(button)
        return win, extra_widgets

    def _show_version_history(self):
        existing = getattr(self, "_version_window", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.deiconify()
                    existing.lift()
                    existing.focus_set()
                    return
            except tk.TclError:
                pass
        check_buttons = []

        def check_updates():
            self._check_updates_from_window(check_buttons[0] if check_buttons else None)

        self._version_window, extra = self._show_text_window(
            "Version History - v%s" % APP_VERSION,
            "VS Edit Builder v%s - Version History" % APP_VERSION,
            paths.CHANGELOG_PATH,
            footer="Bundled FFmpeg is licensed under the GNU GPL v3. See Third-Party Notices for details.",
            extra_buttons=[
                ("Check for updates", check_updates),
                ("Third-Party Notices", self._show_third_party_notices),
            ],
        )
        check_buttons.extend(extra[:1])

    def _show_third_party_notices(self):
        self._show_text_window(
            "Third-Party Notices",
            "Third-Party Notices - VS Edit Builder v%s" % APP_VERSION,
            paths.THIRD_PARTY_NOTICES_PATH,
        )

    def _update_dialog_parent(self):
        win = getattr(self, "_version_window", None)
        try:
            if win is not None and win.winfo_exists():
                return win
        except tk.TclError:
            pass
        return self.root

    def _check_updates_on_start(self):
        """Ask GitHub for a newer release in the background. Failures stay silent."""
        def worker():
            try:
                info = updater.check_for_update(APP_VERSION)
            except Exception:
                return
            if info is None:
                return
            try:
                self.ui_queue.put(lambda: self._show_update_dialog(info))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True, name="UpdateCheckStartup").start()

    def _check_updates_from_window(self, button=None):
        """Run an update check from the Version History window and report the result."""
        if self._update_check_running:
            return
        self._update_check_running = True
        if button is not None:
            try:
                button.configure(state="disabled", text="Checking...")
            except tk.TclError:
                button = None

        def finish(info=None, error=None):
            self._update_check_running = False
            if button is not None:
                try:
                    button.configure(state="normal", text="Check for updates")
                except tk.TclError:
                    pass
            if error is not None:
                messagebox.showinfo(
                    "Check for updates",
                    "The update check failed.\n\n%s" % error,
                    parent=self._update_dialog_parent(),
                )
            elif info is None:
                messagebox.showinfo(
                    "Check for updates",
                    "You're up to date.\nYou have version %s." % APP_VERSION,
                    parent=self._update_dialog_parent(),
                )
            else:
                self._show_update_dialog(info)

        def worker():
            try:
                info = updater.check_for_update(APP_VERSION)
                error = None
            except Exception as exc:
                info = None
                error = str(exc) or exc.__class__.__name__
            try:
                self.ui_queue.put(lambda: finish(info, error))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True, name="UpdateCheckManual").start()

    def _show_update_dialog(self, info):
        """Show a newer release with its notes and Download / Later buttons."""
        if self._closing:
            return
        win = tk.Toplevel(self.root)
        win.title("Update available - %s" % info.version)
        win.geometry("640x480")
        win.minsize(480, 320)
        try:
            if os.path.isfile(ICON_ICO):
                win.iconbitmap(ICON_ICO)
        except tk.TclError:
            pass
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="VS Edit Builder %s is available." % info.version,
                  font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(frame, text="You have version %s. Download opens the release page in your browser." % APP_VERSION,
                  wraplength=580, justify="left").pack(anchor="w", pady=(4, 0))
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True, pady=(8, 0))
        text = tk.Text(body, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1,
                       padx=8, pady=8)
        scroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.insert("1.0", info.notes.strip() or "No release notes were provided.")
        text.configure(state="disabled")
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))

        def open_download():
            try:
                webbrowser.open(info.page_url or updater.RELEASES_PAGE_URL)
            except Exception:
                pass

        ttk.Button(buttons, text="Download", command=open_download).pack(side="right")
        ttk.Button(buttons, text="Later", command=win.destroy).pack(side="right", padx=(0, 6))
        try:
            win.transient(self.root)
            win.lift()
            win.focus_set()
        except tk.TclError:
            pass
        return win

    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.btn_generate.configure(state=state)
        self.btn_export.configure(state=state)

    def _on_export_jsx(self):
        self._start_build(mode="export")

    def _on_generate(self):
        self._start_build(mode="run")

    def _start_build(self, mode):
        if self._busy:
            self.log("A build is already running.", "warn")
            return
        try:
            out, out_dir = self._preflight()
            if out != self.out_aep_var.get().strip():
                self.log("Output file already exists. Using a new file: %s" % out, "warn")
                self.out_aep_var.set(out)
            data = self.collect_data()
        except Exception as exc:
            self.log("Cannot start: %s" % exc, "error")
            messagebox.showerror("Cannot start", str(exc))
            return
        if mode == "run":
            exe = self.ae_exe_var.get().strip()
            if not exe or not os.path.isfile(exe):
                detected = default_ae_path()
                if detected:
                    exe = detected
                    self.ae_exe_var.set(exe)
            if not exe or not os.path.isfile(exe):
                msg = ("After Effects 2020 was not found.\n\nInstall Adobe After Effects 2020 or set the AfterFX.exe path "
                       "in Project & Output (for example C:\\Program Files\\Adobe\\Adobe After Effects 2020\\Support Files\\AfterFX.exe).")
                self.log(msg, "error")
                messagebox.showerror("After Effects 2020 not found", msg)
                return
            missing_fonts = missing_required_fonts()
            if missing_fonts:
                msg = "Missing required font(s):\n" + "\n".join(missing_fonts) + "\n\nInstall the font, then build again."
                self.log(msg, "error")
                messagebox.showerror("Missing font", msg)
                return
        self._save_settings()
        self._set_busy(True)
        self._set_status("Building JSX..." if mode == "export" else "Preparing After Effects build...")
        self.log("---- %s ----" % ("Export JSX Only" if mode == "export" else "Generate .aep in AE 2020"))
        mapping = self._empty_plan()
        worker = threading.Thread(target=self._build_worker, args=(
            mode, data, out_dir, out, mapping, self.ae_exe_var.get().strip()), daemon=True)
        worker.start()

    def _build_worker(self, mode, data, out_dir, out_path, mapping, exe):
        try:
            job, used_mapping = jg.build_all(data, mapping)
            logs_dir = os.path.join(out_dir, LOGS_FOLDER_NAME)
            json_path, jsx_path = jg.write_job_files(job, logs_dir)
        except Exception as exc:
            self.ui_queue.put(lambda e=exc: self._build_failed(str(e)))
            return
        self.job_config = job
        self.last_paths = {"json": json_path, "jsx": jsx_path, "aep": out_path, "dir": out_dir}
        for w in job.get("warnings") or []:
            self.ui_queue.put(lambda w=w: self.log("Warning: %s" % w, "warn"))
        self.ui_queue.put(lambda: self.log("Wrote job config: %s" % json_path))
        self.ui_queue.put(lambda: self.log("Wrote ExtendScript: %s" % jsx_path))
        plan_source = "new empty project (%s)" % style_spec.EMPTY_STAGE_LABEL
        self.ui_queue.put(lambda: self.log(
            "Plan: %d slots, Drop %.3fs, Outro %.3fs, %s, offset %s frame(s). Winner: %s (%s). Source: %s." % (
                len(job["slots"]), job["timeline"]["drop_frame"] / job["timeline"]["fps"],
                job["timeline"]["outro_frame"] / job["timeline"]["fps"],
                bd.DENSITY_LABELS.get(job["timeline"]["density"], job["timeline"]["density"]),
                job["timeline"].get("offset_frames", 0),
                job["score"]["winner_name"], job["score"]["difficulty"],
                plan_source)))
        if mode == "export":
            self.ui_queue.put(lambda p=jsx_path: self._export_done(p))
            return
        self._run_ae_build(exe, jsx_path, out_dir, out_path)

    def _build_failed(self, message):
        self._set_busy(False)
        self._set_status("Build failed.")
        self.log("Build error: %s" % message, "error")
        messagebox.showerror("Build failed", message)

    def _export_done(self, jsx_path):
        self._set_busy(False)
        self._set_status("JSX exported.")
        self.log("JSX exported. In AE 2020: File > Scripts > Run Script File... > %s" % jsx_path, "success")
        messagebox.showinfo("JSX exported", "Saved:\n%s\n\nRun it in AE 2020 with File > Scripts > Run Script File.\n"
                            "job_config.json and a fresh build_log.txt are written beside it in the VS_Edit_Logs folder." % jsx_path)

    def _run_ae_build(self, exe, jsx_path, out_dir, out_path):
        # Logs and job files live in a VS_Edit_Logs folder next to the JSX.
        log_dir = os.path.dirname(os.path.abspath(jsx_path))
        log_path = os.path.join(log_dir, "build_log.txt")
        self.ui_queue.put(lambda: self._set_status("After Effects is building the edit..."))
        # Archive any previous log so a stale [RESULT] OK can never be read as
        # this run's result. If the file is locked, wait for it to change.
        stale_log = False
        try:
            if os.path.isfile(log_path):
                try:
                    os.replace(log_path, os.path.join(log_dir, "build_log.prev.txt"))
                except Exception:
                    try:
                        os.remove(log_path)
                    except Exception:
                        stale_log = True
        except Exception:
            stale_log = True
        start_time = time.time()
        try:
            # Detach AE from this app/console so AE stays open after the build
            # and closing the app never closes After Effects.
            launch_kwargs = {"cwd": out_dir}
            if os.name == "nt":
                launch_kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
                launch_kwargs["close_fds"] = True
            subprocess.Popen([exe, "-r", jsx_path], **launch_kwargs)
            self.ui_queue.put(lambda: self.log("Launched After Effects: %s -r %s" % (exe, jsx_path)))
        except Exception as exc:
            self.ui_queue.put(lambda e=exc: self._build_failed("Could not launch AfterFX.exe: %s" % e))
            return
        seen_lines = 0
        error_lines = []
        capture_error = False
        deadline = start_time + 600.0
        result = None
        fresh_output = False
        while time.time() < deadline:
            fresh_output = os.path.isfile(out_path) and os.path.getmtime(out_path) >= start_time - 2.0
            log_ready = os.path.isfile(log_path)
            if stale_log and log_ready:
                try:
                    log_ready = os.path.getmtime(log_path) >= start_time - 1.0
                except Exception:
                    log_ready = False
            if log_ready:
                try:
                    with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
                        lines = handle.read().splitlines()
                except Exception:
                    lines = []
                if len(lines) < seen_lines:
                    seen_lines = 0
                new_lines = lines[seen_lines:]
                seen_lines = len(lines)
                for line in new_lines:
                    self.ui_queue.put(lambda l=line: self.log("AE: " + l))
                    stripped = line.strip()
                    if stripped.startswith("[ERROR]") and not stripped.startswith("[ERROR] Line "):
                        capture_error = True
                        if len(error_lines) < 12:
                            error_lines.append(stripped[len("[ERROR]"):].strip())
                    elif capture_error:
                        if (stripped.startswith("[RESULT]") or stripped.startswith("The empty-project build failed")
                                or stripped.startswith("No output file was saved") or not stripped):
                            capture_error = False
                        elif len(error_lines) < 12:
                            error_lines.append(line.rstrip())
                    if "[RESULT] OK" in line:
                        result = "ok"
                    elif "[RESULT] ERROR" in line or "[RESULT] FAIL" in line:
                        result = "error"
            if result == "error":
                break
            if result == "ok" and fresh_output:
                break
            time.sleep(0.4)
        if result == "ok" and fresh_output:
            self.ui_queue.put(lambda: self._ae_done(out_path, log_path))
            self._reopen_ae_if_closed(exe, out_path)
        elif result == "error":
            detail = "\n".join(error_lines).strip()
            message = "After Effects reported an error. See build_log.txt:\n%s" % log_path
            if detail:
                message += "\n\n" + detail
            self.ui_queue.put(lambda m=message: self._ae_failed(m))
        elif result == "ok":
            self.ui_queue.put(lambda: self._ae_failed(
                "After Effects reported OK, but no fresh output .aep was written:\n%s\nCheck build_log.txt:\n%s"
                % (out_path, log_path)))
        else:
            self.ui_queue.put(lambda: self._ae_failed(
                "After Effects did not report a result within 10 minutes. Check that AE 2020 is running, the script "
                "dialog is not waiting, and build_log.txt:\n%s" % log_path))

    def _reopen_ae_if_closed(self, exe, out_path):
        # AfterFX.exe -r can close After Effects when the script ends. If no
        # After Effects window is visible a few seconds after the build, open
        # the saved project normally so AE stays open with the finished edit.
        try:
            time.sleep(1.5)
            deadline = time.time() + 4.0
            while time.time() < deadline:
                if _ae_has_visible_window(out_path):
                    return
                time.sleep(0.5)
            launch_kwargs = {"cwd": os.path.dirname(os.path.abspath(out_path))}
            if os.name == "nt":
                launch_kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
                launch_kwargs["close_fds"] = True
            subprocess.Popen([exe, out_path], **launch_kwargs)
            self.ui_queue.put(lambda: self.log(
                "After Effects closed after the build. Reopened the saved project in After Effects: %s" % out_path, "warn"))
        except Exception as exc:
            self.ui_queue.put(lambda e=exc: self.log(
                "Could not reopen After Effects with the saved project: %s" % e, "error"))

    def _ae_done(self, out_path, log_path):
        self._set_busy(False)
        self._set_status("Build complete: %s" % os.path.basename(out_path))
        self.log("Build complete. New project: %s" % out_path, "success")
        self.log("Build log: %s" % log_path)
        try:
            self._save_settings()
        except Exception:
            pass
        messagebox.showinfo("Build complete", "New After Effects project saved:\n%s\n\nAfter Effects stays open with this project.\nBuild log:\n%s" % (out_path, log_path))

    def _ae_failed(self, message):
        self._set_busy(False)
        self._set_status("After Effects build failed.")
        self.log(message, "error")
        messagebox.showerror("After Effects build failed", message)

    # ------------------------------------------------------------- queue/refresh
    def _poll_queue(self):
        if self._closing:
            return
        try:
            while True:
                fn = self.ui_queue.get_nowait()
                try:
                    fn()
                except Exception as exc:
                    self.log("Internal UI error: %s" % exc, "error")
        except queue.Empty:
            pass
        try:
            self.root.after(100, self._poll_queue)
        except tk.TclError:
            pass

    def _refresh_all(self):
        for side in ("A", "B"):
            for role, _ in CLIP_ROLES:
                self._update_clip_summary(side, role)
        self._refresh_saved_char_combos()
        self._refresh_preset_combo()
        if self.audio_info:
            self.audio_status_var.set("%.2f BPM | %.2f s | %d beats | Drop %.2fs | Outro %.2fs" % (
                float(self.audio_info["bpm"]), float(self.audio_info["duration"]), len(self.audio_info["beats"]),
                float(self.audio_info["drop"]), float(self.audio_info["outro"])))
        self._refresh_categories_ui()
        self._refresh_audio_ui()


def _ae_has_visible_window(out_path=""):
    """True when a visible After Effects window is on the desktop."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = [False]
        stem = os.path.splitext(os.path.basename(out_path or ""))[0].lower()
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.lower()
                if "after effects" in title or (stem and stem in title):
                    found[0] = True
                    return False
            except Exception:
                pass
            return True

        user32.EnumWindows(enum_proc(_callback), 0)
        return found[0]
    except Exception:
        return True


def _relaunch_without_console():
    """Start the GUI with pythonw.exe so no console window stays open."""
    if os.name != "nt" or os.environ.get("VS_EDIT_NO_DETACH") == "1":
        return False
    exe = sys.executable or ""
    if not exe.lower().endswith("python.exe"):
        return False
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if not os.path.isfile(pythonw):
        return False
    try:
        env = dict(os.environ)
        env["VS_EDIT_NO_DETACH"] = "1"
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        subprocess.Popen(
            [pythonw, os.path.abspath(__file__)],
            cwd=APP_DIR, env=env, creationflags=flags, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def _set_app_user_model_id():
    """Give the app its own taskbar identity so Windows shows the app icon."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(paths.APP_USER_MODEL_ID)
    except Exception:
        pass


def main():
    if _relaunch_without_console():
        return
    _set_app_user_model_id()
    root = tk.Tk()
    VsEditApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
