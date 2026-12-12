from .command import harmonic_analyze

# `python -m harmonic_analysis` stays the analyzer (`harmonic analyze`), as the justfile uses it.
raise SystemExit(harmonic_analyze())
