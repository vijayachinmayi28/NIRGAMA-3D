# Attribution

## T.R.A.G.I.C. – Crowd Evacuation (code foundation)
- Upstream: https://github.com/sankhya007/T.R.A.G.I.C (MIT licence)
- Copyright (c) 2026 Sankhyapriyo Dey. Team credited in its README: Sankyapriyo Dey, Aniket Sarkar.
- The original licence is preserved verbatim in `third_party/tragic/LICENCE`.
- **No T.R.A.G.I.C. source code is included or copied.** The Cellular Automata model in `engine/sim/crowd.py`
  is an independent implementation of the same idea (agents stepping to Moore-neighbourhood cells down a cost field),
  written for NIRGAMA 3D's multi-floor, gate-capacity architecture. T.R.A.G.I.C.'s Social Force, RVO and Continuum models
  are not integrated. If any T.R.A.G.I.C. code is adapted in future, the file will carry a header naming the original file and author
  and will be listed here.

## NIKAAS – TheGoodEngineers (concept reference only)
- A project presentation (team AH50, DSATM) used as a reference for product scope and demo quality.
- **No NIKAAS code, data or UI is used.** Its claims are unverified here; the related capabilities
  (room/door/stair graph, flow capacity, baseline vs optimised comparison) are implemented independently.

## Original to this project
Building JSON schema, validator, sample building and tests; the movement grid, hazard model, routing, CA crowd model, simulation orchestrator, decision agent, backend, frontend and tests.

## Disclaimer
Research/education prototype. Not a certified life-safety tool; it must not replace professional
fire-safety engineering or planning.
