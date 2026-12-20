#!/usr/bin/env python3
"""Publish one reviewed development pair to malt3/registry. Default is read-only."""
import argparse
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import time

REMOTE = "https://github.com/malt3/registry.git"
RAW = "https://raw.githubusercontent.com/malt3/registry"
PAGES = "https://malt3.github.io/registry"
ROOT = Path(__file__).resolve().parent
RRG, IMG = "rules_runfiles_group", "rules_img"
# Reviewed prebuilt tool inputs. A change to img_tool requires a new lock and review.
TOOL_TREE = "8068cbac8879d0d3e76b1b117f68b0b923d6bbc5"
LOCK_SHA256 = "9c5dae3f22776655a88f20db9077d8f7e78523125b1bcf471393f60ab98f99fa"


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def git(*args, repo=ROOT):
    return subprocess.check_output(["git", "-C", repo, *args]).decode().strip()


def encode(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def sri(data):
    return "sha256-" + base64.b64encode(hashlib.sha256(data).digest()).decode()


def sources(repo, sha, name, version, rrg_version):
    check(re.fullmatch("[a-f0-9]{40}", sha), "Expected full reviewed SHA")
    check(git("rev-parse", sha+"^{commit}", repo=repo) == sha, "Expected commit")
    args = ["git", "-C", repo, "archive", "--format=tar", sha]
    if name == IMG:
        args.extend(["BUILD.bazel", "LICENSE", "MODULE.bazel", "img"])
    files = {}
    with tarfile.open(fileobj=io.BytesIO(subprocess.check_output(args))) as src:
        for m in src:
            if m.isdir():
                continue
            check(m.isfile() and not m.name.startswith("/") and ".." not in m.name.split("/"),
                  "Unexpected archive entry " + m.name)
            files[m.name] = (src.extractfile(m).read(), m.mode & 0o111)
    module = files["MODULE.bazel"][0].decode()
    header = '    name = "' + name + '",\n'
    check(module.count(header) == 1, "Unexpected module name")
    if name == IMG:
        check(git("rev-parse", sha+":img_tool", repo=repo) == TOOL_TREE, "Review tool lock first")
        lock = (ROOT / "tools/prebuilt_lockfile.json").read_bytes()
        check(hashlib.sha256(lock).hexdigest() == LOCK_SHA256, "Unexpected tool lock")
        # Release filegroups contain the package's files, stopping at subpackages.
        spec = files["img/private/release/source_files/BUILD.bazel"][0].decode()
        included = set(re.findall(r'"//([^"]*):all_files"', spec))
        packages = {PurePosixPath(p).parent for p in files if p.endswith("/BUILD.bazel")}
        for path in list(files):
            if path.startswith("img/"):
                owner = next(p for p in PurePosixPath(path).parents if p in packages)
                if str(owner) not in included:
                    del files[path]
        check("img/image.bzl" in files and "img/private/common/runfiles.bzl" in files, "Missing sources")
        files["prebuilt_lockfile.json"] = (lock, 0)
        module = module.split("### REMOVE_BEFORE_RELEASE_START")[0].rstrip() + "\n"
        module, n = re.subn(r'(bazel_dep\(name = "rules_runfiles_group", version = ")[^"]+"',
                            lambda m: m[1] + rrg_version + '"', module)
        check(n == 1, "Expected exactly one RRG dependency")
    module = re.sub(r'^    version = "[^"]+",\n', '', module, count=1, flags=re.M)
    module = module.replace(header, header + f'    version = "{version}",\n').encode()
    files["MODULE.bazel"] = (module, 0)
    prefix = f"{name}-{version}"
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for path, (data, executable) in sorted(files.items()):
            info = tarfile.TarInfo(prefix + "/" + path)
            info.size, info.mode = len(data), 0o755 if executable else 0o644
            tar.addfile(info, io.BytesIO(data))
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", compresslevel=9, mtime=0) as stream:
        stream.write(out.getvalue())
    return module, prefix, compressed.getvalue()


def commit(changes, message):
    if not changes:
        return
    for path, data in changes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    git("add", "--", *changes)
    git("commit", "-m", message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rrg", nargs=2, required=True, metavar=("REPO", "SHA"))
    parser.add_argument("--img", nargs=2, required=True, metavar=("REPO", "SHA"))
    parser.add_argument("--round", required=True, help="UTC YYYYMMDD.SEQUENCE")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--publish", action="store_true")
    group.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    check(re.fullmatch(r"\d{8}\.[1-9]\d*", args.round), "Invalid round")
    check(not git("status", "--porcelain"), "Use a clean registry clone")
    check(git("branch", "--show-current") == "main", "Use registry main")
    if args.publish:
        check(git("remote", "get-url", "--push", "--all", "origin") == REMOTE, "Wrong remote")
        for role in ("AUTHOR", "COMMITTER"):
            check("<1780588+malt3@users.noreply.github.com>" in git("var", "GIT_"+role+"_IDENT"),
                  "Configure the registry clone's GitHub noreply identity")
    inputs = {RRG: args.rrg, IMG: args.img}
    versions = {n: f"99.0.0-dev.{args.round}.{sha[:7]}" for n, (_, sha) in inputs.items()}
    archives, index, verify, pending = {}, {}, {}, []
    for name, (repo, sha) in inputs.items():
        v = versions[name]
        module, prefix, data = sources(repo, sha, name, v, versions[RRG])
        path = ROOT / "archives" / (prefix + ".tar.gz")
        directory = ROOT / "modules" / name
        entry = directory / v
        metadata = directory / "metadata.json"
        meta = json.loads(metadata.read_bytes()) if metadata.exists() else {
            "homepage": "https://github.com/bazel-contrib/" + name,
            "maintainers": [{"name": "Malte Poll", "github": "malt3", "github_user_id": 1780588,
                             "email": "1780588+malt3@users.noreply.github.com"}],
            "repository": ["github:bazel-contrib/" + name], "versions": [], "yanked_versions": {}}
        print(name, v, sri(data), flush=True)
        if path.exists():
            check(path.read_bytes() == data, "Immutable archive mismatch: " + v)
        else:
            archives[path] = data
        if v in meta["versions"] or entry.exists():
            check(path.exists() and v in meta["versions"] and entry.is_dir(), "Incomplete version")
            check((entry/"MODULE.bazel").read_bytes() == module, "Immutable MODULE mismatch")
            check((entry/"revision.txt").read_text() == sha+"\n", "Immutable revision mismatch")
        else:
            check(not args.verify, "Missing version " + v)
            meta["versions"].append(v)
            index[metadata] = encode(meta)
            index[entry/"MODULE.bazel"] = module
            index[entry/"revision.txt"] = (sha+"\n").encode()
        pending.append((path, entry, metadata, prefix, data))
    if args.publish:
        commit(archives, "Store reviewed source archives for " + args.round)
    for path, entry, metadata, prefix, data in pending:
        if not path.exists():
            continue  # local preview
        archive_commit = git("log", "-1", "--format=%H", "--", path)
        check(len(archive_commit) == 40, "Uncommitted archive")
        url = f"{RAW}/{archive_commit}/{path.relative_to(ROOT)}"
        source = encode({"url": url, "integrity": sri(data), "strip_prefix": prefix})
        if entry.exists():
            check((entry/"source.json").read_bytes() == source, "Immutable source mismatch")
        else:
            index[entry/"source.json"] = source
        verify[url] = data
    if args.publish:
        commit(index, "Index reviewed runfiles pair " + args.round)
        git("push", REMOTE, "HEAD:refs/heads/main")
    if args.verify or args.publish:
        registry = RAW + "/" + git("rev-parse", "HEAD")
        files = [ROOT / "bazel_registry.json"]
        for _, entry, metadata, _, _ in pending:
            files.extend([entry/"MODULE.bazel", entry/"source.json", entry/"revision.txt", metadata])
        for base in (registry, PAGES):
            for f in files:
                verify[base + "/" + str(f.relative_to(ROOT))] = f.read_bytes()
        # Pages builds asynchronously. A CDN may serve old metadata with HTTP 200.
        deadline = time.monotonic() + 150
        for url, data in verify.items():
            while True:
                got = subprocess.run(["curl", "-q", "-fsSL", "--max-time", "45", url],
                                     stdout=subprocess.PIPE)
                if got.returncode == 0 and got.stdout == data:
                    break
                check(time.monotonic() < deadline, "Check public bytes or retry --verify: " + url)
                time.sleep(8)
        print("Verified", PAGES, "and", registry)
    elif not archives and not index:
        print("Already indexed, identical bytes")


if __name__ == "__main__":
    main()
