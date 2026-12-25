# Local reviewer adapters

The host must have permission to run subprocesses. Resolve trusted executables on PATH or use an explicit path supplied by the user. Check versions, local help, authentication and configured model availability. Avoid printing credentials. If a flag is missing, skip the adapter instead of weakening permissions. Never install software, log in, switch accounts or change model settings on the user's behalf during a review.

## Invocation

Use argument arrays, never shell interpolation. Below, `prompt` is the complete plain-text prompt and `result_path` is a unique file in the private working directory. Examples are pseudocode for the host, not shell commands.

| Reviewer | Argument array | Input and result |
| --- | --- | --- |
| Claude Code | `["claude", "-p", "--tools", "", "--no-session-persistence", prompt]` | Read final text from stdout. |
| Codex | `["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only", "-o", result_path, "-"]` | Write prompt to stdin, close it and read only the final result file. |
| Antigravity CLI | `["agy", "--sandbox", "--disable-slash-commands", "-p", prompt]` | Read final text from stdout. |

Launch Claude Code directly as a separate CLI, including from Orca. Do not create a nested host session. For that child only, omit inherited host session markers (`ORCA_*`, `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`) from the environment copy. Preserve required authentication and security controls. Never bypass a host prohibition on child execution.

Use a fresh private empty temporary directory for every invocation, outside any project. Keep permissions restrictive. Do not automatically approve tools, give access to project data or forward host secrets. A sandbox may still permit reads, network access or configured integrations. CLI arguments may be visible to other local processes. Only use non-sensitive, approved inputs. If you cannot limit access appropriately, skip the adapter.

Default to 300 seconds per process. Stop timed-out children. Retry a transient failure at most once within the user's budget. Never automatically retry a permission denial. Nonzero exit, missing output, login prompts, refusals, diagnostic text or an irrelevant answer do not count. Report the failure without logs or sensitive details. Clean up only temporary files created for this run.

## Other clients

To add a reviewer, verify a non-interactive invocation, safe input channel, restricted tool access, response extraction, model identity and timeout behavior on synthetic data. A GUI or a skill directory alone does not establish reviewer support. A client may still chair a review if it can load this skill and run the other CLIs.
