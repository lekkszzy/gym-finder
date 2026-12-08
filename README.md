# Dublin Gym Finder

Dublin Gym Finder is a location-based web app for finding gyms around Dublin. You can find the gyms closest to you, search inside a radius, look at gyms in a certain area or along a route, filter by price and opening hours, and check in when you get to a gym. It also shows "gym deserts", which are parts of Dublin where there's no gym within walking distance.

I started it for CA1 in Advanced Web Mapping (TU Dublin) and extended it for CA2. The CA2 version runs on a cloud server with HTTPS, works as an installable app on your phone (PWA), has an Android build, and uses around 460 real gyms imported from OpenStreetMap instead of just my sample data.

**Live app:** https://gymfinder.duckdns.org
**Repo:** https://github.com/lekkszzy/gym-finder

## What's new in CA2

- **Deployed to the cloud.** It runs on an Oracle Cloud (Always Free) Ubuntu server with Docker Compose. Caddy sits in front and gets the HTTPS certificate from Let's Encrypt automatically.
- **Real data.** 461 gyms imported from OpenStreetMap with the Overpass API (`import_osm_gyms`). Running it again updates gyms instead of duplicating them.
- **Chain prices.** OSM has no prices, so `set_chain_prices` matches gym names to the big chains (FLYEfit, Energie, Ben Dunne etc.) and fills in their published starting price and website. That gave 25 real gyms a price.
- **Smart filters.** Open 24/7, open now (this handles gyms that close after midnight), max price and facilities. The filters apply to every search, not just the main list.
- **Gym deserts.** A coverage analysis done in PostGIS. Every gym gets a walking-distance buffer, the buffers are merged, and the uncovered part of Dublin is shown in red with a percentage.
- **Check-ins (geofencing).** When you're logged in and tracking is on, the app watches your location. Within 100 m of a gym it asks if you want to check in. The server checks the distance again itself, so you can't fake it, and there's a 1 hour cooldown per gym.
- **PWA.** Installable from the browser and works offline with the gyms and map tiles you've already seen. It uses a service worker and a manifest.
- **Android app.** A Cordova wrapper that GitHub Actions builds into an APK on every push.
- **New design.** My lecturer pointed out that a lot of our layouts looked the same because they came from the lab notes, so I redesigned mine. The map now fills the screen with a floating panel (a bottom sheet on phones), and the markers are weight plates: blue for a gym, green for open 24/7, and a dark stack with a number for a group of gyms.

## Tech stack

| Part | What I used |
|---|---|
| Backend | Django 5.2, GeoDjango, Django REST Framework, djangorestframework-gis, django-filter |
| Database | PostgreSQL 16 + PostGIS 3.4 |
| Frontend | Leaflet 1.9, Leaflet.markercluster, Bootstrap 5.3, plain JavaScript |
| Map tiles | OpenStreetMap |
| Server | gunicorn, whitenoise (static files), Caddy (reverse proxy + HTTPS) |
| Hosting | Oracle Cloud Always Free (ARM VM, Ubuntu 24.04), DuckDNS for the domain |
| Mobile | PWA (service worker + manifest), Apache Cordova for the Android APK |
| CI | GitHub Actions (builds the APK) |

## How it's deployed

```mermaid
flowchart LR
    U[Browser / phone / Android app] -- "HTTPS :443" --> C

    subgraph vm["Oracle Cloud VM (Ubuntu, Docker Compose)"]
        C["caddy<br/>reverse proxy + Let's Encrypt"]
        W["web<br/>Django + gunicorn + whitenoise"]
        D[("db<br/>PostgreSQL + PostGIS")]
        C -- "frontend network" --> W
        W -- "backend network" --> D
    end

    D --- V[(volume: postgres data)]
    U -- "map tiles" --> OSM[OpenStreetMap tile server]
```

There are two Docker networks on purpose. Caddy can only talk to the web container, and only the web container can talk to the database, so the database isn't reachable from outside at all. The only open ports on the server are 22 (SSH), 80 and 443.

To deploy a change I push to GitHub, SSH into the server and run `deploy.sh`. It pulls the code, rebuilds the web image (which runs `collectstatic`), restarts the containers and prunes old images. Migrations run automatically when the web container starts.

## API

Everything spatial comes back as GeoJSON. Anyone can read; writing needs a login (and gyms, areas and facilities can only be changed by an admin). Lists are paged, 100 per page.

| Endpoint | What it does |
|---|---|
| `GET /api/gyms/` | All gyms (supports the filters below, `?search=` and `?ordering=`) |
| `GET /api/gyms/<id>/` | One gym |
| `GET /api/gyms/nearest/?lat=&lng=&limit=5` | Nearest gyms to a point, closest first |
| `GET /api/gyms/within-radius/?lat=&lng=&radius_km=5` | Gyms within a radius (km) |
| `GET /api/areas/<id>/gyms/` | Gyms inside an area polygon |
| `GET /api/routes/<id>/gyms/?buffer_m=500` | Gyms within a distance of a route |
| `GET /api/gyms/coverage/?radius_m=1000&area=<id>` | Gym deserts: covered area, uncovered area and % covered |
| `GET /api/areas/`, `/api/routes/`, `/api/facilities/` | The other layers (routes can only be edited by their owner) |
| `GET/POST /api/visits/` | Your check-ins / check in at a gym (logged in) |
| `GET /api/visits/nearby/?lat=&lng=` | Is there a gym within check-in range of me? |

**Filters** work on all the gym searches above: `open_24_7=true`, `open_now=true`, `max_price=40`, `facilities=1,3` (gym must have all of them).

**Errors:** 400 for missing or bad values (coordinates have to be in Ireland), 403 if you don't have permission, 404 if something doesn't exist, 409 if you try to check in at the same gym again within an hour.

## Database

| Model | Geometry | Key fields |
|---|---|---|
| `Gym` | Point | name, address, monthly_price, opening/closing time, is_24_hours_open, website, facilities, osm_ref |
| `Area` | Polygon | name |
| `Route` | LineString | name, owner |
| `Facility` | none | name, description |
| `Visit` | none | user, gym, visited_at, distance_m |

Geometry is stored in SRID 4326 (lat/lng) with a GiST index on each geometry column. For anything measured in metres (buffers, the coverage analysis), the queries transform to **Irish Transverse Mercator (EPSG:2157)** first, because degrees aren't a real distance. All the spatial queries are written with the Django ORM and GeoDjango functions. There's no raw SQL.

## Running it locally

You need Docker Desktop and Git.

```bash
git clone https://github.com/lekkszzy/gym-finder.git
cd gym-finder
cp .env.example .env              # then put in your own values
docker compose up --build -d
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose run --rm web python manage.py loaddata sample_data
```

Then open http://localhost:8000. pgAdmin is on http://localhost:5050 (its login is in `.env`).

To get the real Dublin gyms and the chain prices:

```bash
docker compose run --rm web python manage.py import_osm_gyms --dry-run   # check first
docker compose run --rm web python manage.py import_osm_gyms
docker compose run --rm web python manage.py set_chain_prices
```

### Tests

```bash
docker compose run --rm web python manage.py test
```

There are 67 tests. They cover the API, the spatial queries, the OSM parsing, the coverage analysis, check-ins and cooldowns, the filters and the chain pricing.

## Running it in production

On the server I use `compose.prod.yml` with a `.env.prod` file (there's a template in `.env.prod.example`, and the real one is never committed). The first time:

```bash
cp .env.prod.example .env.prod      # fill in the domain, a strong DB password and a new secret key
docker compose -f compose.prod.yml --env-file .env.prod up --build -d
```

After that it's just `bash deploy.sh`. The containers have `restart: unless-stopped`, so they come back by themselves if the server reboots.

## Android app

The `mobile/` folder is a small Cordova project that opens the live site in an app window. The GitHub Actions workflow in `.github/workflows/android.yml` builds a debug APK on every push to `main`, and you can download it from the workflow run's artifacts.

## How to use it

1. **Browse.** All gyms are on the map. Click a plate for its details (price, hours, facilities, directions and website), or click a gym in the list to zoom to it.
2. **Near me.** Press **Use my location** or tap the map, then **Nearest 5** or **All within radius**.
3. **Areas & routes.** Pick an area to see the gyms inside it, or a route to see the gyms along it.
4. **Filters.** Open **Filters** to only show gyms that are open now, open 24/7, under a price, or have certain facilities.
5. **Deserts.** Choose a walking distance and press **Show gym deserts**. The red parts have no gym in range.
6. **Visits.** Log in, turn on check-in tracking, and you'll get a prompt when you're at a gym. Your recent visits are listed underneath.
7. **Install it.** On a phone, use "Add to Home screen" in the browser to install it like an app.

## Check-ins working

Tested on the live site on 8 Dec 2026, with the location set to West Wood Club using Chrome DevTools → Sensors. The server re-checks the distance in PostGIS, so a check-in only works within 100 m of a real gym.

**1. Geofence detects the gym**

![Check-in prompt: 0 m from West Wood Club](docs/screenshots/checkin-prompt.png)

**2. Check-in saved to Recent visits**

![West Wood Club in Recent visits](docs/screenshots/checkin-saved.png)

**3. Second check-in within the hour is blocked (409 Conflict)**

![Already checked in within the last hour](docs/screenshots/checkin-cooldown.png)

## Known limitations

- **Missing data.** Most OSM gyms don't have prices, hours or facilities, so those filters mainly match the chain gyms and my sample gyms. Gyms with no data show "not listed" instead of a made-up value.
- **Prices go out of date.** Chain prices were checked in December 2026 and every one has its source written in `gyms/pricing.py`.
- **Ireland only.** Searches outside Ireland are rejected.
- **Background tracking.** Check-ins only work while the app is open. Browsers don't let a website track location in the background, which is probably a good thing.
- **Debug APK.** The Android build is a debug APK, so it isn't signed for the Play Store.

## Acknowledgements

- The structure grew out of my own Advanced Web Mapping labs 3–6 (Docker setup, Django settings, the Leaflet map and the tests).
- Permissions and `perform_create` are adapted from the Django REST Framework docs. `GeoFeatureModelSerializer` and `GeoJsonPagination` come from the djangorestframework-gis docs.
- Gym locations © OpenStreetMap contributors (ODbL). The Barlow font is by Jeremy Tribby, under the SIL Open Font License (`static/fonts/OFL.txt`).
- I used Claude (Anthropic) during this project, which the lecturer allowed. It helped with the deployment set-up, the coverage and check-in features, the redesign, the tests and debugging. I went through all of it, tested it on the live server and made sure I can explain how each part works.
