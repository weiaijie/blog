# Ubuntu 工作台活动目录核验

上一轮在活动目录运行旧核验命令，发现历史清单中的 `config/archive_inventory.json` 与当前运行版不同。现从可信 Git 检出执行 `--live-root`，按 Ubuntu 工作台实际读取的目录核对来源、冻结会计源码、活动检查点、运行回执和前端构建清单。[原报错的验收记录](../2026-12-09-workbench-research-checklist/README.md)

```bash
python scripts/verify_project.py --live-root "$ETF_ACTIVE_ROOT"
```

`ETF_ACTIVE_ROOT` 取已核对的工作台 systemd 服务 `WorkingDirectory`。新命令在 Ubuntu 读回 446 份来源清单及 7,394 个来源文件，核对 21 个工作台已登记文件，18 户账本截至 12 月 8 日，日更回执为成功。命令执行前后活动指针哈希一致。

Git 发布模式按静态清单验收，核对了 503 份来源清单、8,233 个来源文件和 23,247 个历史不变项。第二盘的 12 月 4 日正式快照重新恢复了 22,794 个文件，并核对 418 份来源清单、6,974 个来源文件和当时的 18 户检查点。8 项运行完整性测试通过，覆盖历史文件被改、活动指针指向封存目录之外、冻结会计源码变化和构建清单缺失。[三种核验结果与归档编号](verification.json)
