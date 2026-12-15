# BarentsWatch AIS API notes

Checked 2026-12-15 against the official developer docs and the live OpenAPI specs.

## Status

- Live on GitHub Actions 2026-12-15: `fetch-data` prefetched 4008 latest positions
  and the `data-latest` release now carries the AIS cache.
- No `BW_CLIENT_ID` / `BW_CLIENT_SECRET` set in this local workspace, so local
  `nbd probe` skips AIS and local `nbd prefetch` reads cache or stays synthetic.
- The endpoints answer without a token with HTTP 401. The token endpoint answers
  with HTTP 400 `invalid_client` for dummy credentials. Both services are reachable.

## Access and auth

Register a user at https://www.barentswatch.no/minside/ and create an API client.
Use scope `ais`. The API is free but requires authentication.

Env vars for `nbd`:

```text
BW_CLIENT_ID=
BW_CLIENT_SECRET=
```

GitHub secrets: `BARENTSWATCH_AIS_CLIENT_ID` and `BARENTSWATCH_AIS_CLIENT_SECRET`.
The workflows map them to `BW_CLIENT_ID` and `BW_CLIENT_SECRET`.

Token request (form body, not headers):

```text
POST https://id.barentswatch.no/connect/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials&client_id=<id>&client_secret=<secret>&scope=ais
```

Response: `{"access_token": "...", "expires_in": ..., "token_type": "Bearer"}`.
Send the token as `Authorization: Bearer <access_token>`.

## Live AIS API

Base URL: `https://live.ais.barentswatch.no`
Docs: https://live.ais.barentswatch.no/index.html
OpenAPI: https://live.ais.barentswatch.no/live/openapi/ais/openapi.json

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/latest/combined` | Latest position per MMSI within 24 hours |
| POST | `/v1/latest/combined` | Same, with a JSON filter |
| GET, POST | `/v1/latest/ais` | Latest AIS messages per MMSI within 24 hours |
| GET, POST | `/v1/combined` | Streaming positions and static data (stays open) |
| GET, POST | `/v1/ais` | Streaming AIS messages (stays open) |
| GET, POST | `/v1/sse/combined` | Streaming combined data as server-sent events |
| GET, POST | `/v1/sse/ais` | Streaming AIS as server-sent events |
| GET | `/v1/openaisarea` | GeoJSON of the open AIS coverage area |

Query parameters for `/v1/latest/combined`: `since` (ISO date-time),
`modelType` (`Simple` or `Full`), `modelFormat` (`Json`, `Geojson` or
`FeatureCollection`).

JSON filter for POST `/v1/latest/combined`: `mmsi` (list of ints),
`shipTypes` (list of ints), `countryCodes` (list of strings),
`navigationalStatus` (list of ints), `since`, `geometry` (GeoJSON Polygon),
`modelType`, `modelFormat`.

Simple record fields: `mmsi`, `msgtime`, `longitude`, `latitude`,
`speedOverGround`, `courseOverGround`, `shipType`, `trueHeading`,
`navigationalStatus`, `rateOfTurn`, `name`, `stream`.

Full record adds: `imoNumber`, `callSign`, `destination`, `eta`, `draught`
(1/10 metre), `shipLength`, `shipWidth`, `dimensionA` to `dimensionD`,
`positionFixingDeviceType`, `reportClass`, `msgtimeStatic`, `altitude`.

The latest response usually has a few thousand vessels.

## Historic AIS API

Base URL: `https://historic.ais.barentswatch.no`
Docs: https://historic.ais.barentswatch.no/index.html
OpenAPI: https://historic.ais.barentswatch.no/openapi/ais/openapi.json

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/historic/trackslast24hours/{mmsi}` | Track of one vessel for the last 24 hours |
| GET | `/v1/historic/tracks/{mmsi}/{fromDate}/{toDate}` | Track of one vessel between two dates |
| POST | `/v1/historic/mmsiinarea` | MMSI list in a small polygon |
| GET | `/v2/historic/search?q=` | Search vessels |

`mmsiinarea` body: `msgtimefrom`, `msgtimeto` (ISO date-time) and `polygon`
(GeoJSON Polygon, less than 500 km2). The polygon input must use coordinates
in `[lon, lat]`.

The vendored client (`src/nbd/vendor/offsim/barentswatch.py`) uses the historic
path `/v1/historic/mmsiAisPositions/{mmsi}/{start}/{end}`. That path returns
HTTP 404. The OpenAPI spec lists `/v1/historic/tracks/{mmsi}/{fromDate}/{toDate}`.
Do not edit the vendored copy here. Fix it upstream and re-sync with
`tools/sync_offsim.sh`.

## Coverage and licence

Open AIS data covers the Norwegian economic zone, the Svalbard fishery
protection zone and the Jan Mayen protection zone. It excludes fishing vessels
under 15 m and leisure craft or sailing vessels under 45 m. It holds no data
older than 14 days.

The OpenAPI specs and the terms page state NLOD (Norwegian Licence for Open
Government Data). Credit "Kystverket / BarentsWatch".

## Use in nbd

`src/nbd/connectors/live.py` (`barentswatch_ais`) calls the vendored client's
`latest()` when credentials exist. It writes a normalized cache to
`.cache/barentswatch_ais_latest.json` and filters by bbox when given. The
`grieg` and `grieg_offshore` workflows read median speed from this source.
Without keys or cache, the connector returns an empty frame and the label stays
synthetic.

Check once keys exist:

```bash
.venv/bin/python -m nbd.cli probe
.venv/bin/python -m nbd.cli prefetch
```

See also: [SYSTEM.md](SYSTEM.md), [LEDGER.md](LEDGER.md), [TOOLS.md](TOOLS.md).
Official docs: https://developer.barentswatch.no/docs/category/ais
