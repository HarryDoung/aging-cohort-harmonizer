# 多队列统一编码工具设计（阶段 2）

状态：阶段 2 已审核。本文只规定接口、配置和输出，不实现包代码，不读取真实数据。

## 1. 目标与边界

工具暂定发布名为 `aging-cohort-harmonizer`，导入名为 `aging_cohort_harmonizer`。它处理 HRS、ELSA、SHARE、CHARLS、MHAS 和 KLoSA 的本地原始或 Gateway harmonized 文件，生成带队列、波次、个人键和可追溯缺失原因的长表。它不提供原始数据、不替代 Gateway 官方 Harmonized 数据集、不拟合 B/A1 的统计模型。

工具将“原始变量存在”“变量已映射”“变量可用于某个分析”分开记录。缺少变量不会静默填成零，也不会把结构性未采集和受访者拒答混成同一个 NA。

## 2. 用户接口草案

| 接口 | 输入 | 输出 | 失败时 |
|---|---|---|---|
| `load_config(path)` | 本地配置 YAML 路径和映射目录 | 已校验的配置对象，含队列、文件路径、波次和 profile | 路径不存在、YAML 语法错误、schema 错误时抛出带字段路径的 `ConfigError` |
| `read_cohort(cfg, cohort)` | 配置对象、队列名 | 原始列、Stata 标签、来源文件摘要，不写数据 | 文件不存在、扩展名不支持、缺必需 ID 时抛 `InputError` |
| `normalize_missing(frame, mapping)` | 原始表、变量映射 | 标准值列和同名 `__missing_reason` 列 | 已确定缺失码遇到未声明哨兵时生成质量错误；`pending_codebook_review` 时只审计实际码，不生成统一变量 |
| `harmonize_cohort(cfg, cohort)` | 一个队列的配置和映射 | 队列内长表、来源列报告和变量状态 | 原变量缺失、编码规则无效或波次不一致时失败 |
| `harmonize(cfg)` | 完整本地配置 | 六队列合并长表、变量字典、覆盖报告、质量报告 | 任一队列错误时返回按队列分组的错误，不生成未标记的完整结果 |
| `check(frame, cfg)` | 已统一长表和质量规则 | 结构化检查结果，含 error、warning、info | `error` 数量大于 0 时 CLI 退出码非零 |
| `coverage(frame, cfg)` | 长表、映射状态 | 队列 × 波次 × 变量矩阵 | 未知波次或变量时报告配置错误 |
| `write_outputs(result, path, formats)` | 结果对象、输出目录、`parquet/csv/dta` | 长表、报告和数据字典 | 输出目录不可写或缺少可选导出依赖时说明具体文件 |
| `run(config.yaml)` | CLI 配置路径 | 同 `harmonize`，并写日志 | 任何 error 以非零状态退出 |

命令行入口为：

```text
aging-cohort-harmonizer run path/to/local_config.yaml
aging-cohort-harmonizer coverage path/to/local_config.yaml
aging-cohort-harmonizer check path/to/harmonized.parquet --config path/to/local_config.yaml
aging-cohort-harmonizer check path/to/harmonized.csv --config path/to/local_config.yaml
```

`check` accepts CSV without optional dependencies. For Parquet, the tool requires `pyarrow` and, if it is unavailable, exits with `Parquet input requires the optional pyarrow dependency; install aging-cohort-harmonizer[parquet] or pass a CSV file`.

## 3. 两类配置与输入发现

### 3.1 本地配置

本地配置由数据持有人自己保存，例如 `local_config.yaml`。它不进入仓库，路径可以是绝对路径或相对于配置文件的路径。环境变量只用于替代路径值，例如 `${CMM_SOURCE_ROOT}`，解析后必须检查路径存在、文件扩展名和文件哈希。配置记录文件名、版本标签和 `source_id`，不记录账号、凭据或原始数据内容。

```yaml
schema_version: 1
output:
  directory: ./local_output
  formats: [parquet, csv]
cohorts:
  HRS:
    files:
      core: {path: "${CMM_SOURCE_ROOT}/randhrs1992_2022v1.dta", format: stata, version: "RAND HRS 1992-2022 V1"}
    waves: [1, 2, 3]
  ELSA:
    files:
      core: {path: "${CMM_SOURCE_ROOT}/gh_elsa_h.dta", format: stata, version: "Gateway Harmonized ELSA H"}
    waves: [1, 2, 3]
  SHARE:
    files:
      core: {path: "${CMM_SOURCE_ROOT}/GH_SHARE_g.dta", format: stata, version: "Gateway Harmonized SHARE G"}
    waves: [1, 2, 3]
  CHARLS:
    files:
      core: {path: "${CMM_SOURCE_ROOT}/H_CHARLS_D_Data.dta", format: stata, version: "Harmonized CHARLS D"}
    waves: [1, 2, 3]
  MHAS:
    files:
      core: {path: "${CMM_SOURCE_ROOT}/H_MHAS_d.dta", format: stata, version: "Harmonized MHAS D"}
    waves: [1, 2, 3]
  KLoSA:
    files:
      harmonized: {path: "${CMM_SOURCE_ROOT}/H_KLoSA_e2.dta.zip", format: stata_zip, version: "Harmonized KLoSA E.2"}
      raw_w1: {path: "${CMM_SOURCE_ROOT}/KLoSA 1-9th wave (STATA)/w01_e.dta", format: stata, version: pending_codebook_review}
      eol: {path: "${CMM_SOURCE_ROOT}/H_KLoSA_eol_b2.dta", format: stata, version: pending_codebook_review}
    join:
      key: {name: pid, dtype: string, preserve_leading_zeros: true}
      master: harmonized
      how: left
      cardinality: {raw_w1: one_to_one, eol: one_to_one}
      columns: [raw_w1.ed, raw_w1.w01wgt_c, eol.raxyear, eol.raxmonth]
      unmatched:
        raw_w1: report_count_and_rate
        eol: report_count_and_rate_expected_for_non_decedents
      column_prefixes: {raw_w1: "raw_w1.", eol: "eol."}
      post_join_check: "error if any column ends with _x or _y"
    checks:
      - "for r1iwstat == 1, allclose(r1wtresp, raw_w1.w01wgt_c, rtol=1e-6)"
    waves: [1, 2, 3]
profiles: [standard]
```

路径错误必须指出队列名、文件名、配置字段、解析后的路径和建议动作。工具不递归搜索任意目录，避免误读旧版本、结果文件或依赖包。所有队列统一使用 `files` 字典，每项都含 `path`、`format` 和 `version`。`stata_zip` 先把唯一 `.dta` 成员解压到自动清理的临时目录，再用 `usecols` 读取所需列，读取完成后删除临时目录。大文件必须使用 `usecols`，不得无条件读入全部列。Windows 路径中的空格和括号必须整体加引号。

### 3.2 随包发布的映射配置

映射 YAML 只包含公开的变量名、标签、规则和版本元数据。它不能包含路径、原始数据、个人键值或真实计数。每个映射必须声明 `missing`、`waves`、`structural_unavailable_waves`、`comparability` 和 `gateway`。缺失码在阶段 2 统一写为 `pending_codebook_review`，阶段 3 用 `pyreadstat` 元数据和原始值扫描确定实际出现的系统/扩展缺失表示，再把映射版本化。`not_in_source` 变量的 `missing` 为 `null`。队列字段可写 `not_in_source`、`not_mapped_in_current_code` 或 `pending_codebook_review`，但必须说明原因。

覆盖状态枚举固定为 `mapped`、`structural_unavailable`、`not_in_source`、`pending_review`、`error`。`not_mapped_in_current_code` 只允许作为变量配置的解释字段，运行报告统一输出 `pending_review`。`pending_codebook_review` 是映射输入状态，不是覆盖报告状态。

队列波次完整性检查为：`waves ∪ structural_unavailable_waves` 必须等于该队列配置的全部调查波次，且两集合不得重叠。波次不在源文件但也未声明为结构性缺失时，覆盖状态为 `pending_review` 并触发质量 warning。

## 4. YAML 映射示例

以下示例与 `variable_inventory.csv` 的当前盘点保持一致。`pending` 表示阶段 1 尚未完成官方 codebook 核验，不能被 `standard` profile 静默采用。示例中的缺失码不预设具体数值，阶段 3 通过 `user_missing=True` 和元数据扫描确定。

### 4.1 糖尿病：自报、用药、HbA1c 分开

```yaml
variables:
  diabetes_self_report:
    label: Self-reported doctor-diagnosed diabetes
    type: binary
    gateway: RwDIABE
    comparability: partial
    comparability_reason: Question wording and boundary definitions must be checked by study codebook.
    cohorts:
      HRS: {source: "r{wave}diabe", waves: [1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      ELSA: {source: "r{wave}diabe", waves: [1,2,3,4,5,6,7,8,9,10], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      SHARE: {source: "r{wave}diabe", waves: [1,2,4,5,6,7,8,9], structural_unavailable_waves: [3], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      CHARLS: {source: "r{wave}diabe", waves: [1,2,3,4], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      MHAS: {source: "r{wave}diabe", waves: [1,2,3,4,5,6], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      KLoSA: {source: "r{wave}diabe", waves: [1,2,3,4,5,6,7,8], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
  diabetes_medication:
    label: Diabetes medication treatment
    type: binary
    gateway: RwRXDIAB
    comparability: pending
    comparability_reason: Medication scope and oral/insulin fields require codebook review.
    cohorts:
      HRS: {source: null, status: pending_codebook_review, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      ELSA: {source: "r{wave}rxdiab", waves: [1,2,3,4,5,6,7,8,9,10], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      SHARE: {source: "r{wave}rxdiab", waves: [1,2,4,5,6,7,8,9], structural_unavailable_waves: [3], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      CHARLS: {source: "r{wave}rxdiab", waves: [1,2,3,4], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      MHAS: {source: "r{wave}rxdiab", waves: [1,2,3,4,5,6], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
      KLoSA: {source: "r{wave}rxdiab", waves: [1,2,3,4,5,6,7,8], structural_unavailable_waves: [], missing: pending_codebook_review, rule: "1 -> 1; 0 -> 0; declared missing -> NA + __missing_reason; other invalid -> NA + invalid_value"}
  diabetes_hba1c:
    label: Glycated haemoglobin
    type: continuous
    gateway: null
    comparability: pending
    comparability_reason: The six core files in this inventory do not map HbA1c; biomarker subfiles need separate review.
    cohorts:
      HRS: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      ELSA: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      SHARE: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      CHARLS: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      MHAS: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
      KLoSA: {source: null, status: not_in_source, waves: [], structural_unavailable_waves: [], missing: null, rule: null}
```

### 4.2 ADL

```yaml
variables:
  adl_count:
    label: Number of ADL limitations
    type: ordinal
    gateway: RwADLA
    comparability: partial
    comparability_reason: Item sets and response concepts differ. HRS uses an ADL5A family, CHARLS and KLoSA use different item constructions, and the current B mapping must retain item-set metadata.
    cohorts:
      HRS: {source: "r{wave}adl5a", waves: [2,3,4,5,6,7,8,9,10,11,12,13,14,15,16], structural_unavailable_waves: [1], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
      ELSA: {source: "r{wave}adla", waves: [1,2,3,4,5,6,7,8,9,10], structural_unavailable_waves: [], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
      SHARE: {source: "r{wave}adla", waves: [1,2,4,5,6,7,8,9], structural_unavailable_waves: [3], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
      CHARLS: {source: "r{wave}adlfive", waves: [1,2,3,4], structural_unavailable_waves: [], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
      MHAS: {source: "r{wave}adla", waves: [1,2,3,4,5,6], structural_unavailable_waves: [], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
      KLoSA: {source: "r{wave}adlfiveb", waves: [1,2,3,4,5,6,7,8], structural_unavailable_waves: [], missing: pending_codebook_review, valid_range: pending_codebook_review, rule: "retain declared source range; otherwise NA"}
    derived:
      any_limitation: "NA if count is NA; otherwise count > 0"
```

`valid_range` is intentionally pending until the stage 3 metadata scan. It is a configuration value, not a universal claim that all six variables have the same number of items.

Profile-specific overrides are explicit:

```yaml
profiles:
  B_v1:
    variables:
      adl_count:
        cohorts:
          HRS: &b_adl {valid_range: [0, 6], missing: null, legacy_missing: coerce_all_to_na}
          ELSA: *b_adl
          SHARE: *b_adl
          CHARLS: *b_adl
          MHAS: *b_adl
          KLoSA: {<<: *b_adl, warn_values: [6]}
  A1_v1:
    variables:
      adl_count:
        cohorts:
          KLoSA: {source: "r{wave}adlwb", waves: [1,2,3,4,5,6,7,8], valid_range: [0,3], rule: "retain declared source range; otherwise NA"}
      iadl_count:
        cohorts:
          KLoSA: {source: "r{wave}iadlb", waves: [1,2,3,4,5,6,7,8], valid_range: [0,3], rule: "retain declared source range; otherwise NA"}
```

profile 可以增加 standard 尚未定义的变量，例如 `iadl_count`。新增变量必须声明完整队列映射、缺失策略和可比性状态。

B_v1 复现方向 B 的 `build_cmm_sequence_analysis.py`。六队列的 ADL 转成数值后，保留 0–6 的整数。扩展缺失保留通用原因，无法转为数值、超范围或非整数的值记为 `invalid_value`。KLoSA 的 6 保留并产生质量标记。HRS W1 和 SHARE W3 为结构性缺失波次。standard 的 ADL 取值范围和缺失码仍待按队列审核。

B_v1 的同波发病组标签遵循方向 B 原代码：同波发病发生在入组波时为 `DM+CVD at entry (order unknown)`，发生在后续波时为 `DM+CVD same wave`。该规则只用于 B_v1 复现，standard profile 不生成这些序列组标签。

B_v1 还通过 `legacy_person_covariates` 复现 B 的人口学和行为协变量编码：年龄转数值，性别按 1/2 转成 0/1，HRS 教育按 1→1、2/3→2、4/5→3，其他队列按 1→1、2→2、3→3，BMI 保留 12–70，吸烟只保留 0/1。该配置仅供旧分析复现，不解除 standard 的缺失码或可比性审核。完整 B_v1 运行会逐人逐波输出这些字段和覆盖来源。BMI 在 ELSA 等未配置波次标为 `not_in_source`，不会外推值。阶段 4 比对器按冻结数据中的入组波、发病波、协变量波比对这些字段；实现和比对逻辑先通过合成数据测试，真实数据复跑结果另行审核。

A1_v1 在 KLoSA 基线波输出冻结分析使用的年龄、女性指标、三组教育、BMI、基线权重、城乡、伴侣状态和家庭收入 `log2(1 + income)`，并按 W1 受访者限制输出设计层和 PSU。流水线检查正权重、raw/harmonized 权重一致、PSU 嵌套以及每层至少两个 PSU。结局验证使用 W1–W8 的 `a1_adl_count` 和 `a1_iadl_count`，分别读取 `r{wave}adlwb` 和 `r{wave}iadlb`，保留原 A1 的数值及缺失处理。W1 的 `baseline_date` 使用基线日期构造器，随访使用各波次的 `interview_date`。这些字段属于 A1 复现口径。A1 比对器在冻结基线文件具备对应字段时检查基线协变量，并比较层/PSU 的分组划分等价性。

ADL 的派生规则和来源说明用中文维护：各队列条目数与回答口径可能不同，统一变量必须保留来源变量和条目元数据，不能因为统一了变量名就推断量表完全相同。

阶段 3 必须用元数据扫描把 `pending_codebook_review` 替换为带来源版本的具体规则，或保持 pending 并阻止该变量进入 standard profile。

profile 可在队列变量映射中使用 `source_by_wave` 覆盖个别波次的来源列，并通过 `combine_with` 与 `combine_rule` 声明跨变量派生。当前 `B_v1` 的 MHAS 心脏病规则在 W1–W3 以 `r{wave}hrtatte` 作为主来源，W4–W6 保留 `r{wave}hearte`，任一来源为 1 时派生为 1，否则保留主来源的 0 或缺失。辅助的 `mhas_heart_attack_alternate` 在六个 MHAS 波次均输出以供审计。该映射复现 B 的既有规则，不代表心梗与一般心脏病在标准 profile 中可互换。

### 4.3 死亡

standard 目前提供 `variables.wave_interview_status` 和 `variables.klosa_eol_date_candidates`。下方的 `variables.death` 是待审的目标配置，尚未纳入 `harmonization.yaml`。在死亡码及日期来源审核完成前，standard 无法派生死亡结局。

```yaml
variables:
  death:
    label: Death status and time
    gateway: RwIWSTAT
    comparability: partial
    comparability_reason: B uses first death status wave while A1 uses calendar dates and an EOL source with precedence.
    cohorts:
      HRS: {source: "r{wave}iwstat", waves: [1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16], structural_unavailable_waves: [], death_codes: pending_codebook_review, date_source: pending_codebook_review}
      ELSA: {source: "r{wave}iwstat", waves: [1,2,3,4,5,6,7,8,9,10], structural_unavailable_waves: [], death_codes: pending_codebook_review, date_source: null}
      SHARE: {source: "r{wave}iwstat", waves: [1,2,4,5,6,7,8,9], structural_unavailable_waves: [3], death_codes: pending_codebook_review, date_source: pending_codebook_review}
      CHARLS: {source: "r{wave}iwstat", waves: [1,2,3,4], structural_unavailable_waves: [], death_codes: pending_codebook_review, date_source: pending_codebook_review}
      MHAS: {source: "r{wave}iwstat", waves: [1,2,3,4,5,6], structural_unavailable_waves: [], death_codes: pending_codebook_review, date_source: pending_codebook_review}
      KLoSA: {source: "r{wave}iwstat", waves: [1,2,3,4,5,6,7,8], structural_unavailable_waves: [], death_codes: pending_codebook_review, date_source: pending_codebook_review, eol_date_source: pending_codebook_review, date_precedence: eol_then_core, retain_date_conflict: true}
```

现行映射在 `profiles.B_v1.variables.death.cohorts` 中为六个队列声明 `death_codes: [5, 6]`。SHARE 的死亡状态波次包含 W3。以下为 ELSA 的配置摘录。

```yaml
profiles:
  B_v1:
    variables:
      death:
        cohorts:
          ELSA: {source: "core.r{wave}iwstat", death_codes: [5, 6], followup_cap_wave: 6}
```

- `death_wave` 取实际波次号，选择最早出现已配置死亡码的波次。ELSA 的 `death_followup_end_wave` 设为 6，供下游构建死亡和复合结局风险集时使用。W6 之后观察到的 `death_wave` 仍按实际波次记录。
- `profiles.A1_v1.variables.death.cohorts.KLoSA` 将年月组合为当月 15 日，无法构成有效日期时记为缺失。优先采用 EOL 的 `raxyear` 和 `raxmonth` 组成的日期，其次采用核心文件的 `radyear` 和 `radmonth`。两个有效日期不同时标记冲突。选定日期严格晚于基线才计为事件。EOL 两列的最终语义仍待查对应版本的 KLoSA codebook。
- `post_death_response` 标记在死亡波次之后仍有应答的记录，供质量检查判为错误。

## 5. Processing pipeline

| 步骤 | 输入 | 输出 | 负责检测的坑点 |
|---|---|---|---|
| 读入 | 本地路径和文件格式 | 原始列、标签、文件摘要 | 路径错误、文件版本误读、`country_x` 前置重名检查。Stata 统一调用 `pyreadstat.read_dta(..., user_missing=True)`，保留扩展缺失标记直到映射层 |
| 统一缺失码 | 原始列、`missing: pending_codebook_review` 和 Stata 元数据 | 值列、`__missing_reason` 列、实际缺失码审计 | `.d/.r/.m/.s` 等扩展缺失、负值哨兵、未声明编码、结构性缺失 |
| 变量映射 | 映射 YAML、规范化列 | 统一变量和来源列 | 候选列优先级、ADL 合法范围、B/A1 规则差异 |
| 对齐波次 | 波次列表和年份配置 | `cohort`、`wave`、`survey_year` | SHARE W3 缺模块、写死年份、波次家庭键与稳定家庭键混淆 |
| 生成 ID/层/PSU | 个人、家庭、国家和设计字段 | `person_id`、`household_id`、`stratum`、`psu` | 队列前缀、SHARE `country|hhid`、PSU 嵌套、KLoSA `ed/raeclust` 配置 |
| 质量检查 | 统一长表、规则 | error/warning/info 报告 | 单 PSU 层、日期冲突、重复键、后缀列、死亡状态异常 |
| 输出 | 结果对象 | Parquet 长表、CSV 选项、字典、覆盖和质量报告 | 低于阈值的发布前审查，禁止真实数据进入仓库 |

### 5.0 Stata 缺失值读入和审计

Stata 文件统一使用 `pyreadstat.read_dta(path, usecols=required_columns, user_missing=True)`。读取时先把 `meta.missing_user_values` 和 `meta.missing_ranges` 规范成“变量列 → 扩展缺失码/标签”的元数据字典。pyreadstat 在 `user_missing=True` 下可能把扩展缺失 `.a`–`.z` 以字符值返回，数值列因此可能是 `object`，且扩展码可能以不带点的字母（如 `d`）表示。读入适配层把有点或无点的字母形式统一规范成 `.d` 这类 Stata 码，在应用变量映射前将有限数值字符串转换回数值，同时把扩展缺失保留为独立 token 与规范码，不得直接对整列执行 `to_numeric(errors='coerce')` 后丢掉原因。

系统缺失 `.` 作为无具体扩展码的 `system_missing` 记录，值转为 NA。扩展缺失如 `.d`、`.r`、`.m` 在映射码尚为 `pending_codebook_review` 时只写入本地审计摘要（码和变量名的出现标记，不记录行或 ID），并停止该变量的统一转换。码表审核后，转换为 NA 并保留诸如 `dont_know`、`refused`、`missing_other` 的原因标签。超出变量合法范围的有效数值标记为 `invalid_value`，不冒充扩展缺失。原始码到原因标签的对应表以列标签/元数据为依据，经人工确认后进入映射配置。

`allow_negative` 的权限解析统一使用 `resolve_allow_negative`：队列级配置优先，变量级配置作为未设置队列值时的默认值，最终默认 `false`。例如变量级为 `true`、HRS 队列级为 `false` 时，HRS 不允许负值，其他没有覆盖的队列允许。配置校验已使用此解析函数；实现变量映射时也必须用同一函数把有效值传给 `normalize_missing`。

### 5.1 抽样设计与分析聚类配置

正式映射见 [harmonization.yaml](../src/aging_cohort_harmonizer/mappings/harmonization.yaml)。顶层的 `design`、`weight`、`cluster_key` 和 `singleton_psu` 定义 standard。替代规则放在 `profiles.B_v1` 或 `profiles.A1_v1` 下同名节中。例如，SHARE 的权重特例配置为：

```yaml
weight:
  SHARE: {source: "r{wave}wtresp", wave_rule: analysis_wave}
profiles:
  B_v1:
    weight:
      SHARE:
        wave_rule: onset_wave
        wave_overrides: {"7": {source: r7wtrespc, when_present: true}}
    trim: {lower_quantile: 0.01, upper_quantile: 0.99}
```

这里的 `design.psu` 只表示真实抽样设计字段。`cluster_key` 表示分析中的相关性聚类键，二者不能互换。standard 输出中的层和 PSU 都带 `cohort|` 前缀，避免合并队列后的键碰撞。HRS 使用稳定家庭键，ELSA 和 SHARE 使用波次家庭键，CHARLS、MHAS 和 KLoSA 使用稳定家庭键。SHARE 的家庭键是 B 的家庭聚类近似，不是官方 PSU。CHARLS 的 `communityid` 是候选字段，不作为当前设计 PSU。KLoSA 的 `ed` 仅适用于 W1 基线设计。`nesting` 的 `strict` 表示必须逐行验证 PSU 只属于一个层，`required` 表示必须执行该检查但可由 profile 指定处理方式。`design.status` 枚举为 `available_design_fields`、`pending_codebook_review`、`design_fields_unavailable`、`candidate_cluster_only`。统一使用 `design_fields_unavailable`，不再使用 `design_fields_not_in_current_mapping`。

复核代码确认 B 两处所用波次不同：主分析构造家庭键时取 `entry_wave`（`build_cmm_sequence_analysis.py`）；权重敏感性脚本按 `onset_wave` 选择权重和家庭键（`survey_weight_sensitivity.py`）。ELSA 主分析取 `hh{entry_wave}hhidc`，敏感性优先取 `hh{onset_wave}hhid`，不存在时回退 `hh{onset_wave}hhidc`。SHARE 敏感性依次尝试 `hhid{onset_wave}`、`hh{onset_wave}hhidc`、`hh{onset_wave}hhid`。B 主分析的 `household_id` 本身不带队列前缀，跨队列模型以 `(cohort, household_id)` 组成聚类组。权重敏感性中的 SHARE W7 优先使用 `r7wtrespc`，若该列不存在则回退 `r7wtresp`。B_v1 的 `design` 与 `cluster_key` 均按队列配置并深合并 standard。`trim` 属 profile 级标量配置，不参与按队列深合并。

B 的 Taylor 协方差在 `survey_weight_sensitivity.py` 中按队列、分析规格、结局拟合，函数收到的是单一队列数据。该 profile 给层和 PSU 加队列前缀只重标键名，不改变队列内分组划分。阶段 4 对 B_v1 抽样设计的验证标准是分组划分等价，不要求带前缀后的字符串与旧字符串逐值相等。B_v1 中 ELSA、CHARLS、MHAS 的 `stratum: null` 表示将该队列全部记录编码为单一常量层 `''`；`survey_stratum` 的 NA 也以 `fillna('')` 并入同一层，不表示剔除。KLoSA 的 `MISSING_STRATUM` 按 legacy 行为合并，质量报告只披露缺层比例，不披露人数或小计数。

B_v1 单 PSU 层沿用现有 Taylor sandwich 实现：不删除该层，取该 PSU 的 score 总和减去全部 PSU score 总体均值，计算外积并加进 meat，不乘 `n/(n-1)`。工具在 B_v1 下只报告单 PSU 层，不执行模型或删除数据。该方差规则作为阶段 4 的验证参照记录。B 计算设计自由度为 PSU 数减去层数，若自由度小于 1 则报错。

B_v1 的权重截尾属于下游风险集级操作，不在映射阶段执行。对每个队列 × 分析规格 × 结局先构建风险集，再排除权重缺失、权重不大于 0 或 PSU 缺失的记录。随后按 `onset_wave` 分组，用去重后的个人（`id`）权重计算 0.01 和 0.99 分位数，将区间记录的权重 `clip` 到对应上下限。分别将 raw 权重和截尾权重按该风险集内去重个人的均值归一化为 1，并分别拟合。工具保留并输出原始 `survey_weight` 和 `weight_variable`，阶段 4 用冻结输出验证风险集级变换及结果。

B 主分析缺失的 household key 输出为 null，后续模型的必需协变量筛选会排除这些记录。权重敏感性脚本若某队列需要的某一波权重列或家庭列不存在则直接报错；若个体实际键值缺失，该记录在权重/PSU 有效性筛选中被排除。B_v1 复现必须保留这两种不同处理。

### 5.2 坑点到检查的可执行规则

```text
assert every person_id matches COHORT|raw_id
assert SHARE household_id == country|wave_household_id when source key is wave-specific
assert no output column ends with _x or _y
assert each configured psu belongs to one stratum
flag strata where n_distinct(psu) < 2
assert every declared missing code has missing_reason and NA value
assert structural_missing_reason is never coded as respondent_refusal
assert death_wave is the first configured death code
assert KLoSA psu mapping is explicit and defaults to ed
```

队列级入口 `harmonize_cohort` 在返回的 `quality` 表中记录结局检查。死亡后应答为 error。保留的 ADL 警示值、历史缺失规则、死亡日期冲突及待审覆盖为 warning。结构性缺失和源文件未提供的变量为 info。日期冲突按队列报告，其余结局标记按队列和波次报告。每个检查项仅记录是否触发，报告字段与第 7 节一致。

## 6. 复现 B 和 A1

运行时选择 `standard`、`B_v1` 或 `A1_v1`。配置加载器将 `profiles.<name>` 递归合并到顶层 standard 映射，例如 `profiles.B_v1.weight.<cohort>` 覆盖顶层 `weight.<cohort>`。未指定的字段继承顶层值。列表整体替换，显式 `null` 覆盖继承值。`wave_overrides` 按波次键精确覆盖该队列的默认来源，`when_present: true` 表示特例列存在时使用，不存在时退回默认来源。`trim` 是 profile 级标量设置，不按队列合并。profile 可增加 standard 中没有的变量，但必须提供该变量的完整定义。`B_v1` 和 `A1_v1` 允许不同的候选列优先级、ADL/IADL 缺失规则、教育折叠、死亡时间和抽样设计配置。每个运行报告记录 profile、映射版本和实际来源列。


波次年份按以下配置读取。

- standard 对 HRS 使用 `r{wave}iwendy`（访谈结束年）。其他队列逐波依次选择第一个存在的 `r{wave}iwy` 或 `r{wave}iwyear`。候选报告年份缺失或不在 `[1980, 2035]` 时，standard 将访谈年记为缺失。
- B_v1 对 HRS 使用冻结输入版本对应的固定年份表。其他队列先按同一候选顺序选列，再对缺失或越界的报告年份逐人逐波回退到 `wave_years`。年份键采用 YAML 字符串，例如 `"3": 2010`。B 的 SHARE W3 有 `r3iwstat`，且年份回退为 2010。当实现 B_v1 的波次校验时，将文件中识别的访谈状态波次与 profile 的状态波次及年份表逐项核对。变量级的 W3 结构性缺失仍按各变量声明处理。
- A1_v1 将访谈月的 15 日作为日期。各波次访谈用 `scalar_date`，保留 A1 的年、月 `int()` 转换。基线和核心/EOL 死亡日期使用 `to_datetime_coerce`。死亡日期优先 EOL，保留来源分歧标记。EOL 字段语义仍待 codebook 核对。

CHARLS 的五个二分类变量在 standard 继续处于 `pending_codebook_review`。B_v1 对糖尿病自报、心脏病、卒中和高血压启用 `legacy_missing: coerce_all_to_na`，将 Stata 扩展缺失和无法数值化的值置为缺失。运行此分支时在质量报告中记录 warning。糖尿病自报、心脏病和卒中的原数值服务于 B 的入组史判断，阳性事件取受访当波且数值等于 1。高血压仅保留 0 和 1。糖尿病用药继续待审。阶段 4 对照 B 的数值和缺失位置验证这些规则。

| 代码清单 ID | 工具模块 | B/A1 规则 |
|---|---|---|
| B03, A01, A17 | `reader` | Stata 元数据、文件格式和所需列读取 |
| B04, A02 | `missing` | 0/1 二元清理、ADL 合法范围、MHAS 替代心脏病字段 |
| B05, A03 | `wave` | 波次年份和年月日期构造 |
| B06, A04, A15 | `mapping` | 年龄、性别、教育、BMI 和 CPI/派生变量配置 |
| B07, A05 | `outcomes` | ADL、死亡状态、死亡日期和随访规则 |
| B08, A06, A19 | `ids/design` | 队列前缀、家庭键、`ed`、分层和设计自由度检查 |
| B10, B16, B18, A08, A18 | `quality` | 输入 manifest、结构断言、低频发布筛查、元数据检查 |
| B13, B14, A07 | `survey_design` | 波次权重、分层和 PSU 选择。模型拟合本身不进入工具 |

## 7. 输出设计

默认是长表，每行对应一个 `cohort|person_id|wave`。建议 Parquet 作为本地分析格式，CSV 作为互操作格式，Stata 作为可选导出。默认输出目录包括：

```text
harmonized_person_wave.parquet
harmonized_person_wave.csv              # 仅用户明确请求时生成
harmonized_person_level.parquet          # 仅完整 B_v1 运行生成
harmonized_model_intervals.parquet       # 仅完整 B_v1 运行生成
variable_dictionary.csv
coverage_matrix.csv
quality_report.json
source_columns.csv
run_metadata.json                        # 不写绝对原始路径
```

完整 B_v1 运行还生成与冻结脚本输入结构对应的个人序列表和发病后区间表。`run` 命令按配置格式写出 CSV 或 Parquet。显式指定 `outcomes` 的调试调用只返回所请求的 person-wave 结果，不生成这两张模型输入表。生成的个人级表供授权本地验证，不能发布或复制到 AI 可访问环境。

数据字典至少包含 `variable`, `label`, `type`, `cohort`, `wave`, `source_column`, `rule`, `missing_reason_values`, `comparability`, `gateway_variable`, `profile`。CSV 检查和导入必须依据字典把 `person_id`、`household_id`、`psu`、`stratum` 和源 `pid` 按字符串读取，不能由 CSV 推断为数字。覆盖矩阵使用 `cohort,wave,variable,status,source_column,structural_unavailable_waves`，状态为 `mapped`、`structural_unavailable`、`not_in_source`、`pending_review` 或 `error`。质量报告使用 `severity,rule_id,cohort,wave,variable,message,action`，不写任何个人键值。

## 8. 依赖和版本

最低 Python 3.10，阶段 4 以 Python 3.12.10 回归。核心依赖为 `pandas`、`numpy`、`pyreadstat`、`pyyaml` 和 `jsonschema`，测试使用 `pytest`。Stata 导出使用已安装的核心依赖 `pyreadstat` 写出能力。Parquet 使用可选 extra，项目元数据需声明 `parquet = ["pyarrow"]`，CLI 给出的安装命令与该 extra 同名。统计建模依赖不进入工具核心。

## 9. 扩展方式

新增变量的正常路径是只增加映射 YAML、变量字典条目和合成数据 fixture。只有新增转换算子、特殊文件格式、跨文件连接或需要新的质量规则时才改 Python 代码和测试。

新增队列通常需要新增队列 YAML、波次表、文件格式和合成 fixture。若文件格式仍是 Stata 且 ID、波次和缺失码规则可由已有算子表达，不应新增读取器。只有多文件关系、特殊压缩格式、非标准缺失值或新的抽样设计结构无法用配置表达时，才增加适配器。

映射 YAML 可公开发布，但必须确认其中的变量名、标签、规则和整理文字没有逐字复制受版权或使用条件限制的 codebook 内容。真实数据、真实 ID、个人层面日志和未审查的计数永不进入仓库。
