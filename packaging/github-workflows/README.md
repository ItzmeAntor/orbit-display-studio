# GitHub Actions workflows (parked)

`ci.yml` (tests on Windows, macOS and Linux) and `release.yml` (builds the exe and installer for every `v*` tag) live here because GitHub only accepts workflow files from accounts whose login token has the `workflow` permission.

To turn them on:

```bash
gh auth refresh -h github.com -s workflow
git mv packaging/github-workflows/ci.yml .github/workflows/ci.yml
git mv packaging/github-workflows/release.yml .github/workflows/release.yml
git commit -m "Enable GitHub Actions" && git push
```
