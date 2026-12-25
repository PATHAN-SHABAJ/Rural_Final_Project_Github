from fastapi import APIRouter, HTTPException

from backend.api.discovery import fetch_records


router = APIRouter(
    prefix="/api/v1/hospital-registration",
    tags=["Hospital Registration"]
)


@router.get("/form")
def get_registration_form():

    records = fetch_records("""
        SELECT
            id,
            form_name,
            version,
            form_schema

        FROM public.registration_forms

        WHERE form_name = 'hospital_registration'
        AND is_active = TRUE

        ORDER BY version DESC

        LIMIT 1
    """)

    if not records:

        raise HTTPException(
            status_code=404,
            detail="Active registration form not found"
        )

    return records[0]

# REGISTRATION SUBMISSION AND STATUS

from typing import Any
from uuid import UUID

import requests

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from backend.authentication.supabase_auth import (
    get_current_user,
    security
)

from backend.database.reader_connection import get_config


class RegistrationSubmission(BaseModel):

    form_id: UUID
    registration_data: dict[str, Any]


def registration_rpc(function_name, token, payload):

    try:

        response = requests.post(
            get_config("SUPABASE_URL").rstrip("/")
            + "/rest/v1/rpc/"
            + function_name,

            headers={
                "apikey": get_config("SUPABASE_PUBLISHABLE_KEY"),
                "Authorization": f"Bearer {token}"
            },

            json=payload,

            timeout=30,
            allow_redirects=False
        )

    except (requests.RequestException, RuntimeError):

        raise HTTPException(
            status_code=503,
            detail="Registration service unavailable"
        ) from None


    if response.status_code == 200:

        return response.json()


    try:

        error = response.json()

    except ValueError:

        error = {}


    if error.get("code") in (
        "PT403",
        "PT409",
        "PT422"
    ):

        raise HTTPException(
            status_code=int(error["code"][2:]),
            detail=error.get(
                "message",
                "Registration request failed"
            )
        )


    if response.status_code == 401:

        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token"
        )


    raise HTTPException(
        status_code=503,
        detail="Registration service unavailable"
    )


@router.post("/submit", status_code=201)
def submit_registration(

    submission: RegistrationSubmission,

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(
        "submit_hospital_registration",

        credentials.credentials,

        {
            "p_form_id": str(submission.form_id),
            "p_registration_data": submission.registration_data
        }
    )


@router.get("/my-requests")
def get_my_registrations(

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    records = registration_rpc(
        "get_my_hospital_registrations",

        credentials.credentials,

        {}
    )

    return {
        "total": len(records),
        "requests": records
    }

# HOSPITAL OWNERSHIP AND PROFILE MANAGEMENT

@router.get("/my-hospitals")
def my_hospitals(

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    records = registration_rpc(
        "get_my_hospitals",
        credentials.credentials,
        {}
    )

    return {
        "total": len(records),
        "hospitals": records
    }


@router.get("/my-hospitals/{hospital_id}")
def my_hospital_details(

    hospital_id: UUID,

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "get_my_hospital_details",

        credentials.credentials,

        {
            "p_hospital_id": str(hospital_id)
        }
    )


@router.post(
    "/my-hospitals/{hospital_id}/update-request",
    status_code=201
)
def submit_hospital_update(

    hospital_id: UUID,

    submission: RegistrationSubmission,

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "submit_hospital_update",

        credentials.credentials,

        {
            "p_hospital_id": str(hospital_id),

            "p_form_id": str(submission.form_id),

            "p_registration_data":
                submission.registration_data
        }
    )

# HOSPITAL CLAIMS AND CORRECTIONS

@router.post(
    "/claim/{hospital_id}",
    status_code=201
)
def claim_hospital(

    hospital_id: UUID,

    submission: RegistrationSubmission,

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "submit_hospital_claim",

        credentials.credentials,

        {
            "p_hospital_id": str(hospital_id),
            "p_form_id": str(submission.form_id),
            "p_registration_data":
                submission.registration_data
        }
    )


@router.post(
    "/requests/{request_id}/resubmit",
    status_code=201
)
def resubmit_registration(

    request_id: UUID,

    submission: RegistrationSubmission,

    user: dict = Depends(get_current_user),

    credentials: HTTPAuthorizationCredentials = Depends(security)

):

    return registration_rpc(

        "resubmit_hospital_registration",

        credentials.credentials,

        {
            "p_request_id": str(request_id),
            "p_form_id": str(submission.form_id),
            "p_registration_data":
                submission.registration_data
        }
    )
