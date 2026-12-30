# NEXORA version history

One page per version: why it was made, what problem it solved, how, and
what NEXORA can do now.

| Version | Date | In one line |
|---|---|---|
| [1.1.0](1.1.0.md) | 2026-12-30 | Runs without a graphics card, and records staff changes and sales |
| [1.0.0](1.0.0.md) | 2026-12-23 | The first production version: an AI assistant for a company's ERP |

## Where to find what

| Question | Look in |
|---|---|
| Why does this version exist, and what can it do? | The version's page here |
| What exactly changed? | [CHANGELOG.md](../../CHANGELOG.md) |
| How is a version made? | [RELEASING.md](../../RELEASING.md) |
| How do I install or update it? | [deploy/README.md](../../deploy/README.md) |

## What the numbers mean

NEXORA follows [Semantic Versioning](https://semver.org/). In `1.2.3`:

- **1** goes up when whoever runs NEXORA must do extra work to update.
- **2** goes up for new features.
- **3** goes up when only bugs are fixed.

## Writing the page for a new version

Copy the newest page and keep its headings:

1. **Why this version**: what was wrong or missing, for whom.
2. **What it solves**: each problem, and how it was solved.
3. **What NEXORA can do now**: the whole product, not only what is new.
4. **Updating**: database changes, new settings, what to watch.
5. **How it was checked**, with what was *not* checked.
6. **Known limits**.

Write in plain words. Don't change a page after its release, except to
correct a mistake.
