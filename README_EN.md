# Shuge’s Everyday AI Toolbox

[中文](README.md) · [Download the toolbox ZIP](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip) · [MIT license](LICENSE)

I’m Shuteng Chen. These are AI skills I use in my own work. Each installs independently, so you can start with the one you need today.

| What do you want to do? | Pick a skill | What you get |
| --- | --- | --- |
| Find a useful line in a video you saved on Douyin | [Douyin Wiki](skills/douyin-wiki/README.md) | A local knowledge map with quotes and timestamps |
| Check whether “we’ll try for Friday” was a commitment | [Meeting Pro](skills/meeting-pro/README.md) | Meeting minutes with supporting quotes, owners and open questions |
| Find a blind spot when several models agree | [Council](skills/council/README_EN.md) | A recommendation, areas of disagreement and conditions that could change the decision |

## 收藏有用 · Douyin Wiki

One speaker recommends reviewing an early draft. Another warns against checking in too often with experienced teammates. **When does each piece of advice apply?**

Your assistant reads the transcripts together and explains how the advice changes with the situation. New material can update existing topics and insights. Click a timestamp in the local browser view to see the passage in context, or edit the Markdown notes directly. Links without transcripts stay on a waiting list until you add the text.

> Use the fictional Douyin Wiki demo to show me the knowledge map. Open “交代工作与跟进” and compare working with someone new to managing an experienced teammate. Do not sign in or read my favorites.

[Setup and demo in Chinese](skills/douyin-wiki/README.md) · [Preview the map](skills/douyin-wiki/assets/preview.png) · [First run in Chinese](skills/douyin-wiki/references/onboard.md)

## 会有下文 · Meeting Pro

**Does “we’ll try to reply by Friday” belong on a list of firm deadlines?**

Give the assistant a transcript from a meeting, client visit or call. It separates tentative plans, decisions and commitments, then lists owners, deadlines and open questions. Include an existing summary if you want it checked against the transcript.

> Use Meeting Pro to review this exchange. Lin said, “I’ll send the quote on Wednesday.” The customer said, “We’ll try to reply by Friday.” List firm commitments and open questions, quoting the relevant lines.

[Setup and demo in Chinese](skills/meeting-pro/README.md) · [Personal preferences in Chinese](skills/meeting-pro/references/learning.md)

## AI 议会 · Council

**When several models agree, what could make them all wrong?**

Different models review a decision independently, then challenge each other’s reasoning with attribution removed. Your assistant checks the numbers and explains which assumptions could change the recommendation. Try this venue choice.

> Run a Council review. I have a budget of 800 and want the most attendees. Venue A costs 600, with 100 expected registrations and a 60% attendance rate. Venue B costs 750, with 80 expected registrations and an 85% attendance rate. Which should I choose? What should I verify first?

[Setup and two-round example](skills/council/README_EN.md) · [Reviewer configuration in Chinese](skills/council/references/adapters.md)

## First installation

1. [Download and extract the toolbox](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip), then open the `skills` directory.
2. Import one complete folder into a client that supports Agent Skills. Choose `douyin-wiki`, `meeting-pro` or `council`. Back up any existing version first.
3. Start a new chat and try the matching example above. Each guide lists any additional requirements.

The Douyin Wiki demo needs Python 3.9+ and local command access. Reading your Douyin favorites requires separate authorization. Council requires a local reviewer CLI connected to another model family. Hosted models may incur fees. Check which services will receive your material first.

[Open an issue](https://github.com/terrence741-cell/shuteng-skills/issues) with the skill name, client, version and a sanitized example. Keep credentials and private transcripts out of reports.
