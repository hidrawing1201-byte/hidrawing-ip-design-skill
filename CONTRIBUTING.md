# Contributing

Keep changes portable and specific to IP-board production. Preserve the user's scope and authorization; do not add automatic paid-provider calls, upload hooks, host configuration edits, private fonts, credentials, personal paths, or copied reference boards.

Use Python 3.10+ and public dependencies. New helpers need `--help`, explicit output paths, useful errors, and meaningful offline tests. User artwork belongs in a private work directory, not this repository. Synthetic examples must be clearly identified and independently redistributable.

Run `python tools/validate_skill.py` and `python -m unittest discover -s tests -p "test_*.py"` before submitting. Inspect actual rendered files after visual changes. Do not call a test fixture a finished design, an integrity check a visual pass, or renamed DOCX a real legacy DOC.

For instructions, keep the main Skill concise and place mode-specific mechanics in linked references. Improve rules from actual failures without turning one project's palette, page count, ornament prohibition or personal preference into a universal template.
