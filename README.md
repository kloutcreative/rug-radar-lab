# Rug Radar lab (paper trading only)

Auto-grades the Rug Radar forward tests. No wallets, keys or real trades.

- `rr2/` and `rugradar_eval/`: the frozen rules and grading code (config sha256 `bfef4ccd…a396`).
- `grade.py`: turns the grader output into plain verdicts.
- `.github/workflows/grade.yml`: runs daily (counts only), then grades on Dec 24 and Dec 31 by itself.
- `results/`: what the dashboard at rug-radar-6vf.pages.dev reads.
