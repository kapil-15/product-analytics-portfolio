# FTR-001 G4-05 — Profiling & Inference Implementation v0.5

Status: implementation working slice; not feature-complete.

## Scope added in v0.5
- Deduplicate repeated relationship candidate pairs while merging evidence and retaining duplicate counts.
- Reconcile declared data-dictionary relationships against observed inferred evidence.
- Distinguish supported, contradicted, not-observed, not-found and duplicate declarations.
- Validate quality-rule configuration before evaluation, including field references, key definitions, allowed-value collections, numeric bounds, consistency checks, freshness rules and composite weights.

## Run tests
From this directory:

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

## Guardrails
- Declared-versus-inferred reconciliation validates observed structural evidence only; it does not certify business semantics.
- Missing inferred evidence is not treated as proof that a declared relationship is invalid.
- All relationship findings require human review.
- Quality dimensions without applicable configured rules remain `not_assessed`.
- Source rows are not modified.

## Known limitations
- In-memory full scans only; chunking, resource budgets and resume/checkpoint behaviour remain coordinated with G4-06.
- Type-family compatibility and trimmed-string comparisons do not prove semantic equivalence.
- Relationship evidence thresholds are not calibrated probabilities.
- Reporting, privacy classification, serialization and end-to-end orchestration remain outside this slice.
