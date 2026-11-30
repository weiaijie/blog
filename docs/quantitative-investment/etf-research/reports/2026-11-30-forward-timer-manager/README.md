# 每日回执的实际定时触发时刻

11 月 30 日 17:10 的成功回执保留了较早的 `TRIGGER_TIMER_REALTIME_USEC`。当日使用 systemd 管理器的真实触发时间、服务调用身份和同一调用日志补证，原回执继续保留。[原始运行与交叉复核](../2026-11-30-forward-publication/README.md)

后续每日监督程序在运行开始时读取 systemd 用户管理器。开始记录和结束回执都保存定时器指向的服务、服务当前调用身份、`LastTriggerUSec` 以及允许重试的启动限制窗口。原环境变量继续保留，供排查来源差异。复验时要求管理器记录的调用身份和回执一致，并核对触发、取证及开始三个时点。管理器取证失败时记录错误，归档仍可用于复算账户，定时触发证据需补充核验。

- 在真实 Ubuntu 临时定时器运行中，将 11 月 30 日的陈旧环境时间作为测试输入。管理器时间和当前服务调用仍通过校验。[陈旧环境时间试验](stale-environment-probe.json)
- 在 Ubuntu 临时周期定时器中触发一次失败和一次 systemd 自动重试。两次回执的服务调用身份不同，管理器触发时间一致。[自动重试试验](restart-probe.json)

两个试验使用隔离进程和输出目录。每日采集、16:10／16:40／17:10 时刻、归档时刻和冻结账户规则沿用现有安排。历史回执及其日期口径保留。

```bash
export PYTHONPATH=src:scripts
python -m unittest discover -s tests -p test_session_transition.py -v
python -m unittest discover -s tests -p test_scheduled_runner.py -v
python scripts/check_session_transition.py --day 2026-11-30 --require-timer
```
