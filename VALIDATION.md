# Validation record

This record distinguishes software validation from physical robot validation.

## Lessons and weighted selection, 2026-11-29

- Imported the exact Lessons-only workbook: **54 indexed lessons, 15 buckets**, with each bucket containing at least three lessons. The stored workbook SHA-256 and import check verify the JSON source.
- Local Windows / Python 3.13: **73 tests passed**, including weighted draws, recovery after peer lessons are heard, shared lessons across buckets, uniform category conflicts, history restoration, invalid history, failed writes, and cancellation/playback failure handling.
- Ruff lint, Ruff formatting, Python compilation, and Git whitespace checks: **passed**.
- Workbook-to-JSON synchronization check: **passed**.
- Simulation preflight and a full text-driven `Hello Market Bot, tell me about strategy` interaction: **passed**. With seed 19, strategy selected LL030 and completed simulated playback and settle.
- The animation boundary unit test uses a fixed clock: CI exposed floating-point cancellation when adding ten seconds to a real uptime and subtracting it again. The test now checks the same choreography boundaries deterministically.
- Physical microphone recognition, speaker playback, servos, and on-Pi history persistence were not exercised in this session. GitHub CI status is recorded separately from these local checks.

## Results from implementation session, 2026-11-23

- Local Windows / Python 3.13.2: **48 tests passed**.
- Ruff lint and formatting checks: **passed**.
- Python compilation of source and utility scripts: **passed**.
- Simulation device preflight: **passed**.
- Complete simulated identity interaction: **passed**.
- Complete simulated ten-second startup, wake acknowledgement, conflicting positioning/pricing request, response playback, and settle/shutdown: **passed**; pricing was selected with seed 11.
- Native Pi hardware/audio/model installation: **not run**. The Pi hostname did not resolve from this session.
- Shell scripts: reviewed; executing the local Git Bash syntax checker was blocked by the Windows sandbox. Validate execution on the Pi.
- GitHub CI: configured, not claimed as remotely executed.

## Software scope

- Python tests: category/identity routing, whole-phrase wake parsing, conflict selection, invalid data/configuration, startup timing/parallel windows, bounded talking gestures, wake angles, eye raster, microphone channel extraction, capture flushing, stable ALSA identities, chunked OLED writes, cleanup after I2C errors, silence/max-utterance timeouts, and session playback ordering.
- Static checks: Ruff lint/format and Python compilation.
- Simulation: preflight and a complete text-driven wake/identity or topic response with hardware disabled.
- GitHub CI configuration: Python 3.11/3.13 software checks; separate Linux x86_64 Vosk import check.

## Physical checks still required

- Run setup/doctor on the actual Pi 3 / Debian Trixie / Python 3.13 ARM64 installation.
- Check each installed joint's neutral, inversion, pulse endpoints, and soft limits.
- Observe the ten-second startup; verify head and arms occupy their respective five-second windows while both eyes blink.
- Verify HAT capture at the intended voice distance; check wake false positives and missed detections in the intended environment.
- Confirm both arms physically reach the intended acknowledgement pose without binding.
- Confirm both eyes, head, and arms animate while the actual speaker is playing, then settle afterward.
- Verify category matches/conflicts, identity answer, unknown topics, silence timeout, and a new wake requirement after each answer.
- Reboot with the service enabled and Wi-Fi unavailable; verify normal operation, service logs, restart behavior, and shutdown/release.

Successful register writes or simulated animation do not establish physical movement or smoothness. Native package installation/import is not yet validated on the Pi by this session.
