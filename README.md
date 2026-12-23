<div align="center">

# rime rag

Lightweight terminology and RAG sidecar plugin for Rime (Weasel + rime-ice) with Lua hooks, Pinyin prefix search, and hot-reload.

<hr>

</div>

**English** | [中文](README_zh-CN.md)

## Demo

![](assets/demo.gif)

## Overview

This plugin uses lightweight Lua hooks, a standalone Python sidecar process, and asynchronous candidate refresh to look up external terminology under the `ur` prefix and commit matching terms directly.

The plugin mounts as an independent patch: it does not modify the stock `rime-ice` schema files.
Installing copies three Lua modules and writes a `rime_ice.custom.yaml` patch; uninstalling removes the hooks and backs up the patch file.

## Features

| Feature | Description | Default |
| --- | --- | --- |
| `ur` prefix | Active only in Chinese mode (e.g., `urfxc` -> `反向传播`); passes through in ASCII mode | `^ur[a-z0-9_-]*$` |
| Mixed Pinyin index | Matches exact or prefix initials (`fxcb` / `fxc`), full Pinyin prefixes (`fanxiang`), mixed syllable prefixes (`fanxcb`), and ASCII aliases (`bp`, `lora`, `rag`) | ON |
| Built-in demo glossary | Ships with 100 AI, deep learning, RAG, and systems engineering terms for immediate testing | `data/demo_terms.json` |
| Fallback KB | Falls back to `fallback_kb` with a log warning when `active_kb` is missing or unreadable | `demo` |
| Config hot-reload | Watches `config.json` and reloads the index on save; Lua clears its cache automatically without restarting the sidecar or redeploying Rime | every 0.5 s |
| Async candidate refresh | Uses file IPC and Win32 `SendInput(VK_F24)` to refresh the candidate window; `Tab` triggers a manual refresh in elevated UAC windows | `F24` ON |
| Windowless autostart | Runs in the background via `pythonw.exe` at user login with a Win32 named mutex to prevent duplicate instances | `pythonw.exe` |
| Pluggable source interface | Exposes `BaseKnowledgeSource` in the sidecar for custom JSON glossaries or external RAG backends | `term_file` |

## Requirements

- Windows 10 / 11 (x64)
- **Weasel 0.18+** with **rime-ice (full Pinyin)**
- **Python 3.10+**
- Two runtime packages: `pypinyin` and `watchdog` (installed into a local `.venv` by the installer)

## Install and uninstall

### Install

1. Clone or download this repository to any local directory (for example, `D:\Desktop\rime_rag`).
2. Run **`install.bat`** (or `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1`):
   - creates a local `.venv` and installs `pypinyin` and `watchdog` from `requirements.txt`;
   - copies `config.example.json` to `config.json` if absent (defaulting `active_kb` to `demo`);
   - copies `rime_rag_*.lua` to `%APPDATA%\Rime\lua\` and creates `%APPDATA%\Rime\rime_ice.custom.yaml` if absent (existing custom files are left untouched);
   - registers login autostart and starts the sidecar in the background.
3. Right-click the Weasel tray icon and select **Re-deploy**.

Switch to Chinese mode in `rime-ice` and test:

- `urfxc` -> `反向传播 [RAG]`
- `urzzy` -> `自注意力机制 [RAG]`
- `urqks` -> `前馈神经网络 [RAG]`
- `urlora` -> `低秩适配 [RAG]`
- `urrag` -> `检索增强生成 [RAG]`

To skip login autostart, run `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -NoAutostart`.

### Uninstall

Run **`uninstall.bat`** (or `scripts\uninstall.ps1`), then right-click the Weasel tray icon and select **Re-deploy**.

## Configuring your own knowledge base or RAG

The sidecar reads **`config.json`** in the repository root (see `config.example.json` for the template).
Relative paths resolve against the directory containing `config.json`.

### Option A: JSON glossary

1. Create a JSON file (for example, `data/my_terms.json` or any absolute path):
   ```json
   [
     {"term": "反向传播", "aliases": ["bp", "backprop"], "weight": 100},
     {"term": "知识蒸馏", "aliases": ["distill"], "weight": 90}
   ]
   ```

2. Register it in `config.json` and point `active_kb` to it:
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

The sidecar reloads the updated file within about 0.5 s; neither restarting the sidecar nor redeploying Rime is required.

### Option B: Custom RAG or database adapter

Add a Python module under `sidecar/sources/` that subclasses `BaseKnowledgeSource` and implements `load_terms()`:

```python
from sidecar.sources.base import BaseKnowledgeSource, TermEntry


class CustomRAGSource(BaseKnowledgeSource):
    def load_terms(self) -> list[TermEntry]:
        # Load or extract domain terms from your RAG backend, vector store, or database
        return [
            TermEntry(term="反向传播", aliases=["bp"], weight=100.0),
        ]
```

Register the class in `SOURCE_REGISTRY` inside `sidecar/main.py`:

```python
SOURCE_REGISTRY = {
    "term_file": TermFileSource,
    "my_rag": CustomRAGSource,
}
```

Add a matching entry with `"type": "my_rag"` in `config.json` and restart the sidecar.
No changes to the Rime Lua files are needed.

### Candidate tag

Set `candidate_tag` in `config.json`:

- `"RAG"` (default): appends `[RAG]` to each candidate
- any custom short label (such as `"KB"`): appends `[KB]`
- `""`: uses each term's own `comment` field if set, or falls back to `[RAG]`

## Scripts and debugging

```powershell
# Restart the background sidecar
powershell -ExecutionPolicy Bypass -File .\scripts\restart_sidecar.ps1

# Run in the foreground with verbose logs
powershell -ExecutionPolicy Bypass -File .\scripts\restart_sidecar.ps1 -Foreground

# Stop the background sidecar
powershell -ExecutionPolicy Bypass -File .\scripts\stop_sidecar.ps1

# Enable or disable login autostart
powershell -ExecutionPolicy Bypass -File .\scripts\enable_autostart.ps1 -StartNow
powershell -ExecutionPolicy Bypass -File .\scripts\disable_autostart.ps1 -StopNow

# Run a single query from the command line
.\.venv\Scripts\python.exe -m sidecar.main --once-query fxc
```

Logs are written to `%LOCALAPPDATA%\rime_rag\sidecar.log`.

## Repository layout

```text
config.example.json            configuration template
install.bat                    one-click installer entry
uninstall.bat                  one-click uninstaller entry
pyproject.toml                 Python package metadata and runtime dependencies
requirements.txt               runtime dependencies
data/
  demo_terms.json              built-in 100-term AI/CS demo glossary
rime/
  rime_ice.custom.patch.yaml   rime-ice patch snippet
  lua/
    rime_rag_core.lua          file IPC, minimal UTF-8 JSON codec, and short cache
    rime_rag_processor.lua     VK_F24 refresh handler and Tab fallback
    rime_rag_translator.lua    ur<query> candidate translator
sidecar/
  main.py                      sidecar daemon, registry, hot-reload, and fallback
  index.py                     bucketed in-memory Pinyin and alias index
  protocol.py                  IPC schemas, atomic file I/O, and path resolution
  notifier.py                  Win32 x64 SendInput(VK_F24) wakeup helper
  single_instance.py           Win32 named-mutex single-instance guard
  sources/
    base.py                    BaseKnowledgeSource interface and TermEntry
    term_file.py               JSON / TSV term file adapter
scripts/
  setup.ps1, uninstall.ps1     installer and uninstaller logic
  install_rime_files.ps1       copies Lua hooks and patch into %APPDATA%\Rime
  start_sidecar.pyw            windowless background launcher
  restart_sidecar.ps1          restarts the sidecar
  stop_sidecar.ps1             stops the sidecar
  enable_autostart.ps1         registers login autostart shortcut
  disable_autostart.ps1        removes login autostart shortcut
```

## Known limitations

- **Elevated (UAC) windows**: Windows UIPI blocks `SendInput(VK_F24)` from a non-elevated sidecar when an administrator window holds focus.
  Press `Tab` or continue typing to pull ready results.
- **Double Pinyin (Shuangpin)**: `ur` does not collide with any full-Pinyin syllable, but it maps to a valid syllable in some Shuangpin layouts (such as Xiaohe, where `u=sh` and `r=uan`).
  Shuangpin users should change the prefix in `rime_ice.custom.yaml` and `rime_rag_*.lua`.
- **Existing `rime_ice.custom.yaml`**: the installer does not overwrite an existing custom file.
  Merge `rime/rime_ice.custom.patch.yaml` manually, or pass `-ForcePatch`.

## License

GPL-3.0; see [LICENSE](LICENSE).

## Acknowledgements

[Linux Do](https://linux.do/)