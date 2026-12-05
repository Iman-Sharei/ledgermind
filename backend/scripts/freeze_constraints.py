"""Write constraints-production.txt: exact versions of the production dependency tree, read from the
environment the tests pass in. Run after upgrading packages:  make constraints"""

import importlib.metadata as md
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent.parent


def requirement_lines(path: Path):
    for raw in path.read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            yield line


def main() -> None:
    queue = [(r, set(r.extras)) for r in map(Requirement, requirement_lines(HERE / "requirements-production.txt"))]
    seen, versions, missing = set(), {}, set()
    while queue:
        req, extras = queue.pop()
        name = canonicalize_name(req.name)
        if (name, frozenset(extras)) in seen:
            continue
        seen.add((name, frozenset(extras)))
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            missing.add(name)
            continue
        versions[name] = dist.version
        for spec in dist.requires or []:
            dep = Requirement(spec)
            if dep.marker is None or any(dep.marker.evaluate({"extra": e}) for e in (extras or {""})):
                queue.append((dep, set(dep.extras)))
    if missing:
        raise SystemExit(f"Not installed here (install, test, then re-run): {sorted(missing)}")
    header = (
        "# Exact versions of the whole production dependency tree, taken from the environment the test suite\n"
        "# passed in. Used as pip constraints (-c) so Docker and dev installs match what was tested.\n"
        "# Regenerate after upgrading:  make constraints\n"
    )
    body = "\n".join(f"{name}=={version}" for name, version in sorted(versions.items()))
    (HERE / "constraints-production.txt").write_text(header + body + "\n")
    print(f"{len(versions)} packages pinned")


if __name__ == "__main__":
    main()
