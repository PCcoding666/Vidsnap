# VidSnap 中文上手指南

把课程、演讲或操作录屏整理成一份带截图和时间戳的 Markdown 笔记。你可以用任意 Markdown 编辑器打开它，也可以把整个笔记目录放进 Obsidian。

[English](../README.md) · [示例笔记](sample-note.md) · [开发文档](README.md)

## 第一次用

准备好 Git 和 Python 3.10 或更新版本。在 macOS 或 Linux 终端里运行下面的命令。已经有源码的人可以直接进入项目目录，从创建虚拟环境开始。

```sh
git clone --depth 1 https://github.com/PCcoding666/Vidsnap.git
cd Vidsnap
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
vidsnap demo
```

Windows PowerShell 可以用 `py -m venv .venv` 创建环境，用
`.\.venv\Scripts\Activate.ps1` 激活，再执行安装和演示命令。

先打开 **`vidsnap-demo/notes.md`**。点击时间戳可以查看对应的证据文件，打开同目录的 `trace.html` 可以回看执行过程。演示使用内置合成数据，安装完成后无需联网、密钥、显卡或视频。再跑一次请用新目录，例如 `vidsnap demo --output-dir demo-2`。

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
