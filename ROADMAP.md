# VidSnap roadmap

Help an author or an agent check each instruction against a screen recording.

## Now

- [Generate a walkthrough](README.md#quick-start) and inspect the disagreement
  between the guide and the screen. Find a label or align an entire checklist.
- Use [local tools](docs/screen-evidence.md) from the CLI, Python or MCP.
  Keep the [video note workflow](README.md#video-notes) available separately.
- Keep evidence local. Show missing or changing readings and cite sampled frames.

## Next

Collect text-only examples of incorrect screen readings and missing steps.
Evaluate the fraction of all requested steps with a correct image, false
matches and editing time at a fixed frame budget. Keep recordings and results
private. See [contribution ideas](docs/good-first-issues.md).

## Later

Use observed failures to prioritize better selection of brief states, field
and value pairing, or visual review. The [earlier article experiment](https://github.com/PCcoding666/Vidsnap/pull/27)
stays separate until its coverage and timeout issues are resolved.

## Non-goals

- SaaS accounts
- Hosted video library
- Arbitrary shell agent
- Unrestricted browser agent
- Plugin marketplace
- Social publishing platform
