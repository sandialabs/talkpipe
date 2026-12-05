# Releasing TalkPipe

There is no version string to bump. The package version is derived from the
git tag by `setuptools_scm`, so a release is a tag plus a published release
that triggers the publish workflow.

## Tag conventions

Tags are PEP 440 versions with a `v` prefix, on `main`:

| Kind        | Tag          | Example      |
|-------------|--------------|--------------|
| Final       | `vX.Y.Z`     | `v1.0.0`     |
| Alpha       | `vX.Y.ZaN`   | `v1.5.0a1`   |
| Beta        | `vX.Y.ZbN`   | `v1.0.0b2`   |
| Release candidate | `vX.Y.ZrcN` | `v1.0.0rc1` |

A pre-release (alpha, beta, release candidate) of work that has not reached
`main` yet, such as a long-running feature branch, is tagged on that
branch instead, with the next minor version: everything below applies with
that branch in place of `main`, and `stable` does not move.

Do not use other spellings (`v1.0.0-beta.1`, `v1.0.0.b1`) — they exist in old
history and only made version sorting harder. Semantic versioning rules
(what may change in a PATCH / MINOR / MAJOR) are in
`docs/contributing/developer-handbook.md`.

## Steps

1. **Check the tree.** `main` is up to date, CI is green on it, and the
   working tree is clean.
2. **Changelog.** Rename the `## Unreleased` section in `CHANGELOG.md` to
   `## X.Y.Z (YYYY-MM-DD)` and add a fresh empty `## Unreleased` above it.
   Land that through the normal branch → merge request flow.
3. **Try the Composer with a model.** Install the built wheel with its
   `all` extra in a fresh environment, start `chatterlang_composer`, and
   build a pipeline by hand that calls an LLM: drag `echo` onto the canvas
   and give it a prompt as `data`, add `llmPrompt` after it (set `model` and
   `source`, or the defaults in Edit ▸ Settings) and `print` after that.
   Press **Run** and check the model's answer appears under Output. Then
   **Export** the ChatterLang script and run it with `chatterlang_script`:
   it must print an answer too. Without a display (or when an agent does
   the release run), the same steps are scripted, through the Composer's own
   window and API, offscreen:

   ```bash
   QT_QPA_PLATFORM=offscreen python scripts/composer_llm_check.py \
       --model llama3.2 --source ollama --screenshot composer-check.png
   ```

   It exits 0 when both the Composer's run and the exported script
   answered; look at the screenshot as well. A pre-release whose headline is
   the Composer gets the hand-built check too, not only the script.
4. **Tag** the merge commit on `main` and push the tag:

   ```bash
   git checkout main && git pull
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin vX.Y.Z
   ```

   Then advance `stable`, the repository's default branch, to the release.
   `stable` only ever points at a full release, so skip this for betas and
   release candidates:

   ```bash
   git push origin vX.Y.Z^{commit}:stable
   ```

5. **Publish a release** for the tag on the GitHub mirror (*Releases →
   Draft a new release*). The CI workflow's `release: published` trigger
   runs `build-container`, which builds and pushes the `linux/amd64` and
   `linux/arm64` images to ghcr.io, and then `publish-package`, which builds
   the sdist and wheel, `twine check`s them, and uploads to PyPI with the
   `PYPI_API_TOKEN` repository secret. `publish-package` depends on
   `build-container`, so the package is uploaded only after both images
   are published; if the container build fails, nothing reaches PyPI. Mark
   betas and release candidates as pre-releases. Watch the run finish.
   **Only the GitHub release publishes to PyPI.** A release created on Gitea
   (*Releases → New Release*) is a record only: the container job does not
   run there, so `publish-package` is skipped with it. `publish-package`
   also ignores any tag that does not start with `v`, so a stray publish
   cannot upload to PyPI.
6. **Verify** with a fresh environment: `pip install talkpipe==X.Y.Z`,
   `python -c "import talkpipe; print(talkpipe.__version__)"`. The
   container build receives the same version as a build argument, so the
   published image should report it too:
   `podman run --rm ghcr.io/sandialabs/talkpipe:X.Y.Z python3 -c "import talkpipe; print(talkpipe.__version__)"`.

Nothing is bumped afterwards; the next commit on `main` reports itself as
`X.Y.(Z+1).devN` automatically.

## Security hotfix releases

Everything above describes a **regular release**: it is cut from `main`
and **a person reviews it**. An agent may prepare one (the changelog, the
merge request, the test runs), but a person reads the result and decides to
tag and publish it. That holds for every release except the one kind
described here.

A **security hotfix** may be carried out by an agent from start to finish,
without review, and only when all of this is true:

- its purpose is to clear the security advisories GitHub reports against
  `stable` (Dependabot alerts);
- every one of them is cleared by raising a dependency's lower bound in
  `pyproject.toml` and re-locking `uv.lock`, with no change under `src/`;
- beyond the floors it contains at most corrections to documentation and
  to code snippets, examples or tutorials that the upgrade made inaccurate.

Anything else is not a hotfix: a change to the source, a new feature, an
advisory with no patched version, a code-scanning or container-scan finding,
a floor that another dependency's cap forbids. That work goes through
`main` as a regular release, with human review. This autonomous procedure
never applies to a regular release.

A hotfix differs from the steps above in these points and no others:

1. **Branch.** It branches off `stable`, not `main`, as
   `chore/security-floors-YYYYMMDD`: the last release plus the floors, and
   nothing from development.
2. **Version.** The next PATCH after the release `stable` points at.
3. **Checks.** Every step above that comes before tagging still applies, on
   that branch: the changelog and the tests. Two more: every version the
   lock moves to must have been on PyPI for at least three days, and the
   suite packages that depend on this one (see *Downstream*) must still
   install together with it, in their released versions.
4. **CI.** The branch's final commit must pass on Gitea **and** on GitHub
   before `stable` moves. A merge request into `stable` starts no run; the
   evidence is the push run of the `chore/**` branch.
5. **Merge, tag, publish.** Only then is `stable` advanced, to the same
   commit on both hosts. The tag goes on that commit on `stable` rather than
   on `main`, and the GitHub release is published as in step 5.
6. **Afterwards**, as part of the same hotfix, the agent merges `stable`
   back into `main` through a merge request on Gitea, so `main` carries
   the tag and the floors. When CI passes on the merged `main` there, it
   pushes `main` to GitHub and checks CI there as well. It stops for a
   person if the merge conflicts anywhere other than the changelog, the
   lock file or a dependency floor, if GitHub's `main` holds commits that
   Gitea's does not, or if CI fails.

The agent stops and hands the release to a person as soon as one of the
conditions fails, CI fails for a reason that is not an infrastructure fault,
or the testing turns up anything beyond the corrections named above.

## Downstream

The consumers in this suite pin a floor on talkpipe (`talkpipe_vault`,
`talkpipe-agents`, `talkpipe-writing-assistant`, `local-m2v`).
When a release adds API they rely on, or when the major version changes,
raise their floors in a follow-up merge request in each repo.
