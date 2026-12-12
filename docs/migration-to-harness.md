# Moving from the old web app to VidSnap

The current workflow starts in a terminal. Install from the [source checkout](../README.md#30-second-demo),
then run `vidsnap demo` or `vidsnap note "lesson.mp4"`. Keep the generated
`notes.md` and `images/` together. Existing web projects and account history
are outside this CLI. It does not import, edit or delete them.

| Old workflow | Local equivalent |
| --- | --- |
| Upload video | Pass one local path to `vidsnap note` |
| View a finished job | Open the printed Markdown path |
| Check processing history | Run `vidsnap runs list` for the selected local runs root |
| Inspect what happened | Export the printed run directory with `vidsnap trace export` |

The optional API processes one analysis at a time per request and removes its
temporary bundle at completion. It keeps no shared history. For credential
names and what leaves the machine, read [Keys by command](providers.md#keys-by-command).

## Current guarantees

- Plugin trust boundary: only allow-listed, dependency-checked plugins run, and runs can never mutate them.
- The Agentic policy is a true iterative loop: the model chooses only allowed tools and receives tool results; budgets and verifier gates still bound every run.
- Fixed remains the default policy and keeps transcribe_audio before sample_evidence (ASR before visual evidence).
- `vidsnap trace export <run-dir> -o out.html` renders one run offline; legacy result directories are summary-only and are never reconstructed.
- Infrastructure validation is not evidence that Harness beats Direct; that question requires actual benchmark evidence.
- These pages make no live result claims.
