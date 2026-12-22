# Data loaders

One-off scripts used to load and tidy data (item master, places, NIDHI
star hotels, FPO leads, supplier leads). Copies of the working versions in
`artifacts/` (which git ignores), kept here so the code is backed up.

Run from `services/api`:

    PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe ../../tools/data-loaders/<script>.py

Not here on purpose: the data files these scripts read and write, and two
scripts that have people's contact details typed into them
(`fpo/fpo_people.py`, `suppliers/load_website_suppliers.py`).
