# Patch Notes

## Modular reusable structure

- Added `app_core/config.py` for reusable config loading.
- Added `app_core/question_bank.py` for question validation, normalization, answer checking, and display formatting.
- Added `app_core/storage.py` for SQLite snapshot/event persistence.
- Simplified `main.py` so the server delegates question and storage behavior to reusable modules.

## Generic question support

`config/questions.json` can now contain these question types:

- `multiple_choice`
- `true_false`
- `short_answer`
- `numeric`

Existing KidWind-style multiple-choice files remain compatible.

## Wager input bug fix

- Fixed the issue where the wager panel could refresh/disappear while a player was typing.
- Student-side rendering now preserves active wager, rescue, and typed-answer forms during WebSocket updates from other players.
- Large wager values can now be typed without the input being reset mid-entry, subject to the normal server-side maximum of the player’s current whole-dollar balance.

## Reset behavior

- Host reset clears player names, scores, wagers, answers, and current question state by default.
- API callers can still pass `keep_players: true` intentionally.
## Network-link and QR patch

- `python main.py` now prints the useful host/admin URL and LAN participant URL instead of relying on Uvicorn's `0.0.0.0` binding message.
- The server still binds to `0.0.0.0` internally so other devices on the same Wi-Fi can connect, but the displayed participant address uses the machine's actual LAN IP.
- Added `/join-qr` and `/join-qr.png` for dynamic participant QR generation.
- Updated the admin screen to show local admin links, participant join links, copy buttons, QR previews, and a large QR link.
- Added `qrcode[pil]` to requirements.

## Admin-selectable question packs and controlled reconnects

- Added admin-side question pack selection.
- Added `config/question_packs/` support for descriptively named JSON packs.
- Kept backward compatibility with `config/questions.json` and `config/questions-kidwind.json`.
- Added optional question-pack metadata support using `{ "name": "...", "description": "...", "questions": [...] }`.
- Loading a new pack resets the active game and saves the selection to `config/game_settings.json`.
- Added name-based student reconnect requests.
- Duplicate name joins now create a pending reconnect request instead of immediately rejecting the student.
- Added host approve/deny controls for reconnects.
- Added student waiting page that redirects only after host approval.
- Added host leaderboard connection status so the admin can see whether a seat is online or disconnected.

## Power-Up Shop Patch

Added a configurable power-up system.

### New student features
- Students can buy power-ups from a host-controlled shop using their current bank.
- Purchased power-ups persist in the student's inventory until used.
- Supported power-ups:
  - Shield: if wrong, lose only half the wager.
  - Double Down: if correct, double the question winnings.
  - Fifty-Fifty: during a choice question, remove two incorrect options.
  - Sneak Peek: during wagering, reveal category, difficulty, and question type before the question opens.
  - Steal: if correct, steal a fixed amount from the top-ranked opponent.

### New admin features
- Admin can open/close the shop only outside the active question flow.
- Shop can open from Lobby, Results Revealed, or Finished.
- Shop cannot open during Wagering, Question Open, or Answers Locked.
- Admin can enable/disable each power-up.
- Admin can edit each power-up price and max-owned limit.
- Admin can edit Steal's fixed steal amount.
- Settings are saved in `config/powerups.json`.

### Scoring updates
- Shield and Double Down are applied during scoring.
- Steal is applied after base scoring and targets the top-ranked opponent from the pre-score leaderboard.
- Fifty-Fifty is player-specific and only changes that student's visible choices.

## QR reliability patch

- Added a QR dependency health check to the host state and `/api/qr-status`.
- Updated `/join-qr.png` to return clearer errors if QR support is missing.
- Updated `start_game.bat` and `start_game.sh` to install/check `requirements.txt` before launch.
- Added admin-screen warning text if QR generation is unavailable on the host computer.
