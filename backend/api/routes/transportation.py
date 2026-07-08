import uuid

from fastapi import APIRouter, BackgroundTasks

from agents.expense_agent import run_expense_agent
from models.expense import TransportationRequest, TransportationResponse
from services.job_service import new_job, save_job, update_job
from services.yahoo_transit import search_route

router = APIRouter(prefix="/api", tags=["transportation"])


@router.post("/transportation", response_model=TransportationResponse)
async def create_transportation_expense(
    req: TransportationRequest,
    background_tasks: BackgroundTasks,
) -> TransportationResponse:
    job_id = str(uuid.uuid4())
    job_data = new_job(job_id)
    await save_job(job_id, job_data)

    background_tasks.add_task(_process_transportation, job_id, req)

    return TransportationResponse(job_id=job_id, status="processing")


async def _process_transportation(job_id: str, req: TransportationRequest) -> None:
    try:
        routes = await search_route(req.from_station, req.to_station, req.date)

        if not routes:
            await update_job(
                job_id,
                {
                    "status": "failed",
                    "error_message": (
                        f"経路が見つかりませんでした: {req.from_station} → {req.to_station}"
                    ),
                },
            )
            return

        best_route = routes[0]

        message = f"""
        以下の交通費をFreeeの経費申請として登録してください。

        日付: {req.date}
        出発地: {req.from_station}
        到着地: {req.to_station}
        目的: {req.purpose}
        部門: {req.department}
        運賃: {best_route.get("total_fare", 0)}円
        経路: {best_route.get("summary", "")}

        Freee API仕様を確認し、経費申請（交通費）として登録してください。
        """

        result = await run_expense_agent(message, session_id=job_id)

        await update_job(
            job_id,
            {
                "status": result.get("status", "failed"),
                "result": {
                    "route": best_route,
                    "all_routes": routes,
                    "freee_result": result,
                },
                "missing_fields": result.get("missing_fields", []),
                "warnings": result.get("warnings", []),
                "error_message": result.get("message")
                if result.get("status") == "failed"
                else None,
            },
        )
    except Exception as e:
        await update_job(
            job_id,
            {
                "status": "failed",
                "error_message": str(e),
            },
        )
