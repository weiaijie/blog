# 次批最差窗口工作台发布与恢复

候选版本为 `f877458863ab332bca16e324dd5798273fada774`。12 月 12 日已从 GitHub 逐文件读回 53 件运行文件，并在独立 Ubuntu 上完成隔离预演。原网址继续提供 17:48 上线的版本 `3c80583d572a15a9a35953f710d61209b4a9b96a`。该版本的 90 件原始文件需要由 12 月 13 日 17:45 的原定时任务按原路径封存，双盘均能恢复后才可切换。所有日期均按北京时间说明。

## 12 月 12 日已核验

| 项目 | 实际证据 |
| --- | --- |
| 运行包 | [GitHub 读回](github-readback.json)记录 53 件，归档包摘要为 `19197a7e0bc7b52d89728a51de48df4d746181a7915252a7859554533aebf973`。34 个前端构建文件含私有 Vite 清单。 |
| 原网址与隔离工作台 | [原址基线](production-before.json)、[最终预演](preflight.json)记录同一进程、原版 90 件逐项相同和 30 个既有 HTTP 响应。两次检查期间原健康任务正常刷新自身状态与下次执行时间，15 个 timer 的定义、启用和运行状态一致。 |
| Agent 和界面 | [请求定义](agent-contract.json)和[隔离 HTTP 结果](http-rehearsal.json)覆盖两种发布时间门槛、七个可回放窗口、一个尚未到期的两年窗口与非法参数。[三种宽度的浏览器操作](browser-preview.json)与[回归记录](REGRESSION.md)可独立检查。 |
| 旧快照与顺序 | [磁盘核对](archive-gate-control.json)记录两盘各 29,355 项，并从每盘按原路径恢复更早发布的 91 件。12 月 12 日 17:45 归档只含随后 17:48 发布版本中逐字节相同的 17/90 件。新版本门槛要求指定的次日原实例、双盘同一清单及两次完整的 90/90 恢复。 |
| 原定时器 | [运行正对照与合成测试](timer-control.json)记录 12 月 12 日 17:45:00.004593 实际触发、17:45:00.005771 启动、17:46:32.811696 完成。systemd 的 AccuracyUSec 为 1 秒。合成测试将同一实例的收据和完成推迟 16 分钟后通过，替换完成实例后被拒。 |

## 12 月 13 日执行顺序

使用 Ubuntu 原账户，在包含本目录工具的独立 Git 检出内，从项目目录运行。命令创建独立发布凭据目录，留存回执和回退文件。需使用项目 Python 3.12。不要在运行原址拉取 Git。

```bash
set -eu
report=reports/2026-12-12-next-worst-workbench
live=/home/ubuntu/projects/etf-research-git-snapshot/docs/quantitative-investment/etf-research
py=/home/ubuntu/projects/etf-research-py312/bin/python
release=f877458863ab332bca16e324dd5798273fada774
mkdir -p "$HOME/projects/etf-research-deployment-receipts"
work=$(mktemp -d "$HOME/projects/etf-research-deployment-receipts/next-worst-XXXXXXXX")
git fetch origin redesign-pc
"$py" -B "$report/prepare_package.py" --commit "$release" --out "$work/package"
```

实际触发并启动后，锁定 timer 的 D-Bus 微秒时间和原服务实例。可在归档运行期间记录，晚些时候用同一份记录复核。若定时器还未触发，保留现场等待原实例。若当天已完成，可直接读取。跨下一次触发复核时需先前的观测记录。归档进行中时继续等待同一服务。若日志或回执缺失，脚本保留原址，通过原实例的真实完成日志及镜像回执才能继续。

```bash
"$py" -B "$report/previous_archive_gate.py" --record-trigger \
  --project "$live" --scratch "$work" --out "$work/trigger.json"
systemctl --user show etf-research-archive.service -p InvocationID -p ActiveState -p Result
"$py" -B "$report/previous_archive_gate.py" --use-trigger "$work/trigger.json" \
  --project "$live" --scratch "$work" --out "$work/prior-90.json"
```

下列命令复验所有原路径、30 个原 HTTP 响应及新版 16 个请求。切换时在锁内再次比对原 90 件。待既有定时服务结束，切换脚本只重启工作台服务。归档回执、旧路径或磁盘身份任一不合格均会在写入前退出；结果回执应保存在此独立目录并复核后提交。

```bash
pkg="$work/package"
args=(--commit "$release" --tar "$pkg/runtime.tar" --proof "$pkg/github-readback.json"
      --contract "$pkg/agent-contract.json" --reference "$report/production-before.json")
"$py" -B "$report/stage_release.py" preflight "${args[@]}" --out "$work/preflight.json"
"$py" -B "$report/stage_release.py" apply "${args[@]}" --trigger-record "$work/trigger.json" \
  --preflight "$work/preflight.json" --out "$work/deployment.json"
```

脚本切换后验证 16 项请求、全部 36 个静态路由、旧资源、30 个既有 HTTP 响应、受保护配置及实际归档输入成员。切换过程中验证失败会恢复旧入口及原模块。独立回退使用成功发布打印的回退状态路径，在确认当前字节仍属于本次发布后运行以下命令。

```bash
"$py" -B "$report/stage_release.py" rollback --commit "$release" \
  --rollback-state "$rollback_state" --out "$work/rollback-receipt.json"
```

上线时间取实际部署回执。上线后的双盘封存时间另取后续原定时任务完成回执，当天的隔离预演和 GitHub 读回不计入新增市场观察日。
