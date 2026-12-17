# Contributing

Use Python 3.12 and uv. Run these commands at the repository root.

```sh
make setup
make check
make smoke
```

The smoke tests start temporary loopback servers. The default suite needs no GPU or paid API credentials. Docker-based tests use disposable infrastructure. See the [workflow](.github/workflows/checks.yml) for service dependencies.

- Put isolated logic in `tests/unit/` and checks spanning components in `tests/integration/`. Use `tests/smoke/` for executable checks and `tests/fixtures/` for their configuration.
- Keep each change focused. Include a regression test for changed behavior and describe verification and limitations in the pull request.
- Record architectural trade-offs in [decision records](docs/architecture/overview.md). Report synthetic and measured results separately.
- Exclude secrets, private datasets and raw inference logs. Follow the [security policy](SECURITY.md) for sensitive findings.
