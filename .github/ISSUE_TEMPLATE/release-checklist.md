---
name: Release Checklist
about: Prepare a release (agent) and publish it (person)
title: Release vX.Y.Z
labels: ''
assignees: ''

---

- **Version:** vX.Y.Z
- **Kind:** alpha | beta | release candidate | final
- **Release branch:** main

An alpha may be tagged on `main` or a feature branch; a beta or a release
candidate on `main` only; a final release on `main`, with `stable` advanced
to it. The steps are described in RELEASING.md.

## Preparation (agent)

Assign this issue to the agent. It works through these and reports here. It
does not tag, push tags, move `stable` or publish.

- [ ] Version, kind and branch agree; the branch is up to date and CI is green
- [ ] CHANGELOG: `Unreleased` renamed to the version, merge request opened
- [ ] Unit tests, the signature check, ruff and mypy pass
- [ ] bandit and safety pass
- [ ] sdist and wheel build with the release version and pass `twine check`
        - SETUPTOOLS_SCM_PRETEND_VERSION=X.Y.Z python -m build
- [ ] Wheel installs with `[all,composer]` in a new environment and reports the version
- [ ] In that environment, the Composer builds, runs and exports a pipeline that calls an LLM (echo → llmPrompt → print), and the exported script runs with chatterlang_script
        - QT_QPA_PLATFORM=offscreen python scripts/composer_llm_check.py --model llama3.2 --source ollama --screenshot composer-check.png
- [ ] Every step of all three tutorials in docs/tutorials run in order with a real model; each served step answered a request
- [ ] Documentation examples pass with a model available
        - pytest tests/test_doc_examples.py -v
- [ ] Container image builds and its runnable unit tests pass
        - podman build --build-arg TALKPIPE_VERSION=X.Y.Z . -t talkpipe:experimental
          (without the build argument the image reports version 0.1.0)
- [ ] Report posted here, with the publication commands filled in

## Publication (person)

- [ ] Report and merge request reviewed; merge request merged
- [ ] CI green on the merge commit
- [ ] Push to GitHub and resolve any CI/CD issues
- [ ] Tag created and pushed
- [ ] Final release only: `stable` advanced to the tag
- [ ] Tag (and `stable`) pushed to GitHub
- [ ] Release created on GitHub (marked as a pre-release unless final)
- [ ] `uv tool install "talkpipe[all,composer]==X.Y.Z" [--prerelease allow]` installs the version, and the published image reports it
