# Repository metadata proposal

These descriptions and topics describe the scope of the repositories, not a certification. Apply from an authenticated GitHub session with repository administration capability. Keep existing relevant topics; the commands add, rather than remove, topics. The execution connector used for this upgrade does not expose repository settings writes.

```bash
gh repo edit Astheno-sphere/NORA_BUILD_DAY --description "Norwegian industrial decision research: provenance-labelled scenarios, scientific run verification, capability discovery, MCP and geospatial digital twins." --add-topic scientific-computing --add-topic reproducibility --add-topic decision-support --add-topic model-context-protocol
gh repo edit Astheno-sphere/computational_Logistics --description "Computational logistics and urban systems research: agent-based transport, network routing, operations research, scenario analysis and scientific visualisation." --add-topic computational-logistics --add-topic agent-based-modeling --add-topic transport-planning --add-topic scientific-visualization
gh repo edit Astheno-sphere/offshore_simulations --description "Offshore and maritime simulation research: vessel logistics, geospatial scene contracts, weather-aware scenarios and validated scientific visualisation." --add-topic maritime --add-topic offshore-energy --add-topic simulation --add-topic scientific-visualization
```

Use the corresponding project README and architecture for actual implementation status. Review branches are not deployed production services.
