# Automatic Speaker Discovery & Transcript Quality Design

Date: 2026-12-15
Status: Design & Verification Plan

---

## 1. Context & Problem Statement

During initial BSWA Podcast (`bp`) validation across 4,298 indexed episodes and a 3-talk transcription batch (`pb28169834`, `pb16798506`, `pb29109822`), four concrete gaps surfaced:

1. **Static Teacher Allowlist Bottleneck (`deeper_dhamma/catalog.py`)**:
   - `KNOWN_TEACHERS` (94 regex entries) only matched pre-curated monastics and recurring lay teachers.
   - Any unlisted monastic with an explicit title in the episode title or filename (e.g., *Ajahn Cattamalo*, *Sayalay Sabbamitta*, *Venerable Akincana*, *Venerable Thubten Drolma*, *Bhikkhu Bodhi*, *Rev. Sr. Visuddha*) fell through to `unknown_teacher`, forcing `inspect_unknown_audio()` to enroll them as `unknown_N` for manual post-hoc `--identify` renaming.
   - Lay guest talks structured cleanly in RSS titles (`Title | Guest Name | Date` or `Guest Speaker ...`) offered no automated identification hint in `--list-unknowns`.
   - `NON_ENGLISH_PATTERNS` lacked `Indonesian`, allowing `(in Indonesian Language)` (`pb24754780`) to pass `is_english_talk()`.

2. **Long Single-Turn Wall of Text (`deeper_dhamma/aligner.py`)**:
   - `_merge_consecutive_turns()` previously broke same-speaker segments only on pauses `> 2.0s` (`merge_gap_sec`).
   - Tightly edited or continuous studio talks such as `pb28169834` collapsed into **1 single turn of 13,967 characters (2,728 words, 1,060.7s)**, and `pb29109822` had turns up to **272.0s (3,338 chars)**.

3. **Whisper Monastic-Name Phonetic Slip (`deeper_dhamma/postprocess.py`)**:
   - `pb28169834` turn 0 transcribed *"Ajahn Brahm of Amso"* instead of *"Ajahn Brahmavamso"*.

4. **Punctuation Continuity on Analog Cassette Audio (`deeper_dhamma/prompt_policy.py`)**:
   - On 1992 cassette episode `pb16798506`, 7 of 36 turns lacked sentence-ending punctuation (`.?!`). Hypothesis: bare unpunctuated keyword prompts (`frame_as_prose=False`) may encourage unpunctuated decoding on mid-sentence cassette openings. This will be evaluated via controlled A/B testing before changing defaults.

---

## 2. Two-Tier Automatic Speaker Discovery Architecture

```text
+-------------------------------------------------------------------+
|                   Episode Title / Audio Filename                  |
+-------------------------------------------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  KNOWN_TEACHERS (94+ curated entries + spelling/diacritic forms)  |
+-------------------------------------------------------------------+
          | Match                                 | No Match
          v                                       v
+--------------------+     +----------------------------------------+
| Resolved Canonical |     | Tier 1: extract_dynamic_monastic_...() |
| Monastic / Teacher |     |  - Honorific prefixes: Ajahn, Ayya,    |
+--------------------+     |    Bhante, Bhikkhu, Bhikkhuni, Ven.,   |
                           |    Sayalay, Rev. Sr.                   |
                           |  - Delimiter-bounded chunks, topic &   |
                           |    historical-figure stoplists         |
                           +----------------------------------------+
                                 | Match                    | No Match
                                 v                          v
                       +--------------------+     +-----------------+
                       | Auto-Enrolled New  |     | unknown_teacher |
                       | Monastic + Voicepr |     +-----------------+
                       +--------------------+               |
                                                            v
+-------------------------------------------------------------------+
| Audio Inspection / Transcription -> Enrolls Coherent `unknown_N`  |
+-------------------------------------------------------------------+
                                                            |
                                                            v
+-------------------------------------------------------------------+
| Tier 2: suggest_speaker_from_title(episodes.title) in             |
| `voiceprints --list-unknowns` (read-only suggestion + exact CLI   |
| `--identify` command; never pollutes public Teacher filter list)  |
+-------------------------------------------------------------------+
```

### Tier 1: Automatic Monastic Honorific Extraction (`catalog.py`)
- Runs automatically as a deterministic fallback after `KNOWN_TEACHERS` inside `identify_all_teachers()` and `identify_primary_teacher()`.
- Split input on structural delimiters `[|:\(\)\[\],;"“”]` and spaced hyphens `\s+-\s+` so topic phrases cannot bleed across boundaries into a monastic name.
- Captures longest-matching honorific (`Rev. Sr.`, `Venerable`/`Ven.`, `Bhikkhuni`, `Bhikkhu`, `Bhante`, `Sayalay`, `Ajahn`, `Ayya`) + 1 word (or 2 words when the first name is in the 2-word Tibetan/Chinese/Western monastic set or when the entire delimiter chunk is solely `<Honorific> <First> <Second>`).
- Guards against false positives via:
  - `_DYNAMIC_MONASTIC_STOPWORDS`: `day`, `ordination`, `sangha`, `monastery`, `patimokkha`, `precepts`, `vinaya`, `message`, `story`, dates/months, series terms, etc.
  - `_HISTORICAL_MONASTIC_SLUGS`: `ajahn_chah`, `venerable_sariputta`, `venerable_ananda`, `venerable_moggallana`, `venerable_mahakassapa`, `venerable_anuruddha`, `venerable_rahula`, `venerable_upali`, `venerable_punnaji`, `venerable_angulimala`, etc.
  - Deduplication against matched `KNOWN_TEACHERS` name tails so `ayya_tathaaloka` never produces a duplicate `ayya_tathaloka`.
- Because `CATALOG_DISCOVERY_VERSION` is folded into `compute_known_teachers_signature()` in `deeper_dhamma/voiceprints.py`, `ensure_voiceprints_ready()` automatically runs an incremental `bootstrap_voiceprints()` pass for newly discovered monastics during `transcribe` or `voiceprints`.

### Tier 2: Pipe-Title Lay-Guest Suggestion (`catalog.py` & `cli.py`)
- `suggest_speaker_from_title(title)` inspects structured `episodes.title` patterns (`Guest Speaker <Name>`, `Interview with <Name>`, or `|`-delimited slots excluding dates, groups/venues, questions, and topic nouns).
- Surfaces non-destructive `suggested: <Name>` hints and copy-paste `--identify` commands inside `python main.py voiceprints --list-unknowns` while keeping noisy/unverified lay guest names out of the public website Teacher filter.

---

## 3. Transcript Readability & Quality Upgrades

1. **Sentence-Boundary Paragraph Splitting (`deeper_dhamma/aligner.py`)**:
   - `_merge_consecutive_turns()` splits same-speaker turns without dropping any words or altering word-level timings when any of the following holds:
     - `cur_text` ends in `.`, `?`, or `!` and accumulated turn duration `>= 90.0s`;
     - `cur_text` ends in `.`, `?`, or `!`, accumulated duration `>= 60.0s`, and inter-segment gap `>= 0.9s`;
     - hard ceiling `cur_dur >= 150.0s` (safety bound for unpunctuated stretches).

2. **Phonetic Collocation Cleanup (`deeper_dhamma/postprocess.py`)**:
   - Added `COLLOCATION_RULES` entry normalizing `\bajahn\s+brahm\s+of\s+amso\b` -> `"Ajahn Brahmavamso"`.

3. **Prompt Punctuation A/B Evaluation (`deeper_dhamma/prompt_policy.py`)**:
   - Evaluate `frame_as_prose=True` vs `frame_as_prose=False` on full `pb16798506` and first 600s of `pb29109822` before altering production defaults.
   - Decision criterion: only flip `frame_as_prose=True` if zero-punctuation segment count and longest unpunctuated char span clearly drop on `pb16798506` without losing > 2% words or regressing punctuation on `pb29109822`.

---

## 4. Measurable Verification Gates

| Metric | Baseline (Before) | Target (After) |
|---|---|---|
| Full-catalog `unknown_teacher` titles (`7,547` eps) | `149` titles | Large reduction via Tier 1, `0` false positives |
| `pb24754780` (`Indonesian Language`) `is_english_talk` | `True` | `False` |
| `pb28169834` turn count & max turn length | `1` turn, `13,967` chars (`1060.7s`) | Multiple ~90s paragraph turns, `< 2,500` chars max, `0` lost words |
| `pb28169834` *"Ajahn Brahm of Amso"* occurrence | Present in turn 0 | `0` (`Ajahn Brahmavamso` normalized) |
| `pb29109822` max turn duration | `272.0s` (`3,338` chars) | Bounded near `<= 150s` |
| `voiceprints --list-unknowns` | Raw slugs + titles only | Actionable `suggested:` + `--identify` hints on lay guests |
| `PRAGMA foreign_key_check` & unit suite | Clean | `[]` and 100% passing pytest suite |

---

## 5. A/B Prompt Punctuation Experiment & Live Verification Results

*(To be recorded upon completion of Phase B5 & Phase C verification.)*
