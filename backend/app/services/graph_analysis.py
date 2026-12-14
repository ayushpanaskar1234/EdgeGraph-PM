"""On-demand graph snapshot derived from current inference and event state."""

from datetime import datetime, timezone

from app.graph.config import GRAPH_ID, GRAPH_VERSION
from app.graph.engine import DependencyGraph
from app.graph.impact import propagate
from app.schemas.graph import GraphSnapshot, ImpactResponse, Machine, MachineDetail, MachineList
from app.schemas.machine_learning import EvaluationState
from app.schemas.sensor import DataSource
from app.services.anomaly_detection import AnomalyDetectionService
from app.services.processing import ProcessingService


class GraphAnalysisService:
    def __init__(self, graph: DependencyGraph, anomaly: AnomalyDetectionService, processing: ProcessingService):
        self.graph, self.anomaly, self.processing = graph, anomaly, processing

    def impact(self) -> ImpactResponse:
        now = datetime.now(timezone.utc)
        window = self.processing.latest_features().window
        latest = self.anomaly.latest(self.processing.status().state, window.window_id if window else None)
        result = latest.result
        base = dict(source_machine_id="M01", source=result.source if result else None,
                    session_id=self.anomaly.acquisition.session_id, evaluated_at=now,
                    machine_condition=latest.machine_condition)
        if latest.state != EvaluationState.READY or latest.historical or result is None:
            return ImpactResponse(availability="UNAVAILABLE", reason=latest.reason or "Current inference unavailable",
                                  event_id=None, event_status=None, affected=[], **base)
        if result.session_id != base["session_id"] or result.source != self.anomaly.acquisition.ingestion.source_for(result.session_id):
            return ImpactResponse(availability="UNAVAILABLE", reason="Current session or source changed",
                                  event_id=None, event_status=None, affected=[], **base)
        events = self.anomaly.alerts(100, result.session_id).events
        active = next((event for event in reversed(events) if event.status == "ACTIVE" and
                       event.machine_id == result.machine_id and event.source == result.source), None)
        if active:
            label = "Experimental physical potential dependency impact; downstream failures are not measured" if result.source == DataSource.LIVE_HARDWARE else "Confirmed event remains active; raw prediction may be recovering"
            return ImpactResponse(availability="ACTIVE", reason=label,
                                  event_id=active.event_id, event_status=active.status,
                                  affected=propagate(self.graph, active.machine_id), **base)
        if result.event_status == "PENDING":
            return ImpactResponse(availability="PENDING_CONFIRMATION", reason="Anomalous prediction awaits event confirmation",
                                  event_id=None, event_status="PENDING", affected=[], **base)
        return ImpactResponse(availability="NO_ACTIVE_IMPACT", reason="No active anomaly-driven dependency impact",
                              event_id=None, event_status=result.event_status, affected=[], **base)

    def machines(self, impact: ImpactResponse | None = None) -> MachineList:
        current = impact or self.impact()
        affected = {item.machine_id: item for item in current.affected}
        machines = []
        for machine_id in self.graph.nodes():
            definition = self.graph.machines[machine_id]
            value = affected.get(machine_id)
            if current.availability == "UNAVAILABLE":
                state = "UNAVAILABLE"
            elif value and machine_id == current.source_machine_id:
                state = "ANOMALY_SOURCE"
            elif value and value.dependency_impact_index > 0:
                state = "POTENTIALLY_AFFECTED"
            elif current.availability == "PENDING_CONFIRMATION" and machine_id == current.source_machine_id:
                state = "PENDING_CONFIRMATION"
            else:
                state = "NO_ACTIVE_IMPACT"
            machines.append(Machine(machine_id=machine_id, name=definition.name, category=definition.category,
                machine_type=definition.machine_type, monitoring_capability=definition.monitoring_capability,
                actual_condition=current.machine_condition if machine_id == "M01" else "NOT_MONITORED",
                dependency_impact_state=state, dependency_impact_index=value.dependency_impact_index if value else None,
                strongest_path=value.strongest_path if value else None,
                source=current.source if machine_id == "M01" else None,
                session_id=current.session_id if machine_id == "M01" else None))
        return MachineList(machines=machines)

    def detail(self, machine_id: str) -> MachineDetail:
        self.graph.require(machine_id)
        machine = next(item for item in self.machines().machines if item.machine_id == machine_id)
        return MachineDetail(**machine.model_dump(), direct_upstream=self.graph.predecessors(machine_id),
                             direct_downstream=self.graph.successors(machine_id), upstream=self.graph.upstream(machine_id),
                             reachable_downstream=self.graph.downstream(machine_id))

    def snapshot(self) -> GraphSnapshot:
        impact = self.impact()
        return GraphSnapshot(graph_id=GRAPH_ID, graph_version=GRAPH_VERSION,
                             nodes=self.machines(impact).machines,
                             edges=[edge.__dict__ for edge in self.graph.edges()],
                             impact=impact, evaluated_at=impact.evaluated_at)
