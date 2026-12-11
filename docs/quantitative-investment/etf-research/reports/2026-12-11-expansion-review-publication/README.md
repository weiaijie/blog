# 扩容五交易日复盘的发布打包

新增 `prepare_etf_expansion_receipts.py --period`。发布前先从原项目复算已经封存的复盘，再提取当期及其前序取证。保留按时收报、非定时补采、失败和重试。报告截止后才封存的尝试只随包保留当时已有的启动记录。截止时已留下但尚未封存的终态或已损坏清单作为诊断原件留档；它们不能计入成功回执。每份准备清单记录报告和原始文件的 SHA256。

## 实际首日取证

北京时间 12 月 11 日 23:41:58 从 Ubuntu 原项目运行新工具。第 1 期查询为等待封存，未产生复盘发布目录。另用同一工具准备已存在的当日收盘回执。它独立复算 72 次请求，其中 24 次为重试，确认 7/12 只基金当时三源价格一致、12/12 只量额和目录通过。准备出的 79 个文件与 GitHub 公开原件逐字节一致。2026 年 12 月 12 日 08:15 登记仍处于预定状态，首次配对和正式复盘均未计数。 [当日实际读回](actual-day-readback.json) · [同期复盘查询](review-1-status.json)

## 隔离验收

用独立的明确测试回执，复算一份含前序失败、当期人工失败及截止后才完成的补采的五日复盘。在新目录恢复测试包，核对封存时点、报告和归档清单 SHA256 均一致；原失败的请求字节完整，晚到尝试只带启动原件。封存前和封存时间尚未到达时均返回等待。以现有日历和测试数据确认 6 期分母仍各为 5 日。

Ubuntu 全部 815 项 Python 测试通过。复盘工具发布到原分支后，独立读回 10 个变更文件并逐字节核对。[工具发布提交](https://github.com/weiaijie/blog/commit/95a43ef7dce3761697e432c1ed04b7aaa9b08d4d)

从项目根运行。第一条准备原件，第二条在叠加原件后的可信 Git 副本运行。

```bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_expansion_receipts.py --source "$ACTIVE_PROJECT" \
  --period 1 --output "$NEW_REVIEW_DIRECTORY"
python -B scripts/etf_expansion_review.py --verify 1
```

发布继续使用真实定时回执和独立日历。校验、原流程和 GitHub 读回见[扩容复盘约定](../../docs/ETF_EXPANSION_RESEARCH.md#五交易日运行复盘)。

## 准备带 Git 基线的五日发布包

五日真实复盘封存后，`--period` 打包原定时及人工尝试、失败和已启动未封存记录，并在 `preparation.json` 记录复算需用的 Git 基线文件及 SHA256。恢复到新目录后使用该基线叠加 `project/` 目录。确认 Git 基线文件与指定提交原字节一致，再按已封存的原截止完整重算。基线使用发布时实际读回的完整提交号，后续追加证据可能改动索引摘要。

```bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_expansion_receipts.py --source "$ACTIVE_PROJECT" --period 1 --output "$WEEKLY_PACK"
python -B scripts/prepare_etf_expansion_receipts.py --source "$RESTORED_PROJECT" \
  --verify-package "$WEEKLY_PACK" --git-commit "$READ_BACK_BASE_COMMIT"
```

未包含基线信息的历史包可以复算并显示 `legacy_unbound`。同时提供已绑定的基线文件和对应 Git 提交时，验收结果为 `git_verified`。第一期的实际封存仍需五个真实观察交易日。
