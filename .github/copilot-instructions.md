# AI-SDD Universal GitHub Copilot Instructions
# Canonical Authority: AGENTS.md

You MUST strictly comply with the Spec Driven Development (SDD) rules and workflow defined in AGENTS.md.

## Mandatory Directives:
1. Context Gate: Always read .specs/project/CONTEXT.md, STATE.md, ROADMAP.md, and .specs/codebase/TECHNICAL-MAP.md before planning or code generation.
2. ADR Invariance: Always inspect .specs/project/ADRs/ for structural choices.
3. Spec Drift Invariance: Never modify source code unless declared in an active .specs/features/<id>/tasks.md file.
4. TDD & Sensor Gate: Always run `npm test` and `node .agents/scripts/verify-sdd-integrity.js`.
5. Tier 1 Prohibitions: Strictly obey .agents/rules/TIER1_PROHIBITIONS.md (no stubs, no shortcuts, no test weakening, surgical edits only).
