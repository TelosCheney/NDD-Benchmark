#!/usr/bin/env python3
"""Fetch or import benchmark data and record the archives used."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "data/manifest.json").read_text())
CIRCUITS = ("ctrl", "adder", "voter", "sin", "mem_ctrl")


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def archive(spec, directory, imported):
    name = spec["filename"]
    local = imported / name if imported else None
    if local is None or not local.is_file():
        local = directory / "archives" / name
        local.parent.mkdir(parents=True, exist_ok=True)
        if not local.exists():
            request = urllib.request.Request(spec["url"], headers={"User-Agent": "NDD-Benchmark/1.0"})
            with tempfile.NamedTemporaryFile(dir=local.parent, delete=False) as tmp:
                temporary = Path(tmp.name)
                try:
                    with urllib.request.urlopen(request, timeout=90) as res:
                        shutil.copyfileobj(res, tmp)
                    tmp.close()
                    validate(temporary, spec)
                    temporary.replace(local)
                finally:
                    temporary.unlink(missing_ok=True)
    validate(local, spec)
    return local


def validate(path, spec):
    for algorithm in ("sha256", "md5"):
        if algorithm in spec and digest(path, algorithm) != spec[algorithm]:
            raise ValueError(f"{spec['filename']} failed {algorithm} verification")


def safe_path(name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe archive path {name!r}")
    return relative


def write_file(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with source, dest.open("wb") as output:
        shutil.copyfileobj(source, output)


def zip_members(path, directory, accept):
    extracted = []
    with zipfile.ZipFile(path) as zipped:
        for member in zipped.infolist():
            if member.is_dir():
                continue
            relative = safe_path(member.filename)
            dest = accept(relative)
            if dest is None:
                continue
            write_file(zipped.open(member), directory / dest)
            extracted.append(directory / dest)
    return extracted


def circuit_pairs(directory):
    packages = sorted(directory.rglob("*.blif"))
    pairs = []
    for case in CIRCUITS:
        originals = [p for p in packages if p.stem == case and
                     all(part not in {"size", "depth", "best_results"} for part in p.parts)]
        if not originals:
            continue
        for tag in ("size", "depth"):
            alternatives = [
                p for p in packages if p.stem.startswith(case + "_" + tag)
                or (p.stem == case and tag in p.parts)
            ]
            if alternatives:
                pairs.append([f"{case}-{tag}", str(originals[0].relative_to(directory)),
                              str(alternatives[-1].relative_to(directory))])
    (directory / "pairs.json").write_text(json.dumps(pairs, indent=2) + "\n")
    return len(pairs)


def fetch(name, directory, imported):
    spec = MANIFEST[name]
    if name == "relprod":
        folder = directory / name
        if imported and (imported / name).is_dir():
            shutil.copytree(imported / name, folder, dirs_exist_ok=True)
        pairs = []
        for relation in sorted(folder.rglob("relation.bdd")):
            for state in sorted(relation.parent.glob("states*.bdd")):
                pairs.append([str(state.relative_to(folder).with_suffix("")), str(relation.relative_to(folder)),
                              str(state.relative_to(folder))])
        if not pairs:
            raise ValueError(f"Import the unpacked relation/state pairs from {spec['record']} into {folder}")
        (folder / "pairs.json").write_text(json.dumps(pairs, indent=2) + "\n")
        return {"source": spec["record"], "pairs": len(pairs)}
    if name == "mcnet":
        sources = []
        for url in spec["urls"]:
            filename = url.rsplit("/", 1)[1]
            family = filename.split("-pnml")[0]
            path = archive({"url": url, "filename": filename}, directory, imported)
            selected = []
            with tarfile.open(path) as tar:
                files = [member for member in tar if member.isfile() and member.name.endswith(".pnml")]
                if not files:
                    raise ValueError(f"No PNML files in {path.name}")
                smallest = sorted(files, key=lambda member: (member.size, member.name))[:3]
                templates = {"GPUForwardProgress": "gpufp_20_a", "SmartHome": "smhome_16",
                             "ShieldPPPs": "shield_s_ppp_010_a"}
                by_paper_id = [m for m in files if PurePosixPath(m.name).stem == templates[family]]
                members = {member.name: member for member in [*smallest, *by_paper_id]}
                for member in members.values():
                    relative = safe_path(member.name)
                    dest = directory / name / family / relative
                    write_file(tar.extractfile(member), dest)
                    selected.append(str(dest.relative_to(directory)))
            sources.append({"url": url, "sha256": digest(path), "members": selected})
        return sources
    path = archive(spec, directory, imported)
    details = {"url": spec["url"], "sha256": digest(path)}
    if name == "qbf":
        members = zip_members(path, directory / "qbf",
                              lambda p: PurePosixPath(*p.parts[2:])
                              if "QBF_instances" in p.parts and p.suffix == ".qcir" else None)
        if len(members) != 102:
            raise ValueError(f"Expected 102 Q-Sage QCIR instances, found {len(members)}")
        details["instances"] = len(members)
    elif name == "oxidd":
        cnf = zip_members(path, directory / "cnf",
                          lambda p: p.name if p.suffix == ".cnf" and
                          "CNF2BDD-Bench-filtered-p-vm-cm" in p.parts else None)
        blif = zip_members(path, directory / "picotrav",
                           lambda p: PurePosixPath(*p.parts[p.parts.index("epfl") + 1:])
                           if p.suffix == ".blif" and "epfl" in p.parts else None)
        if not cnf or not blif:
            raise ValueError("OxiDD archive lacks its documented CNF or EPFL directory")
        details.update(cnf=len(cnf), picotrav_pairs=circuit_pairs(directory / "picotrav"))
    elif name == "epfl":
        folder = directory / "picotrav"
        if (folder / "pairs.json").exists():
            raise ValueError(f"{folder} already contains pairs. Use a separate --data-dir for EPFL fallback")
        zip_members(path, folder, lambda p: PurePosixPath(*p.parts[1:]) if p.suffix == ".blif" else None)
        details["pairs"] = circuit_pairs(folder)
    elif name == "apply":
        folder = directory / "apply"
        files = zip_members(path, folder, lambda p: p if p.suffix == ".bdd" else None)
        details["diagrams"] = len(files)
        if imported and (imported / "apply/pairs.json").is_file():
            shutil.copy2(imported / "apply/pairs.json", folder / "pairs.json")
        if not (folder / "pairs.json").exists():
            print(f"Select diagram pairs using {spec['pairs']} and place pairs.json in {folder}", file=sys.stderr)
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datasets", nargs="+", choices=MANIFEST)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/local")
    parser.add_argument("--import-dir", type=Path)
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    provenance = args.data_dir / "provenance.json"
    records = json.loads(provenance.read_text()) if provenance.exists() else {}
    failed = False
    for name in dict.fromkeys(args.datasets):
        try:
            records[name] = fetch(name, args.data_dir, args.import_dir)
            print(f"{name}: ready")
        except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
    provenance.write_text(json.dumps(records, indent=2) + "\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
