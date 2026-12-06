# Ubuntu CAN 최초 설정

기본 설치에서는 `sudo python3 scripts/setup_can.py`로 실제 네 어댑터의 역할을 선택합니다.
이 도구가 아래 이름 규칙과 자동 활성화 서비스를 생성합니다. 적용 후 PC를 재부팅하십시오.
이 문서는 기존 설정을 확인하거나 수동으로 복구할 때 참고합니다.

[Linux 기준 환경](LINUX_STANDARD_KO.md)의 CAN 준비 절차입니다.
Ubuntu 22.04의 systemd-udev로 이름을 고정하고, 네 개의 지정 포트에만 1 Mbps를
설정합니다. Ethernet·Wi-Fi의 NetworkManager 구성을 변경할 필요는 없습니다.

제조사의 원문은 [AgileX CAN 설정 안내](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/can_config.MD)입니다.
SDK 도구의 `bus-info` 식별과 이 문서의 udev `ID_PATH` 식별을 구분하십시오.
역할·메시지·공식 예제 링크는 [공식 참고자료](REFERENCES_KO.md)에 정리되어 있습니다.

**설정 중에는 로봇 제어 프로그램을 종료하고 로봇을 지지하십시오.**
CAN을 DOWN하거나 USB를 분리하는 것은 로봇을 물리적으로 정지시키는 절차가 아닙니다.
로봇의 안전한 상태를 먼저 확보한 뒤 아래 네트워크 설정을 수행합니다.

## 1. 실제 장치와 포트 식별

```bash
ip -br link show type can
ip -details -statistics link show type can
```

새 PC에서는 `can0`부터 이름이 붙을 수 있습니다. 인터페이스 번호는 로봇 역할을
뜻하지 않습니다. 물리 케이블을 추적하고, 필요한 경우 제어가 종료된 상태에서
USB 어댑터를 한 개씩 식별하여 다음 표를 완성합니다.

| 물리 라벨 | 고정할 이름 | 현재 인터페이스 | 이 PC의 전체 `ID_PATH` |
| --- | --- | --- | --- |
| left leader / 리더 1 | `can_leader1` | 직접 확인 | 직접 확인 |
| right leader / 리더 2 | `can_leader2` | 직접 확인 | 직접 확인 |
| left follower / 팔로워 1 | `can_follower1` | 직접 확인 | 직접 확인 |
| right follower / 팔로워 2 | `can_follower2` | 직접 확인 | 직접 확인 |

현재 포트가 `can0`이면 다음과 같이 확인합니다. 나머지 실제 포트도 같은 방법으로
확인하십시오.

```bash
udevadm info --query=property --path=/sys/class/net/can0
readlink -f /sys/class/net/can0/device
```

이후 설정의 `Path=`에는 `udevadm` 출력에서 **`ID_PATH=` 뒤의 전체 값**을 사용합니다.
`parentdev 3-1.2:1.0` 같은 짧은 USB 경로를 대신 넣지 않습니다.
`ID_PATH`가 없으면 다음 단계로 진행하지 말고 어댑터 드라이버와 udev 식별 상태를
확인하십시오. 이전 컴퓨터의 USB 경로를 복사하지 않습니다.

이 기준은 USB 연결 위치에 이름을 부여합니다. PC 포트·허브 위치·케이블 연결을
바꾸면 다시 식별해야 합니다. 같은 위치의 어댑터에 다른 팔의 CAN 케이블을 연결해도
이름은 그대로이므로 로봇과 케이블 양쪽 라벨을 함께 관리하십시오.

## 2. 고정 이름 저장

기존 CAN 이름 변경 규칙이나 부팅 서비스가 있다면 해당 설정과 중복되지 않는지
먼저 확인합니다. 이미 설치된 규칙을 모르는 상태에서 덮어쓰지 않습니다.

```bash
sudo install -d /etc/systemd/network
sudoedit /etc/systemd/network/10-piper-v3-leader1.link
```

위 파일에 다음 내용을 저장하되, `REPLACE_WITH_LEADER1_ID_PATH`를 1절에서 확인한
실제 리더 1의 값으로 바꿉니다. `Path=`를 비우거나 `*`로 설정하지 않습니다.

```ini
[Match]
Type=can
Path=REPLACE_WITH_LEADER1_ID_PATH

[Link]
NamePolicy=
Name=can_leader1
```

같은 형식으로 나머지 세 파일도 만들고, 각 파일의 `Path=`와 `Name=`을 아래처럼
개별 지정합니다. 네 경로는 서로 달라야 합니다.

| 파일 | `Path=` 값 | `Name=` 값 |
| --- | --- | --- |
| `/etc/systemd/network/10-piper-v3-leader1.link` | 실제 리더 1의 전체 `ID_PATH` | `can_leader1` |
| `/etc/systemd/network/10-piper-v3-leader2.link` | 실제 리더 2의 전체 `ID_PATH` | `can_leader2` |
| `/etc/systemd/network/10-piper-v3-follower1.link` | 실제 팔로워 1의 전체 `ID_PATH` | `can_follower1` |
| `/etc/systemd/network/10-piper-v3-follower2.link` | 실제 팔로워 2의 전체 `ID_PATH` | `can_follower2` |

```bash
sudoedit /etc/systemd/network/10-piper-v3-leader2.link
sudoedit /etc/systemd/network/10-piper-v3-follower1.link
sudoedit /etc/systemd/network/10-piper-v3-follower2.link
sudo udevadm control --reload
```

`reload`만으로 기존 인터페이스 이름이 즉시 바뀌지는 않습니다. 제어가 종료되고
로봇이 지지된 상태에서 해당 USB 어댑터를 다시 연결하거나 PC를 재부팅한 뒤 확인합니다.

```bash
ip -br link show type can
udevadm info --query=property --path=/sys/class/net/can_leader1
```

네 고정 이름과 실제 케이블 대응이 일치해야 합니다. 일치하지 않으면 다음 단계로
진행하지 말고 `ID_PATH`, 먼저 적용되는 기존 `.link`, 이름 충돌을 확인합니다.
`.link`는 systemd-udevd가 적용하므로 이 작업을 위해 systemd-networkd를 활성화할
필요는 없습니다. [systemd 249의 이름 설정 문서](https://www.freedesktop.org/software/systemd/man/249/systemd.link.html)를 참조하십시오.

## 3. 포트별 1 Mbps 활성화 서비스

다음 템플릿은 지정한 CAN 인터페이스가 나타난 뒤 DOWN → 1 Mbps 설정 → UP을
순서대로 수행합니다. 모터 활성화·역할 변경·영점 명령은 포함하지 않습니다.
이 서비스 설치 또는 재실행 중에는 동일 포트를 사용하는 제어 프로그램을 종료합니다.

```bash
sudoedit /etc/systemd/system/piper-v3-can@.service
```

다음 내용을 저장합니다.

```ini
[Unit]
Description=PiPER CAN link at 1 Mbps on %i
BindsTo=sys-subsystem-net-devices-%i.device
After=sys-subsystem-net-devices-%i.device

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/ip link set dev %i down
ExecStart=/usr/sbin/ip link set dev %i type can bitrate 1000000
ExecStart=/usr/sbin/ip link set dev %i up

[Install]
WantedBy=sys-subsystem-net-devices-%i.device
```

네 이름이 적용된 상태에서 네 인스턴스만 활성화합니다.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now \
  piper-v3-can@can_leader1.service \
  piper-v3-can@can_leader2.service \
  piper-v3-can@can_follower1.service \
  piper-v3-can@can_follower2.service
ip -details -statistics link show type can
```

각 장치의 `.device`에 연결된 서비스이므로 부팅·USB 재연결 때 해당 이름의 장치가
나타나면 활성화됩니다. 실제 설치에서는 5절의 재부팅 확인을 수행하십시오.
`active (exited)`는 활성화 명령이 끝난 상태이며 통신 품질을 지속 감시한다는 뜻은
아닙니다. 설정 근거는 [systemd.service](https://www.freedesktop.org/software/systemd/man/249/systemd.service.html),
[장치 단위](https://www.freedesktop.org/software/systemd/man/249/systemd.device.html),
[의존성과 설치 규칙](https://www.freedesktop.org/software/systemd/man/249/systemd.unit.html)입니다.

## 4. 상태 확인과 수동 재활성화

```bash
ip -details -statistics link show type can
systemctl status --no-pager \
  piper-v3-can@can_leader1.service \
  piper-v3-can@can_leader2.service \
  piper-v3-can@can_follower1.service \
  piper-v3-can@can_follower2.service
```

각 CAN에서 다음을 확인합니다.

- 네 고정 이름이 실제 리더·팔로워와 일치합니다.
- 인터페이스 플래그에 `UP`이 있고 `bitrate 1000000`이 표시됩니다.
- `BUS-OFF` 등 오류 상태나 지속적으로 증가하는 오류 카운터가 없습니다.
- [읽기 진단](LINUX_STANDARD_KO.md#6-로봇을-움직이는-명령-없이-통신-확인)에서 실제 프레임이 확인됩니다.

CAN의 상위 링크 상태가 `UNKNOWN`으로 표시되는 경우도 있으므로 상세 CAN 상태와
실제 수신을 함께 판정합니다. 비트레이트와 UP/DOWN은
[Linux SocketCAN 문서](https://www.kernel.org/doc/html/v5.15/networking/can.html)의 설정 방식을 사용합니다.

수동 DOWN 후 다시 활성화할 때는 제어 프로그램을 종료하고 **`restart`**를 사용합니다.
`RemainAfterExit=yes`인 서비스에 `start`만 반복하면 재실행되지 않을 수 있습니다.

```bash
sudo systemctl restart \
  piper-v3-can@can_leader1.service \
  piper-v3-can@can_leader2.service \
  piper-v3-can@can_follower1.service \
  piper-v3-can@can_follower2.service
ip -details -statistics link show type can
```

문제가 있는 포트만 확인하는 예제입니다.

```bash
journalctl -b -u piper-v3-can@can_leader1.service --no-pager
```

`BUS-OFF`이면 배선·종단·전원·속도 불일치를 확인하고 원인을 해결한 뒤 재활성화합니다.
이 설정은 자동 bus-off 복구 정책을 추가하지 않습니다.

## 5. 재부팅 확인

로봇 제어를 종료하고 안전한 상태를 확보한 뒤 PC를 재부팅합니다.
같은 USB 연결 위치에서 네 이름과 `bitrate 1000000`, 실제 피드백을 다시 확인합니다.
결과와 USB 매핑은 [설치·인수 기록](INSTALLATION_RECORD_KO.md)에 남깁니다.

이름이 고정되어 있어도 로봇의 master/slave 역할은 별도입니다. `can_leader1`로
이름을 정했다고 리더 역할이 설정되지는 않습니다. 역할 변경이 필요하면 장비 모델과
펌웨어에 맞는 제조사 절차를 따르고, 이 서비스에 제어·영점 명령을 추가하지 않습니다.

## 6. 이 문서의 설정 해제

설치한 PiPER 설정만 해제할 때 사용합니다. 제어 프로그램을 종료한 상태에서 진행합니다.

```bash
sudo systemctl disable --now \
  piper-v3-can@can_leader1.service \
  piper-v3-can@can_leader2.service \
  piper-v3-can@can_follower1.service \
  piper-v3-can@can_follower2.service
sudo rm /etc/systemd/system/piper-v3-can@.service
sudo rm /etc/systemd/network/10-piper-v3-leader1.link \
  /etc/systemd/network/10-piper-v3-leader2.link \
  /etc/systemd/network/10-piper-v3-follower1.link \
  /etc/systemd/network/10-piper-v3-follower2.link
sudo systemctl daemon-reload
sudo udevadm control --reload
```

이 서비스에는 `ExecStop`이 없으므로 서비스 종료만으로 CAN이 DOWN되지는 않습니다.
이름 규칙 제거는 USB 재연결 또는 재부팅 후 반영됩니다. 이 절차는 로봇 역할·영점·
펌웨어를 초기화하지 않습니다.
