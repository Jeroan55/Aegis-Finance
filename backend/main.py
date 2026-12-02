from fastapi import FastAPI

app = FastAPI(
    title="Aegis Finance API",
    description="Unified financial dashboard for Stockbit and BCA",
    version="0.1.0"
)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "Aegis Finance API"
    }