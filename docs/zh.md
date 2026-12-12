# VidSnap 中文上手指南

教程写着“重试 3 次”，录屏里最后填的是几次？把录屏和步骤清单交给 VidSnap，它会找出候选截图，标注时间和读到的文字。你可以自己复查，也可以把结果交给 AI 助手。

[English](../README.md) · [接入 Agent](screen-evidence.md#connect-an-agent) · [示例笔记](sample-note.md) · [开发文档](README.md)

## 先试一次

装过 uv 的用户可以直接运行这行命令。

```sh
uvx --from git+https://github.com/PCcoding666/Vidsnap.git vidsnap verify --demo
```

演示用两条手写的模拟读数走一遍核对逻辑。它不读视频、不加载 OCR，也不需要密钥。用 pip 安装则需要 Git 和 Python 3.10 或更高版本。

```sh
git clone --depth 1 https://github.com/PCcoding666/Vidsnap.git
cd Vidsnap
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
vidsnap verify --demo
```

Windows PowerShell 中可以用 `py -m venv .venv` 创建环境，用
`.\.venv\Scripts\Activate.ps1` 激活。

## 让程序实际读一段录屏

先确认终端能运行 `ffmpeg -version` 和 `ffprobe -version`。在源码目录执行以下命令。

```sh
python -m pip install '.[screen]'
python examples/screen_demo.py
vidsnap verify vidsnap-example/workflow.mp4 --doc vidsnap-example/guide.md
```

第二行会在本机生成一段 9 秒的设置演示和一份故意写错的清单。打开 **`workflow-verify/evidence.md`**，看第 3 秒的截图。

| 清单 | 如何读结果 |
| --- | --- |
| `Mode=fast` | `match` 表示在采样画面中读到了相同的值 |
| `Retries=3` | `conflict` 提醒你复查第 3 秒的画面，实际示例写着 5 |
| `Region=west` | `unseen` 表示这次没找到证据，不能据此断定视频里没有 |
| `Workers=2` | `changed` 表示不同时刻读到了 2 和 4，建议看两张截图 |
| Apply changes | `review` 表示画面中出现了相关文字，是否真的点击仍需确认 |

## 换成自己的视频

用屏幕上的原文写 `guide.md`，每行一条。参数尽量写成 `重试次数=3`，也可以使用 Markdown 列表。每次最多 100 条。先移除录屏里的隐私和密钥，截图会保留整张画面。

```sh
vidsnap find "录屏.mp4" "选择模型"
vidsnap align "录屏.mp4" --steps guide.md
vidsnap verify "录屏.mp4" --doc guide.md --strict --json
```

- `find` 查一条屏幕文字。`align` 给整份清单配图。`verify` 还能用 `--strict` 检查是否每一项都匹配，任一项需要复查时，写完报告后返回退出码 3。
- 每次都会生成 `evidence.md`、`evidence.json` 和引用到的截图。用 `-o` 指定新目录。私有运行记录里的候选帧和 OCR 文本更多，不要公开上传。
- 默认最多读 48 帧，可用 `--frames` 调到 1–96。长视频容易漏掉短暂弹窗，可加 `--start 120 --end 150` 只查第 120 至 150 秒。
- 三个命令均在本机抽帧和识别，不调用云模型。`.[mcp]` 额外提供 stdio 工具，宿主 Agent 可能把返回内容交给它所使用的模型。参见 [MCP 和 Python 接入](screen-evidence.md)。

## 试用离线图文笔记

运行 `vidsnap demo`，打开 **`vidsnap-demo/notes.md`**。点击时间戳可以查看对应的示例文件，同目录的 `trace.html` 可以回看执行过程。这里使用内置合成数据。再跑一次请指定新目录，例如 `vidsnap demo --output-dir demo-2`。

## 生成自己的第一份笔记

先确认终端里能运行 `ffmpeg -version` 和 `ffprobe -version`。macOS 上已安装 Homebrew 的用户可以运行 `brew install ffmpeg`。

视频从本地读取。处理带声音的视频时，音频会分段发往百炼做语音识别。选取的画面和文字会发送给配置的模型，可能产生费用。请先确认有权处理视频中的人声、画面和资料。

### 只用一把百炼密钥

下面的 Bash 或 Zsh 命令明确选择 DashScope。粘贴密钥时终端不会显示字符，按回车继续。密钥只放在本地环境变量里。

```sh
export VIDSNAP_QWEN_ENDPOINT=dashscope
printf '请输入百炼密钥（输入不回显） '
read -rs VIDSNAP_DASHSCOPE_API_KEY
export VIDSNAP_DASHSCOPE_API_KEY
```

把下一行里的文件名换成你的视频路径。路径包含空格时保留引号。

```sh
vidsnap note "课程.mp4"
```

输出默认使用简体中文。想要英文，可以运行 `vidsnap note "课程.mp4" --language en -o english-notes`。程序只接受本地文件，输出目录必须是新目录，已有笔记会原样保留。

### 已经有 Token Plan

默认使用 `qwen3.8-max` 和 `token-plan`。用 `VIDSNAP_QWEN_API_KEY` 配置写作密钥，有音轨时还要用 `VIDSNAP_DASHSCOPE_API_KEY` 配置语音识别密钥。之前选过 DashScope 的话，先运行 `export VIDSNAP_QWEN_ENDPOINT=token-plan`。不同命令的密钥规则见[提供商说明](providers.md)。

## 去哪里看结果

| 文件或目录 | 用途 |
| --- | --- |
| `课程-notes/notes.md` | 标题、要点、分节说明、图注和总结 |
| `课程-notes/images/` | 笔记引用的截图。移动笔记时带上整个文件夹 |
| `run/<id>/` | 本次运行的私有记录，可能含完整音频片段、转写和采样帧 |
| `run/index.jsonl` | 本机运行索引。用 `vidsnap runs list` 查看 |

如果要分享笔记，先核对人名、数字、截图和图注，再检查正文与图片中的隐私信息。截图时间来自实际采样帧。短暂出现的画面可能被跳过，程序也无法保证每段文字都准确。运行目录和索引留在本机。可以通过 `--runs-root` 单独指定存放位置。

## 出错时怎么查

- **找不到 note 命令**　确认已激活刚建的环境，进入源码目录重新执行 `python -m pip install .`，再看 `vidsnap --help`。旧版 v0.1.1 没有这条命令。
- **目录已存在**　加上 `-o 新目录名`，不要把私有记录和笔记导出到同一目录。
- **BLOCKED**　先核对所选端点和对应密钥。有声音的视频需要百炼语音识别权限。
- **FAILED、PARTIAL 或 EXHAUSTED**　找到终端打印的 `Run` 路径，用 `vidsnap trace export "实际路径" -o trace.html` 导出执行过程。确认出错步骤后再重试，避免重复产生费用。

只想做图文文章或访谈稿时，还可以用 [article 和 interview](../README.md#more-workflows)。
