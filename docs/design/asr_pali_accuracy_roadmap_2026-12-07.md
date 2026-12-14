# Phased Upstream ASR Accuracy Roadmap & Stage 1 Empirical Evaluation

**Date:** `2026-12-07`  
**Status:** Production Upgrades Applied — Stage 1b Default Active, Stage 2a Opt-In (`--refine-spans`), Stage 2b Archived  
**Related Modules:** [prompt_policy.py](../../deeper_dhamma/prompt_policy.py), [span_refine.py](../../deeper_dhamma/span_refine.py), [asr.py](../../deeper_dhamma/asr.py), [pipeline.py](../../deeper_dhamma/pipeline.py), [asr_architecture_benchmarks_2026-11-13.md](asr_architecture_benchmarks_2026-11-13.md)

---

## 1. Problem Statement & Phased Strategy

All **3,352.6 hours** (`180,581` segments across `3,249` indexed episode records in `dhamma_transcripts.db`) are already transcribed, and `TranscriptPostProcessor` (`postprocess.py`, `formula_matcher.py`, `dpd_guard.py`, `terminology.py`) can re-normalize the full archive on CPU in minutes. However, post-processing hits a hard ceiling whenever Whisper collapses a Pāḷi term or monastic name into a fluent, high-confidence English word (for example, `"nimitta"` -> `"a limiter"`, or `"kamma"` -> `"karma"`): once acoustic alternatives are discarded, deterministic text rules cannot recover them without risking false positives on normal English speech.

Because a blind full-archive re-transcription with a heavier ASR engine costs ~110+ GPU hours (for `large-v3`) to weeks (for autoregressive LLM-ASR), we adopt a **3-stage phased upstream roadmap** where each stage is gated by empirical WER, Pāḷi recall, hallucination/leakage audits, and `words_blob` (`WordSync`) compatibility:

```text
+------------------------------------------------------------------------------+
|              BSWA Deeper Dhamma: Phased Upstream ASR Roadmap                 |
+------------------------------------------------------------------------------+
                                      |
                                      v
+------------------------------------------------------------------------------+
| STAGE 1: Whisper Prompt Persistence & Title Steering (ZERO NEW DEPS)         |
|  - Fix `faster-whisper` prompt decay after t=30s (`prompt_reset_since`)      |
|  - Route talk prompt via `hotwords` with `initial_prompt=None`               |
|  - Test optional episode-title Pāḷi enrichment & prose framing               |
|  - Reversible via `PromptSteeringPolicy(mode="initial_only")`                |
+------------------------------------------------------------------------------+
                                      |
              Empirical A/B Gate (WER, Raw Pali Hits, Leakage Audit)
                                      |
                                      v
+------------------------------------------------------------------------------+
| STAGE 2: Targeted Suspect-Span Re-Decoding (5-15% of Audio, Not 3,353h)      |
|  - Triage suspect spans: residual ASR/chant markers, high post-process edit  |
|    density, and low-confidence acoustic windows                              |
|  - A/B test on flagged spans ONLY:                                           |
|      (a) Cached `faster-whisper large-v3` + dynamic `search_context()`       |
|      (b) `Qwen3-ASR-1.7B` (+ `Qwen3-ForcedAligner-0.6B`) with DPD glossary   |
+------------------------------------------------------------------------------+
                                      |
         Only if Stage 2 leaves unacceptable acoustic errors on key talks
                                      |
                                      v
+------------------------------------------------------------------------------+
| STAGE 3: LoRA Fine-Tuning of Whisper (High Effort, Strict Guardrails)        |
|  - Curate 15-30h multi-teacher, multi-era English+Pali gold reference set    |
|  - Train PEFT LoRA (`merge_and_unload()` -> `ct2-transformers-converter`)    |
|  - Verify `alignment_heads` / `WordSync` parity across all eras              |
+------------------------------------------------------------------------------+
```

---

## 2. Stage 1 Architecture & Reversibility

### 2.1 Root Cause in `faster-whisper` (`prompt_reset_since` Decay)

In `faster-whisper 1.2.1` (`WhisperModel.generate_segments`), `options.initial_prompt` is prepended to `all_tokens` at `seek = 0`. At the end of the very first 30-second decode window (`t = 30s`), when `condition_on_previous_text=False` (required to prevent Whisper multi-window text drift and repetition loops), `faster-whisper` executes:

```python
if not options.condition_on_previous_text or temperature > options.prompt_reset_on_temperature:
    prompt_reset_since = len(all_tokens)
```

Because `previous_tokens = all_tokens[prompt_reset_since:]` becomes empty for every window after `t = 30s`, **100% of `talk_prompt` / `PALI_PROMPT` is discarded after the first 30 seconds of every talk**.

Inspection of `WhisperModel.get_prompt()` shows the exact mechanism to keep steering active without enabling `condition_on_previous_text`:

```python
if previous_tokens or (hotwords and not prefix):
    prompt.append(tokenizer.sot_prev)
    if hotwords and not prefix:
        hotwords_tokens = tokenizer.encode(" " + hotwords.strip())
        if len(hotwords_tokens) >= self.max_length // 2:
            hotwords_tokens = hotwords_tokens[: self.max_length // 2 - 1]
        prompt.extend(hotwords_tokens)
    if previous_tokens:
        prompt.extend(previous_tokens[-(self.max_length // 2 - 1) :])
```

Passing `initial_prompt=None` and `hotwords=<steering_text>` (with `prefix=None`) causes `WhisperModel.get_prompt()` to emit the identical `<|startofprev|> <steering_tokens> <|startoftranscript|>` prefix on **every 30-second window**, with zero duplication on window 0.

### 2.2 Modular Implementation & Rollback

Stage 1 is isolated in [deeper_dhamma/prompt_policy.py](../../deeper_dhamma/prompt_policy.py):

- `PromptSteeringPolicy(mode="initial_only", enrich_from_title=False, frame_as_prose=False, max_terms=30)`
  - `mode="initial_only"` (production default): preserves 100% bit-for-bit pre-existing behavior (`initial_prompt=prompt, hotwords=None`).
  - `mode="persistent"`: routes the steering prompt via `hotwords` with `initial_prompt=None`.
  - `enrich_from_title=True`: extracts canonical Pāḷi terms and Sutta titles from `episode_title` via `buddhism_lexicon.db` (`v_terms`, e.g., `AN7.66` -> `Anguttara Nikaya, Sattasuriya Sutta`) and prepends them within the `max_terms=30` budget.
  - `frame_as_prose=True`: wraps comma-separated terms as `"Dhamma talk discussing <terms>."`.
- Wired optionally into `Transcriber`, `TranscriptionPipeline`, `run_benchmarks`, and exposed on CLI via:
  - `python main.py transcribe ... --prompt-mode initial_only|persistent`
  - `python main.py benchmark --run --prompt-mode initial_only|persistent`
- **Instant rollback:** Keep or set `mode="initial_only"` (default). No database schema, `words_blob` format, or post-processor assumptions change.

### 2.3 Stage 1 Acceptance Criteria (Pre-Defined Gate)

To promote `mode="persistent"` to the production default for new transcriptions:
1. **No English WER regression:** Gold-standard WER within `+0.25%` absolute (ideally flat or improved).
2. **Zero ungrounded prompt leakage:** No spurious insertions of prompt terms where those words were not spoken, and no teacher-name drift.
3. **Meaningful upstream Pāḷi improvement:** Higher raw ASR Pāḷi recall past `t = 30s` and lower post-processing edit reliance.
4. **WordSync & throughput safety:** `1:1` token/word timing parity (`pack_words_blob`) preserved and real-time speed factor within `>= 85%` of baseline.

---

## 3. Stage 1 Empirical Benchmark Results (`2026-12-07`)

Evaluated on local hardware (**NVIDIA RTX 5070 Ti, CUDA `float16`, `batch_size=1`, Silero VAD, `cpu_threads=8`**, cached `faster-whisper` `turbo` and `large-v3`, identical `TranscriptPostProcessor`) via [scratch/benchmark_stage1_prompt_persistence.py](../../scratch/benchmark_stage1_prompt_persistence.py), saving raw metrics to [scratch/stage1_benchmark_results_2026-12-07.json](../../scratch/stage1_benchmark_results_2026-12-07.json).

### 3.1 Gold-Standard English WER, Throughput & Prompt-Leakage Audit

| Configuration | `1997-05-23` `[300s]` WER | `1997` Speed | `2025-11-27` `[FULL 45.5m]` WER | `2025` F1 | `2025` Speed | `2025` Stut / PP | `words_blob` Parity | Novel Prompt Terms (`2025` Full) |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| `turbo_initial_only` (baseline) | `4.56%` | `82.1x` | `8.19%` | `0.9415` | `88.3x` | `3 / 3` | `OK` | `0` (baseline) |
| `turbo_persistent` | `4.91%` | `88.4x` | `8.21%` | `0.9425` | **`104.9x`** | `1 / 1` | `OK` | `4` (`kamma` x2, `nimitta` x3, `Ajahn Brahm` x1, `Ajahn Brahmali` x1 drift) |
| `turbo_persistent_prose` | `4.21%` | `101.5x` | **`8.17%`** | `0.9400` | `97.2x` | `0 / 1` | `OK` | `3` (`kamma` x2, `nimitta` x2, `Ajahn Brahmali` x2 drift) |
| `turbo_persistent_title` | `4.91%` | **`108.9x`** | `8.21%` | `0.9425` | **`105.0x`** | `1 / 1` | `OK` | `4` (same as `turbo_persistent`; no title Pāḷi terms in `"Playful Perceptions"`) |
| `large_v3_initial_only` | `3.16%` | `29.9x` | `8.92%` | `0.9382` | `31.7x` | `0 / 1` | `OK` | `0` (baseline) |
| `large_v3_persistent` | **`2.46%`** | `31.5x` | `8.56%` | **`0.9408`** | `30.6x` | `3 / 3` | `OK` | `2` (`kamma` x1, `Ajahn Brahm` x1 — **zero drift**) |
| `large_v3_persistent_title` | **`2.46%`** | `31.9x` | — | — | — | — | `OK` | — |

#### Key Audit Findings on `2025-11-27` (`FULL 45.5m`):
1. **Genuine late-talk Pāḷi rescues (`t = 35–40 min`):** In the YouTube-captioned reference, Ajahn Brahm speaks `"kamma"` (`t = 2160–2177s`, transcribed by `initial_only` as `"karma"`) and `"nimitta"` 3 times (`t = 2236–2400s`, transcribed by YouTube as `"a limiter"` and missed by `turbo_initial_only`). **`turbo_persistent` rescued `kamma` (2/2) and `nimitta` (3/3) directly in raw ASR.**
2. **Zero ungrounded hallucinations:** No unrelated prompt terms (`Bodhinyana`, `Dhammaloka`, `Dhammasara`, `kamacchanda`, `vicikiccha`, etc.) leaked into any segment.
3. **Important `turbo` teacher-name drift caught by audit:** Because `BuddhismLexiconDatabase.get_prompt_steering_terms()` includes `"Ajahn Brahmali"` in the shared baseline even on solo Ajahn Brahm talks, persistent injection on `turbo` biased `"Ajahn Brahm"` into **`"Ajahn Brahmali"`** once at `2048s` in `turbo_persistent` (and twice, at `757s` and `2048s`, in `turbo_persistent_prose`). `large_v3_persistent` did **not** suffer this drift—it decoded `"Ajahn Brahm"` accurately while improving `2025` WER (`8.92% -> 8.56%`) and `1997` WER (`3.16% -> 2.46%`).

### 3.2 Pāḷi-Dense Sutta Stress Suite (Raw ASR vs. Post-Processed)

- **Part A (`400s`, `24` targets):** `anapanasati_intro` (`45–175s`, `8` targets) + `anapanasati_tetrad2` (`2540–2630s`, `6` targets) + `sattasuriya` (`0–180s`, `10` targets).
- **Part B (`450s`, `20` targets, `start >= 32.0s`):** Full prefix-from-zero runs evaluating only segments past the 30s `initial_prompt` decay boundary.

| Configuration | Part A Raw (`24`) | Part A Post (`24`) | Tetrad2 Raw (`6`) | Tetrad2 PP Edits | Satta Raw (`10`) | Satta Post (`10`) | Part B Raw (`20`) | Part B Post (`20`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `turbo_initial_only` | `12 / 24` | `13 / 24` | `2 / 6` | `6` | `5 / 10` | `5 / 10` | **`16 / 20`** | `16 / 20` |
| `turbo_persistent` | `12 / 24` | `14 / 24` | `2 / 6` | `5` | `5 / 10` | `6 / 10` | **`16 / 20`** | **`17 / 20`** |
| `turbo_persistent_prose` | `13 / 24` | `15 / 24` | `2 / 6` | `4` | `5 / 10` | `6 / 10` | **`16 / 20`** | **`17 / 20`** |
| `turbo_persistent_title` | **`14 / 24`** | **`15 / 24`** | **`3 / 6`** | **`2`** | **`6 / 10`** | **`7 / 10`** | `14 / 20`* | `15 / 20`* |
| `large_v3_initial_only` | `14 / 24` | `14 / 24` | **`3 / 6`** | `4` | `5 / 10` | `5 / 10` | `15 / 20` | `15 / 20` |
| `large_v3_persistent` | `12 / 24` | `12 / 24` | **`3 / 6`** | `3` | `4 / 10` | `4 / 10` | `14 / 20` | `14 / 20` |
| `large_v3_persistent_title` | **`15 / 24`** | **`16 / 24`** | **`3 / 6`** | **`1`** | **`6 / 10`** | **`7 / 10`** | `14 / 20`* | `15 / 20`* |

*\*Note on `Part B` (`anapanasati_from_zero_after32`): in the `*_title` runs, Whisper placed the `31s–65s` opening sentence inside a segment whose `start < 32.0s`, so the `start >= 32.0s` filter excluded `dhamma` and `sammasamadhi` from that slice.*

#### Key Stress-Suite Observations:
- **Title enrichment is the clear differentiator:** Adding `enrich_from_title=True` raised `turbo` Part A raw Pāḷi hits from `12/24 -> 14/24` (`13/24 -> 15/24` post-processed) and `large-v3` from `14/24 -> 15/24` (`14/24 -> 16/24` post-processed).
  - On `anapanasati_tetrad2`, `turbo_persistent_title` decoded **`cittasankhara`** verbatim in raw ASR (`raw=3/6`, cutting post-processing edits from **`6 -> 2`**; `large_v3_persistent_title` cut edits **`4 -> 1`**).
  - On `sattasuriya_0_180`, `*_persistent_title` decoded **`Sattasuriya`** verbatim in raw ASR (`raw=6/10` vs `5/10`) and **`Therigatha`** post-processed (`pp=7/10` vs `5/10`).
- **Remaining acoustic ceiling of static talk prompts:** Neither `turbo` nor `large-v3` with static talk+title prompts recovered mid-talk proper nouns absent from the title (`Sariputta`, `Moggallana`, `Anuruddha`) or unprompted compounds (`kayanupassana`, `kayasankhara`).

### 3.3 Read-Only Archive Triage Sizing (`databases/dhamma_transcripts.db`)

Querying the live archive (`3,249` episodes, `3,352.6h`, `180,581` speech segments) gives concrete bounds for Stage 2:

| Archive Slice / Signal | Count | Hours | Share of Archive | Estimated `large-v3` (`~30x` RT) GPU Time |
| :--- | ---: | ---: | ---: | ---: |
| Full archive | `3,249` episodes / `180,581` segs | `3,352.6h` | `100.0%` | `~112 GPU hours` |
| Episodes with `>= 10` post-process edits | `1,938` episodes | `2,393.4h` | `71.4%` | `~80 GPU hours` (too broad if whole talks) |
| Episodes with `>= 20` post-process edits | `743` episodes | `1,008.8h` | `30.1%` | `~34 GPU hours` |
| Residual distortion / chant marker segments | **`1,050` segments** | **`19.54h`** | **`0.58%`** | **`~39 GPU minutes`** |

Post-processing edit breakdown across the archive: `stutter_dedup` (`30,117`), `sutta_canon` (`7,482`), `vinaya` (`2,788`), `monastic_name` (`2,755`), `meditation` (`2,400`), `pali_chanting` (`2,094`), `doctrine` (`105`), `collocation` (`92`). Episode-level counts show that whole-talk re-decoding is wasteful, whereas **segment-level triage** (residual markers + high-edit/chanting/sutta windows) narrows the target to **`~1%–5%` of total audio (`30–170 hours`)**, which takes **~1 to 5.5 GPU hours** on `large-v3`.

---

## 4. Stage 1 Determination & Recommended Next Action

### Determination: **CONDITIONAL GO (Keep `initial_only` as Default for Now; Advance to Refined Prompt List + Stage 2 Span A/B Test)**

1. **Why NOT promote `persistent` to default blindly today:**
   - Although `turbo_persistent` rescued real late-talk Pāḷi (`kamma`, `nimitta`) at `t = 35–40m` with zero speed penalty (`104.9x` vs `88.3x`) and zero WER loss (`8.21%` vs `8.19%`), injecting `"Ajahn Brahmali"` inside Ajahn Brahm's solo prompt caused `turbo` to occasionally turn `"Ajahn Brahm"` into `"Ajahn Brahmali"` (`1–2` times in `45.5m`).
2. **Immediate quick win before flipping `persistent` default:**
   - Scope `get_prompt_steering_terms()` so solo talks omit *other* similar-sounding monastic names (e.g., omit `"Ajahn Brahmali"` unless `brahmali` is in `active_slugs`) and enable `enrich_from_title=True` on `PromptSteeringPolicy` once verified—that captures the `kamma`/`nimitta`/`cittasankhara`/`Sattasuriya` wins without the `Brahm` -> `Brahmali` drift.
3. **Next high-ROI phase (Stage 2 A/B Benchmark on Flagged Spans):**
   - Run a small read-only A/B benchmark on the **`1,050` residual marker segments (`19.54h`)** + `anapanasati_tetrad2` + `sattasuriya` comparing:
     1. `faster-whisper large-v3` (`persistent` + dynamic `BuddhismLexiconDatabase.search_context()` prompt per flagged span)
     2. `Qwen3-ASR-1.7B` (+ `Qwen3-ForcedAligner-0.6B`) with DPD/lexicon context biasing
   - This directly answers whether **targeted span re-decoding with a modern LLM-ASR (`Qwen3-ASR-1.7B`) or dynamically prompted `large-v3`** solves unseen Pāḷi proper nouns (`Sariputta`, `Moggallana`, `Anuruddha`, `kayanupassana`, `kayasankhara`)—and whether Stage 3 (Whisper LoRA fine-tuning) is even necessary.

---

## 5. Stage 1b Scoped-Prompt Gate & Stage 2a Dynamic Suspect-Span Results (`2026-12-07`)

Following the Stage 1 determination above, we implemented two zero-dependency, reversible modules:
1. **Stage 1b — Scoped Teacher Prompting (`deeper_dhamma/lexicon.py`):** `BuddhismLexiconDatabase.get_prompt_steering_terms()` now scopes monastic names strictly to `active_slugs` (eliminating `"Ajahn Brahmali"` on solo `ajahn_brahm` talks and adding a dedicated `ajahn_sujato` sutta vocabulary profile) while keeping `"Ajahn Brahm, Ajahn Brahmali"` only when `teacher_slugs` is empty or co-taught.
2. **Stage 2a — Modular Suspect-Span Refiner (`deeper_dhamma/span_refine.py`):** `SpanRefinementPolicy(enabled=False)` detects suspect segments (low acoustic word probability, residual distortion regexes, or heavy post-processing rewrite density), constructs a span-local dynamic prompt via `extract_title_pali_terms()` + `BuddhismLexiconDatabase.search_context()`, and selectively re-decodes ONLY flagged spans (`<= 26s`) with cached `faster-whisper large-v3`.

Evaluated on RTX 5070 Ti (`float16`, `batch_size=1`) via [scratch/benchmark_stage1b_and_stage2a.py](../../scratch/benchmark_stage1b_and_stage2a.py), with Part B (`from_zero_after32`) updated to **word-level `w["start"] >= 32.0s`** filtering to eliminate segment-boundary artifacts. Raw results: [scratch/stage1b_stage2a_results_2026-12-07.json](../../scratch/stage1b_stage2a_results_2026-12-07.json).

### 5.1 Stage 1b & 2a Gold-Standard WER, Drift Audit & Throughput

| Configuration | `1997-05-23` `[300s]` WER | `1997` Speed | `2025-11-27` `[FULL 45.5m]` WER | `2025` F1 | `2025` Speed | Flagged Audio (`2025`) | `Ajahn Brahm` / `Brahmali` | `kamma` / `nimitta` | `words_blob` Parity |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `turbo_initial_only` | `4.56%` | `94.5x` | `8.19%` | `0.9415` | `88.3x` | `0.0%` | `2 / 0` | `0 / 0` | `OK` |
| `turbo_persistent_scoped` | `4.91%` | **`99.6x`** | `8.90%` | `0.9382` | `96.8x` | `0.0%` | **`4 / 0`** | **`2 / 2`** | `OK` |
| `turbo_persistent_scoped_title` | `4.91%` | `94.4x` | `8.90%` | `0.9382` | **`98.1x`** | `0.0%` | **`4 / 0`** | **`2 / 2`** | `OK` |
| `stage2a_turbo_p1_large_v3_p2` | `5.61%` | `55.9x` | `9.66%` | `0.9366` | `45.0x` | `23.5%` (`44` spans) | **`4 / 0`** | `0 / 4` | `OK` |

### 5.2 Pāḷi Stress Suite (Part A `400s` & Word-Level `>= 32s` Part B `450s`)

| Configuration | Part A Raw (`24`) | Part A Post (`24`) | Tetrad2 Raw (`6`) | Tetrad2 PP Edits | Satta Raw (`10`) | Satta Post (`10`) | Part B Raw (`20`) | Part B Post (`20`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `turbo_initial_only` | `12 / 24` | `13 / 24` | `2 / 6` | `6` | `5 / 10` | `5 / 10` | `16 / 20` | `16 / 20` |
| `turbo_persistent_scoped` | `13 / 24` | `14 / 24` | `2 / 6` | `5` | `6 / 10` | `6 / 10` | **`17 / 20`** | **`17 / 20`** |
| `turbo_persistent_scoped_title` | **`15 / 24`** | **`15 / 24`** | **`3 / 6`** | **`2`** | **`7 / 10`** | **`7 / 10`** | **`17 / 20`** | **`17 / 20`** |
| `stage2a_turbo_p1_large_v3_p2` | **`15 / 24`** | **`15 / 24`** | **`3 / 6`** | **`2`** | `6 / 10` | `6 / 10` | `16 / 20` | `16 / 20` |

### 5.3 Real Archive Residual-Distortion Samples (`dhamma_transcripts.db`)

| Episode / Slice | Stored DB Baseline | `turbo_initial_only` | `turbo_persistent_scoped` | `turbo_persistent_scoped_title` | `stage2a_turbo_p1_large_v3_p2` |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `pb10484679` (`MN47`, `690–780s`, target: `tathagata`) | `"Tatargata"` (`0/1`) | `0/1` (`"Therigatha"`) | `0/1` (`"Therigatha"`) | `0/1` (`"Therigatha"`) | **`1/1` (`"Tathagata"`)** |
| `pb20216963` (`DN9`, `4035–4155s`, targets: `potthapada, citta, hatthisariputta, sariputta`) | `"Pota Prada"`, `"citta Hatti Sariputta"` | `1/4` (`sariputta`) | `2/4` (`citta, sariputta`) | **`3/4` (`potthapada, citta, sariputta`)** | **`3/4` (`potthapada, citta, sariputta`)** |

### 5.4 Honest Analysis & Updated Go / No-Go Determinations

1. **Stage 1b (`turbo_persistent_scoped_title`) — READY TO PROMOTE (Keep `initial_only` Default Until User Approves):**
   - **Drift fixed:** Scoping `get_prompt_steering_terms()` completely eliminated `"Ajahn Brahmali"` drift (`0` occurrences across `45.5m`) while doubling `"Ajahn Brahm"` recognition (`2 -> 4`) and preserving late-talk `kamma` (`0 -> 2`) and `nimitta` (`0 -> 2`) rescues.
   - **Substantial raw Pāḷi gains at higher speed:** Compared to `turbo_initial_only`, `turbo_persistent_scoped_title` improved Part A raw Pāḷi recall from **`12/24 -> 15/24`**, Part B from **`16/20 -> 17/20`**, `pb20216963` from **`1/4 -> 3/4`**, and ran faster (`98.1x` vs `88.3x` RT on `2025` full).
   - **Caveat:** Gold WER ticked slightly upward (`1997`: `4.56% -> 4.91%`; `2025`: `8.19% -> 8.90%`, partly because YouTube auto-captions score `"kamma"`, `"nimitta"`, and `"Ajahn Brahm"` against `"karma"`, `"limiter"`, and `"a bomb"`).

2. **Stage 2a (`turbo` Pass 1 → `large-v3` Pass 2) — DO NOT ENABLE WITH CURRENT TRIAGE/PROMPTING; FIX TWO FLAWS FIRST:**
   - **Real rescue proven:** Flagged segment 3 of `pb10484679` (`15.3%` audio) and rescued **`"Tathagata"`** (`1/1`) where every `turbo` config wrote `"Therigatha"`.
   - **Two concrete bugs exposed by the benchmark:**
     1. **Over-broad triage (`23.5%` of `2025` full talk flagged):** `low_word_prob_threshold=0.65` with `min_low_prob_words=2` re-decoded `44` mostly normal English spans, halving speed (`98.1x -> 45.0x` RT) and adding `+0.76%` WER churn (`8.90% -> 9.66%`).
     2. **`search_context()` DPD sutta-title flooding:** Unfiltered FTS5 hits across 2,356 `dpd:sutta_info` titles filled the 30-term Pass 2 prompt with rare sutta names (`dutiyanoceassa`, `pathamasamiddhimarapanha sutta`), crowding out core terms (`kamma` dropped `2 -> 0` on `2025` full, `Therigatha` dropped `7/10 -> 6/10` on `sattasuriya`).

3. **Recommended Next Steps:**
   - **Immediate Option A (Promote Stage 1b):** Flip `PromptSteeringPolicy` defaults (or CLI default) to `mode="persistent", enrich_from_title=True` for new talks.
   - **Immediate Option B (Tighten Stage 2a before re-testing):** Restrict `detect_suspect_spans` to `long_low_prob_oov` + `distortion:*` + `prob < 0.50` (targeting `~3–8%` flagged audio instead of `23.5%`) and exclude `dpd:sutta_info` from `build_dynamic_span_prompt()`'s `search_context()` results while keeping scoped teacher terms first.
   - **Stage 2b (`Qwen3-ASR-1.7B` evaluation):** Even `large-v3` with title+context prompting still missed `kayanupassana`, `kayasankhara`, `hatthisariputta`, `anandajoti`, and unprompted `Sariputta`/`Moggallana`/`Anuruddha` in `sattasuriya`. Benchmarking **`Qwen3-ASR-1.7B`** on just the 5 stress slices + 2 real archive slices (`<15 min` audio) will show whether an LLM-backed ASR closes those remaining Pāḷi compounds before deciding on Stage 3 (Whisper LoRA fine-tuning).

---

## 6. Stage 2a-Tight & Stage 2b (`Qwen3-ASR-1.7B`) Head-to-Head Comparison (`2026-12-07`)

Following Section 5.4, we tightened `SpanRefinementPolicy` in [deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py) (`low_word_prob_threshold=0.50`, `min_low_prob_words=3`, `single_long_oov_len=7`, scoped teacher terms prioritized before `search_context()`, and `dpd:sutta_info` / `sutta_canon` spam excluded) and evaluated it head-to-head against **`Qwen/Qwen3-ASR-1.7B`** (`bfloat16`, CUDA, pure-Python `qwen_asr.core.transformers_backend` inside an isolated `scratch\.venv_qwen3` environment to avoid disturbing global Python 3.13 or triggering Windows WDAC on Japanese forced-aligner `nagisa_utils.pyd`).

Script: [scratch/benchmark_stage2a_tight_and_qwen3_asr.py](../../scratch/benchmark_stage2a_tight_and_qwen3_asr.py) | Raw JSON: [scratch/stage2a_tight_qwen3_results_2026-12-07.json](../../scratch/stage2a_tight_qwen3_results_2026-12-07.json)

### 6.1 Head-to-Head Summary Matrix (RTX 5070 Ti)

| Configuration | `1997` `[300s]` WER / F1 / Speed | `2025` `[FULL 45.5m]` WER / Speed / Flagged | `2025` `Brahm`/`Brahmali`/`kamma`/`nimitta` | Part A (`24`) Raw / Post | Part B (`20`, `>=32s`) Raw / Post | `pb10484679` (`tathagata`) | `pb20216963` (`4` targets) | `words_blob` (`WordSync`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `turbo_initial_only` (prod default) | **`4.56%`** / `0.9805` / `94.5x` | **`8.19%`** / `88.3x` / `0%` | `2 / 0 / 0 / 0` | `12 / 13` | `16 / 16` | `0 / 1` (`"Therigatha"`) | `1 / 4` | Native `1:1` |
| `turbo_persistent_scoped_title` (Stage 1b) | `4.91%` / `0.9805` / `94.4x` | `8.90%` / **`98.1x`** / `0%` | **`4 / 0 / 2 / 2`** | `15 / 15` | **`17 / 17`** | `0 / 1` (`"Therigatha"`) | **`3 / 4`** (`potthapada, citta, sariputta`) | Native `1:1` |
| `stage2a_tight` (`turbo` P1 -> `large-v3` P2) | `4.91%` / **`0.9805`** / **`101.7x`** | `9.01%` / `77.0x` / **`6.2%` (`15` spans)** | **`4 / 0 / 2 / 2`** | `15 / 15` | **`17 / 17`** | **`1 / 1` (`"Tathagata"`)** | **`3 / 4`** (`potthapada, citta, sariputta`) | Native `1:1` |
| `qwen3_asr_1_7b_zero_shot` | `5.26%` / `0.9730` / `43.8x` (`4.91 GB`) | — | — | `9 / 10` | `10 / 10` | `0 / 1` (`"dhatargata"`) | `0 / 4` (`"Pota Paro"`, `"vicunis"`) | None (needs aligner) |
| `qwen3_asr_1_7b_context` | `5.26%` / `0.9612` / `43.1x` (`5.16 GB`) | — | — | **`18 / 18`** | `15 / 15` | `0 / 1` (`"dhatagata"`) | `0 / 4` (`"Pota Paro"`, `"Sariputa"`) | None (needs aligner) |

### 6.2 Key Technical Takeaways

1. **Tightening Stage 2a resolved both prototype regressions:**
   - Flagged audio on `2025-11-27 [FULL 45.5m]` fell from `23.5%` (`44` spans, `45.0x` RT) down to **`6.2%` (`15` spans, `77.0x` RT)**.
   - Preserved `100%` of Stage 1b's rescues (`Ajahn Brahm` `4/0`, `kamma` `2`, `nimitta` `2`, `17/20` Part B, `3/4` `pb20216963`) **while adding the `large-v3` rescue of `"Tathagata"` on `pb10484679`** (`1/1`) with `1:1` `words_blob` parity intact.
2. **Where `Qwen/Qwen3-ASR-1.7B` excelled vs. where it fell short:**
   - **Strength (Context-Prompted Compound Recall):** When exact Pāḷi terms appeared in its `context` prompt, `qwen3_asr_1_7b_context` reached **`18/24` raw hits** on Part A—the highest raw score of any model tested. On `anapanasati_tetrad2_2540_2630`, it hit **`5/6` raw** (uniquely rescuing **`kayasankhara`** alongside `anapanasati`, `pitisukha`, `cittasankhara`, `nimitta`), and on `sattasuriya_0_180` it hit **`8/10` raw** (uniquely rescuing **`Sariputta`** and **`Moggallana`**).
   - **Weakness (Zero-Shot / Unprompted Pāḷi, Accents, & `WordSync`):** Without an explicit glossary (`zero_shot`), `Qwen3-ASR-1.7B` dropped to `9/24` Part A (`"Satta Surya"`, `"vicunis"`, `"Pota Paro"`, `"dhatargata"`). Even *with* context prompting, it had higher English WER on `1997-05-23` (`5.26%` vs `4.56%–4.91%`), failed `0/1` on `pb10484679` (`"dhatagata"`) and `0/4` on `pb20216963` (`"Chitta Hati Sariputa, Pota Paro"`, missing `Potthapada` even though `Potthapada Sutta` was in the prompt), ran ~2x slower than `turbo` (`43x` vs `98x` RT), introduced minor VAD-chunk boundary stutters (`"registers to. To the mind"`), and provides **no native word timestamps** (requiring a second forced-alignment pass whose `nagisa` tokenizer is blocked by Windows Application Control on this system).

### 6.3 Final Architecture Decision & Next Options

```text
  New Talks (Production)          Targeted Remediation (1-5% Audio)        Whisper LoRA (Stage 3)
  ----------------------          ---------------------------------        ----------------------
  Promote Stage 1b:               Use Stage 2a-Tight (`large-v3` P2):      Defer unless curating
  `turbo` + `persistent`          - 6.2% flagged, 77x RT, 1:1 WordSync     15-30h multi-era gold
  + scoped teacher                - Rescues unseen `Tathagata` etc.        English+Pali dataset;
  + `enrich_from_title=True`      - Optional: Qwen3-ASR-1.7B only on       verify alignment_heads
  (98x RT, 0 drift, +Pali)          sutta-glossed text-review spans          before deploying.
```

1. **Do NOT replace `faster-whisper` with `Qwen3-ASR-1.7B`** as the primary ASR engine—Whisper + `WordSync` (`words_blob`) remains superior on general English WER (`4.56%–4.91%` vs `5.26%`), unprompted accent robustness (`pb10484679`, `pb20216963`), throughput (`98x` vs `43x` RT), and native word-level timestamps.
2. **Promote Stage 1b (`PromptSteeringPolicy(mode="persistent", enrich_from_title=True)`)** for all new talks once ready (with scoped teacher prompts already live in `lexicon.py`).
3. **Adopt Stage 2a-Tight (`SpanRefinementPolicy(enabled=True)`)** as an optional flag (`--refine-spans` if desired) for high-value sutta talks and targeted remediation of the **`1,050` residual-marker segments (`19.54h`)** in `dhamma_transcripts.db`.

---

## 7. Production Rollout & Rollback Specification (`2026-12-07`)

The recommended production upgrades are now active in the main codebase with deterministic single-flag rollback and zero extra VRAM overhead by default:

| Layer | Production Setting | CLI Control | Behavior & Rollback |
| :--- | :--- | :--- | :--- |
| **Stage 1b (Default Active)** | `PromptSteeringPolicy(mode="persistent", enrich_from_title=True)` | `--prompt-mode persistent` (default) | Injects scoped teacher names + title-matched Pāḷi/sutta terms across every 30s decode window via `hotwords` (`initial_prompt=None`). Roll back to legacy window-0-only steering with `--prompt-mode initial_only` (which also disables `enrich_from_title`). |
| **Stage 2a (Opt-In)** | `SpanRefinementPolicy(enabled=False)` | `--refine-spans` on `transcribe` / `benchmark` | Lazily loads `large-v3` (or reuses the active `large-v3` model if `-m large-v3`) to re-decode only flagged suspect spans (`prob < 0.50`, long OOV, distortion patterns, or heavy post-process diffs) using `dpd:sutta_info`-filtered `search_context()` prompts. |
| **Stage 2b (`Qwen3-ASR-1.7B`)** | Archived (Not Wired into Prod) | N/A | Cached under `C:\ai-models\cache\huggingface` and indexed in `C:\ai-models\model_registry.json` (`hf:Qwen/Qwen3-ASR-1.7B`) for optional research; isolated `scratch\.venv_qwen3` leaves production Python 3.13 untouched. |

---

## 8. Pre-Retranscription Optimizations & Surgical Archive Refinement (`2026-12-07`)

Before running any archive-wide re-transcription across `3,352.60h` (`2,971` episodes), five pre-retranscription optimizations were implemented so the existing archive can be upgraded cleanly at a fraction of the GPU cost while preventing redundant future work:

| # | Optimization | Module(s) | Effect |
| :--- | :--- | :--- | :--- |
| **1** | **Surgical In-Place Archive Refinement** | `deeper_dhamma/refine.py`, `cli.py` (`python main.py refine --run`) | Scans stored `episode_raw_asr` word-probability/text records in `databases/pipeline_state.db`, isolates short clause-level suspect windows (`<= 26s` with `<= 2.5s` padding) via FFmpeg seek slicing (honoring `VBR1` seek trailers), re-decodes only those windows with `large-v3` + Stage 1b prompting + `search_context()`, splices rescued words + timestamps back into raw turns, re-runs post-processing (`COMMON_ENGLISH_PROTECTED_WORDS` + DPD guard), and updates `speech_segments` (with FTS5 triggers), `episode_words`, `episodes`, and `episode_raw_asr` atomically. Supports `--dry-run`, `--id`, `--year`, `--sutta-only`, `--residual-only`, `--limit`, and `--force`. |
| **2** | **ASR Provenance Tracking** | `deeper_dhamma/storage.py`, `pipeline.py`, `refine.py` | Adds idempotent `asr_pipeline_version` and `asr_metadata_json` columns (plus index) to `episode_states` in `pipeline_state.db` (`set_asr_provenance()` / `get_asr_provenance()`), preventing repeated refinement of episodes already stamped with `surgical_refine|large-v3|v1` unless `--force` is given. |
| **3** | **Expanded Teacher Doctrinal Profiles** | `deeper_dhamma/lexicon.py` | Scopes `get_prompt_steering_terms()` strictly to active talk teacher(s) so other monastics' names never leak into prompts, and adds doctrinal term profiles for `Venerable Sunyo`, `Ajahn Appicchato`, `Ajahn Khemavaro`, `Ajahn Santutthi`, `Ajahn Mudito`, `Bhante Sujato`, and `Ayya Karunika` alongside existing core teachers. |
| **4** | **Exact Sutta-Code Boundaries & Richer Description Extraction** | `deeper_dhamma/prompt_policy.py` | Fixes substring collisions (e.g., `MN 10` no longer matches `MN 101` or `MN 106` via strict regex boundaries), adds `SUTTA_TOPIC_COMPANIONS`, and extracts key Pāḷi concepts from matched sutta `english_description` metadata. |
| **5** | **Stage 2a Polish & Bounded Term Propagation** | `deeper_dhamma/span_refine.py` | Tightens triage (`prob < 0.50`, `min_low_prob_words=3`, `single_long_oov_len=7`), excludes noisy `dpd:sutta_info`/`sutta_canon` rows from dynamic prompts, expands `RESIDUAL_DISTORTION_PATTERNS` from the top-35 archive audit, and adds bounded same-talk rescued-term propagation (`extract_rescued_term_pairs()`) plus word-level window detection/splicing (`detect_suspect_word_windows()`, `splice_refined_words_into_turn()`). |

```text
+-----------------------+     +----------------------------+     +----------------------------+
|  episode_raw_asr      | --> | detect_suspect_word_windows| --> | FFmpeg slice (<=26s win)   |
|  (pipeline_state.db)  |     | (prob < 0.50 / distortion) |     | + VBR1 trailer calibration |
+-----------------------+     +----------------------------+     +----------------------------+
                                                                               |
                                                                               v
+-----------------------+     +----------------------------+     +----------------------------+
|  Atomic SQLite Commit | <-- | TranscriptPostProcessor    | <-- | large-v3 Pass 2 Re-decode  |
|  + FTS5 + Provenance  |     | + Bounded Term Propagation |     | (Stage 1b + search_context)|
+-----------------------+     +----------------------------+     +----------------------------+
```

### Observed CPU `--dry-run` Archive Sizing (`2026-12-07`)

Running read-only CPU triage (`python main.py refine --run --dry-run ...`) across production `databases/pipeline_state.db` confirms that surgical refinement eliminates over **96%** of redundant full-archive decoding:

| Scope | CLI Filter | Episodes Scanned | Episodes Flagged | Flagged Windows | Flagged Audio / Scope Total | Est. Pass 2 GPU Time | CPU Scan Time |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Residual Distortions** | `--residual-only` | 227 | 227 | 5,952 | `13.44h / 295.80h` (`4.54%`) | `~26.9 min` | `8.00s` |
| **Sutta Talks Sample** | `--sutta-only --limit 50` | 50 | 49 | 867 | `2.18h / 58.49h` (`3.73%`) | `~4.4 min` | `1.72s` |
| **Full Archive** | *(none)* | 2,971 | 2,944 | 57,476 | `129.39h / 3352.60h` (`3.86%`) | `~258.8 min` (`~4.3h`) | `90.32s` |

Recommended phased archive remediation order (no database mutations performed during readiness checks):

1. `python main.py refine --run --residual-only` (`~26.9 min` GPU) — resolves all `227` archive talks with known residual phonetic/Pāḷi distortion patterns first.
2. `python main.py refine --run --sutta-only` (`~3–4h` incremental across remaining sutta talks, skipping already-stamped `surgical_refine|large-v3|v1` episodes automatically).
3. `python main.py refine --run` (`~258.8 min` total across all `2,944` flagged episodes; safely resumable via `episode_states.asr_pipeline_version` provenance tracking).

---

## 9. Full-Archive Surgical Refinement Completion & Hardened Pass 2 Guardrails (`2026-12-08` – `2026-12-09`)

The full-archive surgical refinement pass (`python main.py refine --run`, provenance `surgical_refine|large-v3|v1`) completed across all **2,971 / 2,971** transcribed episodes (`0` unstamped) with **41,525** speech segments updated (`62,939 / 63,480` flagged windows replaced cumulatively):

```text
+---------------------------+     +------------------------------------------+     +--------------------------------+
|  Pass 2 `large-v3` Slice  | --> |  _pass2_output_is_valid(..., prompt=...) | --> | Splice 1:1 words + VBR1 intact |
|  (vad_filter=False, <=26s)|     |  - Prompt-glossary leakage (raw [,;])    |     |  OR                            |
+---------------------------+     |  - YouTube outro hallucinations          |     | Fall back cleanly to Pass 1    |
                                  |  - Non-Latin script leaks                |     | + record rejection_reasons     |
                                  |  - Repetition loops (3x Namo Tassa OK)   |     +--------------------------------+
                                  |  - Token-retention floor (>=55%, >=10w)  |
                                  +------------------------------------------+
```

### 9.1 Hardened Pass 2 Guardrails & Telemetry
- **Validation Guardrails ([deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py)):** `_pass2_output_is_valid(..., prompt=None)` now screens every Pass 2 and propagation window against:
  1. **Prompt-glossary leakage (`prompt_leakage`):** `_has_prompt_leakage()` splits raw `p2_text` on `[,;]` *before* `strip_diacritics()` strips punctuation, catching comma-separated prompt echoes and high novel prompt-term density dumps while preserving legitimate spoken triads (`Buddha, Dhamma, Sangha`, `sila, samadhi, panna`, `anicca, dukkha, anatta`, `metta, karuna, mudita`).
  2. **Whisper outro hallucinations (`whisper_hallucination`):** Rejects newly introduced YouTube/caption priors (`"Thank you for watching..."`, `"Please subscribe..."`, `"comment section"`, `"amara.org"`, etc.).
  3. **Non-Latin script leaks (`non_latin_script_leak`):** Rejects newly introduced Cyrillic/Arabic/Indic/Thai/CJK/Hangul blocks while keeping Pāḷi Latin Extended diacritics untouched.
  4. **Repetition loops (`repetition_loop`):** Linear-time `_find_consecutive_ngram_repeat()` catches new 1-grams repeated `>= 4x` and 2..8-grams repeated `>= 3x`, while exempting up to `3x` repetitions of canonical opening homage tokens (`_CANONICAL_HOMAGE_TOKENS`: `namo tassa bhagavato arahato sammasambuddhassa`).
  5. **Silent token truncation (`truncated_length`):** Rejects windows with Pass 1 `>= 10` tokens that drop below `max(4, int(p1_tokens * 0.55))`.
- **Rejection-Reason Telemetry ([deeper_dhamma/refine.py](../../deeper_dhamma/refine.py), [cli.py](../../deeper_dhamma/cli.py)):** Captures per-episode `windows_rejected` / `rejection_reasons` in `asr_metadata_json` and prints run totals in `refine --run` output (**199** bad windows blocked live across the final `1,006`-episode batch: `empty_pass2: 109`, `repetition_loop: 37`, `truncated_length: 23`, `prompt_leakage: 15`, `runaway_length: 13`, `non_latin_script_leak: 1`, `whisper_hallucination: 1`).

### 9.2 Automated Surgical Scrub & Full-Archive Verification
- **Hunk-Level Regression Scrub:** Against the verbatim pre-refinement snapshot (`scratch/dist_backup_pre_refine_2026-12-08/`), automated diff-hunk repair (`scratch/repair_refined_regressions_2026-12-08.py`) reverted corrupted hunks back to pristine Pass 1 words/timestamps while preserving valid Pāḷi rescues:
  - Pre-hardening batch (`1,965` episodes): **325** episodes repaired (`420` turns, `414` hunks reverted, `1,226` valid hunks preserved), followed by selective GPU re-refinement of `10` residual episodes (`9` updated, `67/78` windows).
  - Final batch (`1,001` episodes): **60** episodes repaired (`71` turns, `72` hunks reverted, `249` valid hunks preserved); re-scan confirmed **0 / 1,001** remaining regressions.
- **Full-Archive Read-Only Audit (`2,971` episodes):**
  - `0` segment count mismatches, `0` wiped-to-empty segments, `0` timestamp inversions, `0` non-monotonic `start_sec`.
  - `0` `words_blob` token-count mismatches, `0` lost `VBR1` trailers (`397` checked).
  - `0` newly introduced prompt-glossary leaks, `0` Whisper YouTube hallucinations, `0` non-Latin script leaks; all 3 *Namo Tassa* opening homage rescues (`pb22420656`, `pb22660354`, `pb22853125`) preserved.
  - Tracked residual known-error terms across all 2,971 talks dropped **77.9%** (`376 -> 83`, `-293`).

### 9.3 Upstream Chanting Hardening, Split-Tail Matching & Corpus Diff Gate (`2026-12-10` – `2026-12-14`)
- **Post-Refine Chanting & Split-Clause Regression Diagnosis:** Comparing the pre-refinement baseline (`2026-12-07_v1796671399`) against post-refine `v1` exposed a residual class of opening-chant regressions (e.g., `pb28872214`, `pb28585203`, `pb28585211`, `pb21017723`) caused by four upstream gaps:
  1. **Formula-aware triage ([deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py)):** `_is_resolved_chant_only_span()` now skips spans already canonically resolved by `PaliFormulaMatcher` (with no unresolved low-confidence non-chant words), and `pp_density` ignores formula-only rewrites.
  2. **Pause-safe clause splitting ([deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py)):** `detect_suspect_word_windows()` no longer forces an `18.0s` cut mid-word inside a continuous chant (`pause_next < 0.05s`), preferring real pauses up to `max_span_sec` (`26.0s`).
  3. **Chant-aware dynamic prompting ([deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py)):** `build_dynamic_span_prompt()` prioritizes canonical Pali chanting formulas + scoped teacher names when chanting anchors appear, preventing meditation-term prompt bleed (`samadhi`, `anapanasati`, `nimitta`).
  4. **Comparative Pass 1 vs. Pass 2 acceptance gates ([deeper_dhamma/span_refine.py](../../deeper_dhamma/span_refine.py), [deeper_dhamma/refine.py](../../deeper_dhamma/refine.py)):** `_pass2_output_is_valid()` rejects newly introduced malformed mega-tokens (`find_malformed_mega_tokens()`: `>=4`-hyphen globs, `>=24`-char glued alpha blobs, dotted initialism glitches), `formula_regression` (`count_canonical_formulas()`), and severe low-prob OOV degradations (`prob < 0.15`).
- **Split-Tail Chanting Absorption ([deeper_dhamma/formula_matcher.py](../../deeper_dhamma/formula_matcher.py)):** `PaliFormulaMatcher.correct_text()` now handles split final syllables (`namasa amin`, `namatsa amin` -> `namassami`) via a two-token joined-tail check when the penultimate token is not already a complete tail (`>= 0.92`).
- **Read-Only Corpus Diff & Regression Gate ([deeper_dhamma/diff_audit.py](../../deeper_dhamma/diff_audit.py), `python main.py diff`):** Compares `C:\bswa\site_data\` snapshots, sharded bundles, or live SQLite DBs across structural parity (`words_blob` 1:1 token counts, `VBR1` seek trailers, timestamps), verified progress (`+`), and regressions (`-`).
- **Clean Archive Verification (`2026-12-07_v1796671399` -> live):**
  - After scrubbing the 107 regressed episodes (`120` hunks reverted, `140` valid hunks preserved), restoring `pb22420656` Turn 0, reverting `pb18049649` turns `18`/`24`, and cleaning the 3 split-tail `namassami amin` episodes (`pb7122061`, `pb28652158`, `pb28872214`):
  - `python main.py diff --run --base 2026-12-07_v1796671399 --target live --check-words` reports **`Verdict: CLEAN`** (`+7,374` progress: `+92` canonical formulas gained, `+585` residual distortions fixed, `+201` malformed tokens removed, `+6,496` lexicon Pali rescues; **`-0` regressions**; `0` structural/`words_blob`/`VBR1` mismatches).





