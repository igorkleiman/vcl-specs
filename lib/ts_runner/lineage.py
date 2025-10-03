import json, uuid, time
from datetime import datetime
from pathlib import Path

# emit column lineage (OpenLineage-style event)
def emit_lineage(spec, columns, input_tables, output_table, out_path="lineage_events"):
    # Build a simple column-level mapping using lineage_from hints
    facets = {}
    col_lineage = []
    for c in columns:
        for src in c.get("lineage_from", []):
            src_ns = input_tables[0]  # simplistic; expand by parsing "alias.column"
            col_lineage.append({
              "outputColumn": c["name"],
              "inputFields": [{"namespace": "edl", "name": src}]
            })
    event = {
      "eventType": "COMPLETE",
      "eventTime": datetime.utcnow().isoformat()+"Z",
      "run": {"runId": str(uuid.uuid4())},
      "job": {"namespace": "edl.vcl", "name": spec["model"]["id"] + ":" + spec["model"]["version"]},
      "inputs": [{"namespace": "edl", "name": t} for t in input_tables],
      "outputs": [{"namespace": "edl", "name": output_table}],
      "producer": "yourco/ts_runner",
      "facets": {"columnLineage": {"_producer":"yourco/ts_runner","_schemaURL":"https://openlineage.io/spec/facets/1-0-0/ColumnLineage.json","fields": col_lineage}}
    }
    Path(out_path).mkdir(exist_ok=True)
    Path(out_path, f"{spec['model']['id']}_{int(time.time())}.json").write_text(json.dumps(event, indent=2))
