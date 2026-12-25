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

static int get_iface_ip(const char *iface, char *buf, size_t buflen) {
    char cmd[64];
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
    /* This binary is setuid root, so it starts with real uid = the caller
     * (flint, unprivileged) and effective uid = 0. iptables' nft backend
     * (and nft itself) silently refuses to do anything — including plain
     * --version, with no stderr output, exit code 111 — when real and
     * effective uid differ; it only works with genuine root (both uids 0,
     * e.g. via sudo) or as a fully unprivileged process. setuid(0) here
     * makes real/effective/saved uid all 0 before exec'ing iptables below,
     * matching what sudo would give it. Confirmed on hardware. */
    if (setuid(0) != 0) { perror("setuid(0)"); return 1; }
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
