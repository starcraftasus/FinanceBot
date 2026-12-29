# Contributing to FinanceBot

Use the [local installation guide](docs/install.md) to create a Python 3.12 environment. Run `python -m unittest discover -s tests -v` before submitting a change. For deployment changes, also run `docker compose config --quiet`, `docker compose build demo` and `docker compose run --rm demo`.

Use invented fixtures for transactions and mock requests to provider endpoints. Document any change to permissions, supported banks, deployment steps or report behavior in both languages where applicable. When updating dependencies, regenerate the hash-locked file with `pip-compile --generate-hashes --no-emit-index-url --no-emit-trusted-host requirements.in` and run the dependency and secret scans from the CI workflow.

Follow [SECURITY.md](SECURITY.md) for private vulnerability reports. Confirm licensing before submitting code intended for distribution.
