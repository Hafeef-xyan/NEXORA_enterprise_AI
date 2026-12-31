# NEXORA version history

One page per version: why it was made, what problem it solved, how, and
what NEXORA can do now.

| Version | Date | In one line |
|---|---|---|
| [1.1.0](1.1.0.md) | 2026-12-31 | Runs without a graphics card, and records staff changes and sales |
| [1.0.0](1.0.0.md) | 2026-12-23 | The first production version: an AI assistant for a company's ERP |

## Where to find what

| Question | Look in |
|---|---|
| Why does this version exist, and what can it do? | The version's page here |
| What was it made of: models, prompts, settings, test scores? | The page, and the full record beside it (`1.1.0.json`) |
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
4. **What it is made of**: the models, prompts, settings and main parts.
5. **Updating**: database changes, new settings, what to watch.
6. **How it was checked**, with what was *not* checked.
7. **Known limits**.

Take part 4 and the scores from the version's record, `X.Y.Z.json`. A
script writes it from the code
([release_record.py](../../scripts/release_record.py)), so it holds what
the version really uses, not what someone remembers.
`python scripts/release.py check` fails without the page, part 4, or a
record with passed tests.

## Which version wrote an answer?

From 1.1.0, NEXORA saves this with every answer: its own version, the
prompts, the models chosen, the models that really replied (a backup may
have stepped in), the document search and the settings. An administrator
sees the main ones on the **Feedback** screen, for rated answers. Answers
from before 1.1.0 have only the prompts and the models chosen.

Write in plain words. Don't change a page after its release, except to
correct a mistake.
