#!/bin/bash
echo "1. Встановлення залежностей..."
pip install -q fastapi uvicorn paho-mqtt PyJWT numpy scikit-learn slowapi websockets

echo "2. Запуск локального MQTT брокера (порт 1883)..."
python -u mqtt_broker.py &
MQTT_PID=$!
sleep 1

echo "3. Запуск Backend API (порт 8000)..."
(cd backend && uvicorn main:app --host 0.0.0.0 --port 8000) &
BACK_PID=$!
sleep 2

echo "4. Запуск IoT симулятора (12 розумних контейнерів)..."
python -u iot_simulator/simulator.py &
SIM_PID=$!

echo "5. Запуск Frontend сервера (порт 8080)..."
python -m http.server 8080 --directory frontend &
FRONT_PID=$!

echo "=================================================="
echo "СИСТЕМА ПОВНІСТЮ ЗАПУЩЕНА!"
echo "Frontend карта: http://localhost:8080"
echo "Backend API:    http://localhost:8000/docs"
echo "=================================================="

trap "kill $MQTT_PID $BACK_PID $SIM_PID $FRONT_PID 2>/dev/null; exit" INT
wait
