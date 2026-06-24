"""Datasets API — CRUD for datasets, golden sets, and synthetic generation."""
import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import Dataset, Golden
from backend.app.models.schemas import (
    DatasetCreate, DatasetResponse, GoldenCreate, GoldenResponse,
    SyntheticGenerationRequest,
)

logger = structlog.get_logger()
router = APIRouter()


@router.get("", response_model=List[DatasetResponse])
async def list_datasets(db: AsyncSession = Depends(get_db)):
    """List all datasets."""
    result = await db.execute(select(Dataset).order_by(Dataset.created_at.desc()))
    datasets = result.scalars().all()

    # Attach golden counts
    responses = []
    for ds in datasets:
        count_result = await db.execute(
            select(func.count(Golden.id)).filter_by(dataset_id=ds.id)
        )
        count = count_result.scalar() or 0
        resp = DatasetResponse.model_validate(ds)
        resp.golden_count = count
        responses.append(resp)
    return responses


@router.post("", response_model=DatasetResponse, status_code=201)
async def create_dataset(payload: DatasetCreate, db: AsyncSession = Depends(get_db)):
    """Create a new dataset."""
    dataset = Dataset(
        name=payload.name,
        version=payload.version,
        dataset_type=payload.dataset_type.value,
        description=payload.description,
        tags=payload.tags,
    )
    db.add(dataset)
    await db.commit()
    await db.refresh(dataset)
    resp = DatasetResponse.model_validate(dataset)
    resp.golden_count = 0
    return resp


@router.get("/{dataset_id}", response_model=DatasetResponse)
async def get_dataset(dataset_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get a dataset by ID."""
    result = await db.execute(select(Dataset).filter_by(id=dataset_id))
    dataset = result.scalar_one_or_none()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    count_result = await db.execute(
        select(func.count(Golden.id)).filter_by(dataset_id=dataset_id)
    )
    resp = DatasetResponse.model_validate(dataset)
    resp.golden_count = count_result.scalar() or 0
    return resp


@router.post("/{dataset_id}/goldens", response_model=List[GoldenResponse], status_code=201)
async def add_goldens(
    dataset_id: uuid.UUID,
    goldens: List[GoldenCreate],
    db: AsyncSession = Depends(get_db),
):
    """Add golden test cases to a dataset."""
    result = await db.execute(select(Dataset).filter_by(id=dataset_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Dataset not found")

    created = []
    for g in goldens:
        golden = Golden(
            dataset_id=dataset_id,
            input_payload=g.input_payload,
            expected_output=g.expected_output,
            expected_outcome=g.expected_outcome,
            tags=g.tags,
            source=g.source,
        )
        db.add(golden)
        created.append(golden)

    await db.commit()
    for g in created:
        await db.refresh(g)
    return created


@router.get("/{dataset_id}/goldens", response_model=List[GoldenResponse])
async def list_goldens(
    dataset_id: uuid.UUID,
    limit: int = 100,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """List golden test cases in a dataset."""
    result = await db.execute(
        select(Golden)
        .filter_by(dataset_id=dataset_id)
        .order_by(Golden.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return result.scalars().all()


@router.post("/{dataset_id}/generate", status_code=202)
async def generate_synthetic(
    dataset_id: uuid.UUID,
    payload: SyntheticGenerationRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Trigger synthetic dataset generation (SemanticSynthesizer or ConversationSimulator)."""
    result = await db.execute(select(Dataset).filter_by(id=dataset_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Dataset not found")

    background_tasks.add_task(
        _generate_and_store,
        dataset_id=str(dataset_id),
        n_cases=payload.n_cases,
        mode=payload.generation_mode,
        seed_input=payload.seed_input,
    )

    return {
        "status": "queued",
        "dataset_id": str(dataset_id),
        "n_cases": payload.n_cases,
        "mode": payload.generation_mode,
    }


async def _generate_and_store(dataset_id: str, n_cases: int, mode: str, seed_input: str):
    """Background task: generate synthetic cases and store them."""
    from backend.app.services.synthetic_generator import semantic_synthesizer, conversation_simulator
    from backend.app.core.database import AsyncSessionLocal

    if mode == "semantic_synthesizer":
        cases = await semantic_synthesizer(seed_input=seed_input or "general AI assistant query", n_cases=n_cases)
    else:
        cases = await conversation_simulator(system_description=seed_input or "AI assistant", n_scenarios=n_cases)

    async with AsyncSessionLocal() as db:
        for c in cases:
            golden = Golden(
                dataset_id=uuid.UUID(dataset_id),
                input_payload=c.get("input_payload", {}),
                expected_output=c.get("expected_output"),
                expected_outcome=c.get("expected_outcome"),
                tags=c.get("tags", []),
                source="synthetic",
            )
            db.add(golden)
        await db.commit()
    logger.info("synthetic_generation.complete", dataset_id=dataset_id, count=len(cases))
