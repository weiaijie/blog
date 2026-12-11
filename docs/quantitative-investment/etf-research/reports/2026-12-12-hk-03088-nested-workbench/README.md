# 03088 中报持仓穿透工作台

扩容研究内的港股持仓页可以展开 30 只底层证券和 19 只重复证券。逐项展示两只境内 ETF 的直接持仓及经 03088 的间接权重，也显示原报告、披露日期、收报时刻和可用时刻。9 月末仍等待同日原件。

Agent 使用 `GET /api/v1/research/etf-expansion/holdings-nested-hk`，支持 `asOf` 查询。早于核验就绪时点时只能看到范围和可用状态，逐券数据在就绪后开放。原口径、计算方法及证据见 [03088 同日穿透报告](../2026-12-12-hk-03088-interim-lookthrough/README.md)。

在项目根运行 `PYTHONPATH=src python -B -m unittest discover -s tests -p test_etf_expansion_api.py`。前端运行 `npm test` 和 `npm run build`。构建指向隔离输出目录时，可以逐一核对 manifest 和 30 个活动资源。
