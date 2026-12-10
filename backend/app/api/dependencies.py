from fastapi import Request

from app.services.acquisition import AcquisitionManager


def get_acquisition(request: Request) -> AcquisitionManager:
    return request.app.state.acquisition
