# 分析约定

`analysis.json` 的基本结构如下。每个条目的 `id/source/acceptance` 从目录原样读取。PDF 来源保留摘要、条目和页码。前端页面及组件按下方映射表补齐字段。

```json
{
  "version": 2,
  "module": "M02",
  "layer": "frontend",
  "requirements": [{
    "id": "RES-01",
    "source": {},
    "acceptance": [],
    "scenarios": [{
      "id": "RES-01.S01",
      "covers": [1],
      "preconditions": ["已确认的初态和数据来源"],
      "actions": ["从场景入口执行操作"],
      "expected": ["covers引用的可观察结果"],
      "depends_on": [],
      "objects": [{
        "kind": "page", "key": "/manage/rooms",
        "status": "existing", "evidence": "本模块routes.ts及相关观察位置"
      }],
      "cells": []
    }]
  }],
  "issues": []
}
```

示例的source和acceptance必须换成权威目录实际值。covers从1编号，合并覆盖必须完整。depends_on引用本分析稳定场景ID，必须无环；跨模块依赖另记公开契约和integration_dependencies。

对象kind可为page/component/api/table/constraint/task，status为existing/missing/unverified。证据具体到文件、接口观察或数据库查询。名称不能直接猜成选择器；采样缺口与待实现项分别记录。

重大歧义写影响、已查依据、候选和解除条件，记录实际用户回复来源。沿用现有最小department_code，不增加组织树。工具检查所有权、来源、覆盖、ID和依赖，AI仍需核对语义；测试阶段按campus-test补cells。

## 原文与对象映射

按[原文与场景映射](source-and-scenarios.md)写入 `source_snapshots`、`boundary`、`original_text` 和 `business_scene_refs`，并回查源文件。Q/U/A 问题和逐字依据写入顶层 `issues`。

### 需求与界面映射表

**每个前端场景一张表，表题写需求 ID 和场景 ID。** 按原文顺序列出入口、操作控件及需要核对的结果或提示。每行保存在该场景的 `objects[]`，保留 `kind` 为 `page` 或 `component`，交接时从同一批记录展示下列八列。纯后端对象继续用上面的对象格式。

示例取自当前报修源码。需求 `M3-01`，场景 `M3-01.S01`（`S050.SC01`）：

| 需求原词 | 所属页面 | 对象标识 | 文案键 | 中文文案 | 英文文案 | 对象状态 | 核验依据 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 填写非空故障说明 | 报修页 | `data-test="description"` | `modules.repair.description` | 故障说明 | Fault description | existing | 源码：`ReportForm.vue:63`，`zh-CN.ts:3`、`en.ts:3`；运行未核验 |
| 点击提交 | 报修页 | `data-test="submit-report"` | `modules.repair.submit` | 提交报修 | Submit report | existing | 源码：`ReportForm.vue:65`，`zh-CN.ts:2`、`en.ts:2`；运行未核验 |

- 八列依次对应 `source_quote`、`parent`、`key`、`i18n_key`、`zh_cn`、`en`、`status`、`evidence`。原词逐字摘自场景或验收条目。对象标识取自实际路由或控件；文案键取自组件绑定，中英文分别查模块字典。固定字面量照录。
- 无可见文字时，文案栏显示“无可见文字”。没有文案键时显示“无文案键”。尚未查到的值显示“待核验”。这些缺值在 JSON 中写 `null`，由 `evidence` 写明原因。图标按钮可在依据中记录其可访问名称。
- `existing` 写明源码位置或运行证据。只有源码时标“运行未核验”。`unverified` 写明已试动作，标识未知时用场景内稳定编号并标“待核验”。`missing` 写明缺失依据，对象标识标为拟用，未实现的文案显示“待实现”。
- 批准原文或已确认决定要求逐字显示时，用指定文字核对对应语言，差异登记到 `issues`。其余文案如实记录，按场景描述的行为验收。

### 待实现组件 / 页面表

| 对象 ID | 名称 | 约定 key | 类型 | 所属页面 | 触发场景 | 状态 | 依据 |
|---|---|---|---|---|---|---|---|

从同一批 `objects[]` 取 `status=missing` 的页面和组件，每项一行。对象 ID 沿用边界记录的标识；使用稳定 key 作标识的对象直接沿用该 key。名称填需求原词，触发场景填所属场景 ID。已确认缺失才列入此表。

analysis 固定后不追加运行状态或修改对象状态，以免破坏 test-plan 摘要；实现结果关联原 key 写入私有 runs。
若需改需求解释或测试方案，先 reset 相应检查点，保留旧证据，再建立新 Red / Green 链路。
