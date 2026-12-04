# 按同一批公开证据复算结题

结题工具支持 `--publication-manifest`。传入既有结果中的 `publishedManifestSha256`，只验证和恢复截止该夜间批次的公开链。也可一并传入 `--archive`，选定当时的评估归档。未指定清单时仍用检出版本已经发布的最新批次。清单不在目录时直接报错。批次回执、目录登记和归档哈希仍逐项核验。

已用 GitHub 公开原件验收。指定 11 月 27 日首批时，返回该批的实际截止和等待首个合格归档，因为起算证据于 11 月 28 日才核验。使用当前七批或显式指定 12 月 3 日链尾，返回的状态、截止与哈希逐字相同，研究仍在观察期。三次均未生成结题文件。[复算结果](verification.json)

```bash
export PYTHONPATH=src:scripts
scratch=$(mktemp -d)
python scripts/build_observation_closeout.py --publication-manifest ee10d5ab24523de5cf91380566b9ab431816c516fa1bc32ac606836b8ef27e33 --output "$scratch/closeout"
```
