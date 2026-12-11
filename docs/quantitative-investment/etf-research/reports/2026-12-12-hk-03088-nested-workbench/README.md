# 03088 中报持仓穿透工作台

扩容研究内的港股持仓页可以展开 30 只底层证券和 19 只重复证券。逐项展示两只境内 ETF 的直接持仓及经 03088 的间接权重，也显示原报告、披露日期、收报时刻和可用时刻。9 月末仍等待同日原件。

Agent 使用 `GET /api/v1/research/etf-expansion/holdings-nested-hk`，支持 `asOf` 查询。早于核验就绪时点时只能看到范围和可用状态，逐券数据在就绪后开放。原口径、计算方法及证据见 [03088 同日穿透报告](../2026-12-12-hk-03088-interim-lookthrough/README.md)。

在项目根运行 `PYTHONPATH=src python -B -m unittest discover -s tests -p test_etf_expansion_api.py`。前端运行 `npm test` 和 `npm run build`。构建指向隔离输出目录时，可以逐一核对 manifest 和 30 个活动资源。

## 上线验收

北京时间 2026 年 12 月 12 日 01:53，Ubuntu 切换工作台入口、资源清单和扩容查询模块。GitHub 独立读回 28 个变更文件、34 个运行文件，去重为 39 个路径。生产实际取得 30 个活动资源，归档选择器新增 1 个 JSON，8 个旧接口及三组旧持仓的 9 个时点响应均通过字节对照。15 个定时器的单元状态通过核对。[发布提交](https://github.com/weiaijie/blog/commit/ed71678e799507a2b01361131b88a46e4e881333) · [GitHub 读回](github-readback.json) · [部署回执](deployment.json)

Python 全量 824 项、ETF 扩容 Agent 33 项和前端 25 项通过。Chrome 实测 1440、390 和 320 像素三个宽度。逐券表、三列敞口、四个证据时点和历史日期下隐藏明细均通过。Agent 默认及精确就绪时刻返回已核明细，早一微秒和较早查询日返回待就绪，无时区的取证时刻返回 HTTP 400。[浏览器和 Agent 验收](browser-live.json)
