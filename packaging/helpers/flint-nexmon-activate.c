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
    char *cp_fw[] = {
        "/bin/cp",
        "/usr/lib/flint/nexmon/cyfmac43439-sdio.49-nexmon.bin",
        "/lib/firmware/cypress/cyfmac43439-sdio.bin",
        NULL,
    };
    char *cp_clm[] = {
        "/bin/cp",
        "/usr/lib/flint/nexmon/cyfmac43439-sdio.49-nexmon.clm_blob",
        "/lib/firmware/cypress/cyfmac43439-sdio.clm_blob",
        NULL,
    };

    if (run(cp_fw) != 0) {
        fprintf(stderr, "failed to activate nexmon firmware (.bin)\n");
        return 1;
    }
    if (run(cp_clm) != 0) {
        fprintf(stderr, "failed to activate nexmon firmware (.clm_blob)\n");
        return 1;
    }
    return 0;
}
