# New-plugin physical acceptance record

All rows below are **pending**. Do not copy earlier official-SDK demonstration
results into this record as if they tested this plugin. Record dates, serial
numbers, software commit/package hashes, firmware, installation, operator and
the observed result when qualification is actually performed.

| Check | Pending evidence |
| --- | --- |
| Physical labels and four independent 1 Mbps buses | Port, USB adapter and arm mapping |
| New environment and exact package versions | `python --version`, package versions |
| Read-only 4-port check, including stationary leaders | All required frame ages and model/role consistency |
| Gripper width and software calibration | Measured raw versus opening width, per-side scale/offset |
| Existing hardware stopping and support procedure | Responsible operator, safe workspace |
| Single-pair startup mismatch rejection | No target motion before acceptance |
| Single-pair slow tracking and gripper motion | Video, errors, measured latency |
| Other pair separately | Same evidence |
| Single-process bimanual operation | Workspace/inter-arm clearance and both mappings |
| Normal close behavior | No unintended parking/reset/disable; last target behavior observed |
| Fault response under controlled conditions | New-target suppression and actual physical response; no unsafe cable-pull tests |
| One physical recording episode | Real 14D action/state and sensible units |
| Physical cameras, if used | RGB shape, latency, frame age and recording |

Do not describe a software fault as a successful emergency stop test. The
plugin does not provide a safety-rated stop, gravity support or collision
avoidance. Use manufacturer procedures and a qualified operator.
