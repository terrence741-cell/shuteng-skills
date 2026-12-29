# 日常流程

## 初次使用

先走[首次引导](onboard.md)，已有配置优先复用。

有抖音账号且需要自动选入时，先运行 `douyin-open-cli --version`。没装时按[官方指南](https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md)安装，核对来源和申请范围。使用者亲自扫码授权。执行 `douyin-open-cli auth status` 时只报告登录是否可用和所需权限是否缺失，不显示账号或认证字段。缺少 `user.video.engagement.records` 时停下，过期且之前申请过该范围时让正式查询尝试一次正常续期。失败就保留现状。不要索要密码、Cookie、验证码。无账号或希望只选少量链接时用[离线清单](input.md)。

先约定独立的私有库绝对路径、时间段和数量。试用请选择新建的临时库，不能自动发现已有 Obsidian 库。下面示例的 LIB、SUB 和 SKILL 用实际路径替换。在本技能目录运行，不把用户文本拼接成命令。

## 一次手动运行

```sh
python3 -I -B scripts/sync.py --wiki LIB --live --bind-account --count 10 --captions SUB
# 先核对上一步末行 JSON，再把 BATCH 换成 batch 字段的值
python3 -I -B scripts/wiki.py --wiki LIB queue --batch BATCH --for-map --evidence --limit 100
python3 -I -B scripts/wiki.py --wiki LIB map --batch BATCH
```

只接收本次命令退出成功后的末行 JSON。核对 `ids` 是本次选中的来源编号列表，含重复运行时未变的来源。`batch` 是该库、账号绑定、来源顺序与原文版本对应的编号。同样的选择和原文可复用同一编号。若 `ids` 为空（`batch` 为 `empty`），直接报告本次无可处理项。命令失败、回执缺失、批次过期或范围不符时停下。不要选“最近一次”批次或自动扩大到全库。

首次手动核对账号后用 --bind-account，库内只存随机盐和账号校验值。后续省略绑定参数，更换 CLI 账号会停止。首次绑定后，旧离线批次需按授权范围重新选入。仅使用自己信任的安装和本机账号。

SUB 只放已获准的字幕，按原作品 ID 命名，如 作品编号.srt、作品编号.vtt、作品编号.txt。没有文件夹时省略 `--captions SUB`。已有原稿跳过取文字。无详情的 ID 只登记，不猜测失效。补交的字幕用[扁平清单](input.md)标明对应 ID，运行 `python3 -I -B scripts/wiki.py --wiki LIB import 补录.json --batch BATCH`。越界时整次拒绝。回执的 `imported` 列出本次补录项，`ids` 保留原批次全集。补录或改稿后改用返回的批次编号。只想继续处理其中几条，按下方另开批次。

### 重选和旧库

手动指定新范围时用 `import 清单.json --new-batch`，可重复加 `--pick 作品ID`。旧库没有批次编号、批次原文已变或需要跨批材料时，先核对具体授权，再用仅含获准 ID 的清单重选，例如 `[{"item_id":"1234567890123456789"}]`。已存字幕会保留，无须联网。只想查看某条，可在新批次执行 `source 作品ID --batch BATCH`。

批次限制命令的处理和输出，不能代替文件访问权限。脚本仍在本机维护整库索引，生成的 HTML、Markdown 和数据库均含全库资料，整理单批时不要读这些文件。来源状态按整库计算，批内卡数只计全部引用都在范围内的卡。卡片跨批时可能看到已入库但没有可展示的卡片。不得推断或覆盖缺失部分。单独获准查整库时才将 `--batch BATCH` 换为 `--all`，例如 `ask "交代工作" --all`。

`--live` 一次请求上限 1–100 条。每页最多 30，超过 30 才按游标顺序取后续页，例如 50 分成 30 和 20。重复项去重，不额外增加请求条数。可指定 `--date YYYY-MM-DD` 或 `--yesterday`，二者均需显式给出 --timezone（例如 Asia/Shanghai）和 --count，按指定时区日界计算微秒窗口。收藏时间边界以实际接口为准，不把视频发布时间当成收藏时间。回执中 pages 是页数。partial 为真时说明仍有更早记录、游标未前进或无法确认是否取全，必须报告实际范围。多页边界只做过模拟验证。离线 `--response 选取结果.json` 接受授权的官方收藏响应或去掉外围 ok/data 的业务对象，仅读取 ItemIds、Items 内必要字段，不开启任何外部取数。不要把原始响应存进共享目录。

## 文字从哪里来

优先复用已提供的字幕和已有文字。另获许可可加 `--official-text` 查作品文本，本版实测对他人作品可能返回“只能查自己的视频”。遇限立即停止继续查该接口。只能按标题列清单时，一律保持待补。若用户要转写确实获准访问的原片，可单独使用下方语音流程。不要把接口限制当成可忽略的权限证明。

### 内置浏览器转写 · Apple 芯片 Mac

若用户已授权指定 Chrome 配置取片及本地识别，按[内置流程](local.md)对本批仍缺文字的授权作品执行。先查已提供的字幕，跳过已有文字。PYTHON 指转写环境解释器。下方仅举例，时长按实际授权选择。

```sh
PYTHON -I -B scripts/transcribe.py --wiki LIB --batch BATCH --id ID --profile Default --model MODEL --max-seconds 420
```

本地与云端为独立选择。此入口不需要外接 Skill，不走下方 probe.py。成功后用新回执接续 queue 和 map，核实机器稿与引用后再写卡。若约定了每日本机转写，宿主同样在取数后、提炼前执行本步，严格按当次回执及已授权总时长处理。普通定时模板只用已有文字。

### 外接工具的单条媒体检查

只在已获准联网取该条原片、已核对本人浏览器配置后使用。限定本批一个待补文字的数字 ID，需已安装并信任 douyin-transcribe、FFmpeg 和 ffprobe。该命令会访问抖音并尝试下载媒体。它不调用云转写，不需要云端凭据，不写库，结束后清理临时媒体。

```sh
python3 -I -B scripts/probe.py --wiki LIB --batch BATCH --id ID --transcribe /absolute/path/to/douyin-transcribe --profile Default --max-seconds 180
```

检查作品编号、字幕标记和时长上限，再验证下载及音频时长。发现字幕或字幕状态未知先停下核对。未检测到标记不代表画面没有字幕。元数据工具若只返回 HTTPError，具体状态码和原因仍未知。不要据此规避权限检查。音频通过也不代表转写成功。

**外接云转写（可选）**　先说明媒体读取范围、费用和音频去向，确认有权处理这些作品。需用户已单独安装、核实来源的 douyin-transcribe（含 vendor/dtk/.venv/bin/python）、相邻的 cloud-asr、FFmpeg、ffprobe、可用的抖音登录态、百炼服务和可信 HTTPS 端点。此桥接器针对 macOS / Linux 目录结构。自己的可信配置中提供 DASHSCOPE_ASR_ENDPOINT，密钥交给原转写工具管理，不把密钥放进命令、清单或本技能。只有已授权本次取媒体与云端处理的批次才能使用下列选项。

```sh
python3 -I -B scripts/sync.py --wiki LIB --live --count 1 --transcribe /absolute/path/to/douyin-transcribe --profile Default --allow-cloud-audio --max-seconds 180
```

示例仅在已绑定账号的独立库运行，Default 须换成用户核实过的本人 Chrome 配置，正式批量前先核对登录身份，两个客户端的登录不保证相同。不要把 --official-text 与云转写作为跨权限重试链。打包了取文字的调度和校验，不含 CLI、浏览器登录态、第三方下载器、语音模型和个人端点。按单条作品调用原工具的 collect 与 download，优先核对字幕标记，发现已有字幕或权限错误即停。直接调用其依赖 cloud_asr.py 只交音频，不附作者、标题或链接。最长原始音频上限按每批实际秒数向上取整计算，不能保证等同于付费上限，切片重叠、服务取整和失败都可能计费。检查音频指纹、时长、切片、时间顺序及 QA；非 pass 不写作可用正文。审核专名与关键数字后再采纳为证据。

库内 speech-attempts 记录已提交或结果未明的请求，并保留已通过 QA 的转写文本，供上次写库中断时复用。它也是私有资料。遇到该记录不自动再付费。转写失败按阶段报告，只有工具返回明确的云转写切片 HTTP 错误码时才显示该码，不回显响应原文。QA 为 warn、fail 或进程异常退出均不得写为正文。临时媒体在本次处理后清理。失败时先核服务账单和现有结果，优先补交人工字幕。不要把同一请求换库重跑。

## 从原话生成知识

先按[知识生长流程](growth.md)读取 map 并用 grow 更新主题、洞察和关联页面。按需另外整理工作问题卡。只在用户同意的处理环境里读取 queue 输出。由本次助手逐段核对同题旧卡、找出增量与例外，写出[观点卡 JSON](../assets/sample/cards.json)，按知识生长流程中的引文规则运行。

```sh
python3 -I -B scripts/wiki.py --wiki LIB compose 本批卡片.json --batch BATCH
python3 -I -B scripts/wiki.py --wiki LIB ask "要解决的问题" --batch BATCH
python3 -I -B scripts/wiki.py --wiki LIB status --batch BATCH
```

同题增补须保留原依据，核对同意后才用 --replace，不新造近义问题。没有可复用做法就保留待提炼。已入库只表示被有效知识页或观点卡引用，不代表整个视频所有信息都已提炼。视图出现“待复核”先处理证据。每个批次汇报取数范围、跳过、待补、待提炼、入库、待复核和一个可查回的工作问题。

## 每日模式

仅在用户另行同意启用并指定日程、可用账号、单次上限、资料目录、联网与模型处理范围后，让宿主定时任务每天运行一轮完整 Skill。按需停用该任务，资料库不随停用删除。建议用支持本地命令的助手执行下面这段任务说明，先手动完成绑定。替换 LIB、SUB、ZONE（IANA 时区）与 LIMIT（授权条数，最多 100）。不要只定时跑取数脚本。

> 在指定时区按 douyin-wiki 工作流对 LIB 执行昨日增量。只读本人收藏，使用 sync.py --wiki LIB --live --yesterday --timezone ZONE --count LIMIT --captions SUB，不授权云转写。只解析本次成功返回的末行 JSON。失败、缺回执或 ids 为空立即结束，不能回退到旧批次或全库。把本次 batch 值作为 BATCH。运行 queue --batch BATCH --for-map --evidence --limit 100 和 map --batch BATCH，按实际内容形成主题及有依据的洞察，用 grow 写入。获准持续维护旧归纳时仅对 map 和 grow 加 --history。保留分歧及条件，不预设分类。补录、source、grow、compose、ask 和 status 均须带 --batch BATCH，补录后用新回执。不得用 --all、--new-batch 或读取整库文件。缺字幕或证据不足留待补，不猜测。同题需覆盖、需要扫码、权限受限或出现额外费用都先停在相应步骤。只向本人报告结果与范围，不外发。

本包不安装常驻服务。脚本自己不会调用通用大模型，宿主每次整理由所选模型处理，可能产生费用。不要把私有字幕交给未经允许的模型。无授权时不生成定时任务。
