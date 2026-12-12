# VidSnap roadmap

VidSnap turns one local video into notes you can read, edit and check against the source.

## Now

- Start with [the offline demo](README.md#30-second-demo), then use
  `vidsnap note VIDEO` for illustrated Markdown in Chinese or English.
- Keep note v1 and the existing article v1 as separate writing tasks. Both
  use the same bounded evidence pipeline. The [visual review experiment](https://github.com/PCcoding666/Vidsnap/pull/27)
  has unresolved citation, coverage and timeout issues. It stays out of the default workflow.
- Distribute the CLI from this repository. The installation guide uses a
  source checkout and works without the optional server dependencies.

## Next

Validate the note workflow with permissioned recordings in both languages.
Check whether an unfamiliar reader can follow the important steps, match each
caption to the cited frame, find the relevant moment, and correct names or
numbers before sharing. Record timeouts and incomplete runs alongside successes.
Keep recordings, run data and results private.

## Later

Consider a packaged release after clean-install checks and human review.
Revisit automated caption review only after the workflow can cover an entire
video, preserve the draft on failure and stay inside its budget.

## Non-goals

- SaaS accounts
- Hosted video library
- Arbitrary shell agent
- Unrestricted browser agent
- Plugin marketplace
- Social publishing platform
