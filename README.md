# Alive Recap

把散落在不同应用里的记录，剪成一部能暂停、能翻回当天、也能下载的年度电影。生成过程在你的电脑上完成。无需注册、上传素材或配置模型 API。

**[看 35 秒预告](https://2026recap.yulu34.com/)　·　[下载 Skill](https://2026recap.yulu34.com/alive-recap.zip)　·　[完整参数与隐私说明](SKILL.md)**

## 和编程助手一起用

把解压后的 `alive-recap` 文件夹安装到本机助手支持的技能目录。保持 `SKILL.md`、`scripts/`、`assets/` 的相对位置。然后告诉助手你愿意使用哪些记录。

> 用 Alive 回顾我的一年。先检查本机可用的来源。我想用微信、相册和听歌记录，先让我挑会话和照片，生成后只留在本机。

## 直接在终端生成

使用 Python 3.9 或更高版本。在解压后的目录运行。先选一个你自己参与的 Git 仓库，也可以直接用当前仓库试运行，指定有提交的年份。

```sh
python3 scripts/recap.py probe
python3 scripts/recap.py sources
python3 scripts/recap.py build --year 2026 --out ../my-film --git .
```

也可以从一份自己的 CSV 开始。第一列用 date，第二列用 steps，日期写成 YYYY-MM-DD。每次指定一个新的输出目录。

```sh
python3 scripts/recap.py build --year 2026 --out ../walking --file steps steps.csv
```

打开输出目录中的 `index.html`。按空格播放，G 选镜头，F 全屏。点「查看记录」核对日期，点「下载视频」导出无声的 1080p 视频。保持页面可见。优先使用 MP4，编码能力取决于浏览器，也支持 WebM。HTML 保留交互和记录。

## 数据从哪里来

| 来源 | 读取方式 |
| --- | --- |
| 微信 | 在本机已能使用兼容的 `wechat-cli stats` 时，用 `--chat-list chats.txt` 指定完整会话名，每行一个。按月和小时汇总。也能用 `--file wx messages.json` 导入带日期的导出文件。 |
| 本机应用 | 按需指定 `--use codex`、`--use antigravity`、`--use claude-code`、`--use chrome`、`--use safari`、`--use sms`、`--use photos`、`--use papers`、`--use notes`。部分来源只适用于 macOS 默认路径，应用版本和系统权限会影响可用性。 |
| 照片 | 默认只统计拍摄日期。另选一张照片可用 `--picture YYYY-MM-DD 文件.jpg`，需安装 Pillow。嵌入前去除图片元数据。 |
| 其他文件 | 支持日历 ICS、Spotify JSON、Apple 健康 XML、通用 CSV、TSV、JSON 和 JSONL。可按日期计算连续天数、同曲重听间隔与来源间的日期交集。 |
| 已有资料库 | 支持兼容的 Life Context 索引和 Alive 日计数快照。 |

本项目只提供本地统计工具、离线播放器和视频导出。预告中的个人经历、照片、配乐和定制镜头不随仓库分发。没有数据时不会生成虚构的经历。脚本不获取账号凭证，也不代为配置微信工具。聊天对象会传给本机工具，原文、姓名和交易金额不写入成片。日统计、选定的照片和视频仍可能涉及个人隐私，请在分享前检查。

不要把素材、成片、聊天清单、数据库或者凭据放在公开仓库中。
