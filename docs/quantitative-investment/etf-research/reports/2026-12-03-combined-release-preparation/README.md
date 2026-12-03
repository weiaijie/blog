# 一次准备两个前瞻证据发布增量

夜间发布前，`prepare_research_release.py` 从已发布的 Git 版本核对原 18 户账户指针及独立归档目录。账户按实际定时发布的前后检查点逐日衔接，同时保留这些日期内已封存的失败回执。独立归档仍按实际夜间导出顺序核对链尾。两个水位各自推进，哪一边有合格增量就准备哪一边。

在与 GitHub 原分支同步的检出目录运行，指定 Ubuntu 当前账户工作目录、独立导出目录及一个新输出目录。

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_research_release.py \
  --source "$ETF_RUN_ROOT" --spool "$ETF_EXPORT_SPOOL" --output "$ETF_CHECKED_DELTA"
```

`prepared` 的 `project` 目录包含原字节增量，`preparation.json` 记录基线指针哈希、各日期实际发布时点、失败与夜间批次，以及逐文件 SHA256。叠加到隔离的 Git 副本后，用 `verify_project.py`、`audit_observation_repository.py` 和 `check_session_transition.py` 按已有流程验证、提交和读回。程序在完成检查后才交付候选，运行目录和 Git 分支无需由此程序写入。若发布基线或活动指针在准备期间前进，须重新以最新状态核验。

`up_to_date` 表示截至本次核验，已封存的证据没有可发布增量，此时无需创建输出目录。定时任务是否正常退出仍由各服务的实际回执判定。

## 使用真实原件复验

从 11 月 30 日旧 GitHub 基线重新准备，恢复了 12 月 1–3 日三份 18 户账户发布、18 次定时失败和 4 批独立夜间证据。**2,318 个原始文件**与 GitHub 已发布版本逐文件一致。用当前 GitHub 版本重复运行，两个水位均已对齐，增量为 0。回归用例也覆盖了只有独立增量与账户链断开两种情形。

[验收数据](verification.json) · [该次真实补发](../2026-12-03-forward-evidence-catchup/README.md)
