'use strict';

class TimelinePlayer {
  constructor(onSelectIndex) {
    this.onSelectIndex = onSelectIndex;
    this.stops = [];
    this.phases = [];
    this.currentIndex = 0;
    this.isPlaying = false;
    this.timer = null;
    this.speeds = [0.5, 1, 2];
    this.speedIdx = 1;

    this.elPrev = document.getElementById('btn-tl-prev');
    this.elPlay = document.getElementById('btn-tl-play');
    this.elPlayIcon = document.getElementById('tl-play-icon');
    this.elPlayLabel = document.getElementById('tl-play-label');
    this.elNext = document.getElementById('btn-tl-next');
    this.elSpeed = document.getElementById('btn-tl-speed');
    this.elRange = document.getElementById('tl-range');
    this.elBands = document.getElementById('tl-phase-bands');
    this.elMeta = document.getElementById('tl-readout-meta');
    this.elTitle = document.getElementById('tl-readout-title');

    this._bindEvents();
  }

  _bindEvents() {
    this.elPrev.addEventListener('click', () => this.step(-1));
    this.elNext.addEventListener('click', () => this.step(1));
    this.elPlay.addEventListener('click', () => this.togglePlay());
    this.elSpeed.addEventListener('click', () => {
      this.speedIdx = (this.speedIdx + 1) % this.speeds.length;
      this.elSpeed.textContent = `${this.speeds[this.speedIdx]}×`;
      if (this.isPlaying) {
        this.pause();
        this.play();
      }
    });
    this.elRange.addEventListener('input', () => {
      this.pause();
      this.goTo(Number(this.elRange.value), true, { instant: true });
    });
  }

  setData(phases, stops) {
    this.phases = phases || [];
    this.stops = stops || [];
    this.elRange.min = '0';
    this.elRange.max = String(Math.max(0, this.stops.length - 1));
    this._renderPhaseBands();
  }

  _renderPhaseBands() {
    this.elBands.innerHTML = '';
    if (!this.stops.length) return;

    const counts = new Map();
    for (const s of this.stops) {
      counts.set(s.phase_slug, (counts.get(s.phase_slug) || 0) + 1);
    }

    for (const ph of this.phases) {
      const cnt = counts.get(ph.slug) || 0;
      if (!cnt) continue;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'tl-phase-band';
      btn.style.flex = String(cnt);
      btn.style.background = ph.color;
      btn.title = `${ph.title} (${ph.ages ? 'Ages ' + ph.ages : ''})`;
      btn.dataset.phase = ph.slug;
      btn.addEventListener('click', () => {
        this.pause();
        const firstIdx = this.stops.findIndex((s) => s.phase_slug === ph.slug);
        if (firstIdx >= 0) this.goTo(firstIdx);
      });
      this.elBands.appendChild(btn);
    }
  }

  goTo(idx, emit = true, options = {}) {
    if (!this.stops.length) return { walkDurationMs: 0 };
    const clamped = Math.max(0, Math.min(this.stops.length - 1, idx));
    this.currentIndex = clamped;
    this.elRange.value = String(clamped);

    const stop = this.stops[clamped];
    const ageLabel = stop.age != null ? `Age ${stop.age}` : 'Dry-season tour';
    const vassaLabel = stop.vassa != null ? ` · Vassa ${stop.vassa}` : '';
    this.elMeta.textContent = `Stop ${clamped + 1}/${this.stops.length} · ${ageLabel}${vassaLabel}`;
    this.elTitle.textContent = `${stop.place_name}: ${stop.title}`;

    for (const b of this.elBands.querySelectorAll('.tl-phase-band')) {
      b.classList.toggle('active', b.dataset.phase === stop.phase_slug);
    }

    if (emit && this.onSelectIndex) {
      return this.onSelectIndex(clamped, stop, options) || { walkDurationMs: 0 };
    }
    return { walkDurationMs: 0 };
  }

  step(delta) {
    this.pause();
    this.goTo(this.currentIndex + delta, true, { animateWalk: true, speed: 1.15 });
  }

  _advancePlayback() {
    if (!this.isPlaying) return;
    if (this.currentIndex >= this.stops.length - 1) {
      this.pause();
      return;
    }
    const speed = this.speeds[this.speedIdx];
    const res = this.goTo(this.currentIndex + 1, true, { animateWalk: true, speed });
    const walkMs = Number(res?.walkDurationMs || 0);
    const dwellMs = Math.round(750 / speed);

    if (this.currentIndex >= this.stops.length - 1) {
      this.timer = window.setTimeout(() => this.pause(), walkMs + 250);
      return;
    }
    this.timer = window.setTimeout(() => this._advancePlayback(), walkMs + dwellMs);
  }

  play() {
    if (this.isPlaying || !this.stops.length) return;
    this.isPlaying = true;
    this.elPlayIcon.textContent = 'pause';
    this.elPlayLabel.textContent = 'Pause';

    if (this.currentIndex >= this.stops.length - 1) {
      this.goTo(0, true, { instant: true });
      const speed = this.speeds[this.speedIdx];
      this.timer = window.setTimeout(() => this._advancePlayback(), Math.round(650 / speed));
      return;
    }
    // Start walking the next leg immediately when Walk Path is pressed
    this._advancePlayback();
  }

  pause() {
    if (!this.isPlaying) return;
    this.isPlaying = false;
    this.elPlayIcon.textContent = 'play_arrow';
    this.elPlayLabel.textContent = 'Walk Path';
    if (this.timer) {
      window.clearTimeout(this.timer);
      this.timer = null;
    }
  }

  togglePlay() {
    if (this.isPlaying) this.pause();
    else this.play();
  }
}

window.TimelinePlayer = TimelinePlayer;
