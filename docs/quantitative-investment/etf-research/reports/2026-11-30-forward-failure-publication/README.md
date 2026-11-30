# 定时采集失败证据发布

`prepare_forward_failures.py` 按交易日和核查时点独立提取已封存的定时失败回执、对应日报失败记录及原始行情快照。它复核定时器身份证据、开始和完成时间、日报与操作回执的错误内容，以及失败前后同一个账户检查点。每个输出文件均记录 SHA256，既有快照保留原字节。失败待复核包中没有活动指针。

截至 11 月 30 日北京时间 16:49，已用六次真实失败验收。16:10、16:12、16:14 的首轮证据与 GitHub 旧文件一致，16:40、16:42、16:44 的三轮证据新增入库。两个批次合计核对 240 个文件。六次定时运行均因交易日缺失阻断发布，18 户均截至 11 月 27 日。[六次回执和文件哈希](preparation.json) · [首轮逐来源核验](../2026-11-30-initial-forward-attempts/README.md)

16:19 另用 2024 年初、2026 年初和 11 月 25 日起点查询搜狐。两只 ETF 的六次请求均返回 HTTP 200，数据均只到 11 月 27 日。[原始请求和返回日期](../../data/snapshots/20261130T161914-sohu-window-probe/results.json)

```bash
export PYTHONPATH=src:scripts
python scripts/prepare_forward_failures.py --source "$price_project" \
  --session 2026-11-30 --output "$new_staging_directory"
python -m unittest discover -s tests -p test_prepare_forward_failures.py -v
```

结果按实际完成时刻出现。没有关联当日日报的定时器错误继续保存在运行日志，由独立健康检查复核。
