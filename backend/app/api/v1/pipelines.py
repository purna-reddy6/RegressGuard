"""Pipelines API — CRUD for pipelines and their versions."""
import uuid
import hashlib
import json
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

import structlog

from backend.app.core.database import get_db
from backend.app.models.db import Pipeline, PipelineVersion
from backend.app.models.schemas import (
    PipelineCreate, PipelineResponse, PipelineVersionCreate, PipelineVersionResponse
)

logger = structlog.get_logger()
router = APIRouter()


@router.get("", response_model=List[PipelineResponse])
async def list_pipelines(db: AsyncSession = Depends(get_db)):
    """List all pipelines with their versions."""
    result = await db.execute(
        select(Pipeline)
        .options(selectinload(Pipeline.versions))
        .order_by(Pipeline.created_at.desc())
    )
    pipelines = result.scalars().all()
    return pipelines


@router.post("", response_model=PipelineResponse, status_code=201)
async def create_pipeline(payload: PipelineCreate, db: AsyncSession = Depends(get_db)):
    """Create a new pipeline."""
    pipeline = Pipeline(
        name=payload.name,
        description=payload.description,
        tags=payload.tags,
    )
    db.add(pipeline)
    await db.commit()
    await db.refresh(pipeline)
    # Eagerly reload with versions relationship
    result = await db.execute(
        select(Pipeline)
        .options(selectinload(Pipeline.versions))
        .filter_by(id=pipeline.id)
    )
    return result.scalar_one()


@router.get("/{pipeline_id}", response_model=PipelineResponse)
async def get_pipeline(pipeline_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get a pipeline by ID."""
    result = await db.execute(
        select(Pipeline)
        .options(selectinload(Pipeline.versions))
        .filter_by(id=pipeline_id)
    )
    pipeline = result.scalar_one_or_none()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found")
    return pipeline


@router.post("/{pipeline_id}/versions", response_model=PipelineVersionResponse, status_code=201)
async def create_pipeline_version(
    pipeline_id: uuid.UUID,
    payload: PipelineVersionCreate,
    db: AsyncSession = Depends(get_db),
):
    """Register a new pipeline version."""
    result = await db.execute(select(Pipeline).filter_by(id=pipeline_id))
    pipeline = result.scalar_one_or_none()
    if not pipeline:
        raise HTTPException(status_code=404, detail="Pipeline not found")

    # Auto-generate hash if not specified
    version_hash = payload.version_hash
    if version_hash == "auto":
        content = json.dumps({"prompt": payload.prompt_template, "config": payload.model_configuration}, sort_keys=True)
        version_hash = hashlib.sha256(content.encode()).hexdigest()

    # If this is baseline, unset previous baseline
    if payload.is_baseline:
        existing_versions = await db.execute(
            select(PipelineVersion).filter_by(pipeline_id=pipeline_id, is_baseline=True)
        )
        for v in existing_versions.scalars().all():
            v.is_baseline = False

    version = PipelineVersion(
        pipeline_id=pipeline_id,
        version_hash=version_hash,
        prompt_template=payload.prompt_template,
        model_configuration=payload.model_configuration,
        is_baseline=payload.is_baseline,
    )
    db.add(version)
    await db.commit()
    await db.refresh(version)
    return version


@router.get("/{pipeline_id}/versions", response_model=List[PipelineVersionResponse])
async def list_versions(pipeline_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """List all versions for a pipeline."""
    result = await db.execute(
        select(PipelineVersion)
        .filter_by(pipeline_id=pipeline_id)
        .order_by(PipelineVersion.created_at.desc())
    )
    return result.scalars().all()
