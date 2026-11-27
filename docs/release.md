# 发版 SOP（v2.1.3 起，agent 支持冻结形态）

> 2026-11-27 补写：此前 `scripts/README.md` 引用本文件但它不存在，发版流程只散落在
> 历次对话与脚本注释里。本文把当天实机验证过的流程固化下来，换人/换机照此执行。

## 0. 前置闸门（顺序执行，任一不过别打包）

```cmd
conda activate maaeov
cd /d D:\AutoGame\MaaEOV

python scripts\verify_feature.py          :: RESULT: ALL_OK
python scripts\check_graph.py --strict    :: PASS
python scripts\check_levels.py            :: OK
python -m unittest discover -s tests      :: OK
```

另外确认：`interface.json` 的 `version` 与计划发布的 tag 一致（CI 侧也会校验）；
`git status` 干净。

## 1. 选 agent 形态

```cmd
python scripts\agent_mode.py --show
```

- **解释器形态**（平时）：改完 `agent/*.py` 直接打包，OTA 包 ~22 MB。
  前提：`python/` 存在（打包脚本会校验）。
- **冻结形态**（发版/要摆脱内嵌解释器依赖）：OTA 包 ~71 MB。
  必须先 `python scripts\build_agent.py --install`（构建后自动冒烟），
  否则打包直接中止；`agent/*.py` 比 exe 新会收到警告。

切换只改 `interface.json` 的 `agent` 块，两个打包脚本据此自动适配。

## 2. 打包

```cmd
python scripts\package_full.py
```

- 输出目录优先级：`--out DIR` > 环境变量 `MAAEOV_OUT` > 项目根 `build.local.json`
  > 默认 `<项目根>\dist`。本机 `build.local.json` 指向 `D:\自动化游戏\MaaEOV`。
- 脚本自动完成：verify → 收集 → 密钥消毒（硬中止）→ 包内复核
  （exe 形态还会先跑一次 agent 冒烟）。
- 资源 OTA 包用 `python scripts\build_resource_zip.py`，产出与完整包同目录。

## 3. 发 GitHub Release

```cmd
set PATH=C:\Program Files\GitHub CLI;%PATH%
gh release create v<版本> <完整包zip> --title "MaaEOV v<版本>" --notes "..."
```

**不要**用 `.github/workflows/release_resource.yml` 打资源包：CI checkout 里没有
gitignore 的 agent exe，冻结形态下必然失败（workflow 内有守卫说明）。资源包只在
本地打好后手动挂到 release。

## 4. 部署到本机运行目录（`D:\自动化游戏\MaaEOV`）

1. **先停调度器**（PowerShell）：`Stop-Process -Name MaaDispatch -Force`；
   确认无 `MaaEOV.exe` / `maaeov-agent.exe`。
2. **备份**：`interface.json` + `agent\*.py` 复制到
   `backup\deploy-<日期>\`（运行目录自己的 backup，不入 git）。
3. **覆盖**：`interface.json`、`agent\`（含 exe）、`resource\`（如有变化）。
   **绝不覆盖** `config\`、`logs\`、`debug\`、`backup\`（robocopy 需手写 `/XD`）。
4. `dispatch\restart_ui.bat` 拉起调度器。
5. **实机验证**：`python dispatch.py enqueue maaeov --lane mumu-0 --force`。
   注意 enqueue 是**前台阻塞**的，在脚本/代理里跑要放后台，否则超时被杀会把
   调度器一起带走、留下 `running` 残留（2026-11-27 实测）。
   判据：`reports\latest.txt` 出现 SUCCESS；`logs\log-*.log` 里能看到
   `Agent 启动命令：...\maaeov-agent.exe` 与随后的自检日志。

## 5. 回滚

把第 2 步备份的 `interface.json`、`agent\*.py` 复制回运行目录即可；
`python\` 从未删除，解释器形态随时可用。agent exe 多余无害（解释器形态的
打包脚本不会把它打进包）。
