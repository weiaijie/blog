# Ubuntu 与 GitHub 的发布阶段对账

先从实际 Ubuntu 导出只读清单，再查询 GitHub `redesign-pc` 的指定提交。分别比对独立批次的目录和原始文件、原 18 户的逐日发布材料，以及两个流程各自的读回回执。

| 状态 | 含义 |
| --- | --- |
| `awaiting_publication` | Ubuntu 已有正式原件，GitHub 仍缺文件或目录尚未引用该批次 |
| `awaiting_readback` | GitHub 原件已齐，双方尚无读回回执 |
| `receipt_not_published` | Ubuntu 可核验读回回执，所选 Git 提交还没有它 |
| `remote_receipt_not_installed` | 所选 Git 提交有回执，Ubuntu 尚待同步并核验 |
| `verified` | 原件与对应读回回执逐字节对上 |

缺文件会列路径，内容冲突单独报告。采集期间活动账户指针、发布目录、批次回执或读回回执发生变化时，清单生成停止并提示重试。

本轮对账通过 13 个独立批次和 23 次原账户发布。另用 12 月 9 日账户与第 13 批各三个真实 Git 提交，复验原件缺失、原件齐全但回执还没入库、两者均已入库。历史样例以本轮采集的 Ubuntu 清单为参照，显示该 Git 提交保存到哪一步。

[真实 Git 提交验收](verification.json)

本轮往返测量发现 Ubuntu 与运行 Git 核验的 Windows 主机墙钟相差约 42 秒。结果保留两台主机各自记录的时间。Ubuntu 清单时间晚于 Git 比对时间时，工具标出时钟顺序异常。发布阶段仍从固定提交原件及回执哈希判断，跨主机墙钟差暂不用于计算发布延迟。[两台主机的时间读数](clock-comparison.json)

在 Ubuntu 运行当前源码，指定既有工作台数据根和独立封存目录，生成清单。

```sh
PYTHONPATH=src:scripts python scripts/capture_publication_inventory.py \
  --root "$ETF_WORKBENCH_ROOT" --spool "$ETF_OBSERVATION_EXPORTS" > publication-inventory.json
```

在有 GitHub 仓库的工作区，用该清单对照当前分支。允许用 `--commit` 指定同一分支上的历史 Git 提交。

```sh
PYTHONPATH=src:scripts python scripts/audit_publication_progress.py --inventory publication-inventory.json
PYTHONPATH=src:scripts python reports/2026-12-10-publication-progress-audit/verify.py publication-inventory.json
```

本工具读取发布状态，采集、封存、推送和读回登记仍使用原有入口。
