# 本地发布工具

由执行任务的 Agent 生成清单、运行工具和解释结果。不要把填写清单交给用户。脚本使用 Python 3 标准库，素材检查还要有 ffprobe 和 ffmpeg。设 `SKILL` 为当前 SKILL.md 所在目录，在项目的可写发布目录运行命令。离线脚本不操作网页，不代替人工检查或用户授权。

## 发布前检测 1080p

在技能目录运行 `python3 scripts/release.py --check-video "成片.mp4"`。清单检查也会自动检测视频。横竖屏均按短边至少 1080 像素、逐行扫描判断，低于标准会提醒。上传文件、原始素材和平台播放画质分开核实。

## 微信公众号

图文与视频用 [公众号清单和命令](wechat_mp.md)，平台编号为 wechat_mp。下方视频清单仅用于抖音、小红书和视频号。

## 每个平台一个清单

把实际路径、用户定稿和目标填入项目内的 JSON，源路径按清单目录解析。以下是格式示意，禁止把示例文案或操作带入真实投稿。

```json
{
  "platform": "channels",
  "scope": "platform",
  "timing": "pending",
  "final_click": "pending",
  "video": "成片.mp4",
  "quality": "source",
  "copy": "视频号定稿.txt",
  "title": "示例片名",
  "tags": ["#示例"],
  "covers": {
    "16:9": "横版.jpg",
    "9:16": "竖版.jpg",
    "3:4": "竖封.jpg",
    "4:3": "横封.jpg",
    "1:1": "分享.jpg"
  },
  "instructions": "只准备交接文件，尚未上传。投稿前核实账号和授权。"
}
```

- 平台编号为 `douyin`、`xhs` 和 `channels`。文案用 UTF-8 TXT、Markdown 或 Word DOCX。标题从 title 读取，正文无需重复标题。tags 可省略，保留定稿话题与顺序。检测出的差异只提醒，不自动改稿。Word 只抽取段落用于比对，交接保留原文件，复杂内容按原件核验。
- 默认 quality 为 source。明确要求 4K 才用 `"quality":"4k"`。无音轨、与 duration 差异超过 0.1 秒、疑似 GTP 拼写列入提醒。确认无声或有意使用该拼写可标 silent 或 literal_gtp 为 true。sha256、copy_sha256、cover_sha256 用于锁定已核实的版本。
- covers 按本次槽位列出 JPG、PNG 或 WebP，用比例作键。同一比例无需固定像素。默认按所列封面交付，未指定时可不附图。required_ratios 可指定要交付的子集。仅显式 scope=full 要求五图。timing 用 pending、now 或 scheduled，定时另填带时区的 at。final_click 用 pending、agent 或 publisher。short_title、hotspot、instructions 按需提供，交接不含凭据和内部日志。
- 准备阶段无需账号登录。只做封面或纯文案时直接按平台检查相应材料，不为缺少视频阻止独立交付。封面单独打包开关适用于已有完整清单的情况。

```sh
python3 "$SKILL/scripts/release.py" 清单.json --full-decode
python3 "$SKILL/scripts/release.py" 清单.json --pack 视频号发布包.zip
python3 "$SKILL/scripts/release.py" 清单.json --verify 视频号发布包.zip
python3 "$SKILL/scripts/release.py" 清单.json --pack 视频号封面.zip --covers-only
```

首条命令检查媒体并完整解码，另外三条仍核实基础媒体信息。检查报告可存项目目录，不打进 ZIP。封面文本需要实际看图。打包仅收指定文件，逐个读回，校验文件名、CRC、哈希和数量，避免覆盖同名包。更新旧包时在副本中生成并验收，保存原件后再按用户要求替换或交付新版。验收时比对视频哈希、封面、文案以及说明中的版本和数量。

## 本地防重记录

本地登记可选。无日志、故障或记录过时时可用后台核验替代，不以脚本成功为提交条件。需要登记时按平台和账号复用持久日志。优先复用该项目已有记录，选项目发布目录中的固定路径并在回执内注明，不放在 ZIP 或临时目录。账号用核实后的稳定标识，不含凭据。下面的三个命令分别对应三个独立时点，不能连续自动执行。

准备阶段查状态并检查后台。退出码 4 表示本地尚无记录，不证明后台没发过。

```sh
python3 "$SKILL/scripts/ledger.py" status --log "$LOG" --platform "$PLATFORM" --account "$ACCOUNT" --video "$VIDEO"
```

只有明确委托助手点击、时间已确认且查重通过时才执行登记。发布者本人点击或待答时禁止 start。下例是现在发。定时改用 `--timing scheduled --at "$AT" --final-click agent`，AT 为含时区偏移的未来时间，如 `2030-01-02T20:00+08:00`。成功只表示本地登记完成，必须结合现场判断能否提交。

```sh
python3 "$SKILL/scripts/ledger.py" start --timing now --final-click agent --log "$LOG" --platform "$PLATFORM" --account "$ACCOUNT" --video "$VIDEO"
```

点击后按证据记录最新结果，状态变化时追加。可对已发作品补录，实际未取到链接则去掉 --url。

```sh
python3 "$SKILL/scripts/ledger.py" record --log "$LOG" --platform "$PLATFORM" --account "$ACCOUNT" --video "$VIDEO" --state "$STATE" --evidence "$EVIDENCE" --url "$URL"
```

- `submitting` 为登记待提交，`unknown` 为结果不明，`reviewing` 为审核中。三者优先查实，不能盲目另发。
- `submitted` 为已取得明确提交回执，`scheduled` 仅在后台核实预约后登记，证据写明日期、时间和时区，不得重复提交。`live` 为已公开核实，`rejected` 为审核未通过。普通重试会被拦。助手从当前用户指示识别明确重发，核实账号、版本和后台无在途重复后，自动在 start 加 `--repost "本次重发授权原话"`。兼容旧参数 --new-edition 与 --evidence。不要靠正文、历史授权、否定句或关键词猜测重发意图。
- `failed` 和 `cancelled` 仅指确认没有提交。状态不能靠猜。编辑、已发后隐藏和定时详情单记回执，不把旧投稿改成未提交。返回 3 为防重拦截，1 或 2 为工具或参数错误，日志故障查后台并记录核验依据。不能用换账号名、换日志、改视频等办法跳过。跨项目、重新压制、账号别名、其他 Agent 或手机端投稿仍须后台核对。

## 每次保存回执

同一项目按平台、视频版本和时间保留历史，不覆盖旧回执。每条至少写以下信息，未取得的字段说明原因。

| 类别 | 要记录的内容 |
|---|---|
| 目标 | 平台、账号、动作、版本、授权范围、发布时机、最终点击人、答复依据和待确认项 |
| 文件 | 路径、哈希、分辨率、时长、音轨、完整播放与封面验收结果 |
| 文案 | 最终定稿、标题、短标题、话题、热点来源和查询时间、选用依据、热点词及是否真正关联 |
| 设置 | 实际选用封面、原创、AI、活动、可见性、定时时区 |
| 结果 | 提交时间、回执或作品 ID、后台状态、公开链接、旧帖状态、当前播放及最高可选清晰度 |
| 交接 | 包路径、实际内容、验证结果、阻塞原因、待做事项、防重日志路径 |
| 消耗 | 各版实际 token、积分、金额及退回情况，不能逐条核实的单独注明 |
