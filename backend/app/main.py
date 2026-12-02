
from fastapi import FastAPI

from app import web
from app.api import accounts, fx, holdings, net_worth

app = FastAPI(
    title="Aegis Finance API",
    description="Unified financial dashboard for Stockbit and BCA",
    version="0.1.0",
)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "Aegis Finance API",
    }


app.include_router(accounts.router)
app.include_router(net_worth.router)
app.include_router(holdings.router)
app.include_router(fx.router)
app.include_router(web.router)
