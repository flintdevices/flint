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
