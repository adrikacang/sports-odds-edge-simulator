"""Buat dataset CSV sintetis: python scripts/generate_synthetic_data.py [--out data/sample] [--seed 2027]"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edge_sim.data_sources.csv_dataset import write_dataset  # noqa: E402
from edge_sim.data_sources.synthetic import generate  # noqa: E402


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=root / "data" / "sample")
    parser.add_argument("--seed", type=int, default=2027)
    args = parser.parse_args()
    dataset = generate(args.seed)
    write_dataset(args.out, dataset)
    news = sum(len(v) for v in dataset.signals.values())
    print(f"{len(dataset.matches)} laga dan {news} sinyal berita sintetis -> {args.out}")


if __name__ == "__main__":
    main()
