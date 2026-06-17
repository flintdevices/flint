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
