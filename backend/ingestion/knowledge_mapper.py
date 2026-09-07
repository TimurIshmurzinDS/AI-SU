from __future__ import annotations

from .enums import (
    KnowledgeEventType,
)

from .schemas import (
    EntityCandidate,
    FactCandidate,
    KnowledgeCandidate,
    ParsedPayload,
    RelationCandidate,
)


class KnowledgeMapper:
    """
    First-pass semantic mapper.

    Structured sources:
    - sensor batches
    - forecasts
    - anomalies

    are mapped deterministically.

    Documents/tables will later use
    the LLM ingestion agent.
    """

    def map(
        self,
        parsed: ParsedPayload,
    ) -> KnowledgeCandidate:

        candidate = KnowledgeCandidate(
            source=parsed.source,
            event_type=parsed.event_type,
            raw=parsed.model_dump(
                mode="json"
            ),
            warnings=list(
                parsed.warnings
            ),
        )

        if (
            parsed.event_type
            ==
            KnowledgeEventType
            .MEASUREMENT_BATCH
        ):
            return self._map_sensor(
                parsed,
                candidate,
            )

        if (
            parsed.event_type
            ==
            KnowledgeEventType
            .FORECAST
        ):
            return self._map_forecast(
                parsed,
                candidate,
            )

        if (
            parsed.event_type
            ==
            KnowledgeEventType
            .ANOMALY
        ):
            return self._map_anomaly(
                parsed,
                candidate,
            )

        candidate.warnings.append(
            "Semantic LLM mapping "
            "not implemented yet."
        )

        return candidate

    # ========================================================
    # SENSOR
    # ========================================================

    def _map_sensor(
        self,
        parsed: ParsedPayload,
        candidate: KnowledgeCandidate,
    ) -> KnowledgeCandidate:

        data = parsed.structured_data

        sensor_id = data["sensor_id"]
        asset_id = data.get("asset_id")

        sensor_temp_id = (
            f"sensor:{sensor_id}"
        )

        candidate.entities.append(
            EntityCandidate(
                temp_id=sensor_temp_id,
                entity_type="Sensor",
                external_id=sensor_id,
                label=sensor_id,
            )
        )

        # Existing domain entity candidate.
        #
        # Example:
        # asset_id = "IleRiver"
        #
        # The ingestion agent will attempt
        # to resolve this against GraphDB.

        asset_temp_id = None

        if asset_id:
            asset_temp_id = (
                f"asset:{asset_id}"
            )

            candidate.entities.append(
                EntityCandidate(
                    temp_id=asset_temp_id,
                    entity_type=(
                        "DomainAsset"
                    ),
                    external_id=asset_id,
                    label=asset_id,
                )
            )

            candidate.relations.append(
                RelationCandidate(
                    subject=sensor_temp_id,
                    predicate=(
                        "observesAsset"
                    ),
                    object=asset_temp_id,
                    confidence=1.0,
                )
            )

        measurements = data.get(
            "measurements",
            [],
        )

        for index, measurement in enumerate(
            measurements
        ):

            timestamp = measurement.get(
                "timestamp"
            )

            observation_id = (
                f"observation:"
                f"{sensor_id}:"
                f"{timestamp or index}"
            )

            candidate.entities.append(
                EntityCandidate(
                    temp_id=observation_id,
                    entity_type="Measurement",
                )
            )

            candidate.facts.extend(
                [
                    FactCandidate(
                        subject=observation_id,
                        predicate="metric",
                        value=measurement.get(
                            "metric"
                        ),
                    ),

                    FactCandidate(
                        subject=observation_id,
                        predicate="value",
                        value=measurement.get(
                            "value"
                        ),
                        unit=measurement.get(
                            "unit"
                        ),
                    ),

                    FactCandidate(
                        subject=observation_id,
                        predicate="timestamp",
                        value=timestamp,
                        datatype="dateTime",
                    ),
                ]
            )

            # Sensor produced observation.

            candidate.relations.append(
                RelationCandidate(
                    subject=observation_id,
                    predicate="madeBySensor",
                    object=sensor_temp_id,
                    confidence=1.0,
                )
            )

            # Observation refers to domain asset.

            if asset_temp_id:
                candidate.relations.append(
                    RelationCandidate(
                        subject=observation_id,
                        predicate=(
                            "hasFeatureOfInterest"
                        ),
                        object=asset_temp_id,
                        confidence=1.0,
                    )
                )

        return candidate

    # ========================================================
    # FORECAST
    # ========================================================

    def _map_forecast(
        self,
        parsed: ParsedPayload,
        candidate: KnowledgeCandidate,
    ) -> KnowledgeCandidate:

        data = parsed.structured_data

        entity_id = data.get(
            "entity_id"
        )

        forecast_id = (
            "forecast:"
            f"{data['model_name']}:"
            f"{data['forecast_for']}"
        )

        candidate.entities.append(
            EntityCandidate(
                temp_id=forecast_id,
                entity_type="Forecast",
            )
        )

        # Model is a real entity as well.
        model_id = (
            f"model:{data['model_name']}"
        )

        candidate.entities.append(
            EntityCandidate(
                temp_id=model_id,
                entity_type="MLModel",
                external_id=(
                    data["model_name"]
                ),
                label=(
                    data["model_name"]
                ),
                attributes={
                    "version":
                        data.get(
                            "model_version"
                        )
                },
            )
        )

        candidate.facts.extend(
            [
                FactCandidate(
                    subject=forecast_id,
                    predicate="metric",
                    value=data["metric"],
                ),

                FactCandidate(
                    subject=forecast_id,
                    predicate="value",
                    value=data["value"],
                    unit=data.get("unit"),
                ),

                FactCandidate(
                    subject=forecast_id,
                    predicate="forecastFor",
                    value=data[
                        "forecast_for"
                    ],
                    datatype="dateTime",
                ),
            ]
        )

        generated_at = data.get(
            "generated_at"
        )

        if generated_at:
            candidate.facts.append(
                FactCandidate(
                    subject=forecast_id,
                    predicate="generatedAt",
                    value=generated_at,
                    datatype="dateTime",
                )
            )

        lower_bound = data.get(
            "lower_bound"
        )

        if lower_bound is not None:
            candidate.facts.append(
                FactCandidate(
                    subject=forecast_id,
                    predicate="lowerBound",
                    value=lower_bound,
                    unit=data.get("unit"),
                )
            )

        upper_bound = data.get(
            "upper_bound"
        )

        if upper_bound is not None:
            candidate.facts.append(
                FactCandidate(
                    subject=forecast_id,
                    predicate="upperBound",
                    value=upper_bound,
                    unit=data.get("unit"),
                )
            )

        candidate.relations.append(
            RelationCandidate(
                subject=forecast_id,
                predicate="generatedBy",
                object=model_id,
                confidence=1.0,
            )
        )

        if entity_id:
            asset_id = (
                f"asset:{entity_id}"
            )

            candidate.entities.append(
                EntityCandidate(
                    temp_id=asset_id,
                    entity_type="DomainAsset",
                    external_id=entity_id,
                    label=entity_id,
                )
            )

            candidate.relations.append(
                RelationCandidate(
                    subject=forecast_id,
                    predicate="predictsFor",
                    object=asset_id,
                    confidence=1.0,
                )
            )

        return candidate

    # ========================================================
    # ANOMALY
    # ========================================================

    def _map_anomaly(
        self,
        parsed: ParsedPayload,
        candidate: KnowledgeCandidate,
    ) -> KnowledgeCandidate:

        data = parsed.structured_data

        entity_id = data.get(
            "entity_id"
        )

        anomaly_id = (
            "anomaly:"
            f"{data['model_name']}:"
            f"{data['timestamp']}"
        )

        candidate.entities.append(
            EntityCandidate(
                temp_id=anomaly_id,
                entity_type="AnomalyEvent",
            )
        )

        model_id = (
            f"model:{data['model_name']}"
        )

        candidate.entities.append(
            EntityCandidate(
                temp_id=model_id,
                entity_type="MLModel",
                external_id=(
                    data["model_name"]
                ),
                label=(
                    data["model_name"]
                ),
                attributes={
                    "version":
                        data.get(
                            "model_version"
                        )
                },
            )
        )

        candidate.facts.extend(
            [
                FactCandidate(
                    subject=anomaly_id,
                    predicate="metric",
                    value=data["metric"],
                ),

                FactCandidate(
                    subject=anomaly_id,
                    predicate="anomalyScore",
                    value=data[
                        "anomaly_score"
                    ],
                ),

                FactCandidate(
                    subject=anomaly_id,
                    predicate="isAnomaly",
                    value=data[
                        "is_anomaly"
                    ],
                ),

                FactCandidate(
                    subject=anomaly_id,
                    predicate="timestamp",
                    value=data[
                        "timestamp"
                    ],
                    datatype="dateTime",
                ),
            ]
        )

        value = data.get(
            "value"
        )

        if value is not None:
            candidate.facts.append(
                FactCandidate(
                    subject=anomaly_id,
                    predicate="observedValue",
                    value=value,
                    unit=data.get("unit"),
                )
            )

        candidate.relations.append(
            RelationCandidate(
                subject=anomaly_id,
                predicate="generatedBy",
                object=model_id,
                confidence=1.0,
            )
        )

        if entity_id:
            asset_id = (
                f"asset:{entity_id}"
            )

            candidate.entities.append(
                EntityCandidate(
                    temp_id=asset_id,
                    entity_type="DomainAsset",
                    external_id=entity_id,
                    label=entity_id,
                )
            )

            candidate.relations.append(
                RelationCandidate(
                    subject=anomaly_id,
                    predicate="detectedFor",
                    object=asset_id,
                    confidence=1.0,
                )
            )

        return candidate
