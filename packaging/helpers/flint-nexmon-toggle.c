#include <stdint.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/wait.h>

#ifndef NEXUTIL
#define NEXUTIL "/usr/lib/flint/nexmon/nexutil"
#endif
#define IFACE "wlan0"
#ifndef NEXMON_TIMEOUT_MS
#define NEXUTIL_TIMEOUT_MS 3000
#else
#define NEXUTIL_TIMEOUT_MS NEXMON_TIMEOUT_MS
#endif
#ifndef NEXMON_POLL
#define NEXMON_POLL poll
#endif
#ifndef NEXMON_READ
#define NEXMON_READ read
#endif
#ifndef NEXMON_NOW_MS
#define NEXMON_NOW_MS() monotonic_ms()
#endif
#define CHILD_TERM_GRACE_MS 100
#define RUN_TIMED_OUT (-2)

static long long monotonic_ms(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return -1;
    return (long long) ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void terminate_child(pid_t pid) {
    int status;
    struct timespec grace = {
        .tv_sec = CHILD_TERM_GRACE_MS / 1000,
        .tv_nsec = (CHILD_TERM_GRACE_MS % 1000) * 1000000L,
    };

    (void) kill(-pid, SIGTERM);
    while (nanosleep(&grace, &grace) != 0 && errno == EINTR) {}
    (void) kill(-pid, SIGKILL);
    while (waitpid(pid, &status, WNOHANG) < 0 && errno == EINTR) {}
}

static int child_exit_code(int status) {
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return 1;
}

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) {
        (void) setpgid(0, 0);
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(127);
    }
    (void) setpgid(pid, pid);

    long long deadline = NEXMON_NOW_MS() + NEXUTIL_TIMEOUT_MS;
    for (;;) {
        int status;
        pid_t waited = waitpid(pid, &status, WNOHANG);
        if (waited == pid) return child_exit_code(status);
        if (waited < 0 && errno != EINTR) {
            perror("waitpid");
            return 1;
        }
        long long now = NEXMON_NOW_MS();
        if (now < 0 || now >= deadline) {
            terminate_child(pid);
            return RUN_TIMED_OUT;
        }
        struct timespec pause = {.tv_sec = 0, .tv_nsec = 10000000L};
        while (nanosleep(&pause, &pause) != 0 && errno == EINTR) {}
    }
}

/* Capture stdout without allowing either the pipe read or child wait to block
   indefinitely. Extra output is drained after the caller's buffer is full so
   the child cannot wedge on a full pipe. */
static int run_capture_raw(
    char *const argv[], unsigned char *out, size_t outlen, size_t *captured
) {
    int pipefd[2];
    if (pipe(pipefd) != 0) { perror("pipe"); return 1; }
    pid_t pid = fork();
    if (pid < 0) {
        perror("fork");
        close(pipefd[0]);
        close(pipefd[1]);
        return 1;
    }
    if (pid == 0) {
        (void) setpgid(0, 0);
        close(pipefd[0]);
        dup2(pipefd[1], STDOUT_FILENO);
        close(pipefd[1]);
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(127);
    }
    (void) setpgid(pid, pid);
    close(pipefd[1]);
    int flags = fcntl(pipefd[0], F_GETFL, 0);
    if (flags < 0 || fcntl(pipefd[0], F_SETFL, flags | O_NONBLOCK) < 0) {
        perror("fcntl");
        close(pipefd[0]);
        terminate_child(pid);
        return 1;
    }

    long long now = NEXMON_NOW_MS();
    if (now < 0) {
        close(pipefd[0]);
        terminate_child(pid);
        return 1;
    }
    long long deadline = now + NEXUTIL_TIMEOUT_MS;
    size_t used = 0;
    int eof = 0;
    int exited = 0;
    int status = 0;

    while (!eof || !exited) {
        now = NEXMON_NOW_MS();
        if (now < 0 || now >= deadline) {
            close(pipefd[0]);
            terminate_child(pid);
            *captured = used;
            return RUN_TIMED_OUT;
        }

        struct pollfd pfd = {.fd = pipefd[0], .events = POLLIN | POLLHUP};
        int remaining = (int) (deadline - now);
        int ready = NEXMON_POLL(&pfd, 1, remaining);
        if (ready < 0) {
            if (errno == EINTR) continue;
            perror("poll");
            close(pipefd[0]);
            terminate_child(pid);
            return 1;
        }

        if (ready > 0 && (pfd.revents & (POLLIN | POLLHUP | POLLERR))) {
            for (;;) {
                unsigned char buffer[256];
                now = NEXMON_NOW_MS();
                if (now < 0 || now >= deadline) {
                    close(pipefd[0]);
                    terminate_child(pid);
                    *captured = used;
                    return RUN_TIMED_OUT;
                }
                ssize_t n = NEXMON_READ(pipefd[0], buffer, sizeof(buffer));
                if (n > 0) {
                    size_t available = outlen > used ? outlen - used : 0;
                    size_t copy = (size_t) n < available ? (size_t) n : available;
                    if (copy > 0) memcpy(out + used, buffer, copy);
                    used += copy;
                    continue;
                }
                if (n == 0) eof = 1;
                else if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
                    perror("read");
                    close(pipefd[0]);
                    terminate_child(pid);
                    return 1;
                }
                if (n < 0 && errno == EINTR) continue;
                break;
            }
        }

        if (!exited) {
            pid_t waited = waitpid(pid, &status, WNOHANG);
            if (waited == pid) exited = 1;
            else if (waited < 0 && errno != EINTR) {
                perror("waitpid");
                close(pipefd[0]);
                return 1;
            }
        }
    }

    close(pipefd[0]);
    *captured = used;
    return child_exit_code(status);
}

static int run_capture(char *const argv[], char *out, size_t outlen) {
    size_t captured = 0;
    if (outlen == 0) return 1;
    int result = run_capture_raw(argv, (unsigned char *) out, outlen - 1, &captured);
    out[captured < outlen ? captured : outlen - 1] = '\0';
    return result;
}

/* Like run_capture, but reads exactly `want` raw bytes (nexutil -r output,
   which is binary and may contain NUL — strchr-style string parsing does
   not apply). Loops the read since a pipe can deliver fewer bytes than
   requested in one call. Returns 0 on success (child exited 0 and `want`
   bytes were read), nonzero otherwise. */
static int run_capture_bytes(char *const argv[], unsigned char *out, size_t want) {
    size_t captured = 0;
    int result = run_capture_raw(argv, out, want, &captured);
    if (result == RUN_TIMED_OUT) return RUN_TIMED_OUT;
    if (result != 0 || captured != want) return 1;
    return 0;
}

int main(int argc, char *argv[]) {
    if (argc < 2) {
        fprintf(stderr, "Usage: flint-nexmon-toggle <status|on|off|channel <1-14>|rssi-mac>\n");
        return 1;
    }
    const char *action = argv[1];

    if (strcmp(action, "status") == 0) {
        char out[128];
        char *cmd[] = {NEXUTIL, "-I", IFACE, "-m", NULL};
        int result = run_capture(cmd, out, sizeof(out));
        if (result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil status timed out after %d seconds\n", NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (result != 0) {
            fprintf(stderr, "nexutil query failed\n");
            return 1;
        }
        /* nexutil prints "monitor: 0" or "monitor: 1" */
        char *colon = strchr(out, ':');
        if (!colon) {
            fprintf(stderr, "unexpected nexutil output: %s\n", out);
            return 1;
        }
        printf("%d\n", atoi(colon + 1) ? 1 : 0);
        return 0;
    }

    if (strcmp(action, "on") == 0) {
        /* -m1 only: passive monitor mode, no radiotap. -m2 (radiotap) is
           confirmed on real CYW43439/cpz hardware to crash the SDIO bus
           (bus is down, mmc1 card removed) and must never be exposed here. */
        char *cmd[] = {NEXUTIL, "-I", IFACE, "-m1", NULL};
        int result = run(cmd);
        if (result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil -m1 timed out after %d seconds\n", NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (result != 0) {
            fprintf(stderr, "nexutil -m1 failed\n");
            return 1;
        }
        return 0;
    }

    if (strcmp(action, "off") == 0) {
        char *cmd[] = {NEXUTIL, "-I", IFACE, "-m0", NULL};
        int result = run(cmd);
        if (result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil -m0 timed out after %d seconds\n", NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (result != 0) {
            fprintf(stderr, "nexutil -m0 failed\n");
            return 1;
        }
        return 0;
    }

    if (strcmp(action, "rssi-mac") == 0) {
        /* NEX_GET_LAST_RSSI=450 / NEX_GET_LAST_MAC=451 -- custom vendor
           IOCTLs added to patches/bcm43439a0/.../src/ioctl.c
           (flintdevices/nexmon, flint-cpz branch). They expose the RSSI
           and source MAC of the most recently received frame while -m1
           passive monitor mode is running, captured entirely on the
           stable MONITOR_IEEE80211 path -- this sidesteps the -m2/
           radiotap SDIO crash instead of fixing it. */
        unsigned char rssi_buf[4];
        unsigned char mac_buf[6];
        char *rssi_cmd[] = {NEXUTIL, "-I", IFACE, "-g", "450", "-l", "4", "-r", NULL};
        char *mac_cmd[] = {NEXUTIL, "-I", IFACE, "-g", "451", "-l", "6", "-r", NULL};

        int rssi_result = run_capture_bytes(rssi_cmd, rssi_buf, sizeof(rssi_buf));
        if (rssi_result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil rssi read timed out after %d seconds\n", NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (rssi_result != 0) {
            fprintf(stderr, "nexutil -g 450 (rssi) failed\n");
            return 1;
        }
        int mac_result = run_capture_bytes(mac_cmd, mac_buf, sizeof(mac_buf));
        if (mac_result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil mac read timed out after %d seconds\n", NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (mac_result != 0) {
            fprintf(stderr, "nexutil -g 451 (mac) failed\n");
            return 1;
        }

        int32_t rssi = (int32_t) (
            (uint32_t) rssi_buf[0] |
            ((uint32_t) rssi_buf[1] << 8) |
            ((uint32_t) rssi_buf[2] << 16) |
            ((uint32_t) rssi_buf[3] << 24));

        printf("RSSI:%d MAC:%02x:%02x:%02x:%02x:%02x:%02x\n",
               rssi, mac_buf[0], mac_buf[1], mac_buf[2], mac_buf[3], mac_buf[4], mac_buf[5]);
        return 0;
    }

    if (strcmp(action, "channel") == 0) {
        /* issue #176 -- `nexutil -k<ch>/20` sets chanspec correctly on this
           chip/firmware, but only once NetworkManager has let go of wlan0
           (it otherwise silently re-associates and overwrites the raw
           chanspec); the caller is responsible for that (and for not
           calling this within ~3s of a just-ended capture session on this
           interface, which reproducibly hangs the SDIO bus -- see
           project memory "project-nexmon-backlog-closed-2026-12-12"). */
        if (argc != 3) {
            fprintf(stderr, "Usage: flint-nexmon-toggle channel <1-14>\n");
            return 1;
        }
        int ch = atoi(argv[2]);
        if (ch < 1 || ch > 14) {
            fprintf(stderr, "channel out of range (1-14): %d\n", ch);
            return 1;
        }
        /* -k takes an optional argument and only parses it when attached
           (-k1/20). With a space, argp reads the chanspec as a stray
           positional and nexutil exits with "Too many arguments". */
        char chanspec_arg[16];
        snprintf(chanspec_arg, sizeof(chanspec_arg), "-k%d/20", ch);
        char *cmd[] = {NEXUTIL, "-I", IFACE, chanspec_arg, NULL};
        int result = run(cmd);
        if (result == RUN_TIMED_OUT) {
            fprintf(stderr, "nexutil channel %d timed out after %d seconds\n", ch, NEXUTIL_TIMEOUT_MS / 1000);
            return 1;
        }
        if (result != 0) {
            fprintf(stderr, "nexutil -k failed\n");
            return 1;
        }
        return 0;
    }

    fprintf(stderr, "Unknown action: %s\n", action);
    return 1;
}
