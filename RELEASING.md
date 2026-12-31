# Releasing NEXORA

One version covers the backend and the frontend: [VERSION](VERSION).
`frontend/package.json` and `frontend/package-lock.json` match it, and
CI checks this on every pull request (`python scripts/release.py check`).
The API reports the version at `/api/v1/health`, in its metrics and in
every backup's manifest.

## Versions

[Semantic Versioning](https://semver.org/):

- **Patch** (1.0.1): fixes only, no migration, no new setting.
- **Minor** (1.1.0): new features. May add migrations and settings with
  safe defaults.
- **Major** (2.0.0): anything that needs an operator to act beyond a
  deploy, such as a required setting or a change to how data is kept.

## Make a release

1. **Changelog.** While working, each pull request adds its user-visible
   changes under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md).
2. **Prepare.** On a branch from `main`:
   - Set the new version in `VERSION` and run
     `npm version <X.Y.Z> --no-git-tag-version` in `frontend/`.
   - Rename `## [Unreleased]` to `## [X.Y.Z] - <today>`, add a new empty
     `## [Unreleased]` above it, and add the link at the bottom.
   - Say whether it has migrations (`**Migrations:** none`, or which):
     that decides how it is rolled back.
   - Write the version's page, `docs/releases/X.Y.Z.md`: why it exists, what
     it solves and how, and what NEXORA can do now. Copy the newest page's
     headings, and add it to the list in
     [docs/releases/README.md](docs/releases/README.md).
   - Run the evals, then write the version's record,
     `docs/releases/X.Y.Z.json`: its prompts, models, settings, packages,
     images and scores, read from the code. From the repository's root,
     with the backend's Python:

     ```sh
     (cd backend && python -m app.cli.llmops evals --out-dir eval-reports)
     python scripts/release_record.py write --evals backend/eval-reports/summary.json
     ```

     Anything changed after that needs `write` again. It refuses scores
     measured with other prompts, models or search settings, and the
     release gate compares the record with the code.
   - `python scripts/release.py check` passes. Open the pull request and
     merge it once CI is green.
3. **Tag** the merge commit on `main`:

   ```sh
   git checkout main && git pull
   git tag -a vX.Y.Z -m "NEXORA X.Y.Z"
   git push origin vX.Y.Z
   ```

The tag starts [release.yml](.github/workflows/release.yml):

1. The tag matches `VERSION`, the changelog has the version, and the
   commit is on `main`.
2. **The LLM evals must pass the release gate**
   ([backend/evaluation/release_gate.json](backend/evaluation/release_gate.json)):
   routing, retrieval and document answers, with no document leaks. They
   run on the self-hosted GPU runner (`[self-hosted, gpu]`, see
   [llm-evals.yml](.github/workflows/llm-evals.yml)). Until that runner is
   online the release waits, and nothing is published.
3. Both images are built from the tag and scanned with Trivy. A fixable
   HIGH or CRITICAL vulnerability stops the release.
4. **SBOMs** in SPDX: every package in the backend image (Debian, Python),
   the web image (Alpine, nginx), and the npm packages compiled into the
   web app. Each comes with a SHA-256 checksum.
5. The GitHub release is published, with the changelog section as its
   notes and the SBOMs attached.

If a step fails, fix it on `main` and release the next patch version.
Don't move a tag that was pushed.

## Deploy it

[deploy/README.md](deploy/README.md#deploy-a-new-version): back up, then
check out the tag and start it. The server builds the same Dockerfiles
from the same tag.

How close that build is to the release's:

- **Exact:** the base images (pinned by digest), the npm packages
  (`package-lock.json`) and the direct Python dependencies
  (`requirements.txt`).
- **Resolved again at build time:** the Python packages those depend on.
  The SBOMs describe the release build, so a server build made later may
  differ in those.

## Dependencies and security

Checked on every pull request, on `main` and weekly
([security.yml](.github/workflows/security.yml),
[codeql.yml](.github/workflows/codeql.yml)):

| Check | Fails on |
|---|---|
| gitleaks, over the whole git history | any secret ([.gitleaks.toml](.gitleaks.toml) lists the one exception) |
| pip-audit, everything installed | a vulnerability with a fixed release (unfixed ones are warnings) |
| npm audit | HIGH or CRITICAL |
| Trivy, both images (docker-ci.yml) | fixable HIGH or CRITICAL ([.trivyignore.yaml](.trivyignore.yaml): exceptions, with reasons and end dates) |
| Trivy, the Dockerfiles | MEDIUM or worse |
| CodeQL (Python, TypeScript), security-extended queries | its findings appear under Security > Code scanning |

[Dependabot](.github/dependabot.yml) opens pull requests for new versions
and security fixes: Python, npm, the Dockerfiles' base images, the
compose files' images and the GitHub Actions. It groups minor and patch
updates weekly.
