# 运行健康、归档恢复和公告审阅

12 月 4 日 17:45 的双盘归档已通过同 ID 镜像和隔离恢复。恢复 22,794 个文件，504 个当日发布原件与 GitHub 完全一致，18 户账本复算到 12 月 4 日。[实际归档和恢复验收](../reports/2026-12-04-scheduled-archive-restore/README.md)

独立恢复预检计入备份包和展开台账的全部空间与 inode。第二盘真实快照已还原并对齐计数。[容量预检及恢复验收](../reports/2026-12-04-independent-restore-capacity/README.md)

已复核两盘余量和最新快照的恢复条件，四份重复隔离验收副本逐字节核对后释放约 427 MiB。正式证据的两盘读回及现有定时回执继续核验。[容量及恢复预检](../reports/2026-12-04-volume-headroom/README.md)

夜间独立研究备份已接入工作台与 Agent 的同源运行健康。12 月 9 日 22:20 自动备份与同一导出调用对上，第二盘隔离恢复通过。同日 23:25 用 17:45 的整库镜像、22:20 的独立备份和 GitHub 工作台文件恢复并启动了隔离工作台，可查 18 户和逐日样本台账。[运行健康验收](../reports/2026-12-04-independent-backup-health/README.md) · [组合恢复验收](../reports/2026-12-09-workbench-isolated-recovery/README.md)

08:25、08:34、19:40 共用独立观察定时器。`systemctl --user list-timers` 显示最近的一项，`systemctl --user show etf-research-observation.timer -p TimersCalendar` 列出三条排程。判断 08:34 是否成功跳过，要核对同次调用成功日志与触发前已经合格的目标日归档。[逐次运行复算](../reports/2026-12-09-observation-retry-continuity/README.md)

独立研究跨盘备份已接入生产夜间导出成功联动。隔离环境核验真实 systemd 调用及恢复，生产首份自动回执待 12 月 4 日 22:20 定时导出后读回。[自动备份验收](../reports/2026-12-04-scheduled-independent-recovery/README.md)

独立研究台账已在第二盘单独封存并从新目录恢复。25 份采集回执、57 个证据快照、7 个原始夜间批次逐项核验。[独立研究跨盘恢复](../reports/2026-12-04-independent-recovery/README.md)

正式五日标签的批次发布和结题复算已接入独立权益核验。完整结果逐档核对原始末日回执与逐日会计，缺证回执继续保留。首个正式标签待实际收盘与 20:15 定时归档。[标签发布验收](../reports/2026-12-04-label-release-accounting/README.md)

七个夜间批次的公开回执已与 Ubuntu 和服务日志逐项核对，隔离恢复 57 个证据快照。新增批次时间线可追查触发、证据截止和封存时刻。[夜间导出复核](../reports/2026-12-04-public-batch-timeline/README.md)

[从 GitHub 提交字节独立复验](../reports/2026-11-30-github-only-replay/README.md)已恢复公开证据链和 18 户账本，记录 Windows 导出时的换行校验与正确命令。

[前瞻发布证据打包](../reports/2026-11-30-forward-publication-staging/README.md)可独立重放当前定时发布，逐文件核对原始行情、日报和 18 户检查点。

本文件对应OPERATIONS_CLOSURE_PLAN.md。仅研究，不修改冻结引擎或准入规则。所有命令在项目目录使用已配置Python执行。

## 独立健康观察

```sh
python scripts/check_health.py
python scripts/check_health.py --record
systemctl --user status etf-research-health.timer etf-research-health.service
```

健康timer每15分钟运行，独立于采集服务。输出为reports/health/唯一ID/result.json及manifest，原子更新site/health_status.json。报告告警仍是成功完成检查，不触发重启风暴。页面显示观察时间；超过30分钟视为陈旧，不能称实时正常。整台主机关机或网络不可达仍需要外部观察者，本轮没有发送外部提醒。

交易日历按上海时区核实；采集时点16:10/16:40/17:10各留20分钟宽限。旧成功记录不能掩盖新时点漏跑，休市不能掩盖前一交易日积压。16分钟仍在运行显示中断/超时。日历缺年、账户完整性失败、定时器停用、采集失败、公告待审均可见；审核记录完整也不自动解除准入阻断。

归档状态同时检查timer/上次服务结果及本机归档完成回执；回执超过26小时提示陈旧。回执是上次创建成功的记录，不能代替日后对全部存储对象重新校验。

## 增量归档

固定基线为config/archive_inventory.json中的Git公开文件；追加data/snapshots、reports/daily、reports/operations、reports/health、reports/notice-reviews、reports/notice-decisions及三个活动指针。任何新增静态代码/文档需更新清单；无关未跟踪文件不自动进入归档。运行目录出现隐藏/未知扩展文件会阻断，缓存排除。绝不扫描用户主目录、.env、.ssh或Git凭据。

健康检查与归档同时触发时共用健康锁。健康服务最多等候 80 秒，取得锁后再读取当前状态、封存报告并更新指针。等待超时以服务失败保留，已有健康报告继续可读。归档镜像单独完成，健康报告按实际读取时刻记录镜像进度。[真实冲突及发布回执](../reports/2026-12-11-expansion-reconciliation-release/README.md)


工作台的公开观察目录随整库归档。归档按当前目录及各批清单验收基础包、正式批次文件、同链历史目录及对应的 GitHub 读回回执。批次同步与整库归档共用锁，目录引用的文件缺失或哈希不符会阻止生成新快照。 部署公开证据读取模块时，同步将该模块登记到运行副本的静态归档清单。未进入当前目录的暂存批次不随目录归档。早期快照可按原时间回看，恢复公开批次前须核对目录引用是否齐全。[真实快照恢复验收](../reports/2026-12-04-public-archive-recovery/README.md)

默认存储为独立Ubuntu的/home/ubuntu/projects/etf-research-evidence-archive；与运行项目分开。每日17:45定时归档，激活后60秒补一次，失败120秒重试、20分钟最多3次。正常休市仍归档健康记录。对象按SHA256去重，每份快照包含完整文件清单，不依赖前一份清单；需要保留它引用的所有objects。不会删除旧对象或做保留期清理。

定时整库归档用 `--compress-manifest` 把新清单保存为 `<ID>.json.gz`，历史 `<ID>.json` 仍可直接读取。验证、恢复和比对命令按解压后原始字节核对 SHA256。跨主机复制保留原文件名和字节。

17:45 的归档服务先封存主盘，再用 `--mirror-store` 将同一个快照 ID 镜像到第二个文件系统。服务回执分别记录主盘快照和镜像结果，镜像记录通过回执自身 SHA256 和源压缩清单 SHA256 绑定。镜像失败返回状态码 3，保留已完成的主盘快照及失败回执。此状态结束本轮任务，避免反复创建主盘快照。需要补镜像时，按该 ID 运行 `mirror-preflight` 和 `mirror`。

```sh
python scripts/archive_evidence.py capture --store /home/ubuntu/projects/etf-research-evidence-archive
python scripts/archive_evidence.py verify --store /home/ubuntu/projects/etf-research-evidence-archive --snapshot <64位快照ID>
python scripts/archive_evidence.py mirror-preflight --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID" --destination "$ETF_RECOVERY_ARCHIVE"
python scripts/archive_evidence.py mirror --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID" --destination "$ETF_RECOVERY_ARCHIVE"
python scripts/archive_evidence.py mirror-status --store "$ETF_PRIMARY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"
python scripts/archive_evidence.py compare --store /home/ubuntu/projects/etf-research-evidence-archive --snapshot <ID> --destination <待比较目录>
python scripts/archive_evidence.py restore-preflight --store /home/ubuntu/projects/etf-research-evidence-archive --snapshot <ID> --destination <不存在的新目录>
python scripts/archive_evidence.py restore --store /home/ubuntu/projects/etf-research-evidence-archive --snapshot <ID> --destination <不存在的新目录>
```

验证 Git 版本时，在检出的项目目录运行 `python scripts/verify_project.py`，检查该提交的静态清单。恢复整库快照后，用同一个可信检出目录运行以下命令，核对恢复文件、来源清单、冻结会计引擎和活动回执。[实际恢复验收](../reports/2026-12-04-runtime-archive-integrity/README.md)

```sh
python scripts/verify_project.py --recovered-root "$ETF_RESTORE_DEST" \
  --archive-store "$ETF_RECOVERY_ARCHIVE" --snapshot "$ETF_SNAPSHOT_ID"
```

巡检 Ubuntu 上正被工作台读取的目录时，在可信 Git 检出中运行 `python scripts/verify_project.py --live-root "$ETF_ACTIVE_ROOT"`。活动目录从工作台服务的 `WorkingDirectory` 核实。命令只读核对现有来源清单、冻结会计源码、活动账户和运行回执，并检查工作台构建清单引用的文件是否齐全。发布核验和恢复核验继续使用各自命令。

capture顺序取得归档、调度、管线、审阅、健康锁；锁占用则本轮失败保留，由服务有限重试。逐文件读取并二次核验文件集合和内容；对象先写临时文件并fsync，再用独占硬链接发布完整对象；清单fsync后才回报成功，完成回执在同一组锁内写入。中断可能留下未引用对象，后续验证重用，不删除、不冒称完整快照。

`mirror-preflight` 核对已存在的镜像对象、源与目标是否在不同文件系统、预计增量字节和 inode。对已经封存的镜像，核验全部对象后显示零新增。预检只读。实际镜像取得归档锁后重新读取容量，保留 100 MiB 余量，并在字节或 inode 不足时停止复制。旧清单和原始对象可继续查验。

`restore-preflight` 先逐个核对归档对象，再读取目标文件系统当前的可用字节和 inode。字节估算对每个文件按分配单位取整，为每个新目录计一个分配块。整库恢复与独立研究恢复共用该估算。实际分配取决于目标文件系统和目录项数量。预检只读，空间读数会随同卷上的其他任务变化。

`restore` 自动执行同一预检，字节或 inode 不足时在创建新目录前失败。容量通过后逐文件恢复并读回核对，已有目录一律拒绝。`compare` 可只读核对恢复结果。恢复中断留下未完成的新目录，下次使用另一个新目录。恢复后先执行 `verify_project.py`、基础测试和离线复现，再人工安排接管。

同机归档不防整机磁盘损坏。跨主机取回时复制objects和snapshots至新的接收目录，使用verify命令核验指定ID，再比较/恢复；本轮实际做Windows副本核验。跨Windows/Linux传递对象清单时用文件保持LF字节，不使用会引入CR的文本管道；复制后必须运行verify，不能只信管道最后一个进程的退出码。未来取回不会自动发生，也无自动Git推送。公开GitHub只保存代码、运行证据和验收摘要，不重复提交整个内容寻址对象仓。

## 公告待审与审核记录

每日准入遇CatalogChanged会保存failure.json和notice_review完整包，并继续失败。两ETF的所有目录变化在包内并列；失败生成包的原因也保留。标题分类只是提示，不是最终事项判断。

```sh
# 新输出目录，不覆盖旧包；下载原文同样保存每次失败及SHA256
python scripts/review_catalog.py --snapshot <候选快照名> --output reports/notice-reviews/<新ID> --download-evidence
# 将包内decision_template.json复制到工作文件，逐项填写后提交记录
python scripts/review_catalog.py --packet reports/notice-reviews/<ID> --decision <已填写审核JSON>
```

结论只有no_account_effect、requires_event_or_rule_update、unresolved。前两者要求确认完整原文、证据路径+SHA256+页码/段落、理由；生效日期按原文逐项填写。证据可以包含原PDF及已保存的提取文本；审核工具校验绑定与完整性，不能自动证明人工理解正确。不得填写姓名、账号等私人资料。

记录写入不可覆盖reports/notice-decisions；同一变更追加记录，按实际UTC记录时间取最新，旧结论保留。审核结果绑定包及变更指纹，不能套到新修订公告。公告撤下不自动取消分红；下载失败、缺原文、仅看标题不得标为已核验。

每日准入仍以原官方目录为基线。11 月 27 日核准的两个无账户影响条目通过 `reviewed_catalog.py` 校验完整变更指纹、封存审阅决定和正式 PDF。目录出现未核准新增、修改或撤下时仍会阻断。发现新分红、份额或停复牌事件时，另建证据版本，审核事件及生效日后重新核对旧账本前缀。

补跑已结束的交易日可使用原始行情和收盘快照。本次按 24、25、26 日逐日处理。每次使用上一日已发布的检查点，生成新日报后再用 `check_session_transition.py --bundle` 核对。运行记录以 `offline_recovery` 标识。

```sh
python scripts/run_scheduled.py --through 2026-11-24 \
  --candidate 20261124T171408-7f824d0c-prices \
  --official 20261124T171408-7f824d0c-official
```

## 维护顺序

更新前暂停本项目daily/health/archive三个timer，等待对应服务结束；先取回新增证据及三个状态指针。核验后仅部署本轮变更，不能用旧Git归档覆盖运行数据；更新清单，执行完整性和必要测试，daemon-reload并恢复三个timer。不要动其他用户服务。恢复生产状态后检查enabled/active、linger以及各服务退出结果。

### 独立研究运行目录

独立研究服务及原 18 户的看板使用各自的运行目录。更新共享 Python 模块或配置时，根据 `systemctl --user cat` 的 `WorkingDirectory`、`ExecStart` 和覆盖配置，核对每个受影响的副本。将待部署提交的 Git 文件对象 ID 与运行文件的 `git hash-object` 逐个比对，并记录差异、部署提交和读回结果。

选择相关服务两次执行之间的维护窗口，确认服务已经退出。只同步核对过的代码和配置，保留独立归档、运行回执和公开证据导出目录。更新 unit 后用 `systemctl --user daemon-reload` 重新加载。检查 `FragmentPath`、`DropInPaths` 和下一次触发时间，随后按真实回执验收。归档读写模块变更后，使用实际运行目录的模块逐份核验已有归档清单和引用的对象。

「政策与市场研究 → 独立研究运行健康」和 `/api/v1/research/observation/runtime-health` 显示同一份容量观测。健康服务的 `--storage` 逐项指定需要探测的证据目录，按文件系统合并读数。整库归档所在磁盘的可用空间低于既有 100 MiB 保留量、可用 inode 为零或目录无法测量时，健康记录列为待核对。处理前先在主机核对受影响目录、实际挂载、回执和 GitHub 水位。

独立发布验收的临时恢复可在第二盘执行。核对新目录的挂载后，为单次验收进程设置 `TMPDIR`，将验收结果写到其临时恢复目录之外。[两盘实测及验收命令](../reports/2026-12-04-verification-storage-headroom/README.md)

发布新的工作台构建时，在维护窗口同步构建清单及其所有在用静态资源。整库归档与看板共用 Vite 清单的文件校验，自动收录清单、入口和在用静态资源。重启看板服务以重新登记清单，核对页面入口、入口脚本和 Agent 接口均返回 HTTP 200，并验证桌面和手机能够加载对应功能。文件缺失时保留原成功归档，补齐文件后再恢复例行归档。

技术参考：[systemd定时器](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)、[Python路径处理](https://docs.python.org/3.12/library/pathlib.html)。本轮以实际主机systemd-analyze和触发记录验收，不以配置文件存在冒称已运行。


## 工作台公开证据截止

每次更新公开批次后，从 redesign-pc 读回确切提交。在能够连接 GitHub 的工作副本运行
`python scripts/observation_public_readback.py --commit <完整提交SHA> --git-remote origin`。命令逐件核对公开目录、批次回执及基础包和各批清单声明的全部文件，完成后以真实读回时间登记。已登记目录可用 `--recheck` 补验并输出独立结果。新批次覆盖目录前会保存旧目录的原始字节。可以在 Ubuntu 用 `audit_observation_repository.py --live-spool` 单独复核封存链和恢复能力，也可在执行读回时传入 `--live-spool <目录>`。[第 13 批完整补验](../reports/2026-12-10-verified-public-evidence-blobs/README.md)

Windows 完成 GitHub 原件核验后，加 `--clock-host ubuntu-server` 以 Ubuntu 已同步的 UTC 登记时点。回执保留 Windows 发起取样及收到响应的时间，跨主机比较使用相同基准。[实测取样和回执](../reports/2026-12-10-readback-clock-reference/README.md)

如 GitHub 原文下载超时，可在有 GitHub 连接的工作副本加 `--git-remote origin`。命令从 GitHub 拉取 `redesign-pc`，验证提交位于该分支后逐字节核对对应的 Git 对象，读回回执登记实际使用的传输方式和分支头。

到账户发布候选、Git 提交和 GitHub 读回均已核对后，将完整发布副本及相应读回回执放到 Ubuntu 的隔离目录。现行夜间流程可用下列命令同步公开证据：

```bash
PYTHONPATH=src:scripts python scripts/sync_observation_public_catalog.py \
  --project "$ETF_VERIFIED_PUBLIC_COPY" --runtime "$ETF_WORKBENCH_PROJECT" \
  --spool "$ETF_EXPORT_SPOOL"
```

命令核对当前目录前缀、读回回执、完整批次和 Ubuntu 封存链。批次和回执落盘后才原子替换目录。中断后，复验前一次已复制的批次，再继续补齐。发生冲突时保留原目录和现有文件。公开目录同步由发布工作流调用，工作台即时读取。收尾在 `/api/v1/research/observation` 核对 `publicEvidence`，并在工作台核对时间。[真实批次及失败演练](../reports/2026-12-04-public-catalog-sync/README.md)

日常接续可先用 `capture_publication_inventory.py` 生成 Ubuntu 只读清单，再用 `audit_publication_progress.py` 对照 GitHub，核实原件、目录与读回回执各自完成到哪一步。两条命令共用现有封存和原件核验逻辑。[日常对账命令和真实历史验收](../reports/2026-12-10-publication-progress-audit/README.md)


发布准备和工作台同步会保留上一版已有 GitHub 读回证明的目录原字节。历史目录以 SHA256 命名，恢复时与读回回执一并验收。工作台的「GitHub 公开证据」可按北京时间回看，Agent 在同一接口传入 `asOf`。查询只能使用该时点已经完成 GitHub 读回复核的目录。批次取证截止与 GitHub 实际读回时间分别记录。[历史切换验收](../reports/2026-12-04-public-readback-history/README.md)
