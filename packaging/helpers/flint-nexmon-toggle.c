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

int main(int argc, char *argv[]) {
    if (argc != 2) {
        fprintf(stderr, "Usage: flint-nexmon-toggle <status|on|off>\n");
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

    fprintf(stderr, "Unknown action: %s\n", action);
    return 1;
}
