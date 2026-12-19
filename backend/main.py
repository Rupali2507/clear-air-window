from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from services.comparison_engine import compare_ground
from services.ground_comparison import compare_grounds
from services.demo_scenario import demo_response
app = FastAPI(
    title="Clear Air Window API",
    description="Air quality comparison for outdoor practice grounds",
    version="1.0.0"
)


# Allow requests from the local React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class GroundRequest(BaseModel):
    ground_name: str = Field(..., min_length=1)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    radius: int = Field(default=25000, ge=1000, le=25000)



class MultiGroundRequest(BaseModel):
    grounds: list[GroundRequest] = Field(default_factory=list, max_length=4)
    demo: bool = False


@app.post("/compare-grounds")
def compare_grounds_route(request: MultiGroundRequest):
    if request.demo:
        return demo_response()

    if not request.grounds:
        raise HTTPException(status_code=400, detail="Provide at least one ground")

    try:
        return compare_grounds([g.model_dump() for g in request.grounds])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print("API error:", str(error))
        raise HTTPException(status_code=500, detail="Internal server error")
@app.get("/")
def home():
    return {
        "message": "Clear Air Window API is running"
    }


@app.post("/compare")
def compare(request: GroundRequest):

    try:
        result = compare_ground(
            ground_name=request.ground_name,
            latitude=request.latitude,
            longitude=request.longitude,
            radius=request.radius
        )

        return result

    except Exception as error:
        print("API error:", str(error))

        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )

