# Changelog

VS Edit Builder - After Effects 2020.

Version rule: patch bump = fix, minor bump = feature.

## [1.22.0] - 2026-12-31

### Added
- Update check against GitHub releases (`https://github.com/epikpencil/VsEditBuilder`, no token). On launch the app asks the GitHub API for the latest release in a background thread. When the release version is higher than the installed version (numbers compared, not text), a popup shows the new version, the release notes and "Download" and "Later" buttons. Download opens the release page in the browser. Nothing is downloaded or installed automatically. Offline, rate-limited, missing-release and other errors are silent and never delay startup.
- "Check for updates" button in the Version History window. It shows the update popup, says "You're up to date", or says that the check failed.
- New file `updater.py`: `REPO_URL` holds the GitHub address in one constant, plus version parsing/comparison, the GitHub API request and the update decision.

### Changed
- `README.txt` documents the update check.

### Files touched
- `app.py`
- `updater.py` (new)
- `README.txt`
- `CHANGELOG.md`
- `version.py`
- `version_info.txt`
- `installer/VSEditBuilder.iss`

## [1.21.0] - 2026-12-31

### Changed
- Default categories now use "Speed" instead of "Endurance", placed between "Strength" and "Durability". "Attack Potency" now comes right before "Destructive Capability". The count stays 16. Saved settings keep their own category lists.
- Removed the "Auto-name" button from Project & Output. The output name still updates by itself when a character name changes.

### Docs
- Small wording cleanup in `README.txt` and older `CHANGELOG.md` entries.

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`
- `CHANGELOG.md`
- `version.py`
- `version_info.txt`
- `installer/VSEditBuilder.iss`

## [1.20.0] - 2026-12-31

### Changed
- Empty intro watermark text now means no watermark. The build skips the watermark layer instead of stopping with an error. The post-build root stack check expects one layer less when the watermark text is empty, and the app preflight no longer stops on a blank watermark field. The rest of the edit is unchanged. `README.txt` now says a blank field means no watermark.

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.19.0] - 2026-12-31

### Added
- Installable Windows app: PyInstaller one-folder build (no console) and Inno Setup installer `VSEditBuilderSetup.exe`. The installer is per-user, needs no administrator rights, installs to `%LOCALAPPDATA%\Programs\VSEditBuilder`, and creates Start menu and desktop shortcuts. Python and `run.bat` are no longer needed.
- `assets/icon.ico` is used for the exe, app window, installer and shortcuts. The explicit AppUserModelID `VSEditBuilder.AfterEffects2020` is set before the Tk window is created and on the shortcuts, so a pinned taskbar icon keeps the app icon.
- Bundled runtime assets: `assets/looks1.ffx`, `assets/icon.ico` and `icon.png`, `tkinterdnd2` with the tkdnd library, librosa data and modules, and ffmpeg from `imageio-ffmpeg`. The old runtime ffmpeg lookup was removed.
- `THIRD_PARTY_NOTICES.txt` and `licenses/GPL-3.0.txt` include the FFmpeg license notice: FFmpeg 9.0.2-essentials_build-www.gyan.dev is licensed under the GNU GPL v3.
- "Version History" window reads the bundled `CHANGELOG.md` and shows the version number. Its "Third-Party Notices" button shows the bundled notices.
- After Effects 2020 auto-detection at startup and build time (Program Files paths, Windows App Paths registry, optional `VS_EDIT_AE` override). A missing AE install, missing Century Gothic Bold font, or missing AE plugin/font stops the build and names exactly which item is missing. AE error lines also show in the build failure dialog.
- Build files: `app_paths.py`, `VSEditBuilder.spec`, `version_info.txt`, `installer/VSEditBuilder.iss`, `build_installer.ps1`, `requirements-build.txt`.

### Changed
- Settings, saved characters and presets now save to `%APPDATA%\VSEditBuilder\settings.json`, never the install folder. A new install starts empty; the installer does not bundle `settings.json`.
- Default watermark text is now empty. The build still requires a watermark: a blank field stops before AE starts with "The intro watermark text is empty." Type your own text. Removed personal/test strings from shipped code and docs (default watermark, example output/song filenames, test character names and old runtime paths).
- New output files never default to the install folder, even when Documents cannot be found.
- New output .aep files default to the Documents folder instead of the program folder.
- `requirements.txt` adds `imageio-ffmpeg`; `README.txt` rewritten for the installed app.

### Files touched
- `app.py`
- `app_paths.py` (new)
- `jsx_generator.py`
- `style_spec.py`
- `version.py`
- `CHANGELOG.md`
- `README.txt`
- `requirements.txt`
- `requirements-build.txt` (new)
- `THIRD_PARTY_NOTICES.txt` (new)
- `licenses/GPL-3.0.txt` (new)
- `VSEditBuilder.spec` (new)
- `version_info.txt` (new)
- `installer/VSEditBuilder.iss` (new)
- `build_installer.ps1` (new)
- `.gitignore`

## [1.18.0] - 2026-12-31

### Changed
- Removed the template method completely. The app now builds only with the new empty-project method: the Build mode selector, Reference .aep row, Override Template toggle, template map box, Mapping Overrides dialog and all template UI code are gone (tab 1 now says "Build method" and "Built-in Edit Plan"). The Python planner always attaches `style_spec.empty_style()`. Job configs no longer contain `build_mode`, `reference_aep`, `template` or per-slot prototype/layer-index fields, and settings save no template-mode keys.
- Removed the template-map pipeline: `builtin_template_map.json`, `load_template_map`, `load_builtin_template_map`, `_make_proto`, `build_template_mapping`, `mapping_summary` and the overrides/swap hooks are deleted (about 730 lines). The few values still needed are baked in `jsx_generator.py` as `BUILTIN_PRESET` / `load_builtin_plan()`: root comp name `1227(10)_scale_1x_prob-3_s2_f24_chf-3`, 1440x1920 @ 60 fps and `phase_ratio` 0.5. Dead prototype copies and prototype rotation in `build_job_config` are removed too.
- Removed the template JS runtime from `build_edit.jsx`: 92 unreachable template functions (including `run()`, template precomp cloning, keyframe restore, Twixtor sync, project cleanup and template validation) were deleted. The script now always calls `runEmpty()` and the error handler reports only empty-project messages.
- Deleted `templates/master_template.aep`, `templates/master_template_dump.json`, `inspect_template.jsx` and `builtin_template_map.json`. A backup of v1.17.3 (including the map and template files) was saved in Documents first.

### Fixed
- Audio waveform visualizer drew a diagonal shape outside its box, mostly at the start of tracks: `_draw_waveform` called `bot_pts.reverse()` on a flat [x, y, x, y, ...] list, which swapped every X/Y pair as well as the point order. The bottom outline is now built right-to-left as valid (x, y) pairs, so the waveform stays inside the box.

### Files touched
- `app.py`
- `jsx_generator.py` (planner and embedded `JS_RUNTIME`)
- `style_spec.py` (docstring only)
- `README.txt`
- `settings.json`
- `version.py`
- `CHANGELOG.md`
- Deleted: `inspect_template.jsx`, `builtin_template_map.json`, `templates/master_template.aep`, `templates/master_template_dump.json`

## [1.17.3] - 2026-12-31

### Fixed
- Empty-project build failed in AE 2020 on the first text layer: the font read back as the default `MyanmarText-Bold` instead of `CenturyGothic-Bold`. Text layers are now created with their real text, then styled in a second pass on the document that holds that text, with field assignments written directly (`doc.font`, `doc.fontSize`, and so on) instead of bracket assignment on an empty text layer. If the font still differs after the first apply, the build retries the font once on a fresh document, then tries the font name from the After Effects font list for family `Century Gothic` and style `Bold`, then fails with the font readback error if it still differs.
- Text style fields are skipped when the current value already matches the dump, so read-only fields that already match (`allCaps`, `smallCaps`, `boxText`)   no longer log skips on every layer.

### Files touched
- `jsx_generator.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.17.2] - 2026-12-31

### Fixed
- Empty-project build failed in AE 2020 on the first text layer: `fauxBold` is a read-only TextDocument attribute. Text fields are now set one by one; any read-only field is skipped with a log line instead of stopping the build. `fauxBold` and `fauxItalic` are read-only and come from the font, so they are checked after applying and log a warning on mismatch, while the font itself is verified exactly. All writable text style fields are still verified strictly against `style_spec.py`. Animator Tracking Type is skipped when the current value already matches `style_spec.py` and allows the hidden-control skip, because that option can be present but inactive in AE.

### Files touched
- `jsx_generator.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.17.1] - 2026-12-31

### Fixed
- Empty-project build failed in AE 2020 on the song audio layer. AE 2020 ExtendScript has no global `BlendMode` enum, so blend modes now use the numeric values from the dumps (Normal = 5212, Color Dodge = 5224). The anchor point error came from hidden transform properties on the audio-only layer; the song audio layer now skips hidden transform values (logged with dump value and current value) while all other layers still fail on a hidden transform. The final text-layer check now expects subline animators only on multi-line labels, so single-line Form/Version labels pass verification.

### Files touched
- `jsx_generator.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.17.0] - 2026-12-31

### Added
- Empty-project stages 5-8 complete the whole edit in a new project with no template `.aep`. Root layers are now added bottom to top so the final stack matches the built dump (106 layers for the test data): `EDIT | Song audio`; `Intro 1`; intro labels B and A; watermark; each slot's visual, text and FX in timeline order; `Outro hero`, `Outro Winner | ...` and `Outro FX`; `Black Fade In`; `Black Fade Out`.
- Outro: direct root hero clip with 0.5x speed, Best quality, Pixel Motion, cover framing, audio off and the shared `applyColorGrade` function; one `Outro Winner | ...` text layer; `Outro FX` adjustment layer with Exposure keys -6 at outro start to 0 at +20 frames and the dump easing. `runEmpty` verifies the final root layer count and reports auto brightness against the actual graded BCC layer count (8 for the test data).
- Text: all 36 text layers use Century Gothic Bold with the dump's TextDocument values, fit to 90% comp width, and the 5-effect stack `S_TextureFlux`, `Drop Shadow 2`, `Deep Glow`, `Drop Shadow`, `Drop Shadow 3`. The watermark (36px, Color Dodge, intro window) uses the dump's TextureFlux Color1/Color0 variant. Category, win and outro labels get the keyed `Animator 1` Tracking Amount (-8 to +8) with dump easing; multi-line intro/win/outro labels get both `Subline size` animators (60% line-2 scale, measured tracking offset). Intro labels have no tracking animator; watermark has no animators.
- Global layers from the dump: `Black Fade In` and `Black Fade Out` shape layers (`Rectangle 1`, 1680x2040 black fill, group position [8,-12], dump transforms and two-key opacity curves with dump easing) and the bottom `EDIT | Song audio` layer.
- `style_spec.py` now holds dump-derived `OUTRO_SLOT`, `OUTRO_FX`, `TEXT_STYLE` (roles, tracking and subline animators), `TEXT_EFFECTS`/`TEXT_EFFECT_VARIANTS`, `FADE_LAYERS`, `AUDIO_LAYER` and `TEXT_EFFECT_ORDER`; required-effects preflight adds S_TextureFlux, Deep Glow (PEDG) and Drop Shadow (ADBE Drop Shadow). Stage label is now `Stage 8 of 8 - outro, text, watermark and global layers`.
- `empValidateConfig` validates the new style blocks, text roles/effect order, fade keys, fade timing, outro clip/timing/text, intro label and watermark text, and the song audio path/file. `empCurrentProjectIsIncompleteEmptyBuild` recognizes incomplete unsaved builds containing the new audio, text, watermark, outro and fade layers.
- Post-build self-check `empVerifyRootStack` verifies the full root layer order from the bottom up, text contents, 5 text effects per text layer, animator counts, keyed tracking amounts, slot/outro FX key counts and fade shape opacity keys before saving. TextDocument readback now checks all dump text fields (fill/stroke, tracking, leading, faux bold, scales, box text) and subline width measurement fails clearly instead of saving a zero tracking offset. `runEmpty` also writes DROP and OUTRO comp markers like template mode, and `fitTextLayer` now reads `fit_width_ratio` from style_spec.py.

### Files touched
- `jsx_generator.py`
- `style_spec.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.16.0] - 2026-12-31

### Added
- Empty-project stage 4 (intro): builds the intro block first in the new project with no template `.aep`. One cached intro precomp (`Intro Slot 1`, 1440x1920, 60 fps, black, motion blur off, frame blending on, duration = intro window + 1 frame: 3.366667 s for the 3.35 s intro) holds Character B bottom and Character A top at 0.5x speed, Best quality, Pixel Motion, cover framing and label 3, plus the shared `applyColorGrade` adjustment layer `Color Grading + Twixtor` on top (label 5, Best quality, auto brightness averages both intro clips). Intro clips use the same half-frame positions as the built dump (`[720,480,0]` top, `[720,1440,0]` bottom).
- Root AV layer `Intro 1` references the cached intro precomp, trimmed to the intro window (0 to Drop frame), with the dump's full-frame transform, label 15, Best quality, no layer frame blending and `audioEnabled` off. It is added before the slots, so all later slots sit above it on the root as in the dump.
- `style_spec.py` now holds the dump-derived intro values (root layer name/label/quality/frame blending/transform, precomp settings, grade layer name/label, clip label/quality/Pixel Motion/stretch/cover targets and centers, 1 extra precomp frame). `empValidateConfig` validates intro stretch, precomp size against the main comp, frame rate, grade layer name and all Character A/B intro clip files. `empCurrentProjectIsIncompleteEmptyBuild` also recognizes an incomplete unsaved stage-4 build (`Intro 1` root layer, `Intro Slot N` precomps with clip layers and the grade layer, alongside stage-2/3 layers and precomps).
- Shared `empAddHalfClipLayer` adds the split and intro clip layers (same helper for both kinds). `runEmpty` logs/checks now report intro + split + win precomps (7 created for the test data: 1 intro + 2 split + 4 win), cache hits, 33 visual layers and 32 slot FX layers.

### Files touched
- `jsx_generator.py`
- `style_spec.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.15.0] - 2026-12-31

### Added
- Empty-project stage 3 (win slot): builds all 16 win slots in the new project with no template `.aep`, interleaved with the 16 split slots in `CONFIG.slots` timeline order so the root stack matches the dump (later slots above earlier slots, each slot's FX above its visual layer). Each unique winning clip gets one cached win precomp (`Win Slot N`, 1440x1920, 24 fps, 0.75 s minimum duration, black, motion blur off, frame blending on) extended only if a win slot is longer than 0.75 s. Each win precomp holds ONE clip layer (filename, label 3, Best quality, Pixel Motion, stretch 200% = 0.5x speed, cover framing, startTime 0, trimmed to the precomp duration) with no adjustment layer; the shared `applyColorGrade` function grades that clip layer directly (auto brightness per winning clip). Repeated winning clips reuse the same precomp.
- Root `Win | N` AV layers (N = category number) reference the cached win precomp, trimmed to the win slot, with the dump's full-frame transform, label 15, Best quality, no layer frame blending and `audioEnabled` off.
- `Win | N FX` adjustment layers above each win slot with the dump's Exposure effect and 3 Master Exposure keys (-6 stops at slot start, 0.5 at +20 frames, -6 stops at slot end), reusing the dump-identical category FX values, keys and easing in `style_spec.py`.
- `style_spec.py` now holds the dump-derived win slot values (root layer and precomp settings, 24 fps, 0.75 s minimum, clip layer label/quality/Pixel Motion/stretch/cover framing). `empValidateConfig` validates win slot stretch, precomp size against the main comp, frame rate, duration and all winning clip files. `empCurrentProjectIsIncompleteEmptyBuild` also recognizes an incomplete unsaved stage-3 build (`Win | N`, `Win | N FX` root layers and `Win Slot N` precomps with clip layers only).
- Shared `empAddSlotFxLayer` adds the slot FX layer for both category and win slots; shared `empAddRootSlotLayer` adds the root slot AV layer for both. Precomp names use separate counters (`Split Slot 1..n`, `Win Slot 1..n`); the reuse summary reports split and win precomp counts, cache hits, visual layers and slot FX layers.

### Files touched
- `jsx_generator.py`
- `style_spec.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.14.0] - 2026-12-31

### Added
- Empty-project stage 2 (split slot): builds all category split slots in the new project with no template `.aep`. Each unique Character A + B clip pair gets one cached split precomp (`Split Slot N`, 1440x1920, 60 fps, black, motion blur off, frame blending on) with Character B bottom and Character A top at 0.5x speed, cover framing, Best quality and Pixel Motion, plus the shared `applyColorGrade` adjustment layer on top (auto brightness averages both clips in the precomp). Repeated pairs reuse the same precomp; timeline instances start at frame 0 of the precomp and are trimmed to the slot.
- Root category AV layers `Category | NAME` use the dump transform, label 15, Best quality and no layer frame blending, with slot timing and clip routing unchanged.
- `Category | NAME FX` adjustment layer above each split slot with the dump's Exposure effect and 3 Master Exposure keys (-6 stops at slot start, 0.5 at +20 frames, -6 at slot end) using the dump key easing values.
- `style_spec.py` now holds the dump-derived split slot and category FX values (root transform, labels, qualities, frame blending, precomp size, clip centers, Exposure parameters and keyframes/easing). Exposure (ADBE Exposure2) was added to the required-effects preflight.
- Empty-project leftover cleanup now also recognizes an incomplete unsaved stage-2 build (only `Category | ...` root layers and `Split Slot N` precomps with our grade and clip layers) and closes it without saving. Other unsaved projects are still refused.

### Files touched
- `jsx_generator.py`
- `style_spec.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.13.2] - 2026-12-31

### Fixed
- Empty-project mode refused to run again after a failed build because After Effects still had the incomplete unsaved test project open (`dirty`). `runEmpty` now checks for that exact unfinished stage-1 project: unsaved, exactly one comp with the empty-mode main comp name, and exactly two layers (`Color Grading + Twixtor` and `Grade Test Clip | ...`). It closes that incomplete project without saving and starts a fresh new project. An unsaved project with any other comps, layers or a saved file is still refused with the existing message, so user work is not discarded.

### Files touched
- `jsx_generator.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.13.1] - 2026-12-31

### Fixed
- Empty-project stage 1 failed in AE 2020 at Sapphire S_Sharpen with `Can not "set value" with this property, because the property or a parent property is hidden` for `S_Sharpen-0051` (Sharpen Width). That control is hidden by the plugin in the dump's detail-size mode, so the dump's stored value is inactive. `applyColorGrade` now detects the AE hidden-property error, skips the value, logs its dump and current value, and counts it in the grade slot log. `style_spec.py` lists `S_Sharpen-0051` as an expected hidden parameter; a different hidden parameter is skipped with a warning in `build_log.txt`. Other set errors still fail the build. Auto/manual BCC Brightness is not skipped.

### Files touched
- `jsx_generator.py`
- `style_spec.py`
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.13.0] - 2026-12-31

### Added
- Second build mode in Project & Output: "New empty project (style_spec.py)" next to template mode. It builds the edit in a new empty AE project with no template `.aep`. Template mode is unchanged and its job files have no empty-mode keys.
- Empty-project preflight before `app.newProject()`: checks required effects/plugins, required fonts and `assets/looks1.ffx`, with clear error messages. Font check uses `app.fonts` when available (AE 24+); on AE 2020 it reads the Windows font registry for Century Gothic Bold.
- New `style_spec.py` with values read from the two dumps: project and main comp settings (8 bpc, working space None; 1440x1920, 60 fps, black background, motion blur off, frame blending on), Century Gothic Bold, required effects, grade effect order, all visible grade parameters, Looks slot/Strength and the Looks preset path relative to the program folder.
- Stage 1 of 8 (grade only): empty mode creates the main comp, adds one preview clip from the first Character A split clip at 0.5x speed with Pixel Motion and cover framing, and adds one adjustment layer graded by the single `applyColorGrade` function.
- `applyColorGrade` adds effects in dump order (Twixtor Pro disabled, BCC Brightness-Contrast, S_Sharpen, Unsharp Mask, S_Glow, S_Sharpen 3, Looks), sets values from `style_spec.py`, sets BCC Brightness with the existing auto-brightness code (manual fallback), then applies Looks from `assets/looks1.ffx`. It deselects all layers, selects only the grading layer, calls `applyPreset`, deselects all layers, checks layer count and effect count, moves Looks to slot 7 if needed, and verifies final slots, enabled states and Looks Strength 100.
- Empty mode uses the built-in map only for planning; timing, clip routing, scoring and cover framing stay unchanged. No template layers or template `.aep` are used.
- Stage 1 stops after grade. Split slot, win slot, intro, outro, text, watermark and global layers are for later stages.

### Files touched
- `app.py`
- `jsx_generator.py`
- `style_spec.py` (new)
- `README.txt`
- `version.py`
- `CHANGELOG.md`

## [1.12.0] - 2026-12-31

### Added
- `dump_project.jsx` now writes `enabled`, `active` and `canSetEnabled` for the `ADBE Layer Styles` group and each style group under it (for example `outerGlow/enabled`, `innerGlow/enabled`, `gradientFill/enabled`). Missing or unreadable flag values are written as `null`. The dump stays read-only; nothing else in the output changed.

### Files touched
- `dump_project.jsx`
- `version.py`
- `CHANGELOG.md`

## [1.11.1] - 2026-12-31

### Fixed
- Legacy color grading effects were not removed from category split and winclip grading layers (only Renoiser was removed). `normalizeColorGrading` no longer keeps Effect objects across `remove()`. It now looks each legacy effect up again by name/match name before removal, re-reads the layer's effects after removal, and logs an error if any legacy effect remains.

### Files touched
- `jsx_generator.py`
- `version.py`
- `CHANGELOG.md`

## [1.11.0] - 2026-12-31

### Added
- `dump_project.jsx`: read-only ES3 diagnostic script. It dumps a `.aep` to JSON: every comp (including nested), layer timing, transform, blend mode, track matte, mask, expression, text document/font/style runs, text animators, effects in slot order with enabled state, property values and keyframes with easing. It also lists unreadable properties and footage/image files that are not a user clip or song.
- No fix was applied for the color-grading bug in this update.

### Files touched
- `dump_project.jsx` (new)
- `version.py`
- `CHANGELOG.md`

## [1.10.0] - 2026-12-31

### Added
- `APP_VERSION` in new file `version.py`. It shows in the window title and in `build_log.txt` ("App version: X").
- `CHANGELOG.md`.
- Git repository with first commit. `settings.json`, `.venv`, `__pycache__` and local tool folders are ignored.

### Files touched
- `version.py` (new)
- `app.py`
- `jsx_generator.py`
- `CHANGELOG.md` (new)
- `.gitignore` (new)

## [1.9.1] - 2026-12-31

### Fixed
- "Object is invalid" crash at the Twixtor settings sync. Added Twixtor effects are now tracked by comp ID, layer index and match name strings, not by effect object references. Moving an effect to slot 1 could make an old reference invalid.

### Files touched
- `jsx_generator.py`

## [1.9.0] - 2026-12-31

### Added
- Drag and drop of a song file on the audio tab, audio field, or waveform.
- Frame-snapped preview plan: DROP, OUTRO and cut grid use the offset-shifted, frame-snapped times that AE gets. Marker hit test and marker dragging use the same times.
- Beat flash only toggles inside Drop..Outro slots (slot 0 is white).
- Audio preview uses a low-latency stream and subtracts output latency from the playback time.

### Fixed
- Main comp duration error: `workAreaDuration` value out of range. The work area is clamped to the stored comp duration and work-area errors only warn.
- Category presets now store only the category count and category names. Winners, overall winner, difficulty and score format stay as they are.

### Files touched
- `app.py`
- `beat_detector.py`
- `jsx_generator.py`
- `README.txt`

## [1.8.2] - 2026-12-30

### Fixed
- Added Twixtor effects had default settings. The script now finds the template's non-default (og) Twixtor settings and copies them to every Twixtor effect.

### Files touched
- `jsx_generator.py`
- `README.txt`

## [1.8.1] - 2026-12-30

### Fixed
- Outro FX adjustment layer still used -4 to 0.5 stops. It now uses -6 to 0 stops with the same key times and easing.

### Files touched
- `jsx_generator.py`

## [1.8.0] - 2026-12-30

### Added
- Disabled Twixtor Pro at effect slot 1 on every color-grading layer (grading adjustment layers in precomps, winclip layers with direct effects, outro clip). FX Exposure adjustment layers are not touched.

### Files touched
- `jsx_generator.py`
- `README.txt`

## [1.7.2] - 2026-12-30

### Changed
- Separate phase swap buttons per character: one for Split clips and one for Winclips.

### Files touched
- `app.py`
- `README.txt`

## [1.7.1] - 2026-12-30

### Changed
- Outro FX adjustment layer requested from -4 to 0.5 stops to -6 to 0 stops (unverified: the user reported it was still -4 to 0.5).
- Unused template items (old comps, footage, bins) are removed from the output project.

### Files touched
- `jsx_generator.py`
- `README.txt`

## [1.7.0] - 2026-12-30

### Added
- Swap phase buttons for clips.
- Automatic output name update.
- LOW-MID DIFFICULTY and MID-HIGH DIFFICULTY options.
- App window and taskbar icon (`assets/icon.ico`).

### Changed
- Removed the tie option. Each category has one winner.
- Renamed "Final Outro Clip" to "Outro (Winner) Clip".
- Existing output files get (2), (3), etc. instead of nested (1) (1).
- Small cleanup of unused code.

### Files touched
- `app.py`
- `jsx_generator.py`
- `assets/icon.ico`
- `assets/icon.png`
- `README.txt`

## [1.6.5] - 2026-12-30

### Fixed
- DROP could not be dragged onto a half beat. DROP snaps to raw beats and, with Half-Beats density, to half-beat midpoints.

### Files touched
- `app.py`

## [1.6.4] - 2026-12-30

### Fixed
- Labels used too many text objects again. Each label (character name + version, winner + score, winner + difficulty) is one text layer again.
- Regular Brightness & Contrast was still present on some clips from the template map. Removal now runs on every comp, including nested precomps, regardless of the template map.

### Files touched
- `jsx_generator.py`

## [1.6.3] - 2026-12-29

### Fixed
- Text Tracking Amount keyframes did not end with the clip. The last tracking key is moved to the layer end (unverified).

### Files touched
- `jsx_generator.py`

## [1.6.2] - 2026-12-29

### Fixed
- AE still closed after the build; plain Brightness & Contrast was still on clips; Exposure last key did not always end at clip end (unverified: the user reported AE and Brightness & Contrast issues again in 1.6.4).

### Files touched
- `app.py`
- `jsx_generator.py`

## [1.6.1] - 2026-12-29

### Fixed
- AE closing after build: keep-open handling changed.
- Regular Brightness & Contrast ("ADBE Brightness & Contrast 2") removed from all layers. BCC Brightness-Contrast stays.
- Small text (versions, scores) had too much kerning and was too small; restored.

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`

## [1.6.0] - 2026-12-29

### Added
- Saved characters with dropdown (name, version, all clip lists).
- Category presets dropdown.
- Flexible category counts: 2 beat slots per category (for example 30 slots = 15 categories).
- One beat detection method for soft and strong songs: tempo estimate from onset autocorrelation, several trackers, and the best-scoring grid.
- Bundled template `templates/master_template.aep` as part of the program.

### Changed
- Clip groups are no longer optional in the UI.
- Removed the intro transition adjustment layer.
- All clips use the optimized 6-effect color grading.
- Watermark clones the template watermark layer and keeps its blending mode and TextureFlux settings, bottom-center, intro only.
- Auto BCC brightness target raised to 0.39 to compensate for the darker optimized grading.

### Files touched
- `app.py`
- `jsx_generator.py`
- `beat_detector.py`
- `templates/master_template.aep`
- `builtin_template_map.json`
- `README.txt`

## [1.5.1] - 2026-12-29

### Fixed
- Clip import failure ("Could not read from source"): retry, reuse existing project item, or import an ffmpeg copy.
- Build failures from the reported log.

### Added
- Drag and drop of video files or folders onto clip rows.

### Changed
- Removed the intro clip swap feature.
- Removed extra UI text such as "(Contrast stays -16)".

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`

## [1.5.0] - 2026-12-29

### Added
- Intro watermark text, customizable and shown only during the intro.
- "Subline size" text animator so one text layer holds 60px and 36px lines.
- Intro-end Exposure transition adjustment layer (removed later in 1.6.0).

### Changed
- Less explanatory text in the UI.
- Clips use native Pixel Motion frame blending at 0.5x speed instead of Twixtor, for faster export.
- Slot FX adjustment layers: -4 stop keys changed to -6 stops; 0.5 stop peak kept.
- Auto BCC brightness recalibrated (earlier result was too dark).

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`

## [1.4.1] - 2026-12-28

### Changed
- Auto brightness samples the first 0.5 s of split and winclip clips. Intro and outro clips still use 2 s.

### Files touched
- `jsx_generator.py`

## [1.4.0] - 2026-12-28

### Fixed
- Clips were trimmed forward to start in the middle. Every clip now starts from the first frame of its precomp.

### Added
- Auto BCC Brightness option. It measures each clip's luma and sets BCC Brightness to keep clips consistent, Contrast stays -16.

### Files touched
- `jsx_generator.py`
- `app.py`
- `README.txt`

## [1.3.0] - 2026-12-28

### Added
- Swap Character A / B button.
- Unique output file names (`name (1).aep`).

### Changed
- App runs without a console/PowerShell window; closing the console does not close the app.
- AE stays open after the build with the saved project.
- Logs and job files go into `VS_Edit_Logs`.
- Global offset is measured in frames at 60 fps.
- Text sizes: character name 60px, sublines (version, score, difficulty) 36px.

### Files touched
- `app.py`
- `jsx_generator.py`
- `run.bat`
- `README.txt`

## [1.2.0] - 2026-12-28

### Added
- Precomp cache/reuse. Repeated clips share one cloned precomp. Cache hits and misses are logged.
- Built-in master edit style with baked 1440p template map. The `.aep` input is optional (Override Template).
- Live beat flasher square in Audio & Beat Timing, synced to offset and beat density.

### Files touched
- `app.py`
- `jsx_generator.py`
- `builtin_template_map.json`
- `README.txt`

## [1.1.0] - 2026-12-28

### Added
- Second winclip slot per character (Winclips Phase 2) for both character sides. Older settings with one winclip list load into both.

### Fixed
- Keyframe drift on text tracking and Exposure.
- Clips were stretched into slow motion even when long enough. Stretch stays at 100% unless a clip is too short.
- BCC Brightness and Contrast normalized on color-grading layers (Contrast -16).
- Twixtor speed default set to 50.

### Files touched
- `app.py`
- `jsx_generator.py`
- `README.txt`

## [1.0.0] - 2026-12-28

### Added
- Initial release: Windows desktop app (tkinter) that builds a vertical 1440x1920 VS / powerscaling edit `.aep` for After Effects 2020 from a master template.
- Deterministic Python planner plus strict ES3 ExtendScript.
- Audio analysis with beat markers, Drop and Outro detection, waveform, preview player.
- Character names, versions, clip lists, categories, winners, scores, difficulty.
- Template mapping inspector, built-in template map, manual mapping overrides.
- Build log and job config output.

### Files touched
- `app.py` (new)
- `jsx_generator.py` (new)
- `beat_detector.py` (new)
- `README.txt` (new)
- `run.bat` (new)
- `requirements.txt` (new)

Note (unverified): `inspect_template.jsx` and `builtin_template_map.json` were present by 1.2.0; their exact first-version date is not confirmed.
