# 发布检查与问题反馈

## 报告问题

请在 [Issues](https://github.com/feist1210/CMP40HX-DP-OneClick-CN/issues) 中注明版本、板型、子系统 ID、CPU 是否带核显、驱动版本、菜单编号、失败阶段、DP 输出和冷启动结果。仅附脱敏的错误行。请勿上传恢复密钥、机器 GUID、完整设备实例号、ROM、备份或原始日志。

## 维护者发布检查

1. 在干净的源码目录执行 `python -B tests/run_tests.py`，核对 README、更新记录和版本标签。
2. 检查 `git ls-files`，排除本机配置、构建产物、ROM、EFI 二进制、驱动、备份和日志。保留 LICENSE、NOTICE.md 和 licenses/ 下的上游许可。
3. 核对源码 ZIP 的入口、脚本换行和文档链接。发布说明应区分原方案单机数据、离线测试与尚未完成的实机验证。
