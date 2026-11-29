# Repository instructions

## Versioning

GitHub Actions owns version bumps after a PR merges into `main`. Leave version
fields alone in skill PRs. A change to a skill bumps that skill and bumps
`dev-skills` once per PR. Adding or removing a skill bumps `dev-skills`. Set the
initial version when adding a skill.

Patch is the default. Add `bump:minor` for a backward-compatible addition or
`bump:major` for a breaking change. If both labels are present, major wins.
