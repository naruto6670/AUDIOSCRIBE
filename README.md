# AudioScribe

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Whisper faster-whisper](https://img.shields.io/badge/ASR-faster--whisper-10B981)](https://github.com/SYSTRAN/faster-whisper)
[![Speaker Diarization CAM++](https://img.shields.io/badge/Diarization-3D--Speaker%20CAM%2B%2B%20ONNX-F59E0B)](https://github.com/modelscope/3D-Speaker)
[![License MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

一款面向 Windows 的轻量级桌面工具：**直接内录电脑播放的系统声音**或**拖入本地音视频文件**，利用本机 NVIDIA GPU 完全离线转写为带时间戳与说话人区分（`Speaker 1 / Speaker 2`）的高可读性文稿，并同步导出轻量 MP3 与多格式文本。

适合场景：无法直接下载音频的网页播客/互动音频（如 NotebookLM）、外网课程、线上会议、本地采访录音与视频字幕提取。

### 双套独立可实时切换 UI 风格
软件内置两套完全不同气质的桌面主题，可在右上角工具栏**一键无重启切换**：

| 仿 macOS（浅色 / 深色） | 原创「磁带工坊」Studio Tape（博朗硬件 × 纸本杂志风） |
| :---: | :---: |
| ![AudioScribe macOS](docs/preview.png) | ![AudioScribe Studio Tape](docs/preview_studio.png) |

---

## 核心特性

- **Windows WASAPI Loopback 无杂音内录**：直接捕获扬声器/耳机输出的系统声音，不录麦克风环境噪音，带实时 dB 音量电平条。
- **支持拖入本地音视频文件**：直接拖拽或导入 `.mp3` / `.mp4` / `.wav` / `.m4a` / `.mkv` / `.mov` / `.webm` / `.flac` 等文件进行离线转写，不改动原文件。
- **边录边看 + 录完高精度精校**：
  - 录制中按语义停顿实时滚动输出字幕；
  - 停止后自动执行带 Silero VAD 与完整上下文的 `faster-whisper` 高精度全篇精校，保持规范标点与大小写，并过滤静音尾部幻觉。
- **轻量纯 ONNX 音色识别（说话人区分）**：
  - 集成中英双语 **3D-Speaker CAM++ ONNX** 声纹模型（仅约 28 MB，无需安装 PyTorch、无需 Hugging Face Token）；
  - 结合词级时间戳按句聚类，支持「自动识别人数 / 2 人 / 3 人 / 4 人」，换人说话自动分段并展示彩色说话人徽章。
- **智能排版与一站式导出**：
  - 自动合并被截断的半句，按说话人与自然停顿分段输出；
  - 一次生成 `audio.mp3`（FFmpeg VBR 压缩，仅内录模式）、`transcript.md`、`transcript.txt`、`transcript.srt`。
- **播后静音自动停止**：开启后仅在检测到有效语音播放之后才开始静音倒计时（默认 15 秒），长播客播完自动停录、精校并保存。
- **零全局 CUDA 配置 & 不占 C 盘**：
  - 自动加载虚拟环境内安装的 `nvidia-cublas-cu12` / `nvidia-cudnn-cu12` 运行库（无 GPU 时自动回退 CPU `int8`）；
  - 所有模型与缓存均固定在项目目录 `./models/` 下，内置 `hf-mirror.com` 镜像加速与自动回退。

---

## 快速开始

### 环境要求
- Windows 10 / 11（64 位）
- Python 3.12+
- [FFmpeg](https://ffmpeg.org/)（已加入系统 `PATH`，用于压制 MP3 与兜底解码）
- 推荐配备 NVIDIA GPU（如 RTX 30/40 系列，显存 ≥ 4 GB）；无独立显卡也可自动使用 CPU 模式运行

### 安装步骤

推荐使用 [uv](https://docs.astral.sh/uv/) 创建隔离虚拟环境：

```powershell
git clone https://github.com/naruto6670/AUDIOSCRIBE.git
cd AUDIOSCRIBE

# 1. 创建独立虚拟环境
uv venv --python 3.12 .venv

# 2. 安装依赖（国内用户可附加清华源加速）
uv pip install --python .\.venv\Scripts\python.exe --default-index https://pypi.tuna.tsinghua.edu.cn/simple -e ".[dev]"
```

也可以直接使用标准 `pip`：

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

### 启动运行

- **日常使用（无黑框）**：双击根目录的 **`启动语音转写.bat`**
- **调试排错（带控制台日志）**：双击 **`启动语音转写(调试终端).bat`**
- **命令行启动**：
  ```powershell
  .\.venv\Scripts\python.exe -m audio_scribe
  ```

---

## 使用指南

### 方式一：内录电脑播放的网页/系统声音
1. 在顶部选择当前出声的 **播放设备**（默认自动选中 Windows 默认播放设备；插拔耳机后点「刷新设备」）。
2. 按需选择识别语言（`自动检测 / 英文 / 中文`）、模型（推荐 `large-v3-turbo`）及「音色区分说话人」。
3. 点击 **「● 开始录制」** 后播放网页音频（首次运行会自动下载模型至 `./models/`，之后启动直接复用本地缓存）。
4. 播完等待静音自动停止，或手动点击 **「■ 停止并保存」**，精校完成后点击 **「打开输出文件夹」** 即可查看 `audio.mp3` 与三份文稿。

### 方式二：直接转写本地 MP3 / MP4 等文件
- 将本地音频或视频文件直接**拖进软件窗口**，或点击 **「导入 MP3/MP4」** 按钮选择文件。
- 转写完成后文稿保存在 `./outputs/YYYY-MM-DD_HHMMSS_原文件名/` 下，原文件保持不变。
- 若想切换语言或锁定说话人人数，修改设置后直接点 **「重新高精度精校」** 即可重跑。

---

## 项目结构

```text
AUDIOSCRIBE/
├── pyproject.toml                  # 项目配置与依赖声明
├── 启动语音转写.bat                 # Windows 双击无黑框启动脚本
├── 启动语音转写(调试终端).bat        # 带终端日志的启动脚本
├── docs/
│   ├── preview.png                 # 仿 macOS 界面预览图
│   └── preview_studio.png          # 原创「磁带工坊」界面预览图
├── src/audio_scribe/
│   ├── __main__.py                 # GUI 启动入口
│   ├── config.py                   # 配置管理与 JSON 持久化
│   ├── cuda_env.py                 # Windows CUDA/cuDNN DLL 自动发现与设备检测
│   ├── audio_capture.py            # WASAPI Loopback 采集、电平计算与 16kHz 重采样
│   ├── vad_chunker.py              # 实时语音分段与播后静音自动停止状态机
│   ├── transcriber.py              # faster-whisper 推理引擎（含 PyAV 19+ 兼容解码）
│   ├── diarizer.py                 # 3D-Speaker CAM++ ONNX 声纹提取与说话人聚类
│   ├── text_formatter.py           # 静音幻觉过滤、合句与按说话人分段排版
│   ├── exporter.py                 # FFmpeg MP3 压制与 MD/TXT/SRT 导出
│   ├── controller.py               # Qt 业务状态机与后台线程调度
│   └── ui/
│       ├── themes.py               # 独立双主题系统（macOS 浅/深色 + 磁带工坊）
│       ├── mac_widgets.py          # 双风格自绘控件（录音键、拨动开关、硬件状态灯）
│       ├── level_meter.py          # 双模式电平可视化（滚动波形 / 分段硬件 LED VU 表）
│       └── main_window.py          # PySide6 双栏主界面（支持文件拖拽与实时换肤）
└── tests/                          # 单元测试套件（pytest）
```

---

## 运行测试

```powershell
.\.venv\Scripts\pytest.exe -v tests
```

---

## 致谢与许可

本项目基于 [MIT License](LICENSE) 开源，核心能力得益于以下优秀开源项目：
- [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker) & [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
- [s0d3s/PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch)
- [PySide6 (Qt for Python)](https://doc.qt.io/qtforpython-6/)
