# 来源与许可证

本项目是独立社区集成与复现记录，不代表 ASUS、NVIDIA、AMD 或任一上游作者的官方项目。
- [Cyridd/cmpunlocker](https://github.com/Cyridd/cmpunlocker/tree/5ab796e08126ba4f30eb9b6f5e77d4319f6a1f0c) — MIT，Copyright (c) 2026 Cyridd。FULL、Gen3、设备 ID 选择及 Rust EFI 基线。
- [cat3399/cmp40hx-display-unlock](https://github.com/cat3399/cmp40hx-display-unlock/tree/4312b98896bf1a982a5256d29884c97b0601764b) — MIT，Copyright (c) 2026 cat3399 and contributors。原生显示 7-Gate、V19、NVAPI/QDC、UEFI helper 等。原补丁基于 Cyridd 的 `00051c8`。
- 原许可证全文在 `licenses/`，被修改/移植的上游源码仍保留原许可。其余本仓库新增集成工具及中文文档采用根目录 MIT 许可。
- `windows/rom/patch_vbios.py` 仅增添 Python 兼容性 future import；`upstream_apply_registry_1f0b.ps1` 为原脚本存档，仅供阅读，不适用于本集成的 1F07 注册表目标；`diagnostics/verify_display_state.py` 为原只读诊断。
- 不含 NVIDIA 驱动、专有微码文件、个人导出的 ROM、改版 ROM、BootManager 镜像、EFI 二进制、真实日志或设备实例身份。任何上游构建资产的第三方权利不随本 MIT 许可而改变；请自行遵守原始获取来源的许可。
