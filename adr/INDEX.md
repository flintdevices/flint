# ADR Index

| ADR  | Category | Title | Summary |
|------|----------|-------|---------|
| [0001](architecture/0001-hal-abstraction-layer.md) | Architecture | Hardware Abstraction Layer (HAL) as the sole hardware interface | All hardware access goes exclusively through FlintHAL. Tools never call hardware APIs directly. Every HAL function has a real implementation and a mock, enforced at PR time. |
| [0002](infrastructure/0002-github-actions-ci-cd-pipeline.md) | Infrastructure | GitHub Actions as CI/CD and release pipeline | All automation — lint/test/build gating, .deb packaging, GitHub Release creation, Cloudflare R2 distribution, and CardputerZero registry publishing — runs on GitHub Actions. Three decoupled workflows: CI (reusable), Release (on tags), Registry (on release). |
| [0003](architecture/0003-ui-layer-screen-protocol-and-app-shell.md) | Architecture | UI layer screen protocol, AppShell navigation, and Theme dataclass | Screen protocol + NavStack + AppShell drive all navigation. ToolScreen adapts FlintTool to the protocol. Theme dataclass carries all visual tokens through the render call chain. FormScreenBase is the single base for all form screens. |
| [0004](architecture/0004-background-service-runtime-pattern.md) | Architecture | Background Service Runtime pattern for persistent tools | Services that must outlive the tool screen (web server, evil portal) are extracted into a `BackgroundServiceRuntime` singleton. The tool becomes a thin UI shell with a no-op `deinit`. Status-bar icon managed by the runtime. |

## Security

| ADR  | Category | Title | Summary |
|------|----------|-------|---------|
| [0005](security/0005-setcap-python-venv.md) | Security | Apply cap_net_raw to the Python venv interpreter | setcap on /opt/flint/.venv/bin/python3 enables scapy raw socket operations without root. flint-caps.service reapplies on every boot. |
| [0006](security/0006-setuid-iface-wrappers.md) | Security | setuid C wrappers for privileged network operations (monitor mode and AP lifecycle) | Six setuid binaries in /usr/lib/flint/helpers/ cover monitor/managed mode switching and AP lifecycle (ip addr, iptables, sysctl). Each performs one fixed atomic sequence with validated args via execv(). |
| [0007](architecture/0007-cap-bus-gpio-pinmap-confirmed.md) | Architecture | Cap-Bus GPIO pinmap confirmed from module silkscreen | Control pins for SX1262, CC1101, ST25R3916, ATGM336H confirmed: shared SPI SCK=GPIO40/MOSI=GPIO14/MISO=GPIO39; NSS/CS=GPIO5, RST=GPIO3, IRQ=GPIO4, BUSY=GPIO6. spi_bus TBD pending Cap DTS overlay. |
| [0008](architecture/0008-backlight-via-sysfs.md) | Architecture | Backlight control via kernel sysfs interface | sys_backlight(0–100) writes to /sys/class/backlight/backlight/brightness. m5stack,pwm-backlight driver handles PWM via m5ioe1. No I²C or PWM direct access needed. |
