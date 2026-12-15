# BarentsWatch AIS API

Checked 2026-12-15 against the public OpenAPI document at
`https://developer.barentswatch.no/docs/bfd/ais-openapi.json` and the
BarentsWatch developer portal. The test calls used dummy credentials and
no token, so field shapes come from the OpenAPI schema, not a live pull.

## Authentication

- Token endpoint: `POST https://id.barentswatch.no/connect/token`
- Grant: `client_credentials` with scope `ais`
- Form fields: `client_id`, `client_secret`, `scope=ais`, `grant_type=client_credentials`
- Live endpoints return `401` without a bearer token.
- The token endpoint with dummy credentials returns `400 invalid_client`.
- Use `BW_CLIENT_ID` and `BW_CLIENT_SECRET` in the environment or in `.env`.

## Endpoints

- Latest positions: `GET https://live.ais.barentswatch.no/v1/latest`
  - Returns the latest position for every vessel with a recent signal.
  - Each item has `mmsi`, `latitude`, `longitude`, `speedOverGround`, `courseOverGround`,
    `trueHeading`, `navStatus`, `shipType` and `msgtime`.
  - The connector maps this to normalized AIS rows: `mmsi`, `lat`, `lon`, `sog`, `cog`,
    `heading`, `nav_status`, `ship_type`, `time`.
- Historic tracks: `GET https://historic.ais.barentswatch.no/v1/historic/tracks/{mmsi}/{fromDate}/{toDate}`
  - Date format: ISO 8601 date or timestamp.
  - The vendored path `/v1/historic/mmsiAisPositions/{mmsi}/{fromDate}/{toDate}` returns `404`.
    Use the OpenAPI path above.
  - The OpenAPI also lists `GET /v1/historic/tracks/bbox/{fromDate}/{toDate}` and
    `GET /v1/historic/tracks/area/{fromDate}/{toDate}` for bounding boxes and areas.

## Limits and licence

- Live positions are rate limited per client. Poll at most once per minute.
- Historic date ranges are limited; keep windows short and cache the result.
- Data is from the Norwegian Coastal Administration via BarentsWatch.
  Check the BarentsWatch terms before redistribution. The repository caches
  responses under `.cache/` and does not publish raw AIS data in release assets.

## Use in nbd

- Connector: `src/nbd/connectors/barentswatch_ais.py`
- Probe: `p_barentswatch_ais` calls the token endpoint and latest positions.
- Live pull: `nbd prefetch` and `fetch-data` write `.cache/barentswatch_ais_latest.json`.
- Grieg workflows use the median AIS speed as an input labelled `live`, `cache` or `synthetic`.

Note: the connector still calls the historic path only on explicit requests. Fix the
historic URL to `/v1/historic/tracks/...` before using historic tracks in a workflow.
