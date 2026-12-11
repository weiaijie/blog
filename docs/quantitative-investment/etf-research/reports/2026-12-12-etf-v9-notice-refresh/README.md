# 12 月 11 日回测候选的公告复核

北京时间 12 月 12 日 **03:25:16.449–03:25:16.982**，独立 Ubuntu 从上交所及巨潮资讯实收六只基金的完整公告目录，并重新下载四份已审核的官方正文。10 个请求均为 HTTP 200。513500 和 513100 各有两份，其他四只目录为空。与前次复核相比，目录新增、撤下和字段更改均为零，四份 PDF 也与已审原件逐字节一致。[实际回执](snapshot/verification.json) · [原公告全文及影响](../2026-12-11-expansion-close-official-notices/README.md)

本轮位于正式登记前。08:15 尚无定时登记回执，正常采集入口返回等待且不创建目标目录。已有对照只记录其自身的收报和验证时间，供将来区分同 URL 正文修订。目录记录或正文有变化时保留原件，逐份人工审核基金、分红折算、交易和记账影响。任何传输或内容失败也会保留并使这项验证进入待审状态。

## 登记到齐后的复核

先把当天实际定时停复牌登记完整导入可信 Git 副本，运行原件核验并封存四 ETF 回测候选。以下命令重新收报，在六份目录中核对基金和时段，并比对四份旧正文与新发现公告的原件。复核通过后，额外验证与回测候选的实际定时登记 ID、就绪时点和 SHA256 一致。[原登记与候选流程](../2026-12-12-expansion-register-readiness/README.md)

```bash
export PYTHONPATH=src:scripts
python -B scripts/verify_etf_v9_announcement_refresh.py --verify \
  reports/2026-12-12-etf-v9-notice-refresh/snapshot
python -B scripts/verify_etf_v9_announcement_refresh.py --output "$NEW_POSTREGISTER_NOTICES"
python -B scripts/verify_etf_v9_announcement_refresh.py --verify "$NEW_POSTREGISTER_NOTICES" \
  --bind-candidate "$SEALED_CANDIDATE"
```

该复核及候选绑定都保留独立状态。四只 ETF 的历史准入、模型默认报告、上线后的工作台读回和最后版本登记分别执行。

## 采集异常的回读

公告目录或正文传输中断、已收原件格式或封存校验异常时，保留当前阶段已收原件、实际开始和失败时间、失败类型及所用实际登记。外层清单和 `failure.json` 可用同一 `--verify` 读回，原命令仍按失败退出。失败归档不能进入候选绑定和运行包。专项测试复验原成功归档，另用故障夹具核对 subprocess 失败、原件异常和篡改拒绝。目录新增、撤下、同 URL 字段或正文变化、重复与 HTTP 503 继续分别保留证据。正式登记后仍需重新收报。
