"""Curated, read-only scientific resource discovery.

A catalog entry is not a grant of access, validation, or permission to execute
software. Only explicit connector implementations may be invoked.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import re


class Access(str, Enum):
    KEYLESS = "keyless_identified"
    ACCOUNT = "registered_account"
    RESTRICTED = "restricted_or_contract"
    LOCAL = "local_software"
    LICENCED = "licensed_software"


class Integration(str, Enum):
    CONNECTOR = "connector_implemented"
    CANDIDATE = "candidate_only"


class Verification(str, Enum):
    DOCUMENTED = "official_documentation_reviewed"
    CANDIDATE = "requires_independent_review"


@dataclass(frozen=True, slots=True)
class Capability:
    id: str
    name: str
    domains: tuple[str, ...]
    purpose: str
    access: Access
    licence: str
    documentation: str
    integration: Integration
    verification: Verification
    limitations: str

    @property
    def executable(self) -> bool:
        return self.integration is Integration.CONNECTOR

    def as_dict(self) -> dict:
        result = asdict(self)
        result.update(access=self.access.value, integration=self.integration.value,
                      verification=self.verification.value, executable=self.executable)
        return result


def _item(id: str, name: str, domains: str, purpose: str, access: Access,
          licence: str, docs: str, limitations: str, *,
          implemented: bool = False) -> Capability:
    return Capability(id, name, tuple(domains.split()), purpose, access, licence,
                      docs, Integration.CONNECTOR if implemented else Integration.CANDIDATE,
                      Verification.DOCUMENTED if implemented else Verification.CANDIDATE,
                      limitations)


REGISTRY: tuple[Capability, ...] = (
    _item("met.locationforecast", "MET Norway Locationforecast 2.0",
          "weather road offshore energy", "Current point weather forecast, including air temperature",
          Access.KEYLESS, "Provider data terms/attribution apply; no API key",
          "https://api.met.no/weatherapi/locationforecast/2.0/documentation",
          "Requires identifying User-Agent; not measured road temperature or friction; forecast only",
          implemented=True),
    _item("nvdb.road_objects", "NVDB Les V4",
          "road gis logistics urbanism", "Read a bounded page of Norwegian road objects",
          Access.KEYLESS, "NLOD; dataset-specific restrictions may apply",
          "https://dataut.vegvesen.no/dataservice/nvdb-les-nasjonal-vegdatabank",
          "X-Client required; partial page, not complete network or inspection evidence",
          implemented=True),
    _item("crossref.works", "Crossref works",
          "research literature evidence", "Discover DOI metadata for scholarly publications",
          Access.KEYLESS, "Metadata rights may vary; consult provider terms",
          "https://www.crossref.org/documentation/retrieve-metadata/rest-api/",
          "Metadata only; does not prove claims or grant full-text access", implemented=True),
    _item("met.frost", "Frost", "weather road energy",
          "Historical observations", Access.ACCOUNT, "Check MET terms and attribution",
          "https://frost.met.no/", "Client registration; not yet integrated"),
    _item("svv.datex", "Statens vegvesen DATEX", "road weather traffic logistics",
          "Roadside weather and traffic feeds", Access.RESTRICTED, "Access agreement and feed terms",
          "https://datex.no/", "Confirm feed access and observation definitions"),
    _item("kystverket.ais", "Kystverket AIS", "maritime offshore gis logistics",
          "Public maritime position data; historical AIS", Access.KEYLESS,
          "Dataset-specific attribution and coverage terms",
          "https://www.kystverket.no/", "Coverage, frequency, privacy restrictions; verify endpoints"),
    _item("entur.transport", "Entur", "urbanism transport logistics",
          "Public transport timetables and realtime feeds", Access.KEYLESS, "Check data-specific terms",
          "https://developer.entur.org/", "Required identification and access limits may vary"),
    _item("copernicus.cds", "Copernicus Climate Data Store", "climate offshore weather",
          "Climate and reanalysis", Access.ACCOUNT, "Dataset-specific terms", "https://cds.climate.copernicus.eu/",
          "Account and dataset conditions"),
    _item("geonorge.catalogue", "Geonorge", "gis terrain buildings urbanism",
          "Geographic metadata and datasets", Access.KEYLESS, "Dataset-specific rights",
          "https://www.geonorge.no/", "Access depends on dataset; no integrated download"),
    _item("roadsurf", "RoadSurf", "road weather physics", "Physical road weather model",
          Access.LOCAL, "Open-source project; verify release and dependencies",
          "https://github.com/fmidev/RoadSurf", "Needs local calibration; no live operational recommendations"),
    _item("highs", "HiGHS", "optimisation math logistics", "LP/MIP/QP solver",
          Access.LOCAL, "MIT; verify installed distribution", "https://highs.dev/", "No invocation in this connector"),
    _item("or-tools", "OR-Tools", "optimisation logistics scheduling", "Constraint programming and routing",
          Access.LOCAL, "Apache-2.0", "https://developers.google.com/optimization",
          "Validate solver formulation and scope"),
    _item("scip", "SCIP", "optimisation math", "Mixed-integer nonlinear programming",
          Access.LOCAL, "Release-dependent; confirm solver and dependency licences",
          "https://www.scipopt.org/", "No invocation in this connector"),
    _item("ampl", "AMPL", "optimisation math", "Modelling language and solver bindings",
          Access.LICENCED, "Community/academic/commercial terms; verify entitlement",
          "https://ampl.com/", "Separate licensing and sandboxed worker required"),
    _item("openmdao", "OpenMDAO", "optimisation research engineering", "Multidisciplinary design optimisation",
          Access.LOCAL, "Apache-2.0", "https://openmdao.org/", "Coupling and derivative validation required"),
    _item("sumo", "Eclipse SUMO", "transport traffic urbanism", "Microscopic traffic simulation",
          Access.LOCAL, "EPL/GPL terms; verify distribution", "https://sumo.dlr.de/",
          "Needs calibrated demand and network"),
    _item("matsim", "MATSim", "transport urbanism logistics", "Agent-based transport simulation",
          Access.LOCAL, "GPL; verify distribution", "https://matsim.org/", "Needs demand and behaviour calibration"),
    _item("qgis", "QGIS / PyQGIS", "gis visualisation urbanism", "Geospatial desktop and analysis",
          Access.LOCAL, "GPL; environment-specific dependencies", "https://qgis.org/",
          "System package/runtime required"),
    _item("blender", "Blender", "geometry visualisation building", "Geometry and rendering",
          Access.LOCAL, "GPL; asset rights separate", "https://www.blender.org/",
          "Saved scene/geometry contracts required"),
    _item("rhino.compute", "Rhino Compute / Grasshopper", "geometry parametric building",
          "Parametric geometry evaluation", Access.LICENCED, "Verify remote/compute licensing",
          "https://developer.rhino3d.com/guides/compute/", "Authorised licensed worker; data-tree schemas"),
    _item("ifcopenshell", "IfcOpenShell", "building geometry bim", "IFC authoring and analysis",
          Access.LOCAL, "LGPL/GPL components; verify installation",
          "https://ifcopenshell.org/", "IFC geometry and semantics must be validated"),
    _item("energyplus", "EnergyPlus", "building energy physics", "Building thermal and energy modelling",
          Access.LOCAL, "BSD-style project terms", "https://energyplus.net/",
          "Requires model inputs, climate context and calibration"),
    _item("pandapower", "pandapower", "energy grid engineering", "Electrical network models",
          Access.LOCAL, "BSD-3-Clause", "https://www.pandapower.org/", "Needs permitted feeder data"),
    _item("pypsa", "PyPSA", "energy grid optimisation", "Energy system planning",
          Access.LOCAL, "MIT", "https://pypsa.org/", "Verify data and optimisation assumptions"),
    _item("openfast", "OpenFAST", "offshore wind physics", "Coupled wind turbine dynamics",
          Access.LOCAL, "Apache-2.0; verify release", "https://openfast.readthedocs.io/",
          "Engineering fidelity and validation required"),
    _item("openfoam", "OpenFOAM", "offshore physics fluid", "Computational fluid dynamics",
          Access.LOCAL, "GPL; distribution-dependent", "https://www.openfoam.com/",
          "Mesh/convergence validation and dedicated worker"),
    _item("paraview", "ParaView", "visualisation physics engineering", "Scientific field inspection",
          Access.LOCAL, "BSD-style", "https://www.paraview.org/", "Dedicated rendering/data environment"),
    _item("opcua", "open62541", "industrial telemetry engineering", "OPC UA integration",
          Access.LOCAL, "MPL-2.0; verify distribution", "https://www.open62541.org/",
          "Authorised read-only telemetry first; no machinery actuation"),
    _item("docling", "Docling", "research documents evidence", "Structured document extraction",
          Access.LOCAL, "MIT project licence; model licences separate", "https://docling-project.github.io/docling/",
          "Extraction quality validation and private data clearance"),
)
_BY_ID = {entry.id: entry for entry in REGISTRY}
if len(_BY_ID) != len(REGISTRY):  # fail on catalogue authoring errors
    raise RuntimeError("duplicate capability ID")


def get_capability(capability_id: str) -> Capability:
    try:
        return _BY_ID[capability_id]
    except (KeyError, TypeError):
        raise ValueError(f"unregistered capability: {capability_id!r}") from None


def search_capabilities(query: str = "", *, limit: int = 20,
                        executable_only: bool = False) -> list[Capability]:
    """Token-ranked curated local search, not internet-wide discovery."""
    if not isinstance(query, str) or len(query) > 300:
        raise ValueError("query must be a string of at most 300 characters")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be an integer from 1 to 50")
    terms = re.findall(r"[\w-]+", query.casefold())
    matches = []
    for item in REGISTRY:
        if executable_only and not item.executable:
            continue
        primary = " ".join((item.id, item.name, *item.domains)).casefold()
        text = " ".join((primary, item.purpose, item.limitations)).casefold()
        score = sum(3 if term in primary else 1 if term in text else 0 for term in terms)
        if score or not terms:
            matches.append((score, item))
    return [item for _, item in sorted(matches, key=lambda x: (-x[0], not x[1].executable, x[1].id))[:limit]]


def capability_health(capability_id: str) -> dict:
    """Static adapter status only. Never fabricate a live health probe."""
    item = get_capability(capability_id)
    return {
        "capability": item.as_dict(),
        "status": "configured_adapter" if item.executable else "unimplemented",
        "network_health": "not_probed",
        "operationally_validated": False,
    }
