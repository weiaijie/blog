# v9 的 12 月 11 日历史研究包

扩容原定时器自然触发的 08:15 登记已经复核。四只原 ETF 的历史候选新增 2026 年 12 月 11 日，覆盖 1,927 个共同交易日。公告刷新取自同一次实际登记之后，六份目录及四份公告正文与原封存一致。标普 500 ETF 当日开盘临停的模拟执行限制已核对，恒生 ETF 的深市独立停复牌覆盖保持未知。 [首日真实回执](../2026-12-12-expansion-first-paired-receipt/README.md) · [本次公告绑定](notice-binding.json)

七个模型和四组基准共 22 个新增到期窗口，复放 8,019 个日收盘观测点。对照检查净盈亏、年化、回撤和恢复。两组短期停牌情景保留实际模拟与仅取消开盘限制的差额。标普 500 短期对照申请 19,600 份，开盘规则拦截为零成交。 [同起点比较](runtime/comparison.json) · [独立两日账户验算](independent-calculation.json)

本目录的隔离运行包已封存。正式工作台选择 v9 前，需要实际生产 HTTP 读回和公开研究准入登记。原版本和 18 户前瞻按原口径读取。 [运行包](runtime/release.json) · [前端隔离构建验收](browser-isolated.json)

首次真实发布预检检查准入和量额字节时拒绝生成运行标记，生产继续提供 v8。原时点与原登记清单完全一致。两份文件由归档写入端用紧凑 JSON 生成，旧验收误以缩进 JSON 校验。修正为复用写入端的同一序列化，仍逐字节核对并拒绝重封后改用缩进的产物。原源文件和真实运行包原字节已保全，Ubuntu 8 项专项回归和实际包 22 窗重放均通过。 [首次拒绝和双口径摘要](runtime-preflight-failure.json)

08:30:51，生产 v9 options 读取到 12 月 11 日，正式公开登记及旧工作台仍处于原版。旧 v7、v8 接口和两个固定时点扩容接口已逐字节核对，15 个定时器照原排程。第一次独立端到端验收查到 v9 同起点比较汇总与详情仍返回 404。运行服务的路由文件缺失 GitHub 已有的 DEC11 分支；该次 options 回执仅用于调试，尚未登记为正式发布。 [运行时启动](runtime-activation.json) · [首次接口回执](runtime-options-readback/receipt.json) · [首次端到端失败](browser-runtime-first-failure.json)

同步 GitHub 的完整路由后，实际 v9 比较与临停明细均返回 HTTP 200。生产专用浏览器验收覆盖 1440、390、320 像素，核对四只 ETF 的 K 线末日、默认文字和因子结果、11 组对照、22 个新增到期窗及一笔真实规则拦截案例。该阶段工作台默认仍为 v8，原 18 户与独立观察固定截点回证一致。验收完成后再采正式 options 回执并准备公开登记和工作台构建。 [实际路由同步](route-runtime-deployment.json) · [三宽与 Agent](browser-runtime-only.json) · [正式 HTTP 回执](publication-readback/receipt.json) · [登记候选](registry-proposal-final/preparation.json)
