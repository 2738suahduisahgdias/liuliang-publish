# 本地发布工具

由执行任务的 Agent 生成清单、运行工具和解释结果。不要把填写清单交给用户。脚本使用 Python 3 标准库，素材检查还要有 ffprobe 和 ffmpeg。设 `SKILL` 为当前 SKILL.md 所在目录，在项目的可写发布目录运行命令。离线脚本不操作网页，不代替人工检查或用户授权。

## 每个平台一个清单

把实际路径、用户定稿和目标填入项目内的 JSON，源路径按清单目录解析。以下是格式示意，禁止把示例文案或操作带入真实投稿。

```json
{
  "platform": "channels",
  "scope": "platform",
  "timing": "pending",
  "final_click": "pending",
  "video": "成片.mp4",
  "quality": "4k",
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

- 平台编号为 `douyin`、`xhs` 和 `channels`。TXT 使用 UTF-8，首行为完整标题，正文与话题按平台定稿保存。话题按顺序用空格隔开，每个话题以 # 开头。无话题填写空列表。正文含非话题的 # 或复杂排版时先查原文，不能为过检擅自改稿。
- 定稿已有哈希时可用 `copy_sha256` 锁定整份 TXT，用 `cover_sha256` 按比例键锁定各图（与 covers 键一致）。可选 `sha256` 和 `duration` 指已确认的成片散列和秒数，时长容差 0.1 秒。可取得时填入已验证基线，不能拿错误版本的散列作为基线。默认要求达到 4K 像素。按用户指定原片发布或非 4K 项目用 `"quality":"source"`，明确无声的定稿用 `"silent":true`。如原文确实有意写 GTP 型号才用 `"literal_gtp":true`。
- 按需增加 `short_title`、`hotspot`、`instructions`，只填已确认并允许交接的公开字段。应写明是否仅备料、发布排序、哪些步骤未做和需要另行核实的设置。不要包含密钥、账号凭证、未授权个人信息和内部日志。
- 新清单使用 `scope` 为 `platform`，抖音选 4∶3、3∶4、9∶16，小红书选 3∶4，视频号选五图。可提供全库，核验全部但只打包对应比例。完整包用 `full`，旧版省略 scope 仍按五图处理。`timing` 填 pending、now 或 scheduled，定时另填带偏移的 ISO 日期时间 `at`。`final_click` 填 pending、agent 或 publisher，未答保留 pending。交接说明不代替授权。用户仅指定部分尺寸或原件时才去掉 scope 并用 `"required_ratios":["3:4","4:3"]` 等缩减，且 covers 只列本次要交付的图。图片为 JPG、PNG 或 WebP。用户明确指定其他尺寸、排版或格式时遵循用户要求，用 ffprobe 和逐文件核验作等效检查，不为适配脚本强制改画面或改稿。
- 准备阶段无需账号登录。只做封面或纯文案时直接按平台检查相应材料，不为缺少视频阻止独立交付。封面单独打包开关适用于已有完整清单的情况。

```sh
python3 "$SKILL/scripts/release.py" 清单.json --full-decode
python3 "$SKILL/scripts/release.py" 清单.json --pack 视频号发布包.zip
python3 "$SKILL/scripts/release.py" 清单.json --verify 视频号发布包.zip
python3 "$SKILL/scripts/release.py" 清单.json --pack 视频号封面.zip --covers-only
```

首条命令检查媒体并完整解码，另外三条仍核实基础媒体信息。检查报告可存项目目录，不打进 ZIP。封面文本需要实际看图。打包仅收指定文件，逐个读回，校验文件名、CRC、哈希和数量，避免覆盖同名包。更新旧包时在副本中生成并验收，保存原件后再按用户要求替换或交付新版。验收时比对视频哈希、封面、文案以及说明中的版本和数量。

## 本地防重记录

每个平台及账号使用同一份持久的本地日志。优先复用该项目已有记录，选项目发布目录中的固定路径并在回执内注明，不放在 ZIP 或临时目录。账号用核实后的稳定标识，不含凭据。下面的三个命令分别对应三个独立时点，不能连续自动执行。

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
- `submitted` 为已取得明确提交回执，`scheduled` 仅在后台核实预约后登记，证据写明日期、时间和时区，不得重复提交。`live` 为已公开核实，`rejected` 为审核未通过。普通重试会被拦。只有用户明确授权该版本另发且排除仍在处理的任务，才使用 `start --new-edition --evidence "具体的另发授权依据"`。
- `failed` 和 `cancelled` 仅指确认没有提交。状态不能靠猜。编辑、已发后隐藏和定时详情单记回执，不把旧投稿改成未提交。返回 3 为防重拦截，1 或 2 为工具或参数错误。不能用换账号名、换日志、改视频等办法跳过。跨项目、重新压制、账号别名、其他 Agent 或手机端投稿仍须后台核对。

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
