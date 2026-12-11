# 12 月 11 日扩容登记前的最后核对

北京时间 2026 年 12 月 12 日 02:17，Ubuntu 的扩容定时器已启用并等待当日 **08:15**。上次真实调用是 12 月 11 日 17:30，退出成功。工作台和 Agent 的 12 月 11 日登记状态为 `upcoming`，回执和就绪时间均为空。定时收盘保留 **7/12** 只价格三源一致，跨批补证为 **12/12**。当时现行 **v8 截至 12 月 10 日**，v9 接口返回 HTTP 404。 [登记前回执](verification.json) · [现行版本登记](../../config/etf_expansion_releases.json)

## 本轮新增的目录原件

02:19 至 02:20 按 12 月 11 日至 14 日的原查询范围独立复查六只基金。六份完整响应的公告列表均与前一晚核验一致。513500 和 513100 仍各有两份，510300、511010、159920、513180 目录均为零份。四份公告原正文核过溢价风险、开盘临停至 10:30 和会计事项。159920 探查首次因复用了错误的 GET 请求得到 HTTP 500，使用原机读范围、POST 及来源页后取得 HTTP 200。公开归档含六份有效正文、原请求及失败回执摘要，错误 GET 的原始页面保留在隔离取证中。 [公告原件归档](successful-catalogs.zip) · [前一晚目录复核](../2026-12-11-etf-preregister-readback/README.md) · [公告全文审核](../2026-12-11-expansion-close-official-notices/README.md)

四只原 ETF 的行情、量额、分红和公告从独立 Git 副本重新复算，与已封存输入逐字节一致。生产只读打包返回 `awaiting_receipts`，候选工具返回 `awaiting_scheduled_registration`，两个目标输出目录都未生成。四项候选及输入测试通过。12 月 10 日人工正对照仍能复算为三份上交所请求、全表 85 条，两只美股 ETF 各有一条目标日登记。对该人工原件加 `--require-scheduled` 会拒绝。 [四只 ETF 价格与量额](../2026-12-11-replay-input-check/README.md) · [登记正对照](../2026-12-11-expansion-register-v2/README.md)

## 08:15 实际回执和准入验收

1. 等原 `etf-research-expansion.service` 自然实例退出。核它由原 timer 在北京时间 08:15 当分钟触发，目标交易日为 12 月 11 日，启动时 UTC 日期已进入 12 月 12 日。用实际 `InvocationID`、启动及就绪时间、独立交易日历和封存清单定位同一回执。
2. 复算上交所全表和 513500、513100 两份定向结果，逐条核对同一 12 月 11 日的 `LSTP`、`stopTime=915` 和已审核的 10:30 复牌正文。510300 和 511010 在沪市注册范围的本次查询预期为空。159920 的深市独立登记保持未知，按其未复权行情、巨潮公告及既有范围审核。缺证或冲突继续阻断相关正式准入。
3. 08:15 实际回执后的同一观察截点复查公告差异。遇到新增或更改的相关公告，取得完整正文、保留原件并核对分红、份额折算、交易及记账影响。两融、跨境净值与清算份额按各自的前瞻管线和实际就绪时间登记。
4. 从可信 Git 副本使用下列工具取回完整原件，在独立副本验证后准备候选。工作台可分别记录定时配对、市场证据覆盖与正式版本发布。收到定时登记只足以核定采集阶段，正式准入仍取决于内容与版本读回。 [逐日准入展示](../2026-12-11-expansion-admission-ledger/README.md)

```bash
export PYTHONPATH=src:scripts
python -B scripts/prepare_etf_expansion_receipts.py --source "$ACTIVE_PROJECT" --day 2026-12-11 --require-pair --output "$NEW_PAIR"
python -B scripts/verify_etf_expansion_close.py --phase register --bundle "$ACTUAL_REGISTER" --require-scheduled
python -B scripts/verify_dec11_replay_inputs.py --register "$ACTUAL_REGISTER" --output "$NEW_INPUT_REPORT"
# 导入完整的登记目录后，在可信副本运行候选工具。
python -B scripts/dec11_market_data.py --output "$NEW_CANDIDATE"
```

## v9 可提前准备的隔离接入

只把 v9 名称加入版本表，隔离查询 `recent_backtest.options()` 实际会因 `admitted()` 缺少 `register_bundle` 报错。`calculate()` 也缺 v9 的默认结果档案映射。现有候选明确标记为未准入、未发布，原版本登记工具会拒绝将候选直接当作正式报告。 [版本调用点](../../scripts/recent_backtest.py) · [候选入口](../../scripts/dec11_market_data.py) · [发布验收口径](../../scripts/etf_expansion_release.py)

1. 先在隔离测试里准备继承现有码表的无参数据提供者。沿用 `dec11_market_data.admitted(register_bundle)` 做实际输入验收，另让提供者只接受按日期、路径、封存摘要和实际就绪时刻固定的同一回执。使用原 12 月 11 日行情回放和明确标为测试的登记夹具验证正常入口及错误阻断。
2. 在隔离版本表验证 Agent 的 options、账户回放、逐日起点和默认模型结果接口，为 v9 增加默认结果的独立路径及摘要。锁住 v8 的期末、旧报告摘要和既有 12 月 10 日真实停牌对照。真实 08:15 原件到齐后才生成正式 v9 默认结果和准入报告。
3. 正式版本应新增且仅新增 12 月 11 日。隔离回放验证标普 ETF 当日开盘买单按临停规则拦截，原沪深300及国债执行规则继续适用。正式结果通过后，使用现有 `etf_expansion_release.py` 读取真实 v9 options，归档完整 `response.body` 和 `receipt.json`。按实际读回时点将准入文件、响应摘要和回执追加至版本登记，再从 GitHub 读回。工作台开放 v9 和最新日期须与该证据一致。

在可信 Git 项目根目录可离线重放本次目录核验及旧日登记控制样本。

```bash
PYTHONPATH=src:scripts python -B reports/2026-12-12-expansion-register-readiness/verify.py --check
```

隔离的无参读取入口已实现。用真实回执准备新目录后，运行 `PYTHONPATH=src python -B scripts/prepare_etf_v9_provider.py --candidate <隔离候选目录>`。它以同一个已捕获定时登记的目录和摘要复算旧版本、四只 ETF 的行情与量额，并对照候选的完整文件封存。缺登记时实测返回 `awaiting_scheduled_registration`，不会产生生产版本证据。四项专项测试包括隔离接口接入、错误日期／路径／时点／基金证据的拒绝、重封后量额仍需独立复核，以及已上线 v8 选项响应的字节对照。
