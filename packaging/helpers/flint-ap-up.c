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
    unsigned a, b, c, d, p;
    if (sscanf(s, "%u.%u.%u.%u/%u", &a, &b, &c, &d, &p) != 5) return 0;
    if (a > 255 || b > 255 || c > 255 || d > 255 || p > 32) return 0;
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
