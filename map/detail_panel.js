'use strict';

function escHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const COLLECTION_LABELS = {
  all: 'All',
  dn: 'DN',
  mn: 'MN',
  sn: 'SN',
  an: 'AN',
  ud: 'Ud',
  snp: 'Snp',
  iti: 'Iti',
  'pli-tv-vi': 'Vinaya',
};

class DetailPanel {
  constructor(dbClient, handlers = {}) {
    this.dbClient = dbClient;
    this.handlers = handlers;

    this.elPanel = document.getElementById('detail-panel');
    this.elTitleGroup = this.elPanel.querySelector('.detail-title-group');
    this.elBadges = document.getElementById('detail-badges');
    this.elTitle = document.getElementById('detail-title');
    this.elSubtitle = document.getElementById('detail-subtitle');
    this.elScroll = document.getElementById('detail-scroll');
    this.elMobileMeta = document.getElementById('detail-mobile-meta');
    this.elMobileFullTitle = document.getElementById('detail-mobile-full-title');
    this.elBody = document.getElementById('detail-body');
    this.elHandle = document.getElementById('detail-drag-handle');
    this.elToggleSheet = document.getElementById('btn-toggle-detail-sheet');
    this.elToggleIcon = document.getElementById('detail-sheet-toggle-icon');

    this.activePlaceSlug = null;
    this.activeCollection = 'all';
    this.suttaSearchText = '';
    this.isCollapsed = window.innerWidth <= 900;
    this._userToggled = false;

    if (this.elHandle) {
      this.elHandle.addEventListener('click', () => this.toggleCollapsed());
      let touchStartY = null;
      this.elHandle.addEventListener('touchstart', (e) => {
        touchStartY = e.touches?.[0]?.clientY ?? null;
      }, { passive: true });
      this.elHandle.addEventListener('touchend', (e) => {
        if (touchStartY == null) return;
        const endY = e.changedTouches?.[0]?.clientY ?? touchStartY;
        const dy = endY - touchStartY;
        touchStartY = null;
        if (dy < -24) this.setCollapsed(false);
        else if (dy > 24) this.setCollapsed(true);
      }, { passive: true });
    }
    if (this.elToggleSheet) {
      this.elToggleSheet.addEventListener('click', (e) => {
        e.stopPropagation();
        this.toggleCollapsed();
      });
    }
    this.elTitleGroup?.addEventListener('click', () => {
      if (window.innerWidth <= 900 && this.isCollapsed) this.setCollapsed(false);
    });
    this.elPanel.addEventListener('click', () => {
      if (window.innerWidth > 900 && this.isCollapsed) this.setCollapsed(false);
    });
    window.addEventListener('resize', () => {
      if (!this._userToggled) {
        this.isCollapsed = window.innerWidth <= 900;
      }
      this._syncUI();
    });
    this._syncUI();
  }

  _syncUI() {
    const mobile = window.innerWidth <= 900;
    const collapsed = this.isCollapsed;
    this.elPanel.classList.toggle('is-collapsed', collapsed);

    if (this.elTitleGroup && this.elMobileMeta) {
      if (mobile && !collapsed) {
        if (this.elMobileFullTitle) {
          this.elMobileFullTitle.textContent = this.elTitle.textContent || '';
        }
        if (this.elBadges.parentElement !== this.elMobileMeta) {
          this.elMobileMeta.insertBefore(this.elBadges, this.elMobileFullTitle || null);
        }
        if (this.elSubtitle.parentElement !== this.elMobileMeta) {
          this.elMobileMeta.appendChild(this.elSubtitle);
        }
      } else {
        if (this.elBadges.parentElement !== this.elTitleGroup) {
          this.elTitleGroup.insertBefore(this.elBadges, this.elTitle);
        }
        if (this.elSubtitle.parentElement !== this.elTitleGroup) {
          this.elTitleGroup.appendChild(this.elSubtitle);
        }
      }
    }

    if (this.elToggleIcon) {
      if (mobile) {
        this.elToggleIcon.textContent = collapsed ? 'expand_less' : 'expand_more';
      } else {
        this.elToggleIcon.textContent = collapsed ? 'chevron_left' : 'chevron_right';
      }
    }
    if (this.elToggleSheet) {
      this.elToggleSheet.setAttribute('aria-expanded', String(!collapsed));
      this.elToggleSheet.setAttribute('aria-label', collapsed ? 'Expand details' : 'Collapse details');
    }
  }

  setCollapsed(collapsed) {
    this._userToggled = true;
    this.isCollapsed = Boolean(collapsed);
    this._syncUI();
  }

  toggleCollapsed() {
    this.setCollapsed(!this.isCollapsed);
  }

  _show() {
    this._syncUI();
    if (this.elScroll) this.elScroll.scrollTop = 0;
    this.elBody.scrollTop = 0;
  }

  _ddSearchUrl(query) {
    const rt = (typeof window !== 'undefined' && window.__OFFLINE_RUNTIME__) || null;
    const cfg = window.__SITE_CONFIG__ || {};
    const isLocal = location.hostname === '127.0.0.1' || location.hostname === 'localhost';
    const base = (rt && rt.ddUrl)
      ? rt.ddUrl
      : (isLocal && cfg.localDdPort)
        ? `${location.protocol}//${location.hostname}:${cfg.localDdPort}/`
        : (cfg.ddUrl || 'https://dd.deeperdhamma.com/');
    return `${base}#search?q=${encodeURIComponent(query)}`;
  }

  _stratumLabel(stratum) {
    if (!stratum) return 'Source';
    if (stratum.includes('traditional_location')) return 'Canon Event · Trad. Location';
    if (stratum.includes('traditional_timing')) return 'Canon Event · Trad. Timing';
    if (stratum.includes('canon') && stratum.includes('commentary')) return 'Canon + Commentary';
    if (stratum.includes('canon')) return 'Pāli Canon';
    if (stratum.includes('cosmological')) return 'Commentary (Cosmological)';
    return 'Pāli Commentary';
  }

  async showStop(stop, place) {
    this._show();
    const badges = [];
    badges.push(`<span class="badge" style="background:${escHtml(stop.phase_color)}26;color:${escHtml(stop.phase_color)}">${escHtml(stop.phase_title)}</span>`);
    badges.push(`<span class="badge badge-canon">${escHtml(this._stratumLabel(stop.source_stratum))}</span>`);
    if (stop.age != null) badges.push(`<span class="badge">Age ${escHtml(stop.age)}</span>`);
    if (stop.vassa != null) badges.push(`<span class="badge badge-medium">Vassa ${escHtml(stop.vassa)}</span>`);
    if (place && place.coord_confidence) {
      badges.push(window.renderLocationConfidenceBadge(place.coord_confidence));
    }

    this.elBadges.innerHTML = badges.join('');
    this.elTitle.textContent = stop.title;
    this.elSubtitle.textContent = `${stop.place_name}${stop.modern_name ? ' · ' + stop.modern_name : ''}`;
    if (this.elMobileFullTitle) this.elMobileFullTitle.textContent = stop.title;

    const people = (stop.people_met || []).length
      ? `<div class="detail-section"><h3>Key Figures</h3><div class="detail-note-box">${stop.people_met.map(escHtml).join(' · ')}</div></div>`
      : '';

    const stopSuttas = (stop.suttas || []).length
      ? `<div class="detail-section"><h3>Primary Canonical References</h3><div class="sutta-list">${stop.suttas.map((s) => this._renderSuttaCard(s)).join('')}</div></div>`
      : '';

    const idNote = (place && place.identification_notes)
      ? `<div class="detail-section"><h3>Geographical Identification</h3><div class="detail-note-box">${escHtml(place.identification_notes)}</div></div>`
      : '';

    this.elBody.innerHTML = `
      <div class="detail-section">
        <h3>${escHtml(stop.time_note || 'Chronological Event')}</h3>
        <div class="detail-note-box">${escHtml(stop.summary)}</div>
      </div>
      ${people}
      ${stopSuttas}
      ${idNote}
      <div class="detail-section" id="place-suttas-container"></div>
    `;

    if (place && place.sutta_count > 0) {
      await this._loadPlaceSuttas(place.slug, place.pali_name, place.sutta_count);
    }
  }

  async showPlace(place, stopsAtPlace = []) {
    this._show();
    const badges = [
      `<span class="badge">${escHtml(place.category.replace(/_/g, ' '))}</span>`,
    ];
    if (place.coord_confidence) {
      badges.push(window.renderLocationConfidenceBadge(place.coord_confidence));
    }
    if (place.polity) badges.push(`<span class="badge badge-canon">${escHtml(place.polity)}</span>`);

    this.elBadges.innerHTML = badges.join('');
    this.elTitle.textContent = place.pali_name;
    this.elSubtitle.textContent = place.modern_name || `${place.lat.toFixed(4)}° N, ${place.lng.toFixed(4)}° E`;
    if (this.elMobileFullTitle) this.elMobileFullTitle.textContent = place.pali_name;

    const vassas = place.vassas_spent || [];
    const vassasHtml = vassas.length
      ? `<div class="detail-section"><h3>Rains Retreats Spent Here (${vassas.length})</h3><div class="vassa-chips">${vassas.map((v) => `<button type="button" class="vassa-chip-btn" data-vassa="${v}">Vassa ${v}</button>`).join('')}</div></div>`
      : '';

    const stopsHtml = stopsAtPlace.length
      ? `<div class="detail-section"><h3>Timeline Appearances (${stopsAtPlace.length})</h3><div class="vassa-chips">${stopsAtPlace.map((s) => `<button type="button" class="vassa-chip-btn" data-stop="${escHtml(s.slug)}">#${s.sequence_order} ${escHtml(s.title)}</button>`).join('')}</div></div>`
      : '';

    const dppnHtml = place.dppn_summary
      ? `<div class="detail-section"><h3>Historical &amp; DPPN Summary</h3><div class="detail-note-box">${escHtml(place.dppn_summary)}</div></div>`
      : '';

    const notesHtml = place.identification_notes
      ? `<div class="detail-section"><h3>Archaeological &amp; Textual Notes</h3><div class="detail-note-box">${escHtml(place.identification_notes)}</div></div>`
      : '';

    this.elBody.innerHTML = `
      ${vassasHtml}
      ${stopsHtml}
      ${notesHtml}
      ${dppnHtml}
      <div class="detail-section" id="place-suttas-container"></div>
    `;

    this.elBody.querySelectorAll('[data-vassa]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (this.handlers.onSelectVassa) this.handlers.onSelectVassa(Number(btn.dataset.vassa));
      });
    });
    this.elBody.querySelectorAll('[data-stop]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (this.handlers.onSelectStopSlug) this.handlers.onSelectStopSlug(btn.dataset.stop);
      });
    });

    if (place.sutta_count > 0) {
      await this._loadPlaceSuttas(place.slug, place.pali_name, place.sutta_count);
    } else {
      const container = document.getElementById('place-suttas-container');
      if (container) {
        container.innerHTML = `<h3>Localized Discourses</h3><div class="detail-note-box">No discourses in the SuttaCentral Nikāya/Vinaya opening nidānas are explicitly set here.</div>`;
      }
    }
  }

  showVassa(vassaObj, place) {
    this._show();
    const badges = [
      `<span class="badge badge-medium">Vassa ${vassaObj.vassa} of 45</span>`,
      `<span class="badge">Age ${vassaObj.buddha_age}</span>`,
      `<span class="badge badge-canon">${escHtml(this._stratumLabel(vassaObj.source_stratum))}</span>`,
    ];
    this.elBadges.innerHTML = badges.join('');
    this.elTitle.textContent = vassaObj.english_location;
    this.elSubtitle.textContent = vassaObj.pali_location;
    if (this.elMobileFullTitle) this.elMobileFullTitle.textContent = vassaObj.english_location;

    const refsHtml = (vassaObj.text_refs || []).length
      ? `<div class="detail-section"><h3>Associated Canonical Texts</h3><div class="sutta-list">${vassaObj.text_refs.map((s) => this._renderSuttaCard(s)).join('')}</div></div>`
      : '';

    const jumpPlaceHtml = place
      ? `<div class="detail-section"><button type="button" class="vassa-chip-btn" id="btn-inspect-vassa-place">Inspect ${escHtml(place.pali_name)} (${place.sutta_count} suttas) →</button></div>`
      : '';

    this.elBody.innerHTML = `
      <div class="detail-section">
        <h3>Rains Retreat Notes</h3>
        <div class="detail-note-box">${escHtml(vassaObj.notes || 'Recorded in Madhuratthavilāsinī (Buddhavaṁsa Commentary).')}</div>
      </div>
      ${jumpPlaceHtml}
      ${refsHtml}
    `;

    const jumpBtn = document.getElementById('btn-inspect-vassa-place');
    if (jumpBtn && place && this.handlers.onSelectPlace) {
      jumpBtn.addEventListener('click', () => this.handlers.onSelectPlace(place.slug));
    }
  }

  showPolity(polity) {
    this._show();
    this.elBadges.innerHTML = [
      `<span class="badge badge-canon">${escHtml(polity.layer)}</span>`,
      `<span class="badge">${escHtml(polity.governance_type.replace(/_/g, ' '))}</span>`,
    ].join('');
    this.elTitle.textContent = polity.pali_name;
    this.elSubtitle.textContent = polity.capital ? `Capital: ${polity.capital}` : 'Ancient Region / Territory';
    if (this.elMobileFullTitle) this.elMobileFullTitle.textContent = polity.pali_name;

    this.elBody.innerHTML = `
      ${polity.rulers ? `<div class="detail-section"><h3>Rulers / Assembly in the Buddha's Time</h3><div class="detail-note-box">${escHtml(polity.rulers)}</div></div>` : ''}
      ${polity.dppn_summary ? `<div class="detail-section"><h3>DPPN Summary</h3><div class="detail-note-box">${escHtml(polity.dppn_summary)}</div></div>` : ''}
      ${polity.capital_place_slug ? `<div class="detail-section"><button type="button" class="vassa-chip-btn" id="btn-open-capital">Inspect Capital (${escHtml(polity.capital)}) →</button></div>` : ''}
    `;

    const btn = document.getElementById('btn-open-capital');
    if (btn && this.handlers.onSelectPlace) {
      btn.addEventListener('click', () => this.handlers.onSelectPlace(polity.capital_place_slug));
    }
  }

  showRoute(route) {
    this._show();
    const wps = JSON.parse(route.waypoints_json || '[]');
    const refs = JSON.parse(route.source_refs_json || '[]');
    this.elBadges.innerHTML = [
      `<span class="badge" style="background:${escHtml(route.color)}28;color:${escHtml(route.color)}">${route.is_buddha_journey ? 'Buddha Journey' : 'Reference Route'}</span>`,
      route.total_km ? `<span class="badge">~${escHtml(route.total_km)} km straight-line</span>` : '',
    ].join('');
    this.elTitle.textContent = route.name;
    this.elSubtitle.textContent = refs.join(' · ');
    if (this.elMobileFullTitle) this.elMobileFullTitle.textContent = route.name;

    const wpHtml = wps.map((w, i) => `
      <button type="button" class="list-card" data-wp-place="${escHtml(w.place_id)}">
        <div class="list-card-top">
          <span>#${w.order || i + 1}</span>
          <span>${w.straight_line_km_from_prev ? `+${w.straight_line_km_from_prev} km` : (w.straight_line_km_from_kusinara ? `${w.straight_line_km_from_kusinara} km` : 'Start')}</span>
        </div>
        <div class="list-card-title">${escHtml(w.pali_name || w.recipient)}</div>
        ${w.recipient ? `<div class="list-card-sub">${escHtml(w.recipient)}</div>` : ''}
      </button>
    `).join('');

    this.elBody.innerHTML = `
      <div class="detail-section">
        <h3>Route Overview</h3>
        <div class="detail-note-box">${escHtml(route.description)}</div>
      </div>
      <div class="detail-section">
        <h3>Waypoints (${wps.length})</h3>
        <div class="sutta-list">${wpHtml}</div>
      </div>
    `;

    this.elBody.querySelectorAll('[data-wp-place]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (this.handlers.onSelectPlace) this.handlers.onSelectPlace(btn.dataset.wpPlace);
      });
    });
  }

  async _loadPlaceSuttas(placeSlug, placeName, totalCount) {
    this.activePlaceSlug = placeSlug;
    this.activeCollection = 'all';
    this.suttaSearchText = '';
    const container = document.getElementById('place-suttas-container');
    if (!container) return;

    container.innerHTML = `<h3>Localized Discourses (${totalCount})</h3><div class="detail-note-box">Querying SQLite WASM...</div>`;
    await this._refreshPlaceSuttas(placeSlug, placeName, totalCount);
  }

  async _refreshPlaceSuttas(placeSlug, placeName, totalCount) {
    const container = document.getElementById('place-suttas-container');
    if (!container || this.activePlaceSlug !== placeSlug) return;

    const { rows, counts } = await this.dbClient.getPlaceSuttas(
      placeSlug,
      this.activeCollection,
      this.suttaSearchText
    );

    const colPills = [
      `<button type="button" class="sutta-col-btn ${this.activeCollection === 'all' ? 'active' : ''}" data-col="all">All (${totalCount})</button>`,
      ...counts.map((c) => `
        <button type="button" class="sutta-col-btn ${this.activeCollection === c.collection ? 'active' : ''}" data-col="${escHtml(c.collection)}">
          ${escHtml(COLLECTION_LABELS[c.collection] || c.collection.toUpperCase())} (${c.cnt})
        </button>
      `),
    ].join('');

    const ddPlaceHref = this._ddSearchUrl(placeName);

    container.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:0.5rem;margin-bottom:0.4rem;">
        <h3 style="margin:0;">Localized Discourses (${totalCount})</h3>
        <a href="${escHtml(ddPlaceHref)}" target="_blank" rel="noopener noreferrer" style="font-size:0.71rem;color:var(--accent-saffron-light);text-decoration:none;">Search BSWA Talks ↗</a>
      </div>
      <div class="sutta-filters">${colPills}</div>
      <div class="search-box" style="margin-bottom:0.5rem;">
        <span class="material-symbols-outlined search-ico" aria-hidden="true">filter_list</span>
        <input type="search" id="detail-sutta-filter" value="${escHtml(this.suttaSearchText)}" placeholder="Filter discourses here...">
      </div>
      <div class="sutta-list" id="detail-sutta-list">
        ${rows.map((s) => this._renderSuttaCard(s)).join('') || '<div class="detail-note-box">No matching discourses in this filter.</div>'}
      </div>
    `;

    container.querySelectorAll('.sutta-col-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.activeCollection = btn.dataset.col;
        this._refreshPlaceSuttas(placeSlug, placeName, totalCount);
      });
    });

    const input = document.getElementById('detail-sutta-filter');
    if (input) {
      input.addEventListener('input', () => {
        this.suttaSearchText = input.value;
        this._refreshPlaceSuttas(placeSlug, placeName, totalCount);
      });
    }
  }

  _renderSuttaCard(s) {
    const ddUrl = this._ddSearchUrl(s.acronym || s.sutta_id);
    const mentionBadge = s.setting_type === 'mention'
      ? ' <span class="badge" style="font-size:0.65rem;padding:0.05rem 0.35rem;opacity:0.8;" title="Biographical mention rather than discourse setting">Mention</span>'
      : '';
    return `
      <div class="sutta-item">
        <div class="sutta-item-head">
          <span class="sutta-acronym">${escHtml(s.acronym || s.sutta_id.toUpperCase())}${mentionBadge}</span>
          <span class="sutta-links">
            <a href="${escHtml(ddUrl)}" target="_blank" rel="noopener noreferrer">Deeper Dhamma ↗</a>
            ${s.sc_url ? `<a href="${escHtml(s.sc_url)}" target="_blank" rel="noopener noreferrer">SuttaCentral ↗</a>` : ''}
          </span>
        </div>
        <div class="sutta-title">${escHtml(s.title)}</div>
        ${s.opening_setting ? `<div class="sutta-setting">${escHtml(s.opening_setting)}</div>` : ''}
      </div>
    `;
  }
}

window.DetailPanel = DetailPanel;
