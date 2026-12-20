# Runfiles grouping development registry

This repository hosts paired, immutable Bazel snapshots for producer experiments. Use rules_img in disposable tests only. These versions have no BCR release status.

## Try the synthetic initializer pair

In a scratch MODULE.bazel use

```starlark
bazel_dep(name = "rules_runfiles_group", version = "99.0.0-dev.20261220.2.9d70405")
bazel_dep(name = "rules_img", version = "99.0.0-dev.20261220.2.01ed6e1")
```

In the scratch .bazelrc use

```text
common --registry=https://malt3.github.io/registry
common --registry=https://bcr.bazel.build
```

For a frozen index, replace the first URL with `https://raw.githubusercontent.com/malt3/registry/37c1967016b60713f7d710fc36c45b26afd90cb8` for this pair or the appropriate registry commit for another pair. Check `bazel mod graph` for both versions. The image module also declares the exact matching runfiles dependency. Each version has a revision.txt with its reviewed source commit. Its source.json pins a prior archive commit by SHA and records SHA-256 integrity. The Pages index and pinned raw index use the same immutable archives.

## Publish a reviewed pair

Use a fresh, up-to-date main checkout of this repository, Git, Python 3.11+ and curl. The two source clones must contain the reviewed commits. Local changes in them are ignored. Set the registry clone's author and committer to Malte Poll and 1780588+malt3@users.noreply.github.com. Only the maintainer should publish. Inspect the source diffs before selecting the two full SHAs.

```bash
python3 publish.py --round 20261220.2 \
  --rrg /path/to/rules_runfiles_group 9d70405d5969362b6db87750c8ec9f8a12e71a5f \
  --img /path/to/rules_img 01ed6e18a420c6a8d8ce3c9b85935a27b6d79232 --publish
```

For the next round replace both SHAs and use the UTC date and a fresh positive sequence number. Omit `--publish` to validate inputs and preview versions and digests without writes. Replace it with `--verify` to fetch and compare all public bytes. An identical repeat creates no commits. A conflict with an existing version stops publication. If compression output differs across environments, use the original build environment or allocate a new round.

The publisher commits both archives first, then indexes them in a second commit. It pushes only to malt3/registry main, without force, and checks both the pinned raw index and GitHub Pages. Pages publishes from the main branch root. If deployment takes longer than the verification window, rerun with `--verify` after the build finishes. If a concurrent update prevents a push, start from a fresh clone and revalidate the sequence number. Never rewrite published history. Smoke-test from a clean Bazel consumer before sharing the pins.

## Source boundaries

RRG follows the source tree's git archive exclusions. The image export follows the released package list under img/private/release/source_files, includes nested data, and removes the development block from MODULE.bazel. Both module versions and the RRG dependency are set in the archive as well as the index.

The reviewed change is Starlark-only. tools/prebuilt_lockfile.json comes from the [6232b6a development archive](https://bazel-contrib.github.io/rules_runfiles_group/assets/rules_img/v99.0.0-dev.20261220.1.6232b6a/source.tar.gz) with SHA-256 `aca2c664281712ad658c87066d08f327063e737690425661198653aa700e5f56`. It pins seven tool binaries by OCI digest. The publisher checks the lock hash and img_tool Git tree before reusing it. For tool changes, review a newly generated published tool lock and update the two constants with it. Recheck the package list against the upstream release if packaging conventions change.
