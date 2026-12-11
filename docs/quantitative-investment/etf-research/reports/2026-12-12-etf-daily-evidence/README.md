# 扩容逐日补价和公告正文登记

12 月 12 日北京时间 03:13:23，在 Ubuntu 用首日真实定时收盘和三批已封存的搜狐请求复算。原回执三源一致 7/12。本次通用工具独立复核到中证1000、1–3 年国债及恒生科技三只补价一致。这个三批子集为 10/12。首日已经发布的 12/12 证据还使用了境内独立日更和更早的隔离取证，原工作台结果维持原值。[通用复算回执](verification.json) · [首日完整补价对账](../2026-12-11-expansion-close-complete/README.md)

工作台、Agent 和五日复盘按同一交易日、同一正式收盘回执及截止时点读取补价和公告正文。新登记与收盘原件、复核报告各自绑定摘要。在隔离测试中，模拟的后续交易日于复核时刻前一微秒仍显示缺证，到复核时刻才识别补价和已审公告。新的价格冲突从其实际复核时点显示，早期视图仍可重放。三源价格补齐后仍需独立核对公告和登记。

## 录入步骤

1. 等原定时收盘封存。按同一交易日另存实际补采原件与 `requests.json`、`manifest.json`，保留失败。使用下列通用工具复算定时回执中缺报价的标的，定时结果和补采结果各自留档。
2. 对定时目录中实际出现的每份公告，核对全文、基金、公告日期、分红、折算和交易影响。用首日公告复核的字段记录目录对照和正文结论，为新报告附 `closeReceipt` 和实际 `verifiedAt`。每份已核正文的 `archivedBody` 指向正式原始响应，并随附请求记录和原封存清单。未完成的目录项从复核清单留空，并保留 `requiresNewBodyReview=true`。
3. 把报告、原件和摘要提交同一可信 Git 工作副本。在 [逐日登记](../../config/etf_expansion_day_evidence.json) 的交易日下，沿用 `price` 或 `notices` 数组，按 `verifiedAt` 追加一条。每条含 `closeReceipt`、`closeManifestSha256`、`verifiedAt`、`report` 和 `sha256`。报告使用项目内的相对路径。复核时点或目录更新后发布新记录，旧记录保留供重放。工作台与 Agent 共享登记，历史回测准入继续按独立登记核验。

```bash
export PYTHONPATH=src:scripts
python -B scripts/reconcile_etf_expansion_close.py --close-receipt "$CLOSE_ID" \
  --supplement "$SOHU_SNAPSHOT_ID" --output "$NEW_REPORT"
python -B scripts/reconcile_etf_expansion_close.py --verify "$NEW_REPORT"
python -B scripts/reconcile_etf_expansion_close.py \
  --verify reports/2026-12-12-etf-daily-evidence/verification.json
```

未来交易日继续使用原定时器取收盘与登记。补价和正文复核按实际取得、人工核对及封存结果登记。本次未新增已配对交易日。

## Ubuntu 和工作台验收

北京时间 03:21:15，原工作台部署了 [本次运行代码](https://github.com/weiaijie/blog/commit/4a33cd7f0e606067a684e50250e5221168997555)。四个运行文件与已独立读回的 GitHub 原件一致。六条既有工作台和 Agent 响应逐字节对账，15 个定时器的状态及触发时点核对一致。1440、390、320 像素下，纳指 ETF 候选卡与 Agent 均显示已审公告 715 条、正式现金分红 0 次、全段历史回测仍待准入。开发阶段在隔离 Ubuntu 合并运行的 58 项扩容专项测试通过。[生产回执](deployment.json) · [三种宽度的读回](browser-live.json)

Ubuntu 直连 GitHub 首次 TLS 握手超时，改用 Windows 已从 GitHub 逐文件读回的原字节传入，再复核摘要。两次发布验收分别在冷启查询限时和公告字段定位处触发回退。调长读回限时并按 Agent 响应的证据字段重新验收后通过；最终 v7 冷启读回约 12.35 秒。12 月 11 日价格、现行 v8、首日定时和旧记录均保持原口径。真实 08:15 登记仍在等待。
