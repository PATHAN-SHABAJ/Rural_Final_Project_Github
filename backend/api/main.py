from fastapi import FastAPI

from backend.api.discovery import router as discovery_router


app = FastAPI(
    title="Rural Healthcare API",
    description="Backend API for Rural Healthcare Discovery",
    version="1.0.0"
)


@app.get("/")
def root():

    return {
        "message": "Rural Healthcare API",
        "status": "running"
    }


@app.get("/api/v1/health")
def health_check():

    return {
        "status": "healthy",
        "service": "Rural Healthcare Backend"
    }


app.include_router(discovery_router)


from backend.hospital_registration.routes import router as registration_router

app.include_router(registration_router)


from backend.authentication.routes import router as auth_router

app.include_router(auth_router)


from backend.admin.routes import router as admin_router

app.include_router(admin_router)
