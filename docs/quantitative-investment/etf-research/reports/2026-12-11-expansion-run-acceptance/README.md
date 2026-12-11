# ETF 30 日验收的隔离恢复

在独立 Ubuntu 从 Git 原字节恢复扩容收盘、日历、市场补证和公告的核验依赖。新增只读命令从两边的原始响应复算定时收盘、登记与五日复盘，逐项对比同一截止时点的结果。它输出已经过的交易日、已得到两份定时回执的交易日和已复算的五日复盘。未取得的资料按原状态保留。

北京时间 **2026 年 12 月 11 日 20:00**，生产与隔离副本结果一致。首个定时收盘复算了 **72 份响应**，其中盘后原定时三源价格为 **7/12**，后续实际补证到 **12/12**。跨日登记仍待次日 08:15，正式计数 **0/30**，五日复盘 **0/6**。使用完整验收选项在同一时点退出码为 2。[隔离与生产对账](recovery.json)

另从新的 Git 仓直接取回 GitHub 公布提交，离线检查原定时的 **79 个文件**。篡改一份上交所响应的单个字节会被哈希校验拦截。遗漏原收盘的一份 HTTP 503 响应也会被文件清单拦截。扩容后端共通过 59 项测试。[独立远端恢复和负对照](github-close-controls.json)

恢复时首次检测到 Windows 的 `git archive` 换行转换导致两份价格补证的 SHA256 不符。Git 原件和 Ubuntu 生产文件的哈希一致。对这两个文件设置 `-text`，保持导出原字节。对于未包含本次属性修复的历史提交，使用 `git -c core.autocrlf=false archive`。[全量补证报告](../2026-12-11-expansion-close-complete/complete.json) · [第一轮补证报告](../2026-12-11-expansion-close-sohu-followup/followup.json)

## 核验命令

```bash
PYTHONPATH=src:scripts python -B scripts/verify_etf_expansion_run.py \
  --root "$RESTORED_PROJECT" \
  --reference-root "$ACTIVE_PROJECT" \
  --as-of "$OBSERVED_AT" \
  --require-complete
```

两边使用独立目录，并传同一个带时区的实际截止时点。进行中可移除 `--require-complete` 查看已有回执。到期 30 日与六份复盘均可重建时，归档核验结束。缺回执和未准入交易日会继续按原日期列出。工作台、手机、Agent 和 GitHub 远端读回仍由各自的实际验收确认。
