# ADR-0037

Title: `make deploy` mirrors the installed arm64 package without building a `.deb`
Status: Accepted
Category: Infrastructure
Tags: [packaging, deploy, cardputer, helpers]
Keywords: make deploy, postinst, C helpers, Nexmon artifacts, APPLaunch
Summary: `make deploy HOST=...` stages the arm64 runtime payload, compiles and
installs the privileged helpers on the target, and runs the same `postinst`
used by the arm64 `.deb`. It does not create a `.deb` or install apt
dependencies on every source deployment.
Related: ADR-0002 (CI/CD and packaging), ADR-0006 (setuid helpers), ADR-0033
(Nexmon firmware), ADR-0035 (Wi-Fi Settings hub)
Date: 2026-12-13

---

## Context

`make deploy` previously synchronized only `flint/`, `tools/`, `pixie/`, and
`pyproject.toml`, then reinstalled the Python package. It did not update
`/usr/lib/flint/helpers`, Nexmon assets, the launcher wrapper, or the other
runtime files installed by `deb-arm64`; it also did not run `packaging/postinst`.
As a result, a deployed Python source tree could call an older setuid helper
than the C source in the checkout.

The CardputerZero target already has the arm64 package dependencies and a
native C compiler. Generating a `.deb` for each iteration is unnecessary, but
the deployed files and provisioning effects must match the package install.

## Decision

`make deploy HOST=...` stages the arm64 runtime files and the pinned Nexmon
artifacts, stops APPLaunch, and invokes `packaging/deploy.sh` as root. Before
root reads staged files, the Make recipe copies the user-writable transfer tree
to a root-owned, read-only snapshot under `/var/tmp`. APPLaunch is stopped only
if active, and the restart trap is registered before the stop. The target-side
script:

1. Verifies that the target has the installed `flint` package and a native
   `cc` compiler.
2. Synchronizes the Python source and runtime resources to `/opt/flint` and
   installs the wrapper, APPLaunch desktop entry/icon, CodeGotchi hook, and
   pinned Nexmon artifacts at the same paths used by `deb-arm64`.
3. Compiles every `packaging/helpers/*.c` with `cc -Wall -Wextra -O2 -static`
   before replacing the installed helpers under `/usr/lib/flint/helpers`.
4. Runs the staged `packaging/postinst` rather than maintaining a second
   implementation of its system provisioning steps.
5. Removes setuptools build caches and force-reinstalls `/opt/flint` into the
   existing virtualenv so a same-version source deploy is not skipped by pip.

The Make recipe registers cleanup for both staging trees and stops/restarts
APPLaunch around installation. It aborts if stopping an active launcher fails.
A shell `EXIT` trap restarts the launcher after both success and failure. The
target does not run `dpkg-deb`, `apt update`, or dependency installation; a
device must have been provisioned once with the arm64 package dependencies.

## Consequences

- Changes to helper C source are compiled and installed on the next deploy;
  deployment no longer silently leaves a stale privileged helper.
- System provisioning stays single-sourced in `packaging/postinst`.
- Deploy now requires remote `cc`, `rsync`, the installed package/dependencies,
  and access to fetch the pinned Nexmon artifacts from the development host.
- APPLaunch is restarted after deployment, so the new source is loaded without
  a separate manual restart.
- A failed target compile or `postinst` returns a nonzero deploy result and
  still restarts APPLaunch; it is not reported as a successful deployment.
- The pre-install root snapshot prevents another unprivileged process from
  replacing staged helpers or `postinst` between validation and execution.
- The existing `make deploy-fast` source-only target remains available and
  does not update helpers, Nexmon artifacts, launcher files, or provisioning.

## Alternatives considered

1. **Run `postinst` after the existing source-only sync.** Rejected because
   `postinst` does not rebuild or install the helper binaries and Nexmon
   payload; the core stale-helper failure would remain.
2. **Generate and install a `.deb` from `make deploy`.** Rejected because the
   development workflow must not need a package build for each iteration.
3. **Duplicate the `postinst` commands in the Makefile.** Rejected because
   two implementations of system provisioning would drift.
