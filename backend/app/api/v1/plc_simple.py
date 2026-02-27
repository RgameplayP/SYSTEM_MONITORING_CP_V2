from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from pydantic import BaseModel
from typing import Optional
from app.database import get_db
from app.models import Sensor, EnvironmentReading

router = APIRouter(prefix="/plc-simple", tags=["PLC Simple"])

class SimpleReading(BaseModel):
    sensor_tag: str  # "DADS" - tag de tu sensor
    value: float     # 11.9 (o 119 convertido)
    unit: str = "C"
    timestamp: Optional[str] = None

@router.post("/temperature")
async def receive_temperature(
    reading: SimpleReading,
    session: Session = Depends(get_db)
):
    """Recibe temperatura del PLC y la guarda"""
    
    print(f"🌡️ PLC → {reading.sensor_tag}: {reading.value}{reading.unit}")
    
    # Buscar sensor por tag "DADS"
    sensor = session.query(Sensor).filter(
        Sensor.tag_address == reading.sensor_tag  # ¡OJO! Es tag_address, no tag
    ).first()
    
    if not sensor:
        raise HTTPException(
            status_code=404, 
            detail=f"Sensor con tag '{reading.sensor_tag}' no encontrado"
        )
    
    # Crear nueva lectura en EnvironmentReading
    new_reading = EnvironmentReading(
        sensor_id=sensor.sensor_id,
        measured_at=datetime.now(timezone.utc),  # TIMESTAMP with timezone
        temperature=reading.value,  # Tu tabla usa "temperature"
        humidity=None,  # Solo temperatura por ahora
        raw_value={
            "source": "plc",
            "unit": reading.unit,
            "original_value": reading.value,
            "timestamp": reading.timestamp
        }
    )
    
    session.add(new_reading)
    session.commit()
    
    # Mantener solo últimas 100 lecturas
    readings_count = session.query(EnvironmentReading).filter(
        EnvironmentReading.sensor_id == sensor.sensor_id
    ).count()
    
    if readings_count > 100:
        # Eliminar las más antiguas
        oldest = session.query(EnvironmentReading).filter(
            EnvironmentReading.sensor_id == sensor.sensor_id
        ).order_by(EnvironmentReading.measured_at.asc()).first()
        
        if oldest:
            session.delete(oldest)
            session.commit()
    
    return {
        "success": True,
        "message": f"Temperatura {reading.value}°C guardada en {sensor.name}",
        "sensor": sensor.name,
        "value": reading.value,
        "unit": reading.unit
    }

@router.get("/sensor/{sensor_tag}")
async def get_sensor_data(
    sensor_tag: str, 
    session: Session = Depends(get_db)
):
    """Obtiene datos del sensor para gráficas"""
    
    sensor = session.query(Sensor).filter(
        Sensor.tag_address == sensor_tag  # ¡OJO! Es tag_address
    ).first()
    
    if not sensor:
        raise HTTPException(
            status_code=404, 
            detail="Sensor no encontrado"
        )
    
    # Obtener últimas 10 lecturas
    readings = session.query(EnvironmentReading).filter(
        EnvironmentReading.sensor_id == sensor.sensor_id
    ).order_by(EnvironmentReading.measured_at.desc()).limit(10).all()
    
    # Formatear para gráficas
    formatted = []
    for i, r in enumerate(reversed(readings)):  # Más antiguo primero
        time_ago = 9 - i  # Hace 9, 8, 7... minutos
        reading_time = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        from datetime import timedelta
        reading_time = reading_time - timedelta(minutes=time_ago)

        
        # Usar temperatura de EnvironmentReading
        temperature_value = float(r.temperature) if r.temperature else 0
        
        formatted.append({
            "time": reading_time.strftime("%H:%M"),
            "value": temperature_value,
            "temperature": temperature_value,
            "valueFormatted": f"{temperature_value}°C",
            "actualTimestamp": reading_time.isoformat()
        })
    
    return {
        "sensor_info": {
            "name": sensor.name,
            "type": sensor.sensor_type.code if sensor.sensor_type else "UNKNOWN",
            "tag": sensor.tag_address,
            "location": sensor.location,
            "active": sensor.active
        },
        "readings": formatted
    }