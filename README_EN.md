# Shuge’s Everyday AI Toolbox

[中文](README.md) · [MIT](LICENSE)

I’m Shuteng. These are skills I use at work. You can install each one independently.

| Skill | What it does | Guide |
| --- | --- | --- |
| [会有下文（Meeting Pro）](skills/meeting-pro/) | Checks meeting notes against transcripts, separates requests from commitments and applies preferences you approve. | [Setup in Chinese](skills/meeting-pro/README.md) |
| [AI 议会（Council）](skills/council/SKILL.md) | Runs independent model reviews and a second round of critique. | [Adapters](skills/council/references/adapters.md) |
| [收藏有用（Douyin Wiki）](skills/douyin-wiki/) | Builds a local wiki from selected Douyin videos, updating topics and insights with timestamped evidence. | [Setup and demo in Chinese](skills/douyin-wiki/README.md) |

## 会有下文（Meeting Pro） · Meeting minutes

Copy the entire `skills/meeting-pro` folder into your client’s skills directory and start a new chat. Provide a transcript and optionally a summary to check. Local personalization is optional and needs Python 3.9+ and file access. Only share materials you have permission to use.

## AI 议会（Council） · Multi-model review

**When every model agrees, ask what could make them all wrong.**

Council is an Agent Skill for decision reviews. Your current assistant records its provisional recommendation. Other models answer independently, then critique the positions with attribution removed. The chair checks the evidence and reports dissent and the conditions that would change the recommendation.

## Try this example

> Run a council. I have two weeks and a budget of 800 to maximize attendance. Venue A costs 600, with 100 expected registrations and a 60% show rate. Venue B costs 750, with 80 registrations expected and an 85% show rate. Other costs are unknown. Which should I pick, and what should I verify first?

In a manual two-round CLI test on this fictional case, all three reviewers initially favored B. Expected attendance was 68 versus 60, but B left only 50 for other costs.

In round two, two reviewers challenged the registration forecast. At 70 registrations B would average just 59.5 attendees. Another flagged venue availability. Check dates and total costs first. If both options are feasible and the other estimates hold, **B needs at least 71 registrations** to beat A. Results will vary.

## Install AI 议会（Council）

Use a host that loads skills and can run local commands. You need at least one signed-in non-interactive reviewer from a different model family. For example, Codex can chair with Claude Code as the only external reviewer.

[Download the ZIP](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip) or clone the repository.

```sh
git clone https://github.com/terrence741-cell/shuteng-skills.git
cd shuteng-skills
```

Review the files. Copy the entire `skills/council` directory including `references` into the host's skill directory. Back up any existing version first. On macOS or Linux, choose one example below. Each skips existing paths.

```sh
# Codex
mkdir -p ~/.agents/skills && [ ! -e ~/.agents/skills/council ] && [ ! -L ~/.agents/skills/council ] && cp -R skills/council ~/.agents/skills/

# Claude Code
mkdir -p ~/.claude/skills && [ ! -e ~/.claude/skills/council ] && [ ! -L ~/.claude/skills/council ] && cp -R skills/council ~/.claude/skills/
```

For Hermes use the active profile's skills directory. For other hosts follow their import instructions. Reviewers do not need this skill installed. Open a new session and ask the host to confirm it sees Council without running it. Then try the example.

## Before you run it

- The host executes the workflow. No server or credential manager is included. A chat without local command access cannot run these adapters.
- Tested the CLI calls on macOS with Claude Code 2.1.354, Codex CLI 0.180.0 and Antigravity CLI 1.6.4. Account entitlements and versions matter. WorkBuddy is untested. See [adapter notes](skills/council/references/adapters.md).
- Two external reviewers usually mean four extra calls plus the host and any retries. Check your provider terms, quotas and costs.
- Every provider sees the brief. Round two shares de-attributed answers across providers. This does not guarantee anonymity. Local process arguments may expose prompts. Remove confidential details and use only approved material.
- Check the participation line for shared models, timeouts, failed calls and incomplete rounds. Verify key facts independently.

[Open an issue](https://github.com/terrence741-cell/shuteng-skills/issues) with your client, version and a sanitized example. Do not post raw logs or credentials.

Inspired by [Andrej Karpathy's LLM Council](https://github.com/karpathy/llm-council). This workflow uses the current assistant as chair and asks reviewers for counterexamples and decision thresholds.
