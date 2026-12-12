# 17:45 原定时双盘归档验收

2026 年 12 月 12 日北京时间 17:45:00，Ubuntu 原定时器启动归档，17:46:32 成功退出。systemd 调用编号为 `6c7f10aca5da461e8766d8fb80a33fe0`，快照编号为 `b2b9be6da11e4b3ea69d89e498775bbec58835011bb2d40a7ad71743345b5386`。主盘和另一文件系统上的镜像都有 29,355 个文件，原任务向镜像新复制 417 个对象、18,808,990 字节。[首次观察](first-observation.json) · [终态与原日志](terminal.json) · [归档与镜像回执](receipt.json) · [两盘及原排程](disks-before.json)

17:47:00，从镜像把选中范围恢复到独立空目录。五组去重后共 **3,906** 个文件、161,607,966 字节，全部匹配事前登记摘要。恢复副本可运行 v9 和首批四组配对的读取程序，原 18 户的模拟标记、估值日 12 月 11 日、27 个前瞻交易日及检查点摘要也一致。[实际恢复结果](scope-result.json) · [事前选取与负对照](preparation.json)

| 实际恢复范围 | 文件数 | 事前与恢复字节有差异 |
| --- | ---: | ---: |
| 两批搜狐补采原件 | 30 | 0 |
| 首批候选工作台 GitHub 运行成员 | 91 | 0 |
| v9 活动封存 | 34 | 0 |
| 原 18 户活动指针及封存包 | 243 | 0 |
| 上次 v9 研究程序读取范围 | 3,786 | 0 |

各组共享的文件只恢复一份。04:49 的旧快照缺少事前范围中的 230 个路径，另有 11 个路径字节不同，可用于检查是否误选了早晨的归档。

17:47:10 完成主盘 29,355 个文件校验，17:47:20 完成镜像同一快照 29,355 个文件校验。两次全量读取和选中范围的恢复均退出 0；全档逻辑文件大小为 1,252,020,167 字节。[两盘逐件校验回执](auto-verification.json)

## 复算

从项目目录运行 `verify_scope.py prepare`，用 `--project` 指向待归档项目，用 `--reports` 指向同版本的报告目录，用 `--output` 保存新清单。定时实例结束后，运行 `verify_scope.py verify`，另提供 `--primary`、`--mirror`、`--snapshot`、`--prepared`、`--receipt` 和一个尚未创建的 `--restore` 路径。双盘清单和对象读取为只读操作，复算的写入限定在新恢复目录和指定回执。

要重核这一次，解压 [本次事前逐文件清单](prepared-scope.json.gz) 作为 `--prepared`，使用 [封存原回执](receipt.json) 作为 `--receipt`。该清单解压后 SHA256 为 `7927b5915046b92682baf5756d821e6f145d4e6bdbe6dedf6b4fdcb4e7d477fc`。两盘快照内容的完整性读回与镜像选择性落盘恢复分别计数。

复算选择范围以 [v9 历史程序依赖](../2026-12-12-v9-archive-closure/dependency-hashes.json)、[候选工作台 GitHub 回执](../2026-12-12-pilot-pairs-workbench/deployment-github-readback.json) 和 [两批补采恢复回执](../2026-12-12-pilot-pairs-workbench/supplemental-recovery.json) 为依据。
