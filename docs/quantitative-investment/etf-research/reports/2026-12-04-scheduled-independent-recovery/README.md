# 夜间导出成功后自动备份独立研究

2026 年 12 月 4 日北京时间 06:04 已在 Ubuntu 用户级 systemd 加载联动。已有夜间导出服务成功后，启动独立研究的跨盘备份服务。systemd 传入的调用 ID 必须与刚封存的批次匹配，脚本才会进入备份。成功回执记录调用 ID、批次编号、第二盘快照 ID 和本次证据截止。若备份失败，履历可通过独立服务日志核对。[systemd 成功联动](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html#OnSuccess=) · [调用身份字段](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#%24MONITOR_SERVICE_RESULT)

隔离验收先让导出服务以退出码 31 结束，未启动备份。随后用独立证据的隔离副本封存实际验证批次，systemd 在成功后触发备份，并从第二盘恢复包含 8 批的验证链。恢复内的导出调用 ID 与成功触发它的 systemd 调用、备份回执相同。短生命周期测试单元卸载后，状态查询的时间字段被清空，验收用当次 systemd 日志与实际恢复快照确认事件顺序。[隔离验收及生产读回](verification.json)

生产原导出计时器仍是启用状态，下一次触发为 12 月 4 日北京时间 22:20。此次已读取新联动和程序字节，首份生产自动备份以夜间实跑回执为准。此前跨盘按需备份的 25 份采集回执、57 个证据快照和七个原始批次仍可恢复。[按需备份及实际恢复](../2026-12-04-independent-recovery/README.md)

夜间可按以下命令核对导出和备份各自的真实回执。需要补备时使用独立备份工具的按需命令，保留后续夜间定时。

```bash
systemctl --user show etf-research-observation-export.service -p OnSuccess -p Result
systemctl --user show etf-research-observation-export.timer -p NextElapseUSecRealtime
journalctl --user -u etf-research-independent-backup.service --since today --no-pager
```
