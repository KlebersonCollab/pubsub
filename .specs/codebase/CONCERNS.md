# Critical Risks & Technical Debt

## High-Risk Areas
- Cross-platform path normalization (Windows backslashes vs POSIX slashes in sensor scripts).
- Ensuring 100% test immutability during rapid implementation passes.

## Fragile Integrations
- Git hook execution across different git client harnesses and worktrees.

## Technical Debt Items
- Ensure test coverage across all edge scenarios.
