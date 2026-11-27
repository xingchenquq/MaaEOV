# scripts/ 脚本索引

本目录按**是否入库**和**能否直接运行**分三层，一眼可辨：

| 位置 | 性质 | 说明 |
|---|---|---|
| `scripts/` 根 | **常备工具**（入库） | 开发 / 发版流程反复使用，可直接运行；CI 直接引用 |
| `scripts/legacy/` | **历史一次性脚本**（入库） | 某次变更 / 适配的批处理产物，保留作记录与参考。**不要在当前目录结构上盲跑**——它们写死的节点名、文件名、坐标对应的是旧版状态 |
| `scripts/local/` | **本机专用**（不入库） | 含本机绝对路径 / 个人模拟器录制，由 `.gitignore` 的 `/scripts/local/` 整目录排除 |

> 一次性脚本的来龙去脉（根因 + 验证方式）写在**各自 docstring** 与当时的 git commit
> message 里，`git log --follow scripts/legacy/<脚本名>` 可追。

## 常备工具（`scripts/`）

| 脚本 | 用途 | 运行时机 |
|---|---|---|
| `verify_feature.py` | **主校验**（CI push/PR 强制）：JSONC 解析、跨文件同名节点、死链、模板切图、custom_action 注册、任务 entry/option 引用、pipeline_override 目标、扫荡链 timeout、ROI 越界。`RESULT: ALL_OK` = 通过 | 每次改 pipeline / agent / interface 后；提交前必跑 |
| `check_graph.py` | 任务图护栏（CI 强制 `--strict`）：悬空引用、陷阱自环、「从任务入口不可达」的孤儿节点、终止可达性 | 删除/重连节点后；CI 每次跑 |
| `check_levels.py` | **关卡自洽校验**（CI 强制）：以 `resource/base/data/level_groups.json` 为真值，反查 interface case 名 / pipeline 节点 ID / 卡片归属 三者是否一致。2026-10-22「G501 错标巅峰时刻」即由它拦下 | 增删关卡、改 case 名后 |
| `run_tasks.py` | **逐任务实机冒烟 / 回归驱动**：按任务跑一遍并输出「真实节点路径 + 每个识别节点的 text/score/box + 失败截图」，产出 `debug/task_runs/report_*.json`。支持 `--only / --smoke / --override / --disable`。adb 配置读 `config/maa_pi_config.json`，换机免改代码 | 改完 pipeline 后逐任务验证；**需模拟器 + 游戏状态，不进 CI** |
| `gen_flow_doc.py` | 从 pipeline 再生 `docs/internal/任务流程与UI重测清单.md`（内部文档不入库，CI 不比对；pipeline 变更后本地重跑即可） | 每次改 pipeline 后 |
| `package_full.py` | **完整包打包**（发版唯一通道）：前置自动跑 `verify_feature.py` → 按排除规则收集 → 密钥消毒（递归键名匹配）→ 包内复核，产出 `<输出目录>/MaaEOV-<版本>-full-package.zip`（默认 `dist/`，本机由 `build.local.json` 指向运行目录）。发布流程见 `docs/release.md` | 每次发版 |
| `build_resource_zip.py` | **资源 OTA 包**：`interface.json` + `resource/` + `agent/`，构建后做 `LEAK_MARKERS` 程序文件泄漏阻断，产出 `dist/MaaEOV-<版本>-resource-win-x64.zip`。`.github/workflows/release_resource.yml` 手动触发时也用它（2026-11-24 起，替代 pack_resource.py） | 发版需增量更新时 |
| `build_gui_mfa.sh` | MFAAvalonia GUI（MaaEOV.exe）构建脚本，输出目录支持 `--out DIR` / `MFA_OUT` | 升级 GUI 宿主时（产出物不入库） |
| `build_agent.py` | **agent 冻结**：PyInstaller onefile 产出 `maaeov-agent.exe`（约 50 MB），`--install` 复制到 `agent/`。构建前会把 `<env>/Library/bin`、`<env>/DLLs` 前置到 PATH——否则 conda 的 `ffi-8.dll` 找不到，exe 一启动就 `ImportError: _ctypes`（实测坑） | 改完 agent 代码、发版前 |
| `agent_mode.py` | **入口形态切换**：`--show` 看当前形态；`--python` 切解释器（平时，OTA 包 ~22 MB）；`--exe` 切冻结 exe（发版，OTA 包 ~71 MB）。只改 `interface.json` 的 `agent` 块，两个打包脚本据此自动适配 | 决定这次发哪种形态时 |
| `smoke_agent.py` | **冻结 exe 冒烟**（不连模拟器）：启动 exe 等 ~1s 的自检日志，出现 `selfcheck ok`、无 ImportError、且**注册数与源码装饰器数一致**才 PASS；被超时杀掉=健康（agent 在等 MFA 连它）。注册数校验是 2026-11-27「lint 删掉注册导入 → 动作变 null」事故的闸门 | 换机器/杀软误删后排查；发版闸门 |
| `build_common.py` | 构建脚本共用的输出目录解析（**不单独运行**）：`--out` > `MAAEOV_OUT` > 项目根 `build.local.json` > 默认 `dist/` | 被 `package_full.py` / `build_resource_zip.py` 导入 |

**agent 入口形态**（2026-11-27）：`interface.json` 的 `child_exec` 已从
`{PROJECT_DIR}/python/python.exe` 换成 `{PROJECT_DIR}/agent/maaeov-agent.exe`，
`child_args` 为空。因此：

- 改完 `agent/*.py` 必须重跑 `python scripts/build_agent.py --install`，否则包里还是旧逻辑
  （`package_full.py` 会对比 mtime 并警告）；
- 完整包不再包含 `python/`（省 152 MB 源体积），该目录只剩开发期用途
  （`scripts/run_tasks.py` 起 agent 做逐任务回归）；
- 资源 OTA 包必须带上这个 exe（全量更新会先删用户 `agent/`），体积因此从 22 MB 涨到约 71 MB。

**关于输出目录**（2026-11-27）：两个打包脚本的产物不再固定落在 `dist/`。优先级为
`--out DIR` → 环境变量 `MAAEOV_OUT` → 项目根 `build.local.json` 的 `{"out": "..."}` →
默认 `<项目根>/dist`。`build.local.json` 已 gitignore（也不进发布包），所以本机直接
跑脚本就会输出到运行目录 `D:\自动化游戏\MaaEOV`，仓库换机克隆后无需改代码。

## `legacy/` · 历史一次性脚本（入库，参考勿盲跑）

### v2.1.x · 2026-11-24 归档（审查结论：重跑有回滚风险或使命已完成）

| 脚本 | 归档原因 |
|---|---|
| `legacy/apply_descriptions.py` | 内容停留在 v2.1.0 换期前（当期活动描述/默认关卡 AE110），重跑会静默回滚 interface.json 的任务描述 |
| `legacy/apply_ui_p0.py` | 同上：`DEFAULT_CASES` 写死 `AE110`，且当前文案已由换期更新覆盖 |
| `legacy/apply_case_labels.py` | case label 已写入 interface.json，一次性迁移完成 |
| `legacy/apply_icon_color.py` | 图标已刷色完成；依赖 PATH 上的 ffmpeg |
| `legacy/migrate_layout.py` | `archive`/`images`/`purge` 清单已全部消费，仅 `report` 尚有盘点价值 |
| `legacy/pack_resource.py` | 产出不含 `agent/` 的旧增量包形态——MFA 全量更新会清空用户 agent/（见 `build_resource_zip.py` 头部约束）；已被 build_resource_zip.py 取代 |

### v1.14.3 · Tasks.json 拆分（`4010cba` / `4fa9b99`）

| 脚本 | 用途 |
|---|---|
| `legacy/split_pipeline.py` | 把 Tasks.json 按功能入口拆分为多文件（花括号深度扫描 + BFS 可达性分区，产出预览到 `temp/pipeline_split/`，不触碰线上目录） |
| `legacy/apply_pipeline_split.py` | 把拆分预览产物正式写入 `resource/base/pipeline/` |

### v1.2 · MaaFramework v5.1 协议迁移（`c66f7ad`）

| 脚本 | 用途 |
|---|---|
| `legacy/migrate_pipeline_v5.py` | 把旧版 `is_sub` / `interrupt` 转换为 v5.1 的 `[JumpBack]` 前缀格式（保留注释与缩进；用法见其 docstring） |

### v1.11 ~ v1.12 · 认知海域（SoC）开发期批处理

| 脚本 | 用途 |
|---|---|
| `legacy/crop_soc_templates.py` | SoC 模板切图（第二批） |
| `legacy/recrop_soc_buff_templates.py` | 5 张全局 Buff 模板重裁为「未激发」标签区 |
| `legacy/recrop_ibb.py` | 局内 Buff 相关模板按实测 ROI 重裁 |
| `legacy/add_soc_focus.py` | 给 SoC pipeline 每节点补 focus 进度文案 |
| `legacy/soc_trace.py` | SoC「卡在哪一步」诊断器（只读，可参考用于其它任务的诊断思路） |

### 其他

| 脚本 | 用途 |
|---|---|
| `legacy/` 内其余脚本 | 用途见各自 docstring；历史背景用 `git log --follow <脚本>` 追 |

## `local/` · 本机专用（不入库）

| 脚本 | 用途 | 备注 |
|---|---|---|
| `local/check_roi.py` | 把改动 ROI 画回原截图目视核对 | JOBS 列表按次硬编码，用前先改 |
| `local/check_versions.py` | 读 exe/dll 的 Windows 文件版本，核对本机二进制与 `interface.json` 版本一致性 | 排查「GUI 与资源版本错配」时用 |
| `local/grid_view.py` | 给截图叠加坐标网格（50px 细线 / 100px 标数） | UI 改版重新定位坐标时用 |
| `local/crop_templates.py` | SoC 原始截图切模板图 + 切图框回画核对 | 含本机路径 |
| `local/fix_soc_templates.py` | SoC 4 个 OCR 节点改 TemplateMatch | 含本机路径 |
| `local/fix_soc_ocr_variants.py` | SoC OCR expected 加简繁兼容 | 含本机路径 |
| `local/fix_soc_dive_flow.py` | 补「开始下潜」+ 修下潜方式二选一 | 含本机路径 |
| `local/fix_soc_entry_nav.py` | 修 SoC 入口导航 | 含本机路径 |
| `local/fix_template_paths.py` | 批量修正模板路径 | 含本机路径 |
| `local/post_upgrade_tidy.py` | SoC doc / interface 过期说明清理 | 含本机路径 |
| `local/parse_mmor.py` | 解析 MuMu 模拟器 MMOR 录制轨迹（press_rel 点位 / 手势边界） | 含本机绝对路径 |
| `local/loadres.py` | `maa` 包 `Resource().post_bundle()` 资源加载冒烟测试 | 排查「资源加载失败」可参考写法 |
| `local/loadres2.py` | 同上，ASCII 路径副本对照测试 | 含本机绝对路径 |

## 相关入口

| 位置 | 用途 |
|---|---|
| `../interface.json` | 任务 / 选项 / pipeline_override 装配（版本号与 `custom_title` 两处生效） |
| `../resource/base/pipeline/` | pipeline 节点定义（20 个 JSONC 文件，跨文件节点名全局唯一） |
| `../resource/base/image/` | 模板切图，按功能域分 14 个子目录（根目录不放散图） |
| `../agent/` | CustomAction / CustomRecognition 实现（`main.py` 只 import 用到的模块） |
| `../docs/release.md` | 完整包发布 SOP |
