# AGENTS.md — Hardware Safety Rules

**PUBLIC REPOSITORY.** Keep private hostnames, client names, personal details, and credentials out of the tree and commit messages.

## Critical Hardware Boundary (USB `1038:113a`)

- **Write path is dormant:** The SteelSeries KLC keyboard backlight write path is intentionally disabled behind `/etc/msi-kbd-rgb.disabled` (see [redesign/README.md](redesign/README.md)).
- **NEVER send live USB/HID writes** to `1038:113a` in automated runs, tests, or without explicit operator approval. Repeated failed feature-report transfers can hard-wedge the embedded controller across reboots (requiring AC unplug + physical Battery Reset Hole reset).
- **Do not run legacy scripts:** `set-rgb.sh`, `set-rgb-direct.py`, `99-msi-rgb.rules`, `msi-perkeyrgb.service`, and `archive/hardware_probes/` are retired historical artifacts kept for reference only.

## Safe Offline Verification

Only run the hardware-free test suite under `tests/`:

```bash
python3 -B -m unittest discover -s tests -v
```
