"""
Qdrant Vector DB Service
Handles semantic drift analysis, embedding similarity, and centroid tracking.
"""
from typing import List, Optional, Dict, Any
import uuid
import math

import structlog
from qdrant_client import QdrantClient, AsyncQdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct,
    SearchRequest, Filter, FieldCondition, MatchValue,
    UpdateResult,
)
from openai import AsyncOpenAI

from backend.app.core.config import get_settings

logger = structlog.get_logger()
settings = get_settings()


class QdrantService:
    """Service for vector similarity search and semantic drift tracking."""

    def __init__(self):
        self.client = AsyncQdrantClient(
            host=settings.QDRANT_HOST,
            port=settings.QDRANT_PORT,
        )
        self.gemini = (
            AsyncOpenAI(
                api_key=settings.GEMINI_API_KEY,
                base_url=settings.GEMINI_BASE_URL,
            )
            if settings.GEMINI_API_KEY
            else None
        )
        self.collection = settings.QDRANT_COLLECTION_EMBEDDINGS
        self.dim = settings.EMBEDDING_DIMENSION

    async def ensure_collection(self) -> None:
        """Create collection if it doesn't exist."""
        try:
            await self.client.get_collection(self.collection)
        except Exception:
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(
                    size=self.dim,
                    distance=Distance.COSINE,
                ),
            )
            logger.info("qdrant.collection_created", name=self.collection)

    async def embed(self, text: str) -> List[float]:
        """Generate embedding via Gemini text-embedding-004."""
        if not self.gemini:
            import random
            return [random.random() for _ in range(self.dim)]

        response = await self.gemini.embeddings.create(
            model=settings.EMBEDDING_MODEL,
            input=text,
        )
        return response.data[0].embedding

    async def index_trace(
        self,
        trace_id: str,
        pipeline_version_id: str,
        input_text: str,
        output_text: str,
        metadata: Optional[Dict] = None,
    ) -> bool:
        """Index a trace embedding for semantic drift monitoring."""
        try:
            await self.ensure_collection()
            combined = f"INPUT: {input_text}\nOUTPUT: {output_text}"
            embedding = await self.embed(combined)

            point = PointStruct(
                id=str(uuid.uuid4()),
                vector=embedding,
                payload={
                    "trace_id": trace_id,
                    "pipeline_version_id": pipeline_version_id,
                    "input_text": input_text[:500],
                    "output_text": output_text[:500],
                    **(metadata or {}),
                },
            )
            await self.client.upsert(
                collection_name=self.collection,
                points=[point],
            )
            return True
        except Exception as e:
            logger.error("qdrant.index_trace_error", error=str(e))
            return False

    async def find_similar_failures(
        self,
        query_text: str,
        pipeline_version_id: str,
        limit: int = 10,
    ) -> List[Dict]:
        """Find semantically similar past failures for RAG diagnosis."""
        try:
            await self.ensure_collection()
            query_embedding = await self.embed(query_text)

            results = await self.client.search(
                collection_name=self.collection,
                query_vector=query_embedding,
                limit=limit,
                query_filter=Filter(
                    must=[
                        FieldCondition(
                            key="pipeline_version_id",
                            match=MatchValue(value=pipeline_version_id),
                        )
                    ]
                ),
                with_payload=True,
                score_threshold=0.7,
            )

            return [
                {
                    "score": r.score,
                    "trace_id": r.payload.get("trace_id"),
                    "input_text": r.payload.get("input_text"),
                    "output_text": r.payload.get("output_text"),
                }
                for r in results
            ]
        except Exception as e:
            logger.error("qdrant.search_error", error=str(e))
            return []

    async def _scroll_embeddings(
        self, version_id: str, limit: int
    ) -> List[List[float]]:
        """Fetch embeddings for a pipeline version via scroll."""
        from qdrant_client.models import ScrollRequest, Filter, FieldCondition, MatchValue

        version_filter = Filter(
            must=[
                FieldCondition(
                    key="pipeline_version_id",
                    match=MatchValue(value=version_id),
                )
            ]
        )

        results, _ = await self.client.scroll(
            collection_name=self.collection,
            scroll_filter=version_filter,
            limit=limit,
            with_vectors=True,
            with_payload=False,
        )

        return [point.vector for point in results if point.vector is not None]

    @staticmethod
    def _centroid(vectors: List[List[float]]) -> List[float]:
        if not vectors:
            return []
        dim = len(vectors[0])
        centroid = [0.0] * dim
        for v in vectors:
            for i, x in enumerate(v):
                centroid[i] += x
        n = len(vectors)
        return [c / n for c in centroid]

    @staticmethod
    def _cosine_distance(a: List[float], b: List[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 1.0
        return 1.0 - dot / (norm_a * norm_b)

    @staticmethod
    def _outlier_ratio(vectors: List[List[float]], centroid: List[float], threshold: float = 0.5) -> float:
        """Fraction of points whose cosine distance from centroid exceeds threshold."""
        if not vectors:
            return 0.0
        outliers = sum(
            1 for v in vectors
            if QdrantService._cosine_distance(v, centroid) > threshold
        )
        return outliers / len(vectors)

    async def compute_semantic_drift(
        self,
        candidate_version_id: str,
        baseline_version_id: str,
        sample_limit: int = 100,
    ) -> Dict[str, float]:
        """
        Compute semantic drift between two pipeline versions using centroid cosine distance.
        Fetches up to sample_limit embeddings per version, computes centroids, and reports:
          - cosine_drift: cosine distance between candidate and baseline centroids
          - cluster_separation: mean pairwise centroid distance (same value, explicit alias)
          - outlier_ratio: fraction of candidate points far from candidate centroid
        """
        try:
            await self.ensure_collection()

            candidate_vecs = await self._scroll_embeddings(candidate_version_id, sample_limit)
            baseline_vecs = await self._scroll_embeddings(baseline_version_id, sample_limit)

            if not candidate_vecs or not baseline_vecs:
                logger.warning(
                    "qdrant.semantic_drift.insufficient_data",
                    candidate_count=len(candidate_vecs),
                    baseline_count=len(baseline_vecs),
                )
                return {"cosine_drift": 0.0, "cluster_separation": 0.0, "outlier_ratio": 0.0}

            candidate_centroid = self._centroid(candidate_vecs)
            baseline_centroid = self._centroid(baseline_vecs)

            cosine_drift = self._cosine_distance(candidate_centroid, baseline_centroid)
            outlier_ratio = self._outlier_ratio(candidate_vecs, candidate_centroid)

            result = {
                "cosine_drift": round(cosine_drift, 6),
                "cluster_separation": round(cosine_drift, 6),
                "outlier_ratio": round(outlier_ratio, 6),
            }

            logger.info(
                "qdrant.semantic_drift.computed",
                candidate=candidate_version_id,
                baseline=baseline_version_id,
                **result,
            )
            return result

        except Exception as e:
            logger.error("qdrant.drift_error", error=str(e))
            return {"cosine_drift": 0.0, "cluster_separation": 0.0, "outlier_ratio": 0.0}


# Singleton instance
_qdrant_service: Optional[QdrantService] = None


def get_qdrant_service() -> QdrantService:
    global _qdrant_service
    if _qdrant_service is None:
        _qdrant_service = QdrantService()
    return _qdrant_service
