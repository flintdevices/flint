#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>

#define NEXUTIL "/usr/lib/flint/nexmon/nexutil"
#define IFACE "wlan0"

static int run(char *const argv[]) {
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execv(argv[0], argv); perror(argv[0]); _exit(1); }
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

static int run_capture(char *const argv[], char *out, size_t outlen) {
    int pipefd[2];
    if (pipe(pipefd) != 0) { perror("pipe"); return -1; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return -1; }
    if (pid == 0) {
        close(pipefd[0]);
        dup2(pipefd[1], STDOUT_FILENO);
        close(pipefd[1]);
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(1);
    }
    close(pipefd[1]);
    ssize_t n = read(pipefd[0], out, outlen - 1);
    out[n > 0 ? n : 0] = '\0';
    close(pipefd[0]);
    int status;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

/* Like run_capture, but reads exactly `want` raw bytes (nexutil -r output,
   which is binary and may contain NUL — strchr-style string parsing does
   not apply). Loops the read since a pipe can deliver fewer bytes than
   requested in one call. Returns 0 on success (child exited 0 and `want`
   bytes were read), nonzero otherwise. */
static int run_capture_bytes(char *const argv[], unsigned char *out, size_t want) {
    int pipefd[2];
    if (pipe(pipefd) != 0) { perror("pipe"); return -1; }
    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return -1; }
    if (pid == 0) {
        close(pipefd[0]);
        dup2(pipefd[1], STDOUT_FILENO);
        close(pipefd[1]);
        execv(argv[0], argv);
        perror(argv[0]);
        _exit(1);
    }
    close(pipefd[1]);
    size_t got = 0;
    while (got < want) {
        ssize_t n = read(pipefd[0], out + got, want - got);
        if (n <= 0) break;
        got += (size_t) n;
    }
    close(pipefd[0]);
    int status;
    waitpid(pid, &status, 0);
    int exit_code = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    if (exit_code != 0 || got != want) return -1;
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
        if (run_capture(cmd, out, sizeof(out)) != 0) {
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
        if (run(cmd) != 0) {
            fprintf(stderr, "nexutil -m1 failed\n");
            return 1;
        }
        return 0;
    }

    if (strcmp(action, "off") == 0) {
        char *cmd[] = {NEXUTIL, "-I", IFACE, "-m0", NULL};
        if (run(cmd) != 0) {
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

        if (run_capture_bytes(rssi_cmd, rssi_buf, sizeof(rssi_buf)) != 0) {
            fprintf(stderr, "nexutil -g 450 (rssi) failed\n");
            return 1;
        }
        if (run_capture_bytes(mac_cmd, mac_buf, sizeof(mac_buf)) != 0) {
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
        if (run(cmd) != 0) {
            fprintf(stderr, "nexutil -k failed\n");
            return 1;
        }
        return 0;
    }

    fprintf(stderr, "Unknown action: %s\n", action);
    return 1;
}
