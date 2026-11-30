# Validation record

This record distinguishes software validation from physical robot validation.

## Cold-boot playback volume, 2026-11-30

- User-provided mixer snapshots show quiet PCM at 80/127 (63%, -23.5 dB), versus loud PCM at 127/127 (100%, 0 dB). Restarting the service restores loud playback, which remains loud after Ethernet is disconnected. The process that changes PCM during boot has not been identified.
- Speech now reapplies the configured PCM level immediately before every playback as well as at initialization. The mixer command completes before the player launches and before the animation callback. A mixer failure prevents playback, and cancellation is checked again after the mixer operation.
- Regression tests simulate external mixer resets between responses at configured levels of both 100% and 65%, and verify that failed mixer configuration prevents player launch. Local suite: **202 tests passed**; Ruff lint and formatting checks passed for the changed Python files. On-device cold-boot verification remains pending installation on the Pi.

## Tested travel speeds and expressive arm motion, 2026-11-30

- Main animation now uses finite moves with brief cosine velocity ramps between held targets. Cruise settings are 400 commanded degrees/second for the head and 150 for both arms. Short moves and endpoint ramps can be slower; these are command rates, not measured shaft speeds.
- Default arm limits are 45–135 commanded degrees with talking amplitude 45. Idle arm gestures recur indefinitely; continuous speech schedules multiple gestures per phrase with mostly single-arm and two-arm choices. Phrase pauses return the commanded pose to neutral, and question listening keeps arms quiet.
- Three seeded 60-second simulations produced 12–13 idle arm gestures and 44–46 during continuous speech. Tests also exercise idle after an hour, startup-to-idle transition, mode changes, calibrated bounds, speed/acceleration bounds, and continued servo output between gestures.
- `scripts/setup_motion.py` validates and backs up the original Pi configuration, applies the travel settings and arm envelope, retains narrower calibrated limits, and preserves pulse calibration, channel assignments, inversion, neutral, and audio settings. Invalid resulting neutral/wake poses leave the original file intact.
- `scripts/servo_pose.py` supports explicit speed, starting angle, short ramps, repeated cycles without controller reinitialization, powered final hold, and optional decreasing-angle braking. The Pi tests reported more head wobble toward decreasing angles; extending the braking ramp did not improve it. That hardware issue and cold-boot service behavior remain unresolved.
- Local Windows / Python 3.13: **199 tests passed**. Ruff checks for changed files, formatting, and whitespace checks passed. The offline update package passed extraction, old-config migration, backup/audio preservation, simulation preflight, and a complete simulated interaction. Native physical smoothness and acoustic quality are not established by those checks.

## Delegated voice implementation, 2026-11-29

- Three Luna agents reviewed recognition grammar and wake handling, spoken response delivery, and the introduction/category guide. The guide accepts 22 identity/help phrases and includes all 15 live categories with the configured wake phrase.
- Added exact category aliases and specific-phrase routing so bare marketing/value work and price strategy consistently selects pricing. Added regression coverage for category wrappers, complete identity questions, every default wake split boundary, dictionary filtering, and the unknown-word route.
- Cached speech validation now reads PCM in bounded chunks and rejects a truncated payload even when its WAV header remains readable; invalid cached speech is regenerated. Setup precaches the rendered guide, fallback, and unique lesson answers. Synthetic speech cases use the configured wake phrase and alias.
- Final combined local Windows/Python 3.13 suite: **175 tests passed**, including the restored source workbook consistency check. Ruff lint and full formatting checks passed. All 54 lesson values and memberships remain synchronized with the workbook. A complete simulated introduction interaction and simulation preflight passed.
- The 34-case native speech smoke suite and five exported answer samples remain unexecuted locally: Piper/Vosk models and physical Pi microphone/speaker validation were unavailable. No measured acoustic accuracy, cadence, or perceived naturalness is claimed. GitHub publication was not retried during this delegated implementation.

## Conversational motor choreography, 2026-11-29

- Replaced independent alternating motor tracks with sparse, nonoverlapping phrase-timed head and arm gestures, quintic out/hold/return segments, and quiet listening head attention. Channels remain head 0 and arms 1/2.
- Added bounded-chunk WAV phrase analysis with near-silence filtering, a 200 ms quiet-gap boundary, and invalidation of cached timing when the WAV changes. Playback callbacks start motor and eye cue clocks after player launch; audible onset remains approximate.
- Added persistent per-joint commanded speed/acceleration limits and delayed-frame protection. Startup, wake, and settle completion wait for commanded neutral convergence. A completed old mode cannot signal a newly selected mode, and eye-only deadlines do not advance the motor command state.
- Integrated with the eye-expression and voice updates present in this workspace, preserving calibrated pulse limits, channel mapping, and 50 Hz PWM. Local configurations inherit optional motion-limit defaults without being overwritten.
- Local Windows / Python 3.13: **170 tests passed** across the combined workspace, including speech timing, motion limits, mode transitions, cancellation, and session ordering. Ruff lint, formatting checks for motor-owned files, and Python compilation passed. Simulation preflight and a complete strategy response passed.
- A seeded 30-second, six-phrase trajectory scheduled six gestures. Peak sampled command speeds were approximately 30 degrees/second for the head and 45/51 for the arms, below the configured 100-degree/second ceiling. This is a software trace, not a physical measurement.
- No real Pi, microphone, speaker, servo shaft motion, audible motor noise, or physical timing was exercised. The restored source workbook matches the repository asset and passes the existing catalog synchronization test. Remote GitHub CI was not run as part of this change.

## Eye expressions and OLED timing, 2026-11-29

- Added persistent, seeded eye behavior for idle, wake acknowledgement, listening, answer preparation, talking, and settling. Mode changes preserve blink timing and ease gaze and eyelid expressions; side glances return to center after a short fixation.
- Cached mono PCM16 speech provides bounded-memory pause and energy cues, keyed to the playback launch clock. These are acoustic cues, not word or semantic alignment. No microphone audio is saved.
- Eye targets have independent 20 Hz deadlines while servo targets retain their 50 Hz deadlines. OLED updates send dirty page/column spans in at most 32-byte data chunks and interleave matching transfers across separate display addresses. No bus-speed or wiring change is required.
- Deterministic software tests cover expression continuity, persistent/full blink closure, gaze bounds and return, independent deadlines, cached WAV cues, conversation ordering, exact emulated OLED contents, changed-region transfers, and pending-frame coalescing/reversion.
- Text-driven simulated positioning interaction: passed through wake, thinking, playback, settling, and cleanup. Focused integration tests: **33 passed**. Lint, formatting, and whitespace checks: passed.
- An emulated small gaze change transferred 72 image-data bytes across two displays, versus 1,024 bytes for two full frames. Estimated wire time including commands was 32.4 ms at 100 kHz; this is a calculated example, not measured Pi throughput.
- The source workbook was restored before publication. The final combined workspace passed **175 tests**, including workbook synchronization; lint, formatting, and whitespace checks also passed.
- Actual OLED frame rate, blink appearance, paired-eye timing, and Pi 3 workload still require on-device observation. Software deadlines and emulated transfers are not physical performance measurements.

## Neural voice and domain recognition, 2026-11-29

- Replaced default eSpeak synthesis with Piper 1.8.0 / Lessac medium, sentence pauses, acronym pronunciation, voice-aware cached WAVs, and an upgrade/precache script.
- Added the observed "hello market bought" alias, bounded split-wake handling, separate domain grammars generated from live response aliases, dictionary filtering, and the positioning alias "position".
- Local Windows / Python 3.13: **93 tests passed**, including cache invalidation, sentence spacing, failed synthesis cleanup, wake alias/split handling, decoder phase selection, and preservation of local configuration during migration.
- Local lint, formatting, compilation, workbook synchronization, and Git whitespace checks: **passed**.
- Native Windows dependency validation was blocked by automatic approval review after an unrelated Visual Studio telemetry endpoint was attempted. That endpoint was not retried. Local unit tests use isolated speech fakes; they are not evidence of native audio quality.
- A Linux CI integration check uses actual Piper/Vosk models and synthesized audio to exercise wake parsing and topic routing. Its result must be inspected separately. Real HAT microphone accuracy, perceived voice quality, and Pi 3 latency remain on-device checks.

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
