# GitHub 读回采用 Ubuntu 的现行时间基准

Windows 完成 GitHub 原件核验后，可用 `--clock-host ubuntu-server` 从已同步的 Ubuntu 取样。登记时间采用该次远程取样 UTC，回执同时记录 Windows 发送和收到响应的墙钟及单调时钟往返耗时。读回时间表示本轮核验完成后可证的时间。

| 真实复核 | 文件数 | 本轮取样时间（北京时间） |
| --- | ---: | --- |
| 第 13 批完整独立证据 | 2,615 | 12 月 10 日 02:00:06.120173 |
| 12 月 9 日原 18 户检查点 | 42 | 12 月 10 日 02:00:07.584358 |

两次均为只读复核。已有正式读回继续使用原回执。新取样早于 Ubuntu 封存、SSH 超时、UTC 格式错误或远端报告尚未同步时，本次登记失败，等待重试。

[原始 UTC 取样和 Windows 往返读数](rechecks.json)

后续 Windows 正式登记使用以下选项。复核已有目录或账户可追加 `--recheck`，只输出新核验记录。Ubuntu 直接操作时可沿用本机时间。

```sh
PYTHONPATH=src:scripts python scripts/observation_public_readback.py \
  --commit "$ETF_PUBLIC_COMMIT" --git-remote origin --clock-host ubuntu-server

PYTHONPATH=src:scripts python scripts/forward_public_readback.py record \
  --operation "$ETF_ACCOUNT_OPERATION" --commit "$ETF_ACCOUNT_COMMIT" --clock-host ubuntu-server
```

两台主机的系统时钟和 Ubuntu 定时器继续由原环境管理。此前的跨主机耗时仍按原记录保留，当前复核提供了后续记录的共同时间基准。
