from fastapi import APIRouter

router = APIRouter(prefix="/v1")


@router.get("/health/{service_id}")
def health(service_id: int, verbose: bool = False):
    """Return service health."""
    return {"ok": True}


@router.post("/items")
def create_item(name: str):
    return {"name": name}