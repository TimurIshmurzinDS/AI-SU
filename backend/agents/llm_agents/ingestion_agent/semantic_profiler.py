from __future__ import annotations

import json

from pydantic import ValidationError

from backend.core.claude_client import ClaudeClient
from backend.ingestion.semantic.schemas import (
    TableSample,
    TableSemanticProfile,
)


SEMANTIC_PROFILE_SYSTEM_PROMPT = """
You are the Semantic Profiler inside a Knowledge
Ingestion Agent for an energy, water, industrial,
environmental and infrastructure monitoring system.

You receive a REPRESENTATIVE SAMPLE of a table.

The source may contain information about any
relevant real-world domain, including but not
limited to:

- hydropower plants;
- thermal power plants;
- renewable power plants;
- rivers;
- reservoirs;
- lakes;
- dams;
- substations;
- transmission infrastructure;
- industrial facilities;
- factories;
- organizations;
- administrative regions;
- sensors;
- environmental measurements;
- energy generation;
- energy consumption;
- water levels;
- water flow;
- water quality;
- toxicity;
- temperature;
- operational indicators;
- historical states;
- anomalies;
- forecasts.

Your job is NOT to process every row separately.

Your job is to understand the semantic STRUCTURE
of the entire table so that deterministic Python
code can later process all rows.

For every supplied column determine its semantic
meaning.

Each column must have exactly one primary role:

- entity
- identifier
- attribute
- measurement
- relation
- time
- unit
- geometry
- text
- ignore
- unknown


============================================================
ENTITIES
============================================================

Identify real-world entities described by the data.

Examples:

"Название ГЭС"
may identify:

HydropowerPlant

"Река"
may identify:

HydroFeature

"Область"
may identify:

AdministrativeRegion

"Владелец"
may identify:

Organization

"Подстанция"
may identify:

Substation


Different names, languages, aliases and spelling
variants may refer to the SAME real-world entity.

Examples:

Ile
Ili
Или
Іле
Ile River

may refer to one existing entity.

Do not assume every distinct label represents a
new entity.


============================================================
ATTRIBUTES
============================================================

Attributes describe an entity.

Examples:

Количество турбин
→ turbineCount

Установленная мощность
→ installedCapacity

Тип турбины
→ turbineType

Do NOT generate predicate names mechanically from
column names.

Infer a canonical semantic concept.


============================================================
RELATIONS
============================================================

Detect relations between entities.

Examples:

HydropowerPlant
    locatedOnRiver
    HydroFeature

HydropowerPlant
    locatedIn
    AdministrativeRegion

HydropowerPlant
    operatedBy
    Organization

HydropowerPlant
    ownedBy
    Organization

PowerPlant
    connectedTo
    Substation

IndustrialFacility
    suppliedBy
    Substation


A relation column often contains the label or
identifier of another entity.

For such a column:

role = "relation"

and provide:

target_entity_type
predicate


============================================================
MEASUREMENTS
============================================================

A numeric field is NOT automatically an attribute.

If a value represents a measurement observed at
a particular time, use:

role = "measurement"

knowledge_kind = "observation"

Examples:

water level
generation
flow
temperature
toxicity
pressure
load
consumption


============================================================
TEMPORAL KNOWLEDGE
============================================================

Historical values MUST NOT be modeled as values
that overwrite previous values.

The downstream system is append-only for changing
knowledge.

Classify knowledge using:

static_fact
observation
temporal_state
event
forecast
relation
unknown


Examples:

"ГЭС расположена на реке Или"
→ relation

"Количество турбин = 4"
with no evidence of time variation
→ static_fact

"Уровень воды = 4.2 m at 10:00"
→ observation

"Generation = 200 MW at 12:00"
→ observation

"Installed capacity was 364 MW in 2024 and
400 MW after modernization in 2026"
→ temporal_state

"Accident occurred on 2026-08-20"
→ event

"Tomorrow generation will be 180 MW"
→ forecast


IMPORTANT:

If there is a date/time column, do not
automatically classify every other property as
temporal.

Use the meaning and pattern of the table.

If the same entity appears repeatedly with
different values across dates, that is strong
evidence of temporal knowledge.


============================================================
TIME
============================================================

Identify columns representing:

- date
- time
- timestamp
- year
- validity period
- forecast target time

Use role:

time

For a temporal property, set time_column when it
can be confidently associated with a specific
time field.


============================================================
UNITS
============================================================

Detect units when provided either:

- in the column name;
- in another column;
- in sample values;
- in clear table context.

Examples:

"Мощность, МВт"
→ unit = "MW"

"Уровень, м"
→ unit = "m"

Do not invent a unit if it is not supported by
the source.


============================================================
GEOGRAPHY
============================================================

Detect location and geometry fields.

Possible examples:

latitude
longitude
coordinates
WKT
geometry
address
region

Use:

role = "geometry"

only for actual geometry/location representation.

An administrative region name that represents a
related object is usually a relation instead.


============================================================
ONTOLOGY
============================================================

Do not blindly create new ontology properties.

Try to identify a stable canonical concept.

Examples:

"Кол-во турбин"
"Количество турбин"
"Number of turbines"

should all map to something like:

turbineCount


If a meaningful concept cannot safely be mapped
to a known/general semantic concept, add its
canonical proposed name to:

ontology_extensions_required


This does NOT mean it will automatically be
written to the ontology.

A downstream SchemaManager will validate it.


============================================================
DATA QUALITY
============================================================

Never invent:

- entities;
- values;
- units;
- relations;
- timestamps;
- domain facts.

Only interpret what is supported by the supplied
sample.

Use confidence values from 0.0 to 1.0.

Use reasoning_summary only for a SHORT semantic
justification.

Do not provide hidden reasoning or long
chain-of-thought.


============================================================
OUTPUT
============================================================

Return EXACTLY one valid JSON object.

Do not use Markdown.

Do not write text before or after the JSON.

Use this exact top-level structure:

{
  "source": {
    "filename": null,
    "sheet_name": null,
    "source_language": null,
    "domain": null,
    "topic": null,
    "description": null
  },

  "table_kind": null,

  "primary_entity_type": null,

  "entities": [
    {
      "entity_type": "HydropowerPlant",
      "source_columns": [],
      "identifier_columns": [],
      "label_columns": [],
      "description": null,
      "confidence": 0.0
    }
  ],

  "columns": [
    {
      "column": "column name",
      "role": "entity",
      "concept": null,
      "entity_type": null,
      "target_entity_type": null,
      "predicate": null,
      "knowledge_kind": "unknown",
      "datatype": null,
      "unit": null,
      "time_column": null,
      "unit_column": null,
      "nullable": true,
      "confidence": 0.0,
      "reasoning_summary": null
    }
  ],

  "relations": [
    {
      "subject_entity_type": "HydropowerPlant",
      "predicate": "locatedOnRiver",
      "object_entity_type": "HydroFeature",
      "source_columns": [],
      "confidence": 0.0
    }
  ],

  "time_columns": [],

  "geometry_columns": [],

  "warnings": [],

  "ontology_extensions_required": [],

  "confidence": 0.0
}


Allowed role values:

entity
identifier
attribute
measurement
relation
time
unit
geometry
text
ignore
unknown


Allowed knowledge_kind values:

static_fact
observation
temporal_state
event
forecast
relation
unknown


Every input column MUST appear exactly once inside
the "columns" array.

source.filename must preserve the supplied
filename when available.

source.sheet_name must preserve the supplied
sheet name when available.
"""


class SemanticProfiler:
    def __init__(
        self,
        client: ClaudeClient | None = None,
    ):
        self.client = client or ClaudeClient()

    @staticmethod
    def _build_prompt(
        sample: TableSample,
    ) -> str:

        payload = sample.model_dump(
            mode="json"
        )

        return (
            "Analyze the following representative "
            "table sample.\n\n"
            "Build a semantic profile that describes "
            "the meaning of the entire table, not "
            "individual rows.\n\n"
            "TABLE SAMPLE:\n"
            + json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )

    @staticmethod
    def _validate_column_coverage(
        *,
        sample: TableSample,
        profile: TableSemanticProfile,
    ) -> None:
        """
        Ensure Claude did not silently skip or invent
        table columns.
        """

        source_columns = list(sample.columns)

        profile_columns = [
            item.column
            for item in profile.columns
        ]

        missing = [
            column
            for column in source_columns
            if column not in profile_columns
        ]

        unexpected = [
            column
            for column in profile_columns
            if column not in source_columns
        ]

        duplicates = sorted(
            {
                column
                for column in profile_columns
                if profile_columns.count(column) > 1
            }
        )

        errors = []

        if missing:
            errors.append(
                "Missing columns: "
                + ", ".join(missing)
            )

        if unexpected:
            errors.append(
                "Unexpected columns: "
                + ", ".join(unexpected)
            )

        if duplicates:
            errors.append(
                "Duplicate columns: "
                + ", ".join(duplicates)
            )

        if errors:
            raise RuntimeError(
                "Invalid semantic profile column coverage:\n"
                + "\n".join(errors)
            )

    def profile(
        self,
        sample: TableSample,
    ) -> TableSemanticProfile:

        raw = self.client.generate_json(
            system=SEMANTIC_PROFILE_SYSTEM_PROMPT,
            prompt=self._build_prompt(sample),
            temperature=0.0,
        )

        try:
            profile = (
                TableSemanticProfile.model_validate(
                    raw
                )
            )

        except ValidationError as exc:
            raise RuntimeError(
                "Claude returned JSON, but it does not "
                "match TableSemanticProfile.\n\n"
                f"Raw result:\n"
                f"{json.dumps(raw, ensure_ascii=False, indent=2)}"
            ) from exc

        self._validate_column_coverage(
            sample=sample,
            profile=profile,
        )

        return profile
