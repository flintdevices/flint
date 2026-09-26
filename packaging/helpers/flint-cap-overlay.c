/* packaging/helpers/flint-cap-overlay.c
 * Usage: flint-cap-overlay
 * Runs as setuid root. Loads the BSP device-tree overlay that exposes
 * /dev/spidev0.2 (kernel CS2 on GPIO22), which the Cap CC1101+NFC's ST25R3916
 * needs. The overlay is not persistent: it is gone after every reboot, and
 * loading it requires root.
 *
 * Takes no arguments and accepts none. Overlay name, directory and every
 * binary path are compile-time constants, so nothing caller-controlled reaches
 * execv(). Idempotent: succeeds immediately if the device node already exists.
 *
 * Same command the vendor app runs (Cap-CC1101-NFC/src/hal/cap_spi_overlay.cpp).
 */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define EXPECTED_DEV   "/dev/spidev0.2"
#define OVERLAY_NAME   "spi0-spidev2-gpio22-overlay"
#define OVERLAY_DIR    "/boot/firmware/overlays"
#define OVERLAY_DTBO   OVERLAY_DIR "/" OVERLAY_NAME ".dtbo"
#define DTOVERLAY_BIN  "/usr/bin/dtoverlay"
#define TIMEOUT_BIN    "/usr/bin/timeout"

#define DEVICE_WAIT_MS 2000
#define POLL_MS        20

static void sleep_ms(long ms) {
    struct timespec ts = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static int device_present(void) {
    return access(EXPECTED_DEV, F_OK) == 0;
}

static int wait_for_device(long timeout_ms) {
    for (long waited = 0; waited < timeout_ms; waited += POLL_MS) {
        if (device_present()) return 1;
        sleep_ms(POLL_MS);
    }
    return device_present();
}

static int run_dtoverlay(void) {
    char *argv[] = {
        TIMEOUT_BIN, "--signal=KILL", "5s",
        DTOVERLAY_BIN, "-d", OVERLAY_DIR, OVERLAY_NAME, NULL
    };
    char *envp[] = { "PATH=/usr/sbin:/usr/bin:/sbin:/bin", NULL };

    pid_t pid = fork();
    if (pid < 0) { perror("fork"); return 1; }
    if (pid == 0) { execve(argv[0], argv, envp); perror(argv[0]); _exit(127); }
    int status;
    if (waitpid(pid, &status, 0) < 0) { perror("waitpid"); return 1; }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

int main(int argc, char *argv[]) {
    (void)argv;
    if (argc != 1) {
        fprintf(stderr, "Usage: flint-cap-overlay\n");
        return 2;
    }

    if (device_present()) return 0;

    if (access(OVERLAY_DTBO, F_OK) != 0) {
        fprintf(stderr, "required BSP overlay is missing: %s: %s\n", OVERLAY_DTBO, strerror(errno));
        return 1;
    }

    int rc = run_dtoverlay();

    /* The node appearing is the real success signal: the vendor README notes
     * the BSP can report failure yet still apply the overlay, or the reverse.
     * This also makes concurrent runs safe without a lock file: whichever
     * dtoverlay loses the race fails, but the node shows up and we return 0.
     * (A lock file in the sticky /run/lock would let any local user block
     * root via fs.protected_regular by pre-creating it.) */
    if (wait_for_device(DEVICE_WAIT_MS)) return 0;

    if (rc != 0) fprintf(stderr, "dtoverlay %s exited with status %d\n", OVERLAY_NAME, rc);
    else         fprintf(stderr, "dtoverlay %s completed but %s did not appear\n", OVERLAY_NAME, EXPECTED_DEV);
    return 1;
}
