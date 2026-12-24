# Releasing TalkPipe

There is no version string to bump. The package version is derived from the
git tag by `setuptools_scm`, so a release is a tag plus a published release
that triggers the publish workflow.

## Who does what

A release has two halves. **Preparation** is everything that can be checked
before a tag exists, and an agent can do all of it. **Publication** is the
tag, the pushes and the GitHub release, and a person does it. In a regular
release the agent never creates or pushes a tag, never pushes to `stable`,
never pushes to the GitHub mirror and never publishes a release. The one
exception is the [security hotfix](#security-hotfix-releases).

A release is driven by a release issue, opened from the *Release Checklist*
template. Assigning it to the agent starts the preparation; the agent's
report on the issue hands the publication over. A person may of course do
the preparation too: the steps are the same.

## Tag conventions

Tags are PEP 440 versions with a `v` prefix. The kind of release decides
where it may be tagged:

| Kind              | Tag         | Example    | Tagged on                      | `stable`          |
|-------------------|-------------|------------|--------------------------------|-------------------|
| Alpha             | `vX.Y.ZaN`  | `v1.5.0a1` | `main` or a feature branch     | does not move     |
| Beta              | `vX.Y.ZbN`  | `v1.0.0b2` | `main` only                    | does not move     |
| Release candidate | `vX.Y.ZrcN` | `v1.0.0rc1`| `main` only                    | does not move     |
| Final             | `vX.Y.Z`    | `v1.0.0`   | `main`, then `stable` advanced | moves to the tag  |

- An alpha of work that has not reached `main` yet, such as a long-running
  feature branch, is tagged on that branch, with the next minor version.
  Everything below applies with that branch in place of `main`.
- A beta or a release candidate says the work is on `main`. Work that is
  still on a branch can only be an alpha.
- A final release and `stable` always agree: `stable`, the repository's
  default branch, is advanced to the tag in the same sitting, and a final
  tag that `stable` does not point at is an unfinished release.

Do not use other spellings (`v1.0.0-beta.1`, `v1.0.0.b1`) — they exist in old
history and only made version sorting harder. Semantic versioning rules
(what may change in a PATCH / MINOR / MAJOR) are in
`docs/contributing/developer-handbook.md`.

## Preparation (agent)

The work happens on a topic branch `chore/release-X.Y.Z` off the release
branch (the branch named in the release issue), with a merge request back
into it. A step that fails stops the release: report it on the issue rather
than working around it. A fix to the code goes through a merge request of
its own, and the preparation starts again afterwards.

1. **Check the request.** The version is a valid tag of the stated kind and
   higher than the last tag on that line, and the kind is allowed on the
   release branch (table above). The release branch is up to date, its
   working tree is clean, and its latest CI run is green. A feature branch
   only gets push runs when it is listed under `on.push.branches` in the
   workflow; when it is not, say so on the issue and carry on with the
   checks below. Whether to add the branch to the workflow is the person's
   choice, not the agent's.
2. **Changelog.** Rename the `## Unreleased` section in `CHANGELOG.md` to
   `## X.Y.Z (YYYY-MM-DD)` and add a fresh empty `## Unreleased` above it.
   This is the only change in the merge request, unless a later step turns
   up an error in the documentation.
3. **Tests and the code-quality gate.** `pytest`, then
   `TALKPIPE_CHECK_SIGNATURES=1 pytest`, `ruff check .`,
   `ruff format --check .` and `mypy`.
4. **Security.** `bandit` and `safety`, run the way the `security-scan` job
   runs them.
5. **Build.** The tag does not exist yet, so give the build the version:

   ```bash
   SETUPTOOLS_SCM_PRETEND_VERSION=X.Y.Z python -m build
   twine check dist/*
   ```

6. **Fresh install.** Install the built wheel with its `all` and `composer`
   extras in a new environment and check that `talkpipe.__version__` is `X.Y.Z`. Steps 7 to
   9 run in this environment, against the wheel and not the checkout.
7. **Try the Composer with a model.** The check builds a pipeline that calls
   an LLM (`echo` → `llmPrompt` → `print`) through the Composer's own window
   and API, runs it, exports the ChatterLang script and runs that with
   `chatterlang_script`:

   ```bash
   QT_QPA_PLATFORM=offscreen python scripts/composer_llm_check.py \
       --model llama3.2 --source ollama --screenshot composer-check.png
   ```

   It exits 0 when both the Composer's run and the exported script
   answered; look at the screenshot as well.
8. **Work through every tutorial.** All three tutorials under
   `docs/tutorials`, every step of each, in order, with a real model:
   nothing is skipped and nothing is sampled. Tutorial 1's Step 1 is run
   too, although a generated `stories.json` is committed; restore the
   committed file afterwards. Follow each tutorial's README and run its
   `Step_N_*.sh` scripts:
   - a step that runs `chatterlang_script` must exit 0 and leave the output
     its README describes (the stories file, the index, the vector
     database);
   - a step that runs `chatterlang_serve` is started, sent a request on `POST /process` that
     matches its form fields (the README's example where it gives one),
     checked for an answer that fits
     the question (search results that match the query, a summary or report
     on the topic asked for), and stopped.

   The offline tests in `tests/test_tutorial_scripts.py` only prove the
   scripts compile; they do not replace this step. Remove what the steps
   created before finishing.
9. **Documentation examples.** `pytest tests/test_doc_examples.py -v` with
   a model available, so the examples marked `requires_ollama` run rather
   than being skipped.
10. **Container.** Build the image and run the unit tests that can run
    inside it. Without the build argument the image reports version 0.1.0:

    ```bash
    podman build --build-arg TALKPIPE_VERSION=X.Y.Z . -t talkpipe:experimental
    ```

11. **Report.** Push the merge request and post one comment on the release
    issue: the result of each step with its evidence (commands, counts, the
    Composer screenshot, each tutorial step and what it answered), anything
    that could not be run and why, the merge request link, and the
    publication commands below with the version and branch filled in.

## Publication (person)

1. **Review** the report and the merge request, and merge it. A pre-release
   whose headline is the Composer gets a hand-built check as well as the
   script: start `chatterlang_composer`, drag `echo` onto the canvas with a
   prompt as `data`, add `llmPrompt` (set `model` and `source`, or the
   defaults in Edit ▸ Settings) and `print`, press **Run**, then **Export**
   the script and run it with `chatterlang_script`.
2. **Wait for CI** on the merge commit to pass.
3. **Push to GitHub and resolve any CI/CD issues.** Push the release
   branch to the GitHub mirror and wait for CI there; it runs jobs the
   self-hosted server skips (CodeQL, the container build). A fix goes
   through a merge request like any other change, and steps 2 and 3 repeat
   on the new commit, so the tag lands on a commit that passes on both
   hosts.
4. **Tag** the merge commit on the release branch and push the tag:

   ```bash
   git checkout main && git pull
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin vX.Y.Z
   ```

5. **Advance `stable`**, for a final release only:

   ```bash
   git push origin vX.Y.Z^{commit}:stable
   ```

6. **Push the tag to the GitHub mirror** and, for a final release,
   `stable`.
7. **Publish a release** for the tag on the GitHub mirror (*Releases →
   Draft a new release*). The CI workflow's `release: published` trigger
   runs `build-container`, which builds and pushes the `linux/amd64` and
   `linux/arm64` images to ghcr.io, and then `publish-package`, which builds
   the sdist and wheel, `twine check`s them, and uploads to PyPI with the
   `PYPI_API_TOKEN` repository secret. `publish-package` depends on
   `build-container`, so the package is uploaded only after both images
   are published; if the container build fails, nothing reaches PyPI. Mark
   alphas, betas and release candidates as pre-releases. Watch the run
   finish.
   **Only the GitHub release publishes to PyPI.** A release created on Gitea
   (*Releases → New Release*) is a record only: the container job does not
   run there, so `publish-package` is skipped with it. `publish-package`
   also ignores any tag that does not start with `v`, so a stray publish
   cannot upload to PyPI.
8. **Verify** with a fresh install:
   `uv tool install "talkpipe[all,composer]==X.Y.Z"`, adding `--prerelease allow`
   for an alpha, beta or release candidate. `uv tool list` should then show
   `talkpipe vX.Y.Z`. The
   container build receives the same version as a build argument, so the
   published image should report it too:
   `podman run --rm ghcr.io/sandialabs/talkpipe:X.Y.Z python3 -c "import talkpipe; print(talkpipe.__version__)"`.
9. **Close** the release issue.

Nothing is bumped afterwards; the next commit on `main` reports itself as
`X.Y.(Z+1).devN` automatically.

## Security hotfix releases

Everything above describes a **regular release**: it is cut from `main`
(or, for an alpha, a feature branch) and **a person reviews it**. An agent
prepares it, but a person reads the result and does the tagging, pushing
and publishing. That holds for every release except the one kind described
here.

A **security hotfix** may be carried out by an agent from start to finish,
tagging, pushing and publishing included, without review, and only when all
of this is true:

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
3. **Checks.** Every preparation step above still applies, on that branch.
   Two more: every version the lock moves to must have been on PyPI for at
   least three days, and the suite packages that depend on this one (see *Downstream*) must still
   install together with it, in their released versions.
4. **CI.** The branch's final commit must pass on Gitea **and** on GitHub
   before `stable` moves. A merge request into `stable` starts no run; the
   evidence is the push run of the `chore/**` branch.
5. **Merge, tag, publish.** Only then is `stable` advanced, to the same
   commit on both hosts. The tag goes on that commit on `stable` rather than
   on `main`, and the GitHub release is published as in publication step 7.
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
