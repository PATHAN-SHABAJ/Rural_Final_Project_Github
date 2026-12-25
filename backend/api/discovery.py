import logging
from typing import Optional
from uuid import UUID

import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import APIRouter, HTTPException, Query

from backend.database.reader_connection import reader_connection


router = APIRouter(
    prefix="/api/v1",
    tags=["Healthcare Discovery"]
)

logger = logging.getLogger(__name__)


def fetch_records(sql, params=()):

    try:

        with reader_connection() as connection:

            with connection.cursor(
                cursor_factory=RealDictCursor
            ) as cursor:

                cursor.execute(sql, params)

                return [dict(row) for row in cursor.fetchall()]

    except (psycopg2.Error, RuntimeError) as error:

        logger.error(
            "Database request failed: %s",
            type(error).__name__
        )

        raise HTTPException(
            status_code=503,
            detail="Database service unavailable"
        ) from None


# DISTRICTS API

@router.get("/districts")
def get_districts():

    records = fetch_records("""
        SELECT
            id,
            district_name,
            state_name
        FROM public.districts
        ORDER BY state_name, district_name
    """)

    return {
        "total": len(records),
        "districts": records
    }


# CITIES AND VILLAGES API

@router.get("/localities")
def get_localities(
    district_id: Optional[UUID] = None
):

    district = str(district_id) if district_id else None

    records = fetch_records("""
        SELECT
            l.id,
            l.locality_name,
            l.district_id,
            d.district_name

        FROM public.localities l

        JOIN public.districts d
            ON d.id = l.district_id

        WHERE (
            %s::uuid IS NULL
            OR l.district_id = %s::uuid
        )

        ORDER BY d.district_name, l.locality_name
    """, (district, district))

    return {
        "total": len(records),
        "localities": records
    }


# SPECIALIZATIONS API

@router.get("/specializations")
def get_specializations():

    records = fetch_records("""
        SELECT
            id,
            specialization_code,
            specialization_name,
            category_type

        FROM public.specializations

        ORDER BY specialization_name
    """)

    return {
        "total": len(records),
        "specializations": records
    }


# HOSPITAL SEARCH API

@router.get("/hospitals")
def get_hospitals(
    district_id: Optional[UUID] = None,
    locality_id: Optional[UUID] = None,
    specialization_id: Optional[UUID] = None,
    search: Optional[str] = Query(
        default=None,
        max_length=100
    ),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100)
):

    district = str(district_id) if district_id else None
    locality = str(locality_id) if locality_id else None

    specialization = (
        str(specialization_id)
        if specialization_id
        else None
    )

    search_text = f"%{search.strip()}%" if search else None

    offset = (page - 1) * limit

    filters = """
        FROM public.hospitals h

        LEFT JOIN public.localities l
            ON l.id = h.locality_id

        LEFT JOIN public.districts d
            ON d.id = l.district_id

        WHERE h.publication_status = 'PUBLISHED'

        AND (
            %s::uuid IS NULL
            OR d.id = %s::uuid
        )

        AND (
            %s::uuid IS NULL
            OR h.locality_id = %s::uuid
        )

        AND (
            %s::uuid IS NULL
            OR EXISTS (
                SELECT 1
                FROM public.hospital_specializations hs
                WHERE hs.hospital_id = h.id
                AND hs.specialization_id = %s::uuid
                AND hs.is_active = TRUE
            )
        )

        AND (
            %s::text IS NULL
            OR h.hospital_name ILIKE %s
        )
    """

    params = (
        district, district,
        locality, locality,
        specialization, specialization,
        search_text, search_text
    )

    count_result = fetch_records(
        "SELECT COUNT(h.id) AS total " + filters,
        params
    )

    total = count_result[0]["total"]

    records = fetch_records("""
        SELECT
            h.id,
            h.hospital_name,
            h.hospital_type,
            h.full_address,
            h.contact_number,
            h.established_year,
            h.location_status,
            h.locality_id,
            l.locality_name,
            d.district_name,
            d.state_name
    """ + filters + """
        ORDER BY h.hospital_name, h.id
        LIMIT %s OFFSET %s
    """, params + (limit, offset))

    return {
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit,
        "hospitals": records
    }

# INDIVIDUAL HOSPITAL DETAILS API

@router.get("/hospitals/{hospital_id}")
def get_hospital_details(hospital_id: UUID):

    records = fetch_records("""
        SELECT
            h.id,
            h.hospital_name,
            h.hospital_type,
            h.full_address,
            h.contact_number,
            h.established_year,
            h.location_status,
            h.locality_id,
            l.locality_name,
            d.district_name,
            d.state_name

        FROM public.hospitals h

        LEFT JOIN public.localities l
            ON l.id = h.locality_id

        LEFT JOIN public.districts d
            ON d.id = l.district_id

        WHERE h.id = %s::uuid
        AND h.publication_status = 'PUBLISHED'

    """, (str(hospital_id),))

    if not records:

        raise HTTPException(
            status_code=404,
            detail="Hospital not found"
        )

    return records[0]


# HOSPITAL SPECIALIZATIONS API

@router.get("/hospitals/{hospital_id}/specializations")
def get_hospital_specializations(hospital_id: UUID):

    get_hospital_details(hospital_id)

    records = fetch_records("""
        SELECT
            s.id,
            s.specialization_code,
            s.specialization_name,
            s.category_type

        FROM public.hospital_specializations hs

        JOIN public.specializations s
            ON s.id = hs.specialization_id

        WHERE hs.hospital_id = %s::uuid
        AND hs.is_active = TRUE

        ORDER BY s.specialization_name

    """, (str(hospital_id),))

    return {
        "hospital_id": str(hospital_id),
        "total": len(records),
        "specializations": records
    }


# HOSPITAL DOCTORS API

@router.get("/hospitals/{hospital_id}/doctors")
def get_hospital_doctors(
    hospital_id: UUID,
    specialization_id: Optional[UUID] = None
):

    get_hospital_details(hospital_id)

    specialization = (
        str(specialization_id)
        if specialization_id
        else None
    )

    records = fetch_records("""
        SELECT
            hd.id,
            hd.hospital_id,
            hd.doctor_name,

            ARRAY(
                SELECT s.specialization_name

                FROM public.doctor_specializations ds

                JOIN public.specializations s
                    ON s.id = ds.specialization_id

                JOIN public.hospital_specializations hs
                    ON hs.hospital_id = ds.hospital_id
                    AND hs.specialization_id = ds.specialization_id

                WHERE ds.doctor_id = hd.id
                AND ds.hospital_id = hd.hospital_id
                AND ds.is_active = TRUE
                AND hs.is_active = TRUE

                ORDER BY s.specialization_name

            ) AS specializations

        FROM public.hospital_doctors hd

        WHERE hd.hospital_id = %s::uuid
        AND hd.is_active = TRUE

        AND (
            %s::uuid IS NULL

            OR EXISTS (
                SELECT 1

                FROM public.doctor_specializations ds

                JOIN public.hospital_specializations hs
                    ON hs.hospital_id = ds.hospital_id
                    AND hs.specialization_id = ds.specialization_id

                WHERE ds.doctor_id = hd.id
                AND ds.hospital_id = hd.hospital_id
                AND ds.specialization_id = %s::uuid
                AND ds.is_active = TRUE
                AND hs.is_active = TRUE
            )
        )

        ORDER BY hd.doctor_name, hd.id

    """, (
        str(hospital_id),
        specialization,
        specialization
    ))

    return {
        "hospital_id": str(hospital_id),
        "specialization_id": specialization,
        "total": len(records),
        "doctors": records
    }
