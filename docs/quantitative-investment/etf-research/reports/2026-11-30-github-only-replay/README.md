# 从 GitHub 提交字节独立复验

从 GitHub 的 `redesign-pc` 读取提交 `365a22c0a63e0d64b0b5f04b5f5158b4a556a656`，只取 ETF 研究子树并传到 Ubuntu 的新隔离目录。复验使用导出的 Git 文件和已装锁定依赖的 Python 3.12。

首轮从启用 `core.autocrlf=true` 的 Windows 导出，清单中 **1,064** 个文件的 SHA256 不一致。逐项验证表明，1,064 个差异全部是 LF 转成 CRLF。重新导出时给单次 Git 命令明确指定 LF，在新目录重新解包并复验原封存哈希。

在 Windows 的仓库根目录运行以下命令可生成待传输的项目子树。此命令的配置仅在本次调用生效。

```powershell
git fetch origin redesign-pc
git -c core.autocrlf=false -c core.eol=lf archive --format=tar.gz --output=etf-research.tar.gz 'FETCH_HEAD:docs/quantitative-investment/etf-research'
```

| 核验项目 | 实际结果 |
| --- | --- |
| 冻结历史数据 | 36 个文件的 SHA256 一致 |
| 项目清单 | 17,450 个条目一致，330 份行情等原始快照共 5,666 个文件通过 |
| 原 18 户定时发布 | 重放 11 月 27 日正式账本并重新打包 207 个已发布文件 |
| 独立研究公开链 | 3 批增量合并恢复 24 份归档与 1,103 个台账文件 |
| 当前结题状态 | 公开链截至 11 月 29 日北京时间 22:20，结题程序返回观察期内 |

11 月 30 日的正式盘前证据属于下一批导出，逐日核验命令对该日期正确显示晚于当前公开截止。[公开逐日核验](../2026-11-30-public-session-audit/README.md) · [账户发布取证](../2026-11-30-forward-publication-staging/README.md)
