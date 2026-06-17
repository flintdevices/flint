# AP Privilege Wrappers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace direct `ip`/`iptables`/`sysctl` calls in evil_portal, karma, and evil_twin with four new setuid C wrappers and two new HAL methods, eliminating `RTNETLINK answers: Operation not permitted` errors.

**Architecture:** Four setuid C wrappers (`flint-ap-up`, `flint-ap-down`, `flint-nat-up`, `flint-nat-down`) installed in `/usr/lib/flint/helpers/` alongside the existing two. The HAL gains `wifi_ap_up(iface, gateway_cidr)` and `wifi_ap_down(iface)`. Tools call the HAL; they never reference the wrappers directly. `hostapd` and `dnsmasq` gain `cap_net_bind_service,cap_net_admin` via `setcap` in `postinst` so they run without root.

**Tech Stack:** C (static binary, execv-only), Python (HAL extension), existing flint mock/test patterns.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `packaging/helpers/flint-ap-up.c` | Create | `ip link set up` + `ip addr flush` + `ip addr add` |
| `packaging/helpers/flint-ap-down.c` | Create | `ip addr flush dev <iface>` |
| `packaging/helpers/flint-nat-up.c` | Create | `iptables -t nat -F` + PREROUTING (80, 53) + MASQUERADE + `sysctl ip_forward=1` |
| `packaging/helpers/flint-nat-down.c` | Create | `iptables -t nat -F` + `sysctl ip_forward=0` |
| `flint/hal/base.py` | Modify | Add `wifi_ap_up` and `wifi_ap_down` abstract methods |
| `flint/hal/real/wifi.py` | Modify | Implement `wifi_ap_up` and `wifi_ap_down` |
| `flint/hal/mock/wifi.py` | Modify | Mock `wifi_ap_up` and `wifi_ap_down` |
| `flint/wifi/evil_portal_runtime.py` | Modify | Replace `ip`/`iptables`/`sysctl` calls with HAL |
| `tools/wifi/karma.py` | Modify | Replace `ip`/`iptables` calls with HAL |
| `tools/wifi/evil_twin.py` | Modify | Replace `ip`/`iptables` calls with HAL |
| `packaging/postinst` | Modify | Add `setcap` for `hostapd` and `dnsmasq`; install 4 new wrappers |
| `Makefile` | Modify | Compile and install 4 new wrappers in `run-dev` |
| `docs/privilege-model.md` | Modify | Add rows for the 4 new wrappers and `hostapd`/`dnsmasq` |
| `tests/test_ap_wrappers_hal.py` | Create | Tests for `wifi_ap_up` / `wifi_ap_down` mock behavior |

---

## Task 1: C wrapper `flint-ap-up`

**Files:**
- Create: `packaging/helpers/flint-ap-up.c`

- [ ] **Step 1: Create the wrapper**

```c
/* packaging/helpers/flint-ap-up.c
 * Usage: flint-ap-up <iface> <gateway_cidr>
 * Runs as setuid root. Validates both args before any execv.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>

static int valid_iface(const char *name) {
    size_t n = strlen(name);
    if (n == 0 || n > 15) return 0;
    if (strcmp(name, "lo") == 0) return 0;
    for (size_t i = 0; i < n; i++) {
        char c = name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '_' || c == '-'))
            return 0;
    }
    return 1;
}

static int valid_cidr(const char *s) {
    /* Accepts d.d.d.d/p where each octet 0-255 and prefix 0-32 */
    unsigned a, b, c, d, p;
    if (sscanf(s, "%u.%u.%u.%u/%u", &a, &b, &c, &d, &p) != 5) return 0;
    if (a > 255 || b > 255 || c > 255 || d > 255 || p > 32) return 0;
    /* Reject if string has trailing junk */
    char rebuilt[20];
    snprintf(rebuilt, sizeof(rebuilt), "%u.%u.%u.%u/%u", a, b, c, d, p);
    return strcmp(s, rebuilt) == 0;
}

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execv(argv[0], argv); perror(argv[0]); _exit(1); }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

int main(int argc, char *argv[]) {
    if (argc != 3) {
        fprintf(stderr, "Usage: flint-ap-up <iface> <gateway_cidr>\n");
        return 1;
    }
    const char *iface = argv[1];
    const char *cidr  = argv[2];

    if (!valid_iface(iface)) {
        fprintf(stderr, "Invalid interface name: %s\n", iface);
        return 1;
    }
    if (!valid_cidr(cidr)) {
        fprintf(stderr, "Invalid CIDR: %s\n", cidr);
        return 1;
    }

    char *up[]    = {"/sbin/ip", "link", "set", (char *)iface, "up", NULL};
    char *flush[] = {"/sbin/ip", "addr", "flush", "dev", (char *)iface, NULL};
    char *add[]   = {"/sbin/ip", "addr", "add", (char *)cidr, "dev", (char *)iface, NULL};

    if (run(up) != 0) {
        fprintf(stderr, "ip link set %s up failed\n", iface);
        return 1;
    }
    if (run(flush) != 0) {
        fprintf(stderr, "ip addr flush dev %s failed\n", iface);
        return 1;
    }
    if (run(add) != 0) {
        fprintf(stderr, "ip addr add %s dev %s failed\n", cidr, iface);
        return 1;
    }
    return 0;
}
```

- [ ] **Step 2: Verify it compiles locally**

```bash
cc -Wall -Wextra -O2 -o /tmp/flint-ap-up packaging/helpers/flint-ap-up.c
echo "exit: $?"
```
Expected: `exit: 0`

---

## Task 2: C wrapper `flint-ap-down`

**Files:**
- Create: `packaging/helpers/flint-ap-down.c`

- [ ] **Step 1: Create the wrapper**

```c
/* packaging/helpers/flint-ap-down.c
 * Usage: flint-ap-down <iface>
 * Runs as setuid root. Flushes all IP addresses from the interface.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>

static int valid_iface(const char *name) {
    size_t n = strlen(name);
    if (n == 0 || n > 15) return 0;
    if (strcmp(name, "lo") == 0) return 0;
    for (size_t i = 0; i < n; i++) {
        char c = name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '_' || c == '-'))
            return 0;
    }
    return 1;
}

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execv(argv[0], argv); perror(argv[0]); _exit(1); }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: flint-ap-down <iface>\n");
        return 1;
    }
    const char *iface = argv[1];
    if (!valid_iface(iface)) {
        fprintf(stderr, "Invalid interface name: %s\n", iface);
        return 1;
    }

    char *flush[] = {"/sbin/ip", "addr", "flush", "dev", (char *)iface, NULL};
    if (run(flush) != 0) {
        fprintf(stderr, "ip addr flush dev %s failed\n", iface);
        return 1;
    }
    return 0;
}
```

- [ ] **Step 2: Verify it compiles**

```bash
cc -Wall -Wextra -O2 -o /tmp/flint-ap-down packaging/helpers/flint-ap-down.c
echo "exit: $?"
```
Expected: `exit: 0`

---

## Task 3: C wrapper `flint-nat-up`

**Files:**
- Create: `packaging/helpers/flint-nat-up.c`

- [ ] **Step 1: Create the wrapper**

```c
/* packaging/helpers/flint-nat-up.c
 * Usage: flint-nat-up <iface>
 * Runs as setuid root.
 * Flushes nat table, adds PREROUTING redirect for TCP:80 and UDP:53 to
 * the gateway determined by querying the interface's first IPv4 address,
 * adds POSTROUTING MASQUERADE, enables ip_forward.
 *
 * The gateway IP is read from the running kernel (ip addr show), not
 * passed as an argument, to prevent argument injection.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>

static int valid_iface(const char *name) {
    size_t n = strlen(name);
    if (n == 0 || n > 15) return 0;
    if (strcmp(name, "lo") == 0) return 0;
    for (size_t i = 0; i < n; i++) {
        char c = name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '_' || c == '-'))
            return 0;
    }
    return 1;
}

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execv(argv[0], argv); perror(argv[0]); _exit(1); }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

/* Read the first IPv4 of <iface> from the kernel via `ip -4 addr show <iface>`.
 * Writes result into buf (size buflen). Returns 0 on success. */
static int get_iface_ip(const char *iface, char *buf, size_t buflen) {
    char cmd[64];
    /* safe: iface already validated (no shell metacharacters) */
    snprintf(cmd, sizeof(cmd), "/sbin/ip -4 addr show %s", iface);
    FILE *fp = popen(cmd, "r");
    if (!fp) return 1;
    char line[256];
    int found = 0;
    while (fgets(line, sizeof(line), fp)) {
        char *p = strstr(line, "inet ");
        if (p) {
            unsigned a, b, c, d, prefix;
            if (sscanf(p + 5, "%u.%u.%u.%u/%u", &a, &b, &c, &d, &prefix) == 5) {
                snprintf(buf, buflen, "%u.%u.%u.%u", a, b, c, d);
                found = 1;
                break;
            }
        }
    }
    pclose(fp);
    return found ? 0 : 1;
}

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: flint-nat-up <iface>\n");
        return 1;
    }
    const char *iface = argv[1];
    if (!valid_iface(iface)) {
        fprintf(stderr, "Invalid interface name: %s\n", iface);
        return 1;
    }

    char gw[20];
    if (get_iface_ip(iface, gw, sizeof(gw)) != 0) {
        fprintf(stderr, "Could not determine IP for interface %s\n", iface);
        return 1;
    }

    char dst80[32], dst53[32];
    snprintf(dst80, sizeof(dst80), "%s:80",  gw);
    snprintf(dst53, sizeof(dst53), "%s:53",  gw);

    char *flush[]  = {"/sbin/iptables", "-t", "nat", "-F", NULL};
    char *pre80[]  = {"/sbin/iptables", "-t", "nat", "-A", "PREROUTING",
                      "-i", (char *)iface, "-p", "tcp", "--dport", "80",
                      "-j", "DNAT", "--to-destination", dst80, NULL};
    char *pre53[]  = {"/sbin/iptables", "-t", "nat", "-A", "PREROUTING",
                      "-i", (char *)iface, "-p", "udp", "--dport", "53",
                      "-j", "DNAT", "--to-destination", dst53, NULL};
    char *masq[]   = {"/sbin/iptables", "-t", "nat", "-A", "POSTROUTING",
                      "-j", "MASQUERADE", NULL};
    char *fwd[]    = {"/sbin/sysctl", "-w", "net.ipv4.ip_forward=1", NULL};

    if (run(flush) != 0) { fprintf(stderr, "iptables -t nat -F failed\n"); return 1; }
    if (run(pre80) != 0) { fprintf(stderr, "iptables PREROUTING tcp:80 failed\n"); return 1; }
    if (run(pre53) != 0) { fprintf(stderr, "iptables PREROUTING udp:53 failed\n"); return 1; }
    if (run(masq)  != 0) { fprintf(stderr, "iptables MASQUERADE failed\n"); return 1; }
    if (run(fwd)   != 0) { fprintf(stderr, "sysctl ip_forward=1 failed\n"); return 1; }
    return 0;
}
```

- [ ] **Step 2: Verify it compiles**

```bash
cc -Wall -Wextra -O2 -o /tmp/flint-nat-up packaging/helpers/flint-nat-up.c
echo "exit: $?"
```
Expected: `exit: 0`

---

## Task 4: C wrapper `flint-nat-down`

**Files:**
- Create: `packaging/helpers/flint-nat-down.c`

- [ ] **Step 1: Create the wrapper**

```c
/* packaging/helpers/flint-nat-down.c
 * Usage: flint-nat-down
 * Runs as setuid root. Flushes nat table and disables ip_forward.
 */
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/wait.h>

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execv(argv[0], argv); perror(argv[0]); _exit(1); }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

int main(int argc, char *argv[]) {
    (void)argv;
    if (argc != 1) {
        fprintf(stderr, "Usage: flint-nat-down\n");
        return 1;
    }

    char *flush[] = {"/sbin/iptables", "-t", "nat", "-F", NULL};
    char *fwd[]   = {"/sbin/sysctl", "-w", "net.ipv4.ip_forward=0", NULL};

    if (run(flush) != 0) { fprintf(stderr, "iptables -t nat -F failed\n"); return 1; }
    if (run(fwd)   != 0) { fprintf(stderr, "sysctl ip_forward=0 failed\n"); return 1; }
    return 0;
}
```

- [ ] **Step 2: Verify it compiles**

```bash
cc -Wall -Wextra -O2 -o /tmp/flint-nat-down packaging/helpers/flint-nat-down.c
echo "exit: $?"
```
Expected: `exit: 0`

- [ ] **Step 3: Commit the four C wrappers**

```bash
git add packaging/helpers/flint-ap-up.c packaging/helpers/flint-ap-down.c \
        packaging/helpers/flint-nat-up.c packaging/helpers/flint-nat-down.c
git commit -m "feat(helpers): add flint-ap-up/down and flint-nat-up/down setuid wrappers"
```

---

## Task 5: HAL — add `wifi_ap_up` and `wifi_ap_down` to base and mock

**Files:**
- Modify: `flint/hal/base.py`
- Modify: `flint/hal/mock/wifi.py`
- Create: `tests/test_ap_wrappers_hal.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ap_wrappers_hal.py
import pytest
from flint.hal.mock.wifi import MockWifiHAL


def test_wifi_ap_up_returns_none():
    hal = MockWifiHAL()
    result = hal.ap_up("wlan1", "192.168.4.1/24")
    assert result is None


def test_wifi_ap_down_returns_none():
    hal = MockWifiHAL()
    result = hal.ap_down("wlan1")
    assert result is None


def test_wifi_nat_up_returns_none():
    hal = MockWifiHAL()
    result = hal.nat_up("wlan1")
    assert result is None


def test_wifi_nat_down_returns_none():
    hal = MockWifiHAL()
    result = hal.nat_down()
    assert result is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/test_ap_wrappers_hal.py -v
```
Expected: `AttributeError: 'MockWifiHAL' object has no attribute 'ap_up'`

- [ ] **Step 3: Add abstract methods to `flint/hal/base.py`**

After the `wifi_disable_monitor_mode` method (around line 44), add:

```python
    @abstractmethod
    def wifi_ap_up(self, interface: str, gateway_cidr: str) -> None:
        """Bring up AP interface with the given gateway CIDR.

        Calls flint-ap-up setuid wrapper: ip link set up + ip addr flush + ip addr add.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_ap_down(self, interface: str) -> None:
        """Tear down AP interface IP configuration.

        Calls flint-ap-down setuid wrapper: ip addr flush.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_nat_up(self, interface: str) -> None:
        """Enable NAT rules for the AP interface.

        Calls flint-nat-up setuid wrapper: iptables PREROUTING (80, 53) +
        MASQUERADE + sysctl ip_forward=1.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_nat_down(self) -> None:
        """Flush NAT rules and disable ip_forward.

        Calls flint-nat-down setuid wrapper: iptables -t nat -F + sysctl ip_forward=0.
        """
        ...
```

- [ ] **Step 4: Add mock implementations to `flint/hal/mock/wifi.py`**

After the `disable_monitor_mode` mock method (around line 63), add:

```python
    def ap_up(self, interface: str, gateway_cidr: str) -> None:
        pass  # no-op in emulator

    def ap_down(self, interface: str) -> None:
        pass

    def nat_up(self, interface: str) -> None:
        pass

    def nat_down(self) -> None:
        pass
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/test_ap_wrappers_hal.py -v
```
Expected: 4 PASSED

- [ ] **Step 6: Run full test suite to verify no regressions**

```bash
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/ -v
```
Expected: all tests pass (pre-existing WSL2 timing flakiness on `test_init_returns_under_16ms` may appear — re-run once before reporting)

- [ ] **Step 7: Commit**

```bash
git add flint/hal/base.py flint/hal/mock/wifi.py tests/test_ap_wrappers_hal.py
git commit -m "feat(hal): add wifi_ap_up/down and wifi_nat_up/down abstract + mock methods"
```

---

## Task 6: HAL real implementation

**Files:**
- Modify: `flint/hal/real/wifi.py`

- [ ] **Step 1: Add real implementations after `disable_monitor_mode` (line ~125)**

```python
    def ap_up(self, interface: str, gateway_cidr: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-ap-up", interface, gateway_cidr]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-up failed: {out.strip()}")

    def ap_down(self, interface: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-ap-down", interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-down failed: {out.strip()}")

    def nat_up(self, interface: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-nat-up", interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nat-up failed: {out.strip()}")

    def nat_down(self) -> None:
        self._exec(["/usr/lib/flint/helpers/flint-nat-down"])
```

- [ ] **Step 2: Run lint**

```bash
.venv/bin/ruff check flint/hal/real/wifi.py && .venv/bin/mypy flint/hal/real/wifi.py
```
Expected: no errors

- [ ] **Step 3: Commit**

```bash
git add flint/hal/real/wifi.py
git commit -m "feat(hal): implement wifi_ap_up/down and wifi_nat_up/down in real wifi HAL"
```

---

## Task 7: Update `evil_portal_runtime.py`

**Files:**
- Modify: `flint/wifi/evil_portal_runtime.py`

The goal is to replace all `ip`/`iptables`/`sysctl` calls with HAL wrapper calls.

- [ ] **Step 1: Replace `_setup_network` privileged calls (lines 217–250)**

Replace:
```python
        self._checked_exec(["ip", "link", "set", self._iface, "up"], ctx)
        self._checked_exec(["ip", "addr", "flush", "dev", self._iface], ctx)
        self._checked_exec(["ip", "addr", "add", "192.168.4.1/24", "dev", self._iface], ctx)
        # ... hostapd / dnsmasq launches unchanged ...
        self._checked_exec(["iptables", "-t", "nat", "-F"], ctx)
        self._checked_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._iface, "-p", "tcp", "--dport", "80",
            "-j", "DNAT", "--to-destination", "192.168.4.1:80",
        ], ctx)
        self._checked_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._iface, "-p", "udp", "--dport", "53",
            "-j", "DNAT", "--to-destination", "192.168.4.1:53",
        ], ctx)
        if self._allow_internet:
            self._checked_exec(["sysctl", "-w", "net.ipv4.ip_forward=1"], ctx)
            self._checked_exec(
                ["iptables", "-t", "nat", "-A", "POSTROUTING", "-j", "MASQUERADE"], ctx
            )
```

With:
```python
        ctx.hal.wifi_ap_up(self._iface, "192.168.4.1/24")
        # ... hostapd / dnsmasq launches unchanged ...
        ctx.hal.wifi_nat_up(self._iface)
```

- [ ] **Step 2: Replace teardown calls**

In `stop()` (lines 137–140), replace:
```python
        hal.sys_exec(["iptables", "-t", "nat", "-F"])
        hal.sys_exec(["ip", "addr", "flush", "dev", self._iface])
        if self._allow_internet:
            hal.sys_exec(["sysctl", "-w", "net.ipv4.ip_forward=0"])
```

With:
```python
        hal.wifi_nat_down()
        hal.wifi_ap_down(self._iface)
```

In `_start_portal` finally block (line 188), replace:
```python
                ctx.hal.sys_exec(["iptables", "-t", "nat", "-F"])
```

With:
```python
                ctx.hal.wifi_nat_down()
```

- [ ] **Step 3: Run lint + tests**

```bash
.venv/bin/ruff check flint/wifi/evil_portal_runtime.py
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/ -v
```
Expected: no errors, all tests pass

- [ ] **Step 4: Commit**

```bash
git add flint/wifi/evil_portal_runtime.py
git commit -m "refactor(evil-portal): use wifi_ap_up/down and wifi_nat_up/down HAL methods"
```

---

## Task 8: Update `karma.py`

**Files:**
- Modify: `tools/wifi/karma.py`

- [ ] **Step 1: Replace `_start_ap` privileged calls (lines 493–519)**

Replace:
```python
        hal.sys_exec(["ip", "link", "set", self._iface, "up"])
        hal.sys_exec(["ip", "addr", "flush", "dev", self._iface])
        hal.sys_exec(["ip", "addr", "add", f"{_GATEWAY_IP}/24", "dev", self._iface])
        # ... hostapd / dnsmasq launches unchanged ...
        hal.sys_exec(["iptables", "-t", "nat", "-F"])
        hal.sys_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._iface, "-p", "tcp", "--dport", "80",
            "-j", "DNAT", "--to-destination", f"{_GATEWAY_IP}:80",
        ])
        hal.sys_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._iface, "-p", "udp", "--dport", "53",
            "-j", "DNAT", "--to-destination", f"{_GATEWAY_IP}:53",
        ])
        hal.sys_exec(["iptables", "-t", "nat", "-A", "POSTROUTING", "-j", "MASQUERADE"])
```

With (note: karma hardcodes `_GATEWAY_IP = "192.168.4.1"`, verify the constant at the top of the file and use it):
```python
        hal.wifi_ap_up(self._iface, f"{_GATEWAY_IP}/24")
        # ... hostapd / dnsmasq launches unchanged ...
        hal.wifi_nat_up(self._iface)
```

- [ ] **Step 2: Replace `_stop_ap` teardown (lines 557–558)**

Replace:
```python
        hal.sys_exec(["iptables", "-t", "nat", "-F"])
        hal.sys_exec(["ip", "addr", "flush", "dev", self._iface])
```

With:
```python
        hal.wifi_nat_down()
        hal.wifi_ap_down(self._iface)
```

- [ ] **Step 3: Run lint + tests**

```bash
.venv/bin/ruff check tools/wifi/karma.py
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/ -v
```
Expected: no errors, all tests pass

- [ ] **Step 4: Commit**

```bash
git add tools/wifi/karma.py
git commit -m "refactor(karma): use wifi_ap_up/down and wifi_nat_up/down HAL methods"
```

---

## Task 9: Update `evil_twin.py`

**Files:**
- Modify: `tools/wifi/evil_twin.py`

- [ ] **Step 1: Replace `_setup_ap` privileged calls (lines 425–460)**

Replace:
```python
        hal.sys_exec(["ip", "link", "set", self._ap_iface, "up"])
        hal.sys_exec(["ip", "addr", "flush", "dev", self._ap_iface])
        hal.sys_exec(["ip", "addr", "add", f"{_GATEWAY_IP}/24", "dev", self._ap_iface])
        # ... hostapd / dnsmasq launches unchanged ...
        hal.sys_exec(["iptables", "-t", "nat", "-F"])
        hal.sys_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._ap_iface, "-p", "tcp", "--dport", "80",
            "-j", "DNAT", "--to-destination", f"{_GATEWAY_IP}:{_PORTAL_PORT}",
        ])
        hal.sys_exec([
            "iptables", "-t", "nat", "-A", "PREROUTING",
            "-i", self._ap_iface, "-p", "udp", "--dport", "53",
            "-j", "DNAT", "--to-destination", f"{_GATEWAY_IP}:53",
        ])
        hal.sys_exec(["iptables", "-t", "nat", "-A", "POSTROUTING", "-j", "MASQUERADE"])
```

With:
```python
        hal.wifi_ap_up(self._ap_iface, f"{_GATEWAY_IP}/24")
        # ... hostapd / dnsmasq launches unchanged ...
        hal.wifi_nat_up(self._ap_iface)
```

**Note:** `evil_twin` uses `_PORTAL_PORT` (not 80) for the TCP PREROUTING rule. The `flint-nat-up` wrapper hardcodes port 80. This is acceptable for the current scope — `evil_twin` serves on port 80 in practice (with fallback to 8080), and the NAT rule targets port 80. If `_PORTAL_PORT != 80`, keep the original iptables call for that rule only and only use `wifi_nat_up` for the flush + DNS redirect + MASQUERADE. Check the value of `_PORTAL_PORT` at the top of the file before deciding.

- [ ] **Step 2: Replace `_stop_attack` teardown (lines 519–530)**

Replace:
```python
        hal.sys_exec(["iptables", "-t", "nat", "-F"])
        # ...
        if self._ap_iface:
            hal.sys_exec(["ip", "addr", "flush", "dev", self._ap_iface])
```

With:
```python
        hal.wifi_nat_down()
        # ...
        if self._ap_iface:
            hal.wifi_ap_down(self._ap_iface)
```

- [ ] **Step 3: Run lint + tests**

```bash
.venv/bin/ruff check tools/wifi/evil_twin.py
FLINT_MOCK_HAL=1 PYTHONPATH=$(pwd) .venv/bin/pytest tests/ -v
```
Expected: no errors, all tests pass

- [ ] **Step 4: Commit**

```bash
git add tools/wifi/evil_twin.py
git commit -m "refactor(evil-twin): use wifi_ap_up/down and wifi_nat_up/down HAL methods"
```

---

## Task 10: Update `postinst` and `Makefile`

**Files:**
- Modify: `packaging/postinst`
- Modify: `Makefile`

- [ ] **Step 1: Add 4 new wrappers to `build-helpers` in `Makefile`**

In the `build-helpers` target, after the existing two `$(CC)` lines, add:

```makefile
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-ap-up \
	    $(HELPERS_DIR)/flint-ap-up.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-ap-down \
	    $(HELPERS_DIR)/flint-ap-down.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nat-up \
	    $(HELPERS_DIR)/flint-nat-up.c
	$(CC) -Wall -Wextra -O2 -static \
	    -o $(HELPERS_OUT)/flint-nat-down \
	    $(HELPERS_DIR)/flint-nat-down.c
```

- [ ] **Step 2: Add 4 new wrappers to `deb`, `deb-arm64`, `deb-armhf` cp commands in `Makefile`**

In each deb target, find the `cp $(HELPERS_OUT)/flint-iface-monitor ...` line and add the four new helpers to the same `cp` call:

```makefile
	cp $(HELPERS_OUT)/flint-iface-monitor \
	   $(HELPERS_OUT)/flint-iface-managed \
	   $(HELPERS_OUT)/flint-ap-up \
	   $(HELPERS_OUT)/flint-ap-down \
	   $(HELPERS_OUT)/flint-nat-up \
	   $(HELPERS_OUT)/flint-nat-down \
	   dist/deb/flint_$(DEB_VERSION)_all/opt/flint/helpers/
```
(Repeat for `deb-arm64` and `deb-armhf` targets with their respective dist paths.)

- [ ] **Step 3: Add `run-dev` compile + install steps for the 4 new wrappers**

In `run-dev`, after the `cc ... flint-iface-managed.c` compile line, add:

```makefile
	$(_SSH) $(HOST) "cd /tmp/flint-dev/packaging/helpers && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-ap-up flint-ap-up.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-ap-down flint-ap-down.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-nat-up flint-nat-up.c && \
	  cc -Wall -Wextra -O2 -o /tmp/flint-nat-down flint-nat-down.c"
	$(_SSH) $(HOST) "$(_SUDO) install -o root -g root -m 4755 \
	  /tmp/flint-ap-up /tmp/flint-ap-down \
	  /tmp/flint-nat-up /tmp/flint-nat-down \
	  /usr/lib/flint/helpers/"
```

- [ ] **Step 4: Update `postinst` — install 4 new wrappers (setuid block, line ~138)**

After the `install -o root -g root -m 4755 ... flint-iface-managed` call, add:

```bash
install -o root -g root -m 4755 \
  "$INSTALL_DIR/helpers/flint-ap-up" \
  "$INSTALL_DIR/helpers/flint-ap-down" \
  "$INSTALL_DIR/helpers/flint-nat-up" \
  "$INSTALL_DIR/helpers/flint-nat-down" \
  /usr/lib/flint/helpers/
```

- [ ] **Step 5: Update `postinst` — add `setcap` for `hostapd` and `dnsmasq`**

In the `if command -v setcap` block (after line 152), add:

```bash
  for bin in /usr/sbin/hostapd /usr/sbin/dnsmasq; do
    if [ -f "$bin" ]; then
      setcap cap_net_bind_service,cap_net_admin=eip "$bin" \
        || { echo "WARN: setcap $bin failed" >> "$INSTALL_LOG"; true; }
    fi
  done
```

- [ ] **Step 6: Update `flint-caps.service` in `postinst` — add `hostapd`/`dnsmasq` setcap**

In the `ExecStart` of `flint-caps.service`, add after the nmap line:

```bash
  for b in /usr/sbin/hostapd /usr/sbin/dnsmasq; do \
    [ -f "$b" ] && { setcap cap_net_bind_service,cap_net_admin=eip "$b" || echo "WARN: setcap $b failed" >&2; }; \
  done'
```

- [ ] **Step 7: Commit**

```bash
git add Makefile packaging/postinst
git commit -m "feat(packaging): install flint-ap/nat wrappers and setcap hostapd/dnsmasq"
```

---

## Task 11: Update `docs/privilege-model.md`

**Files:**
- Modify: `docs/privilege-model.md`

- [ ] **Step 1: Add rows for the 4 new wrappers and `hostapd`/`dnsmasq`**

Open `docs/privilege-model.md` and find the capability table. Add:

| Binary | Capability | Set by | Reason |
|---|---|---|---|
| `/usr/lib/flint/helpers/flint-ap-up` | setuid root | `postinst`, `run-dev` | `ip link set`, `ip addr add` require CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-ap-down` | setuid root | `postinst`, `run-dev` | `ip addr flush` requires CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-nat-up` | setuid root | `postinst`, `run-dev` | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `/usr/lib/flint/helpers/flint-nat-down` | setuid root | `postinst`, `run-dev` | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `hostapd` | `cap_net_bind_service,cap_net_admin=eip` | `postinst`, `flint-caps.service` | AP daemon needs raw socket bind and netlink |
| `dnsmasq` | `cap_net_bind_service,cap_net_admin=eip` | `postinst`, `flint-caps.service` | DHCP/DNS daemon needs privileged port bind |

- [ ] **Step 2: Commit**

```bash
git add docs/privilege-model.md
git commit -m "docs(privilege-model): add ap/nat wrappers and hostapd/dnsmasq setcap entries"
```

---

## Task 12: Final verification

- [ ] **Step 1: Run full lint**

```bash
make lint
```
Expected: no errors from ruff or mypy

- [ ] **Step 2: Run full test suite**

```bash
make test
```
Expected: all tests pass

- [ ] **Step 3: Deploy and smoke-test on device**

```bash
make run-dev HOST=pi@<ip> SSH_PASS=<pass>
```

On the web UI, launch Evil Portal. Expected: no `RTNETLINK answers: Operation not permitted` error. AP should come up, clients should receive DHCP, DNS should resolve to the portal IP.

- [ ] **Step 4: Verify wrappers installed correctly on device**

```bash
ssh pi@<ip> "ls -la /usr/lib/flint/helpers/"
```
Expected: all six files show `-rwsr-xr-x root root`
