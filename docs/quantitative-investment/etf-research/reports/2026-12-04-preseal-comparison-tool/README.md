# 五日正式标签与封存前对账

公开复算入口新增 `--preseal-expectation`。它先重放正式标签原件，再比对盘前决策、两次开盘回执、六个价格日的原始证据，以及协议和主计算模块的归档哈希。相同输入下逐个比较两种配置、三档费用的 36 条权益标记、订单、净收益、最大回撤、佣金和滑点。 [封存前基线](../2026-12-04-first-label-preseal/verification.json)

若价格版次或其他输入变化，输出具体证据项。若输入相同且某项数值有差异，输出对应配置、费用情景和字段。正式归档缺证时读取原缺项。公开链只核验到 12 月 3 日 22:20 时，系统返回第五个收盘晚于当前证据截止，匹配数保持 0。 [以现有公开证据复算](verification.json)

本次通过 22 项标签专项、5 项新比较测试及 625 项全量测试。比较测试覆盖正式回执缺失、输入版本变动、同一版本的数值偏差和全部吻合。

待正式标签进入公开证据链，在 ETF 项目目录执行以下命令。

```bash
export PYTHONPATH=src:scripts
python scripts/audit_observation_repository.py --label-accounting 2026-11-30 \
  --preseal-expectation reports/2026-12-04-first-label-preseal/verification.json
```
