"""Style values for the empty-project build.

Every value in this module comes from the two project dumps collected during
development (the old template dump and the built test-project dump). The old
dump and template files were removed in version 1.18.0; these baked values are
the only source of the build style.

Do not guess values here. If a value is not in a dump, add it to the dump
first or ask the user.

The empty-project build builds the whole edit: grade, split slots, win slots,
intro, outro, all text layers, the watermark, the black fades and the song
audio. Values for stages 5-8 come from the built dump root layers.
"""

from __future__ import annotations

import copy
import os
from typing import Any, Dict, List

from app_paths import RESOURCE_DIR

# Bundled resources folder (source folder or PyInstaller _internal folder).
APP_DIR = RESOURCE_DIR
ASSETS_DIR = os.path.join(RESOURCE_DIR, "assets")
LOOKS_PRESET_REL = "assets/looks1.ffx"
LOOKS_PRESET_PATH = os.path.join(ASSETS_DIR, "looks1.ffx")

# Empty-project build stages, in the required order.
STAGES = [
    "grade",
    "split slot",
    "win slot",
    "intro",
    "outro",
    "text",
    "watermark",
    "global layers",
]
EMPTY_STAGE = "global layers"
EMPTY_STAGE_LABEL = "Stage 8 of 8 - outro, text, watermark and global layers"

# Project settings (dump: bits_per_channel, working_space).
PROJECT = {
    "bits_per_channel": 8,
    "working_space": "None",
}

# Main comp settings (template and built dumps: root comp).
ROOT_COMP = {
    "width": 1440,
    "height": 1920,
    "pixel_aspect": 1,
    "frame_rate": 60,
    "bg_color": [0, 0, 0],
    "motion_blur": False,
    "frame_blending": True,
}

# Text layers in both dumps use one font: Century Gothic Bold.
FONTS = [
    {
        "postscript_name": "CenturyGothic-Bold",
        "family": "Century Gothic",
        "style": "Bold",
    },
]

# Plugins/effects that the empty-project build needs. Match names and display
# names are from the built dump effect stack.
REQUIRED_EFFECTS = [
    {"match_name": "Twixtor 45", "name": "Twixtor Pro", "plugin": "RE:Vision Effects Twixtor Pro"},
    {"match_name": "BCC3Brightness-Contrast", "name": "BCC Brightness-Contrast", "plugin": "Boris FX Continuum BCC"},
    {"match_name": "S_Sharpen", "name": "S_Sharpen", "plugin": "Boris FX Sapphire"},
    {"match_name": "ADBE Unsharp Mask2", "name": "Unsharp Mask", "plugin": "After Effects (built-in)"},
    {"match_name": "S_Glow", "name": "S_Glow", "plugin": "Boris FX Sapphire"},
    {"match_name": "MB LookSuite3", "name": "Looks", "plugin": "Magic Bullet Looks"},
    {"match_name": "ADBE Exposure2", "name": "Exposure", "plugin": "After Effects (built-in)"},
    {"match_name": "S_TextureFlux", "name": "S_TextureFlux", "plugin": "Boris FX Sapphire"},
    {"match_name": "PEDG", "name": "Deep Glow", "plugin": "Plugin Everything Deep Glow"},
    {"match_name": "ADBE Drop Shadow", "name": "Drop Shadow", "plugin": "After Effects (built-in)"},
]

# Color grade, from the optimized stack in the built dump (all 8 graded layers
# have the same values except BCC Brightness, which the builder sets per clip).
# Parameters below cover every value that changes the visible grade. Omitted
# dump entries are non-value UI controls (preset Load/Save, Help, group
# headers), Mocha/PixelChooser and mask/matte controls left at defaults (Mocha
# is unused), GPU/effect-opacity defaults, and Twixtor hidden default controls.
# Looks is applied from assets/looks1.ffx; only its slot and Strength (dump:
# 100) are asserted here. No omitted value was guessed or changed.
# AE refuses to set hidden plugin properties. S_Sharpen-0051 (Sharpen Width)
# is hidden in the plugin mode stored in the dump (the detail-size controls
# are active). applyColorGrade logs and skips it as an expected hidden value;
# any other hidden parameter is skipped with a warning in build_log.txt.
# Effect order, from top to bottom:
#   1 Twixtor Pro (disabled)   2 BCC Brightness-Contrast   3 S_Sharpen
#   4 Unsharp Mask             5 S_Glow                    6 S_Sharpen 3
#   7 Looks
GRADE_EFFECT_ORDER = [
    "Twixtor Pro",
    "BCC Brightness-Contrast",
    "S_Sharpen",
    "Unsharp Mask ",
    "S_Glow",
    "S_Sharpen 3",
    "Looks",
]

# Twixtor Pro (disabled first effect). Key settings from the built dump.
TWIXTOR_PARAMS = [
    ("Twixtor 45-0043", "Display", 1),
    ("Twixtor 45-10001", "Use GPU", 1),
    ("Twixtor 45-0010", "Input: Fields", 1),
    ("Twixtor 45-11031", "In FPS is Out FPS", 0),
    ("Twixtor 45-0009", "Input: Frame Rate", 24),
    ("Twixtor 45-0002", "Motion Vectors", 5),
    ("Twixtor 45-0004", "Time Remap Mode", 1),
    ("Twixtor 45-0005", "Speed %", 50),
    ("Twixtor 45-0001", "Frame Interp", 3),
    ("Twixtor 45-0044", "Warping", 2),
]

# BCC Brightness-Contrast. Brightness is set per clip (auto brightness uses
# target 0.39, or the manual value 0 when auto brightness is off).
BCC_BRIGHTNESS_MATCH = "BCC3Brightness-Contrast-0002"
BCC_PARAMS = [
    ("BCC3Brightness-Contrast-0003", "Contrast", -16),
    ("BCC3Brightness-Contrast-0004", "Channels", 1),
    ("BCC3Brightness-Contrast-0005", "Mix with Original", 0),
]

# Sapphire S_Sharpen, first instance (slot 3).
SHARPEN_1_PARAMS = [
    ("S_Sharpen-0002", "Matte from Layer", 0),
    ("S_Sharpen-0235", "Matte from Path", 0),
    ("S_Sharpen-0001", "Quality", 1),
    ("S_Sharpen-0525", "Resize Rel X", 1),
    ("S_Sharpen-0526", "Resize Rel Y", 1),
    ("S_Sharpen-0530", "Combine Masks", 1),
    ("S_Sharpen-0050", "Sharpen Amp", 1),
    ("S_Sharpen-0105", "Edge Threshold", 0.149994),
    ("S_Sharpen-0106", "Small Detail Size", 2.399994),
    ("S_Sharpen-0107", "Scale Tiny Details", 3),
    ("S_Sharpen-0108", "Scale Small Details", 1.5),
    ("S_Sharpen-0109", "Scale Medium Details", 1),
    ("S_Sharpen-0110", "Scale Large Details", 2),
    ("S_Sharpen-0051", "Sharpen Width", 26.87999),
    ("S_Sharpen-0100", "Sharpen Luma", 0.5),
    ("S_Sharpen-0101", "Sharpen Chroma", 1),
    ("S_Sharpen-0102", "Sharpen Red", 1),
    ("S_Sharpen-0103", "Sharpen Green", 1),
    ("S_Sharpen-0104", "Sharpen Blue", 1),
    ("S_Sharpen-0052", "Opacity", 2),
    ("S_Sharpen-0540", "Mask Use", 1),
    ("S_Sharpen-0541", "Blur Mask", 12),
    ("S_Sharpen-0542", "Invert Mask", 0),
    ("S_Sharpen-0200", "Show Small Detail Size", 1),
]

# After Effects Unsharp Mask.
UNSHARP_PARAMS = [
    ("ADBE Unsharp Mask2-0001", "Amount", 50),
    ("ADBE Unsharp Mask2-0002", "Radius", 0.7),
    ("ADBE Unsharp Mask2-0003", "Threshold", 0),
]

# Sapphire S_Glow.
GLOW_PARAMS = [
    ("S_Glow-0001", "Background", 0),
    ("S_Glow-0051", "Color", [0.35677, 0.382195, 0.435294, 1]),
    ("S_Glow-0002", "Matte from Layer", 0),
    ("S_Glow-0235", "Matte from Path", 0),
    ("S_Glow-0525", "Resize Rel X", 1),
    ("S_Glow-0526", "Resize Rel Y", 1),
    ("S_Glow-0530", "Combine Masks", 1),
    ("S_Glow-0050", "Brightness", 1),
    ("S_Glow-0052", "Threshold", 0.5),
    ("S_Glow-0053", "Threshold Add Color", [0, 0, 0, 1]),
    ("S_Glow-0054", "Glow Width", 96),
    ("S_Glow-0055", "Width X", 1.15),
    ("S_Glow-0056", "Width Y", 1.15),
    ("S_Glow-0057", "Width Red", 1),
    ("S_Glow-0058", "Width Green", 1.199997),
    ("S_Glow-0059", "Width Blue", 1.399994),
    ("S_Glow-0060", "Subpixel", 1),
    ("S_Glow-0100", "Show", 1),
    ("S_Glow-0101", "Combine", 3),
    ("S_Glow-0102", "Edge Mode", 2),
    ("S_Glow-0061", "Affect Alpha", 1),
    ("S_Glow-0062", "Glow From Alpha", 0),
    ("S_Glow-0063", "Glow Under Source", 0),
    ("S_Glow-0064", "Light Background", 0),
    ("S_Glow-0065", "Source Opacity", 1),
    ("S_Glow-0066", "Bg Brightness", 1),
    ("S_Glow-0067", "Invert Matte", 0),
    ("S_Glow-0068", "Expand Borders", 0),
    ("S_Glow-0103", "Atmosphere Amp", 0),
    ("S_Glow-0104", "Atmosphere Freq", 1),
    ("S_Glow-0105", "Atmosphere Detail", 0.599991),
    ("S_Glow-0106", "Atmosphere Seed", 0.122986),
    ("S_Glow-0107", "Atmosphere Speed", 1),
    ("S_Glow-0069", "Opacity", 2),
    ("S_Glow-0200", "Show Glow Width", 1),
]

# Sapphire S_Sharpen, second instance (slot 6).
SHARPEN_2_PARAMS = [
    ("S_Sharpen-0002", "Matte from Layer", 0),
    ("S_Sharpen-0235", "Matte from Path", 0),
    ("S_Sharpen-0001", "Quality", 1),
    ("S_Sharpen-0525", "Resize Rel X", 1),
    ("S_Sharpen-0526", "Resize Rel Y", 1),
    ("S_Sharpen-0530", "Combine Masks", 1),
    ("S_Sharpen-0050", "Sharpen Amp", 0.7),
    ("S_Sharpen-0105", "Edge Threshold", 0.1),
    ("S_Sharpen-0106", "Small Detail Size", 5.2),
    ("S_Sharpen-0107", "Scale Tiny Details", 2.18),
    ("S_Sharpen-0108", "Scale Small Details", 2.06),
    ("S_Sharpen-0109", "Scale Medium Details", 1.63),
    ("S_Sharpen-0110", "Scale Large Details", 1.67),
    ("S_Sharpen-0051", "Sharpen Width", 26.87999),
    ("S_Sharpen-0100", "Sharpen Luma", 1.19),
    ("S_Sharpen-0101", "Sharpen Chroma", 1.24),
    ("S_Sharpen-0102", "Sharpen Red", 1.18),
    ("S_Sharpen-0103", "Sharpen Green", 1.15),
    ("S_Sharpen-0104", "Sharpen Blue", 1.21),
    ("S_Sharpen-0052", "Opacity", 2),
    ("S_Sharpen-0540", "Mask Use", 1),
    ("S_Sharpen-0541", "Blur Mask", 12),
    ("S_Sharpen-0542", "Invert Mask", 0),
    ("S_Sharpen-0200", "Show Small Detail Size", 1),
]

# Parameters known to be hidden in the plugin mode stored in the dump.
EXPECTED_HIDDEN_PARAMS = ["S_Sharpen-0051"]

# Looks is applied from assets/looks1.ffx. These fields check that it lands in
# slot 7 and keeps the dump's Strength value.
LOOKS = {
    "name": "Looks",
    "match_name": "MB LookSuite3",
    "slot": 7,
    "enabled": True,
    "strength_match_name": "MB LookSuite3-0013",
    "strength": 100,
    "preset_rel": LOOKS_PRESET_REL,
}

# Split slot visuals. Values come from the built dump: the root category AV
# layers (`Category | NAME`) and the shared split precomps (Pre-comp 8/9).
# Root AV layer: 1440x1920, full-frame transform, label 15, Best quality,
# no layer frame blending. It plays the cached split precomp trimmed to the
# category slot.
# Split precomp: 1440x1920, 60 fps, black, motion blur off, frame blending on,
# one adjustment layer `Color Grading + Twixtor` (label 5) over two clips
# (label 3): Character A at the top half, Character B at the bottom half,
# both at 0.5x speed (stretch 200), Best quality, Pixel Motion.
SPLIT_SLOT = {
    "root_layer_label": 15,
    "root_layer_quality": 4614,              # dump: BEST
    "root_layer_frame_blending_type": 4012,  # dump: NO_FRAME_BLEND
    "root_transform": {
        "anchor_point": [720, 960, 0],
        "position": [720, 960, 0],
        "scale": [100, 100, 100],
        "rotation": 0,
        "opacity": 100,
    },
    "precomp": {
        "width": 1440,
        "height": 1920,
        "pixel_aspect": 1,
        "frame_rate": 60,
        "bg_color": [0, 0, 0],
        "motion_blur": False,
        "frame_blending": True,
        "target_width": 1440,
        "target_height": 960,
        "top_center": [720, 480, 0],
        "bottom_center": [720, 1440, 0],
        "grade_layer_name": "Color Grading + Twixtor",
        "grade_layer_label": 5,
        "clip_layer_label": 3,
        "clip_quality": 4614,              # dump: BEST
        "clip_frame_blending_type": 4014,  # dump: PIXEL_MOTION
        "clip_speed_stretch": 200,
    },
}

# Win slot visuals. Values come from the built dump: the root `Win | N` AV
# layers and the four winclip precomps (`... Comp 4/5`).
# Root `Win | N` AV layer: 1440x1920 full-frame transform, label 15, Best
# quality, no layer frame blending; trimmed to the win slot.
# Win precomp: 1440x1920, 24 fps, 0.75 s in the dump (extended only when a win
# slot needs more), black, motion blur off, frame blending on. It holds ONE
# clip layer (no adjustment layer): label 3, Best quality, Pixel Motion,
# stretch 200 (0.5x), full-frame cover framing, with the complete color grade
# applied directly to the clip layer by applyColorGrade.
WIN_SLOT = {
    "root_layer_label": 15,
    "root_layer_quality": 4614,              # dump: BEST
    "root_layer_frame_blending_type": 4012,  # dump: NO_FRAME_BLEND
    "root_transform": {
        "anchor_point": [720, 960, 0],
        "position": [720, 960, 0],
        "scale": [100, 100, 100],
        "rotation": 0,
        "opacity": 100,
    },
    "precomp": {
        "width": 1440,
        "height": 1920,
        "pixel_aspect": 1,
        "frame_rate": 24,
        "duration": 0.75,
        "bg_color": [0, 0, 0],
        "motion_blur": False,
        "frame_blending": True,
        "clip_layer_label": 3,
        "clip_quality": 4614,              # dump: BEST
        "clip_frame_blending_type": 4014,  # dump: PIXEL_MOTION
        "clip_speed_stretch": 200,
    },
}

# Intro visual. Values come from the built dump: root layer `Intro 1` and its
# intro precomp (`Pre-comp 7`).
# Root `Intro 1` AV layer: full-frame transform, label 15, Best quality, no
# layer frame blending, trimmed to the intro window.
# Intro precomp: 1440x1920, 60 fps, black, motion blur off, frame blending on,
# duration = intro window + 1 frame (dump: 3.366667 s for the 3.35 s window).
# Layers: top `Color Grading + Twixtor` adjustment layer (label 5, Best
# quality, full 7-effect grade stack via applyColorGrade), Character A intro
# clip on top (label 3, Best quality, Pixel Motion, stretch 200, cover framing,
# position [720,480,0]) and Character B intro clip on the bottom (same, position
# [720,1440,0]).
INTRO_SLOT = {
    "root_layer_name": "Intro 1",
    "root_layer_label": 15,
    "root_layer_quality": 4614,              # dump: BEST
    "root_layer_frame_blending_type": 4012,  # dump: NO_FRAME_BLEND
    "root_transform": {
        "anchor_point": [720, 960, 0],
        "position": [720, 960, 0],
        "scale": [100, 100, 100],
        "rotation": 0,
        "opacity": 100,
    },
    "precomp": {
        "width": 1440,
        "height": 1920,
        "pixel_aspect": 1,
        "frame_rate": 60,
        "duration_extra_frames": 1,
        "bg_color": [0, 0, 0],
        "motion_blur": False,
        "frame_blending": True,
        "grade_layer_name": "Color Grading + Twixtor",
        "grade_layer_label": 5,
        "clip_layer_label": 3,
        "clip_quality": 4614,              # dump: BEST
        "clip_frame_blending_type": 4014,  # dump: PIXEL_MOTION
        "clip_speed_stretch": 200,
        "target_width": 1440,
        "target_height": 960,
        "top_center": [720, 480, 0],
        "bottom_center": [720, 1440, 0],
    },
}

# Slot flash (category and win slots). Values come from the built dump: all
# 16 `Category | NAME FX` and all 16 `Win | N FX` root layers are adjustment
# layers (label 5) with one Exposure effect (ADBE Exposure2, enabled). Both
# sets have identical parameters, key values and key easing in the dump.
# Master Exposure (ADBE Exposure2-0003) has three keyframes: -6 stops at the
# slot start, 0.5 stops 20 frames later, and -6 stops at the slot end.
CATEGORY_FX_PARAMS = [
    ("ADBE Exposure2-0001", "Channels:", 1),
    ("ADBE Exposure2-0004", "Offset", 0),
    ("ADBE Exposure2-0005", "Gamma Correction", 1),
    ("ADBE Exposure2-0008", "Red Exposure", 0),
    ("ADBE Exposure2-0009", "Red Offset", 0),
    ("ADBE Exposure2-0010", "Red Gamma Correction", 1),
    ("ADBE Exposure2-0013", "Green Exposure", 0),
    ("ADBE Exposure2-0014", "Green Offset", 0),
    ("ADBE Exposure2-0015", "Green Gamma Correction", 1),
    ("ADBE Exposure2-0018", "Blue Exposure", 0),
    ("ADBE Exposure2-0019", "Blue Offset", 0),
    ("ADBE Exposure2-0020", "Blue Gamma Correction", 1),
    ("ADBE Exposure2-0022", "Bypass Linear Light Conversion", 0),
]
CATEGORY_FX = {
    "layer_name_suffix": " FX",
    "layer_label": 5,
    "effect_name": "Exposure",
    "effect_match_name": "ADBE Exposure2",
    "effect_enabled": True,
    "exposure_match_name": "ADBE Exposure2-0003",
    "exposure_name": "Exposure",
    "peak_offset_frames": 20,
    "keys": [
        {
            "at": "start",
            "value": -6,
            "in_interpolation": "BEZIER",
            "out_interpolation": "BEZIER",
            "in_ease": [{"speed": 0, "influence": 33.333333}],
            "out_ease": [{"speed": 45.723861, "influence": 14.963389}],
            "temporal_continuous": False,
            "temporal_auto_bezier": False,
        },
        {
            "at": "start_plus_frames",
            "value": 0.5,
            "in_interpolation": "BEZIER",
            "out_interpolation": "BEZIER",
            "in_ease": [{"speed": 0, "influence": 33.333333}],
            "out_ease": [{"speed": 0, "influence": 33.333333}],
            "temporal_continuous": False,
            "temporal_auto_bezier": False,
        },
        {
            "at": "end",
            "value": -6,
            "in_interpolation": "BEZIER",
            "out_interpolation": "BEZIER",
            "in_ease": [{"speed": -226.473808, "influence": 2.608696}],
            "out_ease": [{"speed": 0, "influence": 16.666667}],
            "temporal_continuous": False,
            "temporal_auto_bezier": False,
        },
    ],
}


def looks_preset_path() -> str:
    """Absolute path of the Looks preset, relative to the program folder."""
    return os.path.normpath(LOOKS_PRESET_PATH)


def validate_assets() -> List[str]:
    """Check assets required by the empty-project build.

    Raises RuntimeError with a clear message when an asset is missing.
    """
    checks = [
        (looks_preset_path(), "Looks preset (assets/looks1.ffx)"),
    ]
    paths = []
    for path, label in checks:
        if not os.path.isfile(path):
            raise RuntimeError(
                "Missing required asset: %s. Expected file: %s" % (label, path)
            )
        try:
            if os.path.getsize(path) <= 0:
                raise RuntimeError(
                    "Required asset is empty: %s. Expected file: %s" % (label, path)
                )
        except OSError as exc:
            raise RuntimeError("Cannot read required asset %s: %s" % (path, exc))
        paths.append(path)
    return paths


# ---------------------------------------------------------------------------
# Stage 5-8 values, read from the built dump (root layers 1-5, 102-106).
# ---------------------------------------------------------------------------

TEXT_EFFECT_ORDER = ['S_TextureFlux', 'Drop Shadow 2', 'Deep Glow', 'Drop Shadow', 'Drop Shadow 3']

TEXT_EFFECTS = [{'name': 'S_TextureFlux',
  'match_name': 'S_TextureFlux',
  'enabled': True,
  'params': [{'name': 'Blur Mocha', 'match_name': 'S_TextureFlux-0521', 'value': 0, 'strict': True},
             {'name': 'Mocha Opacity', 'match_name': 'S_TextureFlux-0522', 'value': 1, 'strict': True},
             {'name': 'Invert Mocha', 'match_name': 'S_TextureFlux-0523', 'value': 0, 'strict': True},
             {'name': 'Resize Mocha', 'match_name': 'S_TextureFlux-0524', 'value': 1, 'strict': True},
             {'name': 'Resize Rel X', 'match_name': 'S_TextureFlux-0525', 'value': 1, 'strict': True},
             {'name': 'Resize Rel Y', 'match_name': 'S_TextureFlux-0526', 'value': 1, 'strict': True},
             {'name': 'Shift Mocha X', 'match_name': 'S_TextureFlux-0527', 'value': 0, 'strict': True},
             {'name': 'Shift Mocha Y', 'match_name': 'S_TextureFlux-0528', 'value': 0, 'strict': True},
             {'name': 'Mask from Layer', 'match_name': 'S_TextureFlux-0001', 'value': 0, 'strict': False},
             {'name': 'Mask from Path', 'match_name': 'S_TextureFlux-0235', 'value': 0, 'strict': False},
             {'name': 'Dilate Mocha', 'match_name': 'S_TextureFlux-0543', 'value': 0, 'strict': True},
             {'name': 'Dilation Quality', 'match_name': 'S_TextureFlux-0544', 'value': 1, 'strict': True},
             {'name': 'Bypass Mocha', 'match_name': 'S_TextureFlux-0531', 'value': 0, 'strict': True},
             {'name': 'Show Mocha Only', 'match_name': 'S_TextureFlux-0529', 'value': 0, 'strict': True},
             {'name': 'Combine Masks', 'match_name': 'S_TextureFlux-0530', 'value': 1, 'strict': True},
             {'name': 'Frequency', 'match_name': 'S_TextureFlux-0050', 'value': 4, 'strict': True},
             {'name': 'Frequency Rel X', 'match_name': 'S_TextureFlux-0051', 'value': 1, 'strict': True},
             {'name': 'Octaves', 'match_name': 'S_TextureFlux-0052', 'value': 2, 'strict': True},
             {'name': 'Seed', 'match_name': 'S_TextureFlux-0053', 'value': 0.233994, 'strict': True},
             {'name': 'Shift XY', 'match_name': 'S_TextureFlux-0054', 'value': [720, 960], 'strict': True},
             {'name': 'Bubble Amount', 'match_name': 'S_TextureFlux-0055', 'value': 1, 'strict': True},
             {'name': 'Bubble Smooth', 'match_name': 'S_TextureFlux-0056', 'value': 200, 'strict': True},
             {'name': 'Rotate Warp Dir', 'match_name': 'S_TextureFlux-0057', 'value': 0, 'strict': True},
             {'name': 'Morph Speed', 'match_name': 'S_TextureFlux-0058', 'value': 0.5, 'strict': True},
             {'name': 'Morph X', 'match_name': 'S_TextureFlux-0059', 'value': 0, 'strict': True},
             {'name': 'Morph Y', 'match_name': 'S_TextureFlux-0060', 'value': 1, 'strict': True},
             {'name': 'Brightness1', 'match_name': 'S_TextureFlux-0061', 'value': 1, 'strict': True},
             {'name': 'Color1', 'match_name': 'S_TextureFlux-0062', 'value': [0, 0, 0, 1], 'strict': True},
             {'name': 'Color0',
              'match_name': 'S_TextureFlux-0063',
              'value': [0.698039, 0.698039, 0.698039, 1],
              'strict': True},
             {'name': 'Offset0', 'match_name': 'S_TextureFlux-0064', 'value': 0, 'strict': True},
             {'name': 'Filter', 'match_name': 'S_TextureFlux-0065', 'value': 0, 'strict': True},
             {'name': 'Bg Brightness', 'match_name': 'S_TextureFlux-0066', 'value': 1, 'strict': True},
             {'name': 'Combine', 'match_name': 'S_TextureFlux-0067', 'value': 1, 'strict': True},
             {'name': 'Input Opacity', 'match_name': 'S_TextureFlux-0068', 'value': 2, 'strict': True},
             {'name': 'Output Opacity', 'match_name': 'S_TextureFlux-0069', 'value': 2, 'strict': True},
             {'name': 'Mask Use', 'match_name': 'S_TextureFlux-0540', 'value': 1, 'strict': True},
             {'name': 'Blur Mask', 'match_name': 'S_TextureFlux-0541', 'value': 12, 'strict': True},
             {'name': 'Invert Mask', 'match_name': 'S_TextureFlux-0542', 'value': 0, 'strict': True}]},
 {'name': 'Drop Shadow 2',
  'match_name': 'ADBE Drop Shadow',
  'enabled': True,
  'params': [{'name': 'Shadow Color', 'match_name': 'ADBE Drop Shadow-0001', 'value': [0, 0, 0, 1], 'strict': True},
             {'name': 'Opacity', 'match_name': 'ADBE Drop Shadow-0002', 'value': 127.5, 'strict': True},
             {'name': 'Direction', 'match_name': 'ADBE Drop Shadow-0003', 'value': 135, 'strict': True},
             {'name': 'Distance', 'match_name': 'ADBE Drop Shadow-0004', 'value': 5, 'strict': True},
             {'name': 'Softness', 'match_name': 'ADBE Drop Shadow-0005', 'value': 300, 'strict': True},
             {'name': 'Shadow Only', 'match_name': 'ADBE Drop Shadow-0006', 'value': 0, 'strict': True}]},
 {'name': 'Deep Glow',
  'match_name': 'PEDG',
  'enabled': True,
  'params': [{'name': 'Radius', 'match_name': 'PEDG-0001', 'value': 200, 'strict': True},
             {'name': 'Exposure', 'match_name': 'PEDG-0002', 'value': 0.6, 'strict': True},
             {'name': 'Threshold', 'match_name': 'PEDG-0004', 'value': 45, 'strict': True},
             {'name': 'Threshold Smooth', 'match_name': 'PEDG-0005', 'value': 50, 'strict': True},
             {'name': 'Mode', 'match_name': 'PEDG-0057', 'value': 1, 'strict': True},
             {'name': 'Invert', 'match_name': 'PEDG-0059', 'value': 0, 'strict': True},
             {'name': 'Blend Mode', 'match_name': 'PEDG-0008', 'value': 1, 'strict': True},
             {'name': 'Smooth Blending', 'match_name': 'PEDG-0035', 'value': 0, 'strict': False},
             {'name': 'Spread', 'match_name': 'PEDG-0011', 'value': 33, 'strict': False},
             {'name': 'Auto Detect Gamma', 'match_name': 'PEDG-0043', 'value': 1, 'strict': False},
             {'name': 'Gamma Correction', 'match_name': 'PEDG-0009', 'value': 0, 'strict': True},
             {'name': 'Aspect Ratio', 'match_name': 'PEDG-0010', 'value': 1, 'strict': True},
             {'name': 'Enable Angle', 'match_name': 'PEDG-0052', 'value': 0, 'strict': False},
             {'name': 'Aspect Angle', 'match_name': 'PEDG-0053', 'value': 0, 'strict': True},
             {'name': 'Enable', 'match_name': 'PEDG-0013', 'value': 0, 'strict': True},
             {'name': 'Channels', 'match_name': 'PEDG-0014', 'value': 2, 'strict': True},
             {'name': 'Amount', 'match_name': 'PEDG-0015', 'value': 0.25, 'strict': True},
             {'name': 'Enable', 'match_name': 'PEDG-0037', 'value': 0, 'strict': True},
             {'name': 'Color', 'match_name': 'PEDG-0038', 'value': [1, 0, 0, 1], 'strict': True},
             {'name': 'Mode', 'match_name': 'PEDG-0039', 'value': 1, 'strict': True},
             {'name': 'Mix', 'match_name': 'PEDG-0041', 'value': 100, 'strict': True},
             {'name': 'Fixed Steps', 'match_name': 'PEDG-0047', 'value': 0, 'strict': True},
             {'name': 'Number of Steps', 'match_name': 'PEDG-0048', 'value': 1, 'strict': True},
             {'name': 'Downsample', 'match_name': 'PEDG-0019', 'value': 75, 'strict': True},
             {'name': 'Steps Multiplier', 'match_name': 'PEDG-0020', 'value': 1, 'strict': True},
             {'name': 'Auto Iterations', 'match_name': 'PEDG-0050', 'value': 1, 'strict': True},
             {'name': 'Glow Iterations', 'match_name': 'PEDG-0021', 'value': 6, 'strict': False},
             {'name': 'Buffer Expansion', 'match_name': 'PEDG-0084', 'value': 2, 'strict': True},
             {'name': 'Aux Expansion', 'match_name': 'PEDG-0085', 'value': 0, 'strict': True},
             {'name': 'Enable Dither', 'match_name': 'PEDG-0031', 'value': 1, 'strict': True},
             {'name': 'Monochromatic', 'match_name': 'PEDG-0032', 'value': 0, 'strict': True},
             {'name': 'Amount', 'match_name': 'PEDG-0033', 'value': 50, 'strict': True},
             {'name': 'View', 'match_name': 'PEDG-0023', 'value': 2, 'strict': True},
             {'name': 'Source Opacity', 'match_name': 'PEDG-0024', 'value': 100, 'strict': True},
             {'name': 'Unmult', 'match_name': 'PEDG-0025', 'value': 1, 'strict': True},
             {'name': 'Edge Behaviour', 'match_name': 'PEDG-0055', 'value': 2, 'strict': False}]},
 {'name': 'Drop Shadow',
  'match_name': 'ADBE Drop Shadow',
  'enabled': True,
  'params': [{'name': 'Shadow Color', 'match_name': 'ADBE Drop Shadow-0001', 'value': [0, 0, 0, 1], 'strict': True},
             {'name': 'Opacity', 'match_name': 'ADBE Drop Shadow-0002', 'value': 255, 'strict': True},
             {'name': 'Direction', 'match_name': 'ADBE Drop Shadow-0003', 'value': 135, 'strict': True},
             {'name': 'Distance', 'match_name': 'ADBE Drop Shadow-0004', 'value': 10, 'strict': True},
             {'name': 'Softness', 'match_name': 'ADBE Drop Shadow-0005', 'value': 40, 'strict': True},
             {'name': 'Shadow Only', 'match_name': 'ADBE Drop Shadow-0006', 'value': 0, 'strict': True}]},
 {'name': 'Drop Shadow 3',
  'match_name': 'ADBE Drop Shadow',
  'enabled': True,
  'params': [{'name': 'Shadow Color', 'match_name': 'ADBE Drop Shadow-0001', 'value': [0, 0, 0, 1], 'strict': True},
             {'name': 'Opacity', 'match_name': 'ADBE Drop Shadow-0002', 'value': 127.5, 'strict': True},
             {'name': 'Direction', 'match_name': 'ADBE Drop Shadow-0003', 'value': 135, 'strict': True},
             {'name': 'Distance', 'match_name': 'ADBE Drop Shadow-0004', 'value': 0, 'strict': True},
             {'name': 'Softness', 'match_name': 'ADBE Drop Shadow-0005', 'value': 40, 'strict': True},
             {'name': 'Shadow Only', 'match_name': 'ADBE Drop Shadow-0006', 'value': 0, 'strict': True}]}]

TEXT_EFFECT_VARIANTS = {'watermark': {'S_TextureFlux': {'S_TextureFlux-0062': [0.337255, 0.337255, 0.337255, 1],
                                 'S_TextureFlux-0063': [0.560784, 0.549789, 0.549789, 1]}}}

TEXT_STYLE = {'font': {'postscript_name': 'CenturyGothic-Bold', 'family': 'Century Gothic', 'style': 'Bold'},
 'primary_size': 60,
 'watermark_size': 36,
 'tracking': 228,
 'leading': 48,
 'fill_color': [1, 1, 1],
 'apply_fill': True,
 'stroke_color': [1, 1, 1],
 'apply_stroke': True,
 'stroke_over_fill': True,
 'stroke_width': 0.01,
 'faux_bold': True,
 'faux_italic': False,
 'all_caps': False,
 'small_caps': False,
 'baseline_shift': 0,
 'horizontal_scale': 1,
 'vertical_scale': 1,
 'tsume': 0,
 'box_text': False,
 'layer_label': 1,
 'layer_quality': 4614,
 'layer_frame_blending_type': 4012,
 'layer_audio_enabled': True,
 'fit_width_ratio': 0.9,
 'role_configs': {'intro_a': {'justification': 7413,
                              'position': [44, 866, 0],
                              'anchor_point': [0, 0, 0],
                              'scale': [100, 100, 100],
                              'rotation': 0,
                              'opacity': 100,
                              'layer_name_prefix': 'Intro label A | ',
                              'text_source': 'intro_label'},
                  'intro_b': {'justification': 7414,
                              'position': [1401.25, 1048.5, 0],
                              'anchor_point': [0, 0, 0],
                              'scale': [100, 100, 100],
                              'rotation': 0,
                              'opacity': 100,
                              'layer_name_prefix': 'Intro label B | ',
                              'text_source': 'intro_label'},
                  'category': {'justification': 7415,
                               'position': [722.670013, 981.547852, 0],
                               'anchor_point': [0, 0, 0],
                               'scale': [100, 100, 100],
                               'rotation': 0,
                               'opacity': 100,
                               'layer_name_prefix': 'Category | '},
                  'win': {'justification': 7415,
                          'position': [720.525478, 952.659609, 0],
                          'anchor_point': [0, 0, 0],
                          'scale': [100, 100, 100],
                          'rotation': 0,
                          'opacity': 100,
                          'layer_name_prefix': 'Win | '},
                  'outro': {'justification': 7415,
                            'position': [720.525478, 952.659609, 0],
                            'anchor_point': [0, 0, 0],
                            'scale': [100, 100, 100],
                            'rotation': 0,
                            'opacity': 100,
                            'layer_name_prefix': 'Outro Winner | '},
                  'watermark': {'justification': 7415,
                                'position': [720, 1856.927979, 0],
                                'anchor_point': [0, 0, 0],
                                'scale': [100, 100, 100],
                                'rotation': 0,
                                'opacity': 100,
                                'layer_name_prefix': 'Watermark | ',
                                'blend_mode': 'COLOR_DODGE',
                                'fontSize': 36}},
 'tracking_animator': {'name': 'Animator 1',
                       'selector': {'units': 1, 'based_on': 1, 'mode': 1},
                       'params': {'scale': [100, 100, 100], 'tracking_type': 1},
                       'keys': [{'at': 'start',
                                 'value': -8,
                                 'in_interpolation': 'BEZIER',
                                 'out_interpolation': 'BEZIER',
                                 'in_ease': [{'speed': 0, 'influence': 33.333333}],
                                 'out_ease': [{'speed': 62.343061, 'influence': 23.055979}],
                                 'temporal_continuous': False,
                                 'temporal_auto_bezier': False},
                                {'at': 'end',
                                 'value': 8,
                                 'in_interpolation': 'BEZIER',
                                 'out_interpolation': 'BEZIER',
                                 'in_ease': [{'speed': 60.326991, 'influence': 23.339438}],
                                 'out_ease': [{'speed': 0, 'influence': 16.666667}],
                                 'temporal_continuous': False,
                                 'temporal_auto_bezier': False}]},
 'subline_animators': [{'name': 'Subline size',
                        'selector': {'units': 2, 'based_on': 4, 'mode': 1},
                        'index_start': 1,
                        'index_end': 2,
                        'scale': [60, 60, 100],
                        'tracking_type': 1,
                        'tracking_amount': 0},
                       {'name': 'Subline size',
                        'selector': {'units': 2, 'based_on': 4, 'mode': 1},
                        'index_start': 2,
                        'index_end': 2,
                        'scale': [60, 60, 100],
                        'tracking_type': 1,
                        'tracking_amount': 'computed'}]}

OUTRO_SLOT = {'root_layer_name': 'Outro hero',
 'root_layer_label': 3,
 'root_layer_quality': 4614,
 'root_layer_frame_blending_type': 4014,
 'clip_speed_stretch': 200,
 'clip_layer_label': 3,
 'clip_quality': 4614,
 'clip_frame_blending_type': 4014,
 'audio_enabled': False,
 'text_name_prefix': 'Outro Winner | '}

OUTRO_FX = {'layer_name': 'Outro FX',
 'layer_label': 5,
 'effect_name': 'Exposure',
 'effect_match_name': 'ADBE Exposure2',
 'effect_enabled': True,
 'exposure_match_name': 'ADBE Exposure2-0003',
 'exposure_name': 'Exposure',
 'peak_offset_frames': 20,
 'keys': [{'at': 'start',
           'value': -6,
           'in_interpolation': 'BEZIER',
           'out_interpolation': 'BEZIER',
           'in_ease': [{'speed': 0, 'influence': 33.333333}],
           'out_ease': [{'speed': 45.723861, 'influence': 14.963389}],
           'temporal_continuous': False,
           'temporal_auto_bezier': False},
          {'at': 'start_plus_frames',
           'value': 0,
           'in_interpolation': 'BEZIER',
           'out_interpolation': 'BEZIER',
           'in_ease': [{'speed': 0, 'influence': 33.333333}],
           'out_ease': [{'speed': 0, 'influence': 33.333333}],
           'temporal_continuous': False,
           'temporal_auto_bezier': False}]}

FADE_LAYERS = {'fade_in': {'name': 'Black Fade In',
             'label': 8,
             'quality': 4614,
             'frame_blending_type': 4012,
             'audio_enabled': True,
             'blend_mode': 'NORMAL',
             'anchor_point': [0, 0, 0],
             'position': [720, 960, 0],
             'scale': [100, 100, 100],
             'rotation': 0,
             'start_frame': 0,
             'end_frame': 60,
             'rect_group_name': 'Rectangle 1',
             'rect_size': [1680, 2040],
             'rect_position': [0, 0],
             'rect_roundness': 0,
             'group_position': [8, -12],
             'group_anchor': [0, 0],
             'fill_color': [0, 0, 0, 1],
             'fill_opacity': 100,
             'stroke_width': 0,
             'stroke_color': [1, 1, 1, 1],
             'stroke_opacity': 100,
             'group_scale': [100, 100],
             'group_opacity': 100,
             'opacity_keys': [{'at': 'start',
                               'value': 100,
                               'in_interpolation': 'BEZIER',
                               'out_interpolation': 'BEZIER',
                               'in_ease': [{'speed': 0, 'influence': 16.666667}],
                               'out_ease': [{'speed': 0, 'influence': 33.333333}],
                               'temporal_continuous': False,
                               'temporal_auto_bezier': False},
                              {'at': 'end_minus_one_frame',
                               'value': 0,
                               'in_interpolation': 'BEZIER',
                               'out_interpolation': 'BEZIER',
                               'in_ease': [{'speed': -101.694915, 'influence': 16.666667}],
                               'out_ease': [{'speed': 0, 'influence': 16.666667}],
                               'temporal_continuous': False,
                               'temporal_auto_bezier': False}]},
 'fade_out': {'name': 'Black Fade Out',
              'label': 8,
              'quality': 4614,
              'frame_blending_type': 4012,
              'audio_enabled': True,
              'blend_mode': 'NORMAL',
              'anchor_point': [0, 0, 0],
              'position': [720, 960, 0],
              'scale': [100, 100, 100],
              'rotation': 0,
              'frames_before_end': 60,
              'rect_group_name': 'Rectangle 1',
              'rect_size': [1680, 2040],
              'rect_position': [0, 0],
              'rect_roundness': 0,
              'group_position': [8, -12],
              'group_anchor': [0, 0],
              'fill_color': [0, 0, 0, 1],
              'fill_opacity': 100,
              'stroke_width': 0,
              'stroke_color': [1, 1, 1, 1],
              'stroke_opacity': 100,
              'group_scale': [100, 100],
              'group_opacity': 100,
              'opacity_keys': [{'at': 'start',
                                'value': 0,
                                'in_interpolation': 'BEZIER',
                                'out_interpolation': 'BEZIER',
                                'in_ease': [{'speed': 0, 'influence': 33.333333}],
                                'out_ease': [{'speed': 101.694915, 'influence': 16.666667}],
                                'temporal_continuous': False,
                                'temporal_auto_bezier': False},
                               {'at': 'end_minus_one_frame',
                                'value': 100,
                                'in_interpolation': 'BEZIER',
                                'out_interpolation': 'BEZIER',
                                'in_ease': [{'speed': 0, 'influence': 33.333333}],
                                'out_ease': [{'speed': 0, 'influence': 16.666667}],
                                'temporal_continuous': False,
                                'temporal_auto_bezier': False}]}}

AUDIO_LAYER = {'name': 'EDIT | Song audio',
 'label': 7,
 'quality': 4614,
 'frame_blending_type': 4012,
 'audio_enabled': True,
 'blend_mode': 'NORMAL',
 'anchor_point': [0.5, 0.5, 0],
 'position': [720, 960, 0],
 'scale': [100, 100, 100],
 'rotation': 0,
 'opacity': 100,
 'stretch': 100}


def _param_list(items: List[tuple]) -> List[Dict[str, Any]]:
    return [
        {"match_name": str(match), "name": str(name), "value": copy.deepcopy(value)}
        for match, name, value in items
    ]


def empty_style() -> Dict[str, Any]:
    """Return the style data embedded into the empty-project job config."""
    effects = [
        {
            "name": "Twixtor Pro",
            "match_name": "Twixtor 45",
            "enabled": False,
            "params": _param_list(TWIXTOR_PARAMS),
        },
        {
            "name": "BCC Brightness-Contrast",
            "match_name": "BCC3Brightness-Contrast",
            "enabled": True,
            "bcc_brightness": True,
            "params": _param_list(BCC_PARAMS),
        },
        {
            "name": "S_Sharpen",
            "match_name": "S_Sharpen",
            "enabled": True,
            "params": _param_list(SHARPEN_1_PARAMS),
        },
        {
            "name": "Unsharp Mask ",
            "match_name": "ADBE Unsharp Mask2",
            "enabled": True,
            "params": _param_list(UNSHARP_PARAMS),
        },
        {
            "name": "S_Glow",
            "match_name": "S_Glow",
            "enabled": True,
            "params": _param_list(GLOW_PARAMS),
        },
        {
            "name": "S_Sharpen 3",
            "match_name": "S_Sharpen",
            "enabled": True,
            "params": _param_list(SHARPEN_2_PARAMS),
        },
    ]
    category_fx = copy.deepcopy(CATEGORY_FX)
    category_fx["params"] = _param_list(CATEGORY_FX_PARAMS)
    outro_fx = copy.deepcopy(OUTRO_FX)
    outro_fx["params"] = _param_list(CATEGORY_FX_PARAMS)
    return {
        "stage": EMPTY_STAGE,
        "stage_label": EMPTY_STAGE_LABEL,
        "project": copy.deepcopy(PROJECT),
        "root_comp": copy.deepcopy(ROOT_COMP),
        "fonts": copy.deepcopy(FONTS),
        "required_effects": copy.deepcopy(REQUIRED_EFFECTS),
        "expected_hidden_params": list(EXPECTED_HIDDEN_PARAMS),
        "grade": {
            "effect_order": list(GRADE_EFFECT_ORDER),
            "effects": effects,
            "bcc_brightness_match_name": BCC_BRIGHTNESS_MATCH,
            "looks": copy.deepcopy(LOOKS),
        },
        "split_slot": copy.deepcopy(SPLIT_SLOT),
        "win_slot": copy.deepcopy(WIN_SLOT),
        "intro_slot": copy.deepcopy(INTRO_SLOT),
        "category_fx": category_fx,
        "outro_slot": copy.deepcopy(OUTRO_SLOT),
        "outro_fx": outro_fx,
        "text_style": copy.deepcopy(TEXT_STYLE),
        "text_effect_order": list(TEXT_EFFECT_ORDER),
        "text_effects": copy.deepcopy(TEXT_EFFECTS),
        "text_effect_variants": copy.deepcopy(TEXT_EFFECT_VARIANTS),
        "fade_layers": copy.deepcopy(FADE_LAYERS),
        "audio_layer": copy.deepcopy(AUDIO_LAYER),
        "looks_preset_rel": LOOKS_PRESET_REL,
        "looks_preset": looks_preset_path(),
    }
