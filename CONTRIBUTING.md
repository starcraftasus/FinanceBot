# Contributing to FinanceBot

Create a Python 3.12 environment using the [installation guide](docs/install.md). Install the runtime and development tools from their hash-locked files.

```sh
python -m pip install --require-hashes -r requirements.txt -r requirements-dev.txt
ruff check
ruff format --check
python -m mypy
bandit -r financebot tests
python -m pytest
python -m pip_audit --disable-pip --require-hashes -r requirements.txt
gitleaks dir --redact .
gitleaks git --redact .
```

Run `ruff format` to apply formatting. The project uses a 79-character code line limit and 72-character comment and docstring limit, sorted imports, PEP 257 docstrings in Russian and explicit types on production and test functions. Strict mypy checks the application and tests. The only import exceptions are for `cairocffi` and `xlsxwriter`, which ship neither typing metadata nor separate stubs. Bank and Telegram JSON values remain dynamic at the HTTP boundary. Use typed models after parsing. Bandit scans both trees without skipped checks. Pytest measures combined line and branch coverage and fails below 83%. The [CI workflow](.github/workflows/ci.yml) runs these checks on pushes and pull requests.

Use the [architecture and extension guide](docs/architecture.md) for a new adapter, report format or menu. Document changes to permissions, supported banks, deployment steps or report behavior in both languages where applicable. Use invented fixtures and mock provider requests. Keep test accounts, production data and credentials out of examples. Use GitHub Issues and pull requests once the repository is published.

For deployment changes, also run `docker compose config --quiet`, `docker compose build demo` and `docker compose run --rm demo`. When updating dependencies, regenerate each changed lock with `pip-compile --generate-hashes --no-emit-index-url --no-emit-trusted-host` against its corresponding input file. Recompile `requirements-dev.in` after changing the runtime lock because it constrains shared dependencies.

Follow [SECURITY.md](SECURITY.md) for private vulnerability reports. Confirm licensing before submitting code intended for distribution.
