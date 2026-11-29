# Voice review: c8fa6fa

Reviewed 2026-11-29. Baseline: `c8fa6fa9e1231df3dbf79b2ec36093698700c60e`.

The commit is a sensible architectural improvement: offline neural synthesis, cached answer playback, and a vocabulary drawn from the actual lesson bank. It does not yet establish reliable human recognition or natural answer delivery on the Pi 3. Source inspection and deterministic text-routing checks can establish command coverage; they cannot substitute for microphone trials or listening.

## Recognition findings

| Finding at the reviewed commit | Effect | Change in this review |
| --- | --- | --- |
| Bare `marketing` and `value` are absent from the aliases. | Those category names fall back even with a perfect transcript. | Added both to the catalog and importer defaults. |
| `price strategy` matches pricing and the shorter `strategy` alias. | The correct transcript randomly selects either bucket. This is the one ambiguous alias among the original 84 category aliases. | Ignore a shorter match contained entirely inside a longer match. Independent mentions such as `pricing and positioning` retain existing random bucket selection. |
| Identity supports only three name/identity questions. | `What do you do?` and `How do I use Market Bot?` fall back. | Added 22 total identity/help triggers and a spoken usage guide. |
| Every alias is multiplied by every question prefix, including full questions. | The grammar contains unnatural forms such as `what is who are you`. | Keep full question/help forms verbatim and apply wrappers to topic aliases. |
| The native smoke test contains only three synthetic utterances. | It offers little coverage of categories, help, or false wake behavior. | Expanded to 34 cases, with per-case transcripts, expected routes, failures, and timing. Actual execution remains to be verified. |

The wake alias `hello market bought`, bounded split-wake handling, decoder resets, capture gating, channel selection, and `[unk]` route are useful. Keeping `cynic` unrelated to positioning is appropriate: the domain grammar should improve decoding rather than silently reinterpret unrelated words.

The constrained Vosk grammar biases recognition; it is not an exact command validator. Vocabulary filtering removes entire phrases containing dictionary-unknown words. It cannot teach new pronunciations, and acronym spelling variants still need a native check. The new synthetic cases deliberately include unsupported speech and plausible false wake examples; failures should be investigated, not hidden by narrowing the cases. Recognition without `[unk]` can force out-of-domain speech toward supported words, so that escape route is retained.

## Spoken delivery findings

Piper's Lessac medium model and sentence-level synthesis are a suitable offline choice to try on this hardware. The implementation supplies whole text with its punctuation to Piper, writes PCM with the model's native WAV format, expands selected course acronyms only for synthesis, and adds 0.20 seconds between returned sentence chunks. Cache keys include engine/version, model/config contents, speech text, speed, and added silence. This avoids reusing old eSpeak output after an upgrade.

These are implementation properties, not a listening score. No real Piper audio was synthesized or auditioned during this review, and no Pi/HAT was connected. Piper's learned sentence timing plus an added fixed pause could still feel too slow or mechanical. `length_scale` changes overall speed, not phrase-specific emphasis; `words_per_minute` does not affect Piper. Do not tune speed or silence globally until listening to representative samples. The 54 reviewed lesson values and memberships are unchanged.

Playback is cached, but first-time synthesis remains synchronous before speaking. A newly edited or uncached answer can therefore leave a noticeable quiet gap on the Pi 3. Run setup/precache after edits. The wake gesture lasts 1.2 seconds; recognition is paused during that gesture, playback, and settling. The guide tells users to wait for the gesture or put wake and question in the same utterance. A question begun in the gap can be lost. There is no interruption/barge-in during an answer. Talking animation is not synchronized to speech syllables, which can affect the perceived performance independently of voice quality.

The new guide is 99 words with the default configuration. Category names come from live category IDs, spoken with spaces, in groups of five. At roughly 150 words/minute it would take about 40 seconds, but the real duration must be measured from Piper output. This length fulfills the category walkthrough; it is intentionally longer than a lesson. `scripts/test_voice.py --guide` plays that exact configured guide, and `--lesson` selects real lesson text for listening.

## Verification and next measurements

Initial verification against an isolated snapshot passed 129 tests, with the workbook unavailable then. Following implementation and review by three Luna agents, the combined local Windows/Python 3.13 workspace passes **175 tests**, including the restored source workbook consistency check. Lint, full formatting checks, simulation preflight, and a complete simulated introduction interaction passed. All 54 lesson values and memberships remain synchronized with the workbook. The concurrent motor/eye work now uses waveform-derived speech cues; the choreography observations above describe the reviewed baseline commit.

The delegated delivery fix validates complete cached WAV payloads with bounded 64 KiB reads, rejecting truncated speech even when its header is intact. Invalid cached audio is regenerated. Guide precaching includes the configured wake phrase and all unique lesson answers, and synthetic smoke cases use the configured wake phrase/alias. Recognition regressions cover category wrappers, identity questions, split wake boundaries, dictionary filtering, and the unknown-word route.

Piper, Vosk, and model weights are unavailable locally; the expanded native smoke suite has not been run here. Results from a future CI run must be recorded separately. The CI speech job exports the introduction and four representative lesson WAVs, with text, spoken expansions, duration, and preparation/cache timing in a `voice-review-samples` artifact for listening. The workflow has not been published or executed remotely by this delegated implementation. No acoustic accuracy or perceived naturalness score is claimed.

Before calling recognition reliable, use at least three speakers at the intended tabletop distance and repeat each of the 15 category questions five times, testing both a continuous wake/question and the two-step gesture interaction. Include every help trigger, normal background speech, similar non-wake phrases, unsupported topics, and intentional pauses after `hello`. Record wake hit/miss, false wake count, correct category/help/fallback, and time from end of question to playback. Report accuracy by category and speaker; do not convert text-routing results or synthetic speech into human accuracy claims.

For delivery, audition LL020 (formula), LL022 (five Cs), LL027 (question), LL046 (ADPLAN), and the introduction. Listen through the robot speaker at normal volume and distance. Score intelligibility, phrase stress, sentence gaps, pace, and overall naturalness on a consistent 1-5 scale. Compare the current settings with a small single-variable change only when a particular defect is audible. Report uncached synthesis latency separately from cached playback latency.

Primary implementation references: [Vosk adaptation](https://alphacephei.com/vosk/adaptation) and [Piper 1.8.0 synthesis implementation](https://github.com/OHF-Voice/piper1-gpl/blob/v1.8.0/src/piper/voice.py).
