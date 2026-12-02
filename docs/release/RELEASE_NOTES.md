# Release notes — v1.0.3 submission candidate

## Release scope

Preserves the existing trading engine, quantitative rules, price-action definitions and managed exits. Adds corrected cost diagnostics, supported prompt-cost checks and explicit applied-cost disclosure in reports. Historical and corrected request files remain distinct; corrections are not asserted to have been replayed.

## Release engineering

- Initial frozen snapshot: `0831cf6`, tagged `v1.0.3-rc.1`.
- Formatting and unified frontend runner: `443dcb1`.
- Generated root-level backend exports, local dependencies and `.env` excluded from Git staging.
- Documentation updated to describe the current full-stack submission rather than the early backend prototype.

## Verification status

430 backend tests, 8 frontend suites (including 16 cost assertions), production build and developer-reported manual TradingView spot-checks. Initial clean staging export passed backend tests with an existing environment and fresh npm dependencies. Corrected frontend runner passed in working checkout. Fresh dependency install and complete runner/build from the final committed checkout remain publication gates. One Starlette dependency deprecation warning was observed. No claim of production deployment or independently certified execution.

See [testing](../TESTING.md) and [limitations](../LIMITATIONS.md).
