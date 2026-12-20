# 方向 B / A1 代码清单（阶段 1 草案）

扫描范围为 `analysis/cmm_sequence/scripts/`、`analysis/cmm_sequence/validation/` 和 `direction_A/A1_KLoSA/02_code/`。B 的三个主要历史快照目录与 `zhongyi/医学数据挖掘/cmm_sequence_work/` 的同名子树逐文件 SHA-256 相同。工作副本还包含大量日志和辅助脚本，因此整个目录不是快照目录的字节级副本。`_vendor/` 排除。

本清单优先覆盖输入、变量派生、缺失/ID/波次/抽样设计和质量检查相关函数。长分析脚本按函数登记，脚本级建模和输出代码明确标为舍弃。行号对应盘点日工作树，之后源文件变化需重查。

阶段 1 收尾：已审核版本标签为 `stage1-reviewed`，指向提交 `91dd0fd`。ELSA 的设计 PSU 仍为遗留问题，当前变量表写为“待查”，阶段 2 以配置项表示，不把未知字段当作可用设计变量。KLoSA 原始 W1 `ed` 与 harmonized `raeclust` 不作为同名字段互换，默认保留 `ed`。
