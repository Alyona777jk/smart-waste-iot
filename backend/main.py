import os, json, math, time, asyncio, threading
from datetime import datetime, timedelta
from typing import Dict, List
import jwt
import numpy as np
from sklearn.linear_model import LinearRegression
import paho.mqtt.client as mqtt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="Smart City Waste Management API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

JWT_SECRET = os.getenv("JWT_SECRET", "super-secret-iot-key-2026")
MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")
security = HTTPBearer()

# База даних у пам'яті для швидкого демо
bins_db: Dict[str, dict] = {}
history_db: Dict[str, List[float]] = {}
alerts_db: List[dict] = []
active_connections: List[WebSocket] = []

# Депо сміттєвозів (центр Києва для прикладу)
DEPOT = {"lat": 50.4501, "lon": 30.5234}

# --- БЕЗПЕКА (JWT + RBAC) ---
def create_token(role: str):
    payload = {"role": role, "exp": datetime.utcnow() + timedelta(hours=12)}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def verify_role(allowed_roles: List[str]):
    def checker(creds: HTTPAuthorizationCredentials = Depends(security)):
        try:
            payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=["HS256"])
            if payload.get("role") not in allowed_roles:
                raise HTTPException(status_code=403, detail="Insufficient permissions")
            return payload
        except jwt.PyJWTError:
            raise HTTPException(status_code=401, detail="Invalid token")
    return checker

# --- АНАЛІТИКА: ML Прогноз та Детекція Аномалій ---
def predict_fill(bin_id: str, current_fill: float) -> dict:
    hist = history_db.get(bin_id, [current_fill])
    if len(hist) < 3:
        rate = 1.8  # базовий приріст %/год
        return {
            "24h": min(100.0, round(current_fill + rate * 24, 1)),
            "48h": min(100.0, round(current_fill + rate * 48, 1)),
            "7d": 100.0
        }
    X = np.arange(len(hist)).reshape(-1, 1)
    y = np.array(hist)
    model = LinearRegression().fit(X, y)
    slope = max(0.5, float(model.coef_[0]))
    return {
        "24h": min(100.0, round(current_fill + slope * 6, 1)),
        "48h": min(100.0, round(current_fill + slope * 12, 1)),
        "7d": min(100.0, round(current_fill + slope * 30, 1))
    }

def check_anomaly(bin_id: str, new_fill: float):
    hist = history_db.get(bin_id, [])
    if hist:
        diff = new_fill - hist[-1]
        if diff > 35.0:  # різкий стрибок >35% за один цикл
            alerts_db.insert(0, {
                "time": datetime.now().strftime("%H:%M:%S"),
                "bin_id": bin_id,
                "type": "ANOMALY (Vandalism / Illegal Dumping)",
                "message": f"Різкий стрибок заповненості +{round(diff,1)}%!"
            })
    if new_fill >= 70.0:
        alerts_db.insert(0, {
            "time": datetime.now().strftime("%H:%M:%S"),
            "bin_id": bin_id,
            "type": "CRITICAL FILL",
            "message": f"Контейнер {bin_id} заповнений на {new_fill}%"
        })
    del alerts_db[15:]

# --- ОПТИМІЗАЦІЯ МАРШРУТУ (TSP з урахуванням трафіку) ---
def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    dlat, dlon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(a))

def solve_tsp_route(critical_bins: List[dict]) -> dict:
    if not critical_bins:
        return {"route": [], "total_km": 0, "traffic_factor": 1.2}
    unvisited = critical_bins.copy()
    route = [DEPOT]
    curr = DEPOT
    total_dist = 0.0
    traffic_factor = 1.25  # коефіцієнт міського трафіку

    while unvisited:
        nearest = min(unvisited, key=lambda b: haversine(curr["lat"], curr["lon"], b["lat"], b["lon"]))
        dist = haversine(curr["lat"], curr["lon"], nearest["lat"], nearest["lon"]) * traffic_factor
        total_dist += dist
        route.append({"bin_id": nearest["bin_id"], "lat": nearest["lat"], "lon": nearest["lon"], "fill": nearest["fill_level"]})
        curr = nearest
        unvisited.remove(nearest)

    total_dist += haversine(curr["lat"], curr["lon"], DEPOT["lat"], DEPOT["lon"]) * traffic_factor
    route.append(DEPOT)
    return {"route": route, "total_km": round(total_dist, 2), "traffic_factor": traffic_factor}

# --- MQTT ПІДПИСНИК ---
def on_mqtt_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode())
        b_id = data["bin_id"]
        fill = float(data["fill_level"])
        check_anomaly(b_id, fill)
        history_db.setdefault(b_id, []).append(fill)
        if len(history_db[b_id]) > 20:
            history_db[b_id].pop(0)
        data["prediction"] = predict_fill(b_id, fill)
        data["updated_at"] = datetime.now().strftime("%H:%M:%S")
        bins_db[b_id] = data
    except Exception as e:
        print("MQTT parse error:", e)

def start_mqtt():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_message = on_mqtt_message
    while True:
        try:
            client.connect(MQTT_BROKER, 1883, 60)
            client.subscribe("city/waste/bins/#")
            client.loop_forever()
        except Exception:
            time.sleep(2)

threading.Thread(target=start_mqtt, daemon=True).start()

# --- API ЕНДПОІНТИ ---
@app.post("/api/auth/login")
@limiter.limit("20/minute")
def login(request: Request, role: str = "admin"):
    if role not in ["admin", "driver", "citizen"]:
        raise HTTPException(status_code=400, detail="Invalid role")
    return {"access_token": create_token(role), "role": role}

@app.get("/api/bins")
@limiter.limit("60/minute")
def get_bins(request: Request):
    return list(bins_db.values())

@app.post("/api/bins/{bin_id}/collect")
def collect_bin(bin_id: str, user=Depends(verify_role(["admin", "driver"]))):
    if bin_id not in bins_db:
        raise HTTPException(status_code=404, detail="Bin not found")
    bins_db[bin_id]["fill_level"] = 0.0
    history_db[bin_id] = [0.0]
    return {"status": "collected", "bin_id": bin_id}

@app.delete("/api/bins/{bin_id}")
def delete_bin(bin_id: str, user=Depends(verify_role(["admin"]))):
    bins_db.pop(bin_id, None)
    return {"status": "deleted", "bin_id": bin_id}

@app.get("/api/route/optimize")
def get_optimal_route(user=Depends(verify_role(["admin", "driver"]))):
    critical = [b for b in bins_db.values() if b["fill_level"] >= 70.0]
    return solve_tsp_route(critical)

@app.get("/api/analytics")
def get_analytics():
    vals = [b["fill_level"] for b in bins_db.values()]
    avg_fill = round(sum(vals) / len(vals), 1) if vals else 0
    critical_count = sum(1 for v in vals if v >= 70.0)
    return {
        "total_bins": len(vals),
        "average_fill": avg_fill,
        "critical_bins": critical_count,
        "alerts": alerts_db[:6]
    }

@app.get("/api/opendata/bins")
def open_data_for_researchers():
    # Анонімізовані відкриті дані згідно з GDPR
    return [{"zone": f"Sector-{i+1}", "fill_level": b["fill_level"], "prediction_24h": b.get("prediction", {}).get("24h")}
            for i, b in enumerate(bins_db.values())]

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    try:
        while True:
            await websocket.send_json({
                "bins": list(bins_db.values()),
                "analytics": get_analytics()
            })
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        active_connections.remove(websocket)
