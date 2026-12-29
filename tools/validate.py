"""Validate editable data or a standalone v1 catalog without network access."""

import argparse
from pathlib import Path

from catalog import ROOT, Invalid, load_catalog, read_json, validate_catalog, verify_transition


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--snapshot", type=Path, help="validate this bundle instead of data/")
    cli.add_argument("--previous", type=Path, help="check publication history against this bundle")
    args = cli.parse_args()
    try:
        data = validate_catalog(read_json(args.snapshot)) if args.snapshot else load_catalog(args.root)
        if args.previous:
            verify_transition(read_json(args.previous), data)
    except (OSError, Invalid) as exc:
        cli.error(str(exc))
    print(f"v{data['data_version']}: {len(data['games'])} games, {len(data['rules'])} rules, "
          f"{len(data['reports'])} reports, {len(data['revocations'])} revocations")


if __name__ == "__main__":
    main()
