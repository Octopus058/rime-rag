<div align="center">

# rime rag

适用于 Rime（小狼毫 + rime-ice）的轻量级术语和 RAG 辅助插件，支持 Lua 钩子、拼音前缀搜索及热重载。

<hr>

</div>

[English](README.md) | **中文**

## 演示

![](assets/demo.gif)

## 概况

本项目采用 **Lua 轻量钩子 + 独立 Python Sidecar + 异步结果注入** 架构，通过 `ur` 前缀检索外部术语并直接上屏。

插件以独立补丁方式挂载，不修改雾凇拼音原方案文件。
安装仅复制三个 Lua 模块并生成 `rime_ice.custom.yaml` 补丁；卸载时移除钩子并备份补丁文件。

## 特性

| 功能 | 说明 | 默认值 |
| --- | --- | --- |
| `ur` 触发前缀 | 仅在中文模式下生效（如 `urfxc` -> `反向传播`），英文模式自动透传 | `^ur[a-z0-9_-]*$` |
| 混合拼音索引 | 支持首字母精确/前缀（`fxcb` / `fxc`）、全拼前缀（`fanxiang`）、音节混合简拼（`fanxcb`）与英文缩写别名（`bp`、`lora`、`rag`） | 开启 |
| 内置示例术语库 | 仓库自带 100 条 AI、深度学习、RAG 与系统工程常见术语，安装后可直接测试 | `data/demo_terms.json` |
| 兜底回退 | `active_kb` 路径不存在或读取失败时，自动回退到 `fallback_kb` 并写入日志提示 | `demo` |
| 配置热重载 | 修改 `config.json` 并保存后，Sidecar 自动切换索引且 Lua 清空缓存，无需重启进程或重新部署 Rime | 每 0.5 s |
| 异步结果注入 | 通过文件 IPC 与 Win32 `SendInput(VK_F24)` 刷新候选框；UAC 提权窗口下可按 `Tab` 手动刷新 | `F24` 开启 |
| 无窗自启 | 通过 `pythonw.exe` 在用户登录时后台启动，并使用 Win32 命名互斥锁防止多开 | `pythonw.exe` |
| 可插拔接口 | Sidecar 暴露 `BaseKnowledgeSource` 抽象接口，可接入自定义 JSON 词表或外部 RAG 后端 | `term_file` |

## 环境要求

- Windows 10 / 11（x64）
- **Rime 小狼毫（Weasel）0.18+**，已安装 **雾凇拼音（`rime_ice` 全拼）**
- **Python 3.10+**
- 两个运行依赖：`pypinyin` 与 `watchdog`（安装脚本会自动装入本地 `.venv`）

## 一键安装与卸载

### 安装

1. 克隆或下载本仓库到任意本地目录（例如 `D:\Desktop\rime_rag`）。
2. 双击运行 **`install.bat`**（或在 PowerShell 执行 `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1`）：
   - 创建本地 `.venv` 并按 `requirements.txt` 安装 `pypinyin` 与 `watchdog`；
   - 若根目录没有 `config.json`，自动从 `config.example.json` 复制（默认 `active_kb` 为 `demo`）；
   - 复制 `rime_rag_*.lua` 到 `%APPDATA%\Rime\lua\`，并在 `%APPDATA%\Rime\rime_ice.custom.yaml` 不存在时写入补丁（已有文件保持不动）；
   - 注册开机无窗自启并在后台启动 Sidecar。
3. 右键系统托盘小狼毫图标，点击 **「重新部署」**。

切到雾凇**中文模式**，在任意输入框测试：

- `urfxc` -> `反向传播 [RAG]`
- `urzzy` -> `自注意力机制 [RAG]`
- `urqks` -> `前馈神经网络 [RAG]`
- `urlora` -> `低秩适配 [RAG]`
- `urrag` -> `检索增强生成 [RAG]`

如不需要开机自启，运行 `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -NoAutostart`。

### 卸载

双击运行 **`uninstall.bat`**（或执行 `scripts\uninstall.ps1`），再右键小狼毫点击 **「重新部署」** 即可。

## 配置自己的知识库 / 接入 RAG

Sidecar 读取仓库根目录的 **`config.json`**（模板见 `config.example.json`）。
相对路径均基于 `config.json` 所在目录解析。

### 方式 A：使用自己的 JSON 术语表

1. 准备一个 JSON 文件（例如 `data/my_terms.json` 或任意绝对路径）：
   ```json
   [
     {"term": "反向传播", "aliases": ["bp", "backprop"], "weight": 100},
     {"term": "知识蒸馏", "aliases": ["distill"], "weight": 90}
   ]
   ```

2. 在 `config.json` 的 `knowledge_bases` 中登记，并将 `active_kb` 指向该条目：
   ```json
   {
     "active_kb": "my_terms",
     "fallback_kb": "demo",
     "candidate_tag": "RAG",
     "knowledge_bases": {
       "demo": {
         "type": "term_file",
         "display_name": "Built-in Demo",
         "path": "data/demo_terms.json"
       },
       "my_terms": {
         "type": "term_file",
         "display_name": "My Glossary",
         "path": "data/my_terms.json"
       }
     }
   }
   ```

保存 `config.json` 后约 0.5 s 自动热重载，无需重启 Sidecar 或重新部署 Rime。

### 方式 B：接入自定义 RAG / 外部数据库

在 `sidecar/sources/` 下新增一个 Python 模块，继承 `BaseKnowledgeSource` 并实现 `load_terms()`：

```python
from sidecar.sources.base import BaseKnowledgeSource, TermEntry


class CustomRAGSource(BaseKnowledgeSource):
    def load_terms(self) -> list[TermEntry]:
        # 从你的 RAG、向量库或数据库读取或抽取领域术语
        return [
            TermEntry(term="反向传播", aliases=["bp"], weight=100.0),
        ]
```

在 `sidecar/main.py` 的 `SOURCE_REGISTRY` 中注册：

```python
SOURCE_REGISTRY = {
    "term_file": TermFileSource,
    "my_rag": CustomRAGSource,
}
```

在 `config.json` 中新增对应条目并设置 `"type": "my_rag"`，重启 Sidecar 即可；Rime Lua 文件无需改动。

### 自定义候选标签

在 `config.json` 中调整 `candidate_tag`：

- `"RAG"`（默认）：候选条统一显示 `[RAG]`
- 自定义短标签（如 `"KB"`）：显示 `[KB]`
- `""`：优先显示术语自带的 `comment`，若为空则回退显示 `[RAG]`

## 日常脚本与调试

```powershell
# 重启后台无黑窗 Sidecar
powershell -ExecutionPolicy Bypass -File .\scripts\restart_sidecar.ps1

# 前台调试运行
powershell -ExecutionPolicy Bypass -File .\scripts\restart_sidecar.ps1 -Foreground

# 仅停止后台 Sidecar
powershell -ExecutionPolicy Bypass -File .\scripts\stop_sidecar.ps1

# 开启 / 关闭开机静默自启
powershell -ExecutionPolicy Bypass -File .\scripts\enable_autostart.ps1 -StartNow
powershell -ExecutionPolicy Bypass -File .\scripts\disable_autostart.ps1 -StopNow

# 单次命令行测试查询
.\.venv\Scripts\python.exe -m sidecar.main --once-query fxc
```

运行日志写入 `%LOCALAPPDATA%\rime_rag\sidecar.log`。

## 仓库结构

```text
config.example.json            配置模板
install.bat                    一键安装入口
uninstall.bat                  一键卸载入口
pyproject.toml                 Python 项目元数据与最小依赖
requirements.txt               运行依赖列表
data/
  demo_terms.json              内置 100 条 AI / CS 示例术语库
rime/
  rime_ice.custom.patch.yaml   雾凇拼音补丁
  lua/
    rime_rag_core.lua          文件 IPC、零依赖 UTF-8 JSON 编解码与短缓存
    rime_rag_processor.lua     捕获 VK_F24 静默刷新与 Tab 兜底
    rime_rag_translator.lua    响应 ur<query> 片段并输出候选
sidecar/
  main.py                      Sidecar 守护进程、注册表、热重载与兜底逻辑
  index.py                     内存分桶拼音倒排索引与多档打分
  protocol.py                  IPC 数据结构、原子读写与路径解析
  notifier.py                  Win32 x64 SendInput(VK_F24) 唤醒封装
  single_instance.py           Win32 命名互斥锁单实例保护
  sources/
    base.py                    BaseKnowledgeSource 抽象接口与 TermEntry
    term_file.py               通用 JSON / TSV 术语文件适配器
scripts/
  setup.ps1, uninstall.ps1     安装 / 卸载实现
  install_rime_files.ps1       仅同步 Rime Lua 钩子与补丁
  start_sidecar.pyw            无黑窗后台启动入口
  restart_sidecar.ps1          一键重启 Sidecar
  stop_sidecar.ps1             精准停止 Sidecar
  enable_autostart.ps1         注册用户开机自启
  disable_autostart.ps1        移除用户开机自启
```

## 已知限制

- **UAC 提权窗口**：前台焦点为管理员权限窗口、而 Sidecar 以普通用户运行时，Windows UIPI 会拦截 `SendInput(VK_F24)` 自动唤醒。
  此时按 `Tab` 或继续按键即可拉取已就绪结果。
- **双拼方案**：`ur` 在全拼下不与任何音节冲突，但在部分双拼方案（如小鹤双拼 `u=sh`、`r=uan`）会与正常音节重叠。
  双拼用户需在 `rime_ice.custom.yaml` 与 `rime_rag_*.lua` 中更换前缀。
- **已存在 `rime_ice.custom.yaml`**：安装脚本不会覆盖已有配置文件，请按 `rime/rime_ice.custom.patch.yaml` 手动合并，或传入 `-ForcePatch`。

## License

GPL-3.0，详见 [LICENSE](LICENSE)。

## 鸣谢

[Linux Do](https://linux.do/)