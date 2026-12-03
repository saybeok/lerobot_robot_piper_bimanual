# Leader input modes

PiPER master mode can be silent while the arm is stationary. This behavior
was reproduced during installation and matches the SDK collaborator's
[explanation in issue #112](https://github.com/agilexrobotics/piper_sdk/issues/112#issuecomment-4515586181).
It is not evidence by itself of incorrect CAN names or a broken arm.

## Select the input contract

| Option | Interpretation | Behavior during silence |
| --- | --- | --- |
| `--teleop.leader_input_mode=continuous` | Periodic input samples; the original default | Reject samples older than `max_sample_age_s` |
| `--teleop.leader_input_mode=event_hold` | Complete requested-target events | Keep the last accepted target and report `quiet_or_offline` |

Use `event_hold` explicitly for a master with the observed stationary behavior.
It changes the meaning of source silence, not the follower's motion guards.
There is no role, firmware, mode, zero, torque or parking change in this option.

## Initial input and independent arms

Before an initial action can be returned, each selected leader must provide
one complete set of `0x155`, `0x156`, `0x157` and `0x159` frames. No zeros or
assumed start pose are substituted. Configure a practical initial wait:

```bash
--teleop.leader_input_mode=event_hold \
--teleop.connect_timeout_s=60
```

During that wait, move each supported leader slightly so it publishes its
first target; left and right can publish at different times. The input
connection sends no follower motion. Both follower poses must still match
the requested start poses before the first motion command is accepted.

The exact flags are shown as part of complete commands in
[WORKFLOWS.md](WORKFLOWS.md) and [QUICKSTART_KO.md](QUICKSTART_KO.md).

## Accepting a new target

The receiver keeps a separate committed snapshot for each arm. All four
receive timestamps must advance past that snapshot before it can be replaced.
The newly received values must be fresh, finite, in width mode and within the
configured per-side receive window (50 ms by default). Original kernel receive
timestamps are preserved. This bounded window is not a hardware cycle counter
or proof of simultaneous joint sampling.

If only part of a new set arrives, the old committed target is retained for
at most the configured window. The first partial arrival starts that deadline;
repeating one ID cannot extend it. An incomplete set, reversed or invalid
time, changed payload without a new timestamp, invalid value, or observed
transport failure faults the session. New targets still pass declared units,
physical bounds and gripper calibration. The two independent leaders do not
need a shared receive-time window.

## What holding means

`get_action()` returns the last requested 7D/14D target. It does not label that
value as a newly measured position. The teleoperator exposes `input_status`
with the committed snapshot sequence, original frame ages, last event age,
pending frames and `waiting`, `receiving` or `quiet_or_offline` state.

Every call still checks the backend for reported transport errors. However,
a silent but connected master and a silently powered-off or disconnected
source cannot be distinguished without an independent validated heartbeat.
`quiet_or_offline` intentionally leaves that fact unknown. `is_connected`
describes the local connection resources, not proof that a silent source is
alive. A normal `ok` diagnostic result means the captured data passed the
selected checks, not that it provides an ongoing source heartbeat.

Followers continue receiving the same accepted target during quiet input.
They can finish an already accepted move; target retention is not an emergency
stop. Follower frame freshness, mode/enable checks, tracking mismatch, command
deadlines and per-command target-rate limits all remain active. In particular,
the rate interval is never increased to the time since the last leader event.
A large jump after silence can therefore still be rejected.

Explicit recording pause/resume remains a separate operation. It suspends
new target delivery during save/reset and rechecks startup alignment on resume;
quiet input does not invoke pause, erase a fault or rearm a follower.

## Read-only installation check

```bash
piper-v3-check \
  --leader-input-mode event_hold \
  --timeout 30 \
  --observe-seconds 1 \
  --leader-ports can_leader1 can_leader2 \
  --follower-ports can_follower1 can_follower2
```

All receive paths are opened before waiting. Progress goes to the terminal's
standard error; the final JSON goes to standard output. Move the leaders one
at a time after the opening message. The checker observes each port after its
first complete sample, preserves actual frame ages and reports its input
state. It never enables motors or sends target commands. A source with no
initial event is reported as waiting rather than identified as a hardware
fault. `Ctrl+C` closes all opened receive paths.

## Recording contract

Recorded `action` contains the targets actually sent, including repeated held
targets. `observation.state` remains fresh follower feedback. The sidecar stores
`piper_v3_leader_input_semantics="event_target_hold"` and
`piper_v3_leader_idle_liveness="unknown"`. Resume requires the same input mode;
legacy 0.2.0 datasets keep their continuous interpretation.
