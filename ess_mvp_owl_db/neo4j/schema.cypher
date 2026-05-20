// Neo4j 5.x schema for PCC ESS MVP graph

CREATE CONSTRAINT product_code_unique IF NOT EXISTS
FOR (n:Product) REQUIRE n.productCode IS UNIQUE;

CREATE CONSTRAINT material_code_unique IF NOT EXISTS
FOR (n:Material) REQUIRE n.materialCode IS UNIQUE;

CREATE CONSTRAINT rule_code_unique IF NOT EXISTS
FOR (n:Rule) REQUIRE n.ruleCode IS UNIQUE;

CREATE CONSTRAINT exception_id_unique IF NOT EXISTS
FOR (n:ExceptionCase) REQUIRE n.exceptionId IS UNIQUE;

CREATE CONSTRAINT decision_id_unique IF NOT EXISTS
FOR (n:Decision) REQUIRE n.decisionId IS UNIQUE;

CREATE CONSTRAINT source_file_id_unique IF NOT EXISTS
FOR (n:SourceFile) REQUIRE n.sourceFileId IS UNIQUE;

CREATE CONSTRAINT evidence_id_unique IF NOT EXISTS
FOR (n:CellEvidence) REQUIRE n.evidenceId IS UNIQUE;

CREATE CONSTRAINT snapshot_id_unique IF NOT EXISTS
FOR (n:InventorySnapshot) REQUIRE n.snapshotId IS UNIQUE;

CREATE CONSTRAINT constraint_id_unique IF NOT EXISTS
FOR (n:Constraint) REQUIRE n.constraintId IS UNIQUE;

CREATE INDEX batch_no_index IF NOT EXISTS
FOR (n:Batch) ON (n.batchNo);

CREATE INDEX exception_status_index IF NOT EXISTS
FOR (n:ExceptionCase) ON (n.status);

CREATE INDEX source_file_name_index IF NOT EXISTS
FOR (n:SourceFile) ON (n.fileName);

CREATE INDEX cell_address_index IF NOT EXISTS
FOR (n:CellEvidence) ON (n.cellAddress);
