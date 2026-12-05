---
name: Release Checklist
about: Steps for doing a new release
title: Release vX.Y.Z
labels: ''
assignees: ''

---

- [ ] Update CHANGELOG
- [ ] Commit all changes
- [ ] Ensure unit tests pass in live environment
- [ ] Merge into master
- [ ] Run bandit and safety
- [ ] Build docker images and make sure runnable unit tests pass
        - podman build --build-arg TALKPIPE_VERSION=X.Y.Z . -t talkpipe:experimental
          (without the build argument the image reports version 0.1.0)
- [ ] Tag repository
- [ ] Build whl files
- [ ] Install whl file with `[all]` in new environment; in chatterlang_composer build a pipeline that calls an LLM (echo → llmPrompt → print), Run it, Export the script and run it with chatterlang_script
        - headless: QT_QPA_PLATFORM=offscreen python scripts/composer_llm_check.py --model llama3.2 --source ollama --screenshot composer-check.png
- [ ] Run examples in the tutorials
- [ ] Push code to repo
- [ ] Make sure everything passes on github
- [ ] Push tags to repo
- [ ] Create a release on github
