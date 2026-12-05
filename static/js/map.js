// Dublin Gym Finder - map, searches, filters, gym deserts, check-ins and PWA set-up

// ===== Map setup =====
const DUBLIN = [53.3498, -6.2603];
const DEFAULT_ZOOM = 12;

// Plate colours (same values as the CSS design tokens in styles.css)
const COLORS = {
    ink: '#24313d',
    blue: '#1f5fbf',
    green: '#2a9d5c',
    yellow: '#f2b705',
    red: '#d43a40'
};

// Zoom buttons go bottom-right so they stay clear of the floating panel on the left
const map = L.map('map', { zoomControl: false }).setView(DUBLIN, DEFAULT_ZOOM);
L.control.zoom({ position: 'bottomright' }).addTo(map);

// Two base maps, both free OpenStreetMap tiles (no API key needed):
// "Clean map" is the same tiles toned down with CSS (.tiles-muted) so the gym plates stand out
const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_OPTIONS = { attribution: '&copy; OpenStreetMap contributors', maxZoom: 19, minZoom: 7 };
const baseMaps = {
    'Clean map': L.tileLayer(OSM_URL, { ...OSM_OPTIONS, className: 'tiles-muted' }),
    'Detailed map': L.tileLayer(OSM_URL, OSM_OPTIONS)
};
baseMaps['Clean map'].addTo(map);

// Gym markers are drawn as weight plates (see .plate in styles.css): blue = gym, green = open 24/7
const PLATE_ICON = L.divIcon({ className: 'plate', iconSize: [22, 22] });
const PLATE_ICON_24 = L.divIcon({ className: 'plate plate-24', iconSize: [22, 22] });

// ===== Mobile: close the slide-out search panel after an action so the result is visible on the map =====
const sidebarEl = document.getElementById('sidebar');
const isPhoneLayout = window.matchMedia('(max-width: 767.98px)');

let rerunningForFilters = false;   // true while results refresh because a filter changed

function closeSidebarOnMobile() {
    // Keep the panel open while the user is still ticking filters
    if (isPhoneLayout.matches && !rerunningForFilters) {
        bootstrap.Offcanvas.getOrCreateInstance(sidebarEl).hide();
    }
}

// ===== State =====
let gymsData = [];   // GeoJSON features from the API
let markers = {};    // gym id -> marker

const GYMS_URL = '/api/gyms/';

// Cluster group holds all gym markers
// On wider screens the panel covers the left of the map, so zooming to results
// leaves room on that side; on phones the panel is a bottom sheet that closes.
function fitPadding(extra = 30) {
    const panelOpen = window.matchMedia('(min-width: 768px)').matches;
    return {
        paddingTopLeft: [panelOpen ? 384 + 16 + extra : extra, extra + 50],
        paddingBottomRight: [extra + 60, extra]
    };
}

const clusterGroup = L.markerClusterGroup({
    showCoverageOnHover: false,
    maxClusterRadius: 50,
    // Groups of gyms look like a stack of plates with the count in the middle
    iconCreateFunction: cluster => {
        const count = cluster.getChildCount();
        const size = count < 10 ? 32 : count < 100 ? 40 : 48;
        return L.divIcon({ html: count, className: 'plate-stack', iconSize: [size, size] });
    }
});
map.addLayer(clusterGroup);

// ===== Load data =====
async function initMap() {
    try {
        gymsData = await fetchAllGyms();
        showGyms(gymsData);
    } catch (error) {
        console.error('Error fetching gyms:', error);
        showMessage('Failed to load gyms. Make sure the API is running.');
    }
}

// The gyms API is paginated (100 per page), so follow the "next" links until every page is loaded
async function fetchAllGyms(filterParams = new URLSearchParams()) {
    const allFeatures = [];
    let url = `${GYMS_URL}?${filterParams}`;

    while (url) {
        const response = await fetch(url);
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        const data = await response.json();   // GeoJSON FeatureCollection (one page)
        allFeatures.push(...data.features);
        url = data.next ? toRelativeUrl(data.next) : null;
    }
    return allFeatures;
}

// DRF returns absolute "next" URLs; keep only the path so it always uses the page's own origin (https)
function toRelativeUrl(absoluteUrl) {
    const parsed = new URL(absoluteUrl, window.location.origin);
    return parsed.pathname + parsed.search;
}

// ===== Markers (clustered) + results list =====
function clearMarkers() {
    clusterGroup.clearLayers();
    markers = {};
}

function showGyms(features) {
    clearMarkers();

    features.forEach(feature => {
        const [lng, lat] = feature.geometry.coordinates;   // GeoJSON is [lng, lat]
        const gym = feature.properties;

        // 24/7 gyms get a green plate, others blue
        const marker = L.marker([lat, lng], {
            icon: gym.is_24_hours_open ? PLATE_ICON_24 : PLATE_ICON,
            alt: gym.name
        });

        marker.bindPopup(createPopupContent(gym, lat, lng));
        marker.bindTooltip(gym.name);

        clusterGroup.addLayer(marker);
        markers[feature.id] = marker;
    });

    showResultsList(features);
}

function showResultsList(features) {
    const list = document.getElementById('results');
    document.getElementById('resultCount').textContent = features.length;

    if (features.length === 0) {
        const hint = activeFilterCount() > 0 ? 'No gyms match your filters' : 'No gyms found';
        list.innerHTML = `<li class="list-group-item text-muted">${hint}</li>`;
        return;
    }

    list.innerHTML = features.map(f => `
        <li class="list-group-item" role="button" tabindex="0" data-id="${f.id}">
            <span class="plate plate-inline ${f.properties.is_24_hours_open ? 'plate-24' : ''}" aria-hidden="true"></span>
            <span class="result-name">${escapeHtml(f.properties.name)}</span>
            <span class="result-meta">${f.properties.is_24_hours_open ? 'Open 24/7 &middot; ' : ''}${formatPrice(f.properties.monthly_price)}</span>
        </li>
    `).join('');
}

// Click (or Enter key) on a result -> go to that gym
document.getElementById('results').addEventListener('click', e => {
    const item = e.target.closest('[data-id]');
    if (item) goToGym(item.dataset.id);
});
document.getElementById('results').addEventListener('keydown', e => {
    const item = e.target.closest('[data-id]');
    if (item && e.key === 'Enter') goToGym(item.dataset.id);
});

// ===== Popup =====
function createPopupContent(gym, lat, lng) {
    const hours = gym.is_24_hours_open
        ? 'Open 24/7'
        : (gym.opening_time && gym.closing_time
            ? `${gym.opening_time.slice(0, 5)} &ndash; ${gym.closing_time.slice(0, 5)}`
            : 'Hours not listed');

    const facilities = gym.facilities.length
        ? gym.facilities.map(f => escapeHtml(f.name)).join(', ')
        : 'None listed';

    return `
        <div class="gym-popup">
            <h3 class="h6 mb-1">${escapeHtml(gym.name)}</h3>
            ${gym.address ? `<p class="mb-1">${escapeHtml(gym.address)}</p>` : ''}
            <p class="mb-1"><strong>Price:</strong> ${formatPrice(gym.monthly_price)}</p>
            <p class="mb-1"><strong>Hours:</strong> ${hours}</p>
            <p class="mb-1"><strong>Facilities:</strong> ${facilities}</p>
            <p class="popup-links mb-0">
                <a href="${directionsUrl(lat, lng)}" target="_blank" rel="noopener">Get directions</a>
                ${gym.website ? `<a href="${escapeHtml(gym.website)}" target="_blank" rel="noopener">Visit website</a>` : ''}
            </p>
        </div>
    `;
}

// Google Maps directions from wherever the user is to the gym (opens the Maps app on phones)
function directionsUrl(lat, lng) {
    return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
}

function formatPrice(price) {
    return price ? `&euro;${Number(price).toFixed(2)} / month` : 'Price not listed';
}

// Stops HTML in gym names etc. from being run in the page (XSS protection)
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ===== Navigate to gym (works with clusters) =====
// Note: MarkerCluster's zoomToShowLayer() callback never fires for circle markers (it waits for an
// <img> icon), so zoom in far enough to break up the clusters ourselves, then open the popup.
function goToGym(gymId) {
    const marker = markers[gymId];
    if (!marker) return;
    closeSidebarOnMobile();

    map.once('moveend', () => {
        // Two gyms at exactly the same spot stay clustered even fully zoomed in, so fan them out
        const parent = clusterGroup.getVisibleParent(marker);
        if (parent && parent !== marker) parent.spiderfy();
        marker.openPopup();
    });
    map.setView(marker.getLatLng(), Math.max(map.getZoom(), 18));
}

// ===== Messages (instead of alert) =====
function showMessage(text) {
    document.getElementById('message').textContent = text;
}

// ===== Reset =====
document.getElementById('resetBtn').addEventListener('click', async function () {
    showMessage('');
    clearSearchShapes();
    resetShapeStyles();
    document.getElementById('areaSelect').value = '';
    document.getElementById('routeSelect').value = '';
    if (searchMarker) {
        map.removeLayer(searchMarker);
        searchMarker = null;
    }
    searchPoint = null;
    clearCoverage();
    await showAllGyms();
    if (clusterGroup.getLayers().length) {
        map.fitBounds(clusterGroup.getBounds(), fitPadding(30));
    }
    closeSidebarOnMobile();
});

// All gyms (matching the filters). Uses the copy loaded at start-up when no filters are set.
async function showAllGyms() {
    lastSearch = showAllGyms;
    try {
        const filterParams = getFilterParams();
        const features = filterParams.toString() ? await fetchAllGyms(filterParams) : gymsData;
        showGyms(features);
        showMessage('');
    } catch (error) {
        console.error('Error fetching gyms:', error);
        showMessage('Failed to load gyms. Make sure the API is running.');
    }
}

// ===== Search point (my location or a click on the map) =====
let searchPoint = null;     // {lat, lng}
let searchMarker = null;    // blue dot showing the search point
let radiusCircle = null;    // circle drawn for radius searches

function setSearchPoint(lat, lng, label) {
    searchPoint = { lat, lng };

    if (searchMarker) map.removeLayer(searchMarker);
    searchMarker = L.circleMarker([lat, lng], {
        radius: 9,
        fillColor: COLORS.red,
        color: '#ffffff',
        weight: 3,
        fillOpacity: 1
    }).addTo(map).bindTooltip(label, { permanent: false });

    showMessage('');
}

// Click anywhere on the map to set the search point
map.on('click', e => {
    setSearchPoint(e.latlng.lat, e.latlng.lng, 'Search point');
});

// "Use my location" uses the browser's Geolocation API (via Leaflet)
document.getElementById('locateBtn').addEventListener('click', () => {
    showMessage('Finding your location...');
    map.locate({ setView: true, maxZoom: 14 });
    closeSidebarOnMobile();
});

map.on('locationfound', e => {
    setSearchPoint(e.latlng.lat, e.latlng.lng, 'You are here');
});

map.on('locationerror', () => {
    showMessage('Could not get your location. Click on the map instead.');
});

// ===== Radius slider label =====
const radiusInput = document.getElementById('radius');
radiusInput.addEventListener('input', () => {
    document.getElementById('radiusValue').textContent = radiusInput.value;
});

// ===== Filters: open 24/7, open now, max price, facilities (sent with every search) =====
const filter24 = document.getElementById('filter24');
const filterOpenNow = document.getElementById('filterOpenNow');
const filterMaxPrice = document.getElementById('filterMaxPrice');
const facilityFilters = document.getElementById('facilityFilters');

let lastSearch = showAllGyms;   // the search to re-run when a filter changes

// Build the filter part of the query string, e.g. open_24_7=true&max_price=40&facilities=2
function getFilterParams() {
    const params = new URLSearchParams();
    if (filter24.checked) params.set('open_24_7', 'true');
    if (filterOpenNow.checked) params.set('open_now', 'true');
    if (filterMaxPrice.value !== '') params.set('max_price', filterMaxPrice.value);
    facilityFilters.querySelectorAll('input:checked').forEach(box => params.append('facilities', box.value));
    return params;
}

// Add the filters to a search's own parameters
function withFilters(params) {
    getFilterParams().forEach((value, key) => params.append(key, value));
    return params;
}

function activeFilterCount() {
    const switches = [filter24.checked, filterOpenNow.checked, filterMaxPrice.value !== ''].filter(Boolean).length;
    return switches + facilityFilters.querySelectorAll('input:checked').length;
}

function updateFilterBadge() {
    const count = activeFilterCount();
    const badge = document.getElementById('filterCount');
    badge.textContent = count;
    badge.classList.toggle('d-none', count === 0);
}

// Re-run whatever the user last searched for (and gym deserts, if shown) with the new filters
async function onFiltersChanged() {
    updateFilterBadge();
    rerunningForFilters = true;
    try {
        await lastSearch();
        if (coverageLayer.getLayers().length) await showCoverage();
    } finally {
        rerunningForFilters = false;
    }
}

function clearFilters() {
    filter24.checked = false;
    filterOpenNow.checked = false;
    filterMaxPrice.value = '';
    facilityFilters.querySelectorAll('input:checked').forEach(box => { box.checked = false; });
    onFiltersChanged();
}

// Facility "chips" (toggle buttons) built from GET /api/facilities/
async function loadFacilities() {
    const data = await fetchGyms('/api/facilities/');
    if (!data) return;
    const facilities = data.results ?? data;
    facilityFilters.innerHTML = facilities.map(f => `
        <input type="checkbox" class="btn-check" id="facility-${f.id}" value="${f.id}" autocomplete="off">
        <label class="btn btn-outline-secondary btn-sm" for="facility-${f.id}">${escapeHtml(f.name)}</label>
    `).join('');
}

filter24.addEventListener('change', onFiltersChanged);
filterOpenNow.addEventListener('change', onFiltersChanged);
filterMaxPrice.addEventListener('change', onFiltersChanged);   // 'change' = after typing, not on every key
facilityFilters.addEventListener('change', onFiltersChanged);
document.getElementById('clearFiltersBtn').addEventListener('click', clearFilters);

// ===== Calling the spatial API =====
async function fetchGyms(url) {
    try {
        const response = await fetch(url);
        const data = await response.json();

        if (!response.ok) {
            // The API sends {"error": "..."} for bad input (400)
            showMessage(data.error || `Request failed (status ${response.status})`);
            return null;
        }
        return data;
    } catch (error) {
        console.error('Search failed:', error);
        showMessage('Search failed. Make sure the API is running.');
        return null;
    }
}

function clearSearchShapes() {
    if (radiusCircle) {
        map.removeLayer(radiusCircle);
        radiusCircle = null;
    }
}

function needSearchPoint() {
    if (!searchPoint) {
        showMessage('Click on the map or use your location first.');
        return true;
    }
    return false;
}

// Nearest gyms -> GET /api/gyms/nearest/
async function searchNearest() {
    if (needSearchPoint()) return;
    lastSearch = searchNearest;
    clearSearchShapes();

    const params = withFilters(new URLSearchParams({ lat: searchPoint.lat, lng: searchPoint.lng, limit: 5 }));
    const data = await fetchGyms(`/api/gyms/nearest/?${params}`);
    if (!data) return;

    showGyms(data.gyms.features);
    fitToResults(data.gyms.features);
    closeSidebarOnMobile();
}

// Gyms within radius -> GET /api/gyms/within-radius/
async function searchRadius() {
    if (needSearchPoint()) return;
    lastSearch = searchRadius;
    clearSearchShapes();

    const radiusKm = Number(radiusInput.value);
    const params = withFilters(new URLSearchParams({ lat: searchPoint.lat, lng: searchPoint.lng, radius_km: radiusKm }));
    const data = await fetchGyms(`/api/gyms/within-radius/?${params}`);
    if (!data) return;

    // Draw the search circle (Leaflet circle radius is in metres)
    radiusCircle = L.circle([searchPoint.lat, searchPoint.lng], {
        radius: radiusKm * 1000,
        color: COLORS.blue,
        fillOpacity: 0.08
    }).addTo(map);
    map.fitBounds(radiusCircle.getBounds(), fitPadding(10));

    showGyms(data.gyms.features);
    if (data.gyms.features.length === 0) showMessage(`No gyms within ${radiusKm} km.`);
    closeSidebarOnMobile();
}

document.getElementById('nearestBtn').addEventListener('click', searchNearest);
document.getElementById('radiusBtn').addEventListener('click', searchRadius);

// Zoom the map to show all results
function fitToResults(features) {
    if (features.length === 0) return;
    const points = features.map(f => [f.geometry.coordinates[1], f.geometry.coordinates[0]]);
    if (searchPoint) points.push([searchPoint.lat, searchPoint.lng]);
    map.fitBounds(points, { ...fitPadding(40), maxZoom: 15 });
}

// ===== Areas (polygons) and routes (lines) =====
const areaLayer = L.featureGroup().addTo(map);    // all area polygons
const routeLayer = L.featureGroup().addTo(map);   // all route lines
let areaShapes = {};    // area id -> polygon
let routeShapes = {};   // route id -> line

const AREA_STYLE = { color: COLORS.ink, weight: 2, dashArray: '6 6', fillOpacity: 0.04 };
const AREA_HIGHLIGHT = { color: COLORS.blue, weight: 3, dashArray: null, fillOpacity: 0.15 };
const ROUTE_STYLE = { color: COLORS.ink, weight: 4, opacity: 0.45 };
const ROUTE_HIGHLIGHT = { color: COLORS.blue, weight: 6, opacity: 1 };

// Layer control so users can switch each layer on and off
const layerControl = L.control.layers(baseMaps, {
    'Gyms': clusterGroup,
    'Areas': areaLayer,
    'Routes': routeLayer
}, { position: 'bottomright' }).addTo(map);

// Legend explaining the plate markers
const legend = L.control({ position: 'bottomright' });
legend.onAdd = () => {
    const box = L.DomUtil.create('div', 'map-legend');
    box.innerHTML = `
        <span class="legend-item"><span class="plate legend-plate"></span>Gym</span>
        <span class="legend-item"><span class="plate plate-24 legend-plate"></span>Open 24/7</span>
        <span class="legend-item"><span class="plate-stack legend-stack">5</span>Group of gyms</span>
    `;
    return box;
};
legend.addTo(map);

async function loadAreasAndRoutes() {
    const [areas, routes] = await Promise.all([fetchGyms('/api/areas/'), fetchGyms('/api/routes/')]);
    const areaSelect = document.getElementById('areaSelect');
    const routeSelect = document.getElementById('routeSelect');

    if (areas) {
        L.geoJSON(areas, {
            style: AREA_STYLE,
            onEachFeature: (feature, layer) => {
                areaShapes[feature.id] = layer;
                layer.bindTooltip(feature.properties.name);
                areaSelect.add(new Option(feature.properties.name, feature.id));
                coverageArea.add(new Option(feature.properties.name, feature.id));
            }
        }).eachLayer(layer => areaLayer.addLayer(layer));
    }

    if (routes) {
        L.geoJSON(routes, {
            style: ROUTE_STYLE,
            onEachFeature: (feature, layer) => {
                routeShapes[feature.id] = layer;
                layer.bindTooltip(`${feature.properties.name} (by ${feature.properties.owner})`);
                routeSelect.add(new Option(feature.properties.name, feature.id));
            }
        }).eachLayer(layer => routeLayer.addLayer(layer));
    }
}

function resetShapeStyles() {
    Object.values(areaShapes).forEach(s => s.setStyle(AREA_STYLE));
    Object.values(routeShapes).forEach(s => s.setStyle(ROUTE_STYLE));
}

// Gyms in an area -> GET /api/areas/<id>/gyms/
async function searchArea(areaId) {
    if (!areaId) return;
    lastSearch = () => searchArea(areaId);
    clearSearchShapes();
    resetShapeStyles();
    document.getElementById('routeSelect').value = '';

    const data = await fetchGyms(`/api/areas/${areaId}/gyms/?${getFilterParams()}`);
    if (!data) return;

    const shape = areaShapes[areaId];
    shape.setStyle(AREA_HIGHLIGHT);
    map.fitBounds(shape.getBounds(), fitPadding(30));

    showGyms(data.gyms.features);
    showMessage(data.total_found === 0 ? `No gyms in ${data.area}.` : '');
    closeSidebarOnMobile();
}

// Gyms along a route -> GET /api/routes/<id>/gyms/?buffer_m=
async function searchRoute(routeId) {
    if (!routeId) return;
    lastSearch = () => searchRoute(routeId);
    clearSearchShapes();
    resetShapeStyles();
    document.getElementById('areaSelect').value = '';

    const bufferM = Number(document.getElementById('buffer').value);
    const params = withFilters(new URLSearchParams({ buffer_m: bufferM }));
    const data = await fetchGyms(`/api/routes/${routeId}/gyms/?${params}`);
    if (!data) return;

    const shape = routeShapes[routeId];
    shape.setStyle(ROUTE_HIGHLIGHT);
    shape.bringToFront();
    map.fitBounds(shape.getBounds(), fitPadding(40));

    showGyms(data.gyms.features);
    showMessage(data.total_found === 0 ? `No gyms within ${bufferM} m of this route.` : '');
    closeSidebarOnMobile();
}

document.getElementById('areaSelect').addEventListener('change', e => searchArea(e.target.value));
document.getElementById('routeSelect').addEventListener('change', e => searchRoute(e.target.value));
// Re-run the route search when the distance changes
document.getElementById('buffer').addEventListener('change', () => {
    searchRoute(document.getElementById('routeSelect').value);
});

// ===== Coverage analysis: "gym deserts" -> GET /api/gyms/coverage/ =====
const coverageRadius = document.getElementById('coverageRadius');
const coverageArea = document.getElementById('coverageArea');
const coverageStats = document.getElementById('coverageStats');

const coverageLayer = L.featureGroup().addTo(map);
layerControl.addOverlay(coverageLayer, 'Gym deserts');

const GAP_STYLE = { color: COLORS.red, weight: 1, fillColor: COLORS.red, fillOpacity: 0.35 };
const COVERED_STYLE = { stroke: false, fillColor: COLORS.green, fillOpacity: 0.12 };

async function showCoverage() {
    const radiusM = Number(coverageRadius.value);
    const params = withFilters(new URLSearchParams({ radius_m: radiusM }));
    if (coverageArea.value) params.set('area', coverageArea.value);

    coverageStats.textContent = 'Calculating...';
    const data = await fetchGyms(`/api/gyms/coverage/?${params}`);
    if (!data) {
        coverageStats.textContent = '';
        return;
    }

    coverageLayer.clearLayers();
    // Green = within walking distance of a gym, red = gym desert
    if (data.covered) {
        L.geoJSON(data.covered, { style: COVERED_STYLE, interactive: false }).addTo(coverageLayer);
    }
    if (data.gaps) {
        L.geoJSON(data.gaps, { style: GAP_STYLE })
            .bindTooltip(`No gym within ${formatDistance(radiusM)}`, { sticky: true })
            .addTo(coverageLayer);
    }
    if (coverageLayer.getLayers().length) {
        map.fitBounds(coverageLayer.getBounds(), fitPadding(20));
    }
    closeSidebarOnMobile();

    coverageStats.innerHTML = `
        <strong>${data.coverage_percent}%</strong> of ${escapeHtml(data.study_area)} is within
        ${formatDistance(radiusM)} of a gym.<br>
        Gym deserts: <strong>${data.gap_km2} km²</strong> of ${data.area_km2} km².
    `;
}

function clearCoverage() {
    coverageLayer.clearLayers();
    coverageStats.textContent = '';
}

function formatDistance(metres) {
    return metres >= 1000 ? `${metres / 1000} km` : `${metres} m`;
}

document.getElementById('coverageBtn').addEventListener('click', showCoverage);
document.getElementById('coverageClearBtn').addEventListener('click', clearCoverage);

// ===== Gym check-ins (geofencing) - only for logged-in users =====
const isLoggedIn = document.body.dataset.authenticated === 'true';
const CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]').content;
const GEOFENCE_CHECK_INTERVAL_MS = 15000;   // ask the server at most every 15 s (saves battery + requests)

let geofenceWatchId = null;      // id from watchPosition, used to stop tracking
let lastGeofenceCheck = 0;       // time of the last server check
let userMarker = null;           // green dot showing where you are
let pendingCheckIn = null;       // {gym, lat, lng} waiting for the user to tap "Check in"
const promptedGymIds = new Set();   // only prompt once per gym per session

function setGeofenceStatus(text) {
    document.getElementById('geofenceStatus').textContent = text;
}

function startGeofence() {
    if (!('geolocation' in navigator)) {
        setGeofenceStatus('Your browser does not support location tracking.');
        return;
    }
    lastGeofenceCheck = 0;
    // watchPosition calls onPositionUpdate every time the device moves
    geofenceWatchId = navigator.geolocation.watchPosition(onPositionUpdate, onPositionError, {
        enableHighAccuracy: true,
        maximumAge: 10000,
        timeout: 20000
    });
    updateGeofenceButton(true);
    setGeofenceStatus('Watching your location...');
}

function stopGeofence() {
    navigator.geolocation.clearWatch(geofenceWatchId);
    geofenceWatchId = null;
    if (userMarker) {
        map.removeLayer(userMarker);
        userMarker = null;
    }
    updateGeofenceButton(false);
    setGeofenceStatus('Check-in tracking is off.');
}

function updateGeofenceButton(isOn) {
    const button = document.getElementById('geofenceBtn');
    button.textContent = isOn ? 'Stop check-in tracking' : 'Start check-in tracking';
    button.setAttribute('aria-pressed', String(isOn));
    button.classList.toggle('btn-success', isOn);
    button.classList.toggle('btn-outline-success', !isOn);
}

async function onPositionUpdate(position) {
    const { latitude: lat, longitude: lng } = position.coords;
    showUserMarker(lat, lng);

    // Throttle: GPS can fire several times a second
    const now = Date.now();
    if (now - lastGeofenceCheck < GEOFENCE_CHECK_INTERVAL_MS) return;
    lastGeofenceCheck = now;

    const params = new URLSearchParams({ lat, lng });
    const data = await fetchGyms(`/api/visits/nearby/?${params}`);
    if (!data) return;

    if (!data.gym) {
        setGeofenceStatus(`No gym within ${data.checkin_radius_m} m of you.`);
        return;
    }
    setGeofenceStatus(`You're ${data.gym.distance_m} m from ${data.gym.name}.`);
    if (!promptedGymIds.has(data.gym.id)) {
        promptedGymIds.add(data.gym.id);
        showCheckInPrompt(data.gym, lat, lng);
    }
}

function onPositionError(error) {
    const messages = {
        1: 'Location permission denied. Allow location access to use check-ins.',
        2: 'Your location is unavailable right now.',
        3: 'Finding your location timed out. Still trying...'
    };
    setGeofenceStatus(messages[error.code] || 'Could not get your location.');
}

function showUserMarker(lat, lng) {
    if (!userMarker) {
        userMarker = L.circleMarker([lat, lng], {
            radius: 8,
            fillColor: COLORS.yellow,
            color: '#ffffff',
            weight: 3,
            fillOpacity: 1
        }).addTo(map).bindTooltip('You');
    } else {
        userMarker.setLatLng([lat, lng]);
    }
}

function showCheckInPrompt(gym, lat, lng) {
    pendingCheckIn = { gym, lat, lng };
    document.getElementById('checkinToastText').textContent =
        `You're ${gym.distance_m} m from ${gym.name}. Check in?`;
    bootstrap.Toast.getOrCreateInstance(document.getElementById('checkinToast')).show();
}

// POST /api/visits/ - the server re-checks the distance before saving
async function checkIn() {
    if (!pendingCheckIn) return;
    const { gym, lat, lng } = pendingCheckIn;

    try {
        const response = await fetch('/api/visits/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF_TOKEN },
            body: JSON.stringify({ gym_id: gym.id, lat, lng })
        });
        const data = await response.json();

        if (response.ok) {
            setGeofenceStatus(`Checked in at ${gym.name}.`);
            loadVisits();
        } else {
            setGeofenceStatus(data.error || data.detail || 'Check-in failed.');
        }
    } catch (error) {
        console.error('Check-in failed:', error);
        setGeofenceStatus('Check-in failed. Check your connection.');
    } finally {
        pendingCheckIn = null;
        bootstrap.Toast.getOrCreateInstance(document.getElementById('checkinToast')).hide();
    }
}

// GET /api/visits/ - show the user's 5 most recent check-ins
async function loadVisits() {
    const data = await fetchGyms('/api/visits/');
    if (!data) return;

    const list = document.getElementById('visitList');
    const visits = data.results.slice(0, 5);
    list.innerHTML = visits.length
        ? visits.map(v => `
            <li class="list-group-item px-0">
                <strong>${escapeHtml(v.gym_name)}</strong><br>
                <span class="text-muted">${new Date(v.visited_at).toLocaleString()}</span>
            </li>`).join('')
        : '<li class="list-group-item px-0 text-muted">No visits yet</li>';
}

if (isLoggedIn) {
    document.getElementById('geofenceBtn').addEventListener('click', () => {
        geofenceWatchId === null ? startGeofence() : stopGeofence();
    });
    document.getElementById('checkinConfirmBtn').addEventListener('click', checkIn);
    loadVisits();
}

// ===== Offline banner =====
// navigator.onLine is false when the device has no network connection
function updateOnlineStatus() {
    document.getElementById('offlineBanner').classList.toggle('d-none', navigator.onLine);
}
window.addEventListener('online', updateOnlineStatus);
window.addEventListener('offline', updateOnlineStatus);

// ===== Service worker (PWA offline support) =====
if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js')
            .catch(error => console.error('Service worker registration failed:', error));
    });
}

// ===== Start =====
updateOnlineStatus();
loadAreasAndRoutes();
loadFacilities();
initMap();