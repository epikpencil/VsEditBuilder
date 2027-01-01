VS EDIT BUILDER - AFTER EFFECTS 2020 (Windows)
=============================================

Version 1.22.0 - installable Windows app.

Builds vertical 9:16 VS / powerscaling edits in a NEW EMPTY After Effects
2020 project. There is only one build method: the empty-project method. The
edit style comes from style_spec.py and assets\looks1.ffx. The build is
deterministic and makes no network calls. The only network use is the update
check (see VERSION HISTORY AND THIRD-PARTY NOTICES).


INSTALL
-------
1. Run VSEditBuilderSetup.exe and follow the steps.
2. Start VS Edit Builder from the Start menu or the desktop shortcut.

Python and run.bat are not needed. Python, tkinter, librosa, numpy, scipy,
ffmpeg, tkinterdnd2, the Looks preset and the other assets are included in
the app.

The installer is per-user and needs no administrator rights:
  %LOCALAPPDATA%\Programs\VSEditBuilder

The exe, window, installer and shortcuts use assets\icon.ico. The app and the
shortcuts use the same AppUserModelID (VSEditBuilder.AfterEffects2020), so a
pinned taskbar icon keeps the app icon and never shows the Python logo.


SETTINGS AND PRESETS
--------------------
Settings, saved characters and category presets are saved in:
  %APPDATA%\VSEditBuilder\settings.json

Nothing is saved in the install folder. A new install starts empty: no clips,
no characters, no presets, no watermark text and no user paths. The installer
does not bundle settings.json. To keep an old setup, close the app and copy
your old settings.json to %APPDATA%\VSEditBuilder\settings.json.

New output .aep files default to your Documents folder (or another folder
that you choose with Browse...).


AFTER EFFECTS 2020 REQUIREMENTS
-------------------------------
- After Effects 2020. The app auto-detects AfterFX.exe at startup and at
  build time (usual path: C:\Program Files\Adobe\Adobe After Effects 2020\
  Support Files\AfterFX.exe; it also checks Windows App Paths). If AE is not
  found, the build stops and says After Effects 2020 was not found. Use
  Browse... in Project & Output to set AfterFX.exe by hand.
- Plugins/effects in AE 2020: Twixtor Pro, BCC Brightness-Contrast, Sapphire
  S_Sharpen / S_Glow / S_TextureFlux, Magic Bullet Looks, Exposure, Deep Glow
  (PEDG) and Drop Shadow. The build checks them inside AE and stops with a
  list of exactly which effect/plugin is missing.
- Font: Century Gothic Bold. If it is missing, the app names the missing font
  and stops.
- In After Effects: Preferences > Scripting & Expressions: enable
  "Allow Scripts to Write Files and Access Network".


VERSION HISTORY AND THIRD-PARTY NOTICES
---------------------------------------
Click "Version History" at the bottom of the window. It reads the bundled
CHANGELOG.md and shows the installed version number. The "Third-Party
Notices" button in that window shows THIRD_PARTY_NOTICES.txt.

Update check: the app asks GitHub for the latest release of
https://github.com/epikpencil/VsEditBuilder (no account or token needed).
At startup this runs in the background. If a newer version exists, a popup
shows the new version, its release notes and the buttons "Download" and
"Later". Download opens the release page in your browser. Nothing is
downloaded or installed automatically. If the app is offline, the check is
rate limited or anything fails, nothing happens and startup is not delayed.
The "Check for updates" button in the Version History window runs the same
check and says "You're up to date" or that the check failed when there is no
newer release.

The bundled FFmpeg binary (imageio-ffmpeg, ffmpeg 9.0.2 essentials build) is
licensed under the GNU General Public License version 3. The notice and the
full GPLv3 text are in THIRD_PARTY_NOTICES.txt and licenses\GPL-3.0.txt in
the install folder. Corresponding FFmpeg 9.0.2 source code:
https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz ; build recipe and source
archive: https://www.gyan.dev/ffmpeg/builds/ and
https://github.com/GyanD/codexffmpeg


USING THE APP
-------------
TAB 1 - PROJECT & OUTPUT
- Build method: New empty project (style_spec.py). There is no template mode.
  The baked edit plan gives the root comp name 1227(10)_scale_1x_prob-3_s2_f24_chf-3,
  1440x1920 @ 60 fps and the 50/50 category/win phase split. Timing comes from
  the audio beat grid.
- The build checks the required plugins, Century Gothic Bold, assets\looks1.ffx,
  every clip file and the song audio file before it starts. A missing item
  stops the build with its exact name.
- BCC Brightness / Contrast: tick "Auto-adjust BCC Brightness per clip" (on
  by default) to measure each clip and set BCC Brightness so clips match
  (target post-BCC luma 0.39). Untick to keep the manual value (0). Contrast
  stays -16. Saved under fx_settings in settings.json.
- AfterFX.exe: auto-filled by auto-detection. Change it with Browse... if AE
  2020 is installed in a different folder.
- Output .aep: new file path. The name updates to NAME_A_vs_NAME_B.aep when a
  character name changes. Use Browse... to pick another folder or name. If the
  file exists, the next free number is used: name (2).aep, (3).aep, and so on.
  Existing files are never overwritten.

TAB 2 - CHARACTERS & CLIPS
- Swap Character A / B swaps names, forms, clip lists and category winners.
- Per-character buttons swap Split Phase 1 / 2 clips and Winclips Phase 1 / 2
  clips.
- Saved character: pick a saved character to load it (name, version and all
  clip lists), New clears the side, Save stores the current side, Delete
  removes the selected saved character. Saved in settings.json.
- Character A (top split) and Character B (bottom split): Name (60px line 1)
  and Form/Version (36px line 2) for the intro corner labels.
- Intro watermark text: shown only during the intro, bottom centre, 36px,
  Color Dodge. Starts empty on a new install; type your own text. A blank
  field means no watermark: the build skips the watermark layer and the
  self-check expects one layer less. The rest of the edit is the same.
- Clip lists: Intro clips, Split Phase 1, Split Phase 2, Winclips Phase 1,
  Winclips Phase 2, Outro (Winner) Clip. Use Files..., Folder... or drag and
  drop video files or folders from Explorer onto a clip row. Clear empties
  one list.
- Split Phase 1 is used for the first half of categories, Split Phase 2 after
  the phase switch. Winclips Phase 1 / 2 work the same way. If Winclips
  Phase 2 is empty, Phase 1 is used for the whole edit. Empty Intro falls back
  to Split clips; empty Outro falls back to Winclips, then Split clips.
- Clips cycle in list order without back-to-back repeats. Every clip starts
  at its first frame and plays at 0.5x speed (200% stretch) with Pixel Motion.
  A clip that is shorter than the 0.5x slot is stretched more and a warning
  is written to build_log.txt.

TAB 3 - AUDIO & BEAT TIMING
- Browse... an MP3, WAV, FLAC or M4A, or drag and drop an audio file onto the
  audio tab, the audio field or the waveform. librosa analysis runs in the
  background and shows BPM, duration, beat count, Drop, Outro and waveform.
- The waveform stays inside its box (fixed in 1.18.0).
- Drop and Outro markers are draggable and snap to beats. Click the waveform
  to seek. Double-click empty space to add a beat; double-click a beat tick
  to remove it. Buttons add/remove a beat at the playhead and reset the beat
  list to the automatic analysis.
- Play / Stop previews the audio with sounddevice. Without an audio device the
  rest of the app still works. The playhead and beat flash subtract output
  latency so they follow the sound you hear.
- Beat density: Every Beat, Every 2 Beats, Half-Beats. Global offset in
  frames @ 60 fps (+ moves cuts later, - moves them earlier). Old offset_ms
  settings are converted once.
- Counter: "N categories need 2N slots | M beat slots detected | OK /
  MISMATCH". Match Categories sets categories = beat slots / 2. Fit Outro
  moves Outro to the beat with exactly 2N slots. Match Subdivision picks a
  beat density for the current category count. Edit Categories opens tab 4.

TAB 4 - CATEGORIES & WINNERS
- Add, Rename, Remove, Move Up/Down. 16 standard powerscaling categories are
  pre-filled.
- Select a row and click Character A / Character B to set the winner.
  Double-click a Winner cell to switch A/B. Double-click a Category cell to
  rename it. The Running score column shows ( X - Y ) after every row.
- Overall Winner: Auto (category tally) or a manual override. If both sides
  have the same wins, pick an override before generating.
- Difficulty tier and score format (A first or Winner first).
- Preset dropdown: Save Preset stores only the category count and names;
  Delete Preset removes the selected preset. Presets are stored in
  settings.json under category_presets. Characters and clips are saved with
  Saved character instead.


BUILD
-----
Generate .aep in AE 2020
  Writes job_config.json, build_edit.jsx, build_log.txt and
  build_log.prev.txt into a VS_Edit_Logs folder inside the output folder.
  Then launches AfterFX.exe detached from the app:
    "AfterFX.exe" -r "<output folder>\VS_Edit_Logs\build_edit.jsx"
  After Effects creates a new empty project, builds the edit and saves the new
  .aep at the Output path (never overwriting an existing file). AE stays open
  with the saved project. If no AE window is visible a few seconds after the
  build, the app opens the saved .aep normally.
  The log pane shows build_log.txt lines live. If the build fails, the error
  message shows the AE error lines (for example the exact missing plugin or
  font).

Export .jsx Only
  Writes job_config.json and build_edit.jsx into the output VS_Edit_Logs
  folder and stops. Run it in AE 2020 with File > Scripts > Run Script File...

What the empty-project build makes
- Main comp (1440x1920, 60 fps, full duration), intro precomp (Character A
  top, Character B bottom, 0.5x speed, Pixel Motion, cover framing, graded
  adjustment layer on top), cached split precomps for each unique A+B clip
  pair, cached win precomps for each unique winning clip, outro hero clip,
  all text layers (Century Gothic Bold, intro labels, category/win/outro
  labels with subline size and tracking animators, and the watermark when the
  watermark text is not empty), the 5-effect text stack, Exposure flash FX
  layers, Black Fade In / Black Fade Out and the song audio layer at the
  bottom.
- Looks preset from assets\looks1.ffx is applied to each grading layer and
  checked in effect slot 7 with Strength 100.
- Auto brightness samples clips with the bundled ffmpeg (imageio-ffmpeg) and
  sets BCC Brightness per layer. If ffmpeg or a clip cannot be read, the
  clip keeps the manual Brightness and a warning is logged.
- DROP / OUTRO comp markers are added. The root layer count and stack are
  verified before saving (without the watermark layer when the watermark text
  is empty). The .aep is saved; AE stays open with it.


TROUBLESHOOTING
---------------
- Build stops at preflight: read the error. It names the missing AE install,
  plugin/effect, font (Century Gothic Bold) or asset (assets\looks1.ffx).
- Build says After Effects has unsaved changes: save or close the other
  project first. The app only discards its own incomplete unsaved build.
- Build log says script file access is blocked: enable Allow Scripts to Write
  Files and Access Network in AE Preferences > Scripting & Expressions.
- Preview has no sound: sounddevice found no output device. Beat detection
  and export still work.
- Wrong number of slots or categories: use Match Categories, Fit Outro, Match
  Subdivision, or edit categories by hand.
- Settings location: %APPDATA%\VSEditBuilder\settings.json. Delete that file
  while the app is closed to start fresh again.


FOR DEVELOPERS
--------------
Source files: app.py, app_paths.py, beat_detector.py, jsx_generator.py,
style_spec.py, updater.py, version.py, assets\, CHANGELOG.md,
THIRD_PARTY_NOTICES.txt.

Development run (needs Python 3.10+): run.bat.

Build the Windows app and installer:
  .venv\Scripts\python.exe -m pip install -r requirements-build.txt
  powershell -NoProfile -ExecutionPolicy Bypass -File build_installer.ps1
Requires PyInstaller (in requirements-build.txt) and Inno Setup 6 (ISCC.exe).
Output: dist\VSEditBuilder\VSEditBuilder.exe and dist\VSEditBuilderSetup.exe.
