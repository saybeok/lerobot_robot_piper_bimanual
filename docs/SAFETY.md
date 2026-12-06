# Runtime behavior and limits

This document defines the runtime's motion and stopping behavior. Before
operation, inspect the installation and identify the hardware stopping procedure.

## Explicit behavior

| Event | Software behavior | What it does not guarantee |
| --- | --- | --- |
| Import/config construction | No hardware opening | Correct physical wiring |
| `connect()` | Opens existing CAN interfaces, receives complete samples | Motor control or role assignment |
| First action, default configuration | Refuses motion | Automatic alignment |
| First action with `allow_motion=true` | Checks both targets, current poses, fresh status, mode, fresh enable feedback; writes goals | Collision-free movement |
| Optional mode transition | STANDBY then CAN_CTRL with new feedback; only stopped teaching/standby accepted | Safe posture for the transition |
| Stale follower/continuous input, malformed action, one-side failure | Latches fault; stops accepting new targets for the group | Braking/canceling an already accepted move |
| Explicit `event_hold` leader becomes quiet | Retains the last complete requested target; original receive times remain available | Detecting source power loss or disconnection from silence alone |
| Command starvation, default `command_timeout_action=fault` | Background watchdog latches fault even if CAN feedback continues | A safety-rated watchdog on the robot controller |
| Command gap, explicit `command_timeout_action=pause` | Expires the target lease; no retransmission; a new action must pass fresh feedback and both-arm startup alignment | Distinguishing an intentional file save from a stalled application, braking or removing torque |
| Episode pause | Blocks new targets and suspends the command deadline; continues feedback/mode/enable monitoring | Braking or removing torque |
| Explicit resume | Rechecks feedback and requires startup alignment on the next action | Clearing an existing fault |
| Normal close / Ctrl+C | Stops updates and closes connections | Stop, torque disable, gravity support, parking |

There are no implicit `MasterSlaveConfig`, `ResetPiper`, `DisablePiper`,
`EmergencyStop`, joint/gripper zero, or home/parking calls. This avoids
surprising resets/movements; it is not a substitute for a hardware stop.
Motors can remain energized and the last accepted target can still finish.
No automatic stop command is treated as a guaranteed pose hold.

## Motion envelope

- Targets must contain all seven or fourteen exact keys, finite real values,
  and pass declared joint/gripper ranges.
- Both sides are validated before either side receives a target. All subsequent
  normal updates stop after a failure on either side.
- CAN frames and the two arms are transmitted sequentially. A failure during
  the right-arm write can occur after the left arm received a command. There is
  no atomic rollback.
- Initial mismatch is limited to 5 degrees per joint and 5 mm at the gripper.
  This still permits motion: align more closely for initial commissioning.
- Running tracking mismatch is limited to 15 degrees/mm. Target change is
  rejected above 30 degrees/s or 40 mm/s by default, using monotonic elapsed
  command time. This is not measured actuator velocity or acceleration control.
- SDK speed ratio defaults to 20% in position/velocity MOVE J. It is not a
  physical speed certificate. High-follow mode is not implemented.
- Declared default joint bounds derive from the previously reviewed PiPER
  workspace convention, not automatic hardware limit discovery. Check the
  actual arm/gripper model and mounted workspace before selecting them.
- No collision model, inter-arm collision checking, torque sensing based
  protection, path planner, workspace map, acceleration/jerk limiter, or
  real-time scheduling guarantee is supplied.

## Feedback and transport

Each leader requires 155/156/157/159. Each follower requires status 2A1, joint
pairs 2A5/2A6/2A7, gripper 2A8 and motor status 261..266. Follower and default
`continuous` leader frames require bounded age and joint receive skew, including
the existing cross-arm check. This is not hardware-synchronized sampling.

The opt-in `event_hold` input mode supports masters which are silent while
stationary. It commits a new target only after all four per-side frames have
advanced within one bounded receive window. A partial new burst holds the
previous target only within that window and then faults if incomplete. Initial
values are never synthesized. Left and right leaders are independent event
sources and need not publish simultaneously. Cached targets retain their
original receive timestamps; `quiet_or_offline` does not assert source health.

During source silence, the follower continues to receive the same previously
accepted target. Its fresh-feedback, mode/enable, tracking and per-command rate
checks remain active. The rate interval is not expanded to the last leader
event, and silence does not clear a fault or rearm the follower. A retained
target can still finish moving the arm. A silent source power loss cannot be
distinguished from normal idle without an independent validated heartbeat.
See [LEADER_INPUT.md](LEADER_INPUT.md) for the precise contract and diagnostics.

SDK 0.7.0a1 getters expose combined mutable caches, so the plugin uses an
independent receive-only observer. Commands are encoded by the official SDK.
The real observer maps the Linux kernel receive timestamp to the host monotonic
clock and accounts for socket queue delay. Frames queued longer than 100 ms,
invalid/future timestamps and abrupt wall-clock/monotonic offset changes are
rejected. This prevents an old queued frame from appearing fresh merely because
Python has just read it. These are host timestamps, not robot hardware clocks.
The SDK transport compatibility shim adds a 50 ms send timeout and raises on
transport failure enum values. The shim depends on that exact SDK version and
is not an official extension interface. Successful kernel transmission does
not prove that the arm accepted or executed a command.

An advisory per-user interface lock prevents cooperating plugin processes
from sharing a port. It cannot block other SDK clients which ignore the lock,
processes running under another user, or two adapters connected to one physical
bus. The four-bus topology and lack of competing publishers are installation
requirements. Do not run other GUIs, SDK examples or control publishers in parallel.

## Operating conditions

- SDK 0.7.0a1 is a prerelease. Runtime API and local thread cleanup are pinned
  to that version; upgrading requires inspection and tests.
- Record the installed firmware version for each arm during commissioning.
  No automatic firmware upgrade occurs.
- Gripper width mode only. Angular feedback is rejected; software scale/offset
  must be explicitly measured. No `abs()` or hidden clipping is used.
- The native `lerobot-record` config explicitly selects
  `robot.command_timeout_action=pause`. Upstream has no device pause callback
  around file/video saves. This policy applies to any between-call gap, including
  a stalled active recording loop; the device cannot infer the reason. A gap
  expires the target lease while feedback
  and mode/enable/error monitoring continue. The next supplied action must pass
  fresh feedback and both-arm startup alignment. It neither re-enables motors
  nor changes modes on renewal. Slow/incomplete paired writes and real faults
  still latch. **The upstream reset interval keeps teleoperation active.**
- Default teleop, replay and rollout retain `command_timeout_action=fault`.
  The legacy scoped recorder uses explicit `pause_motion`/`resume_motion` calls.
  An explicit pause is never implicitly resumed by a supplied action.
- Pausing an already timed-out ACTIVE stream cannot clear its fault. Feedback
  and enable/mode changes can still fault a paused session. A new action after
  resume must arrive within the configured command deadline.
- Camera recording uses host timing and nominal dataset frame timestamps,
  without hardware synchronization. Inspect reported timing overruns.
- Native replay/rollout use the standard LeRobot dataset/policy formats. Match
  named axes, degree/mm units, camera configuration and the initial pose before
  executing them. The native rollout example explicitly disables automatic
  return with `return_to_initial_position=false`. Every target remains subject
  to the controller's limits. The additional sidecar/fingerprint checks described
  for the legacy scoped tools apply only when using those tools.
- Disconnect errors are logged while remaining resources are cleaned up. A
  logged cleanup failure must not be treated as a verified hardware stop.

## Physical acceptance

Follow `HARDWARE_ACCEPTANCE.md`. Never create a fault-injection test that could
drop or drive an unsupported physical arm merely to reproduce a unit test.
