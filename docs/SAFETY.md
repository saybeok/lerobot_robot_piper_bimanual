# Runtime behavior and limits

This is experimental, non-certified software. Hardware operation must be
qualified by a person who can inspect the installation and stop the machine.
The code has no access to the user's robot installation during development.

## Explicit behavior

| Event | Software behavior | What it does not guarantee |
| --- | --- | --- |
| Import/config construction | No hardware opening | Correct physical wiring |
| `connect()` | Opens existing CAN interfaces, receives complete samples | Motor control or role assignment |
| First action, default configuration | Refuses motion | Automatic alignment |
| First action with `allow_motion=true` | Checks both targets, current poses, fresh status, mode, fresh enable feedback; writes goals | Collision-free movement |
| Optional mode transition | STANDBY then CAN_CTRL with new feedback; only stopped teaching/standby accepted | Safe posture for the transition |
| Stale data, malformed action, one-side failure | Latches fault; stops accepting new targets for the group | Braking/canceling an already accepted move |
| Command starvation | Background watchdog latches fault even if CAN feedback continues | A safety-rated watchdog on the robot controller |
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
pairs 2A5/2A6/2A7, gripper 2A8 and motor status 261..266. Every required frame is
checked for age; each arm's three joint-pair frames and both arms' joint frames
are checked for receive skew. This is not hardware-synchronized sampling.
An idle leader still needs a validated live frame stream. Do not disable stale
checks merely to accommodate a mode which sends only when moving.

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
requirements. Do not run old WeGo GUIs or SDK examples in parallel.

## Known limitations

- No physical tests of this new package were performed. Earlier user's SDK
  tests validate individual hardware functions only.
- SDK 0.7.0a1 is a prerelease. Runtime API and local thread cleanup are pinned
  to that version; upgrading requires inspection and tests.
- Firmware S-V1.9-1 is the intended first qualification target, not yet a
  plugin-validated firmware claim. No automatic firmware upgrade occurs.
- Gripper width mode only. Angular feedback is rejected; software scale/offset
  must be explicitly measured. No `abs()` or hidden clipping is used.
- Native single-episode LeRobot recording has been tested in mock mode.
  Between-episode disk work/pause can expire the watchdog; automatic rearm is
  intentionally unavailable. Multi-episode lifecycle integration is pending.
- Camera contract is implemented, but physical cameras and synchronized
  video/robot recording have not been tested.
- Disconnect errors are logged while remaining resources are cleaned up. A
  logged cleanup failure must not be treated as a verified hardware stop.

## Physical acceptance

Follow `HARDWARE_ACCEPTANCE.md`. Never create a fault-injection test that could
drop or drive an unsupported physical arm merely to reproduce a unit test.
