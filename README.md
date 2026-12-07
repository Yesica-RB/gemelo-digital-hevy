# Gemelo digital del entrenamiento de empuje de caderas (Hevy)
Arranque: `docker compose up --build` → http://localhost:8080
Verificación: `docker compose exec -e MQTT_HOST=mosquitto -e WEB=http://localhost:8080 twin python tests/verificacion.py`
Documentación completa: docs/Memoria_Gemelo_Digital_Hevy.pdf
Datos: `python data/prep_data.py` regenera datos limpios (el CSV bruto de Hevy no se incluye por privacidad).
Maqueta 3D: maqueta/atleta_hip_thrust.gltf (regenerable con maqueta/generar_gltf.py).
