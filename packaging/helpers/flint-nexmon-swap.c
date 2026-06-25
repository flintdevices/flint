#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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
    if (argc != 2 || (strcmp(argv[1], "0") != 0 && strcmp(argv[1], "1") != 0)) {
        fprintf(stderr, "Usage: flint-nexmon-swap <0|1>\n");
        return 1;
    }
    int enable = (argv[1][0] == '1');

    if (enable) {
        char *nexutil_m[]  = {"/usr/local/sbin/nexutil", "-m13", NULL};
        char *link_down[]  = {"/sbin/ip", "link", "set", "wlan0", "down", NULL};
        char *set_mon[]    = {"/sbin/iw",  "dev",  "wlan0", "set", "type", "monitor", NULL};
        char *link_up[]    = {"/sbin/ip", "link", "set", "wlan0", "up", NULL};

        if (run(nexutil_m) != 0) {
            fprintf(stderr, "nexutil -m13 failed\n");
            return 1;
        }
        if (run(link_down) != 0) {
            fprintf(stderr, "ip link set wlan0 down failed\n");
            return 1;
        }
        if (run(set_mon) != 0) {
            fprintf(stderr, "iw dev wlan0 set type monitor failed\n");
            run(link_up); /* best-effort restore */
            return 1;
        }
        if (run(link_up) != 0) {
            fprintf(stderr, "ip link set wlan0 up failed\n");
            return 1;
        }
    } else {
        char *nexutil_m[]  = {"/usr/local/sbin/nexutil", "-m0", NULL};
        char *link_down[]  = {"/sbin/ip", "link", "set", "wlan0", "down", NULL};
        char *set_mgd[]    = {"/sbin/iw",  "dev",  "wlan0", "set", "type", "managed", NULL};
        char *link_up[]    = {"/sbin/ip", "link", "set", "wlan0", "up", NULL};

        if (run(nexutil_m) != 0) {
            fprintf(stderr, "nexutil -m0 failed\n");
            return 1;
        }
        run(link_down);
        run(set_mgd);
        run(link_up);
    }
    return 0;
}
