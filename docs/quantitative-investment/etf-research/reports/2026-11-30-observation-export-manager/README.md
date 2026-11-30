# 夜间独立证据导出的定时来源

11 月 29 日已公开导出的旧环境变量仍指向 11 月 28 日。systemd 管理器实际触发时间是 11 月 29 日北京时间 22:20:00.573144，原封存回执由同一调用的日志复核。旧批次和原始回执按原字节留存。[原批次交叉复核](../2026-11-30-public-research-cutoff/export-manager-proof.json)

新版夜间导出在保留原 `asOf` 取证截止的前提下，从 systemd 管理器读取 `LastTriggerUSec`、定时器指向的服务和当前服务调用身份，并记录取证时刻。环境变量原值随封存回执保留。管理器证据无法确认时，回执记录原因及已取得的原始值。导出在加入证据链前验证回执，回执与本次调用不相符时保留暂存证据。

Ubuntu 临时定时器用实际 systemd 启动，并以陈旧环境时间作为测试输入。在单独的目录恢复盘前数据并生成 1 个测试批次，重新核验后确认管理器触发、封存范围和调用身份一致。这项试验用于验收代码，正式导出仍于北京时间 22:20 运行。[隔离运行回执](isolated-export.json)

```bash
export PYTHONPATH=src:scripts
python -m unittest discover -s tests -p test_observation_export.py -v
python scripts/audit_observation_repository.py
```
