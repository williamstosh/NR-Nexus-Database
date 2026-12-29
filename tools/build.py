"""Build a deterministic Scene Feed snapshot or check the reviewed artifact."""

import argparse
from pathlib import Path

from catalog import (NOTICES, ROOT, Invalid, canonical, digest, load_catalog, read_bytes, read_json,
                     require, verify_transition, write_atomic)


def build(root=ROOT, out=None, previous=None, check=False, with_notices=False):
    data = load_catalog(root)
    if with_notices or root == ROOT or any((root / name).exists() for name in NOTICES):
        require("notices" in data, "missing distribution terms")
    published = root / "dist/scene-feed.json"
    target = out or published
    if previous:
        verify_transition(read_json(previous), data)
    if published.exists() and published != previous:
        verify_transition(read_json(published), data)
    payload = canonical(data)
    if with_notices:
        notices = {target.parent / name: data["notices"][name].encode() for name in NOTICES}
        require(target not in notices, "snapshot collides with a license file")
        for dst, content in notices.items():
            if check:
                require(read_bytes(dst) == content, "distribution notice mismatch")
            else:
                write_atomic(dst, content)
    if check:
        require(read_bytes(target) == payload, "snapshot differs from source; rebuild before review")
    else:
        write_atomic(target, payload)
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--previous", type=Path, help="last published bundle from the base branch")
    cli.add_argument("--check", action="store_true", help="compare without writing")
    cli.add_argument("--with-notices", action="store_true",
                     help="include the license and third-party terms beside the bundle")
    args = cli.parse_args()
    try:
        data = build(args.root, args.out, args.previous, args.check, args.with_notices)
    except (OSError, Invalid) as exc:
        cli.error(str(exc))
    print(f"v{data['data_version']} sha256 {digest(data)}")


if __name__ == "__main__":
    main()
