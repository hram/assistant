from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.db.database import get_db
from app.dependencies import get_llm
from app.integrations.registry import get_push_integration
from app.services.delivery_service import DeliveryService


router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/{integration_name}")
async def handle_webhook(
    integration_name: str,
    payload: dict,
    db=Depends(get_db),
    llm=Depends(get_llm),
) -> dict:
    integration = get_push_integration(integration_name)
    if integration is None:
        raise HTTPException(
            status_code=404,
            detail=f"Интеграция '{integration_name}' не найдена",
        )

    result = await integration.handle_event(payload, db)
    delivered = 0
    if result:
        delivered = await DeliveryService(db=db, llm=llm).run()

    return {"status": "ok", "result": result, "delivered": delivered}
