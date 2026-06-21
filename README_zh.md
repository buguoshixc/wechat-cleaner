# wechat-dedup —— 微信重复文件自动清理工具

> 自动扫描并清理微信电脑版重复下载的文件

[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-40%20passed-brightgreen.svg)](tests/)

## 为什么需要这个工具？

微信电脑版会自动下载聊天中的文件。当同一个文件被多次发送/接收时，Windows 会在文件名后加上 `(1)`、`(2)` 等后缀，形成重复文件：

```
📁 微信下载目录/
├── 📄 项目方案.pdf        ← 原始文件
├── 📄 项目方案(1).pdf     ← 重复！内容完全一样
├── 📄 项目方案(2).pdf     ← 重复！内容完全一样
├── 📄 月度报表.xlsx       ← 原始文件
└── 📄 月度报表(1).xlsx    ← 重复！内容完全一样
```

这些文件日积月累会占用大量磁盘空间。`wechat-dedup` 帮你一键扫描并安全清理。

## 特性

- 🔍 **自动发现微信目录** — 无需手动指定路径
- 🎯 **双重验证** — 文件名 + SHA-256 哈希，绝不误删
- 🗑️ **安全删除** — 默认只预览不删除，推荐使用回收站模式
- 📊 **多种输出** — 表格 / JSON / CSV
- ⏰ **定时任务** — 安装 Windows 计划任务，每天自动清理
- 🌏 **完美支持中文** — 中文文件名、路径完全兼容

## 安装

### 方式 A：pip 安装（推荐）

```bash
git clone https://github.com/buguoshixc/wechat-cleaner.git
cd wechat-dedup
pip install -e .
```

### 方式 B：下载 exe（无需 Python）

从 [Releases 页面](https://github.com/buguoshixc/wechat-cleaner/releases) 下载 `wechat-dedup.exe`。

## 快速开始

```bash
# 自动探测微信目录，预览重复文件（安全，不删除任何东西）
wechat-dedup scan
```

输出示例：

```
WeChat Duplicate File Cleaner v1.0.0
Scan paths: C:\Users\xxx\Documents\WeChat Files\wxid_xxx\FileStorage\File

======================================================================
  WeChat Duplicate File Report
======================================================================

  Files scanned:        1,247
  Duplicate groups:     38
  Total duplicates:     52
  Wasted space:         185.4 MB

--- Confirmed Duplicates (safe to delete) ---

  [KEEP]  项目方案.pdf
  [DEL]    项目方案(1).pdf
  [DEL]    项目方案(2).pdf
           (2 duplicate(s), 1.2 MB each)
           SHA-256: a1b2c3d4...

  [KEEP]  月度报表.xlsx
  [DEL]    月度报表(1).xlsx
           (1 duplicate(s), 500.0 KB each)
           SHA-256: e5f6g7h8...

──────────────────────────────────────────────────────────────────────
  Total recoverable: 185.4 MB across 52 files

  Run with --use-trash to move these to Recycle Bin.
  Run with --permanent to permanently delete them.
```

## 使用指南

### 删除重复文件

```bash
# 移入回收站（可恢复，最推荐）
wechat-dedup scan --use-trash

# 自动确认，跳过询问
wechat-dedup scan --use-trash -y

# 永久删除（不可恢复，谨慎使用）
wechat-dedup scan --permanent -i
```

### 手动指定目录

```bash
wechat-dedup scan --paths "D:\Documents\WeChat Files"
```

### 不同输出格式

```bash
wechat-dedup scan --output json   # JSON 格式，方便脚本处理
wechat-dedup scan --output csv    # CSV 格式，可用 Excel 打开
```

### 设置定时自动清理

```bash
# 一键安装每天凌晨 2:00 的自动清理任务
wechat-dedup schedule --install

# 自定义时间
wechat-dedup schedule --install --time "03:00"

# 查看任务状态
wechat-dedup schedule --status

# 卸载
wechat-dedup schedule --uninstall
```

## 核心原理

### 两层检测，确保不误删

**第 1 层：文件名匹配**

识别微信产生的 `文件名(N).扩展名` 格式：

```
报告.pdf  ← 原始文件
报告(1).pdf  → 规范名：报告.pdf → 候选重复
报告(2).pdf  → 规范名：报告.pdf → 候选重复
```

**第 2 层：内容哈希验证**

SHA-256 计算文件内容哈希，只有完全一致才确认重复：

```
报告(1).pdf → SHA-256 = abc123... → 与原始一致 ✓ → 确认真重复
报告(2).pdf → SHA-256 = abc123... → 与原始一致 ✓ → 确认真重复
报告(3).pdf → SHA-256 = def456... → 与原始不同 ✗ → 保留不删
```

这样即使有人工命名的 `xxx(1).pdf` 也不会被误删。

## 配置文件

复制 `config.example.json` 为 `config.json`：

```json
{
    "scan_paths": [],
    "exclude_patterns": ["Msg/**", "Config/**", "*.db"],
    "retention_rule": "keep_original",
    "deletion": {
        "method": "dry_run",
        "confirm_each": true
    },
    "hash_verification": {
        "enabled": true,
        "algorithm": "sha256",
        "chunk_size": 65536
    }
}
```

### 保留规则说明

| 值 | 含义 |
|----|------|
| `keep_original` | 保留不带 `(N)` 后缀的文件 |
| `keep_smallest_index` | 保留 `(N)` 号最小的 |
| `keep_newest` | 保留修改时间最新的 |
| `keep_largest` | 保留文件体积最大的 |

### 排除规则

支持两种模式：
- `目录/**` — 排除整个目录（如 `Msg/**` 排除微信消息数据库目录）
- `*.扩展名` — 排除特定类型文件（如 `*.db` 排除数据库文件）

## 常见问题

### 运行 `wechat-dedup scan` 提示找不到微信目录？

手动指定路径：
```bash
wechat-dedup scan --paths "你的微信下载目录"
```

微信文件下载目录通常在：
- `C:\Users\<用户名>\Documents\WeChat Files\<微信号>\FileStorage\File`
- `D:\Documents\WeChat Files\<微信号>\FileStorage\File`

### 删除后能恢复吗？

如果使用 `--use-trash`，文件会进入 Windows 回收站，可以恢复。使用 `--permanent` 则不可恢复。

### 会不会误删我的正常文件？

不会。工具通过两层验证（文件名模式 + 内容哈希），只有同时满足两个条件才会判定为重复。

### 如何跳过某些目录？

```bash
wechat-dedup scan --exclude "Video/**" "Image/**" "Thumb/**"
```

## 开发

```bash
# 安装开发依赖
pip install -e ".[dev]"

# 运行测试
pytest tests/ -v

# 查看帮助
wechat-dedup --help
```

## 项目结构

```
wechat-dedup/
├── pyproject.toml              # 项目元数据与依赖
├── config.example.json         # 配置模板
├── README.md                   # 英文文档
├── README_zh.md                # 中文文档（本文件）
├── LICENSE                     # MIT 许可证
├── src/wechat_dedup/
│   ├── cli.py                  # CLI 主入口
│   ├── scanner.py              # 文件扫描 + 微信目录自动发现
│   ├── hasher.py               # SHA-256 内容哈希
│   ├── remover.py              # 安全删除（预览/回收站/永久）
│   ├── reporter.py             # 报告输出
│   ├── config.py               # 配置加载
│   └── scheduler.py            # Windows 计划任务
├── tests/                      # 单元测试
├── scripts/
│   └── install_scheduled_task.ps1  # 计划任务安装脚本
└── .gitignore
```

## License

MIT License — 详见 [LICENSE](LICENSE) 文件。
