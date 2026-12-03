# Wind Farm Challenge development

Run commands from this app directory with an app-local Python 3.10+ virtual environment. Install `requirements-test.txt` and run `python -m unittest discover -s tests -v`. Launch with `python main.py --local` for development. See testing documentation for live-browser and LAN checks.

Keep game rules in the deterministic engine, transitions in `game.py`, and I/O and role filtering in `main.py`. Use the same server evaluator for drafts, events, voting and final results. Keep the balance tool off the runtime import path. Regenerate factory JSON with `python content/build_factory.py`. Run balance checks after content edits.

Use synthetic fixtures. Keep student identities, recovery codes, host passwords, ledgers, databases, downloads and backups out of Git. Add no outside classroom runtime dependency.
