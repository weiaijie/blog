# 工作台接入来源就绪和盘前准入

在「政策与市场研究 → 前瞻数据覆盖 → 首 20 个应采交易日」展开日期，可以看到有定时证明的首次来源归档、下一次盘前决定读取证据的实际时间，以及各组输入是否齐全。Agent 回看较早时点时，回执在实际封存后才可见。[打开工作台](http://10.1.1.120:18766/workbench/#/policy)

Agent 可查询 `GET /api/v1/research/observation/continuity?decisionTiming=1`，并在同一请求加 `asOf`。每日的 `decisionTiming.sources` 保留时点和归档 SHA256。`decisionTiming.decision` 来自已验收的盘前回执，归档未就绪时为空。旧查询继续返回原连续性内容。[Agent JSON](http://10.1.1.120:18766/api/v1/research/observation/continuity?decisionTiming=1)

页面的晚间对照表读取首 5 次已复算决定的固化报告，显示原核验截止和样本数。ETF 份额和沪市两融各从晚间 0/5 次满足输入条件，升至实际盘前 5/5 次。后续交易日的实际就绪和决定状态随封存更新，这份晚间复算保留首 5 次的范围。[离线复算及原件](../2026-12-04-source-decision-timing/README.md)

验收将线上 25 项来源、5 份实际决定逐项与离线复算对账，检查最后一份决定在封存前一微秒和封存时的可见性。1440 与 390 像素页面的表格、日期展开及首日周六补采时间均已核对。24 项相关 Python 测试通过，Vue TypeScript 构建通过。只读看板更新时，前瞻账户指针和现有七个定时器状态均核验一致。[线上接口与部署验收](verification.json)
