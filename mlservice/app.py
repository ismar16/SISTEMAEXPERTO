from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional

app = FastAPI(title="Predicciones NN Service", version="0.1.0")


class ForecastRequest(BaseModel):
    producto_id: int
    horizonte_dias: int
    consumo_diario: Optional[float] = None
    lead_time: Optional[int] = None


class ForecastResponse(BaseModel):
    valor: float
    p5: float
    p95: float
    modelo_id: str = "nn_prod"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/forecast", response_model=ForecastResponse)
def forecast(req: ForecastRequest):
    cd = req.consumo_diario if req.consumo_diario is not None else 1.0
    dias = req.horizonte_dias
    valor = float(cd) * float(dias)
    p5 = valor * 0.85
    p95 = valor * 1.15
    return ForecastResponse(valor=valor, p5=p5, p95=p95)