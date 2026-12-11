"""Read-only machine network and graph analysis endpoints."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from app.graph.traversal import traverse
from app.schemas.graph import GraphSnapshot, ImpactResponse, MachineDetail, MachineList, TraversalResponse


router = APIRouter(prefix="/api", tags=["graph"])


@router.get("/machines", response_model=MachineList)
def machines(request: Request) -> MachineList:
    return request.app.state.graph_analysis.machines()


@router.get("/machines/{machine_id}", response_model=MachineDetail)
def machine(machine_id: str, request: Request) -> MachineDetail:
    try:
        return request.app.state.graph_analysis.detail(machine_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown machine ID") from None


@router.get("/graph", response_model=GraphSnapshot)
def snapshot(request: Request) -> GraphSnapshot:
    return request.app.state.graph_analysis.snapshot()


@router.get("/graph/traversal", response_model=TraversalResponse)
def traversal(request: Request, start_machine_id: str = Query(..., min_length=1),
              algorithm: Literal["BFS", "DFS"] = Query(...)) -> TraversalResponse:
    try:
        return TraversalResponse(**traverse(request.app.state.graph_analysis.graph, start_machine_id, algorithm))
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown machine ID") from None


@router.get("/graph/impact", response_model=ImpactResponse)
def impact(request: Request) -> ImpactResponse:
    return request.app.state.graph_analysis.impact()
