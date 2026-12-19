# Sovereign Governance and Engineering Directives

- **Primary Shell**: Git Bash (`bash`) only. Avoid PowerShell variable expansions.
- **Continuous Documentation**: Update `REQUIREMENTS_AND_DELIVERABLES_MATRIX.md` on every iteration.
- **Architectural Integrity**: Maintain separation between Governance, Guardrails/Tracing, Security, Health, Tests, Standalone Harness, Context/Prompt Engineering, and RAG.
- **Standalone Harness**: Must never conflict with or disturb port 8000 or the live frontend UX.
- **Sovereign Offline Execution**: 100% offline astronomy and RAG. Zero external cloud dependencies.
