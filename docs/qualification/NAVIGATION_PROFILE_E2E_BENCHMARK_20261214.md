# Paired navigation benchmark

Use two clean Hashmarks checkouts and a fixed public test workspace. Run the same benchmark driver against both revisions, with independent indexes and the same CPU allocation.

```bash
python candidate/benchmarks/navigation_profile_e2e_pair.py --baseline baseline --candidate candidate --workspace example --scope src --rounds 5 --output comparison.json
```

## Evidence integrity

Compare the initial profile, wide preview and all measured group and site pages. Every trial must agree on the disclosed evidence and observation bounds. Implementation-specific identities and cursor prefixes can differ. Keep timing results separate from instrumented profiles and compare peak process memory for complete samples. A missing continuation has no latency measurement.

This public summary omits the original external study and its measurements.
