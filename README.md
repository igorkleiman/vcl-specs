# vcl-specs

**Virtual Canonical Layer – Transformation Specs (TS) as Code**

This repository implements the **Virtual Canonical Layer (VCL)** for the Enterprise Data Lakehouse.  
It provides a **semantically governed, versioned, and testable** approach to transforming **HRV (Harmonized Record Vault)** data—optionally via **AT (Access Templates)**—into canonical views that feed **FDM (Functional Data Marts / data products)**.

---

## 🚀 Purpose

- Define **canonical models** as YAML specifications (`spec.yaml`), versioned and governed.
- Enforce **semantic consistency** using financial-industry standards (e.g., **ISO 20022**, **LEI/ISO 17442**, **IBAN/ISO 13616**, **ISO 4217**, **ISO 3166**).
- Enable **column-level lineage** HRV → (AT) → **VCL** → **FDM**.
- Apply **data quality gates** (fail-closed for critical rules).
- Enforce **policy/PII tagging and masking** by design.
- Support **CI/CD automation** (schema validation, breaking-change detection, unit tests).
- Fit the **GCP** reference stack (BigQuery, Dataplex, Dataproc Serverless, Composer, Cloud Build, OpenLineage on Cloud Run/GKE).

---

## 🔎 The Intent of the Virtual Canonical Layer (VCL)

The **Virtual Canonical Layer (VCL)** is not a storage tier, but a **semantic lens** through which we view and relate data in the Enterprise Data Lakehouse.

**Flow of layers:**

1. **RAW** 
2. **HRV (Harmonized Record Vault)**  
    Normalized *“orphan”* records, with no relationships.<br>

3. **AT (Access Templates)** 
  Purely technical, optional performance scaffolding: denormalizations, materialized views, caches.  
  ⚠️ **AT introduces no new semantics** — it only improves read performance.<br>

4. **VCL (Virtual Canonical Layer)**  
  The **semantic contracts** that assemble orphans into canonical business entities  
  (e.g., *Party, Account, Instrument, Transaction*).  
  - Kept **virtual** (BigQuery views, Delta views, Snowflake secure views).  
  - **No data persistence**.  
  - Acts like a **lens** to expose canonical structures without copying/moving data.<br>
  
5. **FDM (Functional Data Mart / Data Product)**  
  Where actual **materialization** happens — tables, MVs, pipelines — to meet SLAs, serve business use cases, and satisfy regulatory requirements.

---
## 📖 Conceptual Model Narrative

The data platform separates **persistent harmonized records** from **transient canonical models** by means of two distinct layers:  



### 1. RAW Layer – Orphan Assets
The **RAW layer** ingests source system data *as-is*.  
Here, the term **“orphan”** means:  
- Assets are **isolated**, one-to-one copies of source structures.  
- No reconciliation or harmonization is applied.  
- They exist purely for **lineage, audit, and traceability**.  

In RAW, data is orphaned in the truest sense: *disconnected technical replicas without business integration*.

---

### 2. Harmonized Record Vault (HRV) – System of Record
HRV is the **authoritative system of record**.  
It is often misunderstood as containing “orphans” too, but the meaning is different here:  

- **RAW orphans** = technical replicas of source tables.  
- **HRV orphans** = **business entities that stand on their own** (e.g., Party, Account).  
  - They are not “orphans” because they are raw or disconnected.  
  - They are **harmonized, reconciled records**, curated into a **single version of truth**.  
  - They are “orphan” only in the sense that each entity (Party, Account) exists as an **independent record** in the system of record.

Examples in HRV:  
- `party_core` → harmonized Party record  
- `account_core` → harmonized Account record  
- `party_account_link` → harmonized **relationship entity** between Party and Account  

Including `party_account_link` in HRV does **not violate the orphan principle**.  
On the contrary, it reinforces HRV’s role as a **system of record**:  
- Relationships are **first-class business facts**.  
- Persisting them ensures **traceability, auditability, and reuse** across all downstream products.

---

### 3. AT (Access Templates) – Performance Scaffolding (Optional)
AT is an **optional, purely technical layer** introduced between **HRV and VCL**.  

- Implements **denormalizations, materialized views, or caches**.  
- **AT introduces no new semantics** — it only improves read performance for consumers of HRV.  
- AT is typically **skipped in PoC/demo scenarios** where performance optimization is not in scope.  

Examples:  
- Pre-joined Party–Account access templates for reporting.  
- Materialized aggregates to speed up canonical model creation.  
- Cached lookups for high-frequency VCL projections.  

👉 **AT = performance scaffolding, not a semantic layer**.  

---

### 4. Virtual Canonical Layer (VCL) – Transient Canonical Models
VCL provides **transient, metadata-driven canonical models**.  
These are **business domain–specific or data product–specific** representations, defined virtually and not persisted.  
They build upon HRV entities and links, reshaping them to meet the **semantic and contractual needs** of each data product.  

Examples:  
- A **Party–Account Snapshot** for KYC processes, enriched with scoring and masking.  
- A **Customer–Product Exposure View** for regulatory reporting.  

In VCL, the **same HRV relationship** may be projected differently depending on business rules.  
But the **system-of-record fact always originates in HRV**.

---

### 5. Functional Data Mart (FDM) – Business-Ready Products
FDM contains **persisted, product-specific data models**.  
These models are shaped for **regulatory, analytical, or operational use cases** and often directly serve reporting and monitoring systems.  

- Built on top of VCL canonical models.  
- Persisted for performance, SLA guarantees, and downstream system integration.  

Examples:  
- **KYC Questionnaire Mart** feeding Oracle Mantas.  
- **Transaction Monitoring Mart** for AML processes.  
- **Customer Risk Rating Mart** combining party, account, and transactional data.  

👉 **FDM = materialized business products**, aligned to consumers’ functional requirements.

---

### Compliance with the Architecture
- **RAW** = technical orphans, unharmonized, for lineage.  
- **HRV** = harmonized system of record, where “orphans” means **independent core entities and their relationships**.  
- **VCL** = transient canonical overlays for consumption.  

Thus, the presence of `party_account_link` in HRV is **consistent**:  
- HRV holds both **core entities** and their **authoritative links**.  
- VCL only **projects** them contextually for each data product.  

---

✅ In summary:  
- **RAW orphans** = disconnected source replicas.  
- **HRV orphans** = harmonized, independent system-of-record entities (and their links).  
- **VCL** = transient, product-specific canonical models.


### ✅ / ❌ Clarification

- ✅ **Canonical models = logical “lens”** on HRV (with AT available for performance)  
- ❌ **Canonical models ≠ materialized data sets**


---

## 🏗️ Architecture Overview


RAW (+ SA) → IDS<br>
├─ HRV (Harmonized Record Vault) ← normalized, governed records<br>
└─ AT (Access Templates) ← read-optimized projections over HRV (no new semantics)<br>
→ VCL (Virtual Canonical Layer) ← canonical contracts & relationships (views)<br>
→ FDM (Functional Data Marts) ← product/materialized outputs (SLAs, serving)<br>


**Key points**
- **AT is optional and non-semantic**: it improves read performance (indexes/denorms/authorized views) but **does not** define meaning.
- **VCL is the semantic contract**: canonical entities, relationships, identifiers, and policy tags; **kept virtual** (views).
- **TS (Transformation Specs)** encode HRV → VCL mappings; they can **read from HRV** directly or **leverage AT** for hot paths, while semantics remain from VCL.

---


## 📂 Repository Structure

vcl-specs/<br>
├── models/ # Canonical models (one folder per model)<br>
│ └── <model_name>/vX/ # Versioned specs<br>
│ ├── spec.yaml<br>
│ ├── tests/ # Golden datasets & pytest<br>
│ │ ├── golden_input/.parquet<br>
│ │ ├── golden_output/.parquet<br>
│ │ └── test_spec.py<br>
│ └── README.md<br>
│<br>
├── lib/ts_runner/ # Runner library (Spark/Python)<br>
│ ├── loader.py # YAML parsing + JSON Schema validation<br>
│ ├── planner.py # Logical plan: sources, joins, filters, projections<br>
│ ├── exec_spark.py # End-to-end execution (Dataproc / local)<br>
│ ├── dq.py # Data quality gates (error/warn)<br>
│ ├── lineage.py # OpenLineage event emitter<br>
│ └── macros.py # Reusable expressions/UDFs<br>
│<br>
├── yamlschema/ # JSON Schema for YAML validation<br>
│ └── ts_spec.schema.json<br>
│<br>
├── ci/ # CI validation scripts<br>
│ ├── validate_yaml_schema.py<br>
│ ├── breaking_change.py<br>
│ └── ...<br>
│<br>
├── .github/workflows/ # GitHub Actions (if GitHub) or keep empty for Cloud Build<br>
├── requirements.txt<br>
├── pyproject.toml<br>
└── README.md<br>
<br>


---

## 📜 Spec Format (YAML)

Each spec describes:
- **model** metadata (id, version, domain, owner, description)
- **inputs** (HRV—and optionally AT—tables, aliases)
- **joins** & **filters**
- **columns** (expressions, data types, tags, `lineage_from` for column-level lineage)
- **dq_rules** with enforcement levels (`error`/`warn`)
- **policies** (column masks, row filters)
- **publish** target (VCL **view** in BigQuery)

**Example (excerpt)**

```yaml
spec_version: 1.0
model:
  id: party_account_snapshot
  version: 1.2.0
  domain: aml_afc
  owner: "data-gov@yourco.com"

inputs:
  - name: party_core
    catalog: edl
    schema: hrv_party
    table: party_core_sat
  - name: account_core
    catalog: edl
    schema: hrv_account
    table: account_core_sat
  - name: rel_party_account
    catalog: edl
    schema: hrv_relationship
    table: party_account_link
  # Optional AT source for performance (no new semantics)
  - name: at_txn_summary
    catalog: edl
    schema: at_txn
    table: account_30d_summary

joins:
  - left: rel_party_account as r
    right: party_core as p
    type: left
    condition: "r.party_hid = p.party_hid and r.is_current and p.is_current"
  - left: r
    right: account_core as a
    type: left
    condition: "r.account_hid = a.account_hid and a.is_current"

filters:
  - "a.account_status in ('OPEN','ACTIVE')"

columns:
  - name: party_lei
    expr: "p.lei"
    dtype: "string"
    tags: [ID, ISO17442]
    lineage_from: ["p.lei"]

  - name: account_iban
    expr: "a.iban"
    dtype: "string"
    tags: [ID, ISO13616, PII_SENSITIVE:true, MASK:iban_last4]
    lineage_from: ["a.iban"]

  - name: avg_daily_amount_30d
    expr: "coalesce(at.avg_amount_30d, 0)"  # taken from AT hot path if available
    dtype: "decimal(18,2)"
    tags: [DERIVED, AML_SIGNAL]
    lineage_from: ["at.avg_amount_30d"]

  - name: asof_business_date
    expr: "macros.asof_business_date()"
    dtype: "date"

dq_rules:
  - id: RULE_LEI_FORMAT
    level: error
    condition: "party_lei is null or length(party_lei) in (18,20)"
  - id: RULE_IBAN_SHAPE
    level: warn
    condition: "account_iban rlike '^[A-Z]{2}[0-9A-Z]{13,32}$'"

policies:
  column_masks:
    account_iban: "mask_iban_last4"

publish:
  materialization: view
  target:
    catalog: edl
    schema: vcl
    name: party_account_snapshot_v1

```

## ✅ CI/CD Gates

- **YAML schema validation** — must conform to `yamlschema/ts_spec.schema.json`.
- **Breaking change detection** — removing/renaming columns, narrowing dtypes, or semantics changes require **MAJOR version bump**.
- **Unit tests (golden data)** — deterministic input/output tests (PySpark + pytest).
- **DQ checks** — `error` rules **fail-closed**; `warn` rules pass but are logged to ops tables.

**GCP CI (Cloud Build)**
- Run schema validation, breaking-change script, and tests on PR.
- Optional post-CI hook to notify Catalog (Dataplex/Collibra/Atlan).

---

## 🔐 Governance & Policies

- **Semantic versioning** — `MAJOR.MINOR.PATCH` for models, macros, lineage facets.
- **Policy tags (e.g., PII)** — propagate **HRV → AT → VCL → FDM**; masking applied at VCL (views) and enforced again on materializations.
- **Lineage** — emit **OpenLineage** events (`runId`, job namespace/name, inputs/outputs, column lineage fields).  
  Persist in **Marquez (Cloud Run/GKE)** and sync to enterprise catalog.

---

## ☁️ GCP Implementation Guidance (opinionated)

- **Runner (batch):** Dataproc **Serverless Spark** (preferred) or Dataproc clusters.
- **Specs storage:** GCS bucket (versioning + CMEK). GitHub/CSR for source.
- **VCL publishing:** BigQuery **authorized views** in a Dataplex zone (non-persistent).
- **AT/FDM:** BigQuery tables/MVs (optionally Dataform). AT improves read performance only.
- **DQ:** Dataplex Data Quality (error → fail), results to BigQuery ops dataset.
- **Lineage:** Dataplex (table-level) + OpenLineage (Cloud Run/GKE) for column-level.
- **Orchestration:** Cloud Composer 2 (validate → run_ts → dq → publish → lineage).
- **Security:** VPC-SC perimeters; IAM least privilege; Secret Manager; KMS; Private Service Connect.

---

## 🤝 Contribution Workflow

1. **Branch**: `feature/<model>-vX`
2. Add or edit `models/<model>/vX/spec.yaml`
3. Update `tests/` (golden inputs/outputs) and `test_spec.py`
4. Run local checks (`pytest`, schema validation)
5. Open PR → CI runs validations and tests
6. Review by **Canonical Review Board (CRB)**
7. Merge → tag release

---

## 📊 Roadmap

- [ ] OpenLineage → enterprise catalog sync (Collibra/Atlan)
- [ ] Dataform recipes for auto-materialized FDMs
- [ ] Streaming support via Dataflow/Beam (spec extensions)
- [ ] Policy-as-code bundle (OPA/Rego) for column/row-level controls

---

## ▶️ How to Run a Spec

The **vcl-specs** project does not use a single `main.py`.  
Instead, **each spec (`spec.yaml`) is the entry point**, executed through the **TS Runner**.

You can run a spec in three main ways:

---

### 1. Local execution (developer workflow)

Run directly with Python + Spark (requires PySpark installed locally):

```bash
python lib/ts_runner/exec_spark.py \
  models/party_account_snapshot/v1/spec.yaml \
  yamlschema/ts_spec.schema.json
```

### 2. Orchestration (GCP example with Cloud Composer)

Specs are typically executed as part of a DAG.
In the Composer DAG, a step runs the spec using Dataproc Serverless:

```python
DataprocSubmitJobOperator(
    task_id="run_ts",
    project_id="YOUR_PROJECT",
    region="YOUR_REGION",
    job={
      "reference": {"job_id": "ts-runner-pas"},
      "placement": {"cluster_name": "serverless"},
      "pyspark_job": {
          "main_python_file_uri": "gs://YOUR_BUCKET/lib/ts_runner/exec_spark.py",
          "args": [
              "gs://YOUR_BUCKET/models/party_account_snapshot/v1/spec.yaml",
              "gs://YOUR_BUCKET/yamlschema/ts_spec.schema.json"
          ]
      },
    }
)
```

### 3. CI/CD (Cloud Build)

Every Pull Request runs the spec validation and unit tests:
```yaml
steps:
- name: 'python:3.11'
  entrypoint: bash
  args: ['-lc', 'python lib/ts_runner/exec_spark.py models/party_account_snapshot/v1/spec.yaml yamlschema/ts_spec.schema.json']
```

This ensures:
 - Schema validation passes
 - Breaking change rules are enforced
 - Unit tests (golden input/output) succeed
 - DQ error rules fail the pipeline

---



## ✅ Running the Golden Spec Test

This project includes a **golden test** for  
`models/party_account_snapshot/v1/`.  
It validates that the transformation produces the expected **golden output** given canonical **HRV-structured golden input files**.


 - Canonical HRV input files are stored in:
```
models/party_account_snapshot/v1/tests/golden_input/
    r_party_rel.parquet
    p_party.parquet
    a_account.parquet
```

 - The validated reference output is stored in:<br>
```
models/party_account_snapshot/v1/tests/golden_output/party_account_snapshot.parquet`
```

 - Run the pytest target directly
 
```bash
pytest -q models/party_account_snapshot/v1/tests/test_spec_golden.py
```
  Options:
 - q → quiet
 - vv → verbose output
 - o log_cli=true -o log_cli_level=INFO → show Spark logs (Linux/macOS only)

On Windows, the test will transparently run with `pandas`.



## 📖 References

- **ISO 20022** (financial business components and messages)    - https://www.iso20022.org/financial-repository
- **ISO 17442 (LEI)**, **ISO 13616 (IBAN)**, **ISO 4217 (Currency)**, **ISO 3166 (Country)**  
- **OpenLineage** — [https://openlineage.io](https://openlineage.io)  
- **Dataplex Data Quality** — [https://cloud.google.com/dataplex/docs/data-quality](https://cloud.google.com/dataplex/docs/data-quality)  



