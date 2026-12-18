# Scientific execution and capability layer

This is an incremental, review-only extension of the existing NORA engine, not a production or safety certification. The G0–G6 runner validates method-demo structure; operational approval is always false. Existing source connectors may still use clearly labelled synthetic/cache fallbacks. The new evidence connectors do not silently manufacture data.

## Execution and verification

```mermaid
flowchart TD
    P[Problem contract and effective parameters] --> D[Existing connectors and model]
    R[Curated capability registry] --> M[Explicit read-only MCP adapters]
    M --> E[Bounded evidence response plus source hash]
    D --> G{G0–G6 structural checks}
    G -->|Refused| F[Diagnostic record only]
    G -->|Pass| A[Method artifacts and sensitivity results]
    A --> H[Content-addressed science packet]
    P --> H
    H --> V{Recheck manifest, output bytes and summary}
    V -->|Mismatch| F
    V -->|Integrity passes| U[Method-only console, CLI, MCP]
    U --> Q[Independent domain review needed]
    E -. future raw input archive .-> Q
```

The science kernel provides strict JSON, immutable manifest records, unit-labelled metrics, explicit evidence classes, artifact hashes and independent-check declarations. Each successful legacy workflow binds its effective parameters, source-code fingerprint, environment versions, provenance metadata, output files and published workflow summary. The source fingerprint covers package Python source, data YAML/JSON and problem YAML. The manifest's seed is a placeholder when no seed is exposed; that does not establish complete stochastic replay.

The packet deliberately blocks review eligibility on raw-input replay, independent domain validation and metric-unit review. Hashes detect inconsistent stored content; they are not authenticated signatures, access control or protection against an adversary rewriting all files and hashes.

The curated registry distinguishes implemented connectors from integration candidates and access/licence conditions. MET Locationforecast, NVDB road objects and Crossref are implemented bounded read-only adapters. Their fixture and protocol tests do not establish live provider uptime. Other entries (including RoadSurf, AMPL, Rhino, QGIS, Blender, OpenFAST and EnergyPlus) describe future integration candidates, not installed/executed tools. Explicit live-connector opt-in and contact settings are documented by the registry. Offline mode overrides live opt-in.

## Run locally

```bash
pip install -e '.[all]'
NBD_OFFLINE=1 nbd capabilities road
NBD_OFFLINE=1 nbd capabilities --executable
NBD_OFFLINE=1 nbd workflow fusen
nbd verify-run <run-id>
NBD_OFFLINE=1 nbd serve
pytest
```

The MCP server adds five registry/evidence tools and one scientific-run verification tool to its existing interface. A run refusal no longer writes candidate result.csv, result.json, report.json or brief.html. Old refused-run files are not served by the HTTP artifact boundary. Reviewed results stay method-only, and prior unbound runs are labelled legacy.

## Winter maintenance

Start from approved contract rules and measured service outcomes, not assumed dose coefficients. The existing synthetic salting calculator is a non-actionable demonstration; its cost difference is not proven savings. The observed-study candidate check requires disjoint observation identities, paired exposure, reviewed rule/protocol/measurement references and independent blocks, plus conservative confidence bounds for both friction and cost. It is not an automated treatment recommendation. RoadSurf, approved rule ingestion, raw observations and contractor/inspector integration are next work, not implemented.

## Candidate promotion and future integrations

1. Archive raw inputs with schema, licence and immutable content hash.
2. Fit and freeze a candidate on training periods; compare on independently defined holdouts.
3. Require reviewer identity, domain validation, calibrated uncertainty and safety/contract acceptance.
4. Register failures, corrections and measured outcomes; only approved versions can be promoted.
5. Add isolated, licence-aware software workers (Linux scientific containers and dedicated licensed CAD workers), durable job scheduling and bounded MCP calls.

Do not grant an agent arbitrary shell execution via MCP. Do not connect machinery or expose restricted infrastructure data without separate authorisation. External software licensing, accounts, execution workers and field deployment remain outstanding.
