# 扩容首日登记的工作台预验收

北京时间 2026 年 12 月 12 日 03:01:23–03:01:25，以生产工作台实际返回的各自状态时点查询 Agent。1440、390、320 像素下的收盘封存、登记状态和定时配对数一致。12 月 11 日的收盘已封存，08:15 登记尚未到期，定时配对为 0。12 月 10 日的三次人工采集维持为非定时记录。[可复验机器回执](verification.json)

三种宽度均能选择截至 12 月 10 日的 v8。直接读取的 v8 生产响应与已发布回执的 SHA256 一致。验收时生产 v9 返回 HTTP 404。[v8 原始发布回执](../2026-12-11-expansion-admission-ledger/live-v8.json)

从项目根运行脚本，使用项目 Playwright 和 Chromium。若从独立环境加载，可用 `PLAYWRIGHT_PACKAGE` 指定 Playwright 安装位置，或用 `PLAYWRIGHT_BROWSER_EXECUTABLE` 指定 Chrome 可执行文件。标准输出是 JSON 回执。

```bash
node frontend/tests/etf_expansion_pair_release_checks.mjs \
  --base "$WORKBENCH_URL" --day 2026-12-11 \
  --as-of 2026-12-12T02:56:48.45967+08:00 \
  --register-due 2026-12-12T08:15:00+08:00 \
  --current-api v8 --current-profile verified-2026-12-10
```

正式跨日定时回执封存后，传入 `--pair` 和配对目录的 `preparation.json`，比较登记前一微秒、就绪时刻及其后一微秒。生产新历史版另传 `--release` 和独立读回的 `receipt.json`，将当前版本参数改为 `v9` 与 `verified-2026-12-11`。这两个验收阶段等待实际回执触发。[定时收盘、跨日登记及候选计算](../2026-12-12-expansion-register-readiness/README.md)
