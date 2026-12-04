# 工作台公开证据截止与 GitHub 读回

Ubuntu 工作台原先只同步到 11 月 29 日 22:20。已补齐 GitHub 上随后四批、共 833 个文件。恢复验收覆盖 7 个已封存批次及 57 份归档，公开链与 Ubuntu 封存目录逐批一致。 [公开批次目录](../research-observation-publication/catalog.json)

| 时间 | 北京时间 |
| --- | --- |
| GitHub 批次取证截止 | 12 月 3 日 22:20:00.673760 |
| 最新合格采集的实际归档核验 | 12 月 4 日 08:25:04.525969 |
| 本轮 GitHub 原字节读回复核 | 12 月 4 日 13:41:17.120360 |

最新合格采集对应 12 月 3 日交易数据，次日盘前完成补采，晚于已公开批次截止。GitHub 原字节读回复核了固定提交上的 24 个目录、索引、清单和回执文件。Ubuntu 直连 GitHub 的 TLS 握手超时后，在 Windows 端完成读回，并在 Ubuntu 单独验收七批恢复。 [读回回执](../research-observation-publication/readbacks/4024d5ff8f0346b42375ef87849c17d1af050f86a12356b04311ba26345635d1.json) · [验收记录](verification.json)

工作台与 Agent 都读取 `/api/v1/research/observation` 的 `publicEvidence`。读回时点前 1 微秒仍显示待读回，到读回时点才显示核对结果。线上桌面 1440 像素及手机 390 像素均核验。18 户活动指针的文件哈希在部署前后相同，相关定时器已恢复启用。首个五交易日标签等待晚间正式核验。
