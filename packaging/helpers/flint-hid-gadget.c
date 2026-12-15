/* packaging/helpers/flint-hid-gadget.c
 * Usage: flint-hid-gadget <manufacturer> <product> <vid> <pid>
 *        flint-hid-gadget --bind
 *        flint-hid-gadget --unbind
 * Runs as setuid root.
 *
 * The 4-arg form reconfigures the identity of the flint USB HID gadget
 * (configfs at GADGET_DIR below, created inert — i.e. built but never bound
 * to a UDC — at boot by flint-hid-gadget.service in packaging/postinst)
 * without a reboot, then persists the new identity to CONF_PATH so the next
 * boot recreates the gadget with the same values.
 *
 * A configfs gadget's string/ID files are only writable while the gadget is
 * unbound from its UDC (USB Device Controller) — writing them while bound
 * fails with EBUSY. So the 4-arg form unbinds, rewrites idVendor/idProduct/
 * strings, then rebinds to the first UDC found under /sys/class/udc. If no
 * UDC is present (e.g. the Host/Slave switch is in Host mode), the new
 * identity is still written and persisted — it takes effect next time a UDC
 * appears (switch flipped to Slave, or next boot).
 *
 * --bind/--unbind only touch the UDC file: BadKB binds the gadget to a UDC
 * when its tool opens and unbinds when it closes (or flint exits), so the
 * single on-board UDC — the same one stock USB ADB needs — is not grabbed
 * by flint's HID gadget while BadKB is not in use (flintdevices/flint#342).
 * --bind is tolerant of "no UDC present" (same WARN-and-succeed behavior as
 * the boot service); --unbind is always best-effort (empty-to-UDC is a
 * harmless no-op on an already-unbound gadget).
 *
 * Strict allowlist validation before any filesystem write: vid/pid must be
 * exactly 4 hex digits, manufacturer/product must be printable ASCII
 * (space through '~'), 1-32 bytes, no control characters. No execv() of any
 * other binary — every operation here is a direct file write.
 */
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define GADGET_DIR   "/sys/kernel/config/usb_gadget/flint-hid"
#define UDC_FILE     GADGET_DIR "/UDC"
#define VID_FILE     GADGET_DIR "/idVendor"
#define PID_FILE     GADGET_DIR "/idProduct"
#define MANUF_FILE   GADGET_DIR "/strings/0x409/manufacturer"
#define PROD_FILE    GADGET_DIR "/strings/0x409/product"
#define UDC_CLASS    "/sys/class/udc"
#define CONF_DIR     "/etc/flint"
#define CONF_PATH    CONF_DIR "/hid-gadget.conf"

#define MAX_STR_LEN  32

static int valid_hex4(const char *s) {
    if (strlen(s) != 4) return 0;
    for (int i = 0; i < 4; i++) {
        if (!isxdigit((unsigned char)s[i])) return 0;
    }
    return 1;
}

static int valid_string(const char *s) {
    size_t n = strlen(s);
    if (n == 0 || n > MAX_STR_LEN) return 0;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c < 0x20 || c > 0x7e) return 0;  /* printable ASCII only, no newlines */
    }
    return 1;
}

static int write_file(const char *path, const char *value) {
    int fd = open(path, O_WRONLY | O_TRUNC);
    if (fd < 0) {
        fprintf(stderr, "open %s: %s\n", path, strerror(errno));
        return -1;
    }
    size_t len = strlen(value);
    ssize_t written = write(fd, value, len);
    close(fd);
    if (written < 0 || (size_t)written != len) {
        fprintf(stderr, "write %s: %s\n", path, strerror(errno));
        return -1;
    }
    return 0;
}

/* Unbind is "best effort": an already-unbound gadget (empty UDC file, no
 * UDC present) makes this write a no-op from the kernel's point of view, and
 * a hard failure here would block reconfiguration even when harmless. */
static void unbind(void) {
    write_file(UDC_FILE, "\n");
}

static int first_udc(char *out, size_t out_sz) {
    DIR *d = opendir(UDC_CLASS);
    if (!d) return -1;
    struct dirent *ent;
    int found = -1;
    while ((ent = readdir(d)) != NULL) {
        if (ent->d_name[0] == '.') continue;
        snprintf(out, out_sz, "%s", ent->d_name);
        found = 0;
        break;
    }
    closedir(d);
    return found;
}

static int persist_config(const char *manuf, const char *prod, const char *vid, const char *pid) {
    if (mkdir(CONF_DIR, 0755) != 0 && errno != EEXIST) {
        fprintf(stderr, "mkdir %s: %s\n", CONF_DIR, strerror(errno));
        return -1;
    }
    FILE *f = fopen(CONF_PATH, "w");
    if (!f) {
        fprintf(stderr, "open %s: %s\n", CONF_PATH, strerror(errno));
        return -1;
    }
    /* Shell-sourceable by packaging/postinst's boot script. Values are
     * already restricted to printable-ASCII-no-quotes-no-backslash by
     * valid_string()/valid_hex4(), so single-quoting is safe verbatim. */
    fprintf(f, "MANUF='%s'\n", manuf);
    fprintf(f, "PROD='%s'\n", prod);
    fprintf(f, "VID='0x%s'\n", vid);
    fprintf(f, "PID='0x%s'\n", pid);
    fclose(f);
    chmod(CONF_PATH, 0644);
    return 0;
}

static int do_bind(void) {
    if (access(GADGET_DIR, F_OK) != 0) {
        fprintf(stderr, "%s does not exist — is flint-hid-gadget.service enabled?\n", GADGET_DIR);
        return 1;
    }
    char udc[256];
    if (first_udc(udc, sizeof(udc)) != 0) {
        fprintf(stderr, "WARN: no UDC found, gadget left unbound\n");
        return 0;
    }
    char udc_nl[260];
    snprintf(udc_nl, sizeof(udc_nl), "%s\n", udc);
    if (write_file(UDC_FILE, udc_nl) != 0) {
        return 1;
    }
    return 0;
}

static int do_unbind(void) {
    if (access(GADGET_DIR, F_OK) != 0) {
        return 0;  /* nothing to unbind */
    }
    unbind();
    return 0;
}

int main(int argc, char *argv[]) {
    if (argc == 2 && strcmp(argv[1], "--bind") == 0) {
        return do_bind();
    }
    if (argc == 2 && strcmp(argv[1], "--unbind") == 0) {
        return do_unbind();
    }
    if (argc != 5) {
        fprintf(stderr, "Usage: flint-hid-gadget <manufacturer> <product> <vid> <pid>\n");
        fprintf(stderr, "       flint-hid-gadget --bind\n");
        fprintf(stderr, "       flint-hid-gadget --unbind\n");
        return 2;
    }
    const char *manuf = argv[1];
    const char *prod  = argv[2];
    const char *vid   = argv[3];
    const char *pid   = argv[4];

    if (!valid_string(manuf) || strchr(manuf, '\'') != NULL) {
        fprintf(stderr, "Invalid manufacturer string\n");
        return 2;
    }
    if (!valid_string(prod) || strchr(prod, '\'') != NULL) {
        fprintf(stderr, "Invalid product string\n");
        return 2;
    }
    if (!valid_hex4(vid)) {
        fprintf(stderr, "Invalid vid (expected 4 hex digits): %s\n", vid);
        return 2;
    }
    if (!valid_hex4(pid)) {
        fprintf(stderr, "Invalid pid (expected 4 hex digits): %s\n", pid);
        return 2;
    }

    if (access(GADGET_DIR, F_OK) != 0) {
        fprintf(stderr, "%s does not exist — is flint-hid-gadget.service enabled?\n", GADGET_DIR);
        return 1;
    }

    char vid_value[8];
    char pid_value[8];
    snprintf(vid_value, sizeof(vid_value), "0x%s\n", vid);
    snprintf(pid_value, sizeof(pid_value), "0x%s\n", pid);
    char manuf_nl[MAX_STR_LEN + 2];
    char prod_nl[MAX_STR_LEN + 2];
    snprintf(manuf_nl, sizeof(manuf_nl), "%s\n", manuf);
    snprintf(prod_nl, sizeof(prod_nl), "%s\n", prod);

    unbind();

    int rc = 0;
    rc |= write_file(VID_FILE, vid_value);
    rc |= write_file(PID_FILE, pid_value);
    rc |= write_file(MANUF_FILE, manuf_nl);
    rc |= write_file(PROD_FILE, prod_nl);

    char udc[256];
    if (first_udc(udc, sizeof(udc)) == 0) {
        char udc_nl[260];
        snprintf(udc_nl, sizeof(udc_nl), "%s\n", udc);
        if (write_file(UDC_FILE, udc_nl) != 0) {
            fprintf(stderr, "WARN: identity updated but rebind to %s failed\n", udc);
            /* not fatal: identity is still updated for next boot/switch */
        }
    } else {
        fprintf(stderr, "WARN: no UDC found, gadget left unbound — identity will apply once one appears\n");
    }

    if (persist_config(manuf, prod, vid, pid) != 0) {
        fprintf(stderr, "WARN: identity applied live but could not persist for next boot\n");
    }

    return rc != 0 ? 1 : 0;
}
