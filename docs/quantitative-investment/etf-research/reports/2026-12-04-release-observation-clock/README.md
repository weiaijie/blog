# 夜间证据发布按实际封存时点准入

统一发布使用一个观察时点核对账户、失败回执和独立研究。夜间批次必须在此时点前完成封存，且只能按顺序追加。批次的证据截止决定包内能收录哪些原件，批次完成封存的时间决定本次发布能否引用整包。晚于发布观察时点的批次记入 `deferredBatches`，等待下一次准备。候选验收独立检查封存时点和失败回执完成时点。[统一发布工具](../../scripts/prepare_research_release.py) · [夜间增量工具](../../scripts/prepare_observation_publication.py)

在隔离副本以 Ubuntu 的真实批次演练。12 月 3 日最新批次的证据截止为北京时间 22:20:00.673760，封存完成于 22:20:05.904848。将发布观察时点设为封存前一微秒，该批被推迟。设为封存原时点，该批可进入候选，随后核对生产回执、恢复原件并复算标签覆盖。把已准备候选的观察时点改回前一微秒，验收拒绝通过。[实际批次演练](verification.json) · [原批次时间线](../2026-12-04-public-batch-timeline/README.md)

12 月 4 日 20:15 的首个五日标签和 22:20 的夜间批次，仍按各自实际运行及封存回执验收。观察时点可以晚于证据截止，收益依据仍来自原标签截止时可核验的收盘及开盘原件。

```bash
export PYTHONPATH=src:scripts:tests
python -m unittest test_prepare_observation_publication test_prepare_research_release test_observation_repository
```
