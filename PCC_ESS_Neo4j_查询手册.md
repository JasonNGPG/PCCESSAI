# PCC ESS Agent — Neo4j 查询手册 v1.1

**版本：** 1.1 · **日期：** 2026-05-15  
**适用对象：** ESS 计划员、系统管理员、数据分析人员  
**访问地址：** Neo4j Browser `http://localhost:7474` 或 Bolt `bolt://localhost:7687`

---

## 目录

1. [数据模型速览](#1-数据模型速览)
2. [节点与属性字典](#2-节点与属性字典)
3. [关系类型字典](#3-关系类型字典)
4. [常用查询模板](#4-常用查询模板)
5. [爆仓预警相关查询](#5-爆仓预警相关查询)
6. [排产计划查询](#6-排产计划查询)
7. [数据质量检查](#7-数据质量检查)
8. [维护操作](#8-维护操作)

---

## 变更历史

| 版本 | 日期 | 变更内容 |
|---|---|---|
| **v1.1** | **2026-05-15** | **首版：基于 v1.1 架构，涵盖 DailyPlan / ShipmentPlan / overflow 相关全部查询** |

---

## 1. 数据模型速览

### 1.1 节点分类

**主数据节点（永久保留，不随导入清空）**

| 标签 | 说明 | 主键属性 |
|---|---|---|
| `Product` | 成品 SKU | `productCode` |
| `Material` | 皂粒原料 | `materialCode` |
| `Rule` | 预警规则 | `ruleCode` |
| `DDSMeeting` | DDS 会议 | `meetingId` |
| `Decision` | 会议决策 | `decisionId` |
| `ActionItem` | 行动项 | `actionId` |
| `Plant` | 工厂 | `plantCode` |
| `Warehouse` | 仓库 | `warehouseCode` |
| `ProductionLine` | 产线 | `lineCode` |
| `SourceFile` | 原始文件 | `fileName` |
| `RiskSignal` | 风险信号 | `signalId` |
| `ProductionRecord` | 历史生产记录 | `recordId` |

**运营数据节点（每次导入前 wipe 清空，然后重建）**

| 标签 | 说明 | 主键属性 |
|---|---|---|
| `Batch` | 库存批次（FG/RM） | `batchNo` |
| `InventorySnapshot` | 某批次某日库存快照 | `snapshotId` |
| `ExceptionCase` | 预警例外 | `exceptionId` |
| `DailyPlan` | 每日排产计划行 | `planId` |
| `WeeklyPlan` | 周排产计划（预留） | `planId` |
| `ShipmentPlan` | 月度计划发货 | `planId` |

### 1.2 架构示意

```
(Product) <-[:BELONGS_TO_PRODUCT]- (Batch) <-[:FOR_BATCH]- (InventorySnapshot)
(Material) <-[:BELONGS_TO_MATERIAL]- (Batch)
(Rule) <-[:TRIGGERED_BY]- (ExceptionCase) -[:ABOUT]-> (Batch|Product)
(DDSMeeting) -[:CAPTURES_DECISION]-> (Decision) -[:RESOLVES]-> (ExceptionCase)
(DailyPlan) -[:PLANS_PRODUCT]-> (Product)
(ShipmentPlan) -[:SHIPS_PRODUCT]-> (Product)
```

---

## 2. 节点与属性字典

### 2.1 Product（成品 SKU）

| 属性 | 类型 | 说明 |
|---|---|---|
| `productCode` | String | 宝洁物料编码（主键） |
| `name` | String | 产品描述 |
| `uom` | String | 计量单位（BOX） |
| `msuFactor` | Float | SU 系数，MSU = qty / msuFactor |
| `materialCode` | String | 对应皂粒物料编码 |
| `activeFlag` | Boolean | 是否在用 |

### 2.2 Material（皂粒原料）

| 属性 | 类型 | 说明 |
|---|---|---|
| `materialCode` | String | 物料编码（主键） |
| `name` | String | 原料名称 |
| `uom` | String | 计量单位（MT） |
| `pgCode` | String | 宝洁编码 |
| `materialType` | String | 固定为 "RM" |
| `activeFlag` | Boolean | 是否在用 |

### 2.3 Batch（库存批次）

| 属性 | 类型 | 说明 |
|---|---|---|
| `batchNo` | String | 批次号（主键） |
| `sourceType` | String | "FG"（成品）或 "RM"（皂粒） |
| `productionDate` | Date | 生产日期 |
| `expiryDate` | Date | 截止日期 |
| `releaseStatus` | String | 已放行/冻结破箱/冻结/Blocked 等 |
| `storageDays` | Float | 存储天数（来自 Excel，近似值） |
| `qtyMT` | Float | 皂粒库存量（MT，仅 RM） |
| `producibleBoxes` | Float | 可生产箱数（仅 RM） |

### 2.4 InventorySnapshot（库存快照）

| 属性 | 类型 | 说明 |
|---|---|---|
| `snapshotId` | String | `batchNo_YYYY-MM-DD`（主键） |
| `snapshotDate` | Date | 快照日期（文件日期 +1 天） |
| `qty` | Float | 期末库存（箱/MT） |
| `msu` | Float | 期末库存（MSU，仅 FG） |
| `e303Qty` | Float | E303 库存（仅 FG） |
| `pendingQty` | Float | 待 GR 库存（仅 FG） |
| `stockStatus` | String | 库存状态/释放状态 |
| `sourceFile` | String | 来源文件供应商名 |
| `importedAt` | String | 导入时间戳（UTC） |

### 2.5 ExceptionCase（预警例外）

| 属性 | 类型 | 说明 |
|---|---|---|
| `exceptionId` | String | 如 `AUTO-AGE002-6066A664FY`（主键） |
| `status` | String | "Open" / "Resolved" |
| `severity` | String | "Critical" / "High" / "Medium" |
| `triggerReason` | String | 预警说明文字 |
| `source` | String | "auto"（系统生成）或 "manual" |
| `createdAt` | DateTime | 创建时间 |

### 2.6 Rule（预警规则）

| 属性 | 类型 | 说明 |
|---|---|---|
| `ruleCode` | String | 如 "AGE-002"（主键） |
| `name` | String | 规则名称 |
| `category` | String | "AGE" / "MSU" / "FROZEN" |
| `threshold` | Integer | 阈值 |

**内置规则：**

| ruleCode | 触发条件 | severity |
|---|---|---|
| `AGE-001` | FG 批次库龄 ≥ 90 天（非冻结） | Critical |
| `AGE-002` | FG 批次库龄 61–89 天（非冻结） | High |
| `MSU-001` | 某 SKU 总 MSU ≥ 115 | High |
| `FROZEN-001` | 批次状态为冻结/破箱 | Medium |

### 2.7 DailyPlan（排产计划行，v1.1 新增）

| 属性 | 类型 | 说明 |
|---|---|---|
| `planId` | String | 唯一 ID（主键） |
| `planTime` | DateTime | 排产日期时间 |
| `planDate` | Date | 排产日期（仅日期部分） |
| `productCode` | String | 产品编码 |
| `productName` | String | 产品名称 |
| `planQtyCS` | Float | 计划产量（箱） |
| `actualQtyCS` | Float | 实际产量（箱） |
| `planMSU` | Float | 计划产量（MSU） |
| `actualMSU` | Float | 实际产量（MSU） |
| `productType` | String | "成品" / "半品" / null |
| `isChangeOver` | Boolean | 是否为换线/停机 |
| `line` | String | "宝洁线" / "二线" / "裹膜" |

### 2.8 ShipmentPlan（计划发货，v1.1 新增）

| 属性 | 类型 | 说明 |
|---|---|---|
| `planId` | String | 唯一 ID（主键） |
| `productCode` | String | 产品编码 |
| `suFactor` | Float | SU 系数 |
| `plannedQtyCS` | Float | 计划发货量（箱） |
| `plannedMSU` | Float | 计划发货量（MSU）|
| `vendor` | String | 供应商名 |

---

## 3. 关系类型字典

| 关系类型 | 起点 | 终点 | 说明 |
|---|---|---|---|
| `BELONGS_TO_PRODUCT` | Batch | Product | FG 批次归属成品 |
| `BELONGS_TO_MATERIAL` | Batch | Material | RM 批次归属原料 |
| `FOR_BATCH` | InventorySnapshot | Batch | 快照对应批次 |
| `TRIGGERED_BY` | ExceptionCase | Rule | 预警触发规则 |
| `ABOUT` | ExceptionCase | Batch/Product | 预警关联对象 |
| `RESOLVES` | Decision | ExceptionCase | 决策解决预警 |
| `CAPTURES_DECISION` | DDSMeeting | Decision | 会议记录决策 |
| `HAS_RISK_SIGNAL` | Batch | RiskSignal | 批次风险信号 |
| `PLANS_PRODUCT` | DailyPlan | Product | 排产计划对应产品 |
| `SHIPS_PRODUCT` | ShipmentPlan | Product | 计划发货对应产品 |

---

## 4. 常用查询模板

### 4.1 库存总览

```cypher
// FG 成品库存总 MSU
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})
RETURN sum(inv.msu) AS totalFgMSU, count(b) AS batchCount

// RM 皂粒库存
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'RM'})
RETURN sum(inv.qty) AS totalRmQtyMT, count(b) AS batchCount

// 按 SKU 汇总 FG 库存 MSU
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})-[:BELONGS_TO_PRODUCT]->(p:Product)
RETURN p.productCode, p.name, sum(inv.msu) AS totalMSU, sum(inv.qty) AS totalBoxes
ORDER BY totalMSU DESC
```

### 4.2 库龄预警批次

```cypher
// 红色预警：库龄 ≥ 90 天
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})-[:BELONGS_TO_PRODUCT]->(p:Product)
WITH b, p, inv, duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
WHERE ageDays >= 90
RETURN p.productCode, p.name, b.batchNo, ageDays, inv.qty, inv.msu, b.releaseStatus
ORDER BY ageDays DESC

// 黄色预警：61-89 天
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})-[:BELONGS_TO_PRODUCT]->(p:Product)
WITH b, p, inv, duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
WHERE ageDays >= 61 AND ageDays < 90
RETURN p.productCode, p.name, b.batchNo, ageDays, inv.qty, inv.msu, b.releaseStatus
ORDER BY ageDays DESC
```

### 4.3 冻结批次

```cypher
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch)-[:BELONGS_TO_PRODUCT]->(p:Product)
WHERE b.releaseStatus IN ['Frozen','冻结','冻结破箱','破箱','Blocked']
RETURN p.name, b.batchNo, b.releaseStatus, inv.qty,
       duration.inDays(b.productionDate, inv.snapshotDate).days AS ageDays
ORDER BY ageDays DESC
```

### 4.4 未处理例外（Open ExceptionCase）

```cypher
MATCH (exc:ExceptionCase {status: 'Open'})-[:TRIGGERED_BY]->(r:Rule)
OPTIONAL MATCH (exc)-[:ABOUT]->(target)
RETURN exc.exceptionId, exc.severity, r.ruleCode, exc.triggerReason,
       labels(target)[0] AS targetType, 
       CASE WHEN target:Batch THEN target.batchNo ELSE target.productCode END AS targetKey
ORDER BY 
  CASE exc.severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 ELSE 3 END
```

### 4.5 单批次完整画像

```cypher
// 将 6066A664FY 替换为实际批次号
MATCH (b:Batch {batchNo: '6066A664FY'})
OPTIONAL MATCH (b)-[:BELONGS_TO_PRODUCT]->(p:Product)
OPTIONAL MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b)
OPTIONAL MATCH (exc:ExceptionCase)-[:ABOUT]->(b)
RETURN b, p, inv, collect(exc) AS exceptions
```

### 4.6 各类节点数量统计

```cypher
MATCH (n)
WHERE n:DailyPlan OR n:ShipmentPlan OR n:InventorySnapshot
   OR n:Batch OR n:ExceptionCase OR n:Product OR n:Material
RETURN labels(n)[0] AS label, count(n) AS cnt
ORDER BY cnt DESC
```

---

## 5. 爆仓预警相关查询

### 5.1 当前 FG 总库存 MSU（仅成品，排除皂粒）

```cypher
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})
RETURN sum(coalesce(inv.msu, 0)) AS currentFgMSU
```

### 5.2 计划发货总 MSU

```cypher
MATCH (s:ShipmentPlan)
RETURN sum(coalesce(s.plannedMSU, 0)) AS totalShipMSU, count(s) AS skuCount
```

### 5.3 计划发货明细

```cypher
MATCH (s:ShipmentPlan)
OPTIONAL MATCH (s)-[:SHIPS_PRODUCT]->(p:Product)
RETURN s.productCode, p.name, s.plannedQtyCS, s.plannedMSU, s.suFactor
ORDER BY s.plannedMSU DESC
```

### 5.4 宝洁线未来排产（isChangeOver=false 且 productType='成品'）

```cypher
MATCH (dp:DailyPlan)
WHERE dp.line = '宝洁线'
  AND dp.isChangeOver = false
  AND dp.productType = '成品'
RETURN dp.planDate, dp.productCode, dp.productName, dp.planMSU, dp.actualMSU
ORDER BY dp.planTime ASC
```

### 5.5 手动复现爆仓预警逻辑

```cypher
// 第一步：取净库存
MATCH (inv:InventorySnapshot)-[:FOR_BATCH]->(b:Batch {sourceType:'FG'})
WITH sum(coalesce(inv.msu,0)) AS fgMSU
MATCH (s:ShipmentPlan)
WITH fgMSU, sum(coalesce(s.plannedMSU,0)) AS shipMSU
RETURN fgMSU, shipMSU, fgMSU - shipMSU AS baseMSU

// 第二步：未来宝洁线成品排产总 MSU
MATCH (dp:DailyPlan)
WHERE dp.line = '宝洁线' AND dp.isChangeOver = false AND dp.productType = '成品'
RETURN sum(coalesce(dp.planMSU,0)) AS futurePlanMSU
```

---

## 6. 排产计划查询

### 6.1 按产线汇总排产量

```cypher
MATCH (dp:DailyPlan)
WHERE dp.isChangeOver = false AND dp.productType = '成品'
RETURN dp.line, 
       sum(dp.planMSU)   AS totalPlanMSU,
       sum(dp.actualMSU) AS totalActualMSU,
       count(dp)         AS rows
ORDER BY dp.line
```

### 6.2 宝洁线按日排产汇总

```cypher
MATCH (dp:DailyPlan {line: '宝洁线'})
WHERE dp.isChangeOver = false
RETURN dp.planDate, 
       sum(dp.planMSU)   AS dayPlanMSU,
       sum(dp.actualMSU) AS dayActualMSU
ORDER BY dp.planDate ASC
```

### 6.3 指定日期后的未来排产

```cypher
// 将 2026-05-15 改为所需日期
MATCH (dp:DailyPlan)
WHERE dp.planDate > date('2026-05-15')
  AND dp.line = '宝洁线'
  AND dp.isChangeOver = false
  AND dp.productType = '成品'
RETURN dp.planDate, dp.productCode, dp.productName, dp.planMSU
ORDER BY dp.planTime ASC
```

### 6.4 各 SKU 计划产量 vs 实际产量

```cypher
MATCH (dp:DailyPlan)
WHERE dp.isChangeOver = false AND dp.productType = '成品'
RETURN dp.productCode, dp.productName, dp.line,
       sum(dp.planMSU)   AS planMSU,
       sum(dp.actualMSU) AS actualMSU,
       CASE WHEN sum(dp.planMSU) > 0
            THEN round(sum(dp.actualMSU) / sum(dp.planMSU) * 100, 1)
            ELSE null END AS achieveRate
ORDER BY planMSU DESC
```

### 6.5 停机/换线排查

```cypher
MATCH (dp:DailyPlan {isChangeOver: true})
RETURN dp.line, dp.planDate, dp.productName, dp.planTime
ORDER BY dp.planTime ASC
```

---

## 7. 数据质量检查

### 7.1 快照日期检查

```cypher
// 查看所有快照日期（应只有一个日期）
MATCH (inv:InventorySnapshot)
RETURN DISTINCT inv.snapshotDate, count(inv) AS cnt
ORDER BY inv.snapshotDate DESC
```

### 7.2 孤立 Batch（无 InventorySnapshot 关联）

```cypher
MATCH (b:Batch)
WHERE NOT (b)<-[:FOR_BATCH]-(:InventorySnapshot)
RETURN b.batchNo, b.sourceType, b.releaseStatus
```

### 7.3 DailyPlan 无 PLANS_PRODUCT 关系（产品编码未匹配）

```cypher
MATCH (dp:DailyPlan)
WHERE NOT (dp)-[:PLANS_PRODUCT]->(:Product)
  AND dp.productCode IS NOT NULL
  AND dp.isChangeOver = false
RETURN dp.productCode, dp.productName, count(dp) AS cnt
ORDER BY cnt DESC
LIMIT 20
```

### 7.4 ShipmentPlan 无 SHIPS_PRODUCT 关系

```cypher
MATCH (s:ShipmentPlan)
WHERE NOT (s)-[:SHIPS_PRODUCT]->(:Product)
RETURN s.productCode, s.plannedMSU
```

### 7.5 重复 ExceptionCase 检查

```cypher
MATCH (exc:ExceptionCase)
RETURN exc.exceptionId, count(exc) AS cnt
HAVING cnt > 1
ORDER BY cnt DESC
```

### 7.6 全库节点计数汇总

```cypher
MATCH (n)
RETURN labels(n)[0] AS label, count(n) AS cnt
ORDER BY cnt DESC
```

---

## 8. 维护操作

> ⚠️ 以下操作具有破坏性，请在确认后执行。

### 8.1 手动清空运营数据（等同 wipe_operational_data）

```cypher
MATCH (inv:InventorySnapshot) DETACH DELETE inv;
MATCH (b:Batch) DETACH DELETE b;
MATCH (exc:ExceptionCase {source: 'auto'}) DETACH DELETE exc;
MATCH (p:DailyPlan) DETACH DELETE p;
MATCH (p:WeeklyPlan) DETACH DELETE p;
MATCH (s:ShipmentPlan) DETACH DELETE s;
```

### 8.2 清空所有数据（危险！慎用）

```cypher
MATCH (n) DETACH DELETE n;
```

### 8.3 查看所有 Rule 节点

```cypher
MATCH (r:Rule) RETURN r ORDER BY r.ruleCode
```

### 8.4 手动标记 ExceptionCase 为已解决

```cypher
// 将 AUTO-AGE002-6066A664FY 替换为实际 ID
MATCH (exc:ExceptionCase {exceptionId: 'AUTO-AGE002-6066A664FY'})
SET exc.status = 'Resolved', exc.resolvedAt = datetime()
RETURN exc
```

### 8.5 创建/确认约束索引

```cypher
// 查看现有约束
SHOW CONSTRAINTS;

// 为常用节点创建唯一约束（首次部署执行）
CREATE CONSTRAINT ON (p:Product)            ASSERT p.productCode  IS UNIQUE;
CREATE CONSTRAINT ON (m:Material)           ASSERT m.materialCode IS UNIQUE;
CREATE CONSTRAINT ON (b:Batch)              ASSERT b.batchNo      IS UNIQUE;
CREATE CONSTRAINT ON (inv:InventorySnapshot) ASSERT inv.snapshotId IS UNIQUE;
CREATE CONSTRAINT ON (exc:ExceptionCase)    ASSERT exc.exceptionId IS UNIQUE;
CREATE CONSTRAINT ON (dp:DailyPlan)         ASSERT dp.planId       IS UNIQUE;
CREATE CONSTRAINT ON (sp:ShipmentPlan)      ASSERT sp.planId       IS UNIQUE;
```

### 8.6 性能优化：创建属性索引

```cypher
CREATE INDEX ON :Batch(sourceType);
CREATE INDEX ON :DailyPlan(line);
CREATE INDEX ON :DailyPlan(planDate);
CREATE INDEX ON :InventorySnapshot(snapshotDate);
CREATE INDEX ON :ExceptionCase(status);
CREATE INDEX ON :ExceptionCase(source);
```

---

## 附录：快速参考卡

### 预警阈值

| 规则 | 阈值 | severity |
|---|---|---|
| AGE-001 | 库龄 ≥ 90 天（非冻结 FG） | Critical 🔴 |
| AGE-002 | 库龄 61–89 天（非冻结 FG） | High 🟡 |
| MSU-001 | SKU 总 MSU ≥ 115 | High 🟡 |
| FROZEN-001 | 冻结/破箱状态 | Medium 🔵 |
| 爆仓预警 | 预测库存总量 > 130 MSU | — ⚠️ |

### 常用字段速记

| 需要查询 | 关键属性 | 节点 |
|---|---|---|
| 某批次库龄 | `duration.inDays(b.productionDate, inv.snapshotDate).days` | Batch + InventorySnapshot |
| 某批次是否冻结 | `b.releaseStatus` | Batch |
| 某 SKU 总库存 MSU | `sum(inv.msu)` | InventorySnapshot |
| 计划发货 MSU | `s.plannedMSU` | ShipmentPlan |
| 排产计划 MSU | `dp.planMSU` / `dp.actualMSU` | DailyPlan |
| 快照日期 | `inv.snapshotDate` | InventorySnapshot |
