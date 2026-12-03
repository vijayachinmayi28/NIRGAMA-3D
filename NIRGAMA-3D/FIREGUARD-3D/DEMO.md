# Demo walkthrough (about 5 minutes)

Start with `start.bat`. All numbers shown come from the live simulation; the fixed seed makes the story repeatable.

1. **Landing** – choose *Workshop fire, east exit blocked*. Point out: building, 410 occupants, one algorithm available (CA), the planned ones listed as planned.
2. **3D twin** – rotate/zoom; switch *All floors / Ground / First*; change *Floor spacing*. Show exits (green), doors (blue), stairs (amber).
3. **Start** (speed 2×). Occupants are individual agents: grey (reacting) → blue (moving) → yellow (on stairs). Fire starts after 5 s in the workshop.
4. **Hazard overlay** – fire (orange/red) and smoke (grey) spread; the east exit marker is red (blocked); doors near the fire turn orange (unsafe).
5. **Congestion** – switch to *Density* / *Congestion*; queues form at stairs and the west exit. Dashboard: exit utilisation bars, bottleneck list, peak queue.
6. **Rerouting** – click *Block route* then a door/exit, or use the checklist: cyan route lines and the exit shares change within about a second.
7. **Agent tab → Analyse situation** (5–10 s). It runs look-ahead simulations for three strategies and, in this scenario at t≈20 s, recommends `optimised_safe`
   (90% out in 122.5 s vs 183.5 s for nearest-exit; completion 213 s vs 218 s). Read the reasons and the trace, then **Apply** and watch routes shift.
   (The recommendation depends on *when* you ask: at about 10 s it picks `optimised`; from about 20 s on, `optimised_safe`.)
   The applied run finishes at exactly the predicted time because the look-ahead is a fork of the live simulation.
8. **Compare tab → Compare nearest vs optimised** – table, deltas, curves, exit utilisation; export CSV/JSON.
9. **Honesty slide** – fire/smoke are illustrative; plain `optimised` leaves one occupant caught by fire in this scenario while `optimised_safe` does not
   (a limitation of a greedy planner that only sees current fire); the third sample shows a case no routing can fix.

## Shopping mall demo (three floors)
Pick **"Mall: concourse fire, main entrance + east exit blocked"** in the scenario list. It loads the three-floor mall
(`buildings/shopping_mall_three_floor.json`, 638 occupants), ignites the ground-floor concourse and blocks two exits.
Run it with *nearest exit*, then ask the agent / use the compare panel. Every number shown comes from a real engine run.
The mall is synthetic; the 3D view of it has not yet been checked in a browser (see DEVELOPMENT_STATUS.md).
