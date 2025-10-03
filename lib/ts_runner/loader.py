import yaml, jsonschema, json
from pathlib import Path

# parse & validate YAML (JSON Schema)
def load_spec(path: str, schema_path: str):
    spec = yaml.safe_load(Path(path).read_text())
    schema = json.loads(Path(schema_path).read_text())
    jsonschema.validate(instance=spec, schema=schema)
    return spec
