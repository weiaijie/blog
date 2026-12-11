# 扩容收盘的逐基金证据核验

扩容使用原 17:30 收盘调用和次晨 08:15 登记调用。每次收盘先把原始响应、请求 URL、请求时点、批次就绪时间和哈希封存。搜狐返回 HTTP 200 但缺目标日时同样执行同源补采。补采包含目标日单日窗、上个自然月首日和原 90/180 日窗。出现不同报价时保留冲突，三方价格逐值一致才记为合格。[搜狐同源窗口和异源对照](../2026-12-11-expansion-close-source-controls/README.md)

每只 ETF 分别校验三源未复权价格、交易所与新浪的精确成交量、交易所成交额与开高低收范围、上交所或巨潮公告目录的内容及分页。目录的正常空响应单列；非空目录的公告正文进入后续复核。收盘页面可以先显示已封存的取证和待登记状态，实际定时对齐后才推进首个验收日。[打开工作台](http://10.1.1.120:18766/workbench/#/etf-expansion)

## 隔离真实来源验证

北京时间 12 月 11 日 16:54 的人工核验收了 12 只基金、72 次请求，其中同源补采 24 次。成交量额及目录分别为 12/12，三源价格为 7/12。该回执属于人工核验。所有原始文件继续单独封存。[人工核验回执](isolated-evidence.json)

新加的复算入口可从封存原件重新校验请求身份、实收时点、独立交易日历、原始体积和 SHA256、逐源内容及量额。当要求定时回执时，额外核对原 systemd 定时器和服务的触发身份。

```bash
PYTHONPATH=src:scripts python scripts/verify_etf_expansion_close.py --bundle <snapshot> --require-scheduled
```

跨 UTC 登记可用同一复算工具指定 `--phase register`。导出某个交易日的实际定时回执可调用下列命令。只有收盘时会封存已见阶段，添加 `--require-pair` 后须收盘及次晨登记都核验通过。

```bash
PYTHONPATH=src:scripts python scripts/prepare_etf_expansion_receipts.py --day 2026-12-11 --output <staging>
```

新版在 12 月 11 日 17:00 于 Ubuntu 原网址验证。15 个定时器的启用和运行状态逐项核对。桌面与手机完成隔离状态演练。

[上线回执](deployment.json) · [回归与复算](verification.json)

当天 17:30 触发的真实收盘原件另行封存。[实际服务、覆盖明细及桌面手机](../2026-12-11-expansion-first-scheduled-close/README.md)
