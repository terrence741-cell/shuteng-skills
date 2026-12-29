# 树哥的日常 AI 工具箱

[English](README_EN.md) · [MIT](LICENSE)

我是陈树腾。这里分享我在日常工作中反复使用的 AI 技能，每个都能单独安装。

| 技能 | 用来做什么 | 安装与使用 |
| --- | --- | --- |
| [会有下文（Meeting Pro）](skills/meeting-pro/) | 核对会议原话，分清意向、承诺和待办，经你确认后沿用个人偏好 | [开始使用](skills/meeting-pro/README.md) |
| [AI 议会（Council）](skills/council/SKILL.md) | 让多个模型独立判断、交叉质疑，再综合建议 | [调用说明](skills/council/references/adapters.md) |
| [收藏有用（Douyin Wiki）](skills/douyin-wiki/) | 把抖音收藏整理成本地知识地图，持续更新主题和洞察，按时间查回原话 | [安装与试用](skills/douyin-wiki/README.md) |

## 会有下文（Meeting Pro）

[安装会有下文](skills/meeting-pro/README.md) 后，在对话里提供会议逐字稿，告诉助手你想整理什么。已有自动摘要也可以一起提交，方便逐条核验。多场会议分别出稿。首次可直接使用，长期偏好和反馈复盘按需开启。

## AI 议会（Council）

> **如果几个模型都同意你，让它们再回答一个问题。什么情况会让大家一起错？**

在当前对话里说「开个 AI 议会」，助手会先记下自己的判断，再请其他模型独立回答。第二轮隐去署名，互相找漏洞。最后由主持人核对证据，告诉你建议、分歧和改主意的条件。

## 三家都选乙，我为什么还要问第二轮？

这是一次用虚构数据做的实测。你可以直接复制这段话试用。

> 开个 AI 议会。两周内办一场活动，目标是到场人数最多，预算 800 元。甲预计报名 100 人，到场率 60%，场地费 600 元。乙预计报名 80 人，到场率 85%，场地费 750 元。其他成本未知。选哪个？最该先确认什么？

| 方案 | 预计到场 | 扣除场地费后还剩 |
| --- | ---: | ---: |
| 甲 | 60 人 | 200 元 |
| 乙 | 68 人 | 50 元 |

**第一轮**　Claude Code、Codex 和 Antigravity CLI 都暂选乙，也都提醒先查额外费用。

**第二轮**　两家指出，大家都把报名预测当成了能兑现的数字。如果乙只招到 70 人，按 85% 算，期望到场只有 59.5 人，低于甲的 60 人。另一家还提醒核对两周内的档期。

**最后怎么选**　先查档期和总费用。如果两边都可行、甲仍预计到场 60 人、乙的到场率仍为 85%，乙至少要有 **71 人报名**才占优。现在可以拿着这个门槛去问运营同事了。

以上是人工按流程运行三家 CLI 的结果摘要。模型每次回答可能不同。

## 安装 AI 议会

需要一个能加载技能并运行本地命令的助手来主持，再加至少一个已登录、支持非交互调用、模型家族不同的评审。比如 Codex 主持，Claude Code 评审。**不必装齐三家。**

1. [下载 ZIP](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip) 并解压，或运行下面的命令。
2. 阅读技能和调用说明。把整个 `skills/council` 文件夹复制到主持客户端的技能目录，保留 `references`。若已有同名技能，先对比并备份。
3. 新开会话，先问「能看到 council 技能吗？只检查，不开会」。确认后用上面的虚构案例测试。

```sh
git clone https://github.com/terrence741-cell/shuteng-skills.git
cd shuteng-skills
```

macOS / Linux 任选一个主持端。在仓库根目录执行，已有同名目录或软链接时跳过。

```sh
# Codex
mkdir -p ~/.agents/skills && [ ! -e ~/.agents/skills/council ] && [ ! -L ~/.agents/skills/council ] && cp -R skills/council ~/.agents/skills/

# Claude Code
mkdir -p ~/.claude/skills && [ ! -e ~/.claude/skills/council ] && [ ! -L ~/.claude/skills/council ] && cp -R skills/council ~/.claude/skills/
```

其他客户端请按各自的技能导入方式安装。Hermes 请放入实际使用的 profile 的 `skills/` 目录。仅作评审的 CLI 无需安装本技能。

## 使用前请看

- **这是流程说明。** 主持助手负责执行命令，仓库没有常驻服务或代管密钥的程序。只有网页聊天权限时无法召集本地 CLI。
- **兼容范围。** 在 macOS 上用 Claude Code 2.1.354、Codex CLI 0.180.0、Antigravity CLI 1.6.4 做过上述两轮调用。不同版本、账号和模型权限可能影响结果。WorkBuddy 暂未实测。详见[适配说明](skills/council/references/adapters.md)。
- **费用和时间。** 两名外部评审跑两轮，通常是 4 次额外调用，另计主持对话和可能的重试。额度和计费取决于各自的账号及服务条款。
- **隐私。** 简报会发给各自的模型服务，第二轮还会互传去掉署名的回答。去署名不保证匿名。命令行参数可能留在本机进程记录中。先脱敏，不要放密钥、客户原文或未获准外传的资料。
- **检查参与记录。** 不同客户端可能使用同一模型。登录失败、超时、模型不可用或只完成一轮，主持人应明确说明。多数意见不能代替事实核查。

## 反馈

欢迎在 [Issues](https://github.com/terrence741-cell/shuteng-skills/issues) 分享客户端、版本、脱敏后的例子，以及第二轮有没有改变你的决定。请勿粘贴完整日志或凭据。

灵感来自 [Andrej Karpathy 的 LLM Council](https://github.com/karpathy/llm-council)。这里把第二轮改成寻找反例和改判条件，由你当前使用的助手主持。
