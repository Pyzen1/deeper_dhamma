'use strict';

const ATLAS_PALETTES = {
  manuscript: {
    landFill: '#efe3c6',
    landHalo: '#a38b69',
    coastColor: '#7a5c3a',
    worldCoastColor: '#8d7150',
    elevColors: { 200: '#e2d4ae', 600: '#d4be8e', 1500: '#c29c67', 3500: '#a57c4f' },
    elevBorder: { 200: '#b8a274', 600: '#a38552', 1500: '#8a6538', 3500: '#6b4a26' },
    glacierFill: '#faf7f0',
    glacierStroke: '#bdb198',
    lakeFill: '#9cbac9',
    lakeStroke: '#628397',
    bathymetry: { 200: '#cad8dc', 1000: '#bcced4', 3000: '#aebfc8' },
    bathBorder: 'rgba(84, 114, 130, 0.26)',
    tribRiver: '#5e8aa3',
    mainRiverHalo: 'rgba(186, 230, 253, 0.52)',
    mainRiver: '#2563eb',
    graticule: 'rgba(105, 76, 40, 0.16)',
    ridgeInk: '#6f5234',
    polityMahajanapada: '#6b3a5b',
    polityRepublic: '#2b6a58',
    polityFillM: '#7c3f63',
    polityFillR: '#2b6a58',
    pastTrail: '#9a3412',
    activePulseFallback: '#b45309',
    tier1Fill: '#d97706',
    tier1Stroke: '#fef3c7',
    importantFill: '#b45309',
    importantStroke: '#fde68a',
    minorFill: '#786248',
    minorStroke: '#cbb89c',
  },
  night: {
    landFill: '#11192a',
    landHalo: '#1d3254',
    coastColor: '#3a5582',
    worldCoastColor: '#2b3b5c',
    elevColors: { 200: '#162136', 600: '#1c2b44', 1500: '#253755', 3500: '#32486c' },
    elevBorder: { 200: '#24344f', 600: '#2f4568', 1500: '#3e5780', 3500: '#53709c' },
    glacierFill: '#3b4e6b',
    glacierStroke: '#64748b',
    lakeFill: '#0e2942',
    lakeStroke: '#25527a',
    bathymetry: { 200: '#091426', 1000: '#07101f', 3000: '#050c18' },
    bathBorder: 'rgba(56, 189, 248, 0.12)',
    tribRiver: '#2b5575',
    mainRiverHalo: 'rgba(14, 165, 233, 0.24)',
    mainRiver: '#38bdf8',
    graticule: 'rgba(148, 163, 184, 0.14)',
    ridgeInk: '#94a3b8',
    polityMahajanapada: '#818cf8',
    polityRepublic: '#34d399',
    polityFillM: '#6366f1',
    polityFillR: '#10b981',
    pastTrail: '#f59e0b',
    activePulseFallback: '#fbbf24',
    tier1Fill: '#fbbf24',
    tier1Stroke: '#fef08a',
    importantFill: '#f59e0b',
    importantStroke: '#fde68a',
    minorFill: '#475569',
    minorStroke: '#94a3b8',
  },
};

const EMPTY_TILE_URI = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

const ANCIENT_REGION_LABELS = [
  { text: 'Himavā · Himalayas', lat: 30.8, lng: 82.0, minZ: 4, maxZ: 8, isSea: false },
  { text: 'Majjhimadesa', lat: 25.4, lng: 83.4, minZ: 4, maxZ: 6, isSea: false },
  { text: 'Uttarāpatha', lat: 31.8, lng: 74.2, minZ: 4, maxZ: 8, isSea: false },
  { text: 'Dakkhiṇāpatha', lat: 18.4, lng: 77.6, minZ: 4, maxZ: 8, isSea: false },
  { text: 'Vindhya Range', lat: 22.7, lng: 77.8, minZ: 5, maxZ: 8, isSea: false },
  { text: 'Marubhūmi · Thar', lat: 26.8, lng: 71.0, minZ: 4, maxZ: 8, isSea: false },
  { text: 'Pūrva Samudra · Bay of Bengal', lat: 14.5, lng: 88.0, minZ: 4, maxZ: 8, isSea: true },
  { text: 'Sindhu Sāgara · Arabian Sea', lat: 16.2, lng: 67.5, minZ: 4, maxZ: 8, isSea: true },
];

class AncientIndiaMapEngine {
  constructor(containerId, callbacks = {}) {
    this.containerId = containerId;
    this.callbacks = callbacks;
    this.map = null;
    this.atlasStyle = 'manuscript';
    this._baseData = null;
    this._lastStopsTrail = null;

    this.terrainLayer = null;
    this.bathymetryGroup = L.layerGroup();
    this.worldLandGroup = L.layerGroup();
    this.southAsiaLandGroup = L.layerGroup();
    this.elevationGroup = L.layerGroup();
    this.atlasOverlayGroup = L.layerGroup();
    this.politiesGroup = L.layerGroup();
    this.riversGroup = L.layerGroup();
    this.routesGroup = L.layerGroup();
    this.trailGroup = L.layerGroup();
    this.placesGroup = L.layerGroup();
    this.activeGroup = L.layerGroup();

    this.placeMarkers = new Map();
    this.routeLayers = new Map();
    this.polityLayers = new Map();
    this.zoomMarkers = []; // { marker, minZ, maxZ, group }
    this.allPlacesBounds = null;
    this.middleBounds = L.latLngBounds([24.4, 79.5], [28.0, 86.8]);
    this.activePlaceSlug = null;
    this.forcedVisibleSlugs = null;
    this.walkAnimFrame = null;
    this._wheel = {
      rafId: null,
      moved: false,
      targetZoom: 6,
      currentZoom: 6,
      lastRedrawZoom: 6,
      anchorLatLng: null,
      centerOffset: null,
    };

    this.layerState = {
      terrain: true,
      polities: false,
      rivers: true,
      routes: false,
      places: true,
    };
  }

  _palette() {
    return ATLAS_PALETTES[this.atlasStyle] || ATLAS_PALETTES.manuscript;
  }

  init() {
    this.map = L.map(this.containerId, {
      center: [26.3, 83.2],
      zoom: 6,
      minZoom: 2,
      maxZoom: 16,
      zoomSnap: 0,
      zoomDelta: 0.45,
      bounceAtZoomLimits: false,
      scrollWheelZoom: false,
      worldCopyJump: true,
      zoomControl: false,
      attributionControl: false,
    });

    const panes = [
      ['bathymetryPane', '140'],
      ['landmassPane', '150'],
      ['elevationPane', '170'],
      ['terrainPane', '200'],
      ['atlasOverlayPane', '325'],
      ['politiesPane', '350'],
      ['riversPane', '380'],
      ['routesPane', '410'],
      ['placesPane', '450'],
    ];
    for (const [name, z] of panes) {
      const el = this.map.createPane(name);
      el.style.zIndex = z;
      if (name === 'terrainPane') el.classList.add('leaflet-terrain-pane');
    }

    // Explicit per-pane Canvas renderers draw 40k+ vertices in GPU-scaled bitmaps (60 FPS zoom);
    // routesPane stays on padded SVG so animated circular dotted trails remain razor sharp.
    this.bathymetryRenderer = L.canvas({ pane: 'bathymetryPane', padding: 0.25 });
    this.landmassRenderer = L.canvas({ pane: 'landmassPane', padding: 0.25 });
    this.elevationRenderer = L.canvas({ pane: 'elevationPane', padding: 0.25 });
    this.atlasCanvasRenderer = L.canvas({ pane: 'atlasOverlayPane', padding: 0.25 });
    this.politiesRenderer = L.canvas({ pane: 'politiesPane', padding: 0.25 });
    this.riversRenderer = L.canvas({ pane: 'riversPane', padding: 0.25 });
    this.routesRenderer = L.svg({ pane: 'routesPane', padding: 0.65 });
    this.placesRenderer = L.canvas({ pane: 'placesPane', padding: 0.25 });
    this.mountainRidgeLayer = null;

    this.terrainLayer = L.layerGroup([
      L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Physical_Map/MapServer/tile/{z}/{y}/{x}',
        {
          pane: 'terrainPane',
          maxNativeZoom: 8,
          maxZoom: 16,
          opacity: 0.90,
          errorTileUrl: EMPTY_TILE_URI,
        }
      ),
      L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile/{z}/{y}/{x}',
        {
          pane: 'terrainPane',
          minZoom: 9,
          maxNativeZoom: 13,
          maxZoom: 16,
          opacity: 0.55,
          errorTileUrl: EMPTY_TILE_URI,
        }
      ),
    ]);

    L.control.zoom({ position: 'bottomright' }).addTo(this.map);

    this.bathymetryGroup.addTo(this.map);
    this.worldLandGroup.addTo(this.map);
    this.southAsiaLandGroup.addTo(this.map);
    this.elevationGroup.addTo(this.map);
    if (this.layerState.terrain) this.terrainLayer.addTo(this.map);
    this.atlasOverlayGroup.addTo(this.map);
    if (this.layerState.polities) this.politiesGroup.addTo(this.map);
    if (this.layerState.rivers) this.riversGroup.addTo(this.map);
    if (this.layerState.routes) this.routesGroup.addTo(this.map);
    this.trailGroup.addTo(this.map);
    if (this.layerState.places) this.placesGroup.addTo(this.map);
    this.activeGroup.addTo(this.map);

    this.map.on('zoomend', () => this._refreshZoomVisibility());
    this.map.on('dragstart mousedown touchstart', () => this._cancelSmoothWheel());
    this._initSmoothWheelZoom();
    return this;
  }

  _cancelSmoothWheel() {
    const w = this._wheel;
    if (!w || !w.rafId) return;
    window.cancelAnimationFrame(w.rafId);
    w.rafId = null;
    if (w.moved) {
      w.moved = false;
      this.map._moveEnd(true);
    }
  }

  _initSmoothWheelZoom() {
    const container = this.map.getContainer();
    container.addEventListener('wheel', (ev) => {
      if (!this.map._loaded) return;
      L.DomEvent.preventDefault(ev);
      L.DomEvent.stopPropagation(ev);

      const w = this._wheel;
      const map = this.map;
      map._stop();

      const rawDelta = L.DomEvent.getWheelDelta(ev);
      if (!rawDelta) return;
      const sensitivity = ev.ctrlKey ? 0.008 : 0.0024;
      const zoomStep = Math.max(-0.85, Math.min(0.85, rawDelta * sensitivity));

      const containerPt = map.mouseEventToContainerPoint(ev);
      const halfSize = map.getSize().divideBy(2);
      w.centerOffset = containerPt.subtract(halfSize);

      if (!w.rafId) {
        w.currentZoom = map.getZoom();
        w.targetZoom = w.currentZoom;
        w.lastRedrawZoom = w.currentZoom;
      }
      w.anchorLatLng = map.containerPointToLatLng(containerPt);
      w.targetZoom = Math.max(map.getMinZoom(), Math.min(map.getMaxZoom(), w.targetZoom + zoomStep));

      if (!w.rafId) {
        this._startSmoothWheelLoop();
      }
    }, { passive: false });
  }

  _startSmoothWheelLoop() {
    const w = this._wheel;
    const map = this.map;
    let lastTs = performance.now();

    const step = (now) => {
      const dt = Math.min(50, Math.max(4, now - lastTs));
      lastTs = now;
      const alpha = 1 - Math.exp(-dt / 95);
      const diff = w.targetZoom - w.currentZoom;

      if (Math.abs(diff) < 0.0015) {
        w.currentZoom = w.targetZoom;
        const finalCenter = w.anchorLatLng
          ? map.unproject(map.project(w.anchorLatLng, w.currentZoom).subtract(w.centerOffset), w.currentZoom)
          : map.getCenter();
        if (!w.moved) {
          map._moveStart(true, false);
          w.moved = true;
        }
        map._move(finalCenter, w.currentZoom, { pinch: true, round: false });
        map._moveEnd(true);
        w.moved = false;
        w.rafId = null;
        return;
      }

      w.currentZoom += diff * alpha;
      const nextCenter = w.anchorLatLng
        ? map.unproject(map.project(w.anchorLatLng, w.currentZoom).subtract(w.centerOffset), w.currentZoom)
        : map.getCenter();

      if (!w.moved) {
        map._moveStart(true, false);
        w.moved = true;
      }
      map._move(nextCenter, w.currentZoom, { pinch: true, round: false });

      if (Math.abs(w.currentZoom - w.lastRedrawZoom) >= 0.6) {
        map._moveEnd(true);
        w.lastRedrawZoom = w.currentZoom;
        map._moveStart(true, false);
        w.moved = true;
      }

      w.rafId = window.requestAnimationFrame(step);
    };

    w.rafId = window.requestAnimationFrame(step);
  }

  setAtlasStyle(style) {
    const next = style === 'night' ? 'night' : 'manuscript';
    this.atlasStyle = next;
    document.body.classList.toggle('manuscript-theme', next === 'manuscript');
    document.body.classList.toggle('dark-theme', next === 'night');
    if (this._baseData) {
      this.renderBaseVectorData(this._baseData);
    }
    if (this._lastStopsTrail) {
      this.highlightStopTrail(this._lastStopsTrail, { instant: true });
    }
  }

  renderBaseVectorData(bundle) {
    this._baseData = bundle;
    this.zoomMarkers = [];
    const { landmasses, polities, rivers, routes, places, physicalFeatures = [] } = bundle;
    this._renderBathymetry(physicalFeatures);
    this._renderLandmasses(landmasses);
    this._renderElevationAndWater(physicalFeatures);
    this._renderAtlasOverlays(physicalFeatures);
    this._renderPolities(polities);
    this._renderRivers(rivers, physicalFeatures);
    this._renderRoutes(routes);
    this._renderPlaces(places);
    this._refreshZoomVisibility();
  }

  _parsedGeom(obj) {
    if (!obj._geom) obj._geom = JSON.parse(obj.geometry_json);
    return obj._geom;
  }

  _parsedProps(obj) {
    if (!obj._props) obj._props = JSON.parse(obj.props_json || '{}');
    return obj._props;
  }

  _asFeatureCollection(geoms) {
    return {
      type: 'FeatureCollection',
      features: geoms.map((geometry) => ({ type: 'Feature', geometry, properties: {} })),
    };
  }

  _renderBathymetry(physicalFeatures) {
    this.bathymetryGroup.clearLayers();
    const pal = this._palette();
    const byDepth = new Map([[3000, []], [1000, []], [200, []]]);
    for (const f of physicalFeatures) {
      if (f.layer !== 'bathymetry_shelf') continue;
      const depth = Number(this._parsedProps(f).depth_m || 200);
      if (!byDepth.has(depth)) byDepth.set(depth, []);
      byDepth.get(depth).push(this._parsedGeom(f));
    }

    for (const [depth, geoms] of byDepth.entries()) {
      if (!geoms.length) continue;
      L.geoJSON(this._asFeatureCollection(geoms), {
        pane: 'bathymetryPane',
        renderer: this.bathymetryRenderer,
        smoothFactor: 2.2,
        interactive: false,
        style: {
          color: pal.bathBorder,
          weight: 0.7,
          fillColor: pal.bathymetry[depth] || pal.bathymetry[200],
          fillOpacity: 0.85,
        },
      }).addTo(this.bathymetryGroup);
    }
  }

  _renderLandmasses(landmasses) {
    this.worldLandGroup.clearLayers();
    this.southAsiaLandGroup.clearLayers();
    const pal = this._palette();

    const worldGeoms = [];
    const saGeoms = [];
    for (const lm of landmasses) {
      const geom = this._parsedGeom(lm);
      if (lm.scope === 'world') worldGeoms.push(geom);
      else saGeoms.push(geom);
    }

    for (const [geoms, target, isWorld] of [
      [worldGeoms, this.worldLandGroup, true],
      [saGeoms, this.southAsiaLandGroup, false],
    ]) {
      if (!geoms.length) continue;
      const fc = this._asFeatureCollection(geoms);
      // Soft engraved shoreline halo beneath main landmass polygon
      L.geoJSON(fc, {
        pane: 'landmassPane',
        renderer: this.landmassRenderer,
        smoothFactor: isWorld ? 1.8 : 1.4,
        interactive: false,
        style: {
          color: pal.landHalo,
          weight: isWorld ? 3.2 : 4.8,
          opacity: isWorld ? 0.16 : 0.22,
          fill: false,
        },
      }).addTo(target);

      L.geoJSON(fc, {
        pane: 'landmassPane',
        renderer: this.landmassRenderer,
        smoothFactor: isWorld ? 1.8 : 1.4,
        interactive: false,
        style: {
          color: isWorld ? pal.worldCoastColor : pal.coastColor,
          weight: isWorld ? 0.9 : 1.25,
          fillColor: pal.landFill,
          fillOpacity: 1,
        },
      }).addTo(target);
    }
  }

  _renderElevationAndWater(physicalFeatures) {
    this.elevationGroup.clearLayers();
    const pal = this._palette();

    const bands = physicalFeatures
      .filter((f) => f.layer === 'elevation_band')
      .sort((a, b) => Number(this._parsedProps(a).rank || 0) - Number(this._parsedProps(b).rank || 0));

    for (const b of bands) {
      const m = Number(this._parsedProps(b).elevation_m || 200);
      L.geoJSON({ type: 'Feature', geometry: this._parsedGeom(b), properties: {} }, {
        pane: 'elevationPane',
        renderer: this.elevationRenderer,
        smoothFactor: 2.2,
        interactive: false,
        style: {
          color: pal.elevBorder[m] || pal.coastColor,
          weight: 0.75,
          opacity: 0.55,
          fillColor: pal.elevColors[m] || pal.landFill,
          fillOpacity: 0.92,
        },
      }).addTo(this.elevationGroup);
    }

    const glacierGeoms = physicalFeatures.filter((f) => f.layer === 'glacier').map((f) => this._parsedGeom(f));
    if (glacierGeoms.length) {
      L.geoJSON(this._asFeatureCollection(glacierGeoms), {
        pane: 'elevationPane',
        renderer: this.elevationRenderer,
        smoothFactor: 1.8,
        interactive: false,
        style: {
          color: pal.glacierStroke,
          weight: 0.65,
          fillColor: pal.glacierFill,
          fillOpacity: 0.92,
        },
      }).addTo(this.elevationGroup);
    }

    const lakeGeoms = physicalFeatures.filter((f) => f.layer === 'lake').map((f) => this._parsedGeom(f));
    if (lakeGeoms.length) {
      L.geoJSON(this._asFeatureCollection(lakeGeoms), {
        pane: 'elevationPane',
        renderer: this.elevationRenderer,
        smoothFactor: 1.6,
        interactive: false,
        style: {
          color: pal.lakeStroke,
          weight: 0.8,
          fillColor: pal.lakeFill,
          fillOpacity: 0.9,
        },
      }).addTo(this.elevationGroup);
    }
  }

  _renderAtlasOverlays(physicalFeatures) {
    this.atlasOverlayGroup.clearLayers();
    this.mountainRidgeLayer = null;
    const pal = this._palette();

    // 1. Batched 10-degree cartographic graticule + coordinate degree markers
    const gratLines = [];
    for (let lat = -60; lat <= 70; lat += 10) {
      if (lat !== 0) gratLines.push([[lat, -180], [lat, 180]]);
    }
    for (let lng = -180; lng <= 180; lng += 10) {
      gratLines.push([[-75, lng], [80, lng]]);
    }
    L.polyline(gratLines, {
      pane: 'atlasOverlayPane',
      renderer: this.atlasCanvasRenderer,
      smoothFactor: 0,
      color: pal.graticule,
      weight: 0.65,
      dashArray: '2 6',
      interactive: false,
    }).addTo(this.atlasOverlayGroup);
    L.polyline([[0, -180], [0, 180]], {
      pane: 'atlasOverlayPane',
      renderer: this.atlasCanvasRenderer,
      smoothFactor: 0,
      color: pal.graticule,
      weight: 1.0,
      interactive: false,
    }).addTo(this.atlasOverlayGroup);

    for (const lat of [10, 20, 30]) {
      const m = L.marker([lat, 61.5], {
        pane: 'atlasOverlayPane',
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<span class="graticule-label">${lat}°N</span>`,
          iconSize: [34, 14],
          iconAnchor: [17, 7],
        }),
      });
      this.zoomMarkers.push({ marker: m, minZ: 4, maxZ: 9, group: this.atlasOverlayGroup });
    }
    for (const lng of [70, 80, 90]) {
      const m = L.marker([5.5, lng], {
        pane: 'atlasOverlayPane',
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<span class="graticule-label">${lng}°E</span>`,
          iconSize: [34, 14],
          iconAnchor: [17, 7],
        }),
      });
      this.zoomMarkers.push({ marker: m, minZ: 4, maxZ: 9, group: this.atlasOverlayGroup });
    }

    // 2. Canvas-rendered Mountain Chevrons along natural ranges (zero DOM node overhead)
    const chevronPolys = [];
    for (const r of physicalFeatures) {
      if (r.layer !== 'mountain_ridge') continue;
      const pts = this._parsedGeom(r).coordinates || [];
      for (let i = 0; i < pts.length - 1; i++) {
        const [lon0, lat0] = pts[i];
        const [lon1, lat1] = pts[i + 1];
        const steps = Math.max(1, Math.round(Math.hypot(lon1 - lon0, lat1 - lat0) / 1.25));
        for (let s = 0; s < steps; s++) {
          const t = (s + 0.5) / steps;
          const cy = lat0 + (lat1 - lat0) * t;
          const cx = lon0 + (lon1 - lon0) * t;
          chevronPolys.push([
            [cy - 0.08, cx - 0.16],
            [cy + 0.11, cx],
            [cy - 0.08, cx + 0.16],
          ]);
        }
      }
    }
    if (chevronPolys.length) {
      this.mountainRidgeLayer = L.polyline(chevronPolys, {
        pane: 'atlasOverlayPane',
        renderer: this.atlasCanvasRenderer,
        smoothFactor: 0,
        color: pal.ridgeInk,
        weight: 1.4,
        opacity: 0.60,
        lineCap: 'round',
        lineJoin: 'round',
        interactive: false,
      });
      this.zoomMarkers.push({ marker: this.mountainRidgeLayer, minZ: 4, maxZ: 10, group: this.atlasOverlayGroup });
    }

    // 3. Major Himalayan / Karakoram Peaks
    for (const pk of physicalFeatures) {
      if (pk.layer !== 'mountain_peak') continue;
      const [lng, lat] = this._parsedGeom(pk).coordinates;
      const elMeters = Number(this._parsedProps(pk).elevation_m || 0);
      const label = pk.name === 'Mount Everest' ? 'Everest · Chomolungma' : pk.name;
      const m = L.marker([lat, lng], {
        pane: 'atlasOverlayPane',
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<span class="peak-label">▲ ${label} ${elMeters.toLocaleString()}m</span>`,
          iconSize: [0, 0],
          iconAnchor: [-5, 7],
        }),
      });
      this.zoomMarkers.push({ marker: m, minZ: 5, maxZ: 11, group: this.atlasOverlayGroup });
    }

    // 4. Ancient Geographic Region Calligraphy
    for (const reg of ANCIENT_REGION_LABELS) {
      const m = L.marker([reg.lat, reg.lng], {
        pane: 'atlasOverlayPane',
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<span class="atlas-region-label${reg.isSea ? ' is-sea' : ''}">${reg.text}</span>`,
          iconSize: [0, 0],
          iconAnchor: [70, 9],
        }),
      });
      this.zoomMarkers.push({ marker: m, minZ: reg.minZ, maxZ: reg.maxZ, group: this.atlasOverlayGroup });
    }

    // 5. Dharmacakra Compass Rose in the Arabian Sea
    const compassSvg = `
      <svg class="compass-rose-wrap" viewBox="0 0 100 100" fill="none" stroke="currentColor">
        <circle cx="50" cy="50" r="36" stroke-width="1" stroke-dasharray="2 3" opacity="0.55"/>
        <circle cx="50" cy="50" r="24" stroke-width="1.3"/>
        <circle cx="50" cy="50" r="6" stroke-width="1.3" fill="currentColor" fill-opacity="0.15"/>
        <line x1="50" y1="6" x2="50" y2="94" stroke-width="1.2"/>
        <line x1="6" y1="50" x2="94" y2="50" stroke-width="1.2"/>
        <line x1="19" y1="19" x2="81" y2="81" stroke-width="0.9" opacity="0.7"/>
        <line x1="81" y1="19" x2="19" y2="81" stroke-width="0.9" opacity="0.7"/>
        <polygon points="50,6 54,24 46,24" fill="currentColor" opacity="0.85"/>
        <text x="50" y="4" text-anchor="middle" font-size="8" font-weight="700" fill="currentColor" stroke="none">N</text>
      </svg>`;
    const compassMarker = L.marker([13.2, 66.8], {
      pane: 'atlasOverlayPane',
      interactive: false,
      icon: L.divIcon({
        className: '',
        html: compassSvg,
        iconSize: [84, 84],
        iconAnchor: [42, 42],
      }),
    });
    this.zoomMarkers.push({ marker: compassMarker, minZ: 4, maxZ: 9, group: this.atlasOverlayGroup });
  }

  _renderPolities(polities) {
    this.politiesGroup.clearLayers();
    this.polityLayers.clear();
    const pal = this._palette();
    const POLITY_LABEL_COORDS = {
      magadha: [24.42, 85.35],
      sakya: [27.76, 82.95],
      koliya: [27.38, 83.82],
      vamsa: [25.15, 81.10],
      kasi: [25.55, 82.45],
    };

    for (const po of polities) {
      if (po.layer === 'Regions') continue;
      const geom = this._parsedGeom(po);
      const isMahajanapada = po.layer === 'Mahajanapadas';
      const strokeColor = isMahajanapada ? pal.polityMahajanapada : pal.polityRepublic;
      const fillColor = isMahajanapada ? pal.polityFillM : pal.polityFillR;

      const layer = L.geoJSON({ type: 'Feature', geometry: geom, properties: po }, {
        pane: 'politiesPane',
        renderer: this.politiesRenderer,
        smoothFactor: 1.5,
        style: {
          color: strokeColor,
          weight: isMahajanapada ? 1.35 : 1.05,
          opacity: 0.62,
          dashArray: isMahajanapada ? null : '4 3',
          fillColor,
          fillOpacity: 0.08,
        },
        onEachFeature: (_feat, lyr) => {
          lyr.bindTooltip(`${po.pali_name}${po.capital ? ' · ' + po.capital : ''}`, {
            sticky: true,
            className: 'place-tooltip',
          });
          lyr.on('mouseover', () => lyr.setStyle({ fillOpacity: 0.2, weight: 2.0 }));
          lyr.on('mouseout', () => lyr.setStyle({
            fillOpacity: 0.08,
            weight: isMahajanapada ? 1.35 : 1.05,
          }));
          lyr.on('click', (ev) => {
            L.DomEvent.stopPropagation(ev);
            if (this.callbacks.onSelectPolity) this.callbacks.onSelectPolity(po);
          });
        },
      }).addTo(this.politiesGroup);

      try {
        const center = POLITY_LABEL_COORDS[po.slug]
          ? L.latLng(POLITY_LABEL_COORDS[po.slug][0], POLITY_LABEL_COORDS[po.slug][1])
          : layer.getBounds().getCenter();
        L.marker(center, {
          pane: 'politiesPane',
          interactive: false,
          icon: L.divIcon({
            className: 'polity-label',
            html: po.pali_name,
            iconSize: [120, 18],
            iconAnchor: [60, 9],
          }),
        }).addTo(this.politiesGroup);
      } catch (_) {}

      this.polityLayers.set(po.slug, layer);
    }
  }

  _renderRivers(rivers, physicalFeatures = []) {
    this.riversGroup.clearLayers();
    const pal = this._palette();

    // 1. Batched Natural Earth subcontinent & global river network on Canvas
    const tribGeoms = physicalFeatures.filter((f) => f.layer === 'tributary_river').map((f) => this._parsedGeom(f));
    if (tribGeoms.length) {
      L.geoJSON(this._asFeatureCollection(tribGeoms), {
        pane: 'riversPane',
        renderer: this.riversRenderer,
        smoothFactor: 1.8,
        interactive: false,
        style: {
          color: pal.tribRiver,
          weight: 1.15,
          opacity: 0.56,
        },
      }).addTo(this.riversGroup);
    }

    // 2. Primary canonical & surveyed rivers: batched halo + interactive streams
    const RIVER_LABEL_META = {
      ganga: { idxFrac: 0.52, angle: 12 },
      yamuna: { idxFrac: 0.58, angle: 28 },
      aciravati: { idxFrac: 0.45, angle: 24 },
      sarabhu: { idxFrac: 0.52, angle: 22 },
      gandaki: { idxFrac: 0.50, angle: 40 },
      sona: { idxFrac: 0.48, angle: -25 },
      godhavari: { idxFrac: 0.50, angle: 16 },
    };

    const primaryGeoms = rivers.map((rv) => this._parsedGeom(rv));
    if (primaryGeoms.length) {
      L.geoJSON(this._asFeatureCollection(primaryGeoms), {
        pane: 'riversPane',
        renderer: this.riversRenderer,
        smoothFactor: 1.2,
        interactive: false,
        style: {
          color: pal.mainRiverHalo,
          weight: 4.8,
          opacity: 1,
        },
      }).addTo(this.riversGroup);
    }

    for (const rv of rivers) {
      const geom = this._parsedGeom(rv);
      const gj = { type: 'Feature', geometry: geom, properties: rv };
      const line = L.geoJSON(gj, {
        pane: 'riversPane',
        renderer: this.riversRenderer,
        smoothFactor: 1.2,
        style: {
          color: pal.mainRiver,
          weight: 2.0,
          opacity: 0.85,
        },
      }).addTo(this.riversGroup);
      line.bindTooltip(`${rv.pali_name} (${rv.english_name})`, {
        sticky: true,
        className: 'place-tooltip',
      });

      const meta = RIVER_LABEL_META[rv.slug];
      if (meta && geom.coordinates) {
        let coords = [];
        if (geom.type === 'LineString') {
          coords = geom.coordinates;
        } else if (geom.type === 'MultiLineString' && geom.coordinates.length) {
          coords = geom.coordinates.reduce((best, cur) => (cur.length > best.length ? cur : best), geom.coordinates[0]);
        }
        if (Array.isArray(coords) && coords.length >= 2) {
          const pt = coords[Math.floor((coords.length - 1) * meta.idxFrac)];
          const m = L.marker([pt[1], pt[0]], {
            pane: 'riversPane',
            interactive: false,
            icon: L.divIcon({
              className: '',
              html: `<span class="river-name-label" style="display:inline-block;transform:rotate(${meta.angle}deg);">${rv.pali_name}</span>`,
              iconSize: [0, 0],
              iconAnchor: [16, 12],
            }),
          });
          this.zoomMarkers.push({ marker: m, minZ: 6, maxZ: 12, group: this.riversGroup });
        }
      }
    }
  }

  _renderRoutes(routes) {
    this.routesGroup.clearLayers();
    this.routeLayers.clear();
    for (const rt of routes) {
      const geom = JSON.parse(rt.geometry_json);
      const isBuddha = Boolean(rt.is_buddha_journey);
      const layer = L.geoJSON({ type: 'Feature', geometry: geom, properties: rt }, {
        pane: 'routesPane',
        renderer: this.routesRenderer,
        style: {
          color: rt.color || '#b45309',
          weight: isBuddha ? 2.8 : 2.1,
          opacity: isBuddha ? 0.65 : 0.44,
          dashArray: isBuddha ? '1 7' : '1 9',
          lineCap: 'round',
          lineJoin: 'round',
        },
        onEachFeature: (_feat, lyr) => {
          lyr.bindTooltip(rt.name, { sticky: true, className: 'place-tooltip' });
          lyr.on('click', (ev) => {
            L.DomEvent.stopPropagation(ev);
            if (this.callbacks.onSelectRoute) this.callbacks.onSelectRoute(rt);
          });
        },
      }).addTo(this.routesGroup);
      this.routeLayers.set(rt.slug, layer);
    }
  }

  _markerStyle(place, zoom = 6) {
    const pal = this._palette();
    const tier = Number(place.display_tier || 3);
    const baseR = tier === 1 ? 6.2 : (tier === 2 ? 4.3 : 3.1);
    const zoomBoost = zoom >= 9 ? 1.2 : (zoom <= 4 ? 0.8 : 1.0);
    const isImportant = tier === 1 || place.sutta_count > 0 || (place.vassas_spent && place.vassas_spent.length > 0);
    return {
      radius: Math.round(baseR * zoomBoost * 10) / 10,
      color: tier === 1 ? pal.tier1Stroke : (isImportant ? pal.importantStroke : pal.minorStroke),
      weight: tier === 1 ? 1.8 : 1.15,
      fillColor: tier === 1 ? pal.tier1Fill : (isImportant ? pal.importantFill : pal.minorFill),
      fillOpacity: 0.94,
    };
  }

  _renderPlaces(places) {
    this.placesGroup.clearLayers();
    this.placeMarkers.clear();
    const latlngs = [];
    const zoom = this.map.getZoom();

    const LABEL_OFFSET_BY_SLUG = {
      savatthi: [68, 12],
      kapilavatthu: [42, 26],
      lumbini: [-10, 22],
      kusinara: [-10, 8],
      vesali: [-10, 8],
      rajagaha: [-10, 4],
      uruvela: [28, -8],
      baranasi: [28, -8],
      kosambi: [32, -8],
    };

    for (const pl of places) {
      if (pl.lat == null || pl.lng == null) continue;
      const ll = [pl.lat, pl.lng];
      latlngs.push(ll);
      const marker = L.circleMarker(ll, {
        ...this._markerStyle(pl, zoom),
        pane: 'placesPane',
        renderer: this.placesRenderer,
      });
      const suttaTag = pl.sutta_count > 0 ? ` · ${pl.sutta_count} suttas` : '';
      const confTag = pl.coord_confidence ? ` · ID: ${pl.coord_confidence}` : '';
      marker.bindTooltip(`<strong>${pl.pali_name}</strong>${suttaTag}${confTag}`, {
        direction: 'top',
        offset: [0, -6],
        className: 'place-tooltip',
      });
      marker.on('click', (ev) => {
        L.DomEvent.stopPropagation(ev);
        if (this.callbacks.onSelectPlace) this.callbacks.onSelectPlace(pl.slug);
      });

      let labelMarker = null;
      if (Number(pl.display_tier) === 1) {
        const anchor = LABEL_OFFSET_BY_SLUG[pl.slug] || [-10, 10];
        labelMarker = L.marker(ll, {
          pane: 'placesPane',
          interactive: false,
          icon: L.divIcon({
            className: '',
            html: `<span class="city-label">${pl.pali_name}</span>`,
            iconSize: [0, 0],
            iconAnchor: anchor,
          }),
        });
      }

      this.placeMarkers.set(pl.slug, { marker, labelMarker, place: pl });
    }
    if (latlngs.length) {
      this.allPlacesBounds = L.latLngBounds(latlngs);
    }
  }

  _isPlaceVisibleAtZoom(place, zoom) {
    if (this.forcedVisibleSlugs) return this.forcedVisibleSlugs.has(place.slug);
    if (this.activePlaceSlug && place.slug === this.activePlaceSlug) return true;
    const tier = Number(place.display_tier || 3);
    if (zoom < 6) return tier === 1;
    if (zoom < 9) return tier <= 2;
    return true;
  }

  _refreshZoomVisibility() {
    const zoom = this.map.getZoom();

    for (const item of this.zoomMarkers) {
      const visible = zoom >= item.minZ && zoom <= item.maxZ;
      if (visible && !item.group.hasLayer(item.marker)) item.marker.addTo(item.group);
      else if (!visible && item.group.hasLayer(item.marker)) item.group.removeLayer(item.marker);
    }

    const CARDINAL_LABELS = new Set([
      'takkasila', 'indapatta', 'ujjeni', 'patitthana',
      'savatthi', 'baranasi', 'rajagaha', 'campa',
    ]);

    for (const { marker, labelMarker, place } of this.placeMarkers.values()) {
      const show = this._isPlaceVisibleAtZoom(place, zoom);
      if (show) {
        marker.setStyle(this._markerStyle(place, zoom));
        if (!this.placesGroup.hasLayer(marker)) marker.addTo(this.placesGroup);
        if (labelMarker) {
          const showLabel = zoom >= 6 || (zoom >= 4 && (CARDINAL_LABELS.has(place.slug) || place.slug === this.activePlaceSlug));
          if (showLabel) {
            if (!this.placesGroup.hasLayer(labelMarker)) labelMarker.addTo(this.placesGroup);
          } else if (this.placesGroup.hasLayer(labelMarker)) {
            this.placesGroup.removeLayer(labelMarker);
          }
        }
      } else {
        if (this.placesGroup.hasLayer(marker)) this.placesGroup.removeLayer(marker);
        if (labelMarker && this.placesGroup.hasLayer(labelMarker)) this.placesGroup.removeLayer(labelMarker);
      }
    }
  }

  setLayerVisibility(layerKey, visible) {
    this.layerState[layerKey] = visible;
    if (layerKey === 'terrain') {
      if (visible && !this.map.hasLayer(this.terrainLayer)) this.terrainLayer.addTo(this.map);
      else if (!visible && this.map.hasLayer(this.terrainLayer)) this.map.removeLayer(this.terrainLayer);
      return;
    }
    const groupMap = {
      polities: this.politiesGroup,
      rivers: this.riversGroup,
      routes: this.routesGroup,
      places: this.placesGroup,
    };
    const grp = groupMap[layerKey];
    if (!grp) return;
    if (visible && !this.map.hasLayer(grp)) grp.addTo(this.map);
    else if (!visible && this.map.hasLayer(grp)) this.map.removeLayer(grp);
  }

  filterPlaceMarkers(visibleSlugsSet) {
    this.forcedVisibleSlugs = visibleSlugsSet || null;
    this._refreshZoomVisibility();
  }

  _sampleCurvedLeg(fromStop, toStop, bendScale = 0.045, steps = 20) {
    const lat0 = fromStop.lat;
    const lng0 = fromStop.lng;
    const lat1 = toStop.lat;
    const lng1 = toStop.lng;
    const dLat = lat1 - lat0;
    const dLng = lng1 - lng0;
    const len = Math.hypot(dLat, dLng);
    if (len < 0.08) {
      return [[lat0, lng0], [lat1, lng1]];
    }
    // Slight perpendicular offset fans repeated back-and-forth journeys side-by-side
    const midLat = (lat0 + lat1) * 0.5;
    const midLng = (lng0 + lng1) * 0.5;
    const nx = -dLat / len;
    const ny = dLng / len;
    const offset = len * bendScale;
    const ctrlLat = midLat + ny * offset;
    const ctrlLng = midLng + nx * offset;

    const pts = [];
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const omt = 1 - t;
      pts.push([
        omt * omt * lat0 + 2 * omt * t * ctrlLat + t * t * lat1,
        omt * omt * lng0 + 2 * omt * t * ctrlLng + t * t * lng1,
      ]);
    }
    return pts;
  }

  _cancelWalkAnimation() {
    if (this.walkAnimFrame) {
      window.cancelAnimationFrame(this.walkAnimFrame);
      this.walkAnimFrame = null;
    }
  }

  highlightStopTrail(stopsUpToCurrent, options = {}) {
    this._lastStopsTrail = stopsUpToCurrent;
    this._cancelWalkAnimation();
    this.trailGroup.clearLayers();
    if (!stopsUpToCurrent || stopsUpToCurrent.length < 2) {
      return { walkDurationMs: 0, didAnimate: false };
    }

    const validStops = stopsUpToCurrent.filter((s) => s.lat != null && s.lng != null);
    if (validStops.length < 2) {
      return { walkDurationMs: 0, didAnimate: false };
    }

    const pal = this._palette();
    const current = validStops[validStops.length - 1];
    const fromStop = validStops[validStops.length - 2];
    const isUncertain = current.sequence_certainty === 'uncertain_dry_season_order';
    const currentDash = isUncertain ? '1 9' : '1 7';
    const phaseColor = current.phase_color || pal.activePulseFallback;

    const distDeg = Math.hypot(current.lat - fromStop.lat, current.lng - fromStop.lng);
    const hasMovement = distDeg > 0.002;
    const speed = Number(options.speed || 1);
    const shouldAnimate = !options.instant && hasMovement;
    const walkDurationMs = shouldAnimate
      ? Math.round(Math.min(1650, Math.max(850, 760 + distDeg * 240)) / speed)
      : (options.animateWalk ? Math.round(350 / speed) : 0);

    // Precompute curved geometry for each leg, separating overlapping repeat corridors
    const corridorCount = new Map();
    const legs = [];
    for (let i = 1; i < validStops.length; i++) {
      const a = validStops[i - 1];
      const b = validStops[i];
      const keyA = a.place_slug || `${a.lat.toFixed(2)},${a.lng.toFixed(2)}`;
      const keyB = b.place_slug || `${b.lat.toFixed(2)},${b.lng.toFixed(2)}`;
      const pairKey = keyA < keyB ? `${keyA}|${keyB}` : `${keyB}|${keyA}`;
      const seen = corridorCount.get(pairKey) || 0;
      corridorCount.set(pairKey, seen + 1);
      const bendScale = seen === 0 ? 0.04 : ((seen % 2 === 1 ? -1 : 1) * (0.06 + Math.ceil(seen / 2) * 0.055));
      legs.push({
        phaseSlug: b.phase_slug,
        pts: this._sampleCurvedLeg(a, b, bendScale, 24),
      });
    }

    const staticLegLimit = shouldAnimate ? legs.length - 1 : legs.length;
    const priorCoords = [];
    const currentPhaseStaticCoords = [];
    for (let i = 0; i < staticLegLimit; i++) {
      const leg = legs[i];
      const target = leg.phaseSlug !== current.phase_slug ? priorCoords : currentPhaseStaticCoords;
      if (target.length) {
        target.push(...leg.pts.slice(1));
      } else {
        target.push(...leg.pts);
      }
    }

    if (priorCoords.length >= 2) {
      L.polyline(priorCoords, {
        pane: 'routesPane',
        renderer: this.routesRenderer,
        color: pal.pastTrail,
        weight: 2.6,
        opacity: 0.46,
        dashArray: '1 7',
        lineCap: 'round',
        lineJoin: 'round',
        interactive: false,
      }).addTo(this.trailGroup);
    }

    if (currentPhaseStaticCoords.length >= 2) {
      L.polyline(currentPhaseStaticCoords, {
        pane: 'routesPane',
        renderer: this.routesRenderer,
        color: phaseColor,
        weight: 3.6,
        opacity: 0.92,
        dashArray: currentDash,
        lineCap: 'round',
        lineJoin: 'round',
        interactive: false,
      }).addTo(this.trailGroup);
    }

    if (shouldAnimate) {
      const legPts = legs[legs.length - 1].pts;
      const legLine = L.polyline([legPts[0], legPts[0]], {
        pane: 'routesPane',
        renderer: this.routesRenderer,
        color: phaseColor,
        weight: 3.8,
        opacity: 0.96,
        dashArray: currentDash,
        lineCap: 'round',
        lineJoin: 'round',
        interactive: false,
      }).addTo(this.trailGroup);

      const travelerMarker = L.marker(legPts[0], {
        pane: 'placesPane',
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<div class="walking-traveler-marker" style="--traveler-color:${phaseColor};"></div>`,
          iconSize: [22, 22],
          iconAnchor: [11, 11],
        }),
      }).addTo(this.trailGroup);

      const startTime = performance.now();
      const maxSeg = legPts.length - 1;

      const tick = (now) => {
        const rawT = Math.min(1, (now - startTime) / walkDurationMs);
        const easeT = 0.5 - 0.5 * Math.cos(Math.PI * rawT);
        const fIdx = easeT * maxSeg;
        const baseIdx = Math.min(maxSeg - 1, Math.floor(fIdx));
        const frac = fIdx - baseIdx;

        const pA = legPts[baseIdx];
        const pB = legPts[baseIdx + 1];
        const curLat = pA[0] + (pB[0] - pA[0]) * frac;
        const curLng = pA[1] + (pB[1] - pA[1]) * frac;

        const partial = legPts.slice(0, baseIdx + 1);
        partial.push([curLat, curLng]);
        legLine.setLatLngs(partial);
        travelerMarker.setLatLng([curLat, curLng]);

        if (rawT < 1) {
          this.walkAnimFrame = window.requestAnimationFrame(tick);
        } else {
          this.walkAnimFrame = null;
          if (this.trailGroup.hasLayer(travelerMarker)) {
            this.trailGroup.removeLayer(travelerMarker);
          }
          const pulseEl = this.activeGroup.getLayers()[0]?.getElement?.()?.querySelector('.active-pulse-marker');
          if (pulseEl) pulseEl.classList.remove('is-approaching');
        }
      };

      this.walkAnimFrame = window.requestAnimationFrame(tick);
    }

    return { walkDurationMs, didAnimate: shouldAnimate };
  }

  _viewportOffsetLatLng(lat, lng, zoom) {
    const detailPanel = document.getElementById('detail-panel');
    const detailOpen = detailPanel && !detailPanel.hidden && window.innerWidth > 900;
    if (!detailOpen) return L.latLng(lat, lng);
    const pt = this.map.project([lat, lng], zoom);
    pt.x += 175;
    return this.map.unproject(pt, zoom);
  }

  focusLocation(lat, lng, label, color = '#b45309', zoom = null, slug = null, motion = {}) {
    this._cancelSmoothWheel();
    if (!motion.smoothPan) this._cancelWalkAnimation();
    this.activePlaceSlug = slug;
    this._refreshZoomVisibility();
    this.activeGroup.clearLayers();
    if (lat == null || lng == null) return;

    const approachingClass = motion.smoothPan ? ' is-approaching' : '';
    const pulseIcon = L.divIcon({
      className: '',
      html: `<div class="active-pulse-marker${approachingClass}" style="width:18px;height:18px;background:${color};border:2.5px solid #fff;"></div>`,
      iconSize: [18, 18],
      iconAnchor: [9, 9],
    });
    const m = L.marker([lat, lng], { pane: 'placesPane', icon: pulseIcon, interactive: false }).addTo(this.activeGroup);
    if (label) {
      m.bindTooltip(label, { permanent: false, direction: 'top', className: 'place-tooltip' });
    }

    const currentZoom = this.map.getZoom();
    const targetZoom = zoom || Math.max(currentZoom, 7);
    const targetCenter = this._viewportOffsetLatLng(lat, lng, targetZoom);

    if (motion.smoothPan && currentZoom >= 6 && zoom == null) {
      this.map.panTo(targetCenter, {
        animate: true,
        duration: Math.max(0.5, Number(motion.panDurationSec || 0.9)),
        easeLinearity: 0.3,
      });
    } else {
      this.map.flyTo(targetCenter, targetZoom, { duration: 0.65 });
    }
  }

  highlightRoute(routeSlug) {
    this._cancelSmoothWheel();
    this._cancelWalkAnimation();
    this.setLayerVisibility('routes', true);
    const btn = document.getElementById('toggle-routes');
    if (btn) btn.classList.add('active');
    for (const [slug, lyr] of this.routeLayers.entries()) {
      const active = slug === routeSlug;
      lyr.setStyle({
        weight: active ? 4.4 : 1.8,
        opacity: active ? 0.96 : 0.24,
        lineCap: 'round',
        lineJoin: 'round',
      });
      if (active) {
        this.map.fitBounds(lyr.getBounds(), { paddingTopLeft: [30, 50], paddingBottomRight: [380, 40], maxZoom: 8 });
      }
    }
  }

  resetRouteHighlight(routes) {
    for (const rt of routes) {
      const lyr = this.routeLayers.get(rt.slug);
      if (!lyr) continue;
      const isBuddha = Boolean(rt.is_buddha_journey);
      lyr.setStyle({
        weight: isBuddha ? 2.8 : 2.1,
        opacity: isBuddha ? 0.65 : 0.44,
        dashArray: isBuddha ? '1 7' : '1 9',
        lineCap: 'round',
        lineJoin: 'round',
      });
    }
  }

  fitMiddleCountry() {
    this._cancelSmoothWheel();
    this.map.fitBounds(this.middleBounds, { paddingTopLeft: [30, 50], paddingBottomRight: [370, 30] });
  }

  fitAllIndia() {
    this._cancelSmoothWheel();
    if (this.allPlacesBounds) {
      this.map.fitBounds(this.allPlacesBounds, { paddingTopLeft: [30, 50], paddingBottomRight: [370, 30] });
    }
  }

  fitWorld() {
    this._cancelSmoothWheel();
    this.map.setView([20, 45], 2);
  }
}

window.AncientIndiaMapEngine = AncientIndiaMapEngine;
