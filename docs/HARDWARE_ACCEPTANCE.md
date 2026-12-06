# Installation commissioning record

Korean installation entry point: [Linux reference setup](LINUX_STANDARD_KO.md).
Use the [Korean installation record](INSTALLATION_RECORD_KO.md) for a fillable
environment, device mapping and observed-result form.

Complete this record for each physical installation. Record dates, arm serial
numbers, software commit/package hashes, firmware, mounting, operator and the
observed result. Keep each entry associated with the exact software and robot
configuration used for that run.

| Check | Evidence to record |
| --- | --- |
| Physical labels and four independent 1 Mbps buses | Port, USB adapter and arm mapping |
| New environment and exact package versions | `python --version`, package versions |
| Read-only 4-port check, including stationary leaders | Initial leader events, chosen input mode, actual event ages/quiet state, follower frame ages and physical mapping |
| One leader moving while the other is stationary | Independent target updates, retained last target, restart behavior and configured motion limits |
| Gripper width and software calibration | Measured raw versus opening width, per-side scale/offset |
| Existing hardware stopping and support procedure | Responsible operator, safe workspace |
| Single-pair startup mismatch rejection | No target motion before acceptance |
| Single-pair slow tracking and gripper motion | Video, errors, measured latency |
| Other pair separately | Same evidence |
| Single-process bimanual operation | Workspace/inter-arm clearance and both mappings |
| Normal close behavior | No unintended parking/reset/disable; last target behavior observed |
| Fault response under controlled conditions | New-target suppression and actual physical response; no unsafe cable-pull tests |
| Multiple recording episodes and dataset resume | Saved episode counts, 14D action/state, no reset during save/pause |
| Physical cameras, if used | RGB shape, latency, frame age and recording |
| Episode replay | Matching first pose, episode index, bounded motion and stopping behavior |
| Policy execution | Dataset/checkpoint contract, inference timing and controlled task behavior |

Do not describe a software fault as a successful emergency stop test. The
plugin does not provide a safety-rated stop, gravity support or collision
avoidance. Use manufacturer procedures and a qualified operator.
