# 扩容首日证据恢复验收

以北京时间 **12 月 12 日 03:51:20.640850** 为截止，从运行中的 Ubuntu 项目封存 12 月 11 日证据包。从 GitHub 提交 `251a17ef438057543e5afdf621651cb291419f09` 独立读取 **6 个基线文件和 79 个定时原件**，各文件 SHA256 均对上原包。[封存清单](preparation.json) · [GitHub 读回](github-readback.json)

在新目录以 GitHub 基线叠加原包后重新计算。72 个收盘请求中有 24 次补采，HTTP 503 响应共 29 个。恢复得到的定时三源覆盖为 **7/12**，合并已归档补证后为 **12/12**。登记尚未到 08:15，`--require-pair` 返回等待且不创建输出目录，原四只 ETF 研究准入仍待实证。[独立恢复结果](restored-verification.json)

单日包会保留截止前已封存的定时尝试、人工失败与重试。若已启动还未封存，只保存当时已知的启动记录。隔离测试也核对了截点之后出现完整回执的情形，旧包仍复现当时的待登记状态。基线文件改动会使核验报错。旧单日包可按原凭证复算并标记缺少基线绑定。

```bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_expansion_receipts.py --source "$ACTIVE_PROJECT" \
  --day 2026-12-11 --output "$NEW_DAY_PACKAGE"
python -B scripts/prepare_etf_expansion_receipts.py --source "$RESTORED_PROJECT" \
  --verify-package "$NEW_DAY_PACKAGE" --git-commit "$READ_BACK_BASE_COMMIT"
```

复核使用封存包原截止。带 Git 参数时，从指定完整提交核对基线 blob，恢复副本需要能读取该 Git 提交。本轮在独立下载时比对了 GitHub 原字节，再用干净目录核验，恢复回执为 `files_verified`。收到正式跨日登记后，再加 `--require-pair` 生成实际双回执包，供浏览器、回测候选和五日复盘复验。[预登记流程](../2026-12-12-expansion-register-readiness/README.md)

## 发版前的原账户对照

两次从生产读取同一实际截点，原 18 户截至 12 月 11 日，每户 27 个估值点，账户完整 HTTP 响应和检查点一致。独立观察已公开 15 批，证据摘要一致。1440、390、320 像素均仍使用 v8。[首份基线](forward-baseline.json) · [同截点复验](forward-readback.json)

实际装入 v9 接口、公开版本登记尚待读回时，使用现有浏览器脚本和真实 `--pair`，加 `--runtime-only --forward-baseline reports/2026-12-12-etf-first-day-portable-recheck/forward-baseline.json`，当前接口参数用 `--current-api v9 --current-profile verified-2026-12-11`。这个阶段核对实际 v9 的四只行情、默认模型、比较及临停回放，两条前瞻管线继续用原记录校验。工作台在公开登记通过后才默认选 v9。前置阶段另外用真实 v8 停牌记录验证了校验口径，正式 v9 路径仍待实际登记触发。
