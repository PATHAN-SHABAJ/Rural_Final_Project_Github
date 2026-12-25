from fastapi import APIRouter, Depends

from backend.authentication.supabase_auth import get_current_user


router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Authentication"]
)


@router.get("/me")
def get_user_profile(
    user: dict = Depends(get_current_user)
):

    return user
