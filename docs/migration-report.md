# KidWind migration report

The migration is based on the existing `R-F/KidWind` main branch. Its initial README, Python ignore rules, and license remain in history. The app-specific launchers, config, assets, and tests live with their apps.

## Source selections

| Destination | Source and reason |
| --- | --- |
| `apps/wager-game/` | `everything/main-wager.py` and its adjacent `app_core/`, `config/`, `static/`, and `templates/`. This version retains the host controls, scoring and rescue flow and adds QR join links, reconnect approval, generic question packs, and power-ups. Both versions under `OLD/` use the earlier inline storage and route set. The nested old version defaults to clearing the roster on reset, which the selected version also does. |
| `apps/quiz/` | The archive's sole quiz entry point, `everything/app.py` (version 3), plus its standard-library requirements file and Windows launcher. Retains the 30-question bank, 10-question attempts, saved choice order, results and CSV export. |
| `apps/wind-blade-designer/` | `everything/main-v4.py`. The original `main.py` is a geometry and SVG tool. V2 adds performance calculations. V3 makes updates live and adds a scrollable results panel. V4 retains those features and replaces the theme-dependent Tk background lookup. |
| `apps/kidwind-joule-meter/` | `everything/KidWind-Joule-Meter/`, the standalone access-point firmware with fixed resistance and a 30-second run. |
| `apps/wireless-scope/` | `everything/Wireless-Scope/`, the LAN firmware with a live trace and configurable resistance. The two firmware variants use different connection modes and workflows, so both are included. |
| RPM calculator | The archive contained no standalone calculator or RPM-measuring firmware. RPM appears in Blade Designer estimates and Quiz questions. |

The ZIP contained no nested archives, source `AGENTS.md`, or existing test suite. The active Wager Game preserves its supplied question packs, branding files, UI strings, power-up settings, templates, styling, and patch notes. Its default pack remains `question_packs/didi.json`.

## Repairs

- **Wager Game** runs directly as `main.py` using the loaded FastAPI app. Launchers install declared dependencies before starting. A timer survives rejected shop, wager and missing-pack requests and resumes or locks an unfinished round from the saved deadline after restart. A host PIN can be supplied through `KIDWIND_WAGER_PIN`.
- **Knowledge Quiz** stores attempts relative to its own app and supports `KIDWIND_QUIZ_PORT`. A process-local lock serializes each read/modify/write, and results are still written atomically. The quiz sends shuffled display letters and resolves them server-side. Previously opened quiz pages need a refresh. Saved attempts retain their existing schema. Routine request and startup logs omit the teacher PIN.
- **Wind Blade Designer** now places the Bézier control point so the exported blade reaches the selected length. Odd curve resolutions round up to include the centerline apex. Tip height is adjusted when the root straight section consumes part of the requested tip region.
- **Wireless Scope** uses a checked resistance parser and clips the last integration interval to the 30-second capture window. Wi-Fi setup uses a placeholder example header.
- **Repository** adds app-specific READMEs, PowerShell launch support, synthetic regression tests, and Python and Arduino checks in GitHub Actions.

## Recovery and remaining limitations

The original `everything.zip` remains the recovery source. Its SHA-256 is `d66ac46ed9ef96f8d05363565c7d4edf90653a8a25bfe9e7b20202ad92e26e8e`. Recover the old blade versions from `everything/main.py`, `main-v2.py`, and `main-v3.py`. Recover old Wager Game variants from `everything/OLD/` and `everything/OLD/New folder/`. These earlier versions retain their original files together in the archive. No unique active feature was identified that required merging from those variants.

The supplied databases, quiz attempts and CSV, bytecode caches, and Wi-Fi credentials were excluded from the repository. For an authorized local data recovery, inspect the original archive, back up any live data, and copy the intended database or quiz JSON to the corresponding app's ignored `data/` directory. Wager snapshots must reference question IDs in the chosen question pack.

The Wager Game always enforces whole-dollar wagers and answer deadlines, and permits late joins. The legacy settings with those names are inert in the supplied implementation. The Quiz has name-only identification and allows retakes after submission or when the attempt cookie is absent. Its bank and answers are present in the source, so use it for classroom diagnostics.
