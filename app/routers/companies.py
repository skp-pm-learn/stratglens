from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.db import get_session
from app.deps import get_memory_store
from app.memory.store import MemoryStore
from app.models import Capability, CapabilityProfile, Company, CompanyRole
from app.schemas import CompanyCreate

router = APIRouter(tags=["companies"])


@router.post("/companies", status_code=201)
async def create_company(
    body: CompanyCreate,
    session: AsyncSession = Depends(get_session),
    store: MemoryStore = Depends(get_memory_store),
) -> dict:
    """Create the baseline company and seed its capability profile into memory.

    The pasted capability document is stored as a `capability_profile` memory so
    the `baseline-profiler` subagent can recall and structure it during a run.
    """
    company = Company(name=body.name, role=CompanyRole.baseline, domain=body.domain)
    session.add(company)
    await session.commit()
    await session.refresh(company)

    doc = body.capability_doc
    profile = CapabilityProfile(
        company_id=company.id,
        summary=doc[:500],
        source_text_hash=hashlib.sha256(doc.encode("utf-8")).hexdigest(),
    )
    session.add(profile)
    await session.commit()
    await session.refresh(profile)

    store.write(
        kind="capability_profile",
        key=body.name,
        text=doc,
        meta={"company_id": company.id},
    )

    return {
        "id": company.id,
        "name": company.name,
        "role": company.role,
        "domain": company.domain,
        "profile_id": profile.id,
    }


@router.get("/companies")
async def list_companies(session: AsyncSession = Depends(get_session)) -> list[Company]:
    return (await session.execute(select(Company))).scalars().all()


@router.get("/companies/{company_id}/profile")
async def get_profile(
    company_id: str, session: AsyncSession = Depends(get_session)
) -> dict:
    company = await session.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    profile = (
        await session.execute(
            select(CapabilityProfile).where(CapabilityProfile.company_id == company_id)
        )
    ).scalars().first()
    if profile is None:
        raise HTTPException(status_code=404, detail="profile not found")
    capabilities = (
        await session.execute(
            select(Capability).where(Capability.profile_id == profile.id)
        )
    ).scalars().all()
    return {"company": company, "profile": profile, "capabilities": capabilities}
