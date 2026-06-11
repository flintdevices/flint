# ADR Index

| ADR  | Category | Title | Summary |
|------|----------|-------|---------|
| [0001](architecture/0001-hal-abstraction-layer.md) | Architecture | Hardware Abstraction Layer (HAL) as the sole hardware interface | All hardware access goes exclusively through FlintHAL. Tools never call hardware APIs directly. Every HAL function has a real implementation and a mock, enforced at PR time. |
| [0002](infrastructure/0002-github-actions-ci-cd-pipeline.md) | Infrastructure | GitHub Actions as CI/CD and release pipeline | All automation — lint/test/build gating, .deb packaging, GitHub Release creation, Cloudflare R2 distribution, and CardputerZero registry publishing — runs on GitHub Actions. Three decoupled workflows: CI (reusable), Release (on tags), Registry (on release). |
