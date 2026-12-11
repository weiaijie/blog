# 并发持仓查询冷启动复核

此前生产切换后同时查四组穿透，原 `lru_cache` 允许未完成的首次读取在不同线程重复执行。项目在复用原缓存的入口串行填充缓存，锁只包住校验和读取，共享归档读完后各配比继续独立计算。读取失败继续返回原异常，后续请求可重试。[此前真实发布记录](../2026-12-12-custom-03088-lookthrough/attempts.json)

北京时区 2026 年 12 月 12 日 02:44，在独立 Ubuntu 用相同封存季度数据测试新旧两个独立冷进程。四个查询覆盖原组合、自定义组合、仅持 513180 和境内股债。旧版发生 4 次缓存未命中，墙钟耗时 **67.91 秒**。新版发生 1 次未命中，墙钟耗时 **4.70 秒**。对每个查询，编解码后的结果逐字节一致。该耗时仅对应本次隔离测量。回归用例也在旧代码复现重复读取，并验证新代码的失败重试。[机器回执](benchmark.json)

在 ETF 项目根目录用锁定环境复算。下方第一条命令把旧实现的 Git 原字节保存到一个由操作者选定的空目录。

~~~bash
git show ee121fb40fe6a24db07581679e138af61431ff1d:docs/quantitative-investment/etf-research/scripts/etf_expansion_holdings.py > "$ETFTMP/previous-holdings.py"
python -B reports/2026-12-12-expansion-cold-start/reproduce.py "$ETFTMP/previous-holdings.py" scripts/etf_expansion_holdings.py
~~~
