# kilndesigner

The Kilndesigner core engine: a pure Python library that evaluates `schema: 2` (`design2`) kiln
specifications with Engine v2 (limit-analysis statics, transient heat transfer, combustion,
natural draft, bills of materials, castables, schedules, and 52-kiln reference cohort
benchmarking) and builds `schema: 3` brick-by-brick OpenCascade B-Rep CAD solids. Every result
carries its working: the inputs, the formulas, the intermediate values, and the references.

```python
from pathlib import Path

from kilndesigner.v2 import design_spec, load_spec

spec = load_spec(Path("examples/design2/template-electric-front-loader.yaml"))
report = design_spec(spec, resolve=True)
assert report.heat is not None and report.statics is not None
print(
    f"{report.name}: {report.heat.numbers['rated_input_kw']:.2f} kW, "
    f"standing={report.statics.standing}"
)
```

See the [project README](../README.md) for the CLI quickstart, architecture, and decision records.
