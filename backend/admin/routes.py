from typing import Optional, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from backend.authentication.supabase_auth import (
    get_current_user,
    security
)

from backend.hospital_registration.routes import registration_rpc


router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Admin Management"],
    dependencies=[Depends(get_current_user)]
)


class RegistrationReview(BaseModel):

    decision: Literal[
        "APPROVED",
        "REJECTED",
        "NEEDS_CORRECTION",
        "UNDER_REVIEW"
    ]

    notes: str

    existing_hospital_id: Optional[UUID] = None

    ownership_verified: bool = False

    confirm_distinct: bool = False


@router.get("/registrations")
def get_registrations(

    status: Optional[str] = "PENDING",

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    records = registration_rpc(
        "admin_list_registrations",

        credentials.credentials,

        {
            "p_status": status
        }
    )

    return {
        "total": len(records),
        "requests": records
    }


@router.get("/registrations/{request_id}/matches")
def get_hospital_matches(

    request_id: UUID,

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    records = registration_rpc(
        "admin_hospital_matches",

        credentials.credentials,

        {
            "p_request_id": str(request_id)
        }
    )

    return {
        "total": len(records),
        "matches": records
    }


@router.post("/registrations/{request_id}/review")
def review_registration(

    request_id: UUID,

    review: RegistrationReview,

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "admin_review_registration",

        credentials.credentials,

        {
            "p_request_id": str(request_id),

            "p_decision": review.decision,

            "p_notes": review.notes,

            "p_existing_hospital_id": (
                str(review.existing_hospital_id)
                if review.existing_hospital_id
                else None
            ),

            "p_ownership_verified":
                review.ownership_verified,

            "p_confirm_distinct":
                review.confirm_distinct
        }
    )

# HOSPITAL VERIFICATION AND PUBLICATION

from fastapi import Query


class DataReviewResolution(BaseModel):

    status: Literal["RESOLVED", "DISMISSED"]

    notes: str


class HospitalVerification(BaseModel):

    locality_id: UUID

    full_address: str

    verification_notes: str

    confirm_verified: bool = False

    publish: bool = False


@router.get("/hospitals")
def admin_hospitals(

    status: Optional[str] = "DRAFT",

    search: Optional[str] = Query(
        default=None,
        max_length=100
    ),

    page: int = Query(default=1, ge=1),

    limit: int = Query(default=20, ge=1, le=100),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "admin_list_hospitals",

        credentials.credentials,

        {
            "p_status": status,
            "p_search": search,
            "p_page": page,
            "p_limit": limit
        }
    )


@router.get("/hospitals/{hospital_id}/review")
def admin_hospital_review(

    hospital_id: UUID,

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "admin_hospital_review_details",

        credentials.credentials,

        {
            "p_hospital_id": str(hospital_id)
        }
    )


@router.post("/data-reviews/{review_id}/resolve")
def resolve_data_review(

    review_id: UUID,

    resolution: DataReviewResolution,

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "admin_resolve_data_review",

        credentials.credentials,

        {
            "p_review_id": str(review_id),
            "p_status": resolution.status,
            "p_notes": resolution.notes
        }
    )


@router.post("/hospitals/{hospital_id}/verify")
def verify_hospital(

    hospital_id: UUID,

    verification: HospitalVerification,

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "admin_verify_hospital",

        credentials.credentials,

        {
            "p_hospital_id": str(hospital_id),

            "p_locality_id": str(
                verification.locality_id
            ),

            "p_full_address":
                verification.full_address,

            "p_verification_notes":
                verification.verification_notes,

            "p_confirm_verified":
                verification.confirm_verified,

            "p_publish":
                verification.publish
        }
    )
