# The Awakened One: Path of the Buddha — Game Design Document

> **Status:** Terrain Lab Active (`2026-12-31`) — see [terrain_design.md](terrain_design.md) & [readme.md](readme.md)  
> **Title:** *The Awakened One: Path of the Buddha*  
> **Location:** `deeper_dhamma/game/game_design.md`  
> **Ecosystem:** Companion interactive experience for [deeperdhamma.com](https://deeperdhamma.com/) and [map.deeperdhamma.com](https://map.deeperdhamma.com/)

---

## 1. High-Concept Pitch

***The Awakened One: Path of the Buddha*** is a meditative, tactile, browser-native **3D diorama game** set in 5th-century BCE Ancient India. You step into the ochre robes of a **Bhikkhu (monk)** or **Bhikkhunī (nun)** and live out the quiet daily rhythm and decisive moments recorded in the Pāli Canon (*Nikāyas*) — starting with a single, richly crafted playable scenario set in **Sāvatthī** and the **Dark Forest (Andhavana)**.

### Design Pillars

1. **Zero Violence, Genuine Stakes** — There is no combat, HP bar, resource hoarding, or arcade game-over screen. Tension comes from **mental weather** (the Five Hindrances), social friction, Vinaya discipline, solar time, and honest kammic consequences.
2. **Embodied Canonical Rhythm** — Rather than reducing the Pāli texts to a trivia quiz, players *inhabit* the repeating canonical cadence: robing up at dawn, walking mindfully for alms (*piṇḍapāta*), keeping the pre-noon meal window (*ekabhattika*), retreating to a tree-root (*rukkhamūla*), and meeting inner doubts or Māra with composure and wisdom.
3. **Both Monastic Communities Honored** — At the start of a scenario, the player chooses **Bhikkhu** or **Bhikkhunī**, with authentic robe styling, forms of address (*Bhante* / *Ayye*), Vinaya nuances, and distinct canonical encounters (e.g., `SN 5.2 Somāsutta` / `SN 5.1 Āḷavikāsutta` for Bhikkhunīs; `SN 4.19 Kassakasutta` / `SN 4.15 Mānasasutta` for Bhikkhus).
4. **Direct Bridge to Primary Texts** — Every scenario ends with a serene qualitative reflection and direct links to the exact Early Buddhist Texts (EBTs) on SuttaCentral, the real coordinates on `map.deeperdhamma.com`, and related teachings in the `deeper_dhamma` archive.
5. **Instant, Offline-First Browser Play** — Zero downloads, zero accounts, zero backend. Fits naturally beside `map/` as a self-contained static subsite in `deeper_dhamma` and its portable offline ZIP bundle.

---

## 2. Research & Inspiration: *Ants of Empire* (`ants-of-empire.vercel.app`)

### How *Ants of Empire* Was Created

Online research into [`ants-of-empire.vercel.app`](https://ants-of-empire.vercel.app/) surfaces a compelling blueprint for rapid, high-craft browser game development:

- **Creator & Concept:** Built in **December 2026** by indie maker **Marc Lou**, conceived as *"Age of Empires, but with ants"* — a compact colony real-time strategy (RTS) game where players gather food, raise soldiers/beetles, advance ages, and defeat a rival red ant nest across hand-painted battlefields.
- **Rapid AI-Assisted Creation:** Prototyped from prompt to playable web app in roughly **31 minutes** using **GPT-6.3 Astra** and featured in community showcases of rapid AI-built web games (such as the `awesome-gpt-6.3-astra-games` / `awesomeastra.games` curated lists).
- **Technical Foundation:** Rendered natively in the browser with **Three.js / WebGL** (referenced in the **ThreeNative** ecosystem — a plain TypeScript + Three.js framework supporting Web/WebGPU/WASM builds) and deployed statically on **Vercel** for zero-install instant play.
- **Why It Works Visually & Experientially:**
  - Compact, sunlit, **hand-painted-style 3D dioramas** that read instantly from an angled top-down/isometric camera.
  - Strong figure-ground silhouette contrast so units, paths, and landmarks are immediately legible without cluttered UI chrome.
  - **Code-first procedural assets & lightweight geometry** — allowing a tiny team (or AI-assisted workflow) to iterate quickly and ship without waiting on massive external 3D asset pipelines or multi-hundred-MB downloads.

### Adopt vs. Invert

| Dimension | *Ants of Empire* Pattern | **Adopt** or **Invert** for *The Awakened One* | How *The Awakened One* Applies It |
| :--- | :--- | :--- | :--- |
| **Rendering** | Three.js / WebGL angled 3D diorama | **Adopt** | Sunlit Ancient Indian diorama with stylized low-poly forms, soft shadows, and animated sunlight arcs. |
| **Surface Art** | Hand-painted battlefield aesthetic | **Adopt** | Procedural `Canvas2D` brush-stroke textures (ochre earth, terracotta, woven grass, bark, saffron fabric) mapped onto crisp meshes. |
| **Camera & Controls** | Clear angled camera; mouse + keyboard | **Adopt** | Smooth angled isometric follow camera with scroll zoom, gentle orbit, click/tap-to-walk, and WASD/Arrow support. |
| **Audio** | Browser-native lightweight feedback | **Adopt** | Procedural **Web Audio API** soundscape (birdsong, sāla leaf wind, distant market murmur, footsteps, bronze gong, breath cue). |
| **Scope Strategy** | Small, self-contained playable arena | **Adopt** | Ship **one continuous, polished diorama scenario** (Sāvatthī → Andhavana) before building Scenario 2+. |
| **Deployment** | Static zero-download web app | **Adopt** | Static bundle matching `deeper_dhamma/map/`, self-hosted vendor scripts, offline-ready for the portable ZIP launcher. |
| **Core Objective** | Gather, expand, crush the rival nest | **Invert** | *Ahiṁsā* (non-harm), *indriya-saṁvara* (sense restraint), receiving only what is freely offered, and settling the mind. |
| **Progression** | Advance ages, raise armies, tech trees | **Invert** | Deepen *sati* (mindfulness), *samādhi* (composure), and *yoniso manasikāra* (wise reflection) across the natural arc of a day. |
| **Conflict** | Combat units, damage, nest destruction | **Invert** | Verbal abuse, sensual distraction, drowsiness, doubt, and Māra's psychological snares — met with stillness, *mettā*, and verse. |
| **End State** | Victory / Defeat score screen | **Invert** | Dusk qualitative **Practice Reflection** (no XP/points) + direct links to SuttaCentral, `map.deeperdhamma.com`, and Deeper Dhamma talks. |

> **Research Note:** During this design pass, the live browser inspector MCP server (`chrome_devtools`) was not connected in the workspace, so *Ants of Empire* findings rely on public web sources (Marc Lou's updates, `threenative.com`, `awesomeastra.games`, and `awesome-gpt-6.3-astra-games`). Before Phase 1 visual polish, we can do a quick live visual inspection once Chrome remote debugging is enabled, if desired.

---

## 3. Player Fantasy, Role Selection & Core Loop

### Role Selection (Start of Scenario)

Players begin on a serene, unobstructed 3D diorama of **Jetavana's East Gate at dawn** and make one meaningful identity choice:

| Choice | Form of Address | Robe & Silhouette | Canonical Perspective (Scenario 1) |
| :--- | :--- | :--- | :--- |
| **Bhikkhu** (Monk) | *Bhante* | Warm saffron-ochre *ticīvara* (three robes), shaven head, iron/clay alms bowl (*patta*) cradled evenly | Afternoon Andhavana encounter adapts **`SN 4.19 Kassakasutta`** & **`SN 4.15 Mānasasutta`** (both set in Sāvatthī) |
| **Bhikkhunī** (Nun) | *Ayye* | Deep rust-ochre / warm cinnamon *pañcacīvara* with draped shawl (*saṅghāṭi* / *uttarāsaṅga*), alms bowl | Afternoon Andhavana encounter adapts **`SN 5.2 Somāsutta`** (with replayable variant **`SN 5.1 Āḷavikāsutta`**, both set in Sāvatthī) |

*Note:* Both paths walk the exact same Sāvatthī → Aciravatī → Andhavana map, share the core sense-restraint, patience, and pre-noon meal mechanics, and experience subtle canonical variations in villager greetings, Vinaya notes (e.g., walking in composed pairs or entering settled seclusion appropriately), and the climactic Māra exchange.

### The Embodied Monastic Core Loop

```text
+----------------------------------------------------------------------+
|  1. DAWN PREPARATION (Jetavana East Gate)                            |
|     Put on outer robe, take bowl, set intention (nekkhamma / metta)  |
+----------------------------------------------------------------------+
                                  |
                                  v
+----------------------------------------------------------------------+
|  2. MINDFUL WALKING & SENSE RESTRAINT (Savatthi Market Lane)         |
|     Walk unhurriedly; guard senses past stalls, music & gossip       |
+----------------------------------------------------------------------+
                                  |
                                  v
+----------------------------------------------------------------------+
|  3. ALMS ROUND & SOCIAL ENCOUNTERS (Three Contrasting Doorways)      |
|     Receive freely offered food; meet praise, indifference & insult  |
+----------------------------------------------------------------------+
                                  |
                                  v
+----------------------------------------------------------------------+
|  4. PRE-NOON MEAL & REFLECTION (Aciravati Riverbank Banyan)          |
|     Arrive before solar noon; reflect wisely on alms food (MN 2)     |
+----------------------------------------------------------------------+
                                  |
                                  v
+----------------------------------------------------------------------+
|  5. FOREST SECLUSION & MARA ENCOUNTER (Andhavana Tree-Root)          |
|     Anchor breath; weather Five Hindrances; answer Mara with Dhamma  |
+----------------------------------------------------------------------+
                                  |
                                  v
+----------------------------------------------------------------------+
|  6. DUSK REFLECTION & CANONICAL BRIDGE                               |
|     Qualitative practice summary -> SuttaCentral + map + talk links  |
+----------------------------------------------------------------------+
```

### Controls & Ergonomics

| Input | Desktop | Mobile / Touch |
| :--- | :--- | :--- |
| **Walk** | `WASD` / `Arrow Keys` **OR** Left-Click ground point | Tap ground point |
| **Gait Pace** | Hold `Shift` to **hurry** *(raises restlessness!)*; normal pace is mindful | Single tap walks mindfully; double-tap rushes |
| **Camera** | Mouse wheel zoom; Right-drag (or `Q`/`E`) gentle yaw | Two-finger pinch zoom; drag gently to orbit |
| **Anchor Breath** | `[1]` or `Space` (hold briefly for inhale, release for exhale) | Tap bottom **Breath** pill |
| **Guard Senses** | `[2]` (toggle lowered gaze & steady stride) | Tap bottom **Restraint** pill |
| **Radiate Mettā** | `[3]` (pulse warm loving-kindness ripple) | Tap bottom **Mettā** pill |
| **Wise Reflection** | `[4]` (inspect nearby cue / unlock Dhamma dialogue lens) | Tap bottom **Reflect** pill |
| **Interact / Talk** | `F` / Click NPC or doorway glow when close | Tap highlighted NPC / object |
| **Audio / Pause** | `M` mute toggle; `Esc` pause / settings menu | Top-right icon buttons |

*Interaction Philosophy:* Every control follows a **one obvious way** design — clean, uniquely labeled actions with no cluttered overlapping mode switches.

---

## 4. Core Mechanics: The Inner & Outer Landscape

Rather than numeric RPG stats ("+15 Wisdom, -3 Anger"), the player reads their inner state primarily through **light, clarity, sound, posture, and subtle diegetic rings**.

### 1. Mindfulness (*Sati*)
- **Role:** Clarity of seeing the present moment before reacting.
- **Diegetic Feedback:** High *sati* keeps the Three.js scene crisp, warms golden highlights subtly, reveals quiet ambient cues (a villager's anxious posture, a dog relaxing, a drifting leaf), and gently slows dialogue response pacing during tense moments.
- **Depleted State:** Low *sati* introduces a faint peripheral **distraction haze** (gentle vignette + slight camera drift toward market spectacles) and shortens your pause before impulsive options appear.

### 2. Composure (*Samādhi* / *Passaddhi*)
- **Role:** Bodily and mental steadiness developed through unhurried walking, breath anchoring, and non-reaction.
- **Diegetic Feedback:** Reflected directly in the avatar's **walking cadence, shoulder poise, and shadow stillness**, plus a quiet lotus-ring shimmer beneath the feet when seated at a tree-root.
- **World Reactivity:** Villagers, stray dogs, and agitated NPCs respond to *composure* before a single word is spoken — rushing past startles birds and draws stares; steady stillness quietly softens a hostile doorway.

### 3. The Five Hindrances (*Nīvaraṇā*) as Perceptual Weather

Hindrances manifest as sensory atmosphere rather than abstract debuff icons:

| Hindrance (Pāli) | Trigger in Scenario 1 | Visual & Audio Expression | Skillful Counter-Practice |
| :--- | :--- | :--- | :--- |
| **Sensual Desire** (*Kāmacchanda*) | Sweet-seller stall, flute music, perfumed garlands | Camera subtly tugs toward stall; saturated warm bloom; louder melodic chime | `[2]` **Guard Senses** + `[4]` **Wise Reflection** |
| **Ill-Will** (*Byāpāda*) | Harsh heckler blocking the lane; sudden insult | Slight crimson edge-tint; harsher background rattle; tight breath tempo | `[3]` **Radiate Mettā** + `[1]` **Anchor Breath** |
| **Sloth & Drowsiness** (*Thīna-middha*) | Warm midday shade under Andhavana canopy | Heavy soft blur; drifting amber motes; slowing low wind drone | `[1]` **Anchor Breath** + sit upright / subtle bell cue |
| **Restlessness & Remorse** (*Uddacca-kukkucca*) | Hurrying toward noon deadline; replaying a harsh exchange | Fast footstep rhythm; faint camera sway; jittering inner-thought ripples | `[1]` **Anchor Breath** + unhurried gait |
| **Doubt** (*Vicikicchā*) | Māra's questioning voice in the dark forest | Fog banks dim nearby trunks; echoing bifurcated voice; dimmed lotus ring | `[4]` **Wise Reflection** + canonical Dhamma response |

### 4. Four Active Monastic Practices

- **`[1]` Anchor Breath (*Ānāpānasati*):** A tactile **inhale-hold-exhale pulse** synced to a soft rising/falling harmonic drone. Even two steady cycles visibly clear restlessness, fear, or drowsiness.
- **`[2]` Guard the Senses (*Indriya-saṁvara*):** Softly lowers the avatar's gaze and narrows peripheral pull past distracting sights and sounds — preventing *kāmacchanda* from spiking without turning the world monochrome.
- **`[3]` Radiate Loving-Kindness (*Mettā*):** Sends a warm, subtle golden ring outward from the heart region. It never "mind-controls" anyone, but dissolves the player's own *byāpāda* and creates space for tense NPCs to de-escalate naturally.
- **`[4]` Wise Reflection (*Yoniso Manasikāra*):** Opens a brief contemplative lens on the nearest object, food bowl, insult, or doubt (e.g., *impermanence*, *an unaccepted gift*, *the simile of the saw*, *non-self*), unlocking grounded canonical dialogue options.

### 5. Vinaya & Solar-Time Rhythm

- A single continuous **Three.js directional sun arc** moves gracefully from **Dawn (06:00)** → **Mid-Morning (09:00)** → **Solar Noon (12:00)** → **Afternoon Shade (14:30)** → **Dusk (17:30)**.
- **Clock pacing is generous and meditative:** Players are never punished for pausing to breathe or inspect a doorway. A gentle shadow-length visual cue (and optional quiet sundial/shadow-stick arc) reminds you when **solar noon** approaches for the single daily meal (*ekabhattika*).
- **Honest Kammic Outcomes (No "Fail State"):** If you eat after noon, lose your temper with the heckler, or hurry nervously all morning, the game does **not** throw a `GAME OVER`. The day simply finishes honestly — the world feels slightly heavier, and at Dusk a compassionate senior monastic offers a Vinaya/Dhamma reflection inviting you to replay with fresh mindfulness.

---

## 5. First Playable Scenario (Vertical Slice)

### *Dawn in Sāvatthī — The Alms Round & The Shadow of Andhavana*

**Estimated Playtime:** 10–15 minutes per run (highly replayable across both Bhikkhu and Bhikkhunī paths).

#### Why Start With This Scenario?
1. It embodies the single most iconic daily rhythm repeated hundreds of times across the Pāli Canon: *robing up in the morning, entering Sāvatthī for alms, returning after the meal, and going to Andhavana (the Dark Forest) to sit at the root of a tree for the day's abiding.*
2. It works **equally naturally for both Bhikkhu and Bhikkhunī** protagonists.
3. It showcases every core pillar — walking, *indriya-saṁvara*, social patience, Vinaya solar timing, hindrance weather, and a dramatic Māra encounter — on **one continuous 3D diorama map**.
4. Every geographic anchor is directly verified in `C:\dev\deeper_dhamma\databases\buddha_map.db`:

| Canonical Site | Coordinates (`buddha_map.db`) | Context in Repo DB |
| :--- | :--- | :--- |
| **Jetavana (Anāthapiṇḍikassa ārāma)** | `27.509466° N, 82.040073° E` | Starting monastery east gate (`sutta_count` rolled into Sāvatthī) |
| **Sāvatthī** | `27.5094° N, 82.0403° E` | `1,247` localized suttas — richest canonical hub in the database |
| **Aciravatī River** | Mapped river geometry (`rivers` table) | *Aciravatī* — Rapti River (Lower Course); shaded riverbank meal spot |
| **Andhavana (The Dark Forest)** | `27.432728° N, 82.055512° E` | Secluded forest south of Sāvatthī (explicitly referenced in `SN 52.10` and traditional Andhavana seclusion scenes) |

### Spatial Diorama Map (Single Continuous World)

```text
+------------------------------------------------------------------------+
|  [ZONE 1: JETAVANA EAST GATE]       [ZONE 2: SAVATTHI MARKET LANE]     |
|   dawn mist, monastery wall,         red-ochre mud-brick walls,        |
|   sandalwood gate & robe rack        cloth stalls, sweet-carts, flute  |
|                                                                        |
|   (O) Start / Elder Monastic   ===>  [Door 1] Generous Weaver          |
|                                      [Door 2] Distracted Merchant      |
|                                      [Door 3] Hostile Critic / Heckler |
+------------------------------------------------------------------------+
                                                 |
                                                 |  (worn ochre footpath,
                                                 v   shortening noon shadows)
+------------------------------------------------------------------------+
|  [ZONE 4: ANDHAVANA FOREST]         [ZONE 3: ACIRAVATI RIVERBANK]      |
|   cool emerald canopy, dappled       broad banyan tree, shallow river  |
|   light shafts, mossy tree-roots     stones, egrets, lotus reeds       |
|                                                                        |
|   [Tree-Root Seat]            <===   (O) Pre-Noon Meal Seat            |
|        |                                 (MN 2 Wise Reflection         |
|        v                                  before solar noon)           |
|   [Mara's Shadow Encounter]                                            |
|   Bhikkhuni: SN 5.2 / SN 5.1                                           |
|   Bhikkhu:   SN 4.19 / SN 4.15                                         |
+------------------------------------------------------------------------+
```

*(Distances are artistically compressed into a cozy ~120 × 90 unit diorama — like a living miniature scroll — while keeping the real compass orientation and geography faithful to `buddha_map.db`.)*

### Act-by-Act Gameplay Breakdown

#### Act I — Dawn & *Piṇḍapāta* (Jetavana → Sāvatthī Market Lane)
- **Scene:** Golden dawn shafts slant across **Jetavana's East Gate**. A quiet senior monastic checks in with a single brief line (*"Walk with your gaze softly downward, knowing the body and the breath."*), then you adjust your *saṅghāṭi* robe and step onto the red-ochre road to Sāvatthī.
- **Sensual Restraint Beat:** Market awnings unfurl — warm spices, sweet-rice steam, a street musician's flute. Walking blindly pulls the camera slightly toward the spectacle (*kāmacchanda*). Engaging **`[2]` Guard the Senses** and unhurried pacing keeps your mind steady as villagers glance respectfully at your composure.
- **Three Contrasting Doorways** (pause quietly in front of each — **never beg or demand**):
  1. **The Generous Weaver:** Offers a ladle of warm plain rice and lentil curry with quiet gratitude. Optional moment to radiate *mettā* (`[3]`) and offer a short canonical blessing.
  2. **The Distracted Wealthy Merchant:** Barely notices you while arguing over grain weights; after a respectful pause (*3 breaths*), you calmly walk on without resentment or pride.
  3. **The Hostile Critic (Patience Encounter):** Inspired by the Sāvatthī patience training of **`MN 21` (*Kakacūpamasutta* — Simile of the Saw)** and echoing the non-acceptance of abuse in **`SN 7.2` (*Akkosasutta*, Rājagaha)**, an agitated householder shouts harsh words at your robe and alms bowl.
     - *Unwise choices:* Snap back defensively (spikes *byāpāda*, villager withdraws agitated) or flee hurriedly (spikes *uddacca*, loses composure).
     - *Skillful path:* **`[1]` Anchor Breath** → **`[3]` Radiate Mettā** → **`[4]` Wise Reflection** (*"If a host sets out food and a guest refuses it, whose is the food?"* / *"Let my mind remain unshaken, like the earth"*). The critic's anger spends itself in silence.

#### Act II — The Pre-Noon Meal (*Ekabhattika*, Aciravatī Riverbank)
- **Scene:** The Three.js sun climbs steadily and shadows shorten beneath your feet. Following the footpath south toward the glistening **Aciravatī River**, you reach a broad **banyan tree** beside smooth stones and lotus reeds.
- **Canonical Reflection (`MN 2` *Sabbāsavasutta*, Sāvatthī):** Before eating, a brief interactive pause invites the traditional **reflection on alms food**:
  > *"Not for amusement, not for intoxication, not for physical beauty and attractiveness; only for the endurance and continuance of this body, for ending discomfort, and for assisting the spiritual life..."*
- **Tone:** Whether your bowl holds modest gruel or generous rice (reflecting your morning doorways), you eat quietly in real time over three unhurried breath cycles. Arriving before solar noon sustains lightness and Vinaya harmony; arriving late gently notes the missed *vikāla-bhojana* window without shaming the player.

#### Act III — Seclusion in Andhavana & The Voices of Māra
- **Scene:** As midday heat softens, you cross into **Andhavana** — a dramatic visual shift from warm terracotta sunlight to **cool emerald canopy, shafts of dappled light, drifting pollen motes, and distant peacock/owl calls**. You select one of three mossy tree-roots (*rukkhamūla*) and sit.
- **Hindrance Weather Sequence:** First, subtle midday **drowsiness** (*thīna-middha*) dims the grove — overcome with two steady **`[1]` Anchor Breath** cycles and upright posture. Next, a faint ripple of **doubt** (*vicikicchā*) whispers through the leaves, answered with **`[4]` Wise Reflection**.
- **The Climactic Encounter — Māra Appears in the Shadows:**
  - **Bhikkhunī Path — *Somā's Answer* (`SN 5.2 Somāsutta`, Sāvatthī):**  
    Māra materializes as a dark silhouette shifting between tree trunks, taunting with the canonical challenge: *that the state of the sages is hard to reach for a woman with "two-finger wisdom."*  
    Anchored by *sati* and *samādhi*, the player meets the taunt calmly with Somā's fearless canonical verse:
    > *"What does womanhood matter at all when the mind is well-focused, when knowledge flows on, and one rightly sees the Dhamma?"*  
    *(Replayable variant unlocked after completion: **`SN 5.1 Āḷavikāsutta`** — answering Māra's claim that there is no escape in the world.)*
  - **Bhikkhu Path — *The Farmer & The Snare* (`SN 4.19 Kassakasutta` & `SN 4.15 Mānasasutta`, Sāvatthī):**  
    Māra emerges in the guise of a weary farmer carrying a plough — or as a presence weaving invisible cords around sight, sound, smell, taste, touch, and thought — insisting: *"The eye is mine, forms are mine — where will you go to escape me?"*  
    Through **`[4]` Wise Reflection** and calm **`[1]` Breath**, the player recognizes the illusion (*"I know you, Māra — vanish right there!"*) and answers: where there is no clinging to the six sense fields, no path of Māra remains.

#### Epilogue — Dusk Reflection & Canonical Bridge
- Warm amber dusk settles over Andhavana. A quiet **Practice Reflection Card** (rendered as a clean palm-leaf manuscript overlay) summarizes your day qualitatively — **never as a score out of 100**:
  - How mindfully you walked through Sāvatthī's distractions (*indriya-saṁvara*)
  - How you met the hostile critic (*khanti* & *mettā*)
  - Whether you kept the pre-noon meal reflection (*ekabhattika*)
  - How clearly you recognized Māra in Andhavana (*paññā*)
- **Canonical Bridge Links** (exact verified URLs from `buddha_map.db`):
  - **Primary Suttas:**
    - [`SN 5.2` — *Somāsutta* (With Somā)](https://suttacentral.net/sn5.2/en/sujato)
    - [`SN 5.1` — *Āḷavikāsutta* (With Āḷavikā)](https://suttacentral.net/sn5.1/en/sujato)
    - [`SN 4.19` — *Kassakasutta* (A Farmer)](https://suttacentral.net/sn4.19/en/sujato)
    - [`SN 4.15` — *Mānasasutta* (A Mental Snare)](https://suttacentral.net/sn4.15/en/sujato)
  - **Supporting Suttas Referenced:**
    - [`MN 2` — *Sabbāsavasutta* (All the Defilements — alms food reflection)](https://suttacentral.net/mn2/en/sujato)
    - [`MN 21` — *Kakacūpamasutta* (The Simile of the Saw — patience in Sāvatthī)](https://suttacentral.net/mn21/en/sujato)
    - [`SN 7.2` — *Akkosasutta* (With Bhāradvāja the Rude — unaccepted gift simile, Rājagaha)](https://suttacentral.net/sn7.2/en/sujato)
  - **Explore on the Atlas:** Pin jump links to **Sāvatthī**, **Jetavana**, and **Andhavana** on `map.deeperdhamma.com`.
  - **Listen on Deeper Dhamma:** Deep-link searches to related BSWA talks (e.g., *Five Hindrances*, *Ānāpānasati*, *Mettā*, *Somā Sutta*) on `deeperdhamma.com`.
- **Actions:** `Replay Scenario`, `Switch Role (Bhikkhu / Bhikkhunī)`, or `Return to Gate`.

---

## 6. Art Direction, Audio & UI/HUD

### Visual Palette & Procedural Style

Blending **Ancient Indian miniature painting / palm-leaf manuscripts** with the sunlit, tactile readability of an *Ants of Empire*-style **Three.js 3D diorama**:

| Element | Hex Palette | Procedural `Canvas2D` Texture Approach |
| :--- | :--- | :--- |
| Packed Ochre Earth | `#C87A4B` / `#A85F36` | Warm gouache stipple, subtle wheel-rut & footstep brush noise |
| Terracotta Roofs & Walls | `#B9573A` / `#D4B483` | Limewashed plaster flaking + hand-drawn brick courses |
| Monastic Robes (*Kasāya*) | `#B86B27` (Bhikkhu) / `#8C4A1C` (Bhikkhunī) | Woven cotton grain with warm rim-lighting for instant figure contrast |
| Banyan & Sāla Foliage | `#4A6B41` / `#2E4A34` / `#7C9A5A` | Layered painted leaf clusters swaying gently in vertex wind shader |
| Aciravatī River Water | `#4F7B82` / `#8AB2B4` | Subtle hand-painted ripple scroll + soft shoreline foam |
| Dawn / Noon / Dusk Light | `#FFD18A` → `#FFF4DC` → `#E08B55` | Single animated directional sun + hemisphere sky bounce + subtle fog |
| Forest Shadow & Māra | `#1A2B26` / `#3B2F4A` | High-contrast volumetric-feel dappled shafts; silhouette distortion |

**Why procedural textures?** Zero multi-MB `.glb`/`.png` asset packs, instant load times even on mobile or offline USB drives, cohesive hand-painted look, and easy iteration in code.

### Procedural Web Audio API Soundscape

100% browser-synthesized (no copyrighted samples, negligible bundle weight), always toggleable with a single mute button:
- **Dawn:** Filtered pink-noise breeze + sparse sine/FM birdsong chirps.
- **Sāvatthī Market:** Soft low-pass babble bed, distant wooden cart creak, occasional soft pentatonic bamboo-flute motif near the distraction stall.
- **Aciravatī River:** Gentle modulated water lap + faint reed rustle.
- **Andhavana:** Deeper resonant canopy wind, sporadic distant forest call, hush during Māra's approach.
- **Tactile Feedback:** Soft padded footsteps on dirt, subtle bronze monastery bowl chime when reflecting, warm harmonic drone expanding/contracting during `[1]` **Anchor Breath**.

### Minimalist HUD Wireframe

Unobstructed 3D viewport is the hero at all times — dialogue and reflections slide smoothly from the bottom as clean palm-leaf parchment drawers.

```text
+----------------------------------------------------------------------+
| [Dawn 07:15 | Savatthi]                         [Sati o][Samadhi o]  |
|                                                  [Sound] [Pause ?]   |
|                                                                      |
|                                                                      |
|                     (Unobstructed 3D Diorama)                        |
|                                                                      |
|                    monastic avatar + soft shadow                     |
|                     + subtle interaction halo                        |
|                                                                      |
|                                                                      |
|         [F] Pause at the Weaver's Doorway  (contextual only)         |
|  +----------------------------------------------------------------+  |
|  |  [1] Breath   [2] Restraint   [3] Metta   [4] Wise Reflect     |  |
|  +----------------------------------------------------------------+  |
+----------------------------------------------------------------------+
```

When an encounter triggers, the bottom bar gently folds into a **parchment dialogue card** showing the speaker name, concise canonical dialogue, and 2–3 calm response choices (with `[4]` *Wise Reflection* subtly revealing a Dhamma-informed choice when *sati* is steady).

> **Language Decision:** All in-game UI labels, prompts, and dialogue stay **plain English only for now** (no Pāli glossary tooltips or heavy Pāli UI chrome). Canonical Pāli sutta names remain alongside their English titles and SuttaCentral links inside the Dusk Canonical Bridge.

---

## 7. Technical Architecture & `deeper_dhamma` Integration

### System Fit Inside `deeper_dhamma`

```text
+-------------------------+     +--------------------------+
|   databases/            |     |   game/ (static subsite) |
|   buddha_map.db         | --> |   Three.js 3D Diorama    |
|   buddhism_lexicon.db   |     |   Web Audio Synth        |
+-------------------------+     |   JSON Scenario Engine   |
                                +--------------------------+
                                             |
                                             v
+-------------------------+     +--------------------------+
|   dist_sites/           |     |   Portable Offline ZIP   |
|   portal/ dd/ bp/ map/  | <-- |   app/sites.json         |
|   game/  (planned)      |     |   (dynamic discovery!)   |
+-------------------------+     +--------------------------+
```

### Recommended Technical Stack

- **Renderer:** **Three.js** (self-hosted under `game/vendor/three/` — no external CDN dependency so offline play works out of the box).
- **Build Toolchain (Locked — Option A):** **Zero-Build Vanilla ES Modules** + self-hosted `three@0.170.0/build/three.module.min.js`. Matches `deeper_dhamma/map/` and `deeper_dhamma/web/` directly, requires no Node.js/npm build step, eliminates `node_modules` bloat, and reloads instantaneously via `make run` (`python tools/dev_server.py --run`) or `python main.py serve --run`. *(Clean native ES modules also migrate smoothly to Vite/TypeScript later if the project ever warrants it.)*
- **Audio:** Native **Web Audio API** procedural synthesizer (`audio_synth.js`).
- **Data-Driven Scenario Engine:** Every scenario lives in a standalone JSON file (`src/scenarios/*.json`) defining:
  - `camera_mode` (`"isometric"` | `"third_person"`) as a per-scenario (and future per-zone) camera profile — **starting with `"isometric"` for Scenario 1**, while keeping `renderer.js` cleanly parameterized so closer-intimacy future scenarios (e.g., the Kosala forest road or Kosambī monastery halls) can use `"third_person"`
  - Zone bounds, props, lighting keyframes, and `buddha_map.db` coordinates
  - NPC positions, ambient lines, and doorway scripts
  - Hindrance triggers and *Wise Reflection* lenses
  - Role-specific dialogue branches (`bhikkhu` / `bhikkhuni`)
  - Canonical citations (`sutta_id`, `acronym`, `sc_url`, `deeper_dhamma` search queries)
- **Offline Compatibility:** Compatible with `python main.py web --build --site game` and automatic discovery by the Go offline launcher (`launcher/main.go` reads `app/sites.json`).

### Planned `game/` Directory Blueprint *(Future Implementation)*

```text
deeper_dhamma/game/
├── game_design.md                    # This document (exists now)
├── index.html                        # Docked viewport shell & start/reflection overlays
├── style.css                         # Palm-leaf / terracotta parchment UI theme (light & dusk)
├── manifest.json                     # Optional PWA manifest for offline caching
├── vendor/
│   └── three/                        # Self-hosted Three.js ES module bundle
└── src/
    ├── main.js                       # Entry point, lifecycle & scenario loader
    ├── engine/
    │   ├── renderer.js               # Three.js scene, sun arc, fog & camera controller
    │   ├── diorama_builder.js        # Modular walls, stalls, trees, river & character meshes
    │   ├── procedural_textures.js    # Canvas2D hand-painted ochre/terracotta/leaf textures
    │   ├── audio_synth.js            # Procedural Web Audio ambience, footsteps & breath drone
    │   ├── controller.js             # Keyboard, click-to-walk & touch gesture input
    │   ├── mind_state.js             # Sati, Samadhi, Five Hindrances & solar-time clock
    │   └── dialogue_runner.js        # Role-aware branching dialogue & reflection card engine
    └── scenarios/
        └── savatthi_andhavana.json   # Scenario 1 (verified DB coordinates & SuttaCentral URLs)
```

*(Note: Only `game_design.md` is created in this initial step — code scaffolding awaits design approval.)*

---

## 8. Future Scenario Roadmap (Scenarios 2–6)

Once Scenario 1 proves the engine and emotional tone, the same JSON-driven diorama engine can add iconic Pāli scenarios one at a time:

| # | Working Scenario Title | Primary Text | Verified Location / Site (`buddha_map.db`) | Core Mechanic Focus |
| :-: | :--- | :--- | :--- | :--- |
| **2** | *The Road to Sunāparanta* | [`MN 145` *Puṇṇovādasutta*](https://suttacentral.net/mn145/en/sujato) | Sāvatthī (`27.5094° N, 82.0403° E`) → Sunāparanta | Escalating patience & unshakeable equanimity (*upekkhā*) |
| **3** | *The Woodland Road of Kosala* | [`MN 86` *Aṅgulimālasutta*](https://suttacentral.net/mn86/en/sujato) | Sāvatthī / Kosala forest road | Stillness vs. running; post-conversion alms round & compassion |
| **4** | *The Divided Monastery of Kosambī* | [`MN 48` *Kosambiyasutta*](https://suttacentral.net/mn48/en/sujato) | Kosambī (`25.3389° N, 81.3922° E`) | Navigating Sangha disharmony, six principles of cordiality & solitude |
| **5** | *Subhā in Jīvaka's Mango Grove* | *Therīgāthā* `Thig 14.1` *(canonical; not yet in `sutta_locations`)* | Jīvakambavana, Rājagaha (`24.9953° N, 85.4354° E`) | Bhikkhunī fearlessness, non-attachment & gentle teaching |
| **6** | *Bāhiya on the Street of Sāvatthī* | [`Ud 1.10` *Bāhiyasutta*](https://suttacentral.net/ud1.10/en/sujato) | Sāvatthī (`27.5094° N, 82.0403° E`) | Urgent bare awareness (*"in the seen, merely the seen"*) on a bustling street |

---

## 9. Implementation Milestones & Open Design Questions

### Phased Build Plan

| Phase | Milestone | Deliverable |
| :-: | :--- | :--- |
| **1** | **Greybox Diorama & Movement** | Self-hosted Three.js scene with Jetavana gate → Sāvatthī → Aciravatī → Andhavana layout, avatar walking (WASD + click/tap), camera controls, and live Dawn→Dusk solar arc. |
| **2** | **Mind-State & Complete Scenario 1** | `mind_state.js`, all 4 active practices (`[1]`–`[4]`), Hindrance perceptual weather, role selection (Bhikkhu / Bhikkhunī), full `savatthi_andhavana.json` branching encounters, and Dusk Reflection with SuttaCentral links. |
| **3** | **Art, Audio & Touch Polish** | Hand-painted procedural `Canvas2D` textures, swaying tree foliage shader, dappled Andhavana light shafts, Web Audio procedural soundscape, and responsive mobile layout polish. |
| **4** | **`deeper_dhamma` Integration** | `map.deeperdhamma.com` deep-links, `python main.py web --build --site game`, portal card, and portable offline ZIP inclusion *(optional Pāli glossary tooltips from `buddhism_lexicon.db` deferred for a future pass)*. |

### Locked Design Decisions

- **Build Toolchain (`#1`):** **Option A — Zero-Build Vanilla ES Modules** + self-hosted `three@0.170.0/build/three.module.min.js`.
- **Camera Architecture (`#2`):** Support both **`"isometric"`** and **`"third_person"`** camera profiles via scenario config (`camera_mode`). **Scenario 1 starts in `"isometric"`** diorama view.
- **Scenario 1 Pacing (`#3`):** **10–15 minutes** per single-sitting day (all 3 doorways + pre-noon meal reflection + Andhavana Māra encounter).
- **Dialogue & UI Language (`#4`):** **Plain English only for now** (no Pāli glossary tooltips in-game; canonical sutta titles and links live in the Dusk Canonical Bridge).
