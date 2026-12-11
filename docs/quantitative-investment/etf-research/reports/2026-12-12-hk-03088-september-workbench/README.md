# 03088 九月末持仓工作台

在 ETF 持仓穿透的「组合穿透」中，恒生与恒生科技的六月全量和九月前十均可查询。九月板块展示 03088 前十大公司、五项行业与现金、513180 同日前十的直接与转投贡献、尚未分配到公司的转投敞口。两期的档案分别使用自身分母及核验时点。

Agent 使用 `GET /api/v1/research/etf-expansion/holdings-nested-hk-september`。北京时间 2026 年 12 月 12 日 02:01:52.565154 起，可查询原件支持的 10 家公司、行业和敞口。这个时点取自隔离 Ubuntu 对正式发行人 PDF 和既有上交所三季报数据完成独立复算后的真实时钟。查询较早日期或较早时点仅返回范围和已知的就绪时刻。完整逐券持仓、同期指数权重及原始公开发布时间保持未知。[原始数据、证据时间与复算](../2026-12-12-hk-03088-september-top10/README.md)

[工作台](http://10.1.1.120:18766/workbench/#/etf-expansion) · [Agent](http://10.1.1.120:18766/api/v1/research/etf-expansion/holdings-nested-hk-september)

## 实际上线和隔离恢复

北京时间 2026 年 12 月 12 日 02:10 确认工作台、Agent 和新增报告可用。发布包包含 34 个运行文件，以 GitHub 读回核对 31 个改动及所需运行文件，共 41 个独立路径。生产核对了 30 个活动资源、8 个既有接口、原四组持仓的 12 个时点与 15 个启用的定时器。归档在生产环境单增九月运行 JSON。[发布 SHA](https://github.com/weiaijie/blog/commit/61e0186f621d11a29057fa09f470ba066bd46ac0) · [GitHub 读回](github-readback.json) · [部署回执](deployment.json)

Python 全量 825 项、扩容接口 34 项和前端 25 项通过。实际生产 Chromium 在 1440、390、320 像素验证了六月、九月、报告来源、日期切换和逐项敞口。Agent 对应的两份归档逐值复核，证据就绪前一微秒只允许返回元数据。[线上浏览器验收](browser-live.json)

从已经独立验证的 GitHub 基线逐文件恢复，77 个改动全部经 GitHub 重新取得并核 SHA256。隔离 Ubuntu 实际恢复得到 31,143 个文件。快照校验 36 项、项目完整性 606 份清单／9,875 个原件／23,182 个不可变条目，以及九月 PDF 复算和 9 个持仓接口测试成功。[GitHub 恢复增量回执](github-recovery.json)
