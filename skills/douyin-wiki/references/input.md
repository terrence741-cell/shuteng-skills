# 准备材料

只把用户选中的资料组织成输入。UTF-8 JSON 数组或每行一个对象的 JSONL。也接受每行一条抖音分享文本的 TXT，只登记来源。不要把整份账户导出、鉴权字段、签名媒体地址或个人对话交给工具。

```json
[
  {"url":"https://www.douyin.com/video/1234567890123456789","title":"示例一","file":"讲话.srt","tags":["管理","交付"]},
  {"item_id":"1234567890123456790","title":"示例二","text":"[02:17] 这里换成确实说过的话。"},
  {"url":"https://v.douyin.com/ExampleCode/"}
]
```

以上 ID 和短码仅示意。长链接按作品数字 ID 去重，去除跟踪参数。也识别 aweme_id、share_url、high_quality_text。ID 用字符串保存，避免表格丢精度。短链按短码去重，不解析跳转，同一作品的两种链接不会自动合并。纯文字按行分段，时间可写为 [02:17] 或 [01:02:17.250]。也可用 02:17 加空格和原话。TXT 的每一行都是独立段落，未标时间的行不会继承上一行的时间。没有时间码就显示段号。file、text、high_quality_text 三选一，或留空待补。file 只能是同一目录内的普通文件名，不读取子目录、软链或音视频。SRT/VTT 按标准时间范围和空行分段，建议每段只说一个意思。缺时间码的文本可以直接讨论，但不要推算原视频位置。

## 如何从抖音选入

- 最小范围是手动分享或复制想用的原视频链接，再附有权使用的字幕。个人信息导出格式可能变化，先本地筛选目标行。没有证据表明平台导出一定包含收藏夹、字幕或视频文件。
- 可选的官方实验客户端 `douyin-open-cli` 与本技能独立。版本 1.0.12 的 `user favorites` 支持按收藏时间段、每页 1–30 条查询，时间参数为 Unix 微秒。按收藏夹或逐条勾选的筛选能力未证实。只准单条时不要用整页查询。授权、渠道及服务端可用性取决于实际账号；扫码可能申请全部默认权限。不要代替用户扫码或拷贝认证文件。
- 本地预览示例（不提交业务请求，仅核对参数）：

```sh
douyin-open-cli user favorites --count 3 --min-time 1735689600000000 --max-time 1735776000000000 --dry-run
douyin-open-cli video text --data '{"item_id":"123"}' --dry-run
```

- 两者要求 `user.video.engagement.records`。预演成功不能证明真实授权、免费额度或可拿到他人作品的全文。实际仅在用户明确授权范围内按官方帮助操作，遇到限制停止。sync.py 能直接选取授权收藏页内的必要字段。使用 wiki.py import 时只交上方扁平格式，不导入完整账号响应。作品文字可能缺失、截断或无时间，核对后才引用。没有字幕且有权处理原片时，可选择[内置本机识别](local.md)，也可以自行提供授权转写稿。上传音频和外部费用须另行确认。
- 参考 [官方 CLI 安装说明](https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md) 和 [抖音隐私政策](https://www.douyin.com/draft/douyin_agreement/douyin_agreement_privacy.html?id=6773901168964798477)。分享版不附带 CLI、下载工具或服务密钥。取数与转写接入说明见[日常流程](daily.md)。

## 更新和取证

`source 编号 --batch BATCH` 列出的数字是本地字幕段号。脚本核对引文为连续子串，遇到零匹配、多匹配、来源失效或同文多源会阻止写入。改过字幕后，用新回执运行 `status --batch BATCH` 查待复核，再按新段号和引文更新。用 `mark 编号 unavailable --batch BATCH` 停用不会删除原稿；断网或暂时打不开不代表永久失效。个人批注可写在 Markdown 的“我的笔记”下面。正文冲突时参考[页面维护规则](growth.md)。脚本不会主动检查链接是否在线。
