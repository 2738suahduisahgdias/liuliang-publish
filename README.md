<p align="center"><img src="assets/header.svg" width="100%" alt="刘量发布技能 · 一条成片，分平台准备、定时与核验"></p>

<p align="center">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-16a085"></a>
  <img alt="Codex Skill" src="https://img.shields.io/badge/Codex-Skill-315bd6">
  <img alt="Python 3" src="https://img.shields.io/badge/Python-3-306998">
  <img alt="FFmpeg" src="https://img.shields.io/badge/FFmpeg-ffprobe-26734d">
</p>

<p align="center"><a href="#install">快速安装</a>　·　<a href="#example">试跑一次</a>　·　<a href="references/capabilities.md">能力清单</a>　·　<a href="#contact">联系刘量</a></p>

# 刘量 · AI 全自动多平台内容发布技能

我是刘量。我把自己发视频时反复要做的事整理成了一个 Codex 技能。给它一条成片，它可以按账号风格准备封面和文案，核对素材，分平台打包。需要投稿时，再按你的授权操作创作者后台，查回定时或审核结果。

**建议第一轮先试这句话。**

> 用 $liuliang-publish 给这条成片准备抖音、小红书和视频号的发布包。参考我提供的往期封面，分别写文案。只打包，不登录、不上传。

## 发布前检测 1080p

在技能目录运行 `python3 scripts/release.py --check-video "成片.mp4"`。清单检查也会自动检测视频。横竖屏均按短边至少 1080 像素、逐行扫描判断，低于标准会提醒。上传文件、原始素材和平台播放画质分开核实。

## 同一条视频，各平台拿到什么

| 平台 | 封面与文案 | 投稿时重点检查 |
| --- | --- | --- |
| [抖音](references/douyin.md) | 竖封 3∶4、横封 4∶3、全屏 9∶16，标题与简介分开 | 双封面检测、可关联热点、AI 声明 |
| [小红书](references/xhs.md) | 3∶4 主封面、可搜索的标题、分段正文 | 话题绑定、信息流裁切、原创资格 |
| [微信视频号](references/channels.md) | 按需选择封面、短标题和转发描述 | 定时主表单、同步范围、管理列表 |
| [微信公众号](references/wechat_mp.md) | 按图文或视频稿核对标题、作者、摘要和封面 | 存草稿、发布和群发分别授权 |

“三平台”默认指前三项。公众号单独指定。支持图文和视频的本地检查、打包与核验，后台操作见 [Kimi Code 执行流程](references/wechat.md)。封面根据账号提供的槽位按需准备。

<a id="install"></a>
## 快速安装

在 macOS 或 Linux 终端运行以下命令。已有同名技能时，先备份自己的修改。

```sh
mkdir -p "$HOME/.agents/skills"
git clone https://github.com/2738suahduisahgdias/liuliang-publish.git "$HOME/.agents/skills/liuliang-publish"
```

重新打开 Codex 会话，输入 `$liuliang-publish`。也可[下载 ZIP](https://github.com/2738suahduisahgdias/liuliang-publish/releases/latest/download/liuliang-publish.zip)，解压后将 `liuliang-publish` 文件夹放入技能目录。

| 使用方式 | 需要准备 |
| --- | --- |
| 选题、文案、封面规划 | 能加载技能的 Codex 环境、定稿或素材、账号风格参考。出图需要可用的图像工具 |
| 本地检查、打包 | Python 3.10+、FFmpeg 和 ffprobe。Python 脚本只使用标准库 |
| 真实投稿 | 已登录的创作者账号、平台允许的操作工具和明确授权。微信渠道默认使用本机 Kimi Code，通过不干扰前台的后台通道操作 |

<a id="example"></a>
## 用自己的视频试跑一次

准备带音轨的 MP4、封面和工程清单。参见 SKILL.md 中的实际文件验收，列出本版原片、实际独立轨、剪口和动作。仅在原片、各轨、当前版本与制作资料都获本次授权后运行。先配置支持视频与音频理解的 Codex CLI，安装 FFmpeg 和 ffprobe。检查会传送包含实际画面和声音的临时代理，按时码复看剪口，文件换版后重新核验。缺少授权时只做本地规格检查。下列命令从仓库根目录运行，替换视频、封面和原工程清单路径。示例使用原片规格，不要求 4K。

```sh
work="$(mktemp -d)"
cp examples/xhs.json examples/copy.txt "$work/"
cp "/path/to/video.mp4" "$work/video.mp4"
cp "/path/to/cover.jpg" "$work/cover.jpg"
python3 -B scripts/ll_av_gate.py "$work/video.mp4" --stage publish --project "/path/to/project.json" --out "$work/video.mp4.av/publish" --authorize-proxy
python3 scripts/release.py "$work/xhs.json" --pack "$work/xhs.zip"
python3 scripts/release.py "$work/xhs.json" --verify "$work/xhs.zip"
echo "$work"
```

打开输出目录中的 `xhs.zip`，检查成片、封面、文案与发布说明。打包、校对只读取本地文件及本次发布前回执。正式使用前，把[示例清单](examples/xhs.json)和[示例文案](examples/copy.txt)换成你的定稿。更多参数见[本地工具说明](references/tools.md)。

## 从交接到发布

目标明确且无冲突时，“你直接发”表示现在由助手提交。只问尚未明确的选项。默认使用源清晰度，按实际槽位选封面。视频文案支持 TXT、Markdown 和 Word（DOCX）。视频打包及发起发布必须核验实际回执。查重记录可通过后台补核，不能代替视听检查。详见[分平台操作指南](SKILL.md)。

**自己点最后一步**

> 用 $liuliang-publish，把这条视频填到小红书，设为明天北京时间中午 12 点。核对封面和时间后停下，我自己确认发布。

**委托定时发布**

> 用 $liuliang-publish，把已确认的成片发到抖音和视频号。明天北京时间中午 12 点定时，你替我确认。只关联直接相关的热点，不参加活动。给我两个后台的预约回执。

**中断后接着做**

> 继续上次的视频号任务。先找之前的编辑页，查有没有定时或审核记录。已经提交就只查结果，别重复上传。小红书我自己完成了。

### 发布前后有哪些保护

- **保留定稿**　用文件哈希核对版本。封面先查近期实发作品，再比对各比例的标题、人物与裁切。
- **区分权限**　音乐使用权、作品原创声明、AI 合成标识分开处理。关联话题不会自动授权参加活动或购买推广。
- **防止重复**　后台查重，可按平台、账号和视频 SHA-256 辅助登记。重复编码可能改变哈希，还要查后台。只清理能确认归属且无未保存内容的多余页面。
- **核实结果**　收起日期弹窗，再读主表单。提交后到管理列表核对计划时间。审核中、定时待发、已公开分别记录。

> [!IMPORTANT]
> 脚本负责离线检查和记录。实际投稿依赖平台界面、账号权限和可用工具。遇到扫码验证、审批拒绝或访问限制时，保留进度并说明卡点。请勿在仓库或 Issue 上传登录凭据、后台截图、用户数据或未公开的视频。

## 参与改进

遇到平台改版或检查问题，欢迎[提交 Issue](https://github.com/2738suahduisahgdias/liuliang-publish/issues)。请写明平台、操作步骤、预期和实际结果，先隐去账号及个人信息。核心流程见 [SKILL.md](SKILL.md)，本地实现见 [release.py](scripts/release.py) 和 [ledger.py](scripts/ledger.py)。

<a id="contact"></a>
## 联系刘量

<table><tr><td width="200" align="center"><a href="assets/wechat.jpg"><img src="assets/wechat.jpg" width="180" alt="刘量个人微信二维码"></a></td><td>
<strong>个人微信　<code>liuyangfjnu</code></strong><br><br>
欢迎交流 AI 视频制作、内容运营和多平台发布。<br>
加好友时可以备注「GitHub 发布技能」，方便我知道你从哪里来。
</td></tr></table>

[MIT 开源许可](LICENSE) · 使用自己的联系方式发布衍生项目时，请替换个人微信与二维码。
