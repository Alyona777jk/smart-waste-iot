import os, json, time, random
import paho.mqtt.client as mqtt

MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")

# 12 контейнерів у різних точках міста
BINS = [
    {"bin_id": f"BIN-{i+1:02d}",
     "lat": round(50.4501 + random.uniform(-0.025, 0.025), 5),
     "lon": round(30.5234 + random.uniform(-0.035, 0.035), 5),
     "fill_level": round(random.uniform(10, 75), 1),
     "battery": random.randint(82, 100)}
    for i in range(12)
]

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
while True:
    try:
        client.connect(MQTT_BROKER, 1883, 60)
        break
    except Exception:
        print("Waiting for MQTT broker...")
        time.sleep(2)

print("IoT Simulator started: publishing telemetry for 12 smart bins...")
while True:
    for b in BINS:
        # Симуляція нормального наповнення або рідкісної аномалії (вандалізм / викид будівельного сміття)
        if random.random() < 0.04 and b["fill_level"] < 50:
            b["fill_level"] = min(100.0, round(b["fill_level"] + 42.0, 1))
        else:
            b["fill_level"] = min(100.0, round(b["fill_level"] + random.uniform(0.5, 4.5), 1))
        
        if b["fill_level"] >= 100.0 and random.random() < 0.25:
            b["fill_level"] = 0.0  # імітація планового вивозу

        payload = {
            "bin_id": b["bin_id"],
            "lat": b["lat"],
            "lon": b["lon"],
            "fill_level": b["fill_level"],
            "distance_cm": round((100 - b["fill_level"]) * 1.2, 1),
            "battery": b["battery"]
        }
        client.publish(f"city/waste/bins/{b['bin_id']}", json.dumps(payload))
    time.sleep(3)
