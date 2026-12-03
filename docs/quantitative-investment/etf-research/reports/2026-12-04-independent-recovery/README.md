# 独立研究台账与夜间批次的第二盘恢复

12 月 4 日北京时间 05:55:15 从生产独立研究目录取证，在第二个文件系统封存恢复快照 `d039165111c17dd02b07f5f0318bcc9b2c91c45447874720b20d9f6b683b3f5a`。快照按 SHA256 核验 2,288 个文件，新写入 757 个去重对象，共 15,432,263 字节。[实际封存和恢复凭证](verification.json)

| 第二盘恢复范围 | 核验结果 |
| --- | ---: |
| 独立研究采集回执 | 25 |
| 独立研究证据快照 | 57 |
| 历史夜间导出批次及已登记回执 | 7 |
| 恢复到新台账的归档文件 | 1,775 |

对照当时的整库镜像，在生产 25 份采集回执中，只有 5 份能作为整库目录内的直接回执逐字节核对。整库仍包含 348 个公开发布目录文件，本次单独备份将现有独立研究台账连同夜间批次原件一并封存。备份截止和夜间导出截止分别保存。当时七个夜间批次均已在 GitHub。隔离测试覆盖生产台账已有新回执、夜间包仍未包含它的边界，重复备份相同证据不新增内容对象。

从第二盘恢复到全新目录后，对恢复出的夜间回执再次和 GitHub 逐批比对。以恢复台账和 GitHub 上的公开行情复算 11 月 30 日盘前决策，两个开盘回执齐全。五日标签在该截止仍是持有期未满。恢复流程不启动服务。[夜间公开链](../2026-12-04-public-batch-timeline/README.md)

## 备份与恢复

本次为按需备份。目标用第二盘上的单独归档目录，所有备份均以真实截止重建已封存证据。恢复目录须是新目录，恢复和复算分别执行。

```bash
export PYTHONPATH=src:scripts
python scripts/backup_independent_observations.py backup \
  --root "$ETF_OBSERVATION_ROOT" --archive "$ETF_OBSERVATION_ARCHIVE" \
  --spool "$ETF_EXPORT_SPOOL" --store "$ETF_INDEPENDENT_RECOVERY_STORE" \
  --seed reports/2026-11-27-portable-observation/pack \
  --seed-manifest-sha256 a9a3076a7140b7b67bd1d0bf0a22f654cd27924b13d557b7d716cfeb42beb22d
python scripts/backup_independent_observations.py restore \
  --store "$ETF_INDEPENDENT_RECOVERY_STORE" --snapshot "$ETF_SNAPSHOT_ID" \
  --destination "$ETF_RESTORE_NEW_DIRECTORY"
```
