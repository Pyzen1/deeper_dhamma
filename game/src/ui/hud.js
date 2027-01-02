/**
 * Terrain View HUD DOM controller: location selector, landmark chips, posture/role/camera
 * controls, sun time-of-day slider, minimap caption, and Pose Studio deep-link syncing.
 */

export function timeLabel(t) {
  if (t < 0.22) return "Dawn";
  if (t < 0.45) return "Morning";
  if (t < 0.62) return "Noon";
  if (t < 0.84) return "Afternoon";
  return "Dusk";
}

export function shortChipLabel(label) {
  const cleaned = String(label || "").replace(/\s*&\s*$/, "").trim();
  if (cleaned.length <= 18) return cleaned;
  const words = cleaned.split(/\s+/).filter(Boolean);
  const keep = [];
  for (const w of words) {
    if (keep.length >= 1 && (w === "&" || w === "of" || w === "and")) break;
    const next = [...keep, w].join(" ");
    if (next.length > 18 && keep.length >= 1) break;
    keep.push(w);
  }
  return keep.join(" ").replace(/\s*&\s*$/, "");
}

export function createTerrainHud({
  archetypes,
  locations,
  postureList,
  initialPosture,
  onSelectLocation,
  onTimeChange,
  onSelectPosture,
  onToggleBowlFill,
  onToggleRole,
  onToggleCamera,
  onToggleAudio,
  onJumpLandmark,
  qualityState,
  onSelectQuality,
}) {
  const locationSelect = document.getElementById("location-select");
  const landmarkChips = document.getElementById("landmark-chips");
  const zoneLabel = document.getElementById("zone-label");
  const timeText = document.getElementById("time-label");
  const timeSlider = document.getElementById("time-slider");
  const postureSelect = document.getElementById("posture-select");
  const btnBowlFill = document.getElementById("btn-bowl-fill");
  const btnRole = document.getElementById("btn-role");
  const btnCamera = document.getElementById("btn-camera");
  const btnAudio = document.getElementById("btn-audio");
  const qualitySelect = document.getElementById("quality-select");
  const linkPoseStudio = document.getElementById("link-pose-studio");
  const minimapLabel = document.getElementById("minimap-label");

  // Populate location selector grouped by terrain archetype
  const regionGroups = new Map();
  for (const arch of Object.values(archetypes)) {
    const og = document.createElement("optgroup");
    og.label = arch.label;
    locationSelect.appendChild(og);
    regionGroups.set(arch.id, og);
  }
  for (const loc of locations) {
    const opt = document.createElement("option");
    opt.value = loc.placeSlug;
    opt.textContent = loc.placeName;
    const og = regionGroups.get(loc.archetypeId) || locationSelect;
    og.appendChild(opt);
  }

  if (postureSelect) {
    for (const p of postureList) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      postureSelect.appendChild(opt);
    }
    postureSelect.value = initialPosture;
  }

  if (qualitySelect && qualityState) {
    const detLabel = qualityState.detectedId === "high" ? "High" : qualityState.detectedId === "low" ? "Low" : "Med";
    for (const [val, lbl] of [
      ["auto", `Auto (${detLabel})`],
      ["high", "High"],
      ["medium", "Med"],
      ["low", "Low"],
    ]) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = lbl;
      qualitySelect.appendChild(opt);
    }
    qualitySelect.value = qualityState.mode;
    qualitySelect.addEventListener("change", () => onSelectQuality?.(qualitySelect.value));
  }

  locationSelect.addEventListener("change", () => onSelectLocation?.(locationSelect.value));
  timeSlider.addEventListener("input", () => {
    const t = parseFloat(timeSlider.value);
    timeText.textContent = timeLabel(t);
    onTimeChange?.(t);
  });
  postureSelect?.addEventListener("change", () => onSelectPosture?.(postureSelect.value));
  btnBowlFill?.addEventListener("click", () => onToggleBowlFill?.());
  btnRole?.addEventListener("click", () => onToggleRole?.());
  btnCamera?.addEventListener("click", () => onToggleCamera?.());
  btnAudio?.addEventListener("click", () => onToggleAudio?.());

  function renderLandmarkChips(recipe) {
    landmarkChips.innerHTML = "";
    for (const zObj of recipe.zones || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip";
      btn.textContent = shortChipLabel(zObj.label);
      btn.title = zObj.label;
      btn.addEventListener("click", () => onJumpLandmark?.(zObj));
      landmarkChips.appendChild(btn);
    }
  }

  return {
    getInitialTimeOfDay: () => parseFloat(timeSlider.value),
    setLocation: (recipe) => {
      locationSelect.value = recipe.placeSlug;
      minimapLabel.textContent = recipe.placeName;
      renderLandmarkChips(recipe);
    },
    setZoneLabel: (label) => {
      zoneLabel.textContent = label;
    },
    setTimeOfDay: (t) => {
      timeSlider.value = String(t);
      timeText.textContent = timeLabel(t);
    },
    setPostureValue: (postureId) => {
      if (postureSelect) postureSelect.value = postureId;
    },
    setRoleLabel: (label) => {
      if (btnRole) btnRole.textContent = label;
    },
    setCameraLabel: (mode) => {
      if (btnCamera) btnCamera.textContent = mode === "isometric" ? "Iso" : "Follow";
    },
    setAudioMuted: (muted) => {
      if (!btnAudio) return;
      btnAudio.textContent = muted ? "Muted" : "Sound";
      btnAudio.classList.toggle("chip-accent", !muted);
    },
    setQualityMode: (mode) => {
      if (qualitySelect) qualitySelect.value = mode;
    },
    syncBowlAndStudioLink: (role, posture, bowlFilled) => {
      if (btnBowlFill) {
        btnBowlFill.style.display = posture === "alms" ? "inline-flex" : "none";
        btnBowlFill.textContent = bowlFilled ? "Empty Bowl" : "Fill Bowl";
      }
      if (linkPoseStudio) {
        const roleQ = role === "bhikkhuni" ? "nun" : "monk";
        linkPoseStudio.href = `./pose_editor.html?role=${roleQ}&posture=${encodeURIComponent(posture)}`;
      }
    },
  };
}
