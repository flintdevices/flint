#include <stdio.h>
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

int main(void) {
    /* The stock firmware backup is written once, by postinst, before the
       device ever had a chance to run with the nexmon-patched build. */
    char *cp_fw[] = {
        "/bin/cp",
        "/usr/lib/flint/nexmon/stock/cyfmac43439-sdio.bin",
        "/lib/firmware/cypress/cyfmac43439-sdio.bin",
        NULL,
    };
    char *cp_clm[] = {
        "/bin/cp",
        "/usr/lib/flint/nexmon/stock/cyfmac43439-sdio.clm_blob",
        "/lib/firmware/cypress/cyfmac43439-sdio.clm_blob",
        NULL,
    };

    if (run(cp_fw) != 0) {
        fprintf(stderr, "failed to restore stock firmware (.bin) — no backup?\n");
        return 1;
    }
    if (run(cp_clm) != 0) {
        fprintf(stderr, "failed to restore stock firmware (.clm_blob) — no backup?\n");
        return 1;
    }
    return 0;
}
