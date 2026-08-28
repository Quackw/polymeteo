# Server68 → Server174 Shadow Workload Balance Canary V1 — 2026-08-28

## Verdict

`CANONICAL REMOTE COMPUTE ACTIVE — SINGLE WRITER PROVEN`

The safe placement pattern is working:

`Server68 immutable request + SHA256 → Server174 compute → immutable generation + SHA256 → Server68 staging`

The contour remains `SHADOW_ONLY`, but its verified generation is now the only
writer of the canonical Edge Lab outputs on Server68. It cannot affect reached,
Transition V2, paper entries, owners, PnL, live, orders, risk, or Telegram.

## Placement decisions

| Contour | Decision | Evidence |
|---|---|---|
| B06 Source Lag | Do not move; retire the heavy route | The old hourly route cost `167.530087 CPU s/hour`, at least `5.657847263 GB` logical reads/hour, `500 MiB` peak memory and about `1045 s` wall. Its replacement retirement reporter completes in about `0.7 s`. |
| Weather Dynamics Research | Do not move; archive/retire | No machine consumer required the result. The last natural run cost `33.275 CPU s` per half hour (`66.6 CPU s/hour`) and peaked at `379,363,328` bytes. |
| Edge Lab | Valid move candidate | It is shadow/research, has no economic authority, and can consume a pinned immutable request. |

The already completed B06 and Dynamics retirements therefore remove about
`234.13 CPU seconds/hour` from Server68 plus the proven B06 lower bound of
`5.66 GB logical reads/hour`. Moving either retired contour to Server174 would
only move architectural waste.

## Scheduled natural Edge Lab canary

Boundary: `EDGE_LAB_REMOTE_COMPUTE_CANARY_V1_20260828`

Natural scheduled trace on 2026-08-28 UTC:

1. Canonical comparison run on Server68: `10:18:06 → 10:19:11`, `65 s` wall,
   `11.16858 CPU s`. Server68 load reached `12.38` during the burst.
2. Request phase: `10:21:28 → 10:21:48`, `2.381 CPU s`; request id
   `0150c3bfe48d6f93043edc3cfd13b96244cca9ebd37d7b5386e7ce83ae180c81`;
   compressed archive `5,057,346` bytes with SHA256
   `ca7cfd00556336a9a0feee80e3a8a57db5dbeab0c041aa21793fbfe39e6c85ab`.
3. Compute phase on Server174: `10:23:01 → 10:23:35`, `11.824 CPU s`;
   generation `edge-lab-0150c3bfe48d6f93043edc3c`; Server174 load was
   approximately `0.91` after completion.
4. Pull/verification phase: `10:25:00 → 10:25:33`, `3.125 CPU s`, `16.6 MiB`
   memory peak. Four files were verified and staged.

End-to-end shadow staging latency was about `4 minutes`. This is acceptable for
the Edge Lab research contour and is not proposed for the causal source→card
path.

## Equivalence proof

The exact natural request archive was replayed once on Server68 as a low-priority
oracle (`nice 19`, idle I/O). Oracle cost: `11.08 s` wall, `9.78 CPU s`,
`514,984 KiB` maximum RSS.

Remote Server174 versus Server68 oracle:

- normalized `edge_lab_state.json`: identical after excluding only
  `generated_at_utc` and `updated_at_utc`;
- normalized `EDGE_LAB.json`: identical after excluding only
  `generated_at_utc`;
- `EDGE_LAB.md`: byte-identical, SHA256
  `139d60c0c75b7566d200823dce284dd9f90cebc3d09d5586a3fed15fdd990048`;
- `edge_lab_events_v2.jsonl`: byte-identical, SHA256
  `f34d059d6ddd2cf6d840bd70aefc1da7372cd56bb6ee81d3bb71f1109c90eebc`.

The canonical Edge Lab state SHA256 after the local comparison run was
`f7d9652904102b8e141f4e4d108ee4904f840b5c7062bb822ff72709b0d62677`.
The request contained that exact state hash, and the remote pull did not change
the canonical file.

A second natural pre-cutover cycle confirmed the result independently. The
Server68 comparison run cost `11.688449 CPU s`; request packaging cost
`2.702 CPU s`; Server174 compute cost `12.337 CPU s`; Server68 pull cost
`3.025 CPU s`. Normalized state/report payloads were identical and the Markdown
and event journal were byte-identical.

## Canonical single-writer activation

Activation boundary:
`EDGE_LAB_REMOTE_CANONICAL_V1_20260828T110000Z`.

The old `weather-edge-lab.timer` is disabled and inactive. The replacement
request and pull timers on Server68 and compute timer on Server174 are enabled
and active. The first post-boundary production-shadow generation was
`edge-lab-0775f0dfa3c6b1ed3d25a514`:

- request CPU: `2.298 s`;
- Server174 compute CPU: `13.890 s`;
- Server68 pull/publish CPU: `3.101 s`;
- result contract: `state_shadow_only=true`, `report_shadow_only=true`;
- publish receipt: `published`;
- events appended: `0` because the generation opened no new event;
- all three canonical file hashes matched the immutable manifest exactly.

The publisher revalidates request identity, generation, path, byte length and
SHA256 for every file. It fails closed on a tampered staged file or evidence of
a second canonical writer. Topology after activation remained `PROVEN` with
zero shared write targets, zero canonical mismatches and zero reactivated
retired units.

The first fully natural scheduled cycle after activation also closed end to
end without operator triggering:

`11:21 request → 11:23 compute → 11:25 publish` UTC.

It published generation `edge-lab-df09ea4d8aed62ebc276e241` for request
`df09ea4d8aed62ebc276e241a4f2611f0292ebebd4c7102e765999278879bb1f`.
The receipt carried the exact activation boundary and shadow-only result
contract. The SHA256 of every canonical output matched its generation manifest.

## Runtime and safety closure

- Server68 runtime identity: `PROVEN`, `477/477` entries.
- Server174 Edge Lab compute identity: `PROVEN`, `4/4` entries.
- Server68 topology: `PROVEN`, `0` canonical mismatches, `0` shared write
  targets, `0` retired units reactivated.
- Server174 executor: active after a separate malformed-TAF parser guard. Seven
  accumulated restarts occurred before that guard; no post-guard restart was
  observed during the first complete executor cycle.
- `systemctl --failed`: `0` on both hosts after the natural canary.
- Paper evidence health: `NEEDS_EVIDENCE`, not `BROKEN`; stabilization freeze
  integrity is proven, strict completed trades `5`, independent station-days
  `22/30`, delivery gaps `0`.
- Scheduled request/compute/pull timers: enabled and active.
- Full local test suite: `6397 passed`, `29 skipped`, `182 subtests passed`.
- Trading/economic mutations: `0`.

The release also installs host-specific tmpfiles contracts. They pre-create only
the Edge Lab request/staging/compute directories and prevent the initial
`226/NAMESPACE` failure from recurring after a clean deployment.

## Steady-state resource effect

The canonical switch is active. The measured half-hour economics imply
approximately:

- remove about `22.34 CPU s/hour` of canonical Edge Lab compute from Server68;
- add about `11.01 CPU s/hour` of Server68 request/pull work;
- net Server68 CPU reduction about `11.33 CPU s/hour`;
- move the roughly `500 MiB` compute memory burst to Server174;
- add about `23.65 CPU s/hour` to Server174, where the observed load stayed
  below `1` after the compute phase.

The scheduled end-to-end latency remains about four minutes and is acceptable
only for this research contour. The causal source→card path remains on Server68.
After the natural post-boundary cycle, runtime identity was `477/477 PROVEN` on
Server68 and `4/4 PROVEN` for the Server174 compute overlay. Topology was
`121/121 PROVEN`, shared writers `0`, retired reactivations `0`, failed-last-run
units `0`; `systemctl --failed` was empty on both hosts. The executor restart
counter remained stable at `7` after the TAF guard.
