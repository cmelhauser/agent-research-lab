"""Deterministic, causal feature detectors (ICT concepts first).

Contract for every detector: it takes a bars frame (see `ict.validate_bars`)
and returns a frame aligned row-for-row with it, where row i depends only on
bars 0..i. A pattern that needs later bars to confirm (e.g. a swing point) is
reported on the bar that confirms it, never on the earlier bar it describes.
tests/test_features_causality.py proves this by truncation invariance.

These live in the protected harness, not in an agent package, so a builder
can tune their parameters but can't redefine them to peek at the future.
"""
