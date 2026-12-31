'use strict';

(function () {
  function escHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  const state = {
    bundle: null,
    placesBySlug: new Map(),
    stopsBySlug: new Map(),
    stopsByPlace: new Map(),
    vassasByNum: new Map(),
    activeTab: 'timeline',
    stratumFilter: 'all',
    phaseFilter: 'all',
    searchQuery: '',
    searchMatches: null,
    activeRouteSlug: null,
    hasSelectedInitialStop: false,
  };

  const elOverlay = document.getElementById('map-loading-overlay');
  const elOverlayLabel = document.getElementById('map-overlay-label');
  const elOverlayFill = document.getElementById('map-overlay-fill');
  const elOverlayDetail = document.getElementById('map-overlay-detail');
  const elSidebar = document.getElementById('map-sidebar');
  const elSidebarBackdrop = document.getElementById('sidebar-backdrop');
  const elList = document.getElementById('explorer-list');
  const elSearch = document.getElementById('map-search-input');
  const elClearSearch = document.getElementById('btn-clear-search');
  const elPhaseSelect = document.getElementById('phase-filter-select');
  const elPhaseNotice = document.getElementById('phase-notice');
  const elDbStatus = document.getElementById('db-status-text');
  const elStyleToggle = document.getElementById('btn-toggle-style');
  const elStyleIcon = document.getElementById('style-toggle-icon');
  const elStyleLabel = document.getElementById('style-toggle-label');

  function openSidebar() {
    elSidebar.classList.add('open');
    if (elSidebarBackdrop) elSidebarBackdrop.hidden = false;
    if (state.activeTab === 'timeline') {
      scrollActiveStopIntoView(true);
    }
  }

  function closeSidebar() {
    elSidebar.classList.remove('open');
    if (elSidebarBackdrop) elSidebarBackdrop.hidden = true;
  }

  function syncStyleToggleUI(style) {
    const isLight = style !== 'night';
    if (elStyleIcon) elStyleIcon.textContent = isLight ? 'light_mode' : 'dark_mode';
    if (elStyleLabel) elStyleLabel.textContent = isLight ? 'Light' : 'Dark';
    if (elStyleToggle) elStyleToggle.setAttribute('aria-pressed', String(!isLight));
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', isLight ? '#f4ecda' : '#0b1120');
  }

  // Wire Portal link in offline local or local multi-site preview
  (function wirePortalLink() {
    const rt = (typeof window !== 'undefined' && window.__OFFLINE_RUNTIME__) || null;
    const cfg = window.__SITE_CONFIG__ || {};
    const portalLink = document.getElementById('portal-nav-link');
    const isLocal = location.hostname === '127.0.0.1' || location.hostname === 'localhost';
    if (portalLink && rt && rt.portalUrl) {
      portalLink.href = rt.portalUrl;
    } else if (portalLink && isLocal && cfg.localPortalPort) {
      portalLink.href = `${location.protocol}//${location.hostname}:${cfg.localPortalPort}/`;
    } else if (portalLink && cfg.portalUrl) {
      portalLink.href = cfg.portalUrl;
    }
  })();

  // Register offline Service Worker (skip when running from local offline bundle)
  const isOfflineLocal = Boolean(
    typeof window !== 'undefined' &&
    window.__OFFLINE_RUNTIME__ &&
    window.__OFFLINE_RUNTIME__.offlineLocal
  );
  if ('serviceWorker' in navigator) {
    if (isOfflineLocal) {
      navigator.serviceWorker.getRegistrations().then((regs) => {
        regs.forEach((reg) => { reg.unregister(); });
      }).catch(() => {});
    } else {
      navigator.serviceWorker.register('./svc_worker.js').catch((err) => {
        console.warn('[Map SW] Registration failed:', err);
      });
    }
  }
  if (isOfflineLocal) {
    const offlineBadge = document.getElementById('offline-badge');
    if (offlineBadge) offlineBadge.textContent = 'Offline Local App';
  }

  const dbClient = new MapDatabaseClient();
  dbClient.onProgress = ({ label, detail, percent }) => {
    if (elOverlayLabel && label) elOverlayLabel.textContent = label;
    if (elOverlayDetail && detail) elOverlayDetail.textContent = detail;
    if (elOverlayFill && percent != null) {
      elOverlayFill.classList.remove('is-indeterminate');
      elOverlayFill.style.width = `${percent}%`;
    }
  };

  let mapEngine = null;
  let timelinePlayer = null;
  let detailPanel = null;

  function isCanonStratum(stratum) {
    return Boolean(stratum && stratum.includes('canon'));
  }

  function filteredStops() {
    if (!state.bundle) return [];
    return state.bundle.stops.filter((s) => {
      if (state.stratumFilter === 'canon' && !isCanonStratum(s.source_stratum)) return false;
      if (state.phaseFilter !== 'all' && s.phase_slug !== state.phaseFilter) return false;
      if (state.searchQuery.trim()) {
        const q = state.searchQuery.toLowerCase();
        const hitFts = state.searchMatches && state.searchMatches.placeSlugs.includes(s.place_slug);
        const hay = `${s.title} ${s.place_name} ${s.modern_name} ${s.summary}`.toLowerCase();
        if (!hay.includes(q) && !hitFts) return false;
      }
      return true;
    });
  }

  function filteredPlaces() {
    if (!state.bundle) return [];
    return state.bundle.places.filter((p) => {
      if (state.searchQuery.trim()) {
        const q = state.searchQuery.toLowerCase();
        const hitFts = state.searchMatches && (
          state.searchMatches.placeSlugs.includes(p.slug) ||
          state.searchMatches.suttaHits.some((h) => h.place_slug === p.slug)
        );
        const hay = `${p.pali_name} ${p.modern_name} ${p.polity}`.toLowerCase();
        if (!hay.includes(q) && !hitFts) return false;
      }
      return true;
    });
  }

  function renderSidebar() {
    if (!state.bundle) return;

    if (state.activeTab === 'timeline') {
      const stops = filteredStops();
      if (!stops.length) {
        elList.innerHTML = '<div class="detail-note-box">No timeline stops match the current filter.</div>';
        return;
      }
      elList.innerHTML = stops.map((s) => {
        const active = timelinePlayer && state.bundle.stops[timelinePlayer.currentIndex]?.slug === s.slug;
        const meta = [s.age != null ? `Age ${s.age}` : 'Tour', s.vassa != null ? `Vassa ${s.vassa}` : null].filter(Boolean).join(' · ');
        return `
          <button type="button" class="list-card ${active ? 'active' : ''}" data-stop-slug="${escHtml(s.slug)}" ${active ? 'aria-current="true"' : ''}>
            <div class="list-card-top">
              <span class="phase-chip"><span class="phase-dot" style="background:${escHtml(s.phase_color)}"></span>#${s.sequence_order} ${escHtml(meta)}</span>
              <span>${escHtml(s.place_name)}</span>
            </div>
            <div class="list-card-title">${escHtml(s.title)}</div>
          </button>
        `;
      }).join('');

      elList.querySelectorAll('[data-stop-slug]').forEach((btn) => {
        btn.addEventListener('click', () => {
          timelinePlayer.pause();
          const idx = state.bundle.stops.findIndex((x) => x.slug === btn.dataset.stopSlug);
          if (idx >= 0) timelinePlayer.goTo(idx, true, { animateWalk: true });
          closeSidebar();
        });
      });
    } else if (state.activeTab === 'vassas') {
      const vassas = state.bundle.vassas.filter((v) => {
        if (state.stratumFilter === 'canon' && !isCanonStratum(v.source_stratum)) return false;
        if (state.searchQuery.trim()) {
          const q = state.searchQuery.toLowerCase();
          return `${v.vassa} ${v.english_location} ${v.pali_location}`.toLowerCase().includes(q);
        }
        return true;
      });
      elList.innerHTML = `
        <div class="detail-note-box" style="margin-bottom:0.5rem;">
          45 Rains Retreats (<em>Vassas</em>): Years 1–20 nomadic across Magadha, Kāsi, Vajjī &amp; Kosambī; Years 21–44 anchored in Sāvatthī; Year 45 at Beluva (DN 16).
        </div>
        <div class="vassa-grid">
          ${vassas.map((v) => `
            <button type="button" class="vassa-cell ${v.has_physical_location ? '' : 'non-physical'}" data-vassa-num="${v.vassa}" title="Vassa ${v.vassa}: ${escHtml(v.english_location)}">
              <span class="vassa-num">${v.vassa}</span>
              <span class="vassa-place">${escHtml(v.place_name || 'Tāvatiṁsa')}</span>
            </button>
          `).join('')}
        </div>
      `;
      elList.querySelectorAll('[data-vassa-num]').forEach((btn) => {
        btn.addEventListener('click', () => {
          selectVassa(Number(btn.dataset.vassaNum));
          closeSidebar();
        });
      });
    } else if (state.activeTab === 'places') {
      const places = filteredPlaces();
      mapEngine.filterPlaceMarkers(state.searchQuery.trim() ? new Set(places.map((p) => p.slug)) : null);
      if (!places.length) {
        elList.innerHTML = '<div class="detail-note-box">No places match this search.</div>';
        return;
      }
      elList.innerHTML = places.map((p) => `
        <button type="button" class="list-card" data-place-slug="${escHtml(p.slug)}">
          <div class="list-card-top">
            <span>${escHtml(p.polity || p.category.replace(/_/g, ' '))}</span>
            <span>${p.sutta_count > 0 ? `${p.sutta_count} suttas` : window.renderLocationConfidenceBadge(p.coord_confidence)}</span>
          </div>
          <div class="list-card-title">${escHtml(p.pali_name)}</div>
          ${p.modern_name ? `<div class="list-card-sub">${escHtml(p.modern_name)}</div>` : ''}
        </button>
      `).join('');
      elList.querySelectorAll('[data-place-slug]').forEach((btn) => {
        btn.addEventListener('click', () => {
          selectPlace(btn.dataset.placeSlug);
          closeSidebar();
        });
      });
    } else if (state.activeTab === 'routes') {
      elList.innerHTML = state.bundle.routes.map((rt) => `
        <button type="button" class="list-card ${state.activeRouteSlug === rt.slug ? 'active' : ''}" data-route-slug="${escHtml(rt.slug)}">
          <div class="list-card-top">
            <span class="phase-chip"><span class="phase-dot" style="background:${escHtml(rt.color)}"></span>${rt.is_buddha_journey ? 'Buddha Path' : 'Reference'}</span>
            <span>${rt.total_km ? `~${rt.total_km} km` : 'Radial'}</span>
          </div>
          <div class="list-card-title">${escHtml(rt.name)}</div>
          <div class="list-card-sub">${escHtml(rt.description.slice(0, 110))}...</div>
        </button>
      `).join('');
      elList.querySelectorAll('[data-route-slug]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const rt = state.bundle.routes.find((r) => r.slug === btn.dataset.routeSlug);
          if (rt) selectRoute(rt);
          closeSidebar();
        });
      });
    }
  }

  function scrollActiveStopIntoView(instant = false) {
    if (state.activeTab !== 'timeline' || !elList) return;
    window.requestAnimationFrame(() => {
      const activeEl = elList.querySelector('.list-card.active');
      if (!activeEl) return;
      const maxScroll = Math.max(0, elList.scrollHeight - elList.clientHeight);
      const itemTop = activeEl.offsetTop;
      const itemHeight = activeEl.offsetHeight || activeEl.getBoundingClientRect().height;
      const targetTop = Math.min(maxScroll, Math.max(0, itemTop - (elList.clientHeight - itemHeight) / 2));
      if (instant) {
        elList.scrollTop = targetTop;
      } else if (typeof elList.scrollTo === 'function') {
        elList.scrollTo({ top: targetTop, behavior: 'smooth' });
      } else {
        elList.scrollTop = targetTop;
      }
    });
  }

  function syncActiveTimelineCard(stopSlug, instant = false) {
    if (state.activeTab !== 'timeline' || !elList) return;
    const cards = elList.querySelectorAll('[data-stop-slug]');
    if (!cards.length) {
      renderSidebar();
      scrollActiveStopIntoView(instant);
      return;
    }
    let found = false;
    for (const card of cards) {
      const isMatch = card.dataset.stopSlug === stopSlug;
      card.classList.toggle('active', isMatch);
      if (isMatch) {
        card.setAttribute('aria-current', 'true');
        found = true;
      } else {
        card.removeAttribute('aria-current');
      }
    }
    if (found) {
      scrollActiveStopIntoView(instant);
    }
  }

  function selectStop(index, stop, options = {}) {
    state.activeRouteSlug = null;
    const place = state.placesBySlug.get(stop.place_slug);
    const stopsUpTo = state.bundle.stops.slice(0, index + 1);

    if (stop.sequence_certainty === 'uncertain_dry_season_order') {
      elPhaseNotice.textContent = 'Note: During Vassas 21–44 (Sāvatthī Years), the relative order of dry-season walking tours is unfixed in the Pāli Canon.';
      elPhaseNotice.hidden = false;
    } else {
      elPhaseNotice.hidden = true;
    }

    const isInitialLoad = !state.hasSelectedInitialStop && options.instant === undefined;
    state.hasSelectedInitialStop = true;
    const walkOpts = isInitialLoad ? { ...options, instant: true } : options;

    detailPanel.showStop(stop, place);
    const walkInfo = mapEngine.highlightStopTrail(stopsUpTo, walkOpts) || { walkDurationMs: 0, didAnimate: false, didFollowCamera: false };
    mapEngine.focusLocation(
      stop.lat,
      stop.lng,
      `${stop.place_name} — ${stop.title}`,
      stop.phase_color,
      null,
      stop.place_slug,
      {
        smoothPan: !walkOpts.instant && state.hasSelectedInitialStop && !isInitialLoad,
        followWalk: Boolean(walkInfo.didFollowCamera),
        panDurationSec: Math.max(0.55, (walkInfo.walkDurationMs || 700) / 1000),
      }
    );
    location.hash = `stop=${encodeURIComponent(stop.slug)}`;
    if (state.activeTab === 'timeline') {
      syncActiveTimelineCard(stop.slug, Boolean(walkOpts.instant));
    }
    return walkInfo;
  }

  function selectPlace(slug) {
    if (timelinePlayer) timelinePlayer.pause();
    const place = state.placesBySlug.get(slug);
    if (!place) return;
    elPhaseNotice.hidden = true;
    detailPanel.showPlace(place, state.stopsByPlace.get(slug) || []);
    mapEngine.focusLocation(place.lat, place.lng, place.pali_name, '#f59e0b', Math.max(mapEngine.map.getZoom(), 8), slug);
    location.hash = `place=${encodeURIComponent(slug)}`;
  }

  function selectVassa(vassaNum) {
    if (timelinePlayer) timelinePlayer.pause();
    const vr = state.vassasByNum.get(vassaNum);
    if (!vr) return;
    const place = vr.place_slug ? state.placesBySlug.get(vr.place_slug) : null;
    detailPanel.showVassa(vr, place);
    if (place) {
      mapEngine.focusLocation(place.lat, place.lng, `Vassa ${vr.vassa}: ${place.pali_name}`, '#fbbf24', 8, place.slug);
      elPhaseNotice.hidden = true;
    } else {
      elPhaseNotice.textContent = `Vassa ${vr.vassa} (${vr.english_location}) has no physical coordinates in Ancient India.`;
      elPhaseNotice.hidden = false;
    }
    location.hash = `vassa=${vr.vassa}`;
  }

  function selectRoute(rt) {
    if (timelinePlayer) timelinePlayer.pause();
    elPhaseNotice.hidden = true;
    state.activeRouteSlug = rt.slug;
    mapEngine.highlightRoute(rt.slug);
    detailPanel.showRoute(rt);
    location.hash = `route=${encodeURIComponent(rt.slug)}`;
    if (state.activeTab === 'routes') renderSidebar();
  }

  function bindUIEvents() {
    document.querySelectorAll('.explorer-tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.activeTab = btn.dataset.tab;
        document.querySelectorAll('.explorer-tab').forEach((b) => {
          const active = b.dataset.tab === state.activeTab;
          b.classList.toggle('active', active);
          b.setAttribute('aria-selected', String(active));
        });
        if (state.activeTab !== 'places') mapEngine.filterPlaceMarkers(null);
        if (state.activeTab !== 'routes') {
          state.activeRouteSlug = null;
          mapEngine.resetRouteHighlight(state.bundle.routes);
        }
        renderSidebar();
        if (state.activeTab === 'timeline') scrollActiveStopIntoView(true);
      });
    });

    document.querySelectorAll('[data-stratum]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.stratumFilter = btn.dataset.stratum;
        document.querySelectorAll('[data-stratum]').forEach((b) => b.classList.toggle('active', b === btn));
        renderSidebar();
      });
    });

    elPhaseSelect.addEventListener('change', () => {
      state.phaseFilter = elPhaseSelect.value;
      renderSidebar();
    });

    let searchDebounce = null;
    elSearch.addEventListener('input', () => {
      state.searchQuery = elSearch.value;
      elClearSearch.hidden = !state.searchQuery;
      window.clearTimeout(searchDebounce);
      searchDebounce = window.setTimeout(async () => {
        if (state.searchQuery.trim()) {
          state.searchMatches = await dbClient.searchAll(state.searchQuery);
        } else {
          state.searchMatches = null;
        }
        renderSidebar();
      }, 140);
    });

    elClearSearch.addEventListener('click', () => {
      elSearch.value = '';
      state.searchQuery = '';
      state.searchMatches = null;
      elClearSearch.hidden = true;
      mapEngine.filterPlaceMarkers(null);
      renderSidebar();
    });

    document.querySelectorAll('.layer-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = !btn.classList.contains('active');
        btn.classList.toggle('active', next);
        mapEngine.setLayerVisibility(btn.dataset.layer, next);
        if (btn.dataset.layer === 'routes' && !next && state.activeRouteSlug) {
          state.activeRouteSlug = null;
          if (state.activeTab === 'routes') renderSidebar();
        }
      });
    });

    document.getElementById('btn-fit-middle').addEventListener('click', () => mapEngine.fitMiddleCountry());
    document.getElementById('btn-fit-india').addEventListener('click', () => mapEngine.fitAllIndia());
    document.getElementById('btn-fit-world').addEventListener('click', () => mapEngine.fitWorld());

    if (elStyleToggle) {
      elStyleToggle.addEventListener('click', () => {
        const nextStyle = mapEngine.atlasStyle === 'manuscript' ? 'night' : 'manuscript';
        mapEngine.setAtlasStyle(nextStyle);
        syncStyleToggleUI(nextStyle);
        try { localStorage.setItem('deeper_dhamma_map_style', nextStyle); } catch (_) {}
      });
    }

    document.getElementById('btn-open-sidebar').addEventListener('click', openSidebar);
    document.getElementById('btn-close-sidebar').addEventListener('click', closeSidebar);
    if (elSidebarBackdrop) elSidebarBackdrop.addEventListener('click', closeSidebar);

    const elAboutModal = document.getElementById('about-modal');
    const elOpenAbout = document.getElementById('btn-open-about');
    const elCloseAbout = document.getElementById('btn-close-about');
    const closeAbout = () => { if (elAboutModal) elAboutModal.hidden = true; };
    if (elOpenAbout && elAboutModal) {
      elOpenAbout.addEventListener('click', () => {
        closeSidebar();
        elAboutModal.hidden = false;
        if (elCloseAbout) elCloseAbout.focus();
      });
    }
    if (elCloseAbout) elCloseAbout.addEventListener('click', closeAbout);
    if (elAboutModal) {
      elAboutModal.addEventListener('click', (e) => {
        if (e.target === elAboutModal) closeAbout();
      });
    }

    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && elAboutModal && !elAboutModal.hidden) {
        closeAbout();
        return;
      }
      if (elAboutModal && !elAboutModal.hidden) return;
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT')) return;
      if (e.key === '/' || (e.ctrlKey && e.key.toLowerCase() === 'k')) {
        e.preventDefault();
        elSearch.focus();
      } else if (e.key === 'ArrowLeft') {
        timelinePlayer.step(-1);
      } else if (e.key === 'ArrowRight') {
        timelinePlayer.step(1);
      } else if (e.key === ' ') {
        e.preventDefault();
        timelinePlayer.togglePlay();
      }
    });
  }

  function applyHashRoute() {
    const raw = (location.hash || '').replace(/^#/, '');
    if (!raw) {
      timelinePlayer.goTo(0);
      return;
    }
    const params = new URLSearchParams(raw);
    if (params.has('stop')) {
      const idx = state.bundle.stops.findIndex((s) => s.slug === params.get('stop'));
      if (idx >= 0) {
        timelinePlayer.goTo(idx);
        return;
      }
    }
    // Initialize timeline readout cleanly even when opening a direct place/vassa/route link
    timelinePlayer.goTo(0, false);
    if (params.has('place')) {
      selectPlace(params.get('place'));
      return;
    }
    if (params.has('vassa')) {
      selectVassa(Number(params.get('vassa')));
      return;
    }
    if (params.has('route')) {
      const rt = state.bundle.routes.find((r) => r.slug === params.get('route'));
      if (rt) {
        selectRoute(rt);
        return;
      }
    }
    timelinePlayer.goTo(0);
  }

  async function boot() {
    try {
      mapEngine = new AncientIndiaMapEngine('map-canvas', {
        onSelectPlace: (slug) => selectPlace(slug),
        onSelectPolity: (po) => detailPanel.showPolity(po),
        onSelectRoute: (rt) => selectRoute(rt),
      }).init();
      const terrainBtn = document.getElementById('toggle-terrain');
      if (terrainBtn) terrainBtn.classList.toggle('active', Boolean(mapEngine.layerState.terrain));

      let savedStyle = 'manuscript';
      try {
        const s = localStorage.getItem('deeper_dhamma_map_style');
        if (s === 'night' || s === 'manuscript') savedStyle = s;
      } catch (_) {}
      mapEngine.setAtlasStyle(savedStyle);
      syncStyleToggleUI(savedStyle);

      detailPanel = new DetailPanel(dbClient, {
        onSelectPlace: (slug) => selectPlace(slug),
        onSelectVassa: (v) => selectVassa(v),
        onSelectStopSlug: (slug) => {
          const idx = state.bundle.stops.findIndex((s) => s.slug === slug);
          if (idx >= 0) timelinePlayer.goTo(idx);
        },
      });

      timelinePlayer = new TimelinePlayer((idx, stop, options) => selectStop(idx, stop, options));

      await dbClient.init();
      const bundle = await dbClient.getBundle();
      state.bundle = bundle;

      for (const p of bundle.places) state.placesBySlug.set(p.slug, p);
      for (const s of bundle.stops) {
        state.stopsBySlug.set(s.slug, s);
        if (!state.stopsByPlace.has(s.place_slug)) state.stopsByPlace.set(s.place_slug, []);
        state.stopsByPlace.get(s.place_slug).push(s);
      }
      for (const v of bundle.vassas) state.vassasByNum.set(v.vassa, v);

      for (const ph of bundle.phases) {
        const opt = document.createElement('option');
        opt.value = ph.slug;
        opt.textContent = `${ph.sort_order}. ${ph.title}`;
        elPhaseSelect.appendChild(opt);
      }

      mapEngine.renderBaseVectorData(bundle);
      timelinePlayer.setData(bundle.phases, bundle.stops);
      bindUIEvents();
      renderSidebar();

      if (elDbStatus) {
        const sCount = bundle.metadata.sutta_settings_count || bundle.metadata.suttas_count || 1848;
        const uCount = bundle.metadata.unique_suttas_count;
        const sLabel = uCount ? `${Number(sCount).toLocaleString()} settings · ${Number(uCount).toLocaleString()} texts` : `${sCount} suttas`;
        elDbStatus.textContent = `${bundle.places.length} sites · ${bundle.stops.length} stops · ${sLabel}`;
      }

      applyHashRoute();
      elOverlay.hidden = true;
    } catch (err) {
      console.error('[Map Boot]', err);
      if (elOverlayLabel) elOverlayLabel.textContent = 'Failed to load Ancient India Map';
      if (elOverlayDetail) elOverlayDetail.textContent = err?.message || String(err);
    }
  }

  boot();
})();
