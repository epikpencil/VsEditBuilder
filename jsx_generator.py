"""Deterministic edit planning and ES3 JSX generation.

This module has no GUI dependencies. It reads the built-in edit plan
(timing, roles and clip phases), builds a complete job_config.json, and
writes a self-contained build_edit.jsx that builds the whole edit in a new
empty After Effects 2020 project from style_spec.py.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import app_paths
from version import APP_VERSION
import style_spec

try:
    from beat_detector import (
        DENSITIES,
        count_slots,
        derive_beat_grid,
        fit_outro_to_count,
        grid_between,
        is_on_grid,
        snap_to_grid,
    )
except Exception:  # pragma: no cover - lets static tools import this module alone
    DENSITIES = ("every_beat", "every_2_beats", "half_beats")

    def derive_beat_grid(beats, density, drop, duration):
        return []

    def count_slots(grid, drop, outro):
        return 0

    def fit_outro_to_count(required, grid, drop, duration):
        return None

    def grid_between(grid, drop, outro, eps=1e-4):
        return []

    def is_on_grid(value, grid, tol=1e-3):
        return False

    def snap_to_grid(value, grid, max_distance=None, prefer_later=True):
        return None


DEFAULT_CATEGORIES: List[str] = [
    "Strength",
    "Speed",
    "Durability",
    "IQ",
    "Battle IQ",
    "Combat Skill",
    "Combat Speed",
    "Overall Skills",
    "Attack Potency",
    "Destructive Capability",
    "Power",
    "Abilities",
    "Hax",
    "Feats",
    "Statements",
    "Scaling",
]

DIFFICULTY_TIERS: List[str] = [
    "NO DIFFICULTY",
    "LOW DIFFICULTY",
    "LOW-MID DIFFICULTY",
    "MID DIFFICULTY",
    "MID-HIGH DIFFICULTY",
    "HIGH DIFFICULTY",
    "EXTREME DIFFICULTY",
]

SCORE_ORDER_LABELS = {
    "a_first": "Char A first",
    "winner_first": "Winner first",
}

WINNER_VALUES = ("A", "B")

# Built-in edit plan constants. There is no template map file or template .aep.
APP_DIR = app_paths.APP_DIR
BUILTIN_PRESET = {
    "name": "Built-in Edit Plan (1440p vertical)",
    "root_comp": "1227(10)_scale_1x_prob-3_s2_f24_chf-3",
    "width": 1440,
    "height": 1920,
    "fps": 60,
    "density": "every_2_beats",
    "phase_ratio": 0.5,
    "fx": {"clip_speed": 0.5, "bcc_brightness": 0.0, "bcc_contrast": -16.0, "auto_brightness_target": 0.39},
    "timing_rules": "comp-frame snapping; global offset moves beats, Drop and Outro together; no back-to-back clip repeats; clips at 0.5x speed (200% stretch) with Pixel Motion; a shorter clip is stretched more",
}

# Post-BCC luma target for auto brightness.
AUTO_BRIGHTNESS_TARGET = 0.39


def load_builtin_plan() -> dict:
    """Return the baked edit plan (root comp name, geometry and phase split)."""
    return {
        "root_comp": BUILTIN_PRESET["root_comp"],
        "comp_info": {
            "width": int(BUILTIN_PRESET["width"]),
            "height": int(BUILTIN_PRESET["height"]),
            "fps": float(BUILTIN_PRESET["fps"]),
        },
        "phase_ratio": float(BUILTIN_PRESET["phase_ratio"]),
        "warnings": [],
    }


class BuildError(Exception):
    """User-facing error during validation or generation."""


# ---------------------------------------------------------------------------
# Small text / file helpers
# ---------------------------------------------------------------------------


def clean_spaces(text: Any) -> str:
    return re.sub(r"[ \t]+", " ", str(text or "")).strip()


def normalize_newlines(text: Any) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def upper_text(text: Any) -> str:
    return clean_spaces(text).upper()


def sanitize_difficulty(text: Any) -> str:
    """Uppercase tier text with no hyphens, e.g. 'HIGH DIFFICULTY'."""
    value = str(text or "").upper()
    value = value.replace("-", " ").replace("\u2010", " ").replace("\u2011", " ")
    value = value.replace("\u2012", " ").replace("\u2013", " ").replace("\u2014", " ")
    return clean_spaces(value)


def display_name(text: Any) -> str:
    return upper_text(text)


def two_line_text(first: str, second: str) -> str:
    first = clean_spaces(first)
    second = clean_spaces(second)
    if first and second:
        return first + "\n" + second
    return first or second


def format_score(score_a: int, score_b: int, order: str = "a_first", winner: str = "") -> str:
    """Return '( X - Y )'. order is 'a_first' or 'winner_first'."""
    left, right = int(score_a), int(score_b)
    if order == "winner_first" and winner == "B":
        left, right = right, left
    return "( %d - %d )" % (left, right)


# ---------------------------------------------------------------------------
# Clip routing
# ---------------------------------------------------------------------------


class ClipRouter:
    """Deterministic clip selection with no back-to-back repeats."""

    def __init__(self) -> None:
        self.cycle_index: Dict[Any, int] = {}
        self.last_path: Dict[Any, str] = {}
        self.use_count: Dict[str, int] = {}

    def pick(self, key: Any, files: Sequence[str], avoid_key: Any = None) -> dict:
        paths = [os.path.normpath(str(p)) for p in files if str(p).strip()]
        if not paths:
            raise BuildError("No clips are available for %s." % str(key))
        idx = self.cycle_index.get(key, 0) % len(paths)
        last = self.last_path.get(avoid_key if avoid_key is not None else key)
        if len(paths) > 1 and last is not None and os.path.normcase(paths[idx]) == os.path.normcase(last):
            idx = (idx + 1) % len(paths)
        chosen = paths[idx]
        self.cycle_index[key] = idx + 1
        self.last_path[avoid_key if avoid_key is not None else key] = chosen
        if avoid_key is not None:
            self.last_path[key] = chosen
        norm_key = os.path.normcase(os.path.abspath(chosen))
        reuse = self.use_count.get(norm_key, 0)
        self.use_count[norm_key] = reuse + 1
        return {"path": chosen, "reuse_index": reuse}

    def pick_with_fallback(self, key: Any, lists: Sequence[Sequence[str]], avoid_key: Any = None) -> dict:
        for files in lists:
            if files:
                return self.pick(key, files, avoid_key=avoid_key)
        raise BuildError("No clips are available for %s." % str(key))

def _clean_clip_list(files: Any) -> List[str]:
    if not files:
        return []
    if isinstance(files, str):
        files = [files]
    out: List[str] = []
    seen = set()
    for f in files:
        p = str(f or "").strip()
        if not p:
            continue
        p = os.path.normpath(p)
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _clean_characters(characters: Any) -> Dict[str, dict]:
    if not isinstance(characters, dict):
        raise BuildError("Character data is missing.")
    out: Dict[str, dict] = {}
    for side in ("A", "B"):
        raw = characters.get(side) or {}
        name = clean_spaces(raw.get("name", ""))
        form = clean_spaces(raw.get("form", ""))
        if not name:
            raise BuildError("Character %s needs a name." % side)
        clips_raw = raw.get("clips") or {}
        clips = {
            role: _clean_clip_list(clips_raw.get(role))
            for role in ("intro", "split1", "split2", "win1", "win2", "outro")
        }
        # Backward compatibility: older settings/presets stored one "win" list.
        legacy_win = _clean_clip_list(clips_raw.get("win"))
        if legacy_win:
            if not clips["win1"]:
                clips["win1"] = list(legacy_win)
            if not clips["win2"]:
                clips["win2"] = list(legacy_win)
        out[side] = {"name": name, "form": form, "clips": clips}
    return out


def _validate_clip_files(clip_lists: Iterable[Sequence[str]]) -> List[str]:
    missing: List[str] = []
    seen = set()
    for files in clip_lists:
        for path in files:
            key = os.path.normcase(os.path.abspath(path))
            if key in seen:
                continue
            seen.add(key)
            if not os.path.isfile(path):
                missing.append(path)
    return sorted(missing)


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def compute_scores(categories: Sequence[dict], score_order: str = "a_first") -> dict:
    """Validate categories and compute running scores / winner."""
    cats: List[dict] = []
    a = 0
    b = 0
    wins_a = 0
    wins_b = 0
    for i, raw in enumerate(categories or []):
        name = clean_spaces((raw or {}).get("name", ""))
        winner = str((raw or {}).get("winner", "A")).upper()
        if winner not in WINNER_VALUES:
            raise BuildError("Category %d has an invalid winner value '%s'." % (i + 1, winner))
        if not name:
            raise BuildError("Category %d has an empty name." % (i + 1))
        if winner == "A":
            a += 1
            wins_a += 1
        else:
            b += 1
            wins_b += 1
        cats.append({
            "index": i,
            "name": name,
            "display_name": upper_text(name),
            "winner": winner,
            "score_a": a,
            "score_b": b,
            "score_text": format_score(a, b, score_order, winner),
        })
    if not cats:
        raise BuildError("Add at least one category.")
    return {
        "categories": cats,
        "score_a": a,
        "score_b": b,
        "wins_a": wins_a,
        "wins_b": wins_b,
        "auto_winner": ("A" if wins_a > wins_b else "B" if wins_b > wins_a else ""),
    }


def resolve_overall_winner(categories: Sequence[dict], override: str = "auto") -> dict:
    scores = compute_scores(categories)
    override = str(override or "auto").lower()
    if override in ("a", "character a"):
        winner, source = "A", "manual"
    elif override in ("b", "character b"):
        winner, source = "B", "manual"
    elif override in ("auto", ""):
        winner, source = scores["auto_winner"], "auto"
    else:
        raise BuildError("Invalid Overall Winner override: %s" % override)
    if not winner:
        raise BuildError(
            "The category tally is tied (%d-%d). Pick Character A or Character B as the Overall Winner override."
            % (scores["wins_a"], scores["wins_b"])
        )
    out = dict(scores)
    out["overall_winner"] = winner
    out["overall_winner_source"] = source
    return out


def _phase_for_category(k: int, n_categories: int, phase_ratio: float) -> int:
    if n_categories <= 1:
        return 0
    switch = int(round(n_categories * float(phase_ratio)))
    switch = max(1, min(n_categories - 1, switch))
    return 0 if k < switch else 1


def _phase_switch_category(n_categories: int, phase_ratio: float) -> int:
    if n_categories <= 1:
        return n_categories
    switch = int(round(n_categories * float(phase_ratio)))
    return max(1, min(n_categories - 1, switch))


def build_job_config(data: dict, mapping: dict) -> dict:
    """Build the complete deterministic edit plan for one new empty project job."""
    warnings: List[str] = list(mapping.get("warnings") or [])
    try:
        style_spec.validate_assets()
    except Exception as exc:
        raise BuildError(str(exc))
    out_aep = os.path.normpath(str(data.get("output_aep") or "").strip())
    if not out_aep:
        raise BuildError("Output .aep path is empty.")
    if not out_aep.lower().endswith(".aep"):
        raise BuildError("Output file must end with .aep.")
    if not os.path.isdir(os.path.dirname(out_aep) or "."):
        raise BuildError("Output folder does not exist: %s" % os.path.dirname(out_aep))

    info = mapping["comp_info"]
    fps = float(info["fps"])
    width = int(info["width"])
    height = int(info["height"])
    if fps <= 0:
        raise BuildError("Edit plan frame rate is invalid.")
    # The new project gets its comp geometry from style_spec.py. Keep the
    # planning geometry from the built-in map in lockstep with it.
    root_spec = style_spec.ROOT_COMP
    if (width != int(root_spec["width"]) or height != int(root_spec["height"])
            or abs(fps - float(root_spec["frame_rate"])) > 1e-6):
        raise BuildError(
            "Built-in plan geometry %dx%d @ %gfps does not match style_spec.py root comp %dx%d @ %gfps."
            % (width, height, fps, int(root_spec["width"]), int(root_spec["height"]), float(root_spec["frame_rate"]))
        )

    characters = _clean_characters(data.get("characters"))
    disp_a = display_name(characters["A"]["name"])
    disp_b = display_name(characters["B"]["name"])
    form_a = upper_text(characters["A"]["form"])
    form_b = upper_text(characters["B"]["form"])

    # --- Audio and timing --------------------------------------------------
    audio = data.get("audio") or {}
    audio_path = os.path.normpath(str(audio.get("path") or "").strip())
    if not audio_path or not os.path.isfile(audio_path):
        raise BuildError("Audio file not found. Load an MP3/WAV in Audio & Beat Timing.")
    try:
        duration = float(audio.get("duration") or 0.0)
        drop = float(audio.get("drop") or 0.0)
        outro = float(audio.get("outro") or 0.0)
    except Exception:
        raise BuildError("Audio timing values are invalid.")
    if duration <= 0.2:
        raise BuildError("Audio duration is too short.")
    beats = audio.get("beats")
    if not isinstance(beats, list) or len(beats) < 2:
        raise BuildError("No beat markers are available. Load the audio and wait for analysis to finish.")
    density = str(audio.get("density") or "every_2_beats")
    if density not in DENSITIES:
        raise BuildError("Invalid beat density: %s" % density)
    # Global offset is measured in frames on a 60 fps timeline.
    if data.get("offset_frames") is not None:
        offset_frames = float(data.get("offset_frames") or 0.0)
    else:
        offset_frames = float(data.get("offset_ms") or 0.0) * 60.0 / 1000.0
    offset_ms = offset_frames * 1000.0 / 60.0
    offset_s = offset_frames / 60.0

    total_frames = max(1, int(round(duration * fps)))
    comp_duration = total_frames / fps

    # Clamp marker values to the track, then apply the global offset to every
    # cut point (beat markers, Drop, Outro) so cuts move together.
    drop = min(max(drop, 0.0), duration)
    outro = min(max(outro, 0.0), duration)
    if outro <= drop + 0.05:
        raise BuildError("Outro marker must be after the Drop marker.")
    if abs(offset_s) > 1e-9:
        shifted_beats = []
        for b in sorted(float(x) + offset_s for x in beats):
            b = min(max(b, 0.0), duration)
            if not shifted_beats or abs(b - shifted_beats[-1]) > 1e-4:
                shifted_beats.append(b)
        beats = shifted_beats
        drop = min(max(drop + offset_s, 0.0), duration)
        outro = min(max(outro + offset_s, 0.0), duration)
    else:
        beats = sorted(float(x) for x in beats)
    if outro <= drop + 0.05:
        raise BuildError("Outro marker must be after the Drop marker (after global offset).")

    grid = derive_beat_grid(beats, density, drop, duration)
    frame_tol = 0.51 / fps
    if not is_on_grid(outro, grid, tol=frame_tol):
        raise BuildError(
            "Outro is not on the selected beat grid. Drag Outro to a beat, change density, or click Fit Outro."
        )

    # --- Categories, scores, winner, difficulty ---------------------------
    score_order = str(data.get("score_order") or "a_first")
    if score_order not in SCORE_ORDER_LABELS:
        score_order = "a_first"
    scores = resolve_overall_winner(data.get("categories") or [], data.get("overall_winner") or "auto")
    categories = scores["categories"]
    n_cats = len(categories)
    required_slots = 2 * n_cats
    bounds = grid_between(grid, drop, outro)
    slot_count = len(bounds) - 1 if bounds else 0
    if abs(bounds[-1] - outro) > frame_tol if bounds else True:
        raise BuildError("Outro must be on a beat boundary. Use Fit Outro to align it.")
    if slot_count != required_slots:
        more_or_less = "more" if slot_count > required_slots else "fewer"
        raise BuildError(
            "%d categories need %d slots, but %d beat slots are detected (%s than needed). "
            "Use Fit Outro, Match Subdivision, or edit categories in Audio & Beat Timing."
            % (n_cats, required_slots, slot_count, more_or_less)
        )

    difficulty = sanitize_difficulty(data.get("difficulty") or "MID DIFFICULTY")
    if not difficulty:
        raise BuildError("Difficulty tier is empty. Pick one, for example HIGH DIFFICULTY.")
    raw_difficulty = str(data.get("difficulty") or "")
    if raw_difficulty and difficulty != clean_spaces(raw_difficulty).upper():
        warnings.append("Difficulty tier was normalized to '%s' (uppercase)." % difficulty)

    winner_side = scores["overall_winner"]
    winner_name = disp_a if winner_side == "A" else disp_b
    if scores["wins_a"] == scores["wins_b"]:
        tally_note = "tied at %d-%d; manual override -> %s" % (scores["wins_a"], scores["wins_b"], winner_side)
    else:
        tally_note = "category wins %d-%d -> %s" % (scores["wins_a"], scores["wins_b"], winner_side)

    # --- Clip lists and file checks ---------------------------------------
    for side, label in (("A", "Character A"), ("B", "Character B")):
        c = characters[side]["clips"]
        if not (c["split1"] or c["split2"]):
            raise BuildError(
                "%s (%s) has no split-screen clips. Add clips to Split Phase 1 or Split Phase 2."
                % (label, characters[side]["name"])
            )
        if not (c["win1"] or c["win2"]):
            warnings.append("%s has no winclips. Win slots fall back to split-screen clips." % label)
    all_clip_lists: List[Sequence[str]] = []
    for side in ("A", "B"):
        for files in characters[side]["clips"].values():
            all_clip_lists.append(files)
    missing_clips = _validate_clip_files(all_clip_lists)
    if missing_clips:
        shown = "\n".join(missing_clips[:4])
        more = "" if len(missing_clips) <= 4 else "\n... and %d more" % (len(missing_clips) - 4)
        raise BuildError("These clip files no longer exist:\n%s%s" % (shown, more))

    if width > height:
        warnings.append("Main comp is landscape (%dx%d), not portrait. Framing still uses its actual size." % (width, height))
    for side, label in (("A", "Character A"), ("B", "Character B")):
        if not characters[side]["form"]:
            warnings.append("%s has no Form/Version subtitle." % label)

    # Shape slot objects.
    drop_frame = int(round(drop * fps))
    outro_frame = int(round(outro * fps))
    bounds_frames = [int(round(b * fps)) for b in bounds]
    bounds_frames[0] = drop_frame
    bounds_frames[-1] = outro_frame
    # Guard against rounding collisions.
    for i in range(1, len(bounds_frames)):
        if bounds_frames[i] <= bounds_frames[i - 1]:
            raise BuildError("Beat grid has overlapping boundaries at %.3fs. Add or remove a beat marker." % bounds[i])

    # --- Intro blocks ------------------------------------------------------
    router = ClipRouter()
    clips_a = characters["A"]["clips"]
    clips_b = characters["B"]["clips"]

    def split_lists(side: str, phase: int) -> List[List[str]]:
        c = characters[side]["clips"]
        s1 = c["split1"] if c["split1"] else c["split2"]
        s2 = c["split2"] if c["split2"] else c["split1"]
        return [s2, s1] if phase == 1 else [s1, s2]

    def win_lists(side: str, phase: int) -> List[List[str]]:
        c = characters[side]["clips"]
        w1 = c["win1"] if c["win1"] else c["win2"]
        w2 = c["win2"] if c["win2"] else c["win1"]
        return [w2, w1] if phase == 1 else [w1, w2]

    def intro_lists(side: str) -> List[List[str]]:
        c = characters[side]["clips"]
        s1 = c["split1"] if c["split1"] else c["split2"]
        s2 = c["split2"] if c["split2"] else c["split1"]
        return [c["intro"], s1, s2]

    intro_blocks_cfg: List[dict] = []

    def intro_block(start_f: int, end_f: int) -> dict:
        clip_a = router.pick(("intro", "A"), _first_nonempty(intro_lists("A"), "Character A intro clips"), avoid_key=("split", "A"))
        clip_b = router.pick(("intro", "B"), _first_nonempty(intro_lists("B"), "Character B intro clips"), avoid_key=("split", "B"))
        return {
            "start_frame": int(start_f),
            "end_frame": int(end_f),
            "clips": {"A": clip_a, "B": clip_b},
        }

    intro_blocks_cfg.append(intro_block(0, drop_frame))

    intro_labels = [
        {"role": "A", "text": two_line_text(disp_a, form_a)},
        {"role": "B", "text": two_line_text(disp_b, form_b)},
    ]

    # --- Main slots --------------------------------------------------------
    phase_ratio = float(mapping.get("phase_ratio", 0.5))
    phase_switch_cat = _phase_switch_category(n_cats, phase_ratio)

    slots_cfg: List[dict] = []
    categories_cfg: List[dict] = []

    for k, cat in enumerate(categories):
        phase = _phase_for_category(k, n_cats, phase_ratio)
        cat_start = bounds_frames[2 * k]
        cat_end = bounds_frames[2 * k + 1]
        res_start = bounds_frames[2 * k + 1]
        res_end = bounds_frames[2 * k + 2]

        clip_a = router.pick(("split", "A", phase), _first_nonempty(split_lists("A", phase), "Character A split clips"), avoid_key=("split", "A"))
        clip_b = router.pick(("split", "B", phase), _first_nonempty(split_lists("B", phase), "Character B split clips"), avoid_key=("split", "B"))

        slots_cfg.append({
            "kind": "category",
            "category_index": k,
            "start_frame": cat_start,
            "end_frame": cat_end,
            "text": cat["display_name"],
            "clips": {"A": clip_a, "B": clip_b},
        })

        # Result slot.
        result_winner = cat["winner"]
        result_score_text = cat["score_text"]
        fallback_split = _first_nonempty(split_lists(result_winner, phase), "%s split clips" % result_winner)
        # Winclips switch at the same phase boundary as the split-screen clips.
        win_lists_phase = [files for files in win_lists(result_winner, phase) if files]
        win_lists_phase.append(fallback_split)
        clip = router.pick_with_fallback(("win", result_winner, phase), win_lists_phase,
                                         avoid_key=("win", result_winner))
        win_name = disp_a if result_winner == "A" else disp_b
        slots_cfg.append({
            "kind": "win",
            "category_index": k,
            "winner": result_winner,
            "start_frame": res_start,
            "end_frame": res_end,
            "text": two_line_text(win_name, result_score_text),
            "clips": {"F": clip},
        })

        categories_cfg.append({
            "index": k,
            "name": cat["display_name"],
            "winner": result_winner,
            "score_a": cat["score_a"],
            "score_b": cat["score_b"],
            "score_text": result_score_text,
            "phase": phase + 1,
        })

    # --- Outro -------------------------------------------------------------
    winner_clips = clips_a if winner_side == "A" else clips_b
    outro_split_phase = _phase_for_category(n_cats - 1, n_cats, phase_ratio)
    outro_fallback_split = _first_nonempty(split_lists(winner_side, outro_split_phase), "%s split clips" % winner_side)
    outro_win_lists = [files for files in win_lists(winner_side, outro_split_phase) if files]
    outro_clip = router.pick_with_fallback(
        ("outro", winner_side),
        [winner_clips["outro"]] + outro_win_lists + [outro_fallback_split],
        avoid_key=("outro", winner_side),
    )
    # One text object: winner name on line 1, difficulty on line 2.
    outro_text_cfg = [{
        "text": two_line_text(winner_name, difficulty),
    }]
    outro_obj = {
        "start_frame": outro_frame,
        "end_frame": total_frames,
        "clip": outro_clip,
        "texts": outro_text_cfg,
    }

    # FX defaults. Only an explicit fx_settings value overrides them.
    fx_raw = data.get("fx_settings") if isinstance(data.get("fx_settings"), dict) else {}

    def _fx_number(key: str, default: float) -> float:
        try:
            value = float(fx_raw.get(key, default))
        except Exception:
            value = float(default)
        if not math.isfinite(value):
            value = float(default)
        return value

    def _fx_bool(key: str, default: bool) -> bool:
        if key not in fx_raw:
            return bool(default)
        val = fx_raw.get(key)
        if isinstance(val, str):
            return val.strip().lower() not in ("0", "false", "no", "off", "")
        return bool(val)

    fx_cfg = {
        "clip_speed": 0.5,
        "bcc_brightness": _fx_number("bcc_brightness", 0.0),
        "bcc_contrast": _fx_number("bcc_contrast", -16.0),
        "auto_brightness": _fx_bool("auto_brightness", True),
        "brightness_target": 0.0,
        "clip_luma": {},
    }
    if fx_cfg["auto_brightness"]:
        auto_fast_paths = []
        auto_long_paths = []
        for blk in intro_blocks_cfg:
            auto_long_paths.append(blk["clips"]["A"]["path"])
            auto_long_paths.append(blk["clips"]["B"]["path"])
        for sl in slots_cfg:
            for side_key in ("A", "B", "F"):
                if side_key in sl["clips"]:
                    auto_fast_paths.append(sl["clips"][side_key]["path"])
        auto_long_paths.append(outro_clip["path"])
        auto_paths = auto_fast_paths + auto_long_paths
        unique_keys = set(norm_clip_key(p) for p in auto_paths)
        lumas = measure_clip_lumas(auto_fast_paths, max_seconds=0.5)
        lumas.update(measure_clip_lumas(auto_long_paths, max_seconds=2.0, skip=lumas))
        if lumas:
            fx_cfg["clip_luma"] = lumas
            fx_cfg["brightness_target"] = AUTO_BRIGHTNESS_TARGET
            if len(lumas) < len(unique_keys):
                warnings.append("Auto brightness: %d clip(s) could not be measured; those clips keep the manual BCC Brightness." % (len(unique_keys) - len(lumas)))
        else:
            fx_cfg["auto_brightness"] = False
            warnings.append("Auto brightness is ON but no clip brightness could be measured (ffmpeg missing or clips unreadable); BCC Brightness uses the manual value.")

    job = {
        "schema": 1,
        "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "output_aep": out_aep,
        "audio_path": audio_path,
        "ffmpeg_path": find_ffmpeg(),
        "timeline": {
            "fps": fps,
            "duration": comp_duration,
            "audio_duration": duration,
            "total_frames": total_frames,
            "drop_frame": drop_frame,
            "outro_frame": outro_frame,
            "density": density,
            "offset_frames": offset_frames,
            "offset_ms": offset_ms,
            "bpm": float(audio.get("bpm") or 0.0),
            "phase_switch_category": phase_switch_cat,
        },
        "characters": {
            "A": {"name": disp_a, "form": form_a},
            "B": {"name": disp_b, "form": form_b},
        },
        "score": {
            "a": scores["score_a"],
            "b": scores["score_b"],
            "category_wins_a": scores["wins_a"],
            "category_wins_b": scores["wins_b"],
            "winner": winner_side,
            "winner_name": winner_name,
            "difficulty": difficulty,
            "score_order": score_order,
            "override": str(data.get("overall_winner") or "auto"),
            "tally_note": tally_note,
        },
        "categories": categories_cfg,
        "intro": {
            "blocks": intro_blocks_cfg,
            "labels": intro_labels,
            "watermark": {
                "text": clean_spaces(str(data.get("watermark_text") if data.get("watermark_text") is not None else "")),
            },
        },
        "slots": slots_cfg,
        "outro": outro_obj,
        "fx": fx_cfg,
        "mapping": {
            "root_comp": mapping["root_comp"],
        },
        "warnings": warnings,
        "style": style_spec.empty_style(),
    }
    return job


def _first_nonempty(lists: Sequence[Sequence[str]], label: str) -> List[str]:
    for files in lists:
        if files:
            return list(files)
    raise BuildError("No clips are available for %s." % label)


# ---------------------------------------------------------------------------
# Clip brightness measurement (for auto BCC Brightness matching)
# ---------------------------------------------------------------------------


def norm_clip_key(path: str) -> str:
    return str(path).replace("\\", "/").lower()


def find_ffmpeg() -> str:
    """Find the bundled ffmpeg executable for clip brightness sampling."""
    env = os.environ.get("VS_EDIT_FFMPEG", "").strip()
    if env and os.path.isfile(env):
        return env
    # Bundled imageio-ffmpeg binary (shipped with the installed app).
    try:
        import imageio_ffmpeg  # type: ignore
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    candidates = [
        os.path.join(app_paths.RESOURCE_DIR, "ffmpeg.exe"),
        os.path.join(app_paths.RESOURCE_DIR, "ffmpeg", "ffmpeg.exe"),
        os.path.join(app_paths.RESOURCE_DIR, "ffmpeg", "bin", "ffmpeg.exe"),
        os.path.join(app_paths.APP_DIR, "ffmpeg.exe"),
        os.path.join(app_paths.APP_DIR, "ffmpeg", "ffmpeg.exe"),
        os.path.join(app_paths.APP_DIR, "ffmpeg", "bin", "ffmpeg.exe"),
        r"C:\ffmpeg\bin\ffmpeg.exe",
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    which = shutil.which("ffmpeg")
    if which:
        return which
    return ""


def measure_clip_luma(path: str, ffmpeg: str = "", max_seconds: float = 2.0,
                      fps: float = 6.0, size: int = 48) -> Optional[float]:
    """Mean luma (0..1) of the first seconds of a clip, or None."""
    if not ffmpeg or not path or not os.path.isfile(path):
        return None
    frames = max(1, int(math.ceil(max_seconds * fps)))
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-i", path, "-t", "%.3f" % max_seconds,
        "-an", "-vf", "fps=%g,scale=%d:%d:flags=area,format=gray" % (fps, size, size),
        "-frames:v", str(frames), "-f", "rawvideo", "-",
    ]
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": 45}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, **kwargs)
    except Exception:
        return None
    data = proc.stdout or b""
    frame_bytes = size * size
    usable = len(data) - (len(data) % frame_bytes)
    if proc.returncode != 0 or usable < frame_bytes:
        return None
    try:
        import numpy as np
        mean_byte = float(np.frombuffer(data[:usable], dtype=np.uint8).mean())
    except Exception:
        chunk = data[:usable]
        mean_byte = sum(chunk) / float(len(chunk))
    # Video luma is limited range (16..235): map black..white to 0..1.
    luma = (mean_byte - 16.0) / 219.0
    if luma < 0.0:
        luma = 0.0
    if luma > 1.0:
        luma = 1.0
    return luma


def measure_clip_lumas(paths: Sequence[str], ffmpeg: str = "",
                       max_seconds: float = 2.0,
                       skip: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Measure every unique clip once. Keys match the JS normPath() form."""
    ffmpeg = ffmpeg or find_ffmpeg()
    out: Dict[str, float] = {}
    if not ffmpeg:
        return out
    seen = set(skip or {})
    todo = []
    for path in paths:
        key = norm_clip_key(path)
        if key in seen:
            continue
        seen.add(key)
        todo.append((key, path))
    if not todo:
        return out

    def sample(item):
        key, path = item
        return key, measure_clip_luma(path, ffmpeg, max_seconds=max_seconds)

    workers = min(4, len(todo))
    if workers == 1:
        results = [sample(todo[0])]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(sample, todo))
    for key, luma in results:
        if luma is not None:
            out[key] = round(luma, 4)
    return out


def strip_internal(job: dict) -> dict:
    return {k: v for k, v in job.items() if not str(k).startswith("_")}


def build_all(data: dict, mapping: dict) -> Tuple[dict, dict]:
    """Build the empty-project job config for the built-in plan; return (job, mapping)."""
    job = build_job_config(data, mapping)
    return job, mapping


# ---------------------------------------------------------------------------
# JSX writer
# ---------------------------------------------------------------------------


def job_config_json(job: dict) -> str:
    return json.dumps(strip_internal(job), indent=2, ensure_ascii=False)


def write_job_files(job: dict, work_dir: str) -> Tuple[str, str]:
    """Write job_config.json and build_edit.jsx into work_dir."""
    os.makedirs(work_dir, exist_ok=True)
    json_path = os.path.join(work_dir, "job_config.json")
    jsx_path = os.path.join(work_dir, "build_edit.jsx")
    with open(json_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(job_config_json(job) + "\n")
    jsx_text = generate_jsx(job)
    with open(jsx_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(jsx_text)
    return json_path, jsx_path


def generate_jsx(job: dict) -> str:
    """Return a complete ES3 ExtendScript with embedded JS config data."""
    public_job = strip_internal(job)
    config_js = json.dumps(public_job, ensure_ascii=True, separators=(",", ":"))
    config_js = config_js.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return (JS_RUNTIME.replace("__CONFIG_JSON__", config_js)
            .replace("__APP_VERSION_JSON__", json.dumps(APP_VERSION)))


# The runtime is kept as a raw string. It must remain strict ES3:
# no let/const, no arrow functions, no Array extras, no native JSON.
JS_RUNTIME = r'''/* GENERATED BY VS EDIT BUILDER */
/* After Effects 2020 ExtendScript (ES3). Do not add modern JS syntax here. */
(function () {
    // When launched with AfterFX.exe -r, After Effects quits after the script
    // ends unless this flag is false. Set it first so AE stays open.
    try {
        app.exitAfterLaunchAndEval = false;
    } catch (eExit) {}
    var CONFIG = __CONFIG_JSON__;
    var APP_VERSION = __APP_VERSION_JSON__;

    var SCRIPT_FILE = new File($.fileName);
    var LOG_FILE = new File(SCRIPT_FILE.parent.fsName + "/build_log.txt");
    var CLIP_STRETCH = 200;
    var logLines = [];
    var warningCount = 0;
    var suppressActive = false;
    var savedOutput = false;
    var outputFile = new File(CONFIG.output_aep);

    function pad2(n) {
        return n < 10 ? "0" + n : "" + n;
    }

    function stamp() {
        var d = new Date();
        return pad2(d.getHours()) + ":" + pad2(d.getMinutes()) + ":" + pad2(d.getSeconds());
    }

    function log(message) {
        logLines.push("[" + stamp() + "] " + message);
        flushLog();
    }

    function warn(message) {
        warningCount++;
        log("[WARN] " + message);
    }

    function flushLog() {
        try {
            LOG_FILE.encoding = "UTF-8";
            if (LOG_FILE.open("w")) {
                LOG_FILE.write(logLines.join("\n") + "\n");
                LOG_FILE.close();
            }
        } catch (eLog) {}
    }

    function fmtTime(t) {
        if (t === null || t === undefined || !isFinite(t)) {
            return "?";
        }
        var s = Math.abs(t);
        var m = Math.floor(s / 60);
        var sec = s - m * 60;
        var ss = sec.toFixed(2);
        if (sec < 10) {
            ss = "0" + ss;
        }
        return (t < 0 ? "-" : "") + m + ":" + ss;
    }

    function normPath(p) {
        return String(p).replace(/\\/g, "/").toLowerCase();
    }

    function fileExists(p) {
        try {
            return (new File(p)).exists;
        } catch (e) {
            return false;
        }
    }

    function textLines(s) {
        return String(s).replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
    }

    // ------------------------------------------------------------------
    // Project / item helpers
    // ------------------------------------------------------------------

    var footageCache = {};

    function findProjectFootage(path) {
        var key = normPath(path);
        var i;
        for (i = 1; i <= app.project.numItems; i++) {
            var item = null;
            try {
                item = app.project.item(i);
            } catch (eItem) {
                item = null;
            }
            if (!item || !(item instanceof FootageItem)) {
                continue;
            }
            var f = null;
            try {
                f = item.file;
            } catch (eFile) {
                f = null;
            }
            if (f) {
                try {
                    if (normPath(f.fsName) === key) {
                        return item;
                    }
                } catch (ePath) {}
            }
        }
        return null;
    }

    function safeImportName(path) {
        var name = "";
        try {
            name = String(new File(path).name);
        } catch (eName) {
            name = "clip.mp4";
        }
        name = name.replace(/\.[^.]*$/, "");
        name = name.replace(/[^A-Za-z0-9._-]+/g, "_");
        return name || "clip";
    }

    function runFfmpegCopy(ffmpeg, args) {
        if (!ffmpeg || typeof system === "undefined" || !system || !system.callSystem) {
            return false;
        }
        try {
            system.callSystem('"' + ffmpeg + '" ' + args);
            return true;
        } catch (eRun) {
            return false;
        }
    }

    // Fallback for clips that AE cannot read directly: make a clean copy with
    // ffmpeg in the temp folder, then import that copy.
    function importFootageCopy(path, label) {
        var ffmpeg = CONFIG.ffmpeg_path || "";
        if (!ffmpeg) {
            return null;
        }
        var cacheDir = null;
        try {
            cacheDir = new Folder(Folder.temp.fsName + "/VS_Edit_ImportCache");
            if (!cacheDir.exists) {
                cacheDir.create();
            }
        } catch (eDir) {
            cacheDir = null;
        }
        if (!cacheDir) {
            return null;
        }
        try {
            var oldFiles = cacheDir.getFiles();
            for (var oi = 0; oi < oldFiles.length; oi++) {
                try {
                    oldFiles[oi].remove();
                } catch (eOldFile) {}
            }
        } catch (eList) {}
        var stem = safeImportName(path);
        var attempts = [
            { suffix: "_remux.mp4", args: '-y -v error -nostdin -i "' + path + '" -map 0:v:0 -c copy -movflags +faststart' },
            { suffix: "_ae.mp4", args: '-y -v error -nostdin -i "' + path + '" -map 0:v:0 -c:v libx264 -preset veryfast -crf 16 -pix_fmt yuv420p -an -movflags +faststart' }
        ];
        for (var i = 0; i < attempts.length; i++) {
            var outFile = new File(cacheDir.fsName + "/" + stem + attempts[i].suffix);
            try {
                if (outFile.exists) {
                    outFile.remove();
                }
            } catch (eOld) {}
            var cmdArgs = attempts[i].args + ' "' + outFile.fsName + '"';
            if (!runFfmpegCopy(ffmpeg, cmdArgs)) {
                continue;
            }
            var ok = false;
            try {
                ok = outFile.exists && outFile.length > 0;
            } catch (eLen) {
                ok = false;
            }
            if (!ok) {
                continue;
            }
            try {
                var fixed = app.project.importFile(new ImportOptions(new File(outFile.fsName)));
                if (fixed) {
                    log("Import fallback: " + label + " was converted with ffmpeg because AE could not read the clip directly: " + outFile.fsName);
                    return fixed;
                }
            } catch (eImp) {}
        }
        return null;
    }

    function importFootage(path, label) {
        var key = normPath(path);
        if (footageCache[key]) {
            return footageCache[key];
        }
        if (!fileExists(path)) {
            throw new Error("Missing " + label + ": " + path);
        }
        var item = null;
        var firstError = "";
        try {
            item = app.project.importFile(new ImportOptions(new File(path)));
        } catch (e) {
            firstError = e.toString();
            try {
                item = app.project.importFile(new ImportOptions(new File(path)));
            } catch (eRetry) {
                item = null;
            }
            if (!item) {
                item = findProjectFootage(path);
            }
            if (!item) {
                item = importFootageCopy(path, label);
            }
        }
        if (!item) {
            throw new Error("After Effects could not import " + label + " (" + path + "): " + firstError);
        }
        footageCache[key] = item;
        return item;
    }

    // ------------------------------------------------------------------
    // Property traversal, keyframe shifting, text and framing helpers
    // ------------------------------------------------------------------

    function eachProperty(group, callback, prefix, depth) {
        if (!group || depth > 12) {
            return;
        }
        var count = 0;
        try {
            count = group.numProperties;
        } catch (eCount) {
            return;
        }
        for (var i = 1; i <= count; i++) {
            var p = null;
            try {
                p = group.property(i);
            } catch (eP) {
                p = null;
            }
            if (!p) {
                continue;
            }
            var pType = null;
            try {
                pType = p.propertyType;
            } catch (eType) {
                pType = null;
            }
            var isGroup = false;
            try {
                isGroup = (pType === PropertyType.INDEXED_GROUP || pType === PropertyType.NAMED_GROUP);
            } catch (eGroup) {
                isGroup = false;
            }
            var nm = "";
            try {
                nm = String(p.matchName || p.name || ("Property " + i));
            } catch (eName) {
                nm = "Property " + i;
            }
            var path = prefix ? (prefix + "/" + nm) : nm;
            if (isGroup) {
                eachProperty(p, callback, path, depth + 1);
            } else {
                callback(p, path);
            }
        }
    }

    function propHasExpression(prop) {
        try {
            return !!(prop.expressionEnabled && String(prop.expression || "").length > 0);
        } catch (e) {
            return false;
        }
    }

    function propKeyCount(prop) {
        try {
            return prop.numKeys || 0;
        } catch (e) {
            return 0;
        }
    }

    function keepKeysTranslate(prop, target, label) {
        if (!prop) {
            return;
        }
        if (propHasExpression(prop)) {
            warn("Left an existing expression on " + label + " to preserve motion; check its framing.");
            return;
        }
        var n = propKeyCount(prop);
        if (!n) {
            try {
                prop.setValue(target);
            } catch (e) {
                warn("Could not set a transform value on " + label + ": " + e.toString());
            }
            return;
        }
        var cur = getVector(prop, target);
        var dx = target[0] - cur[0];
        var dy = target[1] - cur[1];
        var dz = 0;
        if (target.length > 2 && cur.length > 2) {
            dz = target[2] - cur[2];
        }
        for (var k = 1; k <= n; k++) {
            try {
                var kv = getVector(prop.keyValue(k), cur);
                var nv = [kv[0] + dx, kv[1] + dy];
                if (kv.length > 2) {
                    nv.push(kv[2] + dz);
                }
                prop.setValueAtKey(k, nv);
            } catch (eK) {
                warn("Could not offset a transform key on " + label + ": " + eK.toString());
            }
        }
    }

    function keepKeysCoverScale(prop, coverScale, label) {
        if (!prop) {
            return;
        }
        if (propHasExpression(prop)) {
            warn("Left an existing expression on " + label + " instead of overwriting cover scale; check its framing.");
            return;
        }
        var n = propKeyCount(prop);
        var cur = getVector(prop, [100, 100, 100]);
        if (!n) {
            var staticVal = [coverScale, coverScale];
            if (cur.length > 2) {
                staticVal.push(cur[2]);
            }
            try {
                prop.setValue(staticVal);
            } catch (e) {
                warn("Could not set a scale value on " + label + ": " + e.toString());
            }
            return;
        }
        // Preserve zoom / shake keys: the smallest key covers the
        // frame and every other key keeps its relative motion (so a zoom-out
        // never exposes black bars).
        var minX = null;
        var minY = null;
        var q;
        for (q = 1; q <= n; q++) {
            try {
                var qv = getVector(prop.keyValue(q), cur);
                var ax = Math.abs(qv[0]);
                var ay = Math.abs(qv[1]);
                if (minX === null || ax < minX) {
                    minX = ax;
                }
                if (minY === null || ay < minY) {
                    minY = ay;
                }
            } catch (eMin) {}
        }
        var fx = coverScale / Math.max(minX === null ? 100 : minX, 0.01);
        var fy = coverScale / Math.max(minY === null ? 100 : minY, 0.01);
        for (var k = 1; k <= n; k++) {
            try {
                var kv = getVector(prop.keyValue(k), cur);
                var nv = [kv[0] * fx, kv[1] * fy];
                if (kv.length > 2) {
                    nv.push(kv[2]);
                }
                prop.setValueAtKey(k, nv);
            } catch (eK) {
                warn("Could not scale a transform key on " + label + ": " + eK.toString());
            }
        }
        log("Preserved " + n + " scale key(s) on " + label + " while applying cover framing.");
    }

    function transformProp(layer, matchName) {
        try {
            return layer.property("ADBE Transform Group").property(matchName);
        } catch (e) {
            return null;
        }
    }

    function getVector(prop, fallback) {
        if (!prop) {
            return fallback;
        }
        try {
            var v = prop.value;
            if (v && typeof v.length === "number") {
                return v;
            }
        } catch (e) {}
        return fallback;
    }

    function fitTextLayer(layer, comp, atTime, label) {
        var rect = null;
        try {
            rect = layer.sourceRectAtTime(atTime, false);
        } catch (e) {
            rect = null;
        }
        if (!rect || !(rect.width > 0)) {
            return;
        }
        var fitRatio = 0.9;
        try {
            if (CONFIG.style && CONFIG.style.text_style && CONFIG.style.text_style.fit_width_ratio !== undefined) {
                fitRatio = Number(CONFIG.style.text_style.fit_width_ratio);
            }
        } catch (eRatio) {}
        var limit = comp.width * fitRatio;
        var scaleProp = transformProp(layer, "ADBE Scale");
        if (!scaleProp) {
            return;
        }
        var sc = getVector(scaleProp, [100, 100]);
        var sx = Number(sc[0]);
        var sy = Number(sc[1]);
        if (!isFinite(sx) || !isFinite(sy) || sx <= 0 || sy <= 0) {
            return;
        }
        var shownWidth = rect.width * sx / 100;
        if (shownWidth <= limit) {
            return;
        }
        var ratio = limit / shownWidth;
        var nKeys = 0;
        try {
            nKeys = scaleProp.numKeys;
        } catch (eN) {
            nKeys = 0;
        }
        if (nKeys > 0) {
            for (var k = 1; k <= nKeys; k++) {
                try {
                    var kv = scaleProp.keyValue(k);
                    var nv = [kv[0] * ratio, kv[1] * ratio];
                    if (kv.length > 2) {
                        nv.push(kv[2]);
                    }
                    scaleProp.setValueAtKey(k, nv);
                } catch (eK) {}
            }
        } else {
            try {
                if (scaleProp.expressionEnabled) {
                    scaleProp.expression = "";
                }
            } catch (eExpr) {}
            var nv2 = [sx * ratio, sy * ratio];
            if (sc.length > 2) {
                nv2.push(sc[2]);
            }
            try {
                scaleProp.setValue(nv2);
            } catch (eSet) {
                warn("Could not scale down overflowing text on " + label + ": " + eSet.toString());
                return;
            }
        }
        log("Text fit: '" + label + "' was " + Math.round(ratio * 1000) / 10 + "% of the 90% width limit; scaled down by " + (Math.round(ratio * 1000) / 10) + "%.");
    }

    // ------------------------------------------------------------------
    // Precomp deep clone and footage leaf replacement
    // ------------------------------------------------------------------

    // ------------------------------------------------------------------
    // Precomp cache: one cloned precomp per clip + role + FX signature
    // ------------------------------------------------------------------

    var precompCache = {};
    var precompStats = { hits: 0, misses: 0 };
    var autoBrightApplied = 0;

    function fxSignature() {
        var fx = CONFIG.fx || {};
        var bright = fx.bcc_brightness === undefined ? 0 : Number(fx.bcc_brightness);
        var contrast = fx.bcc_contrast === undefined ? -16 : Number(fx.bcc_contrast);
        return "stretch" + CLIP_STRETCH + "|pm|bb" + bright + "|bc" + contrast;
    }

    function coverAndCenterLeaf(leaf, media, targetW, targetH, side, rootW, rootH, label) {
        var parentComp = leaf.containingComp;
        var pw = parentComp.width;
        var ph = parentComp.height;
        var rect = null;
        try {
            rect = leaf.sourceRectAtTime(0, false);
        } catch (e) {
            rect = null;
        }
        var rw = rect && rect.width > 0 ? rect.width : media.width;
        var rh = rect && rect.height > 0 ? rect.height : media.height;
        if (!(rw > 0) || !(rh > 0)) {
            throw new Error("Footage has no dimensions: " + label);
        }
        var scale = Math.max(targetW / rw, targetH / rh) * 100;
        scale = Math.ceil(scale * 1000) / 1000 + 0.01;

        var anchorX = rect ? rect.left + rect.width / 2 : rw / 2;
        var anchorY = rect ? rect.top + rect.height / 2 : rh / 2;

        var anchorProp = transformProp(leaf, "ADBE Anchor Point");
        var scaleProp = transformProp(leaf, "ADBE Scale");
        var posProp = transformProp(leaf, "ADBE Position");

        var curAnchor = getVector(anchorProp, [0, 0, 0]);
        var anchorVal = [anchorX, anchorY];
        if (curAnchor.length > 2) {
            anchorVal.push(curAnchor[2]);
        }
        keepKeysTranslate(anchorProp, anchorVal, label + " anchor point");

        keepKeysCoverScale(scaleProp, scale, label + " scale");

        var curPos = getVector(posProp, [pw / 2, ph / 2, 0]);
        var px = pw / 2;
        var py = ph / 2;
        if (side === "A" || side === "B") {
            var fullLike = Math.abs(pw - rootW) <= Math.max(2, rootW * 0.01) && Math.abs(ph - rootH) <= Math.max(2, rootH * 0.01);
            if (fullLike) {
                px = pw / 2;
                py = side === "A" ? ph * 0.25 : ph * 0.75;
            }
        }
        var posVal = [px, py];
        if (curPos.length > 2) {
            posVal.push(curPos[2]);
        }
        keepKeysTranslate(posProp, posVal, label + " position");
    }

    function computeOffset(footageDur, reuseIndex, needDur, label) {
        // Every clip starts at its first frame and plays at 0.5x speed
        // (stretch 200%). A clip only needs needDur/2 seconds of source.
        // Fallback: stretch more if the clip is shorter than that.
        var offset = 0;
        var stretch = CLIP_STRETCH;
        var sourceNeeded = needDur * 100 / stretch;
        if (footageDur < sourceNeeded - 0.0001) {
            stretch = Math.ceil((needDur * 100) / Math.max(footageDur, 0.001)) + 2;
            if (stretch > 10000) {
                stretch = 10000;
                warn(label + ": clip is much shorter than its slot; stretch capped at 10000%. The last frames of this slot may freeze.");
            }
            warn(label + ": clip is shorter than its 0.5x slot (" + Math.round(footageDur * 100) / 100 + "s available, " + Math.round(sourceNeeded * 100) / 100 + "s needed); stretched to " + stretch + "% to cover the slot.");
        }
        return { offset: offset, stretch: stretch };
    }

    // ------------------------------------------------------------------
    // Original layer capture and generated layer factories
    // ------------------------------------------------------------------

    var rootComp = null;
    var rootFps = 60;
    var rootW = 1440;
    var rootH = 2560;

    function secondsFromFrames(frames) {
        return frames / rootFps;
    }

    // ------------------------------------------------------------------
    // Build
    // ------------------------------------------------------------------

    // ------------------------------------------------------------------
    // FX normalization: BCC Brightness-Contrast, Pixel Motion frame blending
    // and Twixtor off.
    // ------------------------------------------------------------------

    function normFxName(value) {
        return String(value || "").toLowerCase().replace(/[^a-z0-9]/g, "");
    }

    function findEffectParam(fx, wanted) {
        var found = null;
        eachProperty(fx, function (prop, path) {
            if (found) {
                return;
            }
            var nm = "";
            var mn = "";
            try {
                nm = normFxName(prop.name);
            } catch (eName) {}
            try {
                mn = normFxName(prop.matchName);
            } catch (eMatch) {}
            for (var i = 0; i < wanted.length; i++) {
                if (nm === wanted[i] || mn === wanted[i]) {
                    found = prop;
                    return;
                }
            }
        }, "", 0);
        return found;
    }

    function round3(value) {
        if (typeof value !== "number" || !isFinite(value)) {
            return String(value);
        }
        return Math.round(value * 1000) / 1000;
    }

    function setEffectNumber(fx, wanted, target, label, where) {
        var prop = findEffectParam(fx, wanted);
        if (!prop) {
            warn("Effect parameter '" + wanted[0] + "' was not found on " + label + " (" + where + "); value was not changed.");
            return false;
        }
        var before = null;
        try {
            before = prop.value;
        } catch (eBefore) {}
        var keyCount = 0;
        try {
            keyCount = prop.numKeys || 0;
        } catch (eKeys) {}
        try {
            for (var k = keyCount; k >= 1; k--) {
                prop.removeKey(k);
            }
        } catch (eRemove) {}
        if (propHasExpression(prop)) {
            try {
                prop.expression = "";
                prop.expressionEnabled = false;
                warn("Cleared an existing expression on '" + wanted[0] + "' for " + label + " (" + where + ") before normalizing.");
            } catch (eExpr) {}
        }
        try {
            prop.setValue(target);
        } catch (eSet) {
            warn("Could not set '" + wanted[0] + "' on " + label + " (" + where + "): " + eSet.toString());
            return false;
        }
        var after = null;
        try {
            after = prop.value;
        } catch (eAfter) {}
        if (before !== target || after !== target || keyCount > 0) {
            log("FX: " + label + ": " + where + ": " + round3(before) + " -> " + target +
                (keyCount > 0 ? " (" + keyCount + " key(s) removed)" : "") + ".");
        }
        return true;
    }

    // ------------------------------------------------------------------
    // Auto BCC Brightness matching
    // ------------------------------------------------------------------

    function clamp01(v) {
        if (v < 0) {
            return 0;
        }
        if (v > 1) {
            return 1;
        }
        return v;
    }

    function clipBaseName(path) {
        var s = String(path);
        var slash = Math.max(s.lastIndexOf(String.fromCharCode(92)), s.lastIndexOf("/"));
        return slash >= 0 ? s.substring(slash + 1) : s;
    }

    function footagePathsInComp(comp, out, depth, stack, belowIndex) {
        if (!comp || depth > 10) {
            return;
        }
        var cname = "";
        try {
            cname = String(comp.name);
        } catch (eN) {
            cname = "?";
        }
        for (var s = 0; s < stack.length; s++) {
            if (stack[s] === cname) {
                return;
            }
        }
        var nextStack = stack.slice(0);
        nextStack.push(cname);
        var n = 0;
        try {
            n = comp.numLayers;
        } catch (eL) {
            return;
        }
        for (var i = 1; i <= n; i++) {
            if (belowIndex > 0 && i <= belowIndex) {
                continue;
            }
            var l = null;
            try {
                l = comp.layer(i);
            } catch (eC) {}
            if (!l) {
                continue;
            }
            var isAdj = false;
            try {
                isAdj = !!l.adjustmentLayer;
            } catch (eA) {}
            if (isAdj) {
                continue;
            }
            var src = null;
            try {
                src = l.source;
            } catch (eS) {}
            if (!src) {
                continue;
            }
            if (src instanceof CompItem) {
                footagePathsInComp(src, out, depth + 1, nextStack, 0);
            } else if (src instanceof FootageItem) {
                var hasVideo = true;
                try {
                    hasVideo = l.hasVideo;
                } catch (eV) {}
                var fp = null;
                try {
                    fp = src.file ? src.file.fsName : null;
                } catch (eF) {}
                if (hasVideo && fp) {
                    out.push(fp);
                }
            }
        }
    }

    function layerClipPaths(comp, layer, layerIndex) {
        var out = [];
        var isAdj = false;
        try {
            isAdj = !!layer.adjustmentLayer;
        } catch (eA) {}
        var src = null;
        try {
            src = layer.source;
        } catch (eS) {}
        if (isAdj) {
            footagePathsInComp(comp, out, 0, [], layerIndex);
        } else if (src instanceof CompItem) {
            footagePathsInComp(src, out, 0, [], 0);
        } else if (src instanceof FootageItem) {
            var fp = null;
            try {
                fp = src.file ? src.file.fsName : null;
            } catch (eF) {}
            if (fp) {
                out.push(fp);
            }
        }
        return out;
    }

    // Auto BCC Brightness. Target: post-BCC luma (after BCC Contrast, before
    // the later effects). The reference edit's manual BCC Brightness values
    // land the clips around 0.32-0.45, so the target is 0.39.
    function autoAdjustBccBrightness(bccEffect, comp, layer, layerIndex, wantContrast, where) {
        var fx = CONFIG.fx || {};
        var lumaMap = fx.clip_luma || {};
        var target = Number(fx.brightness_target);
        if (!(target > 0) || !isFinite(target)) {
            return false;
        }
        var baseBright = fx.bcc_brightness === undefined ? 0 : Number(fx.bcc_brightness);
        var paths = layerClipPaths(comp, layer, layerIndex);
        var sum = 0;
        var count = 0;
        var names = [];
        for (var p = 0; p < paths.length; p++) {
            var key = normPath(paths[p]);
            if (lumaMap.hasOwnProperty(key)) {
                var lv = Number(lumaMap[key]);
                if (isFinite(lv)) {
                    sum += lv;
                    count++;
                    names.push(clipBaseName(paths[p]) + "=" + round3(lv));
                }
            }
        }
        if (!count) {
            return false;
        }
        var srcLuma = sum / count;
        // Contrast (default -16) shifts luma around mid-gray.
        var cGain = 1 + wantContrast / 100;
        if (!(cGain > 0.1)) {
            cGain = 0.1;
        }
        var lc = clamp01(0.5 + (srcLuma - 0.5) * cGain);
        var bright = baseBright + (target - lc) * 100;
        if (bright > 60) {
            bright = 60;
        }
        if (bright < -60) {
            bright = -60;
        }
        bright = Math.round(bright * 10) / 10;
        if (!setEffectNumber(bccEffect, ["brightness", "bccbrightness"], bright, "BCC Brightness", where)) {
            return false;
        }
        autoBrightApplied++;
        var finalLuma = clamp01(lc + bright / 100);
        log("Auto brightness: " + where + ": clips [" + names.join(", ") + "], source luma=" + round3(srcLuma) +
            ", after-BCC luma=" + round3(lc) + " -> " + round3(lc + bright / 100) +
            ", target=" + round3(target) + " -> BCC Brightness=" + bright +
            " (estimated post-BCC luma=" + round3(finalLuma) + ").");
        return true;
    }

    // If the output path already holds a file, pick name (1).aep, name (2).aep,
    // ... so an existing project is never replaced.
    function pickUniqueOutputFile(file) {
        if (!file.exists) {
            return file;
        }
        var fsName = file.fsName;
        var slash = Math.max(fsName.lastIndexOf("/"), fsName.lastIndexOf("\\"));
        var dot = fsName.lastIndexOf(".");
        var stem = fsName;
        var ext = "";
        if (dot > slash) {
            stem = fsName.substring(0, dot);
            ext = fsName.substring(dot);
        }
        // Drop an existing " (1)", " (2)", ... suffix so numbering never nests
        // into "name (1) (1).aep"; pick the first free number instead.
        while (/ \([0-9]+\)$/.test(stem)) {
            stem = stem.replace(/ \([0-9]+\)$/, "");
        }
        var n = 1;
        while (n < 1000) {
            var cand = new File(stem + " (" + n + ")" + ext);
            if (!cand.exists) {
                return cand;
            }
            n++;
        }
        return new File(stem + " (" + (new Date().getTime()) + ")" + ext);
    }

    // ------------------------------------------------------------------
    // Empty-project build (stage 4: intro + split slots + win slots + slot FX)
    // ------------------------------------------------------------------

    var EMP_GRADE_LAYER_NAME = "Color Grading + Twixtor";
    var EMP_TEST_CLIP_PREFIX = "Grade Test Clip | ";
    var EMP_SPLIT_PRECOMP_PREFIX = "Split Slot ";
    var EMP_CATEGORY_PREFIX = "Category | ";
    var EMP_WIN_PRECOMP_PREFIX = "Win Slot ";
    var EMP_WIN_PREFIX = "Win | ";
    var EMP_INTRO_PRECOMP_PREFIX = "Intro Slot ";
    var EMP_INTRO_LAYER_NAME_FALLBACK = "Intro 1";
    var empSplitMaxDur = {};
    var empWinMaxDur = {};
    var gradedBccLayers = 0;
    var empSplitPrecompSeq = 0;
    var empWinPrecompSeq = 0;
    var empIntroPrecompSeq = 0;

    function empIntroLayerName() {
        var spec = (CONFIG.style && CONFIG.style.intro_slot) ? CONFIG.style.intro_slot : null;
        if (spec && spec.root_layer_name) {
            return String(spec.root_layer_name);
        }
        return EMP_INTRO_LAYER_NAME_FALLBACK;
    }

    function empValueText(v) {
        if (v !== null && typeof v === "object" && typeof v.length === "number") {
            var parts = [];
            for (var i = 0; i < v.length; i++) {
                parts.push(String(v[i]));
            }
            return "[" + parts.join(", ") + "]";
        }
        return String(v);
    }

    function empValuesMatch(got, want) {
        if (typeof want === "number") {
            if (typeof got !== "number" || !isFinite(got) || !isFinite(want)) {
                return false;
            }
            var d = Math.abs(got - want);
            return d <= 0.001 || d <= Math.abs(want) * 0.0001 + 0.0001;
        }
        if (want !== null && typeof want === "object" && typeof want.length === "number") {
            if (got === null || typeof got !== "object" || typeof got.length !== "number") {
                return false;
            }
            var sameLength = (got.length === want.length);
            var alphaOnly = (!sameLength && ((got.length === 3 && want.length === 4) || (got.length === 4 && want.length === 3)));
            if (!sameLength && !alphaOnly) {
                return false;
            }
            var count = Math.min(got.length, want.length, 3);
            if (sameLength) {
                count = Math.min(got.length, want.length);
            }
            for (var i = 0; i < count; i++) {
                if (!empValuesMatch(Number(got[i]), Number(want[i]))) {
                    return false;
                }
            }
            return true;
        }
        return String(got) === String(want);
    }

    function empFindLeafByMatchName(group, matchName, depth) {
        if (!group || depth > 8) {
            return null;
        }
        var count = 0;
        try {
            count = group.numProperties || 0;
        } catch (eCount) {
            return null;
        }
        for (var i = 1; i <= count; i++) {
            var p = null;
            try {
                p = group.property(i);
            } catch (eProp) {
                p = null;
            }
            if (!p) {
                continue;
            }
            var mn = "";
            try {
                mn = String(p.matchName || "");
            } catch (eMatch) {
                mn = "";
            }
            if (mn === matchName) {
                return p;
            }
            var child = empFindLeafByMatchName(p, matchName, depth + 1);
            if (child) {
                return child;
            }
        }
        return null;
    }

    function empFindLeafByName(group, wantedName, depth) {
        if (!group || depth > 8) {
            return null;
        }
        var count = 0;
        try {
            count = group.numProperties || 0;
        } catch (eCount) {
            return null;
        }
        for (var i = 1; i <= count; i++) {
            var p = null;
            try {
                p = group.property(i);
            } catch (eProp) {
                p = null;
            }
            if (!p) {
                continue;
            }
            var nm = "";
            try {
                nm = String(p.name || "");
            } catch (eName) {
                nm = "";
            }
            if (nm === wantedName) {
                return p;
            }
            var child = empFindLeafByName(p, wantedName, depth + 1);
            if (child) {
                return child;
            }
        }
        return null;
    }

    function empIsHiddenError(text) {
        return /property or a parent property is hidden/i.test(String(text || ""));
    }

    function empIsExpectedHidden(matchName) {
        var list = (CONFIG.style && CONFIG.style.expected_hidden_params) ? CONFIG.style.expected_hidden_params : [];
        for (var i = 0; i < list.length; i++) {
            if (String(list[i]) === String(matchName)) {
                return true;
            }
        }
        return false;
    }

    function empSetParamValue(prop, want, label, where, allowHiddenSkip, matchName) {
        var attempts = [want];
        if (want !== null && typeof want === "object" && typeof want.length === "number") {
            if (want.length === 4) {
                attempts.push([want[0], want[1], want[2]]);
            } else if (want.length === 3) {
                attempts.push([want[0], want[1], want[2], 1]);
            }
        }
        var lastError = "";
        var got = null;
        var allHidden = true;
        for (var i = 0; i < attempts.length; i++) {
            lastError = "";
            try {
                prop.setValue(attempts[i]);
            } catch (eSet) {
                lastError = eSet.toString();
                if (!empIsHiddenError(lastError)) {
                    allHidden = false;
                }
                continue;
            }
            allHidden = false;
            got = null;
            try {
                got = prop.value;
            } catch (eGet) {
                got = null;
            }
            if (got === null || empValuesMatch(got, want)) {
                return true;
            }
        }
        if (!lastError && got !== null) {
            lastError = "After Effects kept " + empValueText(got) + " instead of " + empValueText(want) + ".";
        }
        if (allHidden && allowHiddenSkip) {
            // AE can read hidden plugin properties but refuses to set them.
            // Hidden controls are inactive in the plugin mode stored in the
            // dump (for example Sapphire S_Sharpen Sharpen Width when the
            // detail-size controls are active), so the dump value is kept in
            // style_spec for reference and skipped here.
            var currentText = "unreadable";
            try {
                currentText = empValueText(prop.value);
            } catch (eCur) {
                currentText = "unreadable";
            }
            var skipMsg = "Style value skipped: " + label + " on " + where + " is hidden by the plugin in this mode (dump value " +
                empValueText(want) + ", current " + currentText + ").";
            if (empIsExpectedHidden(matchName)) {
                log(skipMsg + " Expected hidden control.");
            } else {
                warn(skipMsg + " This control is not in the expected hidden list; check the plugin mode.");
            }
            return false;
        }
        throw new Error("Could not set " + label + " on " + where + " to " + empValueText(want) +
            " from style_spec.py: " + lastError);
    }

    function empRenameEffect(fx, wantedName, where) {
        var current = "";
        try {
            current = String(fx.name || "");
        } catch (eName) {
            current = "";
        }
        var curNorm = current.replace(/^\s+|\s+$/g, "");
        var wantNorm = String(wantedName).replace(/^\s+|\s+$/g, "");
        if (curNorm === wantNorm) {
            return;
        }
        try {
            fx.name = String(wantedName);
            var got = "";
            try {
                got = String(fx.name || "");
            } catch (eGot) {
                got = "";
            }
            if (got.replace(/^\s+|\s+$/g, "") !== wantNorm) {
                warn("Could not rename effect '" + current + "' to '" + wantedName + "' on " + where + " (name is now '" + got + "').");
            }
        } catch (eRename) {
            warn("Could not rename effect '" + current + "' to '" + wantedName + "' on " + where + ": " + eRename.toString());
        }
    }

    function empInstalledEffectSet() {
        try {
            var list = app.effects;
            if (!list || typeof list.length !== "number") {
                return null;
            }
            var found = {};
            for (var i = 0; i < list.length; i++) {
                var e = list[i];
                if (!e) {
                    continue;
                }
                var mn = "";
                try {
                    mn = String(e.matchName || "");
                } catch (eMatch) {
                    mn = "";
                }
                if (mn) {
                    found["m:" + mn] = true;
                    found["n:" + normFxName(mn)] = true;
                }
            }
            return found;
        } catch (eList) {
            return null;
        }
    }

    function empInstalledFontSet() {
        try {
            var fonts = app.fonts;
            if (!fonts) {
                return null;
            }
            var all = fonts.allFonts;
            if (!all || typeof all.length !== "number") {
                return null;
            }
            var found = {};
            function addFont(f) {
                if (!f) {
                    return;
                }
                var ps = "";
                try {
                    ps = String(f.postScriptName || "");
                } catch (ePs) {
                    ps = "";
                }
                if (ps) {
                    found[ps.toLowerCase()] = true;
                }
            }
            for (var i = 0; i < all.length; i++) {
                var fam = all[i];
                if (!fam) {
                    continue;
                }
                if (typeof fam !== "string" && typeof fam.length === "number") {
                    for (var j = 0; j < fam.length; j++) {
                        addFont(fam[j]);
                    }
                } else {
                    addFont(fam);
                }
            }
            return found;
        } catch (eFonts) {
            return null;
        }
    }

    function empRegistryFontText() {
        // AE 2020 has no app.fonts. Read the Windows font registry instead.
        if (typeof system === "undefined" || !system || !system.callSystem) {
            return null;
        }
        var bs = String.fromCharCode(92);
        var sub = "SOFTWARE" + bs + "Microsoft" + bs + "Windows NT" + bs + "CurrentVersion" + bs + "Fonts";
        var hives = ["HKLM", "HKCU"];
        var all = "";
        var gotAny = false;
        for (var i = 0; i < hives.length; i++) {
            var cmd = 'reg query "' + hives[i] + bs + sub + '"';
            var out = "";
            try {
                out = system.callSystem(cmd);
            } catch (eReg) {
                out = "";
            }
            if (out) {
                all += "\n" + String(out);
                gotAny = true;
            }
        }
        if (!gotAny) {
            return null;
        }
        return all.toLowerCase();
    }

    function empRequiredFontsMissing(reqFonts) {
        var installed = empInstalledFontSet();
        if (installed) {
            var missingByApi = [];
            for (var i = 0; i < reqFonts.length; i++) {
                var psName = String(reqFonts[i].postscript_name);
                if (!installed[psName.toLowerCase()]) {
                    missingByApi.push(reqFonts[i].family + " " + reqFonts[i].style + " (" + psName + ")");
                }
            }
            return missingByApi;
        }
        var regText = empRegistryFontText();
        if (regText === null) {
            return null;
        }
        var missingByReg = [];
        for (var f = 0; f < reqFonts.length; f++) {
            // Require the exact style name before the type suffix, so
            // "Century Gothic Bold Italic (TrueType)" does not match Bold.
            var needle = (String(reqFonts[f].family) + " " + String(reqFonts[f].style)).toLowerCase() + " (";
            if (regText.indexOf(needle) < 0) {
                missingByReg.push(reqFonts[f].family + " " + reqFonts[f].style + " (" + reqFonts[f].postscript_name + ")");
            }
        }
        return missingByReg;
    }

    function empCheckPreflight() {
        var style = CONFIG.style;
        if (!style) {
            throw new Error("The job config has no style_spec data. Re-export the JSX from the app.");
        }
        var installed = empInstalledEffectSet();
        if (!installed) {
            throw new Error("After Effects could not read its installed effect list, so plugins cannot be checked. Install the required plugins and run the build again.");
        }
        var missingFx = [];
        var req = style.required_effects || [];
        for (var i = 0; i < req.length; i++) {
            var mn = String(req[i].match_name);
            if (!installed["m:" + mn] && !installed["n:" + normFxName(mn)]) {
                missingFx.push(req[i].name + " (" + mn + ", " + req[i].plugin + ")");
            }
        }
        if (missingFx.length) {
            throw new Error("Missing required effect/plugin(s):\n" + missingFx.join("\n") +
                "\nInstall or enable these plugins in After Effects 2020, then build again.");
        }
        var reqFonts = style.fonts || [];
        var missingFonts = empRequiredFontsMissing(reqFonts);
        if (missingFonts === null) {
            var needList = [];
            for (var nf = 0; nf < reqFonts.length; nf++) {
                needList.push(reqFonts[nf].family + " " + reqFonts[nf].style + " (" + reqFonts[nf].postscript_name + ")");
            }
            throw new Error("After Effects could not check installed fonts (app.fonts is not available in AE 2020 and the Windows font registry could not be read). Install these fonts, allow script file access in Preferences > Scripting & Expressions, restart After Effects 2020, then build again. Required font(s):\n" + needList.join("\n"));
        }
        if (missingFonts.length) {
            throw new Error("Missing required font(s):\n" + missingFonts.join("\n") +
                "\nInstall these fonts, restart After Effects 2020, then build again.");
        }
    }

    function empValidateConfig() {
        var out = String(CONFIG.output_aep || "");
        if (!out) {
            throw new Error("Output .aep path is empty.");
        }
        if (!/\.aep$/i.test(out)) {
            throw new Error("Output file must end with .aep.");
        }
        var outParent = null;
        try {
            outParent = new File(out).parent;
        } catch (eParent) {
            outParent = null;
        }
        if (!outParent || !outParent.exists) {
            throw new Error("Output folder does not exist: " + (outParent ? outParent.fsName : out));
        }
        var style = CONFIG.style;
        if (!style || !style.grade || !style.grade.effects || !style.grade.looks) {
            throw new Error("The color grade data is missing from style_spec.py.");
        }
        if (!style.split_slot || !style.split_slot.precomp || !style.split_slot.root_transform) {
            throw new Error("The split slot data is missing from style_spec.py.");
        }
        if (!style.win_slot || !style.win_slot.precomp || !style.win_slot.root_transform) {
            throw new Error("The win slot data is missing from style_spec.py.");
        }
        if (!style.intro_slot || !style.intro_slot.precomp || !style.intro_slot.root_transform ||
            !style.intro_slot.precomp.grade_layer_name) {
            throw new Error("The intro slot data is missing from style_spec.py.");
        }
        if (!style.category_fx || !style.category_fx.keys || !style.category_fx.params) {
            throw new Error("The slot FX data is missing from style_spec.py.");
        }
        var preSpec = style.split_slot.precomp;
        if (Number(preSpec.clip_speed_stretch) !== CLIP_STRETCH) {
            throw new Error("Split clip stretch in style_spec.py is " + preSpec.clip_speed_stretch + "%; expected " + CLIP_STRETCH + "% (0.5x speed).");
        }
        if (Math.abs(Number(preSpec.width) - Number(style.root_comp.width)) > 0.001 ||
            Math.abs(Number(preSpec.height) - Number(style.root_comp.height)) > 0.001) {
            throw new Error("Split precomp size in style_spec.py does not match the main comp size.");
        }
        if (Math.abs(Number(preSpec.frame_rate) - Number(CONFIG.timeline.fps)) > 0.001) {
            throw new Error("Split precomp frame rate in style_spec.py (" + preSpec.frame_rate + ") does not match the edit frame rate (" + CONFIG.timeline.fps + ").");
        }
        var winPreSpec = style.win_slot.precomp;
        if (Number(winPreSpec.clip_speed_stretch) !== CLIP_STRETCH) {
            throw new Error("Win clip stretch in style_spec.py is " + winPreSpec.clip_speed_stretch + "%; expected " + CLIP_STRETCH + "% (0.5x speed).");
        }
        if (Math.abs(Number(winPreSpec.width) - Number(style.root_comp.width)) > 0.001 ||
            Math.abs(Number(winPreSpec.height) - Number(style.root_comp.height)) > 0.001) {
            throw new Error("Win precomp size in style_spec.py does not match the main comp size.");
        }
        if (!(Number(winPreSpec.frame_rate) > 0)) {
            throw new Error("Win precomp frame rate in style_spec.py is invalid.");
        }
        if (!(Number(winPreSpec.duration) > 0)) {
            throw new Error("Win precomp duration in style_spec.py is invalid.");
        }
        var introPreSpec = style.intro_slot.precomp;
        if (Number(introPreSpec.clip_speed_stretch) !== CLIP_STRETCH) {
            throw new Error("Intro clip stretch in style_spec.py is " + introPreSpec.clip_speed_stretch + "%; expected " + CLIP_STRETCH + "% (0.5x speed).");
        }
        if (Math.abs(Number(introPreSpec.width) - Number(style.root_comp.width)) > 0.001 ||
            Math.abs(Number(introPreSpec.height) - Number(style.root_comp.height)) > 0.001) {
            throw new Error("Intro precomp size in style_spec.py does not match the main comp size.");
        }
        if (Math.abs(Number(introPreSpec.frame_rate) - Number(CONFIG.timeline.fps)) > 0.001) {
            throw new Error("Intro precomp frame rate in style_spec.py (" + introPreSpec.frame_rate + ") does not match the edit frame rate (" + CONFIG.timeline.fps + ").");
        }
        if (!style.intro_slot.root_layer_name) {
            throw new Error("Intro root layer name is missing from style_spec.py.");
        }
        if (style.intro_slot.root_layer_label === undefined || style.intro_slot.root_layer_label === null ||
            introPreSpec.grade_layer_label === undefined || introPreSpec.grade_layer_label === null ||
            introPreSpec.clip_layer_label === undefined || introPreSpec.clip_layer_label === null) {
            throw new Error("An intro layer label is missing from style_spec.py.");
        }
        if (!(Number(introPreSpec.pixel_aspect) > 0) || !(Number(introPreSpec.target_width) > 0) ||
            !(Number(introPreSpec.target_height) > 0)) {
            throw new Error("Intro precomp pixel aspect or clip target size in style_spec.py is invalid.");
        }
        if (!introPreSpec.top_center || introPreSpec.top_center.length < 2 ||
            !introPreSpec.bottom_center || introPreSpec.bottom_center.length < 2) {
            throw new Error("Intro clip centers are missing from style_spec.py.");
        }
        empLayerQualityFromDump(style.intro_slot.root_layer_quality, "style_spec.py intro root layer");
        empFrameBlendingTypeFromDump(style.intro_slot.root_layer_frame_blending_type, "style_spec.py intro root layer");
        empLayerQualityFromDump(introPreSpec.clip_quality, "style_spec.py intro clip layer");
        empFrameBlendingTypeFromDump(introPreSpec.clip_frame_blending_type, "style_spec.py intro clip layer");
        if (!style.outro_slot || !style.outro_slot.root_layer_name) {
            throw new Error("The outro slot data is missing from style_spec.py.");
        }
        if (Number(style.outro_slot.clip_speed_stretch) !== CLIP_STRETCH) {
            throw new Error("Outro clip stretch in style_spec.py is " + style.outro_slot.clip_speed_stretch + "%; expected " + CLIP_STRETCH + "% (0.5x speed).");
        }
        empLayerQualityFromDump(style.outro_slot.root_layer_quality, "style_spec.py outro hero");
        empFrameBlendingTypeFromDump(style.outro_slot.root_layer_frame_blending_type, "style_spec.py outro hero");
        if (!style.outro_fx || !style.outro_fx.layer_name || !style.outro_fx.effect_match_name ||
            !style.outro_fx.exposure_match_name || !style.outro_fx.params || !style.outro_fx.keys || style.outro_fx.keys.length !== 2) {
            throw new Error("The outro FX data is missing from style_spec.py.");
        }
        if (!style.text_style || !style.text_style.role_configs || !style.text_style.tracking_animator ||
            !style.text_style.subline_animators || style.text_style.subline_animators.length !== 2) {
            throw new Error("The text style data is missing from style_spec.py.");
        }
        var vRoles = ["intro_a", "intro_b", "category", "win", "outro", "watermark"];
        for (var vri = 0; vri < vRoles.length; vri++) {
            var vRole = style.text_style.role_configs[vRoles[vri]];
            if (!vRole || !vRole.layer_name_prefix || vRole.justification === undefined || !vRole.position ||
                !vRole.anchor_point || !vRole.scale || vRole.rotation === undefined || vRole.opacity === undefined) {
                throw new Error("Text role '" + vRoles[vri] + "' is incomplete in style_spec.py.");
            }
        }
        if (!(Number(style.text_style.primary_size) > 0) || !(Number(style.text_style.role_configs.watermark.fontSize) > 0)) {
            throw new Error("Text font sizes in style_spec.py are invalid.");
        }
        if (!style.text_effects || style.text_effects.length !== 5 ||
            !style.text_effect_order || style.text_effect_order.length !== 5) {
            throw new Error("The text effect stack in style_spec.py is incomplete (expected 5 effects).");
        }
        for (var vte = 0; vte < style.text_effects.length; vte++) {
            if (String(style.text_effects[vte].name) !== String(style.text_effect_order[vte]) ||
                !style.text_effects[vte].params || !style.text_effects[vte].params.length) {
                throw new Error("Text effect slot " + (vte + 1) + " does not match the dump order in style_spec.py.");
            }
        }
        if (!style.text_effect_variants || !style.text_effect_variants.watermark) {
            throw new Error("The watermark text effect variant is missing from style_spec.py.");
        }
        if (!style.fade_layers || !style.fade_layers.fade_in || !style.fade_layers.fade_out) {
            throw new Error("The fade layer data is missing from style_spec.py.");
        }
        var vFades = [style.fade_layers.fade_in, style.fade_layers.fade_out];
        for (var vfi = 0; vfi < vFades.length; vfi++) {
            var vF = vFades[vfi];
            if (!vF.name || !vF.rect_group_name || !vF.rect_size || !vF.rect_position || vF.rect_roundness === undefined ||
                !vF.group_position || !vF.group_anchor || !vF.group_scale || vF.group_opacity === undefined ||
                !vF.fill_color || vF.fill_opacity === undefined || !vF.stroke_color || vF.stroke_opacity === undefined ||
                vF.stroke_width === undefined || !vF.opacity_keys || vF.opacity_keys.length !== 2) {
                throw new Error("Fade layer '" + vF.name + "' is incomplete in style_spec.py.");
            }
            empLayerQualityFromDump(vF.quality, "style_spec.py fade layer");
            empFrameBlendingTypeFromDump(vF.frame_blending_type, "style_spec.py fade layer");
        }
        var vTotalFrames = Number(CONFIG.timeline.total_frames);
        if (!(vTotalFrames > 0)) {
            vTotalFrames = Math.round(Number(CONFIG.timeline.duration) * Number(CONFIG.timeline.fps));
        }
        if (!(vTotalFrames > Number(style.fade_layers.fade_out.frames_before_end))) {
            throw new Error("The edit is too short for the " + style.fade_layers.fade_out.frames_before_end + "-frame fade out.");
        }
        if (!style.audio_layer || !style.audio_layer.name) {
            throw new Error("The audio layer data is missing from style_spec.py.");
        }
        empLayerQualityFromDump(style.audio_layer.quality, "style_spec.py audio layer");
        empFrameBlendingTypeFromDump(style.audio_layer.frame_blending_type, "style_spec.py audio layer");
        var looksPath = String(style.looks_preset || "");
        if (!looksPath || !fileExists(looksPath)) {
            throw new Error("Missing required asset: Looks preset (assets/looks1.ffx). Expected file: " + (looksPath || "(empty)"));
        }
        if (!CONFIG.slots || !CONFIG.slots.length) {
            throw new Error("The edit plan has no slots. Check the audio beat grid and categories.");
        }
        var catSlots = empCategorySlots();
        if (!catSlots.length) {
            throw new Error("The edit plan has no category split slots. Check the audio beat grid and categories.");
        }
        var winSlots = empWinSlots();
        if (!winSlots.length) {
            throw new Error("The edit plan has no win slots. Check the audio beat grid and categories.");
        }
        var introPlan = CONFIG.intro || {};
        var introPlanBlocks = introPlan.blocks || [];
        if (!introPlanBlocks.length) {
            throw new Error("The edit plan has no intro block.");
        }
        var missingClips = [];
        var checkLabels = introPlan.labels || [];
        var haveLabelA = false;
        var haveLabelB = false;
        for (var cli = 0; cli < checkLabels.length; cli++) {
            if (checkLabels[cli] && String(checkLabels[cli].role) === "A" && String(checkLabels[cli].text || "")) {
                haveLabelA = true;
            }
            if (checkLabels[cli] && String(checkLabels[cli].role) === "B" && String(checkLabels[cli].text || "")) {
                haveLabelB = true;
            }
        }
        if (!haveLabelA || !haveLabelB) {
            throw new Error("The edit plan must have intro label text for character A and B.");
        }
        var outroCheck = CONFIG.outro || {};
        if (!outroCheck.clip || !outroCheck.clip.path) {
            throw new Error("The edit plan has no outro clip.");
        }
        if (!(Number(outroCheck.end_frame) > Number(outroCheck.start_frame))) {
            throw new Error("Outro timing is invalid: " + outroCheck.start_frame + "-" + outroCheck.end_frame + " frames.");
        }
        if (!outroCheck.texts || !outroCheck.texts.length || !outroCheck.texts[0] || !String(outroCheck.texts[0].text || "")) {
            throw new Error("The edit plan has no outro winner text.");
        }
        if (!fileExists(outroCheck.clip.path)) {
            missingClips.push("Outro clip: " + outroCheck.clip.path);
        }
        var audioCheck = String(CONFIG.audio_path || "");
        if (!audioCheck) {
            throw new Error("The song audio path is empty.");
        }
        if (!fileExists(audioCheck)) {
            missingClips.push("Song audio: " + audioCheck);
        }
        for (var ci = 0; ci < catSlots.length; ci++) {
            var cs = catSlots[ci];
            var sides = ["A", "B"];
            for (var si = 0; si < sides.length; si++) {
                var sideKey = sides[si];
                var clip = cs.clips ? cs.clips[sideKey] : null;
                if (!clip || !clip.path) {
                    throw new Error("Category '" + cs.text + "' has no Character " + sideKey + " split clip.");
                }
                if (!fileExists(clip.path)) {
                    missingClips.push("Category '" + cs.text + "' Character " + sideKey + ": " + clip.path);
                }
            }
        }
        for (var wi = 0; wi < winSlots.length; wi++) {
            var ws = winSlots[wi];
            var wClip = ws.clips ? ws.clips.F : null;
            if (!wClip || !wClip.path) {
                throw new Error("Win slot " + (ws.category_index + 1) + " has no winning clip.");
            }
            if (!fileExists(wClip.path)) {
                missingClips.push("Win slot " + (ws.category_index + 1) + ": " + wClip.path);
            }
        }
        for (var ii = 0; ii < introPlanBlocks.length; ii++) {
            var ib = introPlanBlocks[ii];
            var introSides = ["A", "B"];
            for (var is = 0; is < introSides.length; is++) {
                var introSide = introSides[is];
                var iClip = ib.clips ? ib.clips[introSide] : null;
                if (!iClip || !iClip.path) {
                    throw new Error("Intro has no Character " + introSide + " intro clip.");
                }
                if (!fileExists(iClip.path)) {
                    missingClips.push("Intro Character " + introSide + ": " + iClip.path);
                }
            }
        }
        if (missingClips.length) {
            throw new Error("Missing clip file(s) before build:\n" + missingClips.join("\n"));
        }
    }

    function empDeselectAllLayers(comp) {
        if (!comp) {
            return;
        }
        var n = 0;
        try {
            n = comp.numLayers;
        } catch (eN) {
            n = 0;
        }
        for (var i = 1; i <= n; i++) {
            var layer = null;
            try {
                layer = comp.layer(i);
            } catch (eL) {
                layer = null;
            }
            if (!layer) {
                continue;
            }
            try {
                layer.selected = false;
            } catch (eSel) {
            }
        }
    }

    function empApplyLooksPreset(comp, layer, where) {
        var grade = CONFIG.style.grade;
        var looks = grade.looks;
        var presetPath = String(CONFIG.style.looks_preset || "");
        if (!presetPath || !fileExists(presetPath)) {
            throw new Error("Missing required asset: Looks preset (assets/looks1.ffx). Expected file: " + (presetPath || "(empty)"));
        }
        var presetFile = new File(presetPath);
        var parade = null;
        try {
            parade = layer.property("ADBE Effect Parade");
        } catch (eP) {
            parade = null;
        }
        if (!parade) {
            throw new Error("The grading layer has no effect parade on " + where + ".");
        }
        var beforeLayers = 0;
        try {
            beforeLayers = comp.numLayers;
        } catch (eBL) {
            beforeLayers = 0;
        }
        var beforeCount = 0;
        try {
            beforeCount = parade.numProperties || 0;
        } catch (eBC) {
            beforeCount = 0;
        }
        // applyPreset applies to the selected layers of the comp. Deselect all
        // layers first, then select only this grading layer.
        empDeselectAllLayers(comp);
        log("Looks preset: deselected all layers in comp '" + comp.name + "'; selecting only layer '" + layer.name + "'.");
        try {
            comp.openInViewer();
        } catch (eView) {
        }
        var selectErr = null;
        try {
            layer.selected = true;
        } catch (eSel) {
            selectErr = eSel;
        }
        if (selectErr) {
            empDeselectAllLayers(comp);
            throw new Error("Could not select the grading layer before applyPreset on " + where + ": " + selectErr.toString());
        }
        var applyErr = null;
        try {
            layer.applyPreset(presetFile);
        } catch (eApply) {
            applyErr = eApply;
        }
        empDeselectAllLayers(comp);
        if (applyErr) {
            throw new Error("Could not apply Looks preset '" + presetPath + "' on " + where + ": " + applyErr.toString());
        }
        var afterLayers = 0;
        try {
            afterLayers = comp.numLayers;
        } catch (eAL) {
            afterLayers = 0;
        }
        if (afterLayers !== beforeLayers) {
            throw new Error("Looks preset created or removed layers in comp '" + comp.name + "' (layers " + beforeLayers + " -> " + afterLayers + "). Only the grading layer must be selected and looks1.ffx must contain only Looks.");
        }
        var afterCount = 0;
        try {
            afterCount = parade.numProperties || 0;
        } catch (eAC) {
            afterCount = 0;
        }
        if (afterCount !== beforeCount + 1) {
            var nowNames = [];
            for (var n = 1; n <= afterCount; n++) {
                try {
                    nowNames.push(String(parade.property(n).name || ("Effect " + n)));
                } catch (eName) {
                    nowNames.push("Effect " + n);
                }
            }
            throw new Error("Looks preset on " + where + " added " + (afterCount - beforeCount) + " effect(s); expected 1 (Looks). Effects now: [" + nowNames.join(", ") + "]. Check assets/looks1.ffx.");
        }
        var looksFx = null;
        var looksIndex = 0;
        var looksMatches = 0;
        for (var i = 1; i <= afterCount; i++) {
            var fx = null;
            try {
                fx = parade.property(i);
            } catch (eFx) {
                fx = null;
            }
            if (!fx) {
                continue;
            }
            var mn = "";
            try {
                mn = String(fx.matchName || "");
            } catch (eMn) {
                mn = "";
            }
            if (normFxName(mn) === normFxName(String(looks.match_name))) {
                looksFx = fx;
                looksIndex = i;
                looksMatches++;
            }
        }
        if (looksMatches !== 1 || !looksFx) {
            throw new Error("Looks preset did not leave exactly one Looks effect (" + looks.match_name + ") on " + where + " (found " + looksMatches + "). Check assets/looks1.ffx.");
        }
        empRenameEffect(looksFx, String(looks.name), where);
        var wantedSlot = Number(looks.slot);
        if (looksIndex !== wantedSlot) {
            log("Looks preset: Looks landed in effect slot " + looksIndex + " on " + where + "; moving it to slot " + wantedSlot + " to keep dump order.");
            var moveErr = null;
            try {
                looksFx.moveTo(wantedSlot);
            } catch (eMoveLooks) {
                moveErr = eMoveLooks;
            }
            if (moveErr) {
                throw new Error("Looks landed in effect slot " + looksIndex + " on " + where + "; expected slot " + wantedSlot + " and could not be moved: " + moveErr.toString());
            }
            looksFx = null;
            looksIndex = 0;
            looksMatches = 0;
            var nowCount = 0;
            try {
                nowCount = parade.numProperties || 0;
            } catch (eNowCount) {
                nowCount = 0;
            }
            for (var li = 1; li <= nowCount; li++) {
                var lfx = null;
                try {
                    lfx = parade.property(li);
                } catch (eLfx) {
                    lfx = null;
                }
                if (!lfx) {
                    continue;
                }
                var lmn = "";
                try {
                    lmn = String(lfx.matchName || "");
                } catch (eLmn) {
                    lmn = "";
                }
                if (normFxName(lmn) === normFxName(String(looks.match_name))) {
                    looksFx = lfx;
                    looksIndex = li;
                    looksMatches++;
                }
            }
            if (looksMatches !== 1 || !looksFx || looksIndex !== wantedSlot) {
                throw new Error("Looks ended up in effect slot " + looksIndex + " on " + where + "; expected slot " + wantedSlot + " after moving. Check the grade stack order and assets/looks1.ffx.");
            }
        }
        var looksEnabled = true;
        try {
            looksEnabled = (looksFx.enabled !== false);
        } catch (eEn) {
            looksEnabled = true;
        }
        if (looks.enabled !== false && !looksEnabled) {
            throw new Error("Looks is disabled on " + where + " after applying the preset.");
        }
        var strengthProp = empFindLeafByMatchName(looksFx, String(looks.strength_match_name), 0);
        if (!strengthProp) {
            strengthProp = empFindLeafByName(looksFx, "Strength", 0);
        }
        if (!strengthProp) {
            throw new Error("The Looks Strength parameter was not found on " + where + ".");
        }
        var strength = null;
        try {
            strength = Number(strengthProp.value);
        } catch (eStrength) {
            strength = null;
        }
        if (strength === null || !isFinite(strength) || Math.abs(strength - Number(looks.strength)) > 0.001) {
            throw new Error("Looks Strength on " + where + " is " + empValueText(strength) + "; expected " + looks.strength + " from the dump. Check assets/looks1.ffx.");
        }
        log("Looks preset: applied assets/looks1.ffx to comp '" + comp.name + "', layer '" + layer.name + "' at effect slot " + looksIndex + " (" + looks.match_name + ", Strength=" + round3(strength) + ").");
    }

    // The one color-grade function. Every graded layer calls this function.
    // It adds the effects in dump order, sets style_spec.py values, sets BCC
    // Brightness (auto or manual), applies Looks from assets/looks1.ffx, and
    // checks the final effect slots.
    function applyColorGrade(layer, where) {
        if (!layer) {
            throw new Error("Color grade layer is missing on " + where + ".");
        }
        var grade = (CONFIG.style && CONFIG.style.grade) ? CONFIG.style.grade : null;
        if (!grade || !grade.effects || !grade.effects.length || !grade.looks) {
            throw new Error("The color grade spec is missing from style_spec.py.");
        }
        var comp = null;
        try {
            comp = layer.containingComp;
        } catch (eComp) {
            comp = null;
        }
        if (!comp) {
            throw new Error("Could not find the comp for the grading layer on " + where + ".");
        }
        var parade = null;
        try {
            parade = layer.property("ADBE Effect Parade");
        } catch (eP) {
            parade = null;
        }
        if (!parade) {
            throw new Error("The grading layer has no effect parade on " + where + ".");
        }
        var preCount = 0;
        try {
            preCount = parade.numProperties || 0;
        } catch (ePre) {
            preCount = 0;
        }
        if (preCount > 0) {
            throw new Error("Color grade expects a layer with no effects, but " + where + " already has " + preCount + " effect(s).");
        }
        var effects = grade.effects;
        var orderNames = [];
        var i;
        var j;
        for (i = 0; i < effects.length; i++) {
            var fxSpec = effects[i];
            var fx = null;
            var addErr = null;
            try {
                fx = parade.addProperty(String(fxSpec.match_name));
            } catch (eAdd) {
                fx = null;
                addErr = eAdd;
            }
            if (!fx) {
                throw new Error("Could not add effect '" + fxSpec.name + "' (matchName '" + fxSpec.match_name + "') on " + where +
                    ". The plugin may be missing or disabled in After Effects." + (addErr ? " (" + addErr.toString() + ")" : ""));
            }
            var actualMatch = "";
            try {
                actualMatch = String(fx.matchName || "");
            } catch (eAm) {
                actualMatch = "";
            }
            if (normFxName(actualMatch) !== normFxName(String(fxSpec.match_name))) {
                throw new Error("Effect slot " + (i + 1) + " on " + where + " is '" + actualMatch + "'; expected '" + fxSpec.match_name + "'.");
            }
            empRenameEffect(fx, String(fxSpec.name), where);
            var params = fxSpec.params || [];
            var hiddenSkipped = 0;
            for (j = 0; j < params.length; j++) {
                var pSpec = params[j];
                var prop = empFindLeafByMatchName(fx, String(pSpec.match_name), 0);
                if (!prop) {
                    throw new Error("Grade parameter '" + pSpec.name + "' (" + pSpec.match_name + ") was not found on effect '" + fxSpec.name + "' on " + where + ". Check the plugin version.");
                }
                if (empSetParamValue(prop, pSpec.value, "effect '" + fxSpec.name + "' parameter '" + pSpec.name + "' (" + pSpec.match_name + ")", where, true, String(pSpec.match_name)) === false) {
                    hiddenSkipped++;
                }
            }
            if (fxSpec.bcc_brightness === true) {
                var wantContrast = -16;
                for (j = 0; j < params.length; j++) {
                    if (String(params[j].name) === "Contrast") {
                        wantContrast = Number(params[j].value);
                    }
                }
                var autoDone = false;
                try {
                    autoDone = autoAdjustBccBrightness(fx, comp, layer, layer.index, wantContrast, where);
                } catch (eAuto) {
                    warn("Auto brightness failed on " + where + ": " + eAuto.toString());
                    autoDone = false;
                }
                if (!autoDone) {
                    var fxSettings = CONFIG.fx || {};
                    var manualBright = (fxSettings.bcc_brightness === undefined) ? 0 : Number(fxSettings.bcc_brightness);
                    var brightProp = empFindLeafByMatchName(fx, String(grade.bcc_brightness_match_name), 0);
                    if (!brightProp) {
                        throw new Error("BCC Brightness parameter (" + grade.bcc_brightness_match_name + ") was not found on " + where + ".");
                    }
                    empSetParamValue(brightProp, manualBright, "BCC Brightness (" + grade.bcc_brightness_match_name + ")", where);
                    log("Color grade: " + where + ": BCC Brightness set to manual value " + round3(manualBright) + ".");
                }
            }
            var wantEnabled = (fxSpec.enabled !== false);
            try {
                if (fx.enabled !== wantEnabled) {
                    fx.enabled = wantEnabled;
                }
            } catch (eEn) {
                throw new Error("Could not set enabled=" + wantEnabled + " on effect '" + fxSpec.name + "' on " + where + ": " + eEn.toString());
            }
            orderNames.push(String(fxSpec.name).replace(/^\s+|\s+$/g, "") + (wantEnabled ? "" : " (disabled)") +
                (hiddenSkipped ? " [" + hiddenSkipped + " hidden value(s) skipped]" : ""));
        }
        empApplyLooksPreset(comp, layer, where);
        var expectedCount = effects.length + 1;
        var finalCount = 0;
        try {
            finalCount = parade.numProperties || 0;
        } catch (eCount) {
            finalCount = 0;
        }
        if (finalCount !== expectedCount) {
            throw new Error("Color grade on " + where + " has " + finalCount + " effect(s); expected " + expectedCount + ".");
        }
        for (i = 0; i < effects.length; i++) {
            var slotFx = null;
            try {
                slotFx = parade.property(i + 1);
            } catch (eSlot) {
                slotFx = null;
            }
            if (!slotFx) {
                throw new Error("Color grade slot " + (i + 1) + " is missing on " + where + ".");
            }
            var slotMatch = "";
            try {
                slotMatch = String(slotFx.matchName || "");
            } catch (eSm) {
                slotMatch = "";
            }
            if (normFxName(slotMatch) !== normFxName(String(effects[i].match_name))) {
                throw new Error("Color grade slot " + (i + 1) + " on " + where + " is '" + slotMatch + "'; expected '" + effects[i].match_name + "'.");
            }
            var wantEn = (effects[i].enabled !== false);
            var gotEn = true;
            try {
                gotEn = (slotFx.enabled !== false);
            } catch (eGe) {
                gotEn = true;
            }
            if (gotEn !== wantEn) {
                throw new Error("Color grade slot " + (i + 1) + " on " + where + " has enabled=" + gotEn + "; expected " + wantEn + ".");
            }
        }
        var looksSlot = Number(grade.looks.slot);
        var looksAtSlot = null;
        try {
            looksAtSlot = parade.property(looksSlot);
        } catch (eLs) {
            looksAtSlot = null;
        }
        if (!looksAtSlot) {
            throw new Error("Looks is not in effect slot " + looksSlot + " on " + where + ".");
        }
        var looksMatch = "";
        try {
            looksMatch = String(looksAtSlot.matchName || "");
        } catch (eLm) {
            looksMatch = "";
        }
        if (normFxName(looksMatch) !== normFxName(String(grade.looks.match_name))) {
            throw new Error("Effect slot " + looksSlot + " on " + where + " is '" + looksMatch + "'; expected Looks ('" + grade.looks.match_name + "').");
        }
        log("Color grade: " + where + ": applied [" + orderNames.join(", ") + ", Looks] in dump order; Looks is in slot " + looksSlot + " of " + finalCount + ".");
        gradedBccLayers++;
    }

    function empCategorySlots() {
        var out = [];
        if (!CONFIG.slots) {
            return out;
        }
        for (var i = 0; i < CONFIG.slots.length; i++) {
            var s = CONFIG.slots[i];
            if (s && s.kind === "category") {
                out.push(s);
            }
        }
        return out;
    }

    function empWinSlots() {
        var out = [];
        if (!CONFIG.slots) {
            return out;
        }
        for (var i = 0; i < CONFIG.slots.length; i++) {
            var s = CONFIG.slots[i];
            if (s && s.kind === "win") {
                out.push(s);
            }
        }
        return out;
    }

    function empSetWorkArea(comp, wantDuration, where) {
        var compDur = 0;
        try {
            compDur = Number(comp.duration);
        } catch (eD) {
            compDur = 0;
        }
        var wa = Number(wantDuration);
        if (!(wa > 0)) {
            wa = compDur;
        }
        if (compDur > 0.0005 && wa > compDur - 0.0005) {
            wa = compDur - 0.0005;
        }
        if (!(wa > 0)) {
            wa = 0.02;
        }
        try {
            comp.workAreaStart = 0;
        } catch (eStart) {}
        try {
            comp.workAreaDuration = wa;
        } catch (eWa1) {
            try {
                comp.workAreaDuration = Math.max(0.02, wa - 1 / rootFps);
            } catch (eWa2) {
                warn("Could not set work area on " + where + ": " + eWa2.toString());
            }
        }
    }

    function empLayerQualityFromDump(value, where) {
        var n = Number(value);
        if (n === 4614) {
            return LayerQuality.BEST;
        }
        throw new Error("Unsupported layer quality value " + String(value) + " from style_spec.py on " + where +
            " (built dump uses 4614 = Best).");
    }

    function empFrameBlendingTypeFromDump(value, where) {
        var n = Number(value);
        if (n === 4012) {
            return FrameBlendingType.NO_FRAME_BLEND;
        }
        if (n === 4014) {
            return FrameBlendingType.PIXEL_MOTION;
        }
        throw new Error("Unsupported frame blending type value " + String(value) + " from style_spec.py on " + where +
            " (built dump uses 4012 = off, 4014 = Pixel Motion).");
    }

    function empSetLayerLabel(layer, labelValue, where) {
        try {
            layer.label = Number(labelValue);
        } catch (eLabel) {
            warn("Could not set label " + String(labelValue) + " on " + where + ": " + eLabel.toString());
        }
    }

    function empSetTransformValue(layer, matchName, want, where, allowHidden) {
        var group = null;
        try {
            group = layer.property("ADBE Transform Group");
        } catch (eGroup) {
            group = null;
        }
        if (!group) {
            throw new Error("Transform group missing on " + where + ".");
        }
        var prop = null;
        try {
            prop = group.property(matchName);
        } catch (eProp) {
            prop = null;
        }
        if (!prop) {
            throw new Error("Transform property " + matchName + " missing on " + where + ".");
        }
        try {
            if (want !== null && typeof want === "object" && typeof want.length === "number") {
                var cur = prop.value;
                var curLen = (cur !== null && typeof cur === "object" && typeof cur.length === "number") ? cur.length : want.length;
                var target = [];
                var i;
                for (i = 0; i < curLen; i++) {
                    target.push(i < want.length ? Number(want[i]) : 0);
                }
                prop.setValue(target);
                var got = prop.value;
                for (i = 0; i < target.length; i++) {
                    if (!empValuesMatch(Number(got[i]), target[i])) {
                        throw new Error("After Effects kept " + empValueText(got) + " instead of " + empValueText(target));
                    }
                }
            } else {
                prop.setValue(Number(want));
                if (!empValuesMatch(Number(prop.value), Number(want))) {
                    throw new Error("After Effects kept " + empValueText(prop.value) + " instead of " + empValueText(want));
                }
            }
        } catch (eSet) {
            if (allowHidden && empIsHiddenError(eSet.toString())) {
                // AE refuses to set hidden transform properties. Audio-only
                // layers have no visible transform, so their anchor, position,
                // scale, rotation and opacity stay hidden/default. Keep the
                // dump values in style_spec and log what the layer reports.
                var currentText = "unreadable";
                try {
                    currentText = empValueText(prop.value);
                } catch (eCur) {
                    currentText = "unreadable";
                }
                var skipMsg = "Style value skipped: " + matchName + " on " + where + " is hidden for this layer type (dump value " +
                    empValueText(want) + ", current " + currentText + ").";
                if (currentText === empValueText(want)) {
                    log(skipMsg + " The current value matches the dump.");
                } else {
                    warn(skipMsg + " After Effects will not set this hidden value.");
                }
                return;
            }
            throw new Error("Could not set " + matchName + " on " + where + " from style_spec.py: " + eSet.toString());
        }
    }

    function empApplyTransformSpec(layer, spec, where, allowHidden) {
        empSetTransformValue(layer, "ADBE Anchor Point", spec.anchor_point, where, allowHidden);
        empSetTransformValue(layer, "ADBE Position", spec.position, where, allowHidden);
        empSetTransformValue(layer, "ADBE Scale", spec.scale, where, allowHidden);
        empSetTransformValue(layer, "ADBE Rotate Z", spec.rotation, where, allowHidden);
        empSetTransformValue(layer, "ADBE Opacity", spec.opacity, where, allowHidden);
    }

    function empAddAdjustmentLayer(comp, name, inT, outT, labelValue, where) {
        var rootSpec = CONFIG.style.root_comp;
        var solidDur = Number(outT);
        if (comp === rootComp) {
            try {
                solidDur = Number(rootComp.duration);
            } catch (eRD) {
                solidDur = Number(outT);
            }
        }
        if (!(solidDur > 0)) {
            throw new Error("Cannot create adjustment layer '" + name + "' on " + where + ": duration is invalid.");
        }
        var layer = null;
        try {
            // LayerCollection.addSolid is the AE 2020 API that creates both the
            // solid footage item and the layer. Each adjustment layer gets its
            // own solid item; no ItemCollection.addSolid call is used.
            layer = comp.layers.addSolid(rootSpec.bg_color, name, rootW, rootH, 1, solidDur);
        } catch (eAdd) {
            throw new Error("Could not add adjustment layer '" + name + "' to " + where + ": " + eAdd.toString());
        }
        if (!layer) {
            throw new Error("Could not add adjustment layer '" + name + "' to " + where + ".");
        }
        try {
            layer.adjustmentLayer = true;
            layer.name = name;
            layer.inPoint = inT;
            layer.outPoint = outT;
            layer.enabled = true;
        } catch (ePrep) {
            throw new Error("Could not prepare adjustment layer '" + name + "' on " + where + ": " + ePrep.toString());
        }
        try {
            layer.quality = LayerQuality.BEST;
        } catch (eQ) {
            warn("Could not set Best quality on adjustment layer '" + name + "' on " + where + ": " + eQ.toString());
        }
        empSetLayerLabel(layer, labelValue, where + " layer '" + name + "'");
        return layer;
    }

    function empAddHalfClipLayer(comp, clip, side, compDur, preSpec, kindLabel, where) {
        if (!clip || !clip.path) {
            throw new Error("Missing " + kindLabel + " for character " + side + " on " + where + ".");
        }
        var footage = importFootage(clip.path, where + " side " + side);
        var footageDur = 0;
        try {
            footageDur = Number(footage.duration);
        } catch (eDur) {
            footageDur = 0;
        }
        if (!(footageDur > 0.01)) {
            throw new Error("Clip has an invalid duration: " + clip.path);
        }
        var layer = null;
        try {
            layer = comp.layers.add(footage);
        } catch (eAdd) {
            throw new Error("Could not add " + kindLabel + " " + clip.path + " on " + where + ": " + eAdd.toString());
        }
        if (!layer) {
            throw new Error("Could not add " + kindLabel + " " + clip.path + " on " + where + ".");
        }
        try {
            layer.name = clipBaseName(clip.path);
        } catch (eName) {}
        try {
            layer.audioEnabled = false;
        } catch (eAudio) {}
        try {
            if (layer.timeRemapEnabled) {
                layer.timeRemapEnabled = false;
            }
        } catch (eRemap) {}
        var plan = computeOffset(footageDur, 0, compDur, where + " side " + side + " (" + clip.path + ")");
        try {
            layer.stretch = plan.stretch;
            layer.startTime = 0;
            layer.inPoint = 0;
            layer.outPoint = compDur;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set " + kindLabel + " timing on " + where + " side " + side + ": " + eTime.toString());
        }
        empSetLayerLabel(layer, preSpec.clip_layer_label, where + " side " + side);
        try {
            layer.quality = empLayerQualityFromDump(preSpec.clip_quality, where + " side " + side);
        } catch (eQ) {
            warn("Could not set clip quality on " + where + " side " + side + ": " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(preSpec.clip_frame_blending_type, where + " side " + side);
            if (comp.frameBlending !== true) {
                comp.frameBlending = true;
            }
        } catch (ePm) {
            warn("Could not set Pixel Motion on " + where + " side " + side + ": " + ePm.toString());
        }
        coverAndCenterLeaf(layer, footage, Number(preSpec.target_width), Number(preSpec.target_height), side, rootW, rootH, where + " side " + side);
        // Exact half-frame centers from the built dump (top half A, bottom half B).
        var center = (side === "A") ? preSpec.top_center : preSpec.bottom_center;
        empSetTransformValue(layer, "ADBE Position", center, where + " side " + side + " position");
        var kindCap = kindLabel.charAt(0).toUpperCase() + kindLabel.substring(1);
        log(kindCap + " " + side + " on " + comp.name + ": '" + clipBaseName(clip.path) + "', stretch=" + plan.stretch +
            "%, quality=" + String(layer.quality) + ", frameBlendingType=" + String(layer.frameBlendingType) +
            ", position=" + empValueText(center) + ".");
        return layer;
    }

    function empSplitCacheKey(slot) {
        var spec = CONFIG.style.split_slot;
        var pre = spec.precomp;
        var rt = spec.root_transform;
        var parts = [];
        parts.push("role=category");
        parts.push("mode=split");
        parts.push("emptySplit=1");
        parts.push("frame=" + rootW + "x" + rootH);
        parts.push("fx=" + fxSignature());
        parts.push("stretch=" + pre.clip_speed_stretch);
        parts.push("precomp=" + pre.width + "x" + pre.height + "@" + pre.frame_rate);
        parts.push("target=" + pre.target_width + "x" + pre.target_height);
        parts.push("anchor=" + rt.anchor_point.join(","));
        parts.push("position=" + rt.position.join(","));
        parts.push("scale=" + rt.scale.join(","));
        parts.push("top=" + pre.top_center.join(","));
        parts.push("bottom=" + pre.bottom_center.join(","));
        parts.push("A=" + normPath(slot.clips.A.path));
        parts.push("B=" + normPath(slot.clips.B.path));
        return parts.join(";");
    }

    function empPlanSplitPrecompSizes(catSlots) {
        empSplitMaxDur = {};
        for (var i = 0; i < catSlots.length; i++) {
            var slot = catSlots[i];
            var startT = secondsFromFrames(slot.start_frame);
            var endT = secondsFromFrames(slot.end_frame);
            var dur = endT - startT;
            var key = empSplitCacheKey(slot);
            var end = dur + 1 / rootFps;
            if (!(empSplitMaxDur[key] > end)) {
                empSplitMaxDur[key] = end;
            }
            log("Split slot " + (i + 1) + ": '" + slot.text + "' " + fmtTime(startT) + "-" + fmtTime(endT) +
                "s, A='" + clipBaseName(slot.clips.A.path) + "', B='" + clipBaseName(slot.clips.B.path) + "'.");
        }
    }

    function empGetOrCreateSplitPrecomp(slot, where) {
        var spec = CONFIG.style.split_slot;
        var pre = spec.precomp;
        if (Math.abs(Number(pre.width) - rootW) > 0.001 || Math.abs(Number(pre.height) - rootH) > 0.001) {
            throw new Error("Split precomp size in style_spec.py (" + pre.width + "x" + pre.height +
                ") does not match the main comp (" + rootW + "x" + rootH + ").");
        }
        var key = empSplitCacheKey(slot);
        var cached = precompCache[key];
        if (cached) {
            precompStats.hits++;
            log("Precomp cache HIT #" + precompStats.hits + ": " + where + " reuses '" + cached.comp.name + "'.");
            return cached.comp;
        }
        precompStats.misses++;
        empSplitPrecompSeq++;
        var preName = EMP_SPLIT_PRECOMP_PREFIX + empSplitPrecompSeq;
        var needDur = empSplitMaxDur[key];
        if (!(needDur > 0)) {
            needDur = (secondsFromFrames(slot.end_frame) - secondsFromFrames(slot.start_frame)) + 1 / rootFps;
        }
        var comp = null;
        try {
            comp = app.project.items.addComp(preName, Number(pre.width), Number(pre.height), Number(pre.pixel_aspect), needDur, Number(pre.frame_rate));
        } catch (eComp) {
            throw new Error("Could not create split precomp '" + preName + "' on " + where + ": " + eComp.toString());
        }
        if (!comp) {
            throw new Error("Could not create split precomp '" + preName + "' on " + where + ".");
        }
        try {
            comp.bgColor = pre.bg_color;
        } catch (eBg) {
            warn("Could not set background on split precomp '" + preName + "': " + eBg.toString());
        }
        try {
            comp.motionBlur = (pre.motion_blur === true);
        } catch (eMb) {
            warn("Could not set motion blur on split precomp '" + preName + "': " + eMb.toString());
        }
        try {
            comp.frameBlending = (pre.frame_blending === true);
        } catch (eFb) {
            warn("Could not set frame blending on split precomp '" + preName + "': " + eFb.toString());
        }
        var actualDur = needDur;
        try {
            actualDur = Number(comp.duration);
        } catch (eDur) {
            actualDur = needDur;
        }
        if (!(actualDur > 0)) {
            actualDur = needDur;
        }
        empSetWorkArea(comp, actualDur, "split precomp '" + preName + "'");
        // Add B first, then A, then the grade layer, so the layer order is
        // grade (1), Character A top (2), Character B bottom (3), as in the dump.
        empAddHalfClipLayer(comp, slot.clips.B, "B", actualDur, pre, "split clip", "split precomp '" + preName + "'");
        empAddHalfClipLayer(comp, slot.clips.A, "A", actualDur, pre, "split clip", "split precomp '" + preName + "'");
        var gradeLayer = empAddAdjustmentLayer(comp, String(pre.grade_layer_name), 0, actualDur,
            Number(pre.grade_layer_label), "split precomp '" + preName + "'");
        applyColorGrade(gradeLayer, "split precomp '" + preName + "' (" + where + ")");
        precompCache[key] = { comp: comp, needDur: actualDur, role: "category" };
        log("Precomp cache MISS #" + precompStats.misses + ": created '" + preName + "' for " + where + " (" +
            clipBaseName(slot.clips.A.path) + " / " + clipBaseName(slot.clips.B.path) + ") with duration " +
            round3(actualDur) + "s.");
        return comp;
    }

    function empWinCacheKey(slot) {
        var spec = CONFIG.style.win_slot;
        var pre = spec.precomp;
        var rt = spec.root_transform;
        var parts = [];
        parts.push("role=win");
        parts.push("mode=full");
        parts.push("emptyWin=1");
        parts.push("frame=" + rootW + "x" + rootH);
        parts.push("fx=" + fxSignature());
        parts.push("stretch=" + pre.clip_speed_stretch);
        parts.push("precomp=" + pre.width + "x" + pre.height + "@" + pre.frame_rate + ";minDur=" + pre.duration);
        parts.push("anchor=" + rt.anchor_point.join(","));
        parts.push("position=" + rt.position.join(","));
        parts.push("scale=" + rt.scale.join(","));
        parts.push("F=" + normPath(slot.clips.F.path));
        return parts.join(";");
    }

    function empPlanWinPrecompSizes(winSlots) {
        empWinMaxDur = {};
        for (var i = 0; i < winSlots.length; i++) {
            var slot = winSlots[i];
            var startT = secondsFromFrames(slot.start_frame);
            var endT = secondsFromFrames(slot.end_frame);
            var dur = endT - startT;
            var key = empWinCacheKey(slot);
            var end = dur + 1 / rootFps;
            if (!(empWinMaxDur[key] > end)) {
                empWinMaxDur[key] = end;
            }
            log("Win slot " + (i + 1) + ": '" + EMP_WIN_PREFIX + (slot.category_index + 1) + "' " +
                fmtTime(startT) + "-" + fmtTime(endT) + "s, clip='" + clipBaseName(slot.clips.F.path) + "'.");
        }
    }

    function empGetOrCreateWinPrecomp(slot, where) {
        var spec = CONFIG.style.win_slot;
        var pre = spec.precomp;
        if (Math.abs(Number(pre.width) - rootW) > 0.001 || Math.abs(Number(pre.height) - rootH) > 0.001) {
            throw new Error("Win precomp size in style_spec.py (" + pre.width + "x" + pre.height +
                ") does not match the main comp (" + rootW + "x" + rootH + ").");
        }
        var key = empWinCacheKey(slot);
        var cached = precompCache[key];
        if (cached) {
            precompStats.hits++;
            log("Precomp cache HIT #" + precompStats.hits + ": " + where + " reuses '" + cached.comp.name + "'.");
            return cached.comp;
        }
        precompStats.misses++;
        empWinPrecompSeq++;
        var preName = EMP_WIN_PRECOMP_PREFIX + empWinPrecompSeq;
        var maxEnd = empWinMaxDur[key];
        if (!(maxEnd > 0)) {
            maxEnd = (secondsFromFrames(slot.end_frame) - secondsFromFrames(slot.start_frame)) + 1 / rootFps;
        }
        var maxSlotDur = maxEnd - 1 / rootFps;
        if (!(maxSlotDur > 0)) {
            maxSlotDur = secondsFromFrames(slot.end_frame) - secondsFromFrames(slot.start_frame);
        }
        var preFps = Number(pre.frame_rate);
        var needDur = Number(pre.duration);
        if (!(needDur > 0) || needDur < maxEnd) {
            needDur = maxEnd;
        }
        var comp = null;
        try {
            comp = app.project.items.addComp(preName, Number(pre.width), Number(pre.height), Number(pre.pixel_aspect), needDur, preFps);
        } catch (eComp) {
            throw new Error("Could not create win precomp '" + preName + "' on " + where + ": " + eComp.toString());
        }
        if (!comp) {
            throw new Error("Could not create win precomp '" + preName + "' on " + where + ".");
        }
        try {
            comp.bgColor = pre.bg_color;
        } catch (eBg) {
            warn("Could not set background on win precomp '" + preName + "': " + eBg.toString());
        }
        try {
            comp.motionBlur = (pre.motion_blur === true);
        } catch (eMb) {
            warn("Could not set motion blur on win precomp '" + preName + "': " + eMb.toString());
        }
        try {
            comp.frameBlending = (pre.frame_blending === true);
        } catch (eFb) {
            warn("Could not set frame blending on win precomp '" + preName + "': " + eFb.toString());
        }
        var actualDur = needDur;
        try {
            actualDur = Number(comp.duration);
        } catch (eDur) {
            actualDur = needDur;
        }
        if (!(actualDur > 0)) {
            actualDur = needDur;
        }
        // AE snaps comp.duration to whole frames. Extend only when the snap
        // left the win precomp shorter than its longest slot, and fail clearly
        // if it still cannot cover that slot.
        if (actualDur < maxSlotDur - 0.0001) {
            var extendTo = maxSlotDur + 2 / preFps;
            try {
                comp.duration = extendTo;
            } catch (eExt) {
                throw new Error("Win precomp '" + preName + "' is " + round3(actualDur) + "s, shorter than its longest slot (" +
                    round3(maxSlotDur) + "s), and could not be extended on " + where + ": " + eExt.toString());
            }
            try {
                actualDur = Number(comp.duration);
            } catch (eDur2) {
                throw new Error("Could not read the extended duration of win precomp '" + preName + "' on " + where + ": " + eDur2.toString());
            }
            if (!(actualDur > 0) || actualDur < maxSlotDur - 0.0001) {
                throw new Error("Win precomp '" + preName + "' is " + round3(actualDur) + "s after extension; it must cover its longest slot (" +
                    round3(maxSlotDur) + "s) on " + where + ".");
            }
        }
        empSetWorkArea(comp, actualDur, "win precomp '" + preName + "'");
        var clip = slot.clips.F;
        var footage = importFootage(clip.path, where + " clip");
        var footageDur = 0;
        try {
            footageDur = Number(footage.duration);
        } catch (eFd) {
            footageDur = 0;
        }
        if (!(footageDur > 0.01)) {
            throw new Error("Win clip has an invalid duration: " + clip.path);
        }
        var layer = null;
        try {
            layer = comp.layers.add(footage);
        } catch (eAdd) {
            throw new Error("Could not add win clip " + clip.path + " on " + where + ": " + eAdd.toString());
        }
        if (!layer) {
            throw new Error("Could not add win clip " + clip.path + " on " + where + ".");
        }
        try {
            layer.name = clipBaseName(clip.path);
        } catch (eName) {}
        try {
            layer.audioEnabled = false;
        } catch (eAudio) {}
        try {
            if (layer.timeRemapEnabled) {
                layer.timeRemapEnabled = false;
            }
        } catch (eRemap) {}
        var plan = computeOffset(footageDur, 0, actualDur, where + " (" + clip.path + ")");
        try {
            layer.stretch = plan.stretch;
            layer.startTime = 0;
            layer.inPoint = 0;
            layer.outPoint = actualDur;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set win clip timing on " + where + ": " + eTime.toString());
        }
        empSetLayerLabel(layer, pre.clip_layer_label, where + " clip layer");
        try {
            layer.quality = empLayerQualityFromDump(pre.clip_quality, where + " clip");
        } catch (eQ) {
            warn("Could not set win clip quality on " + where + ": " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(pre.clip_frame_blending_type, where + " clip");
            if (comp.frameBlending !== true) {
                comp.frameBlending = true;
            }
        } catch (ePm) {
            warn("Could not set Pixel Motion on win clip on " + where + ": " + ePm.toString());
        }
        coverAndCenterLeaf(layer, footage, Number(pre.width), Number(pre.height), "F", rootW, rootH, where + " clip");
        applyColorGrade(layer, "win precomp '" + preName + "' (" + where + ")");
        precompCache[key] = { comp: comp, needDur: actualDur, role: "win" };
        log("Precomp cache MISS #" + precompStats.misses + ": created '" + preName + "' for " + where + " (" + clipBaseName(clip.path) +
            ") with duration " + round3(actualDur) + "s at " + preFps + " fps; grade on the clip layer. Clip stretch=" + plan.stretch +
            "%, quality=" + String(layer.quality) + ", frameBlendingType=" + String(layer.frameBlendingType) + ".");
        return comp;
    }

    function empAddRootSlotLayer(precomp, layerName, startT, endT, spec, where) {
        var layer = null;
        try {
            layer = rootComp.layers.add(precomp);
        } catch (eAdd) {
            throw new Error("Could not add layer '" + layerName + "' on " + where + ": " + eAdd.toString());
        }
        if (!layer) {
            throw new Error("Could not add layer '" + layerName + "' on " + where + ".");
        }
        try {
            layer.name = layerName;
            layer.audioEnabled = false;
            layer.stretch = 100;
            layer.startTime = startT;
            layer.inPoint = startT;
            layer.outPoint = endT;
            layer.enabled = true;
        } catch (ePrep) {
            throw new Error("Could not prepare layer '" + layerName + "' on " + where + ": " + ePrep.toString());
        }
        try {
            layer.quality = empLayerQualityFromDump(spec.root_layer_quality, where);
        } catch (eQ) {
            throw new Error("Could not set layer quality on '" + layerName + "': " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(spec.root_layer_frame_blending_type, where);
        } catch (eFb) {
            throw new Error("Could not set layer frame blending on '" + layerName + "': " + eFb.toString());
        }
        empApplyTransformSpec(layer, spec.root_transform, "layer '" + layerName + "'");
        empSetLayerLabel(layer, spec.root_layer_label, "layer '" + layerName + "'");
        return layer;
    }

    function empAddRootCategoryVisual(slot, precomp, where) {
        var spec = CONFIG.style.split_slot;
        var startT = secondsFromFrames(slot.start_frame);
        var endT = secondsFromFrames(slot.end_frame);
        var layerName = EMP_CATEGORY_PREFIX + slot.text;
        var layer = empAddRootSlotLayer(precomp, layerName, startT, endT, spec, where);
        log("Category slot layer: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) +
            "s -> '" + precomp.name + "' (startTime=" + round3(Number(layer.startTime)) + "s).");
        return layer;
    }

    function empAddRootWinVisual(slot, precomp, where) {
        var spec = CONFIG.style.win_slot;
        var startT = secondsFromFrames(slot.start_frame);
        var endT = secondsFromFrames(slot.end_frame);
        var layerName = EMP_WIN_PREFIX + (slot.category_index + 1);
        var layer = empAddRootSlotLayer(precomp, layerName, startT, endT, spec, where);
        log("Win slot layer: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) +
            "s -> '" + precomp.name + "' (startTime=" + round3(Number(layer.startTime)) + "s).");
        return layer;
    }

    function empIntroCacheKey(block) {
        var spec = CONFIG.style.intro_slot;
        var pre = spec.precomp;
        var rt = spec.root_transform;
        var parts = [];
        parts.push("role=intro");
        parts.push("mode=split");
        parts.push("emptyIntro=1");
        parts.push("frame=" + rootW + "x" + rootH);
        parts.push("name=" + empIntroLayerName());
        parts.push("fx=" + fxSignature());
        parts.push("stretch=" + pre.clip_speed_stretch);
        parts.push("precomp=" + pre.width + "x" + pre.height + "@" + pre.frame_rate);
        parts.push("target=" + pre.target_width + "x" + pre.target_height);
        parts.push("anchor=" + rt.anchor_point.join(","));
        parts.push("position=" + rt.position.join(","));
        parts.push("scale=" + rt.scale.join(","));
        parts.push("top=" + pre.top_center.join(","));
        parts.push("bottom=" + pre.bottom_center.join(","));
        parts.push("A=" + normPath(block.clips.A.path));
        parts.push("B=" + normPath(block.clips.B.path));
        return parts.join(";");
    }

    function empGetOrCreateIntroPrecomp(block, where) {
        var spec = CONFIG.style.intro_slot;
        var pre = spec.precomp;
        if (Math.abs(Number(pre.width) - rootW) > 0.001 || Math.abs(Number(pre.height) - rootH) > 0.001) {
            throw new Error("Intro precomp size in style_spec.py (" + pre.width + "x" + pre.height +
                ") does not match the main comp (" + rootW + "x" + rootH + ").");
        }
        var key = empIntroCacheKey(block);
        var cached = precompCache[key];
        if (cached) {
            precompStats.hits++;
            log("Precomp cache HIT #" + precompStats.hits + ": " + where + " reuses '" + cached.comp.name + "'.");
            return cached.comp;
        }
        precompStats.misses++;
        empIntroPrecompSeq++;
        var preName = EMP_INTRO_PRECOMP_PREFIX + empIntroPrecompSeq;
        var startT = secondsFromFrames(block.start_frame);
        var endT = secondsFromFrames(block.end_frame);
        var extraFrames = Number(pre.duration_extra_frames);
        if (!(extraFrames >= 0)) {
            extraFrames = 0;
        }
        var needDur = (endT - startT) + extraFrames / rootFps;
        if (!(needDur > 0)) {
            throw new Error("Intro slot duration is invalid on " + where + ".");
        }
        var comp = null;
        try {
            comp = app.project.items.addComp(preName, Number(pre.width), Number(pre.height), Number(pre.pixel_aspect), needDur, Number(pre.frame_rate));
        } catch (eComp) {
            throw new Error("Could not create intro precomp '" + preName + "' on " + where + ": " + eComp.toString());
        }
        if (!comp) {
            throw new Error("Could not create intro precomp '" + preName + "' on " + where + ".");
        }
        try {
            comp.bgColor = pre.bg_color;
        } catch (eBg) {
            warn("Could not set background on intro precomp '" + preName + "': " + eBg.toString());
        }
        try {
            comp.motionBlur = (pre.motion_blur === true);
        } catch (eMb) {
            warn("Could not set motion blur on intro precomp '" + preName + "': " + eMb.toString());
        }
        try {
            comp.frameBlending = (pre.frame_blending === true);
        } catch (eFb) {
            warn("Could not set frame blending on intro precomp '" + preName + "': " + eFb.toString());
        }
        var actualDur = needDur;
        try {
            actualDur = Number(comp.duration);
        } catch (eDur) {
            actualDur = needDur;
        }
        if (!(actualDur > 0)) {
            actualDur = needDur;
        }
        empSetWorkArea(comp, actualDur, "intro precomp '" + preName + "'");
        // Add B first, then A, then the grade layer, so the layer order is
        // grade (1), Character A top (2), Character B bottom (3), as in the dump.
        empAddHalfClipLayer(comp, block.clips.B, "B", actualDur, pre, "intro clip", "intro precomp '" + preName + "'");
        empAddHalfClipLayer(comp, block.clips.A, "A", actualDur, pre, "intro clip", "intro precomp '" + preName + "'");
        var gradeLayer = empAddAdjustmentLayer(comp, String(pre.grade_layer_name), 0, actualDur,
            Number(pre.grade_layer_label), "intro precomp '" + preName + "'");
        applyColorGrade(gradeLayer, "intro precomp '" + preName + "' (" + where + ")");
        precompCache[key] = { comp: comp, needDur: actualDur, role: "intro" };
        log("Precomp cache MISS #" + precompStats.misses + ": created '" + preName + "' for " + where + " (" +
            clipBaseName(block.clips.A.path) + " / " + clipBaseName(block.clips.B.path) + ") with duration " +
            round3(actualDur) + "s; grade on the adjustment layer.");
        return comp;
    }

    function empAddRootIntroVisual(block, precomp, where) {
        var spec = CONFIG.style.intro_slot;
        var startT = secondsFromFrames(block.start_frame);
        var endT = secondsFromFrames(block.end_frame);
        var layerName = empIntroLayerName();
        var layer = empAddRootSlotLayer(precomp, layerName, startT, endT, spec, where);
        log("Intro layer: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) +
            "s -> '" + precomp.name + "' (startTime=" + round3(Number(layer.startTime)) + "s).");
        return layer;
    }

    function empBuildIntro(introBlocks) {
        var built = 0;
        for (var i = 0; i < introBlocks.length; i++) {
            var block = introBlocks[i];
            if (!block) {
                continue;
            }
            var where = "intro " + (i + 1) + " of " + introBlocks.length;
            log("Intro block " + (i + 1) + ": " + fmtTime(secondsFromFrames(block.start_frame)) + "-" +
                fmtTime(secondsFromFrames(block.end_frame)) + "s, A='" + clipBaseName(block.clips.A.path) +
                "', B='" + clipBaseName(block.clips.B.path) + "'.");
            var precomp = empGetOrCreateIntroPrecomp(block, where);
            empAddRootIntroVisual(block, precomp, where);
            built++;
        }
        return built;
    }

    function empInterpolationFromDump(text, where) {
        var s = String(text || "").toUpperCase();
        if (s === "BEZIER") {
            return KeyframeInterpolationType.BEZIER;
        }
        if (s === "LINEAR") {
            return KeyframeInterpolationType.LINEAR;
        }
        if (s === "HOLD") {
            return KeyframeInterpolationType.HOLD;
        }
        throw new Error("Unsupported keyframe interpolation '" + String(text) + "' on " + where + ".");
    }

    function empEaseListFromDump(list, where) {
        if (!list || !list.length) {
            throw new Error("Missing keyframe ease values on " + where + ".");
        }
        var out = [];
        for (var i = 0; i < list.length; i++) {
            if (!list[i] || list[i].speed === undefined || list[i].influence === undefined) {
                throw new Error("Incomplete keyframe ease values on " + where + ".");
            }
            out.push(new KeyframeEase(Number(list[i].speed), Number(list[i].influence)));
        }
        return out;
    }

    function empEaseListMatches(got, wantList) {
        if (!got || !wantList || got.length !== wantList.length) {
            return false;
        }
        for (var i = 0; i < wantList.length; i++) {
            if (!got[i] || got[i].speed === undefined || got[i].influence === undefined) {
                return false;
            }
            if (Math.abs(Number(got[i].speed) - Number(wantList[i].speed)) > 0.01 ||
                Math.abs(Number(got[i].influence) - Number(wantList[i].influence)) > 0.01) {
                return false;
            }
        }
        return true;
    }

    function empCategoryFxKeyTime(kspec, slot, where) {
        if (kspec.at === "start") {
            return secondsFromFrames(slot.start_frame);
        }
        if (kspec.at === "end") {
            return secondsFromFrames(slot.end_frame);
        }
        if (kspec.at === "start_plus_frames") {
            var fxSpec = CONFIG.style.category_fx;
            var peakFrame = slot.start_frame + Number(fxSpec.peak_offset_frames);
            if (peakFrame >= slot.end_frame) {
                peakFrame = slot.end_frame - 1;
                if (peakFrame <= slot.start_frame) {
                    peakFrame = slot.start_frame;
                }
                warn("Slot FX on " + where + ": slot is shorter than " + fxSpec.peak_offset_frames +
                    " frames; peak moved to frame " + peakFrame + ".");
            }
            return secondsFromFrames(peakFrame);
        }
        throw new Error("Unknown slot FX key time '" + String(kspec.at) + "' on " + where + ".");
    }

    function empAddSlotFxLayer(slot, layerName, where) {
        // Category and win flashes share dump-identical Exposure values.
        var fxSpec = CONFIG.style.category_fx;
        var startT = secondsFromFrames(slot.start_frame);
        var endT = secondsFromFrames(slot.end_frame);
        var layer = empAddAdjustmentLayer(rootComp, layerName, startT, endT, Number(fxSpec.layer_label), where);
        var parade = null;
        try {
            parade = layer.property("ADBE Effect Parade");
        } catch (eP) {
            parade = null;
        }
        if (!parade) {
            throw new Error("Slot FX layer '" + layerName + "' has no effect parade on " + where + ".");
        }
        var fx = null;
        try {
            fx = parade.addProperty(String(fxSpec.effect_match_name));
        } catch (eAdd) {
            fx = null;
        }
        if (!fx) {
            throw new Error("Could not add effect '" + fxSpec.effect_name + "' (" + fxSpec.effect_match_name +
                ") on slot FX layer '" + layerName + "' (" + where + ").");
        }
        var gotMatch = "";
        try {
            gotMatch = String(fx.matchName || "");
        } catch (eMatch) {
            gotMatch = "";
        }
        if (normFxName(gotMatch) !== normFxName(String(fxSpec.effect_match_name))) {
            throw new Error("Slot FX effect on '" + layerName + "' is '" + gotMatch + "'; expected '" + fxSpec.effect_match_name + "'.");
        }
        empRenameEffect(fx, String(fxSpec.effect_name), "slot FX layer '" + layerName + "'");
        var params = fxSpec.params || [];
        for (var i = 0; i < params.length; i++) {
            var pSpec = params[i];
            var prop = empFindLeafByMatchName(fx, String(pSpec.match_name), 0);
            if (!prop) {
                throw new Error("FX parameter '" + pSpec.name + "' (" + pSpec.match_name + ") was not found on slot FX layer '" + layerName + "' (" + where + ").");
            }
            empSetParamValue(prop, pSpec.value, "effect '" + fxSpec.effect_name + "' parameter '" + pSpec.name + "' (" + pSpec.match_name + ")",
                "slot FX layer '" + layerName + "'", false, String(pSpec.match_name));
        }
        var wantEnabled = (fxSpec.effect_enabled !== false);
        try {
            if (fx.enabled !== wantEnabled) {
                fx.enabled = wantEnabled;
            }
        } catch (eEn) {
            throw new Error("Could not set enabled state on Exposure effect of '" + layerName + "': " + eEn.toString());
        }
        var expProp = empFindLeafByMatchName(fx, String(fxSpec.exposure_match_name), 0);
        if (!expProp) {
            expProp = empFindLeafByName(fx, String(fxSpec.exposure_name), 0);
        }
        if (!expProp) {
            throw new Error("Exposure keyed control (" + fxSpec.exposure_match_name + ") was not found on slot FX layer '" + layerName + "' (" + where + ").");
        }
        var keys = fxSpec.keys || [];
        if (keys.length !== 3) {
            throw new Error("Slot FX keys in style_spec.py must be 3; found " + keys.length + ".");
        }
        var keyTimes = [];
        var k;
        for (k = 0; k < keys.length; k++) {
            var kspec = keys[k];
            var kt = empCategoryFxKeyTime(kspec, slot, "slot FX '" + layerName + "'");
            keyTimes.push(kt);
            try {
                expProp.setValueAtTime(kt, Number(kspec.value));
            } catch (eKeyAdd) {
                throw new Error("Could not add Exposure key " + (k + 1) + " at " + round3(kt) + "s on slot FX layer '" + layerName + "' (" + where + "): " + eKeyAdd.toString());
            }
        }
        // Style every key after all keys exist, so adding later keys cannot
        // change an earlier key's interpolation or eases.
        for (k = 0; k < keys.length; k++) {
            var kspec2 = keys[k];
            var kt2 = keyTimes[k];
            try {
                var idx = expProp.nearestKeyIndex(kt2);
                if (idx < 1) {
                    throw new Error("no key was found");
                }
                expProp.setTemporalContinuousAtKey(idx, kspec2.temporal_continuous === true);
                expProp.setTemporalAutoBezierAtKey(idx, kspec2.temporal_auto_bezier === true);
                expProp.setInterpolationTypeAtKey(idx,
                    empInterpolationFromDump(kspec2.in_interpolation, "slot FX key " + (k + 1) + " on '" + layerName + "'"),
                    empInterpolationFromDump(kspec2.out_interpolation, "slot FX key " + (k + 1) + " on '" + layerName + "'"));
                expProp.setTemporalEaseAtKey(idx,
                    empEaseListFromDump(kspec2.in_ease, "slot FX key " + (k + 1) + " in-ease on '" + layerName + "'"),
                    empEaseListFromDump(kspec2.out_ease, "slot FX key " + (k + 1) + " out-ease on '" + layerName + "'"));
            } catch (eKey) {
                throw new Error("Could not style Exposure key " + (k + 1) + " at " + round3(kt2) + "s on slot FX layer '" + layerName + "' (" + where + "): " + eKey.toString());
            }
        }
        var count = 0;
        try {
            count = expProp.numKeys || 0;
        } catch (eCount) {
            count = 0;
        }
        if (count !== keys.length) {
            throw new Error("Exposure on slot FX layer '" + layerName + "' has " + count + " key(s); expected " + keys.length + ".");
        }
        for (var v = 1; v <= count; v++) {
            var vt = 0;
            var vv = 0;
            try {
                vt = Number(expProp.keyTime(v));
                vv = Number(expProp.keyValue(v));
            } catch (eV) {
                continue;
            }
            if (Math.abs(vt - keyTimes[v - 1]) > 0.001 || Math.abs(vv - Number(keys[v - 1].value)) > 0.001) {
                throw new Error("Exposure key " + v + " on slot FX layer '" + layerName + "' is " + round3(vv) + " at " +
                    round3(vt) + "s; expected " + keys[v - 1].value + " at " + round3(keyTimes[v - 1]) + "s.");
            }
        }
        // Verify interpolation and ease values survived AE's keyframe API.
        for (var e = 1; e <= count; e++) {
            var kspec3 = keys[e - 1];
            var wantInI = empInterpolationFromDump(kspec3.in_interpolation, "slot FX key " + e + " on '" + layerName + "'");
            var wantOutI = empInterpolationFromDump(kspec3.out_interpolation, "slot FX key " + e + " on '" + layerName + "'");
            var gotInI = null;
            var gotOutI = null;
            var gotInE = null;
            var gotOutE = null;
            try {
                gotInI = expProp.keyInInterpolationType(e);
                gotOutI = expProp.keyOutInterpolationType(e);
                gotInE = expProp.keyInTemporalEase(e);
                gotOutE = expProp.keyOutTemporalEase(e);
            } catch (eEaseRead) {
                throw new Error("Could not read back Exposure key " + e + " on slot FX layer '" + layerName + "': " + eEaseRead.toString());
            }
            if (gotInI !== wantInI || gotOutI !== wantOutI) {
                throw new Error("Exposure key " + e + " interpolation on slot FX layer '" + layerName +
                    "' does not match style_spec.py (got " + String(gotInI) + "/" + String(gotOutI) + ", expected " +
                    String(wantInI) + "/" + String(wantOutI) + ").");
            }
            if (!empEaseListMatches(gotInE, kspec3.in_ease) || !empEaseListMatches(gotOutE, kspec3.out_ease)) {
                throw new Error("Exposure key " + e + " easing on slot FX layer '" + layerName +
                    "' does not match style_spec.py after setting (influence/speed were changed by After Effects).");
            }
        }
        log("Slot FX: '" + layerName + "' " + fmtTime(startT) + "-" + fmtTime(endT) + "s, Exposure keys " +
            keys[0].value + " -> " + keys[1].value + " -> " + keys[2].value + " at " +
            fmtTime(keyTimes[0]) + ", " + fmtTime(keyTimes[1]) + ", " + fmtTime(keyTimes[2]) + "s.");
        return layer;
    }

    function empBuildSlots(catSlots, winSlots) {
        // Build in CONFIG.slots timeline order, so later slots sit above earlier
        // slots on the root and each slot's FX sits above its visual layer.
        empPlanSplitPrecompSizes(catSlots);
        empPlanWinPrecompSizes(winSlots);
        var builtCategories = 0;
        var builtWins = 0;
        var fxSuffix = String(CONFIG.style.category_fx.layer_name_suffix);
        var slots = CONFIG.slots || [];
        for (var i = 0; i < slots.length; i++) {
            var slot = slots[i];
            if (!slot) {
                continue;
            }
            if (slot.kind === "category") {
                var where = "category '" + slot.text + "' (" + (slot.category_index + 1) + " of " + catSlots.length + ")";
                var precomp = empGetOrCreateSplitPrecomp(slot, where);
                empAddRootCategoryVisual(slot, precomp, where);
                empAddCategoryText(slot, where);
                empAddSlotFxLayer(slot, EMP_CATEGORY_PREFIX + slot.text + fxSuffix, where);
                builtCategories++;
            } else if (slot.kind === "win") {
                var winNum = slot.category_index + 1;
                var whereWin = "win " + winNum + " (" + (builtWins + 1) + " of " + winSlots.length + ")";
                var winPrecomp = empGetOrCreateWinPrecomp(slot, whereWin);
                empAddRootWinVisual(slot, winPrecomp, whereWin);
                empAddWinText(slot, whereWin);
                empAddSlotFxLayer(slot, EMP_WIN_PREFIX + winNum + fxSuffix, whereWin);
                builtWins++;
            } else {
                warn("Unknown slot kind '" + String(slot.kind) + "' at plan slot " + (i + 1) + "; skipped.");
            }
        }
        return { categories: builtCategories, wins: builtWins };
    }

    function empBlendModeFromDump(name, where) {
        var s = String(name || "NORMAL").toUpperCase();
        // AE 2020 ExtendScript has no global BlendMode enum object; the
        // layer.blendingMode property uses the numeric values stored in the
        // dumps (NORMAL = 5212, COLOR_DODGE = 5224).
        if (s === "NORMAL") {
            return 5212;
        }
        if (s === "COLOR_DODGE") {
            return 5224;
        }
        throw new Error("Unsupported blend mode '" + String(name) + "' on " + where + ".");
    }

    function empApplySpecKeyframes(prop, keyTimes, keys, where, label) {
        if (!prop) {
            throw new Error("Keyed property is missing for " + label + " on " + where + ".");
        }
        if (!keys || !keyTimes || keys.length !== keyTimes.length) {
            throw new Error("Keyframe spec mismatch for " + label + " on " + where + ".");
        }
        var k;
        var kt;
        for (k = 0; k < keys.length; k++) {
            kt = Number(keyTimes[k]);
            try {
                prop.setValueAtTime(kt, Number(keys[k].value));
            } catch (eAdd) {
                throw new Error("Could not add key " + (k + 1) + " at " + round3(kt) + "s for " + label + " on " + where + ": " + eAdd.toString());
            }
        }
        for (k = 0; k < keys.length; k++) {
            kt = Number(keyTimes[k]);
            try {
                var idx = prop.nearestKeyIndex(kt);
                if (idx < 1) {
                    throw new Error("no key was found");
                }
                prop.setTemporalContinuousAtKey(idx, keys[k].temporal_continuous === true);
                prop.setTemporalAutoBezierAtKey(idx, keys[k].temporal_auto_bezier === true);
                prop.setInterpolationTypeAtKey(idx,
                    empInterpolationFromDump(keys[k].in_interpolation, label + " key " + (k + 1) + " on " + where),
                    empInterpolationFromDump(keys[k].out_interpolation, label + " key " + (k + 1) + " on " + where));
                prop.setTemporalEaseAtKey(idx,
                    empEaseListFromDump(keys[k].in_ease, label + " key " + (k + 1) + " in-ease on " + where),
                    empEaseListFromDump(keys[k].out_ease, label + " key " + (k + 1) + " out-ease on " + where));
            } catch (eStyle) {
                throw new Error("Could not style key " + (k + 1) + " at " + round3(kt) + "s for " + label + " on " + where + ": " + eStyle.toString());
            }
        }
        var count = 0;
        try {
            count = prop.numKeys || 0;
        } catch (eCount) {
            count = 0;
        }
        if (count !== keys.length) {
            throw new Error(label + " on " + where + " has " + count + " key(s); expected " + keys.length + ".");
        }
        for (var v = 1; v <= count; v++) {
            var vt = 0;
            var vv = 0;
            try {
                vt = Number(prop.keyTime(v));
                vv = Number(prop.keyValue(v));
            } catch (eV) {
                throw new Error("Could not read key " + v + " of " + label + " on " + where + ".");
            }
            if (Math.abs(vt - Number(keyTimes[v - 1])) > 0.001 || Math.abs(vv - Number(keys[v - 1].value)) > 0.001) {
                throw new Error(label + " key " + v + " on " + where + " is " + round3(vv) + " at " + round3(vt) +
                    "s; expected " + keys[v - 1].value + " at " + round3(keyTimes[v - 1]) + "s.");
            }
            var wantInI = empInterpolationFromDump(keys[v - 1].in_interpolation, label + " key " + v + " on " + where);
            var wantOutI = empInterpolationFromDump(keys[v - 1].out_interpolation, label + " key " + v + " on " + where);
            var gotInI = prop.keyInInterpolationType(v);
            var gotOutI = prop.keyOutInterpolationType(v);
            if (gotInI !== wantInI || gotOutI !== wantOutI) {
                throw new Error(label + " key " + v + " interpolation on " + where + " does not match style_spec.py.");
            }
            if (!empEaseListMatches(prop.keyInTemporalEase(v), keys[v - 1].in_ease) ||
                !empEaseListMatches(prop.keyOutTemporalEase(v), keys[v - 1].out_ease)) {
                throw new Error(label + " key " + v + " easing on " + where + " does not match style_spec.py after setting.");
            }
        }
    }

    function empSetGroupLeafByMatch(group, matchName, want, label, where, required) {
        var p = empFindLeafByMatchName(group, matchName, 0);
        if (!p) {
            if (required !== false) {
                throw new Error("Text control " + matchName + " was not found on " + where + ".");
            }
            return null;
        }
        if (want !== null && want !== undefined) {
            empSetParamValue(p, want, label, where, false, matchName);
        }
        return p;
    }

    function empGetTextDocField(doc, fieldName) {
        if (fieldName === "text") { return doc.text; }
        if (fieldName === "font") { return doc.font; }
        if (fieldName === "fontSize") { return doc.fontSize; }
        if (fieldName === "applyFill") { return doc.applyFill; }
        if (fieldName === "fillColor") { return doc.fillColor; }
        if (fieldName === "applyStroke") { return doc.applyStroke; }
        if (fieldName === "strokeColor") { return doc.strokeColor; }
        if (fieldName === "strokeOverFill") { return doc.strokeOverFill; }
        if (fieldName === "strokeWidth") { return doc.strokeWidth; }
        if (fieldName === "allCaps") { return doc.allCaps; }
        if (fieldName === "smallCaps") { return doc.smallCaps; }
        if (fieldName === "tracking") { return doc.tracking; }
        if (fieldName === "leading") { return doc.leading; }
        if (fieldName === "baselineShift") { return doc.baselineShift; }
        if (fieldName === "horizontalScale") { return doc.horizontalScale; }
        if (fieldName === "verticalScale") { return doc.verticalScale; }
        if (fieldName === "tsume") { return doc.tsume; }
        if (fieldName === "boxText") { return doc.boxText; }
        if (fieldName === "justification") { return doc.justification; }
        throw new Error("Unknown text style field '" + fieldName + "'.");
    }

    function empSetTextDocField(doc, fieldName, value) {
        if (fieldName === "text") { doc.text = value; }
        else if (fieldName === "font") { doc.font = value; }
        else if (fieldName === "fontSize") { doc.fontSize = value; }
        else if (fieldName === "applyFill") { doc.applyFill = value; }
        else if (fieldName === "fillColor") { doc.fillColor = value; }
        else if (fieldName === "applyStroke") { doc.applyStroke = value; }
        else if (fieldName === "strokeColor") { doc.strokeColor = value; }
        else if (fieldName === "strokeOverFill") { doc.strokeOverFill = value; }
        else if (fieldName === "strokeWidth") { doc.strokeWidth = value; }
        else if (fieldName === "allCaps") { doc.allCaps = value; }
        else if (fieldName === "smallCaps") { doc.smallCaps = value; }
        else if (fieldName === "tracking") { doc.tracking = value; }
        else if (fieldName === "leading") { doc.leading = value; }
        else if (fieldName === "baselineShift") { doc.baselineShift = value; }
        else if (fieldName === "horizontalScale") { doc.horizontalScale = value; }
        else if (fieldName === "verticalScale") { doc.verticalScale = value; }
        else if (fieldName === "tsume") { doc.tsume = value; }
        else if (fieldName === "boxText") { doc.boxText = value; }
        else if (fieldName === "justification") { doc.justification = value; }
        else { throw new Error("Unknown text style field '" + fieldName + "'."); }
    }

    function empResolveFontFromAe(family, style, fallbackName) {
        var wantFamily = String(family || "").toLowerCase();
        var wantStyle = String(style || "").toLowerCase();
        var groups = null;
        try {
            if (app.fonts && app.fonts.allFonts) {
                groups = app.fonts.allFonts;
            }
        } catch (eFonts) {
            groups = null;
        }
        if (groups) {
            for (var gi = 0; gi < groups.length; gi++) {
                var group = groups[gi];
                if (!group || typeof group.length !== "number") {
                    continue;
                }
                for (var fi = 0; fi < group.length; fi++) {
                    var f = group[fi];
                    if (!f) {
                        continue;
                    }
                    var fam = "";
                    var sty = "";
                    var ps = "";
                    try {
                        fam = String(f.familyName || "");
                    } catch (eFam) {}
                    try {
                        sty = String(f.styleName || "");
                    } catch (eSty) {}
                    try {
                        ps = String(f.postScriptName || "");
                    } catch (ePs) {}
                    if (ps && fam.toLowerCase() === wantFamily && sty.toLowerCase() === wantStyle) {
                        return ps;
                    }
                }
            }
        }
        return String(fallbackName || "");
    }

    function empApplyTextDocument(layer, textValue, fontSize, justification, where) {
        var ts = CONFIG.style.text_style;
        var tp = null;
        try {
            tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
        } catch (eTp) {
            tp = null;
        }
        if (!tp) {
            throw new Error("No Source Text property found on " + where + ".");
        }
        // Step 1: put the text on the layer before styling it. In AE 2020,
        // style fields changed on the empty TextDocument from addText("") can
        // be lost when the text is applied, leaving the default font named.
        // Apply the text first, then style the document that holds the real text.
        var curDoc = tp.value;
        if (String(curDoc.text) !== String(textValue)) {
            try {
                curDoc.text = String(textValue);
            } catch (eTextSet) {
                throw new Error("Could not set text content on " + where + ": " + eTextSet.toString());
            }
            try {
                tp.setValue(curDoc);
            } catch (eTextApply) {
                throw new Error("Could not apply Source Text on " + where + ": " + eTextApply.toString());
            }
        }
        var doc = tp.value;
        if (String(doc.text) !== String(textValue)) {
            throw new Error("Text content on " + where + " was not applied.");
        }
        // Step 2: set style fields on the document that holds the real text.
        // Set each field separately; AE 2020 marks some fields read-only (for
        // example allCaps, smallCaps and boxText). Skip a field when the
        // current value already matches the dump; log read-only skips and
        // verify every applied value below.
        var docFields = [
            ["font", String(ts.font.postscript_name)],
            ["fontSize", Number(fontSize)],
            ["applyFill", ts.apply_fill === true],
            ["fillColor", ts.fill_color],
            ["applyStroke", ts.apply_stroke === true],
            ["strokeColor", ts.stroke_color],
            ["strokeOverFill", ts.stroke_over_fill === true],
            ["strokeWidth", Number(ts.stroke_width)],
            ["allCaps", ts.all_caps === true],
            ["smallCaps", ts.small_caps === true],
            ["tracking", Number(ts.tracking)],
            ["leading", Number(ts.leading)],
            ["baselineShift", Number(ts.baseline_shift)],
            ["horizontalScale", Number(ts.horizontal_scale)],
            ["verticalScale", Number(ts.vertical_scale)],
            ["tsume", Number(ts.tsume)],
            ["boxText", ts.box_text === true],
            ["justification", Number(justification)]
        ];
        var skippedReadOnly = {};
        for (var df = 0; df < docFields.length; df++) {
            var fieldName = docFields[df][0];
            var fieldValue = docFields[df][1];
            var curField = null;
            var canReadCur = true;
            try {
                curField = empGetTextDocField(doc, fieldName);
            } catch (eFieldCur) {
                canReadCur = false;
            }
            if (canReadCur && empValuesMatch(curField, fieldValue)) {
                continue;
            }
            try {
                empSetTextDocField(doc, fieldName, fieldValue);
            } catch (eFieldSet) {
                var fieldErr = eFieldSet.toString();
                if (/read[\s\-]?only/i.test(fieldErr)) {
                    skippedReadOnly[fieldName] = true;
                    var curText = canReadCur ? empValueText(curField) : "unreadable";
                    log("Text style value skipped: " + fieldName + " on " + where + " is read-only in After Effects (dump value " +
                        empValueText(fieldValue) + ", current " + curText + ").");
                    continue;
                }
                throw new Error("Could not set text style field '" + fieldName + "' on " + where + ": " + fieldErr);
            }
        }
        try {
            tp.setValue(doc);
        } catch (eSet) {
            throw new Error("Could not apply Source Text on " + where + ": " + eSet.toString());
        }
        var got = tp.value;
        if (String(got.text) !== String(textValue)) {
            throw new Error("Text content on " + where + " was not applied.");
        }
        if (String(got.font) !== String(ts.font.postscript_name)) {
            // One more try for the font only, on a fresh document holding the
            // real text.
            warn("Font on " + where + " read back as '" + String(got.font) + "' after the first apply; retrying the font only.");
            try {
                var fontDoc = tp.value;
                empSetTextDocField(fontDoc, "font", String(ts.font.postscript_name));
                tp.setValue(fontDoc);
            } catch (eFontRetry) {
                warn("Font retry on " + where + " failed: " + eFontRetry.toString());
            }
            got = tp.value;
            if (String(got.font) !== String(ts.font.postscript_name)) {
                var aeFontName = empResolveFontFromAe(ts.font.family, ts.font.style, String(ts.font.postscript_name));
                if (aeFontName && aeFontName !== String(ts.font.postscript_name)) {
                    log("Trying the font name from the After Effects font list for '" + String(ts.font.family) + " " +
                        String(ts.font.style) + "': '" + aeFontName + "'.");
                    try {
                        var altDoc = tp.value;
                        empSetTextDocField(altDoc, "font", aeFontName);
                        tp.setValue(altDoc);
                    } catch (eAltFont) {
                        warn("Font fallback on " + where + " failed: " + eAltFont.toString());
                    }
                    got = tp.value;
                }
            }
        }
        if (String(got.font) !== String(ts.font.postscript_name)) {
            throw new Error("Font on " + where + " is '" + String(got.font) + "'; expected '" + String(ts.font.postscript_name) + "'.");
        }
        if (Math.abs(Number(got.fontSize) - Number(fontSize)) > 0.001) {
            throw new Error("Font size on " + where + " is " + String(got.fontSize) + "; expected " + String(fontSize) + ".");
        }
        if (Number(got.justification) !== Number(justification)) {
            throw new Error("Justification on " + where + " is " + String(got.justification) + "; expected " + String(justification) + ".");
        }
        var styleChecks = [
            ["applyFill", ts.apply_fill === true],
            ["fillColor", ts.fill_color],
            ["applyStroke", ts.apply_stroke === true],
            ["strokeColor", ts.stroke_color],
            ["strokeOverFill", ts.stroke_over_fill === true],
            ["strokeWidth", Number(ts.stroke_width)],
            ["allCaps", ts.all_caps === true],
            ["smallCaps", ts.small_caps === true],
            ["tracking", Number(ts.tracking)],
            ["leading", Number(ts.leading)],
            ["baselineShift", Number(ts.baseline_shift)],
            ["horizontalScale", Number(ts.horizontal_scale)],
            ["verticalScale", Number(ts.vertical_scale)],
            ["tsume", Number(ts.tsume)],
            ["boxText", ts.box_text === true]
        ];
        for (var sc = 0; sc < styleChecks.length; sc++) {
            var gotField = null;
            try {
                gotField = got[styleChecks[sc][0]];
            } catch (eField) {
                throw new Error("Could not read text style field '" + styleChecks[sc][0] + "' on " + where + ": " + eField.toString());
            }
            if (!empValuesMatch(gotField, styleChecks[sc][1])) {
                if (skippedReadOnly[styleChecks[sc][0]] === true) {
                    warn("Text style field '" + styleChecks[sc][0] + "' on " + where + " is " + empValueText(gotField) +
                        "; dump value is " + empValueText(styleChecks[sc][1]) + ". AE 2020 marks this field read-only.");
                } else {
                    throw new Error("Text style field '" + styleChecks[sc][0] + "' on " + where + " is " +
                        empValueText(gotField) + "; expected " + empValueText(styleChecks[sc][1]) + ".");
                }
            }
        }
        // fauxBold and fauxItalic are read-only in AE 2020 and are derived
        // from the selected font. Verify them but do not fail the build when
        // AE reports a different derived value for the correct font.
        var readOnlyChecks = [
            ["fauxBold", ts.faux_bold === true],
            ["fauxItalic", ts.faux_italic === true]
        ];
        for (var ro = 0; ro < readOnlyChecks.length; ro++) {
            var roName = readOnlyChecks[ro][0];
            var roWant = readOnlyChecks[ro][1];
            var roGot = null;
            var roRead = true;
            try {
                roGot = got[roName];
            } catch (eRo) {
                roRead = false;
            }
            if (!roRead) {
                warn("Could not read read-only text style field '" + roName + "' on " + where + ".");
            } else if (!empValuesMatch(roGot, roWant)) {
                warn("Text style field '" + roName + "' on " + where + " is " + empValueText(roGot) +
                    " (dump value " + empValueText(roWant) + "). AE 2020 sets this attribute from the font; font '" +
                    String(ts.font.postscript_name) + "' is applied.");
            }
        }
        return tp;
    }

    function empMeasureSublineWidths(subText, baseSize, subSize, where) {
        var out = { scaled: 0, target: 0 };
        var temp = null;
        var style = CONFIG.style.text_style;
        try {
            temp = rootComp.layers.addText(subText);
            if (!temp) {
                return out;
            }
            var just = style.role_configs.category.justification;
            empApplyTextDocument(temp, subText, baseSize, just, where + " subline measure");
            var t = 1 / rootFps;
            var r1 = temp.sourceRectAtTime(t, false);
            if (r1 && r1.width > 0) {
                out.scaled = Number(r1.width);
            } else {
                r1 = temp.sourceRectAtTime(0, false);
                if (r1 && r1.width > 0) {
                    out.scaled = Number(r1.width);
                }
            }
            var tp = temp.property("ADBE Text Properties").property("ADBE Text Document");
            var d2 = tp.value;
            d2.fontSize = Number(subSize);
            tp.setValue(d2);
            var r2 = temp.sourceRectAtTime(t, false);
            if (r2 && r2.width > 0) {
                out.target = Number(r2.width);
            } else {
                r2 = temp.sourceRectAtTime(0, false);
                if (r2 && r2.width > 0) {
                    out.target = Number(r2.width);
                }
            }
        } catch (eM) {
            warn("Could not measure subline widths on " + where + ": " + eM.toString());
        } finally {
            if (temp) {
                try {
                    temp.remove();
                } catch (eRem) {}
            }
        }
        return out;
    }

    function empSetParamValueIfNeeded(prop, want, label, where, matchName) {
        // Some animator option controls (for example Tracking Type) can be
        // present with their only value already active. Skip the write when
        // the current value already matches style_spec.py; otherwise allow
        // the hidden-control skip like other AE-inactive controls.
        if (prop) {
            var cur = null;
            var canRead = true;
            try {
                cur = prop.value;
            } catch (eCur) {
                canRead = false;
            }
            if (canRead && empValuesMatch(cur, want)) {
                return true;
            }
        }
        return empSetParamValue(prop, want, label, where, true, matchName);
    }

    function empAddTrackingAnimator(layer, startT, endT, where) {
        var ts = CONFIG.style.text_style;
        var spec = ts.tracking_animator;
        var animators = null;
        try {
            animators = layer.property("ADBE Text Properties").property("ADBE Text Animators");
        } catch (eTp) {
            animators = null;
        }
        if (!animators) {
            throw new Error("Text Animators group is missing on " + where + ".");
        }
        var anim = null;
        try {
            anim = animators.addProperty("ADBE Text Animator");
        } catch (eAdd) {
            anim = null;
        }
        if (!anim) {
            throw new Error("Could not add tracking animator on " + where + ".");
        }
        try {
            anim.name = String(spec.name);
        } catch (eName) {}
        var props = anim.property("ADBE Text Animator Properties");
        if (!props) {
            throw new Error("Tracking animator properties are missing on " + where + ".");
        }
        var scaleProp = props.addProperty("ADBE Text Scale 3D");
        empSetParamValue(scaleProp, spec.params.scale, "tracking animator scale", where, false, "ADBE Text Scale 3D");
        var trackType = empFindLeafByMatchName(props, "ADBE Text Track Type", 0);
        var trackProp = props.addProperty("ADBE Text Tracking Amount");
        if (!trackType) {
            trackType = empFindLeafByMatchName(props, "ADBE Text Track Type", 0);
            if (!trackType) {
                try {
                    trackType = props.addProperty("ADBE Text Track Type");
                } catch (eTt) {
                    trackType = null;
                }
            }
        }
        if (trackType) {
            empSetParamValueIfNeeded(trackType, spec.params.tracking_type, "tracking animator tracking type", where, "ADBE Text Track Type");
        } else {
            warn("Tracking Type control was not found on " + where + "; tracking amount was still added.");
        }
        var sel = anim.property("ADBE Text Selectors").addProperty("ADBE Text Selector");
        var adv = sel.property("ADBE Text Range Advanced");
        empSetGroupLeafByMatch(adv, "ADBE Text Range Units", spec.selector.units, "tracking selector units", where, false);
        empSetGroupLeafByMatch(adv, "ADBE Text Range Type2", spec.selector.based_on, "tracking selector based on", where, false);
        empSetGroupLeafByMatch(adv, "ADBE Text Selector Mode", spec.selector.mode, "tracking selector mode", where, false);
        empApplySpecKeyframes(trackProp, [startT, endT], spec.keys, where, "text tracking animator");
        log("Text tracking: '" + where + "', keys " + spec.keys[0].value + " -> " + spec.keys[1].value +
            " at " + fmtTime(startT) + " and " + fmtTime(endT) + "s.");
    }

    function empAddSublineAnimators(layer, lines, where) {
        var ts = CONFIG.style.text_style;
        var specs = ts.subline_animators || [];
        if (specs.length !== 2) {
            throw new Error("Subline animators in style_spec.py must be 2; found " + specs.length + " on " + where + ".");
        }
        var primarySize = Number(ts.primary_size);
        var scalePct = Number(specs[0].scale[0]);
        var subSize = primarySize * scalePct / 100;
        var rest = [];
        var gaps = 0;
        for (var li = 1; li < lines.length; li++) {
            rest.push(lines[li]);
            if (lines[li].length > 1) {
                gaps += lines[li].length - 1;
            }
        }
        var subText = rest.join("\r");
        var widths = empMeasureSublineWidths(subText, primarySize, subSize, where);
        var trackingDelta = 0;
        if (widths.scaled > 0 && widths.target > 0 && gaps > 0) {
            trackingDelta = ((widths.target - widths.scaled) / (gaps * primarySize)) * 1000;
        } else if (gaps > 0) {
            throw new Error("Could not measure the subline text width on " + where +
                " (primary width=" + widths.scaled + ", subline width=" + widths.target +
                "). The 36px subline tracking offset cannot be computed.");
        }
        var roundedDelta = Math.round(trackingDelta);
        var animators = layer.property("ADBE Text Properties").property("ADBE Text Animators");
        if (!animators) {
            throw new Error("Text Animators group is missing on " + where + ".");
        }
        for (var i = 0; i < specs.length; i++) {
            var spec = specs[i];
            var anim = null;
            try {
                anim = animators.addProperty("ADBE Text Animator");
            } catch (eAdd) {
                anim = null;
            }
            if (!anim) {
                throw new Error("Could not add subline animator on " + where + ".");
            }
            try {
                anim.name = String(spec.name);
            } catch (eName) {}
            var sel = anim.property("ADBE Text Selectors").addProperty("ADBE Text Selector");
            var adv = sel.property("ADBE Text Range Advanced");
            empSetGroupLeafByMatch(adv, "ADBE Text Range Type2", spec.selector.based_on, "subline based on", where, true);
            empSetGroupLeafByMatch(adv, "ADBE Text Range Units", spec.selector.units, "subline units", where, true);
            empSetGroupLeafByMatch(adv, "ADBE Text Selector Mode", spec.selector.mode, "subline selector mode", where, true);
            empSetGroupLeafByMatch(sel, "ADBE Text Index Start", spec.index_start, "subline index start", where, true);
            empSetGroupLeafByMatch(sel, "ADBE Text Index End", spec.index_end, "subline index end", where, true);
            var props = anim.property("ADBE Text Animator Properties");
            if (!props) {
                throw new Error("Subline animator properties are missing on " + where + ".");
            }
            var scaleProp = props.addProperty("ADBE Text Scale 3D");
            empSetParamValue(scaleProp, spec.scale, "subline scale", where, false, "ADBE Text Scale 3D");
            var trackProp = props.addProperty("ADBE Text Tracking Amount");
            var trackType = empFindLeafByMatchName(props, "ADBE Text Track Type", 0);
            if (!trackType) {
                trackType = empFindLeafByMatchName(props, "ADBE Text Track Type", 0);
                if (!trackType) {
                    try {
                        trackType = props.addProperty("ADBE Text Track Type");
                    } catch (eTt) {
                        trackType = null;
                    }
                }
            }
            if (trackType) {
                empSetParamValueIfNeeded(trackType, spec.tracking_type, "subline tracking type", where, "ADBE Text Track Type");
            }
            var amount = (spec.tracking_amount === "computed") ? roundedDelta : Number(spec.tracking_amount);
            empSetParamValue(trackProp, amount, "subline tracking amount", where, false, "ADBE Text Tracking Amount");
        }
        log("Text sublines: '" + where + "': line 1 = " + primarySize + "px, lines 2-" + lines.length + " = " + subSize +
            "px; subline tracking offset " + roundedDelta + ".");
    }

    function empAddTextEffects(layer, variantKey, where) {
        var style = CONFIG.style;
        var effects = style.text_effects || [];
        if (!effects.length) {
            throw new Error("The text effect spec is missing from style_spec.py.");
        }
        var variants = style.text_effect_variants || {};
        var variant = (variantKey && variants[variantKey]) ? variants[variantKey] : {};
        var parade = null;
        try {
            parade = layer.property("ADBE Effect Parade");
        } catch (eP) {
            parade = null;
        }
        if (!parade) {
            throw new Error("Text layer has no effect parade on " + where + ".");
        }
        var preCount = 0;
        try {
            preCount = parade.numProperties || 0;
        } catch (ePre) {
            preCount = 0;
        }
        if (preCount > 0) {
            throw new Error("Text effects expect a layer with no effects, but " + where + " already has " + preCount + ".");
        }
        var i;
        var j;
        for (i = 0; i < effects.length; i++) {
            var fxSpec = effects[i];
            var fx = null;
            try {
                fx = parade.addProperty(String(fxSpec.match_name));
            } catch (eAdd) {
                fx = null;
            }
            if (!fx) {
                throw new Error("Could not add text effect '" + fxSpec.name + "' (" + fxSpec.match_name + ") on " + where +
                    ". The plugin may be missing or disabled in After Effects.");
            }
            empRenameEffect(fx, String(fxSpec.name), where + " effect " + (i + 1));
            var fxVariant = variant[String(fxSpec.match_name)] || {};
            var params = fxSpec.params || [];
            for (j = 0; j < params.length; j++) {
                var pSpec = params[j];
                var prop = empFindLeafByMatchName(fx, String(pSpec.match_name), 0);
                if (!prop) {
                    throw new Error("Text effect parameter '" + pSpec.name + "' (" + pSpec.match_name + ") was not found on effect '" +
                        fxSpec.name + "' on " + where + ". Check the plugin version.");
                }
                var want = (fxVariant[String(pSpec.match_name)] !== undefined) ? fxVariant[String(pSpec.match_name)] : pSpec.value;
                if (pSpec.strict === false) {
                    try {
                        prop.setValue(want);
                        if (!empValuesMatch(prop.value, want)) {
                            warn("Optional text effect parameter '" + pSpec.name + "' on " + where + " kept a different value.");
                        }
                    } catch (eOpt) {
                        warn("Optional text effect parameter '" + pSpec.name + "' on " + where + " was skipped: " + eOpt.toString());
                    }
                } else {
                    empSetParamValue(prop, want, "effect '" + fxSpec.name + "' parameter '" + pSpec.name + "' (" + pSpec.match_name + ")",
                        where + " effect '" + fxSpec.name + "'", true, String(pSpec.match_name));
                }
            }
            var wantEnabled = (fxSpec.enabled !== false);
            try {
                if (fx.enabled !== wantEnabled) {
                    fx.enabled = wantEnabled;
                }
            } catch (eEn) {
                throw new Error("Could not set enabled on text effect '" + fxSpec.name + "' on " + where + ": " + eEn.toString());
            }
        }
        var finalCount = 0;
        try {
            finalCount = parade.numProperties || 0;
        } catch (eCnt) {
            finalCount = 0;
        }
        if (finalCount !== effects.length) {
            throw new Error("Text effects on " + where + " have " + finalCount + " effect(s); expected " + effects.length + ".");
        }
        for (i = 0; i < effects.length; i++) {
            var slotFx = null;
            try {
                slotFx = parade.property(i + 1);
            } catch (eSlot) {
                slotFx = null;
            }
            if (!slotFx) {
                throw new Error("Text effect slot " + (i + 1) + " is missing on " + where + ".");
            }
            var gotMatch = "";
            try {
                gotMatch = String(slotFx.matchName || "");
            } catch (eGm) {
                gotMatch = "";
            }
            if (normFxName(gotMatch) !== normFxName(String(effects[i].match_name))) {
                throw new Error("Text effect slot " + (i + 1) + " on " + where + " is '" + gotMatch + "'; expected '" + effects[i].match_name + "'.");
            }
        }
    }

    function empAddTextLayer(roleKey, textValue, layerName, startT, endT, startTime, where) {
        var style = CONFIG.style;
        var ts = style.text_style;
        var rc = ts.role_configs[roleKey];
        if (!rc) {
            throw new Error("Missing text role '" + roleKey + "' in style_spec.py.");
        }
        var lines = textLines(textValue);
        if (!lines.length) {
            throw new Error("Text for " + where + " is empty.");
        }
        var fontSize = (rc.fontSize !== undefined && rc.fontSize !== null) ? Number(rc.fontSize) :
            ((roleKey === "watermark" && ts.watermark_size !== undefined) ? Number(ts.watermark_size) : Number(ts.primary_size));
        var layer = null;
        try {
            layer = rootComp.layers.addText(lines.join("\r"));
        } catch (eAdd) {
            layer = null;
        }
        if (!layer) {
            throw new Error("Could not add text layer '" + layerName + "' on " + where + ".");
        }
        try {
            layer.name = layerName;
        } catch (eName) {}
        empSetLayerLabel(layer, ts.layer_label, where + " layer '" + layerName + "'");
        try {
            layer.quality = empLayerQualityFromDump(ts.layer_quality, where);
        } catch (eQ) {
            throw new Error("Could not set text layer quality on '" + layerName + "': " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(ts.layer_frame_blending_type, where);
        } catch (eFb) {
            throw new Error("Could not set text layer frame blending on '" + layerName + "': " + eFb.toString());
        }
        try {
            layer.audioEnabled = (ts.layer_audio_enabled === true);
        } catch (eAu) {
            warn("Could not set audioEnabled on text layer '" + layerName + "': " + eAu.toString());
        }
        try {
            layer.blendingMode = empBlendModeFromDump(rc.blend_mode || "NORMAL", where);
        } catch (eBl) {
            throw new Error("Could not set blend mode on text layer '" + layerName + "': " + eBl.toString());
        }
        try {
            layer.startTime = startTime;
            layer.inPoint = startT;
            layer.outPoint = endT;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set timing on text layer '" + layerName + "' (" + where + "): " + eTime.toString());
        }
        empApplyTransformSpec(layer, rc, where + " layer '" + layerName + "'");
        empApplyTextDocument(layer, lines.join("\r"), fontSize, rc.justification, where + " layer '" + layerName + "'");
        var fitTime = Math.min(endT - 0.0001, startT + 0.02);
        if (!(fitTime > startT)) {
            fitTime = startT;
        }
        fitTextLayer(layer, rootComp, fitTime, layerName);
        var usesTracking = (roleKey === "category" || roleKey === "win" || roleKey === "outro");
        var usesSubline = ((roleKey === "intro_a" || roleKey === "intro_b" || roleKey === "win" || roleKey === "outro") && lines.length >= 2);
        if (usesTracking) {
            empAddTrackingAnimator(layer, startT, endT, where + " layer '" + layerName + "'");
        }
        if (usesSubline) {
            empAddSublineAnimators(layer, lines, where + " layer '" + layerName + "'");
        }
        empAddTextEffects(layer, roleKey === "watermark" ? "watermark" : null, where + " layer '" + layerName + "'");
        log("Text layer: '" + layerName + "' role=" + roleKey + ", " + fmtTime(startT) + "-" + fmtTime(endT) + "s, " + fontSize +
            "px, effects=" + style.text_effects.length + (usesTracking ? ", tracking animator" : "") +
            (usesSubline ? ", subline animators" : "") + ".");
        return layer;
    }

    function empAddIntroTextAndWatermark() {
        var rc = CONFIG.style.text_style.role_configs;
        var intro = CONFIG.intro || {};
        var blocks = intro.blocks || [];
        if (!blocks.length) {
            throw new Error("The edit plan has no intro block.");
        }
        var startT = secondsFromFrames(blocks[0].start_frame);
        var endT = secondsFromFrames(blocks[blocks.length - 1].end_frame);
        var labels = intro.labels || [];
        var textA = "";
        var textB = "";
        for (var i = 0; i < labels.length; i++) {
            if (labels[i] && String(labels[i].role) === "A") {
                textA = String(labels[i].text || "");
            }
            if (labels[i] && String(labels[i].role) === "B") {
                textB = String(labels[i].text || "");
            }
        }
        if (!textA || !textB) {
            throw new Error("The edit plan must have intro labels for character A and B.");
        }
        var wmText = "";
        if (intro.watermark && intro.watermark.text !== undefined && intro.watermark.text !== null) {
            wmText = String(intro.watermark.text);
        }
        // Bottom-to-top order matches the dump: intro visual, label B, label A, watermark.
        empAddTextLayer("intro_b", textB, rc.intro_b.layer_name_prefix + textLines(textB).join(" "), startT, endT, startT, "intro label B");
        empAddTextLayer("intro_a", textA, rc.intro_a.layer_name_prefix + textLines(textA).join(" "), startT, endT, startT, "intro label A");
        if (!wmText) {
            log("Watermark: text is empty. The watermark layer is skipped.");
            return 2;
        }
        empAddTextLayer("watermark", wmText, rc.watermark.layer_name_prefix + textLines(wmText).join(" "), startT, endT, startT, "watermark");
        log("Watermark layer: '" + rc.watermark.layer_name_prefix + textLines(wmText).join(" ") + "' " + fmtTime(startT) + "-" +
            fmtTime(endT) + "s, blend=" + (rc.watermark.blend_mode || "NORMAL") + ".");
        return 3;
    }

    function empAddCategoryText(slot, where) {
        var rc = CONFIG.style.text_style.role_configs;
        var t = textLines(slot.text).join(" ");
        return empAddTextLayer("category", slot.text, rc.category.layer_name_prefix + t + " | " + t,
            secondsFromFrames(slot.start_frame), secondsFromFrames(slot.end_frame), secondsFromFrames(slot.start_frame), where);
    }

    function empAddWinText(slot, where) {
        var rc = CONFIG.style.text_style.role_configs;
        var winNum = slot.category_index + 1;
        var t = textLines(slot.text).join(" ");
        return empAddTextLayer("win", slot.text, rc.win.layer_name_prefix + winNum + " | " + t,
            secondsFromFrames(slot.start_frame), secondsFromFrames(slot.end_frame), secondsFromFrames(slot.start_frame), where);
    }

    function empAddOutroFxLayer(startT, endT, where) {
        var fxSpec = CONFIG.style.outro_fx;
        var layer = empAddAdjustmentLayer(rootComp, String(fxSpec.layer_name), startT, endT, Number(fxSpec.layer_label), where);
        var parade = null;
        try {
            parade = layer.property("ADBE Effect Parade");
        } catch (eP) {
            parade = null;
        }
        if (!parade) {
            throw new Error("Outro FX layer has no effect parade on " + where + ".");
        }
        var fx = null;
        try {
            fx = parade.addProperty(String(fxSpec.effect_match_name));
        } catch (eAdd) {
            fx = null;
        }
        if (!fx) {
            throw new Error("Could not add effect '" + fxSpec.effect_name + "' (" + fxSpec.effect_match_name + ") on " + where + ".");
        }
        var gotMatch = "";
        try {
            gotMatch = String(fx.matchName || "");
        } catch (eM) {
            gotMatch = "";
        }
        if (normFxName(gotMatch) !== normFxName(String(fxSpec.effect_match_name))) {
            throw new Error("Outro FX effect is '" + gotMatch + "'; expected '" + fxSpec.effect_match_name + "'.");
        }
        empRenameEffect(fx, String(fxSpec.effect_name), where);
        var params = fxSpec.params || [];
        for (var i = 0; i < params.length; i++) {
            var pSpec = params[i];
            var prop = empFindLeafByMatchName(fx, String(pSpec.match_name), 0);
            if (!prop) {
                throw new Error("Outro FX parameter '" + pSpec.name + "' (" + pSpec.match_name + ") was not found on " + where + ".");
            }
            empSetParamValue(prop, pSpec.value, "effect '" + fxSpec.effect_name + "' parameter '" + pSpec.name + "' (" + pSpec.match_name + ")",
                where, false, String(pSpec.match_name));
        }
        var wantEnabled = (fxSpec.effect_enabled !== false);
        try {
            if (fx.enabled !== wantEnabled) {
                fx.enabled = wantEnabled;
            }
        } catch (eEn) {
            throw new Error("Could not set enabled on outro Exposure: " + eEn.toString());
        }
        var expProp = empFindLeafByMatchName(fx, String(fxSpec.exposure_match_name), 0);
        if (!expProp) {
            expProp = empFindLeafByName(fx, String(fxSpec.exposure_name), 0);
        }
        if (!expProp) {
            throw new Error("Outro Exposure keyed control was not found on " + where + ".");
        }
        var keys = fxSpec.keys || [];
        if (keys.length !== 2) {
            throw new Error("Outro FX keys in style_spec.py must be 2; found " + keys.length + ".");
        }
        var peakFrame = Number(CONFIG.outro.start_frame) + Number(fxSpec.peak_offset_frames);
        if (peakFrame >= Number(CONFIG.outro.end_frame)) {
            peakFrame = Number(CONFIG.outro.end_frame) - 1;
            if (peakFrame <= Number(CONFIG.outro.start_frame)) {
                peakFrame = Number(CONFIG.outro.start_frame);
            }
            warn("Outro FX: outro is shorter than " + fxSpec.peak_offset_frames + " frames; peak moved to frame " + peakFrame + ".");
        }
        var keyTimes = [startT, secondsFromFrames(peakFrame)];
        empApplySpecKeyframes(expProp, keyTimes, keys, where, "Outro FX Exposure");
        log("Outro FX: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) + "s, Exposure keys " +
            keys[0].value + " -> " + keys[1].value + " at " + fmtTime(keyTimes[0]) + " and " + fmtTime(keyTimes[1]) + "s.");
        return layer;
    }

    function empBuildOutro() {
        var spec = CONFIG.style.outro_slot;
        var outro = CONFIG.outro || {};
        if (!outro.clip || !outro.clip.path) {
            throw new Error("The edit plan has no outro clip.");
        }
        var startT = secondsFromFrames(outro.start_frame);
        var endT = secondsFromFrames(outro.end_frame);
        var compDur = Number(rootComp.duration);
        if (endT > compDur) {
            endT = compDur;
        }
        if (!(endT > startT)) {
            throw new Error("Outro timing is invalid: " + outro.start_frame + "-" + outro.end_frame + " frames.");
        }
        var where = "outro";
        var clip = outro.clip;
        var footage = importFootage(clip.path, where + " clip");
        var footageDur = 0;
        try {
            footageDur = Number(footage.duration);
        } catch (eFd) {
            footageDur = 0;
        }
        if (!(footageDur > 0.01)) {
            throw new Error("Outro clip has an invalid duration: " + clip.path);
        }
        var layer = null;
        try {
            layer = rootComp.layers.add(footage);
        } catch (eAdd) {
            layer = null;
        }
        if (!layer) {
            throw new Error("Could not add outro hero " + clip.path + ".");
        }
        try {
            layer.name = String(spec.root_layer_name);
        } catch (eName) {}
        try {
            layer.audioEnabled = (spec.audio_enabled === true);
        } catch (eAu) {}
        try {
            if (layer.timeRemapEnabled) {
                layer.timeRemapEnabled = false;
            }
        } catch (eRm) {}
        coverAndCenterLeaf(layer, footage, rootW, rootH, "F", rootW, rootH, where + " hero");
        var plan = computeOffset(footageDur, 0, endT - startT, where + " (" + clip.path + ")");
        try {
            layer.stretch = plan.stretch;
            layer.startTime = startT;
            layer.inPoint = startT;
            layer.outPoint = endT;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set outro hero timing on " + where + ": " + eTime.toString());
        }
        empSetLayerLabel(layer, spec.clip_layer_label, where + " hero");
        try {
            layer.quality = empLayerQualityFromDump(spec.clip_quality, where + " hero");
        } catch (eQ) {
            throw new Error("Could not set outro hero quality: " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(spec.clip_frame_blending_type, where + " hero");
        } catch (eFb) {
            throw new Error("Could not set outro hero frame blending: " + eFb.toString());
        }
        applyColorGrade(layer, "outro hero (root layer, direct clip)");
        log("Outro hero: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) + "s, clip='" + clipBaseName(clip.path) +
            "', stretch=" + plan.stretch + "%, quality=" + String(layer.quality) + ", frameBlendingType=" + String(layer.frameBlendingType) + ".");
        var texts = outro.texts || [];
        var outroText = "";
        if (texts.length && texts[0] && texts[0].text !== undefined && texts[0].text !== null) {
            outroText = String(texts[0].text);
        }
        if (!outroText) {
            throw new Error("The edit plan has no outro winner text.");
        }
        empAddTextLayer("outro", outroText, String(spec.text_name_prefix) + textLines(outroText).join(" "), startT, endT, startT, where);
        empAddOutroFxLayer(startT, endT, where);
        return 3;
    }

    function empAddAudioLayer(where) {
        var spec = CONFIG.style.audio_layer;
        var path = String(CONFIG.audio_path || "");
        if (!path || !fileExists(path)) {
            throw new Error("Missing song audio: " + path);
        }
        var footage = importFootage(path, "song audio");
        var layer = null;
        try {
            layer = rootComp.layers.add(footage);
        } catch (eAdd) {
            layer = null;
        }
        if (!layer) {
            throw new Error("Could not add song audio layer: " + path);
        }
        try {
            layer.name = String(spec.name);
        } catch (eName) {}
        var compDur = Number(rootComp.duration);
        try {
            layer.stretch = Number(spec.stretch);
            layer.startTime = 0;
            layer.inPoint = 0;
            layer.outPoint = compDur;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set song audio timing: " + eTime.toString());
        }
        empSetLayerLabel(layer, spec.label, where);
        try {
            layer.quality = empLayerQualityFromDump(spec.quality, where);
        } catch (eQ) {
            throw new Error("Could not set song audio quality: " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(spec.frame_blending_type, where);
        } catch (eFb) {
            warn("Could not set song audio frame blending: " + eFb.toString());
        }
        try {
            layer.audioEnabled = (spec.audio_enabled === true);
        } catch (eAu) {
            warn("Could not enable audio on song layer: " + eAu.toString());
        }
        try {
            layer.blendingMode = empBlendModeFromDump(spec.blend_mode || "NORMAL", where);
        } catch (eBl) {
            warn("Could not set song audio blend mode: " + eBl.toString());
        }
        empApplyTransformSpec(layer, spec, where, true);
        log("Audio layer: '" + layer.name + "' 0-" + fmtTime(compDur) + "s, file='" + clipBaseName(path) + "'.");
        return layer;
    }

    function empAddFadeLayer(spec, startT, endT, where) {
        var layer = null;
        try {
            layer = rootComp.layers.addShape();
        } catch (eAdd) {
            layer = null;
        }
        if (!layer) {
            throw new Error("Could not add shape layer '" + spec.name + "' on " + where + ".");
        }
        try {
            layer.name = String(spec.name);
        } catch (eName) {}
        try {
            layer.startTime = startT;
            layer.inPoint = startT;
            layer.outPoint = endT;
            layer.enabled = true;
        } catch (eTime) {
            throw new Error("Could not set timing on '" + spec.name + "' (" + where + "): " + eTime.toString());
        }
        empSetLayerLabel(layer, spec.label, where);
        try {
            layer.quality = empLayerQualityFromDump(spec.quality, where);
        } catch (eQ) {
            throw new Error("Could not set quality on '" + spec.name + "': " + eQ.toString());
        }
        try {
            layer.frameBlendingType = empFrameBlendingTypeFromDump(spec.frame_blending_type, where);
        } catch (eFb) {
            throw new Error("Could not set frame blending on '" + spec.name + "': " + eFb.toString());
        }
        try {
            layer.audioEnabled = (spec.audio_enabled === true);
        } catch (eAu) {}
        try {
            layer.blendingMode = empBlendModeFromDump(spec.blend_mode || "NORMAL", where);
        } catch (eBl) {
            throw new Error("Could not set blend mode on '" + spec.name + "': " + eBl.toString());
        }
        empSetTransformValue(layer, "ADBE Anchor Point", spec.anchor_point, where);
        empSetTransformValue(layer, "ADBE Position", spec.position, where);
        empSetTransformValue(layer, "ADBE Scale", spec.scale, where);
        empSetTransformValue(layer, "ADBE Rotate Z", spec.rotation, where);
        var rootVectors = null;
        try {
            rootVectors = layer.property("ADBE Root Vectors Group");
        } catch (eV) {
            rootVectors = null;
        }
        if (!rootVectors) {
            throw new Error("Shape contents are missing on '" + spec.name + "' (" + where + ").");
        }
        var group = rootVectors.addProperty("ADBE Vector Group");
        if (!group) {
            throw new Error("Could not add vector group on '" + spec.name + "' (" + where + ").");
        }
        try {
            group.name = String(spec.rect_group_name);
        } catch (eGn) {}
        var contents = group.property("ADBE Vectors Group");
        if (!contents) {
            throw new Error("Vector group contents are missing on '" + spec.name + "' (" + where + ").");
        }
        var rect = contents.addProperty("ADBE Vector Shape - Rect");
        if (!rect) {
            throw new Error("Could not add rectangle path on '" + spec.name + "' (" + where + ").");
        }
        empSetGroupLeafByMatch(rect, "ADBE Vector Rect Size", spec.rect_size, "rectangle size", where, true);
        empSetGroupLeafByMatch(rect, "ADBE Vector Rect Position", spec.rect_position, "rectangle position", where, true);
        empSetGroupLeafByMatch(rect, "ADBE Vector Rect Roundness", spec.rect_roundness, "rectangle roundness", where, true);
        var stroke = contents.addProperty("ADBE Vector Graphic - Stroke");
        if (!stroke) {
            throw new Error("Could not add stroke on '" + spec.name + "' (" + where + ").");
        }
        empSetGroupLeafByMatch(stroke, "ADBE Vector Stroke Color", spec.stroke_color, "stroke color", where, true);
        empSetGroupLeafByMatch(stroke, "ADBE Vector Stroke Opacity", spec.stroke_opacity, "stroke opacity", where, true);
        empSetGroupLeafByMatch(stroke, "ADBE Vector Stroke Width", spec.stroke_width, "stroke width", where, true);
        var fill = contents.addProperty("ADBE Vector Graphic - Fill");
        if (!fill) {
            throw new Error("Could not add fill on '" + spec.name + "' (" + where + ").");
        }
        empSetGroupLeafByMatch(fill, "ADBE Vector Fill Color", spec.fill_color, "fill color", where, true);
        empSetGroupLeafByMatch(fill, "ADBE Vector Fill Opacity", spec.fill_opacity, "fill opacity", where, true);
        var gt = empFindLeafByMatchName(group, "ADBE Vector Transform Group", 0);
        if (gt) {
            empSetGroupLeafByMatch(gt, "ADBE Vector Anchor", spec.group_anchor, "group anchor", where, true);
            empSetGroupLeafByMatch(gt, "ADBE Vector Position", spec.group_position, "group position", where, true);
            empSetGroupLeafByMatch(gt, "ADBE Vector Scale", spec.group_scale, "group scale", where, true);
            empSetGroupLeafByMatch(gt, "ADBE Vector Group Opacity", spec.group_opacity, "group opacity", where, true);
        } else {
            throw new Error("Vector group transform was not found on '" + spec.name + "' (" + where + ").");
        }
        var opacityProp = null;
        try {
            opacityProp = layer.property("ADBE Transform Group").property("ADBE Opacity");
        } catch (eOp) {
            opacityProp = null;
        }
        if (!opacityProp) {
            throw new Error("Opacity property was not found on '" + spec.name + "' (" + where + ").");
        }
        var opacityKeys = spec.opacity_keys || [];
        if (opacityKeys.length !== 2) {
            throw new Error("Fade opacity keys in style_spec.py must be 2; found " + opacityKeys.length + ".");
        }
        var keyTimes = [startT, endT - 1 / rootFps];
        empApplySpecKeyframes(opacityProp, keyTimes, opacityKeys, where, "fade opacity");
        log("Fade layer: '" + layer.name + "' " + fmtTime(startT) + "-" + fmtTime(endT) + "s, opacity keys " +
            opacityKeys[0].value + " -> " + opacityKeys[1].value + " at " + fmtTime(keyTimes[0]) + " and " + fmtTime(keyTimes[1]) + "s.");
        return layer;
    }

    function empBuildFadeLayers() {
        var fl = CONFIG.style.fade_layers;
        var fi = fl.fade_in;
        var fo = fl.fade_out;
        var compDur = Number(rootComp.duration);
        var compFrames = Math.round(compDur * rootFps);
        var totalFrames = Number(CONFIG.timeline.total_frames);
        if (!(totalFrames > 0)) {
            totalFrames = compFrames;
        }
        var fiStart = Number(fi.start_frame) / rootFps;
        var fiEnd = Math.min(Number(fi.end_frame) / rootFps, compDur);
        if (!(fiEnd > fiStart)) {
            throw new Error("Fade In timing is invalid.");
        }
        var foEnd = Math.min(totalFrames / rootFps, compDur);
        var foStart = foEnd - Number(fo.frames_before_end) / rootFps;
        if (!(foStart >= 0) || !(foEnd > foStart)) {
            throw new Error("Fade Out timing is invalid: the edit is too short for a " + fo.frames_before_end + "-frame fade.");
        }
        empAddFadeLayer(fi, fiStart, fiEnd, "fade in");
        empAddFadeLayer(fo, foStart, foEnd, "fade out");
        return 2;
    }

    function empVerifyTextLayer(layer, exp, where) {
        if (!(layer instanceof TextLayer)) {
            throw new Error("Root stack check: " + where + " ('" + exp.name + "') is not a text layer.");
        }
        var tp = null;
        try {
            tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
        } catch (eTp) {
            tp = null;
        }
        if (!tp) {
            throw new Error("Root stack check: Source Text is missing on " + where + " ('" + exp.name + "').");
        }
        if (String(tp.value.text) !== String(exp.text)) {
            throw new Error("Root stack check: text on " + where + " ('" + exp.name + "') is '" + String(tp.value.text) + "'; expected '" + exp.text + "'.");
        }
        var parade = layer.property("ADBE Effect Parade");
        var fxCount = parade ? (parade.numProperties || 0) : 0;
        var wantFx = CONFIG.style.text_effects.length;
        if (fxCount !== wantFx) {
            throw new Error("Root stack check: " + where + " ('" + exp.name + "') has " + fxCount + " text effect(s); expected " + wantFx + ".");
        }
        var animators = layer.property("ADBE Text Properties").property("ADBE Text Animators");
        var animCount = animators ? (animators.numProperties || 0) : 0;
        var wantAnim = 0;
        var isMultiLine = (String(exp.text).indexOf("\r") >= 0 || String(exp.text).indexOf("\n") >= 0);
        if (exp.role === "category") {
            wantAnim = 1;
        } else if (exp.role === "win" || exp.role === "outro") {
            wantAnim = isMultiLine ? 3 : 1;
        } else if (exp.role === "intro_a" || exp.role === "intro_b") {
            wantAnim = isMultiLine ? 2 : 0;
        }
        if (animCount !== wantAnim) {
            throw new Error("Root stack check: " + where + " ('" + exp.name + "') has " + animCount + " text animator(s); expected " + wantAnim + ".");
        }
        if (exp.role === "category" || exp.role === "win" || exp.role === "outro") {
            var trackingKeys = -1;
            for (var ai = 1; ai <= animCount; ai++) {
                var anim = animators.property(ai);
                var props = anim.property("ADBE Text Animator Properties");
                var track = empFindLeafByMatchName(props, "ADBE Text Tracking Amount", 0);
                if (track && (track.numKeys || 0) > 0) {
                    trackingKeys = track.numKeys;
                }
            }
            if (trackingKeys !== 2) {
                throw new Error("Root stack check: " + where + " ('" + exp.name + "') has " + trackingKeys +
                    " keyed tracking amount(s); expected 2.");
            }
        }
        if (exp.role === "watermark") {
            var wantBlend = empBlendModeFromDump(CONFIG.style.text_style.role_configs.watermark.blend_mode || "COLOR_DODGE", where);
            var gotBlend = null;
            try {
                gotBlend = layer.blendingMode;
            } catch (eGb) {
                gotBlend = null;
            }
            if (!empValuesMatch(gotBlend, wantBlend)) {
                throw new Error("Root stack check: watermark blend mode on " + where + " is " + empValueText(gotBlend) +
                    "; expected Color Dodge (" + String(wantBlend) + ").");
            }
        }
    }

    function empVerifyRootStack() {
        var style = CONFIG.style;
        var rc = style.text_style.role_configs;
        var fxSuffix = String(style.category_fx.layer_name_suffix);
        var expected = [];
        expected.push({ name: String(style.audio_layer.name), kind: "audio" });
        expected.push({ name: empIntroLayerName(), kind: "visual" });
        var intro = CONFIG.intro || {};
        var labels = intro.labels || [];
        var textA = "";
        var textB = "";
        for (var li = 0; li < labels.length; li++) {
            if (labels[li] && String(labels[li].role) === "A") {
                textA = String(labels[li].text || "");
            }
            if (labels[li] && String(labels[li].role) === "B") {
                textB = String(labels[li].text || "");
            }
        }
        var wmText = String((intro.watermark && intro.watermark.text) ? intro.watermark.text : "");
        expected.push({ name: rc.intro_b.layer_name_prefix + textLines(textB).join(" "), kind: "text", role: "intro_b", text: textLines(textB).join("\r") });
        expected.push({ name: rc.intro_a.layer_name_prefix + textLines(textA).join(" "), kind: "text", role: "intro_a", text: textLines(textA).join("\r") });
        if (wmText) {
            expected.push({ name: rc.watermark.layer_name_prefix + textLines(wmText).join(" "), kind: "text", role: "watermark", text: textLines(wmText).join("\r") });
        }
        var slots = CONFIG.slots || [];
        for (var si = 0; si < slots.length; si++) {
            var slot = slots[si];
            if (!slot) {
                continue;
            }
            var st = textLines(slot.text).join(" ");
            var stDoc = textLines(slot.text).join("\r");
            if (slot.kind === "category") {
                expected.push({ name: EMP_CATEGORY_PREFIX + slot.text, kind: "visual" });
                expected.push({ name: rc.category.layer_name_prefix + st + " | " + st, kind: "text", role: "category", text: stDoc });
                expected.push({ name: EMP_CATEGORY_PREFIX + slot.text + fxSuffix, kind: "slotfx" });
            } else if (slot.kind === "win") {
                var winNum = slot.category_index + 1;
                expected.push({ name: EMP_WIN_PREFIX + winNum, kind: "visual" });
                expected.push({ name: rc.win.layer_name_prefix + winNum + " | " + st, kind: "text", role: "win", text: stDoc });
                expected.push({ name: EMP_WIN_PREFIX + winNum + fxSuffix, kind: "slotfx" });
            }
        }
        var outro = CONFIG.outro || {};
        var outroText = String((outro.texts && outro.texts[0]) ? outro.texts[0].text : "");
        expected.push({ name: String(style.outro_slot.root_layer_name), kind: "visual" });
        expected.push({ name: String(style.outro_slot.text_name_prefix) + textLines(outroText).join(" "), kind: "text", role: "outro", text: textLines(outroText).join("\r") });
        expected.push({ name: String(style.outro_fx.layer_name), kind: "outrofx" });
        expected.push({ name: String(style.fade_layers.fade_in.name), kind: "fade" });
        expected.push({ name: String(style.fade_layers.fade_out.name), kind: "fade" });
        var actual = Number(rootComp.numLayers);
        if (actual !== expected.length) {
            throw new Error("Root stack check: root comp has " + actual + " layer(s); expected " + expected.length + ".");
        }
        for (var i = 0; i < expected.length; i++) {
            var exp = expected[i];
            var layer = rootComp.layer(actual - i);
            var nm = "";
            try {
                nm = String(layer.name || "");
            } catch (eNm) {
                nm = "";
            }
            var where = "root position " + (i + 1) + " (from bottom)";
            if (nm !== exp.name) {
                throw new Error("Root stack check failed at " + where + ": found '" + nm + "'; expected '" + exp.name + "'.");
            }
            if (exp.kind === "text") {
                empVerifyTextLayer(layer, exp, where);
            } else if (exp.kind === "audio") {
                if (!(layer instanceof AVLayer) || layer.audioEnabled !== true) {
                    throw new Error("Root stack check: audio layer '" + nm + "' is not an enabled AV audio layer.");
                }
                var audioFx = layer.property("ADBE Effect Parade");
                if (audioFx && (audioFx.numProperties || 0) !== 0) {
                    throw new Error("Root stack check: audio layer '" + nm + "' has effects; expected none.");
                }
            } else if (exp.kind === "slotfx" || exp.kind === "outrofx") {
                if (layer.adjustmentLayer !== true) {
                    throw new Error("Root stack check: '" + nm + "' is not an adjustment layer.");
                }
                var parade = layer.property("ADBE Effect Parade");
                if (!parade || (parade.numProperties || 0) !== 1) {
                    throw new Error("Root stack check: '" + nm + "' has " + (parade ? parade.numProperties : 0) + " effect(s); expected 1.");
                }
                var fxSpec = (exp.kind === "slotfx") ? style.category_fx : style.outro_fx;
                var fx = parade.property(1);
                var expProp = empFindLeafByMatchName(fx, String(fxSpec.exposure_match_name), 0);
                var wantKeys = (exp.kind === "slotfx") ? 3 : 2;
                if (!expProp || (expProp.numKeys || 0) !== wantKeys) {
                    throw new Error("Root stack check: Exposure on '" + nm + "' has " + (expProp ? expProp.numKeys : 0) +
                        " key(s); expected " + wantKeys + ".");
                }
            } else if (exp.kind === "fade") {
                if (!(layer instanceof ShapeLayer)) {
                    throw new Error("Root stack check: fade layer '" + nm + "' is not a shape layer.");
                }
                var fadeOp = layer.property("ADBE Transform Group").property("ADBE Opacity");
                if (!fadeOp || (fadeOp.numKeys || 0) !== 2) {
                    throw new Error("Root stack check: fade layer '" + nm + "' has " + (fadeOp ? fadeOp.numKeys : 0) + " opacity key(s); expected 2.");
                }
                var vectors = layer.property("ADBE Root Vectors Group");
                if (!vectors || (vectors.numProperties || 0) < 1) {
                    throw new Error("Root stack check: fade layer '" + nm + "' has no rectangle contents.");
                }
            }
        }
        log("Root stack check: " + actual + " layers in expected bottom-to-top order; text effects, animators, tracking keys, FX keys and fade keys verified.");
    }

    function empStringEndsWith(text, suffix) {
        var s = String(text);
        var suf = String(suffix);
        if (suf.length > s.length) {
            return false;
        }
        return s.substring(s.length - suf.length) === suf;
    }

    function empCurrentProjectIsIncompleteEmptyBuild() {
        // A failed empty-project build leaves an unsaved project that contains
        // only empty-build comps and layers. Stage 1: exactly the main comp
        // with the grade layer and test clip. Stage 2/3/4: the main comp with
        // only `Intro 1`, `Category | ...` and `Win | N` visual layers, their
        // FX layers, and `Intro Slot N`, `Split Slot N` and `Win Slot N`
        // precomps that hold only clip layers (and the split/intro grade
        // adjustment layer). Only those signatures are safe to discard
        // without saving.
        if (!app.project) {
            return false;
        }
        var currentFile = null;
        try {
            currentFile = app.project.file;
        } catch (eFile) {
            currentFile = null;
        }
        if (currentFile) {
            return false;
        }
        var rootName = (CONFIG.mapping && CONFIG.mapping.root_comp) ? String(CONFIG.mapping.root_comp) : "";
        var comps = [];
        var itemCount = 0;
        try {
            itemCount = app.project.numItems || 0;
        } catch (eItems) {
            return false;
        }
        for (var i = 1; i <= itemCount; i++) {
            var item = null;
            try {
                item = app.project.item(i);
            } catch (eItem) {
                item = null;
            }
            if (item instanceof CompItem) {
                comps.push(item);
            }
        }
        if (!comps.length) {
            return false;
        }
        var rootIndex = -1;
        for (var ri = 0; ri < comps.length; ri++) {
            if (String(comps[ri].name) === rootName) {
                rootIndex = ri;
                break;
            }
        }
        if (rootIndex < 0) {
            return false;
        }
        // Stage 1 exact old signature.
        if (comps.length === 1) {
            var st1 = comps[0];
            var st1Count = 0;
            try {
                st1Count = st1.numLayers || 0;
            } catch (eSt1) {
                st1Count = 0;
            }
            if (st1Count === 2) {
                var hasGrade = false;
                var hasClip = false;
                for (var j = 1; j <= st1Count; j++) {
                    var st1Layer = null;
                    try {
                        st1Layer = st1.layer(j);
                    } catch (eSt1Layer) {
                        st1Layer = null;
                    }
                    if (!st1Layer) {
                        continue;
                    }
                    var st1Name = "";
                    try {
                        st1Name = String(st1Layer.name || "");
                    } catch (eSt1Name) {
                        st1Name = "";
                    }
                    if (st1Name === EMP_GRADE_LAYER_NAME) {
                        hasGrade = true;
                    }
                    if (st1Name.indexOf(EMP_TEST_CLIP_PREFIX) === 0) {
                        hasClip = true;
                    }
                }
                if (hasGrade && hasClip) {
                    return true;
                }
            }
        }
        // Stage 2/3/4/5-8 signature.
        var hasOwnSignature = false;
        var introLayerName = empIntroLayerName();
        var fxSuffix = " FX";
        var detStyle = CONFIG.style || {};
        if (detStyle.category_fx && detStyle.category_fx.layer_name_suffix) {
            fxSuffix = String(detStyle.category_fx.layer_name_suffix);
        }
        var detAudioName = detStyle.audio_layer ? String(detStyle.audio_layer.name || "") : "";
        var detOutroHero = detStyle.outro_slot ? String(detStyle.outro_slot.root_layer_name || "") : "";
        var detOutroFx = detStyle.outro_fx ? String(detStyle.outro_fx.layer_name || "") : "";
        var detFadeInName = (detStyle.fade_layers && detStyle.fade_layers.fade_in) ? String(detStyle.fade_layers.fade_in.name || "") : "";
        var detFadeOutName = (detStyle.fade_layers && detStyle.fade_layers.fade_out) ? String(detStyle.fade_layers.fade_out.name || "") : "";
        var detRc = (detStyle.text_style && detStyle.text_style.role_configs) ? detStyle.text_style.role_configs : {};
        var detIntroAPrefix = detRc.intro_a ? String(detRc.intro_a.layer_name_prefix || "") : "";
        var detIntroBPrefix = detRc.intro_b ? String(detRc.intro_b.layer_name_prefix || "") : "";
        var detWmPrefix = detRc.watermark ? String(detRc.watermark.layer_name_prefix || "") : "";
        var detOutroTextPrefix = detRc.outro ? String(detRc.outro.layer_name_prefix || "") : "";
        for (var ci = 0; ci < comps.length; ci++) {
            var comp = comps[ci];
            var cname = "";
            try {
                cname = String(comp.name || "");
            } catch (eCname) {
                cname = "";
            }
            var layerCount = 0;
            try {
                layerCount = comp.numLayers || 0;
            } catch (eLayers) {
                layerCount = 0;
            }
            if (ci === rootIndex) {
                for (var li = 1; li <= layerCount; li++) {
                    var layer = null;
                    try {
                        layer = comp.layer(li);
                    } catch (eLayer) {
                        layer = null;
                    }
                    if (!layer) {
                        return false;
                    }
                    var layerName = "";
                    try {
                        layerName = String(layer.name || "");
                    } catch (eLayerName) {
                        layerName = "";
                    }
                    var isAdj = false;
                    try {
                        isAdj = (layer.adjustmentLayer === true);
                    } catch (eAdj) {
                        isAdj = false;
                    }
                    var isText = (layer instanceof TextLayer);
                    var isShape = (layer instanceof ShapeLayer);
                    var src = null;
                    try {
                        src = layer.source;
                    } catch (eSrc) {
                        src = null;
                    }
                    // Song audio, bottom layer.
                    if (detAudioName && layerName === detAudioName && !isText && !isShape && !isAdj && (src instanceof FootageItem)) {
                        hasOwnSignature = true;
                        continue;
                    }
                    // Intro visual precomp layer.
                    if (layerName === introLayerName && src instanceof CompItem) {
                        var introSrcName = "";
                        try {
                            introSrcName = String(src.name || "");
                        } catch (eIsrc) {
                            introSrcName = "";
                        }
                        if (introSrcName.indexOf(EMP_INTRO_PRECOMP_PREFIX) !== 0) {
                            return false;
                        }
                        hasOwnSignature = true;
                        continue;
                    }
                    // Intro labels, watermark and outro winner text.
                    if (isText && ((detIntroAPrefix && layerName.indexOf(detIntroAPrefix) === 0) ||
                        (detIntroBPrefix && layerName.indexOf(detIntroBPrefix) === 0) ||
                        (detWmPrefix && layerName.indexOf(detWmPrefix) === 0) ||
                        (detOutroTextPrefix && layerName.indexOf(detOutroTextPrefix) === 0))) {
                        hasOwnSignature = true;
                        continue;
                    }
                    // Outro hero direct clip layer.
                    if (detOutroHero && layerName === detOutroHero && !isText && !isShape && !isAdj && (src instanceof FootageItem)) {
                        hasOwnSignature = true;
                        continue;
                    }
                    // Outro FX adjustment layer (or its partial solid).
                    if (detOutroFx && layerName === detOutroFx && (isAdj || (!isText && !isShape && (src instanceof FootageItem)))) {
                        hasOwnSignature = true;
                        continue;
                    }
                    // Fade shape layers.
                    if (isShape && ((detFadeInName && layerName === detFadeInName) || (detFadeOutName && layerName === detFadeOutName))) {
                        hasOwnSignature = true;
                        continue;
                    }
                    var isCatName = (layerName.indexOf(EMP_CATEGORY_PREFIX) === 0);
                    var isWinName = (layerName.indexOf(EMP_WIN_PREFIX) === 0);
                    if (!isCatName && !isWinName) {
                        return false;
                    }
                    // Category and win text layers.
                    if (isText) {
                        hasOwnSignature = true;
                        continue;
                    }
                    if (isAdj && empStringEndsWith(layerName, fxSuffix)) {
                        hasOwnSignature = true;
                        continue;
                    }
                    if (isAdj) {
                        return false;
                    }
                    if (src instanceof CompItem) {
                        var srcName = "";
                        try {
                            srcName = String(src.name || "");
                        } catch (eSrcName) {
                            srcName = "";
                        }
                        var wantPrePrefix = isCatName ? EMP_SPLIT_PRECOMP_PREFIX : EMP_WIN_PRECOMP_PREFIX;
                        if (srcName.indexOf(wantPrePrefix) !== 0) {
                            return false;
                        }
                        hasOwnSignature = true;
                        continue;
                    }
                    // Partial build: the FX solid layer exists before it is
                    // marked as an adjustment layer.
                    if (empStringEndsWith(layerName, fxSuffix) && (src instanceof FootageItem)) {
                        hasOwnSignature = true;
                        continue;
                    }
                    return false;
                }
            } else {
                var isSplitPre = (cname.indexOf(EMP_SPLIT_PRECOMP_PREFIX) === 0);
                var isWinPre = (cname.indexOf(EMP_WIN_PRECOMP_PREFIX) === 0);
                var isIntroPre = (cname.indexOf(EMP_INTRO_PRECOMP_PREFIX) === 0);
                if (!isSplitPre && !isWinPre && !isIntroPre) {
                    return false;
                }
                hasOwnSignature = true;
                for (var pl = 1; pl <= layerCount; pl++) {
                    var pLayer = null;
                    try {
                        pLayer = comp.layer(pl);
                    } catch (ePLayer) {
                        pLayer = null;
                    }
                    if (!pLayer) {
                        return false;
                    }
                    var pName = "";
                    try {
                        pName = String(pLayer.name || "");
                    } catch (ePName) {
                        pName = "";
                    }
                    var pAdj = false;
                    try {
                        pAdj = (pLayer.adjustmentLayer === true);
                    } catch (ePAdj) {
                        pAdj = false;
                    }
                    if ((isSplitPre || isIntroPre) && pAdj && pName === EMP_GRADE_LAYER_NAME) {
                        continue;
                    }
                    var pSrc = null;
                    try {
                        pSrc = pLayer.source;
                    } catch (ePSrc) {
                        pSrc = null;
                    }
                    if (pSrc instanceof FootageItem) {
                        continue;
                    }
                    return false;
                }
            }
        }
        return hasOwnSignature;
    }

    function runEmpty() {
        empValidateConfig();
        empCheckPreflight();
        var dirty = false;
        try {
            dirty = app.project ? (app.project.dirty === true) : false;
        } catch (eDirty) {
            dirty = false;
        }
        if (dirty) {
            if (empCurrentProjectIsIncompleteEmptyBuild()) {
                log("Previous empty-project build left an unsaved incomplete project. Closing it without saving to start clean.");
                try {
                    if (!app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES)) {
                        throw new Error("After Effects did not close the project.");
                    }
                } catch (eClose) {
                    throw new Error("Could not discard the unsaved incomplete empty-project build. Close it in After Effects without saving, then run the build again. (" + eClose.toString() + ")");
                }
            } else {
                throw new Error("After Effects has unsaved changes in another project. Save or close it, then run this script again.");
            }
        }
        var style = CONFIG.style;
        log("VS Edit Builder empty-project build started (stage: " + style.stage + ").");
        log("App version: " + APP_VERSION + ".");
        log("New empty project build. " + style.stage_label + ".");
        try {
            log("Keep open after build: exitAfterLaunchAndEval=" + String(app.exitAfterLaunchAndEval) + ".");
        } catch (eKeepLog) {
        }
        try {
            app.newProject();
        } catch (eNew) {
            throw new Error("Could not create a new empty After Effects project: " + eNew.toString());
        }
        if (!app.project) {
            throw new Error("No project is open after creating a new empty project.");
        }
        try {
            app.project.bitsPerChannel = Number(style.project.bits_per_channel);
        } catch (eBits) {
            warn("Could not set project bits per channel to " + style.project.bits_per_channel + ": " + eBits.toString());
        }
        if (style.project.working_space !== undefined && style.project.working_space !== null) {
            try {
                if (app.project.workingSpace !== undefined && String(app.project.workingSpace) !== String(style.project.working_space)) {
                    app.project.workingSpace = String(style.project.working_space);
                }
            } catch (eWs) {
                log("Project working space was left at the application default: " + eWs.toString());
            }
        }
        outputFile = pickUniqueOutputFile(new File(CONFIG.output_aep));
        if (normPath(outputFile.fsName) !== normPath(CONFIG.output_aep)) {
            log("Output file already exists. Saving a new file instead: " + outputFile.fsName);
        }
        log("Output: " + outputFile.fsName);
        var spec = style.root_comp;
        var duration = Number(CONFIG.timeline.duration);
        if (!(duration > 0)) {
            throw new Error("Timeline duration is invalid.");
        }
        var fps = Number(CONFIG.timeline.fps);
        if (!(fps > 0)) {
            fps = Number(spec.frame_rate);
        }
        if (!(fps > 0)) {
            throw new Error("Frame rate is invalid.");
        }
        var width = Number(spec.width);
        var height = Number(spec.height);
        if (!(width > 0) || !(height > 0)) {
            throw new Error("Root comp size in style_spec.py is invalid.");
        }
        var compName = (CONFIG.mapping && CONFIG.mapping.root_comp) ? String(CONFIG.mapping.root_comp) : "MAIN EDIT";
        var comp = null;
        try {
            comp = app.project.items.addComp(compName, width, height, Number(spec.pixel_aspect), duration, fps);
        } catch (eComp) {
            throw new Error("Could not create the main comp: " + eComp.toString());
        }
        if (!comp) {
            throw new Error("Could not create the main comp.");
        }
        rootComp = comp;
        rootFps = fps;
        rootW = width;
        rootH = height;
        try {
            comp.bgColor = spec.bg_color;
        } catch (eBg) {
            warn("Could not set main comp background color: " + eBg.toString());
        }
        try {
            comp.motionBlur = (spec.motion_blur === true);
        } catch (eMb) {
            warn("Could not set main comp motion blur: " + eMb.toString());
        }
        try {
            comp.frameBlending = (spec.frame_blending === true);
        } catch (eFb) {
            warn("Could not set main comp frame blending: " + eFb.toString());
        }
        try {
            comp.workAreaStart = 0;
            var compDur = Number(comp.duration);
            var waDur = Math.min(duration, compDur);
            if (!(compDur > 0)) {
                waDur = duration;
            } else if (waDur > compDur - 0.0005) {
                waDur = compDur - 0.0005;
            }
            if (waDur < 0.02) {
                waDur = 0.02;
            }
            try {
                comp.workAreaDuration = waDur;
            } catch (eWa1) {
                comp.workAreaDuration = Math.max(0.02, waDur - 1 / fps);
            }
        } catch (eWa) {
            warn("Could not set main comp work area: " + eWa.toString());
        }
        log("Main comp: '" + comp.name + "' " + rootW + "x" + rootH + " @ " + rootFps + "fps, duration " + round3(Number(comp.duration)) + "s");

        // Build the root stack bottom to top so it matches the built dump:
        // audio; intro visual, intro labels, watermark; slots in timeline order
        // (visual, text, FX); outro hero, winner text, Outro FX; fade in; fade out.
        precompCache = {};
        precompStats = { hits: 0, misses: 0 };
        empSplitMaxDur = {};
        empWinMaxDur = {};
        empSplitPrecompSeq = 0;
        empWinPrecompSeq = 0;
        empIntroPrecompSeq = 0;
        footageCache = {};
        autoBrightApplied = 0;
        gradedBccLayers = 0;
        empAddAudioLayer("song audio");
        var introBlocks = (CONFIG.intro && CONFIG.intro.blocks) ? CONFIG.intro.blocks : [];
        var builtIntro = empBuildIntro(introBlocks);
        var builtIntroText = empAddIntroTextAndWatermark();
        var catSlots = empCategorySlots();
        var winSlots = empWinSlots();
        var builtCounts = empBuildSlots(catSlots, winSlots);
        var builtCategories = builtCounts.categories;
        var builtWins = builtCounts.wins;
        var builtOutro = empBuildOutro();
        var builtFades = empBuildFadeLayers();
        var builtTotal = builtIntro + builtCategories + builtWins;
        var builtTextLayers = builtIntroText + builtCategories + builtWins + 1;
        var expectedRootLayers = 1 + builtIntro + builtIntroText + (builtCategories + builtWins) * 3 + builtOutro + builtFades;
        var actualRootLayers = 0;
        try {
            actualRootLayers = Number(rootComp.numLayers);
        } catch (eLayerCount) {
            actualRootLayers = 0;
        }
        if (actualRootLayers !== expectedRootLayers) {
            throw new Error("Root comp has " + actualRootLayers + " layer(s) after the build; expected " + expectedRootLayers +
                " (audio + intro + intro text/watermark + slots x3 + outro x3 + 2 fades; no watermark layer when the watermark text is empty).");
        }
        empVerifyRootStack();
        try {
            var mProp = rootComp.markerProperty;
            if (mProp) {
                var dropMarkerT = secondsFromFrames(CONFIG.timeline.drop_frame);
                var outroMarkerT = secondsFromFrames(CONFIG.timeline.outro_frame);
                mProp.setValueAtTime(dropMarkerT, new MarkerValue("DROP"));
                mProp.setValueAtTime(outroMarkerT, new MarkerValue("OUTRO"));
            }
        } catch (eMarkers) {
            warn("Could not add DROP/OUTRO markers: " + eMarkers.toString());
        }
        log("Auto brightness summary: " + autoBrightApplied + " of " + gradedBccLayers +
            " graded BCC layer(s) adjusted to target luma " + round3(Number((CONFIG.fx || {}).brightness_target)) + ".");
        log("Precomp reuse summary: " + precompStats.misses + " precomp(s) created (" + empIntroPrecompSeq +
            " intro + " + empSplitPrecompSeq + " split + " + empWinPrecompSeq + " win), " + precompStats.hits +
            " cache hit(s) reused, " + builtTotal + " visual layer(s) total.");
        log("Empty build summary: " + builtIntro + " intro block(s) + " + builtIntroText + " intro text layer(s) (watermark " + ((builtIntroText >= 3) ? "included" : "skipped") + ") + " +
            builtCategories + " split slot(s) + " + builtWins + " win slot(s) (" + precompStats.misses + " unique precomp(s), " +
            precompStats.hits + " cache hit(s)) + " + (builtCategories + builtWins) + " slot FX layer(s) + " + builtOutro +
            " outro layer(s) + " + builtFades + " fade layer(s) + 1 audio layer + " + builtTextLayers +
            " text layer(s) total; root stack = " + actualRootLayers + " layers (expected " + expectedRootLayers + ").");
        try {
            app.project.save(outputFile);
            savedOutput = true;
        } catch (eSave) {
            throw new Error("Final save failed: " + eSave.toString());
        }
        log("Warnings: " + warningCount);
        log("[RESULT] OK");
        log("Saved: " + outputFile.fsName);
        log("After Effects stays open with the saved project.");
    }

    // ------------------------------------------------------------------
    // Entry point: suppressed dialogs, clean error capture, always flush log
    // ------------------------------------------------------------------

    try {
        log("build_log.txt initialized.");
        app.beginSuppressDialogs();
        suppressActive = true;
        try {
            app.beginUndoGroup("VS Edit Builder");
        } catch (eUndo) {}
        try {
            runEmpty();
        } finally {
            try {
                app.endUndoGroup();
            } catch (eUndo2) {}
        }
    } catch (err) {
        var msg = err && err.message ? err.message : String(err);
        log("[ERROR] " + msg);
        if (err && err.line) {
            log("[ERROR] Line " + err.line + (err.fileName ? " in " + err.fileName : ""));
        }
        log("[RESULT] FAILED");
        if (savedOutput) {
            log("The empty-project build failed after saving. The incomplete output file may remain at: " + outputFile.fsName);
        } else {
            log("No output file was saved.");
        }
    } finally {
        if (suppressActive) {
            try {
                app.endSuppressDialogs(false);
            } catch (eSup) {}
        }
        flushLog();
    }
})();
'''
