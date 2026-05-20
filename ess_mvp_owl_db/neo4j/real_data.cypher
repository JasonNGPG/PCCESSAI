// ============================================================
// PCC ESS MVP -- Fictional Demonstration Data
// All product names, batch numbers, supplier info are fictional.
// Run schema.cypher first, then run this file.
// ============================================================

// -- Infrastructure
MERGE (plant:Plant {plantCode: 'DG'})
  SET plant.name = 'Sample Vendor Co., Ltd.',
      plant.nameEn = 'Sample Vendor Co., Ltd.';
MERGE (wh_fg:Warehouse {warehouseCode: 'WH-FG-DG'})
  SET wh_fg.name = 'FG Warehouse', wh_fg.type = 'FG';
MERGE (wh_rm:Warehouse {warehouseCode: 'WH-RM-DG'})
  SET wh_rm.name = 'RM Warehouse', wh_rm.type = 'RM';
MERGE (line5:ProductionLine {lineCode: 'LINE-05'})
  SET line5.name = 'Production Line 5', line5.plantCode = 'DG';

// -- Source Files
MERGE (src:SourceFile {sourceFileId: 'SRC-FG-INV-2026-04-14'})
  SET src.fileName = 'Vendor_Inventory_2026.4.14.xlsx', src.fileType = 'xlsx',
      src.sourceChannel = 'email', src.receivedAt = datetime('2026-04-14T08:00:00');

// -- Rules
MERGE (r:Rule {ruleCode: 'AGE-001'}) SET r.ruleName='Aging RED >=90d', r.ruleCategory='AGE', r.threshold=90, r.severityDefault='Critical';
MERGE (r:Rule {ruleCode: 'AGE-002'}) SET r.ruleName='Aging YELLOW 61-89d', r.ruleCategory='AGE', r.threshold=61, r.severityDefault='High';
MERGE (r:Rule {ruleCode: 'MSU-001'}) SET r.ruleName='SKU MSU>=115', r.ruleCategory='MSU', r.threshold=115, r.severityDefault='High';
MERGE (r:Rule {ruleCode: 'FROZEN-001'}) SET r.ruleName='Frozen Batch', r.ruleCategory='FROZEN', r.severityDefault='Medium';

// -- FG Products (5 fictional)
MERGE (p:Product {productCode:'SKU-0001'}) SET p.name='Demo Soap Lavender 100g x72', p.msuFactor=980.0, p.materialCode='MAT-001', p.uom='BOX', p.category='FG', p.activeFlag=true;
MERGE (p:Product {productCode:'SKU-0002'}) SET p.name='Demo Soap Lemon 100g x72',    p.msuFactor=980.0, p.materialCode='MAT-002', p.uom='BOX', p.category='FG', p.activeFlag=true;
MERGE (p:Product {productCode:'SKU-0003'}) SET p.name='Demo Soap White 115g x72',    p.msuFactor=855.0, p.materialCode='MAT-003', p.uom='BOX', p.category='FG', p.activeFlag=true;
MERGE (p:Product {productCode:'SKU-0004'}) SET p.name='Demo Soap Herbal 125g x48',   p.msuFactor=720.0, p.materialCode='MAT-004', p.uom='BOX', p.category='FG', p.activeFlag=true;
MERGE (p:Product {productCode:'SKU-0005'}) SET p.name='Demo Liquid Refill 450ml x12',p.msuFactor=600.0, p.materialCode='MAT-005', p.uom='BOX', p.category='FG', p.activeFlag=true;

// -- RM Materials (3 fictional)
MERGE (m:Material {materialCode:'RM-001'}) SET m.name='Soap Noodle A', m.uom='MT', m.pgCode='PG-RM-001', m.materialType='RM', m.activeFlag=true;
MERGE (m:Material {materialCode:'RM-002'}) SET m.name='Soap Noodle B', m.uom='MT', m.pgCode='PG-RM-002', m.materialType='RM', m.activeFlag=true;
MERGE (m:Material {materialCode:'RM-003'}) SET m.name='Fragrance Oil',  m.uom='MT', m.pgCode='PG-RM-003', m.materialType='RM', m.activeFlag=true;

// -- FG Batches (RED / YELLOW / GREEN / Frozen)
CREATE (b:Batch {batchNo:'FG-B001',sourceType:'FG',productionDate:date('2026-01-10'),expiryDate:date('2026-07-10'),releaseStatus:'Released',storageDays:95}) WITH b MATCH (p:Product{productCode:'SKU-0001'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B002',sourceType:'FG',productionDate:date('2026-01-05'),expiryDate:date('2026-07-05'),releaseStatus:'Released',storageDays:100}) WITH b MATCH (p:Product{productCode:'SKU-0002'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B003',sourceType:'FG',productionDate:date('2026-02-05'),expiryDate:date('2026-08-05'),releaseStatus:'Released',storageDays:69}) WITH b MATCH (p:Product{productCode:'SKU-0003'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B004',sourceType:'FG',productionDate:date('2026-02-10'),expiryDate:date('2026-08-10'),releaseStatus:'Released',storageDays:64}) WITH b MATCH (p:Product{productCode:'SKU-0001'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B005',sourceType:'FG',productionDate:date('2026-03-01'),expiryDate:date('2026-09-01'),releaseStatus:'Released',storageDays:45}) WITH b MATCH (p:Product{productCode:'SKU-0004'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B006',sourceType:'FG',productionDate:date('2026-03-15'),expiryDate:date('2026-09-15'),releaseStatus:'Released',storageDays:31}) WITH b MATCH (p:Product{productCode:'SKU-0005'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B007',sourceType:'FG',productionDate:date('2026-03-20'),expiryDate:date('2026-09-20'),releaseStatus:'Released',storageDays:26}) WITH b MATCH (p:Product{productCode:'SKU-0002'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);
CREATE (b:Batch {batchNo:'FG-B008',sourceType:'FG',productionDate:date('2026-02-20'),expiryDate:date('2026-08-20'),releaseStatus:'Frozen',storageDays:54}) WITH b MATCH (p:Product{productCode:'SKU-0003'}) CREATE (b)-[:BELONGS_TO_PRODUCT]->(p);

// -- RM Batches
CREATE (b:Batch {batchNo:'RM-B001',sourceType:'RM',productionDate:date('2026-02-01'),expiryDate:date('2026-08-01'),releaseStatus:'Released',qtyMT:12.5,producibleBoxes:3200}) WITH b MATCH (m:Material{materialCode:'RM-001'}) CREATE (b)-[:BELONGS_TO_MATERIAL]->(m);
CREATE (b:Batch {batchNo:'RM-B002',sourceType:'RM',productionDate:date('2026-03-10'),expiryDate:date('2026-09-10'),releaseStatus:'Released',qtyMT:8.0,producibleBoxes:2100}) WITH b MATCH (m:Material{materialCode:'RM-002'}) CREATE (b)-[:BELONGS_TO_MATERIAL]->(m);
CREATE (b:Batch {batchNo:'RM-B003',sourceType:'RM',productionDate:date('2025-12-01'),expiryDate:date('2026-06-01'),releaseStatus:'Released',qtyMT:5.0,producibleBoxes:1300}) WITH b MATCH (m:Material{materialCode:'RM-003'}) CREATE (b)-[:BELONGS_TO_MATERIAL]->(m);

// -- Inventory Snapshots (date 2026-04-15)
MATCH (b:Batch{batchNo:'FG-B001'}) CREATE (:InventorySnapshot{snapshotId:'FG-B001_2026-04-15',snapshotDate:date('2026-04-15'),qty:150,msu:0.153,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B002'}) CREATE (:InventorySnapshot{snapshotId:'FG-B002_2026-04-15',snapshotDate:date('2026-04-15'),qty:200,msu:0.204,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B003'}) CREATE (:InventorySnapshot{snapshotId:'FG-B003_2026-04-15',snapshotDate:date('2026-04-15'),qty:300,msu:0.351,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B004'}) CREATE (:InventorySnapshot{snapshotId:'FG-B004_2026-04-15',snapshotDate:date('2026-04-15'),qty:500,msu:0.510,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B005'}) CREATE (:InventorySnapshot{snapshotId:'FG-B005_2026-04-15',snapshotDate:date('2026-04-15'),qty:400,msu:0.556,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B006'}) CREATE (:InventorySnapshot{snapshotId:'FG-B006_2026-04-15',snapshotDate:date('2026-04-15'),qty:250,msu:0.417,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B007'}) CREATE (:InventorySnapshot{snapshotId:'FG-B007_2026-04-15',snapshotDate:date('2026-04-15'),qty:180,msu:0.184,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'FG-B008'}) CREATE (:InventorySnapshot{snapshotId:'FG-B008_2026-04-15',snapshotDate:date('2026-04-15'),qty:100,msu:0.117,stockStatus:'Frozen',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'RM-B001'}) CREATE (:InventorySnapshot{snapshotId:'RM-B001_2026-04-15',snapshotDate:date('2026-04-15'),qty:12.5,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'RM-B002'}) CREATE (:InventorySnapshot{snapshotId:'RM-B002_2026-04-15',snapshotDate:date('2026-04-15'),qty:8.0,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);
MATCH (b:Batch{batchNo:'RM-B003'}) CREATE (:InventorySnapshot{snapshotId:'RM-B003_2026-04-15',snapshotDate:date('2026-04-15'),qty:5.0,stockStatus:'Released',sourceFile:'demo',importedAt:'2026-04-15T13:00:00Z'})-[:FOR_BATCH]->(b);

// -- Exception Cases
MATCH (r:Rule{ruleCode:'AGE-001'}),(b:Batch{batchNo:'FG-B001'}) CREATE (exc:ExceptionCase{exceptionId:'AUTO-AGE001-FGB001',status:'Open',severity:'Critical',triggerReason:'Batch aging 95d >= 90',source:'auto',createdAt:datetime('2026-04-15T13:00:00')})-[:TRIGGERED_BY]->(r), (exc)-[:ABOUT]->(b);
MATCH (r:Rule{ruleCode:'AGE-001'}),(b:Batch{batchNo:'FG-B002'}) CREATE (exc:ExceptionCase{exceptionId:'AUTO-AGE001-FGB002',status:'Open',severity:'Critical',triggerReason:'Batch aging 100d >= 90',source:'auto',createdAt:datetime('2026-04-15T13:00:00')})-[:TRIGGERED_BY]->(r), (exc)-[:ABOUT]->(b);
MATCH (r:Rule{ruleCode:'AGE-002'}),(b:Batch{batchNo:'FG-B003'}) CREATE (exc:ExceptionCase{exceptionId:'AUTO-AGE002-FGB003',status:'Open',severity:'High',triggerReason:'Batch aging 69d in 61-89',source:'auto',createdAt:datetime('2026-04-15T13:00:00')})-[:TRIGGERED_BY]->(r), (exc)-[:ABOUT]->(b);
MATCH (r:Rule{ruleCode:'FROZEN-001'}),(b:Batch{batchNo:'FG-B008'}) CREATE (exc:ExceptionCase{exceptionId:'AUTO-FROZEN-FGB008',status:'Open',severity:'Medium',triggerReason:'Batch is Frozen',source:'auto',createdAt:datetime('2026-04-15T13:00:00')})-[:TRIGGERED_BY]->(r), (exc)-[:ABOUT]->(b);

// -- Risk Signals
CREATE (:RiskSignal{signalId:'RS-001',riskSignalType:'Aging',severity:'High',description:'2 RED batches',createdAt:datetime('2026-04-15T13:00:00')});
MATCH (exc:ExceptionCase{exceptionId:'AUTO-AGE001-FGB001'}),(rs:RiskSignal{signalId:'RS-001'}) CREATE (exc)-[:HAS_RISK_SIGNAL]->(rs);

// -- Production Records
MATCH (p:Product{productCode:'SKU-0001'}) CREATE (:ProductionRecord{productionRecordId:'PR-001',productionDate:date('2026-04-14'),actualQty:500,actualMSU:0.510})-[:PRODUCES]->(p);
MATCH (p:Product{productCode:'SKU-0003'}) CREATE (:ProductionRecord{productionRecordId:'PR-002',productionDate:date('2026-04-14'),actualQty:300,actualMSU:0.351})-[:PRODUCES]->(p);

// -- Daily Plans
MATCH (p:Product{productCode:'SKU-0001'}) CREATE (:DailyPlan{planId:'DP-001',planDate:date('2026-04-15'),planQty:600,planMSU:0.612,line:'Line-05'})-[:PLANS_PRODUCT]->(p);
MATCH (p:Product{productCode:'SKU-0002'}) CREATE (:DailyPlan{planId:'DP-002',planDate:date('2026-04-15'),planQty:400,planMSU:0.408,line:'Line-05'})-[:PLANS_PRODUCT]->(p);

// -- Shipment Plans
MATCH (p:Product{productCode:'SKU-0001'}) CREATE (:ShipmentPlan{planId:'SP-001',plannedQtyCS:2000,suFactor:980.0,plannedMSU:2.041})-[:SHIPS_PRODUCT]->(p);
MATCH (p:Product{productCode:'SKU-0002'}) CREATE (:ShipmentPlan{planId:'SP-002',plannedQtyCS:1500,suFactor:980.0,plannedMSU:1.531})-[:SHIPS_PRODUCT]->(p);

// -- DDS Meeting + Decision + ActionItem
CREATE (m:DDSMeeting{meetingId:'DDS-2026-04-15',meetingDate:date('2026-04-15'),topicSummary:'Review RED aging + frozen batches'});
CREATE (d:Decision{decisionId:'DEC-001',decisionType:'Disposition',owner:'Planner A',comment:'Prioritize FG-B001/B002 for urgent shipment'});
CREATE (a:ActionItem{actionItemId:'ACT-001',owner:'Planner A',dueDate:date('2026-04-17'),status:'Open',description:'Coordinate expedited dispatch'});
MATCH (m:DDSMeeting{meetingId:'DDS-2026-04-15'}),(d:Decision{decisionId:'DEC-001'}) CREATE (m)-[:CAPTURES_DECISION]->(d);
MATCH (d:Decision{decisionId:'DEC-001'}),(exc:ExceptionCase{exceptionId:'AUTO-AGE001-FGB001'}) CREATE (d)-[:RESOLVES]->(exc);
MATCH (d:Decision{decisionId:'DEC-001'}),(a:ActionItem{actionItemId:'ACT-001'}) CREATE (d)-[:CREATES_ACTION_ITEM]->(a);
