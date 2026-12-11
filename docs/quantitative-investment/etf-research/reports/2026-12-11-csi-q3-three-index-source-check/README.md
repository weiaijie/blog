# 三只境内指数的 2026 年 9 月末权重补查

本轮复查中证500（000905）、中证1000（000852）和上证红利（000015）。三只 **9 月 30 日收盘前十的正式权重仍未知**。本次未改公共指数覆盖、基金持仓或回测准入。文件记录了本次实际收报时间。原件公布的精确时点和未取得权重的证据就绪时点均留空。[机器可读状态](source-status.json) · [上一轮已核沪深300](../2026-12-11-csi-q3-weight-evidence/README.md)

| 检查 | 本次验证结果 |
| --- | --- |
| 联合 9 月月报 | 2026 年 10 月 21 日刊载，中证500和上证红利有月度行情。逐项权重仅公布沪深300、中证800、上证指数、上证180、上证380。 |
| 中证详情文件目录 | 目标三只及沪深300均返回 HTTP 200，只有一个现行样本权重工作簿链接，未列历史切换条目。链接的 14 位数字指向取证当天，实际数据日期按文件内部字段判定。 |
| 官方前十接口 | 目标三只及沪深300的现行请求和带 2026-09-30 探测参数的请求都返回 HTTP 200，业务码为 500，数据空。 |
| 官方事实表日期对照 | 本轮取得中证1000中文原件。第二页确有前十表，日期明确为 2026-11-30。浏览器验证的中证500与上证红利页面也明确 11 月 30 日。 |
| 官方工作簿日期对照 | 本轮取得上证红利的官方 XLS。50 行证券均明确指数 000015、日期 2026-11-30。 |
| 历史档案检索 | Common Crawl 2026 年 10 月档没有检出三份 XLS。中证1000的 PDF 也没有检出，中证500、上证红利的 PDF 分别返回 HTTP 504、502。 |
| 历史数据服务 | 中国投资信息作为中证海外代理提供收盘权重和次日权重，适用许可。尚未取得本目标日正式文件。 |

[联合 9 月月报](https://paper.cnstock.com/html/2026-10/21/content_2279485.htm) · [中证目录实收回执](capture-official-directory-ubuntu/requests.json) · [前十接口实收回执](capture-public-top10/requests.json) · [原件与档案实收回执](capture-designated-files/requests.json) · [中证历史权重服务](https://www.ciis.com.hk/hongkong/sc/idata/csifundamentaldata/index.shtml)

上证红利有一份自称取自当期中证官方权重文件的公开二次表格。它将 9 月 30 日权重与 10 月 30 日成分表按证券代码合并，脚本在下载失败时还支持沿用旧表。已核其公开仓库目录未找到原始工作簿，因此该表只用作查找原件的线索。[二次转录路径](https://github.com/smalloneSAMA/a_stock_hongli_analysis/blob/master/%E7%BA%A2%E5%88%A9%E6%8C%87%E6%95%B0%E4%B8%8EETF%E6%88%90%E5%88%86%E8%82%A1.md) · [其制表脚本](https://raw.githubusercontent.com/smalloneSAMA/a_stock_hongli_analysis/master/scripts/_gen_components.py)

## 复算

安装项目取证依赖与 `xlrd==2.0.2` 后，运行下列命令。默认校验公开的收报日志、SHA256、日期对照及结构化判断。有另行封存的完整批次原件时，可加 `--archive-root <批次目录的父目录>` 复核其余原始字节。公开目录保留两份官方日期对照，以及目录、业务失败和公开档案响应。

```bash
python -B reports/2026-12-11-csi-q3-three-index-source-check/verify_sources.py
```
