/**
 * Zero-asset procedural Web Audio API soundscape for The Awakened One: Path of the Buddha.
 *   - Biome-adapted wind/foliage rustle (looping pink noise + bandpass filter + dual LFO sway)
 *   - Proximity-based river / tank water murmur (silent on dry nullahs)
 *   - Subtle settlement murmur (mahanagara / nigama outside deep forest)
 *   - Time-of-day wildlife calls (songbirds, koel, dusk/arid crickets)
 *   - Stride-synced dry earth / path / wood footsteps & shallow-water wading splashes
 *   - Soft contemplative bronze singing-bowl / gong cues
 */

const MUTE_STORAGE_KEY = "patipada_audio_muted";

const BIOME_AUDIO = {
  terai_sal_foothills: { windFreq: 420, windQ: 0.72, windBase: 0.085, birdRate: 1.15, koel: true, crickets: false },
  kosala_monastery_park: { windFreq: 380, windQ: 0.68, windBase: 0.080, birdRate: 1.10, koel: true, crickets: false },
  magadha_quartzite_hills: { windFreq: 560, windQ: 0.95, windBase: 0.115, birdRate: 0.65, koel: false, crickets: false },
  uruvela_braided_sandbank: { windFreq: 520, windQ: 0.85, windBase: 0.095, birdRate: 0.75, koel: false, crickets: false },
  middle_ganga_kankar_bluff: { windFreq: 490, windQ: 0.80, windBase: 0.090, birdRate: 0.85, koel: false, crickets: false },
  gangetic_diara_confluence: { windFreq: 410, windQ: 0.65, windBase: 0.092, birdRate: 1.05, koel: true, crickets: false },
  western_doab_arid_scrub: { windFreq: 680, windQ: 1.10, windBase: 0.110, birdRate: 0.55, koel: false, crickets: true },
  malla_sal_river_ford: { windFreq: 390, windQ: 0.70, windBase: 0.082, birdRate: 1.15, koel: true, crickets: false },
};

function clamp01(v) {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function smoothstep(edge0, edge1, x) {
  const t = clamp01((x - edge0) / (edge1 - edge0));
  return t * t * (3 - 2 * t);
}

function loadMutedPreference() {
  try {
    return window.localStorage.getItem(MUTE_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

function saveMutedPreference(muted) {
  try {
    window.localStorage.setItem(MUTE_STORAGE_KEY, muted ? "1" : "0");
  } catch {
    // ignore storage restrictions
  }
}

function createPinkNoiseBuffer(ctx, seconds = 4.0) {
  const length = Math.max(1024, Math.floor(ctx.sampleRate * seconds));
  const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
  const data = buffer.getChannelData(0);
  // Paul Kellet refined pink-noise filter
  let b0 = 0;
  let b1 = 0;
  let b2 = 0;
  let b3 = 0;
  let b4 = 0;
  let b5 = 0;
  let b6 = 0;
  for (let i = 0; i < length; i++) {
    const white = Math.random() * 2 - 1;
    b0 = 0.99886 * b0 + white * 0.0555179;
    b1 = 0.99332 * b1 + white * 0.0750759;
    b2 = 0.96900 * b2 + white * 0.1538520;
    b3 = 0.86650 * b3 + white * 0.3104856;
    b4 = 0.55000 * b4 + white * 0.5329522;
    b5 = -0.7616 * b5 - white * 0.0168980;
    data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.085;
    b6 = white * 0.115926;
  }
  return buffer;
}

export function createSoundscape({ initialMuted = null } = {}) {
  let muted = initialMuted === null ? loadMutedPreference() : Boolean(initialMuted);
  /** @type {AudioContext|null} */
  let ctx = null;
  let noiseBuf = null;
  let masterGain = null;
  let windFilter = null;
  let windGain = null;
  let waterGain = null;
  let settlementGain = null;
  let sources = [];

  let activeBiome = "kosala_monastery_park";
  let activeTier = "wilderness";
  let activeAridity = 0.22;
  let hasAmbientWater = true;

  let curWindLevel = 0;
  let curWaterLevel = 0;
  let curSettlementLevel = 0;
  let stepAccum = 0;
  let stepCount = 0;
  let nextWildlifeAt = 3.5;

  function applyMasterGain() {
    if (!ctx || !masterGain) return;
    const now = ctx.currentTime;
    masterGain.gain.cancelScheduledValues(now);
    masterGain.gain.setTargetAtTime(muted ? 0.0 : 0.72, now, 0.08);
  }

  function applyBiomeFilters() {
    if (!ctx || !windFilter) return;
    const cfg = BIOME_AUDIO[activeBiome] || BIOME_AUDIO.kosala_monastery_park;
    const now = ctx.currentTime;
    windFilter.frequency.setTargetAtTime(cfg.windFreq, now, 0.35);
    windFilter.Q.setTargetAtTime(cfg.windQ, now, 0.35);
  }

  function ensureContext() {
    if (ctx) return true;
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtor) return false;
    try {
      ctx = new AudioCtor();
      noiseBuf = createPinkNoiseBuffer(ctx, 4.0);

      masterGain = ctx.createGain();
      masterGain.gain.value = muted ? 0.0 : 0.72;
      masterGain.connect(ctx.destination);

      // 1. Wind / foliage channel
      const windSrc = ctx.createBufferSource();
      windSrc.buffer = noiseBuf;
      windSrc.loop = true;
      windFilter = ctx.createBiquadFilter();
      windFilter.type = "bandpass";
      windGain = ctx.createGain();
      windGain.gain.value = 0;
      windSrc.connect(windFilter);
      windFilter.connect(windGain);
      windGain.connect(masterGain);
      windSrc.start();

      // 2. Water murmur channel (proximity scaled)
      const waterSrc = ctx.createBufferSource();
      waterSrc.buffer = noiseBuf;
      waterSrc.loop = true;
      waterSrc.loopStart = 0.7;
      const waterBp = ctx.createBiquadFilter();
      waterBp.type = "bandpass";
      waterBp.frequency.value = 650;
      waterBp.Q.value = 0.9;
      const waterLp = ctx.createBiquadFilter();
      waterLp.type = "lowpass";
      waterLp.frequency.value = 1800;
      waterGain = ctx.createGain();
      waterGain.gain.value = 0;
      waterSrc.connect(waterBp);
      waterBp.connect(waterLp);
      waterLp.connect(waterGain);
      waterGain.connect(masterGain);
      waterSrc.start();

      // 3. Soft settlement murmur channel
      const settleSrc = ctx.createBufferSource();
      settleSrc.buffer = noiseBuf;
      settleSrc.loop = true;
      settleSrc.loopStart = 1.9;
      const settleBp = ctx.createBiquadFilter();
      settleBp.type = "bandpass";
      settleBp.frequency.value = 320;
      settleBp.Q.value = 1.6;
      settlementGain = ctx.createGain();
      settlementGain.gain.value = 0;
      settleSrc.connect(settleBp);
      settleBp.connect(settlementGain);
      settlementGain.connect(masterGain);
      settleSrc.start();

      sources = [windSrc, waterSrc, settleSrc];
      applyBiomeFilters();
      return true;
    } catch {
      ctx = null;
      return false;
    }
  }

  function unlock() {
    if (!ensureContext() || !ctx) return false;
    if (ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    applyMasterGain();
    return ctx.state === "running";
  }

  function setMuted(nextMuted, persist = true) {
    muted = Boolean(nextMuted);
    if (persist) saveMutedPreference(muted);
    if (!muted) unlock();
    applyMasterGain();
    return muted;
  }

  function toggleMute() {
    return setMuted(!muted, true);
  }

  function setLocation(recipe) {
    if (!recipe) return;
    activeBiome = recipe.archetypeId || "kosala_monastery_park";
    activeTier = recipe.settlement?.tier || "wilderness";
    activeAridity = recipe.palette?.aridity ?? 0.22;
    hasAmbientWater = recipe.water?.mode !== "dry_nullah_or_tanks" || Boolean(recipe.water?.hasTank);
    applyBiomeFilters();
    if (ctx && ctx.state === "running" && !muted) {
      playGong(196, 0.032);
    }
  }

  function createPanner() {
    if (!ctx || typeof ctx.createStereoPanner !== "function") return masterGain;
    const p = ctx.createStereoPanner();
    p.pan.value = (Math.random() - 0.5) * 1.2;
    p.connect(masterGain);
    return p;
  }

  function playSongbird() {
    if (!ctx || !masterGain) return;
    const now = ctx.currentTime;
    const dest = createPanner();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    const baseFreq = 1800 + Math.random() * 1100;
    const dur = 0.09 + Math.random() * 0.06;
    osc.frequency.setValueAtTime(baseFreq, now);
    osc.frequency.exponentialRampToValueAtTime(baseFreq * (1.18 + Math.random() * 0.22), now + dur * 0.45);
    osc.frequency.exponentialRampToValueAtTime(baseFreq * 0.92, now + dur);

    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.022, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);

    osc.connect(gain);
    gain.connect(dest);
    osc.start(now);
    osc.stop(now + dur + 0.02);
  }

  function playKoelCall() {
    if (!ctx || !masterGain) return;
    const now = ctx.currentTime;
    const dest = createPanner();
    for (const [offset, freq, dur] of [
      [0.0, 660, 0.22],
      [0.28, 880, 0.34],
    ]) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq * 0.96, now + offset);
      osc.frequency.exponentialRampToValueAtTime(freq * 1.03, now + offset + dur * 0.7);
      gain.gain.setValueAtTime(0.0001, now + offset);
      gain.gain.exponentialRampToValueAtTime(0.026, now + offset + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + dur);
      osc.connect(gain);
      gain.connect(dest);
      osc.start(now + offset);
      osc.stop(now + offset + dur + 0.03);
    }
  }

  function playCricketShimmer() {
    if (!ctx || !masterGain) return;
    const now = ctx.currentTime;
    const dest = createPanner();
    const osc = ctx.createOscillator();
    const lfo = ctx.createOscillator();
    const lfoGain = ctx.createGain();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = 4050 + Math.random() * 250;
    lfo.type = "sine";
    lfo.frequency.value = 18;
    lfoGain.gain.value = 0.005;
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(0.006, now + 0.14);
    gain.gain.linearRampToValueAtTime(0.0001, now + 0.85);
    lfo.connect(lfoGain);
    lfoGain.connect(gain.gain);
    osc.connect(gain);
    gain.connect(dest);
    osc.start(now);
    lfo.start(now);
    osc.stop(now + 0.88);
    lfo.stop(now + 0.88);
  }

  function playFootstep(surfaceKind, isRunning) {
    stepCount += 1;
    if (!ctx || !masterGain || !noiseBuf || ctx.state !== "running" || muted) return;
    const now = ctx.currentTime;
    const volScale = isRunning ? 1.35 : 0.9;

    if (surfaceKind === "water") {
      const src = ctx.createBufferSource();
      src.buffer = noiseBuf;
      src.loop = false;
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(1200 + Math.random() * 1400, now);
      bp.Q.value = 1.2;
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(0.068 * volScale, now + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.115);
      src.connect(bp);
      bp.connect(gain);
      gain.connect(masterGain);
      src.start(now, Math.random() * 2.5, 0.14);

      const drop = ctx.createOscillator();
      const dGain = ctx.createGain();
      drop.type = "sine";
      drop.frequency.setValueAtTime(420, now + 0.01);
      drop.frequency.exponentialRampToValueAtTime(780, now + 0.075);
      dGain.gain.setValueAtTime(0.0001, now + 0.01);
      dGain.gain.linearRampToValueAtTime(0.018 * volScale, now + 0.025);
      dGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.085);
      drop.connect(dGain);
      dGain.connect(masterGain);
      drop.start(now + 0.01);
      drop.stop(now + 0.095);
      return;
    }

    const src = ctx.createBufferSource();
    src.buffer = noiseBuf;
    src.loop = false;
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    const baseF = surfaceKind === "wood" ? 960 : surfaceKind === "path" ? 780 : 600;
    bp.frequency.value = baseF + Math.random() * 240;
    bp.Q.value = surfaceKind === "wood" ? 1.8 : 1.0;
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime((surfaceKind === "wood" ? 0.052 : 0.042) * volScale, now + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.045);
    src.connect(bp);
    bp.connect(gain);
    gain.connect(masterGain);
    src.start(now, Math.random() * 2.5, 0.06);

    const thump = ctx.createOscillator();
    const tGain = ctx.createGain();
    thump.type = "sine";
    thump.frequency.setValueAtTime(surfaceKind === "wood" ? 128 : 95, now);
    thump.frequency.exponentialRampToValueAtTime(48, now + 0.042);
    tGain.gain.setValueAtTime(0.0001, now);
    tGain.gain.linearRampToValueAtTime(0.028 * volScale, now + 0.005);
    tGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.048);
    thump.connect(tGain);
    tGain.connect(masterGain);
    thump.start(now);
    thump.stop(now + 0.055);
  }

  function playGong(freq = 220, peakGain = 0.055) {
    if (!ctx || !masterGain || ctx.state !== "running" || muted) return;
    const now = ctx.currentTime;
    const partials = [
      [1.0, 1.0, 2.4],
      [2.76, 0.34, 1.8],
      [5.40, 0.14, 1.1],
    ];
    for (const [ratio, relAmp, dur] of partials) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq * ratio, now);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(peakGain * relAmp, now + 0.018);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur);
      osc.connect(gain);
      gain.connect(masterGain);
      osc.start(now);
      osc.stop(now + dur + 0.05);
    }
  }

  function update({
    elapsed = 0,
    timeOfDay = 0.34,
    zoneId = "",
    distanceDelta = 0,
    speed = 0,
    waterDepth = 0,
    waterSignedDist = 999,
    surfaceKind = "earth",
  }) {
    const cfg = BIOME_AUDIO[activeBiome] || BIOME_AUDIO.kosala_monastery_park;
    const gust = 0.78 + 0.18 * Math.sin(elapsed * 0.21) + 0.10 * Math.sin(elapsed * 0.57 + 1.3);
    curWindLevel = cfg.windBase * gust * (zoneId === "andhavana" ? 1.25 : 1.0);

    const waterProx = hasAmbientWater ? smoothstep(38, 2, waterSignedDist) : 0;
    curWaterLevel = waterProx * 0.125;

    const inCity = (activeTier === "mahanagara" || activeTier === "nigama") && zoneId !== "andhavana";
    curSettlementLevel = inCity ? (activeTier === "mahanagara" ? 0.042 : 0.024) : 0.0;

    if (ctx && ctx.state === "running" && windGain && waterGain && settlementGain) {
      const now = ctx.currentTime;
      windGain.gain.setTargetAtTime(curWindLevel, now, 0.22);
      waterGain.gain.setTargetAtTime(curWaterLevel, now, 0.22);
      settlementGain.gain.setTargetAtTime(curSettlementLevel, now, 0.35);

      if (!muted && elapsed >= nextWildlifeAt) {
        const delay = (3.5 + Math.random() * 5.5) / Math.max(0.4, cfg.birdRate);
        nextWildlifeAt = elapsed + delay;
        const r = Math.random();
        const isDuskOrArid = timeOfDay > 0.78 || activeAridity > 0.6 || cfg.crickets;
        if (isDuskOrArid && r < 0.36) {
          playCricketShimmer();
        } else if (cfg.koel && (timeOfDay < 0.45 || timeOfDay > 0.72) && r < 0.52) {
          playKoelCall();
        } else {
          playSongbird();
        }
      }
    }

    if (distanceDelta > 0.001 && speed > 0.18) {
      const isRun = speed >= 6.4;
      const stride = isRun ? 1.05 : 0.78;
      stepAccum += distanceDelta;
      if (stepAccum >= stride) {
        stepAccum -= stride;
        const surf = waterDepth > 0.04 ? "water" : surfaceKind;
        playFootstep(surf, isRun);
      }
    } else if (speed < 0.08) {
      stepAccum = Math.min(stepAccum, 0.35);
    }
  }

  function getState() {
    return {
      initialized: Boolean(ctx),
      muted,
      biome: activeBiome,
      windGain: Number(curWindLevel.toFixed(4)),
      waterGain: Number(curWaterLevel.toFixed(4)),
      settlementGain: Number(curSettlementLevel.toFixed(4)),
      stepCount,
    };
  }

  function dispose() {
    for (const s of sources) {
      try { s.stop(); } catch { /* ignore */ }
    }
    sources = [];
    if (ctx) {
      ctx.close().catch(() => {});
      ctx = null;
    }
  }

  return {
    unlock,
    setMuted,
    toggleMute,
    setLocation,
    playGong,
    update,
    getState,
    dispose,
  };
}
