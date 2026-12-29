# 树哥的日常 AI 工具箱

[English](README_EN.md) · [下载工具箱 ZIP](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip) · [MIT 许可](LICENSE)

我是陈树腾。这里分享我在工作中反复用到的 AI 技能。每个都能单独安装，挑一个你今天用得上的就行。

| 工作场景 | 选哪个工具 | 你会得到什么 |
| --- | --- | --- |
| 找回抖音收藏里的好方法 | [收藏有用](skills/douyin-wiki/README.md) | 按主题整理的知识地图，能查回原文和时间点 |
| 跟进会议或客户拜访 | [会有下文](skills/meeting-pro/README.md) | 有原话依据的会议纪要、分工和待确认事项 |
| 比较方案，找出决策盲点 | [AI 议会](skills/council/README.md) | 两轮评审后的建议、分歧和可能改变结论的条件 |

## 收藏有用 · Douyin Wiki

**收藏过两条讲怎么带团队的视频，一条让你早点看样稿，另一条让你少问进度。到底该听谁的？**

助手把视频原文放在一起读，指出第一条讲的是初次合作，第二条讲的是熟手做重复任务。以后再加收藏，相关主题和洞察也能继续更新。点时间可以查回原话，Markdown 笔记留在自己电脑上。

> 用收藏有用的自编样例演示知识地图。打开「交代工作与跟进」，让我看看第一次合作和带熟手的区别。不要登录或读取我的收藏。

[安装与试用](skills/douyin-wiki/README.md) · [看知识地图截图](skills/douyin-wiki/assets/preview.png) · [首次设置](skills/douyin-wiki/references/onboard.md)

## 会有下文 · Meeting Pro

**会上说的“争取周五回复”，能写成“周五前必须回复”吗？**

把会议、拜访或电话的逐字稿交给助手。它会对照原话，区分意向、决定和承诺，列出谁负责、何时完成、哪些还要确认。有自动纪要时，也可以一起交给它核对。

> 用会有下文整理这段对话。小林说“我周三把报价发给你”，客户说“我们争取周五前回复”。请列出明确承诺和待确认事项，并附原话。

[安装与试用](skills/meeting-pro/README.md) · [如何沿用个人偏好](skills/meeting-pro/references/learning.md)

## AI 议会 · Council

**如果几个模型都同意你，什么情况会让大家一起错？**

不同模型先独立判断，第二轮再隐去署名、交叉评审。主持助手核对关键数字，说明哪些假设经不起推敲、什么条件会改变建议。

> 开个 AI 议会。预算 800 元，目标是到场人数最多。甲场地 600 元，预计 100 人报名、到场率 60%。乙场地 750 元，预计 80 人报名、到场率 85%。该选哪个？最先核实什么？

[安装与两轮实测](skills/council/README.md) · [评审工具配置](skills/council/references/adapters.md)

## 第一次安装

1. [下载并解压工具箱](https://github.com/terrence741-cell/shuteng-skills/archive/refs/heads/main.zip)，打开 `skills` 文件夹。
2. 选一个完整文件夹导入支持 Agent Skills 的客户端。收藏有用选 `douyin-wiki`，会有下文选 `meeting-pro`，AI 议会选 `council`。已有同名版本请先备份。
3. 新开会话，试上面对应的例子。若需要额外工具，点该技能的安装说明查看。

收藏有用的演示需要 Python 3.9 或更高版本和本地命令权限，读取本人收藏需单独授权。只有链接时先登记，补到原文再归纳。AI 议会需要能在本机调用另一模型家族的评审工具。使用托管模型可能产生费用，请先核对哪些资料会交给哪些服务。

[提问或反馈](https://github.com/terrence741-cell/shuteng-skills/issues)时请注明技能、客户端和版本。只贴脱敏示例，别附登录信息或私人原稿。
