# CMP40HX-DP-OneClick-CN

**ASUS CMP 40HX 原生 DP 输出中文向导 · v0.2.0 实验版**

在带物理 DisplayPort 的 ASUS CMP 40HX（`SUBSYS_88041043`）上，尝试让 Windows 官方 NVIDIA 驱动以 RTX 2070（`10DE:1F07`）识别显卡，并从独显直接输出画面。向导把 EFI 构建、单次启动验证、V19 注册表覆盖和恢复操作放进同一个中文菜单。设备识别变化不会改变显卡的物理规格。

[下载 v0.2.0 源码 ZIP](https://github.com/feist1210/CMP40HX-DP-OneClick-CN/archive/refs/tags/v0.2.0.zip) · [一键使用说明](一键使用说明.txt) · [安装与恢复](docs/01-安装与恢复.md) · [实机记录](docs/03-实机验收.md)

> [!WARNING]
> 写入 EFI 系统分区、启动变量或驱动配置可能导致黑屏或无法启动。请先验证备用显卡或核显能用，准备 Windows 恢复介质并备份系统。启用了设备加密或 BitLocker 时，请先保存恢复密钥。没有可用的恢复途径时，请勿开始安装。

## 开始前核对

- **板卡与系统**　仅面向上述子系统 ID 的 DP 板型。需要 Windows、UEFI/GPT、已关闭的 Secure Boot、管理员权限、64 位 Python 3.8+ 和 NVIDIA 官方驱动。
- **本卡 ROM**　准备自己导出的原始 ROM。V19 通过注册表加载，不刷写显卡 SPI ROM。
- **EFI 来源**　公开包不含预编译 EFI、ROM 或驱动。首次构建需已初始化的 x86-64 WSL、Git、GCC、Python 3、curl 和网络。也可导入本人已构建且符合向导校验要求的 EFI。
- **验证范围**　下方实测来自已有上游解锁器和 Gen3 helper 的单台主机。新版向导及全新系统安装流程尚未完成实机验证。本项目由社区维护，与 NVIDIA、ASUS 无官方关联。

## 第一次运行
1. 先确保电脑内配备了远程控制软件或者亮机卡、核显
2. 使用DDU工具卸载旧显卡驱动
3. 安装NVIDIA官方621.01驱动
4. 完整解压 ZIP，双击 **00_双击启动中文工具.cmd** 或 **START.cmd**。先选 **2** 查看显卡和驱动状态。已正常显示且已有自动任务的机器可保留原配置。
5. 选 **1** 安装或继续。按提示确认权限、准备 EFI 和本卡 ROM。向导会检查启动分区、备份配置并安排单次 Trace。仅需编译时选 **7**。
6. 看到 `ARMED` 且校验通过后，手动重启。回到 Windows 后再次打开向导选 **1**。通过设备及 Trace 检查后按提示设置 V19。再次确认 `ARMED` 和校验结果后再手动重启。
7. 确认显示器接在 40HX 的 DP 口并实际出画面后，才选 **3** 启用自动 BootNext。进入 Windows 至少两分钟后选 **2** 检查下次启动安排。

**校验失败时停止操作，保留当前会话排查。** 工具不会自动重启、关闭 Secure Boot 或改写永久 BootOrder。

| 需要做什么 | 菜单 |
|---|---|
| 取消尚未执行的单次 Trace | **4**，仅取消匹配的 BootNext，不还原 CFG |
| 停用本向导创建的自动任务 | **5**，下次启动可能失去 DP 输出 |
| 测试 PCIe 带宽与 DXR，查询上游 Gen3 和算力状态 | **6** 测试，**8** 查询 |
| 从同一设备的备份回退 V19 注册表配置 | **9** |
| 打开完整中文说明 | **H** |

恢复前请查看[一键使用说明中的取消与恢复](一键使用说明.txt)，保留 `local/trial-*/RESULTS/backup-*/`。无法进入 Windows 时使用事先验证的备用显示设备或恢复介质。

## 原方案的单机实测

| 项目 | 实测结果 |
|---|---|
| 主机 | 昂达 A520 系列 + Ryzen 5 5600，无核显 |
| 显卡 | ASUS CMP 40HX，子系统 ID 88041043 |
| NVIDIA Windows 官方驱动 | 621.01（Windows 驱动版本 32.0.16.2101） |
| 设备识别 | RTX 2070，10DE:1F07；无 Code 43 |
| 直接 DP | 2560×1440、180 Hz |
| 启动 | 重启、关机再开机均有 Windows DP 画面 |
| PCIe | NVAPI Gen3 ×16；H2D 13.10、D2H 13.14 GB/s |
| CUDA | 36 SM、CC 7.5，推算 2304 CUDA cores |
| 计算解锁 | DP4A 26.3 TOPS；WMMA FP16 53.4 TFLOPS；unlocked=true |
| 光追 API | D3D12 硬件设备及 ID3D12Device5 通过，DXR tier 原始值 20 |
| ReBAR | 关闭；BAR1 64 MiB |

以上是单台已验证设备的结果，不是对全部 40HX 板型的兼容承诺。DXR 是功能查询，尚未完成真实光追渲染、游戏/DLSS、长期稳定性及多主板测试。NVML 的当前 Gen 字段可能仍显示 1，不能仅靠该字段否定带宽实测。

## 技术结构

基于 [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker) 和 [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock)。Windows 链路训练可能仍需上游 Gen3 helper，向导不会自动安装该组件。

1. 固定 Cyridd 上游提交，移植 cat3399 原生显示 7-Gate，保留原版 FULL、设备 ID 选择和 Gen3 逻辑。
2. 使用本卡原始 ROM 生成校验通过的 V19，只作为 NVIDIA 驱动的注册表软件覆盖；不刷实体 ROM，不修改官方驱动文件。
3. 仅安排一次带 **--trace** 的 EFI 启动，保留原 BootOrder。通过设备、显示和完整 EFI 引导项校验后，再安装自动 BootNext 任务。
4. Windows 正常启动并确认显示活跃后才为下次开机设置同一个 Trace 启动项；不覆盖其他 BootNext，不调整永久启动顺序。
5. 使用只读 PCIe 带宽、计算状态及 DirectX 光追能力工具验收。

## 文档与离线测试

- [中文向导与版本差异](docs/00-一键版说明.md) · [更新记录](CHANGELOG.md)
- [手工安装与恢复](docs/01-安装与恢复.md)（原版手工流程） · [构建与技术说明](docs/02-构建与技术说明.md)
- [实机验收与未验证范围](docs/03-实机验收.md) · [发布检查与问题反馈](docs/04-GitHub发布.md)

在项目根目录运行 `python -B tests/run_tests.py` 可执行离线测试。测试使用模拟数据，无法验证实际 DP 输出和冷启动。

## 目录

| 路径 | 内容 |
|---|---|
| wizard/ | 中文交互向导和 WSL 构建入口 |
| efi/patches/ | 完整 7-Gate Rust 移植补丁 |
| efi/changed-source/ | 改动后的 Rust 文件，便于阅读、审查 |
| efi/build.sh | 固定提交、编译修复和测试的构建脚本 |
| windows/rom/ | 原 V19 补丁、严格 ROM 封装识别、注册表覆盖及备份工具 |
| windows/boot/ | 本机模板生成、一次性试验、自动 BootNext、C# 原生 helper 及 CMD |
| diagnostics/ | PCIe 实测、DXR、上游 NVAPI/QDC 查询 |
| tests/ | 离线引导逻辑与模板生成测试 |
| docs/ | 中文文档 |
| licenses/ | 上游许可证全文 |

## 许可与鸣谢

MIT；完整归属见 [NOTICE.md](NOTICE.md)。EFI FULL 基础、ID 映射及计算解锁来自 Cyridd；显示 7-Gate、V19 及显示诊断来自 cat3399。新增集成内容主要为 Rust 移植、固定版本可复现构建、目标板卡配置、两阶段启动保护及实机验证。请保留上游许可证，不要将专有驱动、固件或 ROM 宣称为 MIT 本项目产物。任务日志、ROM、ESP 文件、生成的本机配置不得提交到公开仓库。
