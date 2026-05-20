// Sample runtime graph data aligned with ess_mvp_ontology.owl
// Run schema.cypher first, then run this script in Neo4j Browser or cypher-shell.

MERGE (plant:Plant {plantCode: 'TJ'})
  SET plant.name = 'TJ Plant';

MERGE (warehouse:Warehouse {warehouseCode: 'WH-FG-01'})
  SET warehouse.name = 'FG Warehouse';

MERGE (line:ProductionLine {lineCode: 'LINE-01'})
  SET line.name = 'Line 01';

MERGE (product:Product {productCode: 'FG-001'})
  SET product.name = 'Sample FG Product',
      product.description = 'Sample finished goods product',
      product.msuFactor = 1.0,
      product.speed = 120.0,
      product.uom = 'CASE',
      product.category = 'FG',
      product.activeFlag = true;

MERGE (material:Material {materialCode: 'RM-001'})
  SET material.name = 'Sample Raw Material',
      material.description = 'Sample raw material',
      material.shelfLifeDays = 180,
      material.testValidityDays = 90,
      material.materialType = 'RM',
      material.uom = 'KG',
      material.activeFlag = true;

MERGE (supplier:Supplier {supplierCode: 'SUP-001'})
  SET supplier.supplierName = 'Sample Supplier';

MERGE (fgBatch:Batch {batchNo: 'BATCH-FG-20260414-01'})
  SET fgBatch.productionDate = date('2026-04-14'),
      fgBatch.expiryDate = date('2026-07-13'),
      fgBatch.releaseStatus = 'Released',
      fgBatch.sourceType = 'FG';

MERGE (rmBatch:Batch {batchNo: 'BATCH-RM-20260410-01'})
  SET rmBatch.productionDate = date('2026-04-10'),
      rmBatch.expiryDate = date('2026-10-07'),
      rmBatch.testExpiryDate = date('2026-07-09'),
      rmBatch.releaseStatus = 'PendingRelease',
      rmBatch.sourceType = 'RM';

MERGE (inv:InventorySnapshot {snapshotId: 'INV-2026-04-14-FG-01'})
  SET inv.snapshotDate = date('2026-04-14'),
      inv.qty = 2500.0,
      inv.msu = 132.4,
      inv.releasedQty = 2400.0,
      inv.blockedQty = 100.0,
      inv.stockStatus = 'Available';

MERGE (prodRec:ProductionRecord {productionRecordId: 'PRODREC-2026-04-14-01'})
  SET prodRec.productionDate = date('2026-04-14'),
      prodRec.actualQty = 1800.0,
      prodRec.actualMSU = 95.1,
      prodRec.lineCode = 'LINE-01';

MERGE (rule115:Rule {ruleCode: 'FG_115_MSU'})
  SET rule115.ruleName = 'Finished goods MSU threshold',
      rule115.ruleCategory = 'Inventory',
      rule115.phaseEnabledFrom = 'MVP',
      rule115.severityDefault = 'High';

MERGE (rule90d:Rule {ruleCode: 'FG_90D_SHELF_LIFE'})
  SET rule90d.ruleName = 'Finished goods shelf life threshold',
      rule90d.ruleCategory = 'ShelfLife',
      rule90d.phaseEnabledFrom = 'MVP',
      rule90d.severityDefault = 'High';

MERGE (source:SourceFile {sourceFileId: 'SRC-FG-INV-001'})
  SET source.fileName = 'inventory_fg_apr_2026.xlsx',
      source.fileType = 'xlsx',
      source.sourceChannel = 'email',
      source.receivedAt = datetime('2026-04-14T08:00:00'),
      source.versionId = 'V20260414';

MERGE (evidence:CellEvidence {evidenceId: 'EVD-001'})
  SET evidence.sheetName = 'FG Inventory',
      evidence.cellAddress = 'P72',
      evidence.cellValue = '132.4',
      evidence.formula = '=M72*N72';

MERGE (risk:RiskSignal {riskSignalId: 'RS-001'})
  SET risk.riskSignalType = 'Overstock';

MERGE (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
  SET exc.ruleCode = 'FG_115_MSU',
      exc.severity = 'High',
      exc.status = 'Open',
      exc.triggerReason = 'FG inventory MSU exceeded 115 threshold.',
      exc.createdAt = datetime('2026-04-14T09:10:00'),
      exc.baselineDate = date('2026-04-14');

MERGE (meeting:DDSMeeting {meetingId: 'DDS-2026-04-15-AM'})
  SET meeting.meetingDate = date('2026-04-15'),
      meeting.cadence = 'Daily',
      meeting.topicSummary = 'FG inventory exception review';

MERGE (decision:Decision {decisionId: 'DEC-2026-04-15-001'})
  SET decision.decisionType = 'Adjust',
      decision.owner = 'ESS Lead',
      decision.dueDate = date('2026-04-16'),
      decision.createdAt = datetime('2026-04-15T09:00:00'),
      decision.comment = 'Reduce next daily plan by 10 percent and monitor release progress.';

MERGE (action:ActionItem {actionItemId: 'ACT-2026-04-15-001'})
  SET action.owner = 'ESS Planner',
      action.dueDate = date('2026-04-16'),
      action.comment = 'Validate shipment pull-forward options.';

MERGE (constraint:Constraint {constraintId: 'CONS-2026-04-15-001'})
  SET constraint.constraintType = 'InventoryConstraint',
      constraint.status = 'Active',
      constraint.validFrom = date('2026-04-15'),
      constraint.validTo = date('2026-04-30');

MATCH (fgBatch:Batch {batchNo: 'BATCH-FG-20260414-01'})
MATCH (product:Product {productCode: 'FG-001'})
MERGE (fgBatch)-[:BELONGS_TO_PRODUCT]->(product);

MATCH (rmBatch:Batch {batchNo: 'BATCH-RM-20260410-01'})
MATCH (material:Material {materialCode: 'RM-001'})
MERGE (rmBatch)-[:BELONGS_TO_MATERIAL]->(material);

MATCH (rmBatch:Batch {batchNo: 'BATCH-RM-20260410-01'})
MATCH (supplier:Supplier {supplierCode: 'SUP-001'})
MERGE (rmBatch)-[:SUPPLIED_BY]->(supplier);

MATCH (inv:InventorySnapshot {snapshotId: 'INV-2026-04-14-FG-01'})
MATCH (fgBatch:Batch {batchNo: 'BATCH-FG-20260414-01'})
MERGE (inv)-[:FOR_BATCH]->(fgBatch);

MATCH (inv:InventorySnapshot {snapshotId: 'INV-2026-04-14-FG-01'})
MATCH (warehouse:Warehouse {warehouseCode: 'WH-FG-01'})
MERGE (inv)-[:AT_LOCATION]->(warehouse);

MATCH (prodRec:ProductionRecord {productionRecordId: 'PRODREC-2026-04-14-01'})
MATCH (product:Product {productCode: 'FG-001'})
MERGE (prodRec)-[:PRODUCES]->(product);

MATCH (prodRec:ProductionRecord {productionRecordId: 'PRODREC-2026-04-14-01'})
MATCH (material:Material {materialCode: 'RM-001'})
MERGE (prodRec)-[:CONSUMES]->(material);

MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MATCH (rule115:Rule {ruleCode: 'FG_115_MSU'})
MERGE (exc)-[:TRIGGERED_BY]->(rule115);

MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MATCH (product:Product {productCode: 'FG-001'})
MERGE (exc)-[:ABOUT]->(product);

MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MATCH (source:SourceFile {sourceFileId: 'SRC-FG-INV-001'})
MERGE (exc)-[:DERIVED_FROM]->(source);

MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MATCH (evidence:CellEvidence {evidenceId: 'EVD-001'})
MERGE (exc)-[:HAS_EVIDENCE]->(evidence);

MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MATCH (risk:RiskSignal {riskSignalId: 'RS-001'})
MERGE (exc)-[:HAS_RISK_SIGNAL]->(risk);

MATCH (meeting:DDSMeeting {meetingId: 'DDS-2026-04-15-AM'})
MATCH (decision:Decision {decisionId: 'DEC-2026-04-15-001'})
MERGE (meeting)-[:CAPTURES_DECISION]->(decision);

MATCH (decision:Decision {decisionId: 'DEC-2026-04-15-001'})
MATCH (exc:ExceptionCase {exceptionId: 'EXC-2026-04-14-001'})
MERGE (decision)-[:RESOLVES]->(exc);

MATCH (decision:Decision {decisionId: 'DEC-2026-04-15-001'})
MATCH (action:ActionItem {actionItemId: 'ACT-2026-04-15-001'})
MERGE (decision)-[:CREATES_ACTION_ITEM]->(action);

MATCH (decision:Decision {decisionId: 'DEC-2026-04-15-001'})
MATCH (constraint:Constraint {constraintId: 'CONS-2026-04-15-001'})
MERGE (decision)-[:CREATES]->(constraint);

MATCH (evidence:CellEvidence {evidenceId: 'EVD-001'})
MATCH (source:SourceFile {sourceFileId: 'SRC-FG-INV-001'})
MERGE (evidence)-[:BELONGS_TO_FILE]->(source);
