
Архітектура системи
Edge/IoT Layer: 12 симульованих контейнерів з ультразвуковими сенсорами (HC-SR04) та GPS, що публікують JSON-телеметрію в топік city/waste/bins/{id} через MQTT (Eclipse Mosquitto).

Backend Layer (FastAPI): Підписник MQTT, обробка в реальному часі через WebSockets, JWT + RBAC (admin, driver, citizen), Rate Limiting (slowapi).

Analytics & ML: Лінійна регресія для прогнозу заповнення на 24г/48г/7д; виявлення аномалій (>35% стрибок); алгоритм комівояжера (TSP) з коефіцієнтом трафіку.

Frontend Layer: Інтерактивна карта Leaflet з колірним кодуванням (<30% зелений, 30-70% жовтий, >70% червоний).
