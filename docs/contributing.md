# Contributing

## Workflow

1. Fork and clone
2. `make setup` — install dependencies
3. `make test` — all tests green before you start
4. Create a branch: `git checkout -b feat/my-feature`
5. Implement with TDD: write test first, then code
6. `make test && make lint` — both must pass
7. Open a PR

## Commit convention

```
feat(wifi): add deauth attack tool
fix(hal): handle monitor mode error on CYW43438
docs(tools): add tool development guide
chore(deps): update pillow
test(shell): add menu navigation tests
refactor(display): extract ScaledDraw to config module
```

Format: `type(scope): description`

## Code style

- ruff for linting (`make lint`)
- Line length: 100
- No comments unless the WHY is non-obvious
- No shell injection: always `argv: list[str]` in `sys_exec`

## Adding a tool

See [tool-development.md](tool-development.md).

## PR checklist

- [ ] `make test` passes
- [ ] `make lint` passes
- [ ] Tool id matches `[a-z0-9_]{1,32}`
- [ ] `deinit` is idempotent
- [ ] No blocking calls in `init` (use worker threads)
