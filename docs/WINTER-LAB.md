# Winter lab · untested research prototype

Use Compare policies to reveal all default inputs. Truck IDs start at zero. Set failure_truck to 0 and compare the same seed. The fixed four-hour policy is a synthetic reference. No observed baseline is connected.

🔴 MANUAL: Import verified network as network.nodes [[lon,lat],…] with depot first, network.edges [[fromIndex,toIndex,km,"road" or "bridge" or "tunnel",sensitiveBoolean],…] and network.forbidden [[incomingEdge,outgoingEdge],…]. Every directed edge is a service target. Supply weather as hourly rows [air °C, precipitation mm, wind m/s, solar W/m², vehicles/h] matching hours. Supply vehicles as a list of per-truck overrides to speed, capacity, dose cap, availability or bridge/tunnel access. Maintain common width for comparable runoff.

🔴 MANUAL: Calibrate road and fleet parameters against weather stations, friction, fleet and spreader records. Verify restrictions and authorised practice. Unverified imports stay scenario evidence.

Each request uses a shortest legal depot loop and greedy earliest finish within an hour. Loops can serve several eligible edges. Reloads share finite bays. Supply relief_hours as shift boundaries. No service spans the hourly boundary. Brine tracks carrier volume only. Costs cover consumption and active time. Risk sums traffic × km × friction deficit below 0.5. Only plans without missed jobs enter the cost, risk and material frontier. Failure deltas compare the same policy and frozen weather against an uninterrupted fleet. Forecast bands use assumed Gaussian noise. Refreeze is a cold-hour fraction, dew point a constant offset. MPC enumerates three doses per stage over a three-step deficit surrogate. Robust minimises the worst cost across three common temperature shifts with recourse after the initial dose. These are unvalidated proxies. Replay positions interpolate uniformly per edge. History uses hourly end states. No live telemetry, certified thresholds or dispatch authority.

Later check one-way return paths, prohibited turns, zero stock, unavailable trucks, paired weather and inventory conservation. Retain existing winter workflow for comparison.

Use probes as [hour, edge, surface °C, friction] rows. Temperature can force the surface state. Compare simulated friction with observations via MAE. A forced input is not independent validation. Use reload_bays for depot capacity and bundle for opportunistic service. The slab and friction approximations still need field calibration.
