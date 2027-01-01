# VS Edit Builder

VS Edit Builder is a Windows desktop app that builds vertical 9:16 VS / powerscaling edits for After Effects 2020. It plans the edit from the beat grid of a song and builds everything in a new, empty After Effects project.

**Download:** [VSEditBuilderSetup.exe (latest release)](https://github.com/epikpencil/VsEditBuilder/releases/latest/download/VSEditBuilderSetup.exe)

- [All releases](https://github.com/epikpencil/VsEditBuilder/releases)
- [Full manual (README.txt)](README.txt)
- [Version history](CHANGELOG.md)

## Install

1. Download `VSEditBuilderSetup.exe` with the link above.
2. Run the installer and follow the steps.
3. Start **VS Edit Builder** from the Start menu or the desktop shortcut.

The installer is for the current user only. It needs no administrator rights and installs to:

```text
%LOCALAPPDATA%\Programs\VSEditBuilder
```

Python is not needed. The installer includes the app, its libraries, FFmpeg, the Looks preset and the other assets.

> **Windows SmartScreen warning:** The installer is unsigned, so Windows SmartScreen may show "Windows protected your PC" when you start it. Click **More info**, then **Run anyway** to continue. Download the installer only from this repository's Releases page.

## Requirements

- Windows 10 or later (64-bit).
- Adobe After Effects 2020.
- These third-party plugins and effects in After Effects 2020:
  - Twixtor Pro (RE:Vision Effects)
  - BCC Brightness-Contrast (Boris FX Continuum)
  - Sapphire: S_Sharpen, S_Glow and S_TextureFlux (Boris FX Sapphire)
  - Magic Bullet Looks
  - Deep Glow (PEDG, Plugin Everything)
- These built-in After Effects effects: Unsharp Mask, Exposure and Drop Shadow. They need no extra install.
- Font: **Century Gothic Bold**.
- In After Effects: **Preferences > Scripting & Expressions** > enable **Allow Scripts to Write Files and Access Network**.

The build checks the required plugins, effects, font and assets before it starts. If something is missing, it stops and names the missing item.

## Basic use

1. **Project & Output** - The app finds After Effects 2020 at startup and build time. If AE is installed in a different folder, click **Browse...** and pick `AfterFX.exe`. Choose the output `.aep` path. New files go to your Documents folder by default.
2. **Characters & Clips** - Enter the name and form/version for Character A (top) and Character B (bottom). Type an intro watermark text, or leave it empty for no watermark. Add clips for Intro, Split Phase 1 / 2, Winclips Phase 1 / 2 and Outro (Winner) Clip. Use **Files...**, **Folder...**, or drag and drop video files or folders onto a clip row.
3. **Audio & Beat Timing** - Add the song (MP3, WAV, FLAC or M4A). Check the beats, drag the **Drop** and **Outro** markers, and choose the beat density. Use **Match Categories**, **Fit Outro** or **Match Subdivision** so the category count fits the beat slots.
4. **Categories & Winners** - Add, rename or reorder categories. Pick the winner for each category, then choose the overall winner, difficulty tier and score format. 16 standard categories are pre-filled.
5. Click **Generate .aep in AE 2020**. The app checks the plugins, font, preset, clips and song first. After Effects then builds the edit and saves the new `.aep`. Existing `.aep` files are never overwritten. After Effects stays open with the saved project.

The build writes `job_config.json`, `build_edit.jsx`, `build_log.txt` and `build_log.prev.txt` to a `VS_Edit_Logs` folder next to the output `.aep`. **Export .jsx Only** writes the job files without starting After Effects; run `build_edit.jsx` in AE with **File > Scripts > Run Script File...**.

The result is a 1440x1920, 60 fps comp in the new project. Clips start at their first frame and play at 0.5x speed with Pixel Motion.

## Settings

Settings, saved characters and category presets are stored in:

```text
%APPDATA%\VSEditBuilder\settings.json
```

Nothing is saved in the install folder. A new install starts empty. To keep an old setup, close the app and copy your old `settings.json` to that folder.

## Update check

At startup, the app asks GitHub for the latest release of this repository in the background. If a newer version exists, a popup shows the new version, its release notes and the buttons **Download** and **Later**. Download opens the release page in your browser. Nothing is downloaded or installed automatically. Offline, rate-limited and other errors do nothing and do not delay startup.

You can also click **Version History** at the bottom of the window and then **Check for updates**. The check needs no GitHub account or token. Its only network request goes to the GitHub API.

## Build from source

A source run needs Python 3.10 or newer on Windows. Run `run.bat`; it creates a virtual environment and installs `requirements.txt`.

To build the app and installer:

```text
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -NoProfile -ExecutionPolicy Bypass -File build_installer.ps1
```

This needs PyInstaller (in `requirements-build.txt`) and Inno Setup 6 (`ISCC.exe`). Output: `dist\VSEditBuilder\VSEditBuilder.exe` and `dist\VSEditBuilderSetup.exe`.

Source files: `app.py`, `app_paths.py`, `beat_detector.py`, `jsx_generator.py`, `style_spec.py`, `updater.py`, `version.py`, `assets\`, `installer\`, `VSEditBuilder.spec`, `build_installer.ps1`.

## Third-party notices

The app bundles FFmpeg (GPLv3) and other third-party components. See [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) and [licenses/GPL-3.0.txt](licenses/GPL-3.0.txt).
