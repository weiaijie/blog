# 生产跨盘归档与运行健康验收

12 月 4 日 03:54:22，Ubuntu 的归档定时器自动触发。主盘在 03:55:05 完成，第二盘在 03:55:30 完成。两盘分别按 SHA256 核验了同一快照的 21,204 个文件，压缩清单字节一致。镜像复制 116 个内容对象，共 1,432,656 字节。服务返回成功，自动重启 0 次。下一次常规归档仍是 17:45。[逐项回执](verification.json)

## 工作台与 Agent

在工作台「政策研究」展开「独立研究运行健康」，可查主盘封存时间、镜像回执的状态与完成时间、快照 ID、回执校验值和两盘容量。Agent 读取 `GET /api/v1/research/observation/runtime-health` 的 `archiveMirror`。页面和 Agent 读取同一份已归档健康回执。隔离验收覆盖等待和明确失败的镜像回执，两种状态均可看到主盘已封存。

健康回执核对主盘快照、镜像回执与目标端清单。需要逐文件复核时，可按以下命令运行。两个文件系统位于同一主机，独立研究在 GitHub 的公开证据可另外恢复。[上一轮从第二盘的恢复](../2026-12-04-scheduled-cross-volume-mirror/README.md)

```bash
python scripts/archive_evidence.py mirror-status --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"
python scripts/archive_evidence.py verify --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"
python scripts/archive_evidence.py verify --store "$ETF_RECOVERY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"
```
