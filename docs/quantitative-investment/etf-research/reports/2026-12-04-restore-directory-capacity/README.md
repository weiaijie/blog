# 整库与独立研究恢复共用容量口径

整库恢复原来只按文件分配块估算字节。整库与独立研究恢复现在共用同一计算，先逐文件按块取整，再为每个新建目录计一个分配块。两条恢复路径同时检查字节和 inode。34 项测试通过，覆盖文件能放下、加上目录后不足时拒绝创建目标。

北京时间 12 月 4 日 12:42 完成的双盘快照，在第二块独立文件系统上实际隔离恢复 **21,350 个文件**。还原后逐件核对归档哈希、404 份来源清单及其 6,764 个文件，并核对冻结会计引擎和截至 12 月 3 日的 18 户活动检查点。预检增加目录估算约 **19.04 MiB**。预检总量约 **1.035 GiB**，实际分配量比估计多 **256 KiB**。目录项布局和文件系统会影响实际分配。临时验收目录已清理。[预检和实际恢复](verification.json)

12:46 主盘剩 **8.85 GiB**，第二盘剩 **25.51 GiB**。与当天 06:18 同口径读数相比，主盘可用空间减少 **886.94 MiB**，五个 ETF 正式运行和归档目录合计增长 **14.00 MiB**。整库快照差额另按同一批哈希复算。共用盘的其余变化来源仍待核实，单次总盘差额不足以外推可支撑的观察天数。[06:18 基线](../2026-12-04-volume-headroom/verification.json)

可从 GitHub 的可信检出调用新预检。选择独立文件系统上的新恢复目录，留意字节和 inode 读数，并用同一可信检出执行 `verify_project.py --recovered-root`。本轮验证在隔离环境运行。线上定时任务与证据原件保留。

```bash
export PYTHONPATH=src:scripts
python scripts/archive_evidence.py restore-preflight --store "$ETF_RECOVERY_ARCHIVE"   --snapshot "$ETF_SNAPSHOT_ID" --destination "$ETF_RESTORE_NEW_DIRECTORY"
```
