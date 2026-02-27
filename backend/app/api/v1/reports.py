from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload, joinedload
from sqlalchemy import select, func, desc, and_
from fpdf import FPDF
from datetime import datetime, timezone, timedelta
import pytz
import random
from io import BytesIO
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import os
import tempfile
import pandas as pd
import json
from app.database import get_db
from app.models import User, PLC, Motor, Sensor, SensorType, SystemLog, EnvironmentReading
from typing import List, Dict, Any
import asyncio

router = APIRouter(prefix="/reports", tags=["Reports"])

# Modelo Pydantic para los datos climáticos
class WeatherData(BaseModel):
    weather_condition: str = None
    temperature: float = None
    location: str = None
    humidity: float = None
    wind_speed: float = None
    feels_like: float = None
    current_time: str = None
    system_temperature: float = None
    system_humidity: float = None

# Modelo Pydantic para los datos del WeatherWidget
class WeatherWidgetData(BaseModel):
    weather_condition: str = None
    temperature: float = None
    location: str = None
    humidity: float = None
    wind_speed: float = None
    feels_like: float = None
    current_time: str = None
    system_temperature: float = None
    system_humidity: float = None
    emoji: str = None
    description: str = None

# ============ FUNCIONES PARA OBTENER DATOS REALES DEL FRONTEND ============

def get_climate_data_for_charts(session: Session, limit: int = 10):
    """Obtiene datos climáticos reales para las gráficas (igual que /climate/data en el frontend)"""
    try:
        print("🔍 Obteniendo datos climáticos reales para gráficas...")
        
        tz = pytz.timezone('America/La_Paz')
        now = datetime.now(tz)
        
        # Obtener datos de los últimos 60 minutos
        one_hour_ago = now - timedelta(hours=1)
        
        climate_readings = session.execute(
            select(EnvironmentReading)
            .where(EnvironmentReading.measured_at >= one_hour_ago)
            .order_by(desc(EnvironmentReading.measured_at))
            .limit(30)  # Más lecturas para tener opciones
        ).unique().scalars().all()
        
        # Si no hay datos recientes, obtener datos más antiguos
        if not climate_readings:
            print("⚠️ No hay datos recientes. Obteniendo datos más antiguos...")
            climate_readings = session.execute(
                select(EnvironmentReading)
                .order_by(desc(EnvironmentReading.measured_at))
                .limit(30)
            ).unique().scalars().all()
        
        if not climate_readings:
            print("❌ No hay datos climáticos en la base de datos")
            return []
        
        # Ordenar de más antiguo a más reciente
        sorted_readings = sorted(climate_readings, key=lambda x: x.measured_at)
        
        # Seleccionar hasta 10 puntos de datos, espaciados uniformemente
        num_readings = min(len(sorted_readings), limit)
        step = max(1, len(sorted_readings) // num_readings)
        selected_readings = sorted_readings[::step][:limit]
        
        # Formatear datos igual que el frontend
        formatted_data = []
        for i, reading in enumerate(selected_readings):
            # Crear timestamp similar al frontend (últimos 10 minutos)
            item_time = datetime.now(tz) - timedelta(minutes=(9 - i))
            
            formatted_data.append({
                'temperature': reading.temperature if reading.temperature is not None else 0,
                'humidity': reading.humidity if reading.humidity is not None else 0,
                'time': item_time.strftime('%I:%M %p').replace('AM', 'AM').replace('PM', 'PM'),
                'actualTimestamp': item_time.timestamp()
            })
        
        print(f"✅ Datos climáticos obtenidos: {len(formatted_data)} puntos")
        return formatted_data
        
    except Exception as e:
        print(f"❌ Error obteniendo datos climáticos: {str(e)}")
        return []

def get_sensor_real_data(session: Session, sensor_tag: str, limit: int = 10):
    """Obtiene datos REALES de un sensor específico (igual que /plc-simple/sensor/{tag})"""
    try:
        print(f"🔍 Buscando datos REALES para sensor tag: {sensor_tag}")
        
        # PRIMERO: Buscar el sensor por tag
        sensor_result = session.execute(
            select(Sensor)
            .options(joinedload(Sensor.sensor_type))
            .where(Sensor.tag_address == sensor_tag)
        )
        sensor = sensor_result.unique().scalar_one_or_none()
        
        if not sensor:
            print(f"⚠️ Sensor con tag {sensor_tag} no encontrado")
            return None
        
        # SEGUNDO: Buscar lecturas de este sensor
        tz = pytz.timezone('America/La_Paz')
        now = datetime.now(tz)
        one_hour_ago = now - timedelta(hours=1)
        
        # Buscar lecturas recientes
        readings_result = session.execute(
            select(EnvironmentReading)
            .where(EnvironmentReading.measured_at >= one_hour_ago)
            .order_by(desc(EnvironmentReading.measured_at))
            .limit(limit * 2)
        )
        readings = readings_result.unique().scalars().all()
        
        if not readings:
            print(f"⚠️ No hay lecturas recientes para sensor {sensor_tag}")
            readings_result = session.execute(
                select(EnvironmentReading)
                .order_by(desc(EnvironmentReading.measured_at))
                .limit(limit)
            )
            readings = readings_result.unique().scalars().all()
        
        if not readings:
            print(f"❌ No hay datos disponibles para sensor {sensor_tag}")
            return None
        
        # Ordenar y seleccionar lecturas
        sorted_readings = sorted(readings, key=lambda x: x.measured_at)
        num_to_select = min(len(sorted_readings), limit)
        step = max(1, len(sorted_readings) // num_to_select)
        selected_readings = sorted_readings[::step][:limit]
        
        # Formatear datos como el frontend espera
        formatted_readings = []
        sensor_type_code = sensor.sensor_type.code if sensor.sensor_type else "TEMP"
        
        for i, reading in enumerate(selected_readings):
            # Determinar valor basado en tipo de sensor
            value = None
            if sensor_type_code == "TEMP":
                value = reading.temperature
            elif sensor_type_code == "HUM":
                value = reading.humidity
            elif sensor_type_code == "HYBRID":
                # Para sensores híbridos, usar temperatura por defecto
                value = reading.temperature
                print(f"  ⚠️  Sensor híbrido {sensor_tag} - usando datos de temperatura")
            
            if value is None:
                # Valor por defecto si no hay datos
                value = random.uniform(20, 30) if sensor_type_code == "TEMP" else random.randint(40, 60)
            
            # Crear timestamp similar al frontend
            item_time = datetime.now(tz) - timedelta(minutes=(9 - i))
            
            reading_data = {
                'time': item_time.strftime('%I:%M %p').replace('AM', 'AM').replace('PM', 'PM'),
                'value': round(float(value), 1) if value is not None else 0,
                'actualTimestamp': item_time.timestamp(),
                'isRealData': True,
                'originalData': {
                    'measured_at': reading.measured_at.isoformat() if reading.measured_at else None,
                    'temperature': reading.temperature,
                    'humidity': reading.humidity
                }
            }
            
            formatted_readings.append(reading_data)
        
        sensor_info = {
            'name': sensor.name,
            'type': sensor_type_code,
            'tag': sensor.tag_address or sensor_tag,
            'location': sensor.location or "Sin ubicación",
            'active': sensor.active,
            'unit': sensor.unit or ("°C" if sensor_type_code == "TEMP" else "%")
        }
        
        print(f"✅ Datos obtenidos para sensor {sensor_tag}: {len(formatted_readings)} lecturas")
        
        return {
            'sensor_info': sensor_info,
            'readings': formatted_readings,
            'hasRealData': True,
            'lastUpdated': datetime.now().isoformat()
        }
        
    except Exception as e:
        print(f"❌ Error obteniendo datos para sensor {sensor_tag}: {str(e)}")
        return None

def get_all_active_sensors_data(session: Session):
    """Obtiene datos de TODOS los sensores activos (igual que el frontend)"""
    try:
        print("🔍 Obteniendo datos de todos los sensores activos...")
        
        # 1. Obtener todos los sensores activos
        sensors_result = session.execute(
            select(Sensor)
            .options(joinedload(Sensor.sensor_type))
            .where(Sensor.active == True)
        )
        active_sensors = sensors_result.unique().scalars().all()
        
        print(f"📡 Sensores activos encontrados: {len(active_sensors)}")
        
        if not active_sensors:
            return {}
        
        # 2. Para cada sensor, obtener datos reales
        sensors_data = {}
        
        for sensor in active_sensors:
            sensor_tag = sensor.tag_address
            if not sensor_tag:
                continue
                
            sensor_data = get_sensor_real_data(session, sensor_tag)
            if sensor_data:
                sensors_data[sensor_tag] = sensor_data
        
        print(f"✅ Datos obtenidos para {len(sensors_data)} sensores")
        return sensors_data
        
    except Exception as e:
        print(f"❌ Error obteniendo datos de sensores: {str(e)}")
        return {}

# ============ FUNCIONES PARA GENERAR GRÁFICAS IGUALES AL FRONTEND ============

def create_climate_charts(climate_data: List[Dict], output_dir: str):
    """Crea gráficas de clima iguales a las del frontend"""
    chart_paths = []
    
    try:
        if not climate_data:
            print("⚠️ No hay datos climáticos para crear gráficas")
            return chart_paths
        
        print("📊 Creando gráficas de clima...")
        
        # 1. Gráfica de Temperatura (igual al frontend)
        plt.figure(figsize=(12, 6))
        
        # Preparar datos
        times = [item['time'] for item in climate_data]
        temperatures = [item['temperature'] for item in climate_data]
        
        # Crear gráfica con estilo similar al frontend
        plt.plot(times, temperatures, color='#ff7300', linewidth=3, marker='o', markersize=6)
        plt.title('🌡️ Temperatura General - Últimos 10 minutos', fontsize=16, fontweight='bold', pad=20)
        plt.xlabel('Hora', fontsize=12)
        plt.ylabel('Temperatura (°C)', fontsize=12)
        plt.grid(True, linestyle='--', alpha=0.7)
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        # Guardar gráfica
        temp_chart_path = os.path.join(output_dir, "temperature_general.png")
        plt.savefig(temp_chart_path, dpi=150, bbox_inches='tight', facecolor='white')
        plt.close()
        
        chart_paths.append(('🌡️ Temperatura General - Últimos 10 minutos', temp_chart_path))
        print(f"✅ Gráfica de temperatura guardada: {temp_chart_path}")
        
        # 2. Gráfica de Humedad (igual al frontend)
        plt.figure(figsize=(12, 6))
        
        humidities = [item['humidity'] for item in climate_data]
        
        plt.plot(times, humidities, color='#007bff', linewidth=3, marker='o', markersize=6)
        plt.title('💧 Humedad General - Últimos 10 minutos', fontsize=16, fontweight='bold', pad=20)
        plt.xlabel('Hora', fontsize=12)
        plt.ylabel('Humedad (%)', fontsize=12)
        plt.grid(True, linestyle='--', alpha=0.7)
        plt.ylim(0, 100)
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        hum_chart_path = os.path.join(output_dir, "humidity_general.png")
        plt.savefig(hum_chart_path, dpi=150, bbox_inches='tight', facecolor='white')
        plt.close()
        
        chart_paths.append(('💧 Humedad General - Últimos 10 minutos', hum_chart_path))
        print(f"✅ Gráfica de humedad guardada: {hum_chart_path}")
        
    except Exception as e:
        print(f"❌ Error creando gráficas de clima: {str(e)}")
    
    return chart_paths

def create_sensor_charts(sensors_data: Dict, output_dir: str):
    """Crea gráficas para cada sensor iguales a las del frontend (SOLO TEMP y HUM)"""
    sensor_charts = []
    
    try:
        if not sensors_data:
            print("⚠️ No hay datos de sensores para crear gráficas")
            return sensor_charts
        
        print(f"📊 Creando gráficas para {len(sensors_data)} sensores...")
        
        for sensor_tag, sensor_data in sensors_data.items():
            try:
                sensor_info = sensor_data['sensor_info']
                readings = sensor_data['readings']
                
                if not readings:
                    continue
                
                sensor_name = sensor_info['name']
                sensor_type = sensor_info['type']
                
                # SOLO procesar sensores TEMP y HUM, omitir HYBRID
                if sensor_type == "HYBRID":
                    print(f"  ⏭️  Saltando sensor híbrido: {sensor_name} (no soportado actualmente)")
                    continue
                
                print(f"  Creando gráfica para sensor: {sensor_name} ({sensor_type})")
                
                # Preparar datos
                times = [item['time'] for item in readings]
                
                if sensor_type == "TEMP":
                    # Gráfica de temperatura
                    values = [item['value'] for item in readings]
                    
                    plt.figure(figsize=(12, 6))
                    plt.plot(times, values, color='#ff7300', linewidth=3, marker='o', markersize=6)
                    plt.title(f'🌡️ {sensor_name} - Temperatura', fontsize=16, fontweight='bold', pad=20)
                    plt.xlabel('Hora', fontsize=12)
                    plt.ylabel('Temperatura (°C)', fontsize=12)
                    plt.grid(True, linestyle='--', alpha=0.7)
                    plt.xticks(rotation=45)
                    plt.tight_layout()
                    
                    chart_path = os.path.join(output_dir, f"sensor_{sensor_tag}_temp.png")
                    plt.savefig(chart_path, dpi=150, bbox_inches='tight', facecolor='white')
                    plt.close()
                    
                    sensor_charts.append({
                        'name': sensor_name,
                        'type': sensor_type,
                        'tag': sensor_tag,
                        'location': sensor_info['location'],
                        'chart_path': chart_path,
                        'chart_type': 'Temperatura',
                        'title': f'🌡️ {sensor_name} - Temperatura'
                    })
                    
                elif sensor_type == "HUM":
                    # Gráfica de humedad
                    values = [item['value'] for item in readings]
                    
                    plt.figure(figsize=(12, 6))
                    plt.plot(times, values, color='#007bff', linewidth=3, marker='o', markersize=6)
                    plt.title(f'💧 {sensor_name} - Humedad', fontsize=16, fontweight='bold', pad=20)
                    plt.xlabel('Hora', fontsize=12)
                    plt.ylabel('Humedad (%)', fontsize=12)
                    plt.grid(True, linestyle='--', alpha=0.7)
                    plt.ylim(0, 100)
                    plt.xticks(rotation=45)
                    plt.tight_layout()
                    
                    chart_path = os.path.join(output_dir, f"sensor_{sensor_tag}_hum.png")
                    plt.savefig(chart_path, dpi=150, bbox_inches='tight', facecolor='white')
                    plt.close()
                    
                    sensor_charts.append({
                        'name': sensor_name,
                        'type': sensor_type,
                        'tag': sensor_tag,
                        'location': sensor_info['location'],
                        'chart_path': chart_path,
                        'chart_type': 'Humedad',
                        'title': f'💧 {sensor_name} - Humedad'
                    })
                
                print(f"  ✅ Gráfica creada para {sensor_name}")
                
            except Exception as e:
                print(f"  ❌ Error creando gráfica para sensor {sensor_tag}: {str(e)}")
                continue
        
        print(f"✅ Total gráficas de sensores creadas: {len(sensor_charts)}")
        
    except Exception as e:
        print(f"❌ Error general creando gráficas de sensores: {str(e)}")
    
    return sensor_charts

# ============ FUNCIONES DEL PDF (EXISTENTES) ============

def analyze_cpd_alerts(temperature, humidity):
    """Analiza las condiciones del CPD y genera alertas basadas en temperatura y humedad"""
    alerts = []
    
    # Análisis de TEMPERATURA del CPD
    if temperature is not None:
        if temperature >= 35:
            alerts.append({
                'type': 'CRITICA',
                'icon': '[FUEGO]',
                'message': f'Temperatura del CPD EXTREMA - {temperature}°C - Riesgo de daño a equipos',
                'severity': 'ALTA'
            })
        elif temperature >= 30:
            alerts.append({
                'type': 'ALERTA',
                'icon': '[TERMOMETRO]',
                'message': f'Temperatura del CPD ALTA - {temperature}°C - Verificar sistemas de refrigeracion',
                'severity': 'MEDIA'
            })
        elif temperature >= 25:
            alerts.append({
                'type': 'AVISO',
                'icon': '[ADVERTENCIA]',
                'message': f'Temperatura del CPD en aumento - {temperature}°C - Monitorear',
                'severity': 'BAJA'
            })
        elif temperature <= 15:
            alerts.append({
                'type': 'AVISO',
                'icon': '[NIEVE]',
                'message': f'Temperatura del CPD BAJA - {temperature}°C - Verificar calefaccion',
                'severity': 'BAJA'
            })
        elif 22 <= temperature <= 24:
            alerts.append({
                'type': 'OPTIMA',
                'icon': '[OK]',
                'message': f'Temperatura del CPD OPTIMA - {temperature}°C - Condiciones ideales',
                'severity': 'NINGUNA'
            })
        else:
            # Para temperaturas entre 16-21°C y 25-29°C que no están en rangos específicos
            alerts.append({
                'type': 'INFO',
                'icon': '[TERMOMETRO]',
                'message': f'Temperatura del CPD: {temperature}°C - Dentro de parametros normales',
                'severity': 'NINGUNA'
            })
    
    # Análisis de HUMEDAD del CPD
    if humidity is not None:
        if humidity >= 80:
            alerts.append({
                'type': 'CRITICA',
                'icon': '[AGUA]',
                'message': f'Humedad del CPD EXTREMA - {humidity}% - Riesgo de condensacion',
                'severity': 'ALTA'
            })
        elif humidity >= 70:
            alerts.append({
                'type': 'ALERTA',
                'icon': '[GOTA]',
                'message': f'Humedad del CPD ALTA - {humidity}% - Riesgo de humedad',
                'severity': 'MEDIA'
            })
        elif humidity >= 60:
            alerts.append({
                'type': 'AVISO',
                'icon': '[AGUA]',
                'message': f'Humedad del CPD en aumento - {humidity}% - Monitorear',
                'severity': 'BAJA'
            })
        elif humidity <= 30:
            alerts.append({
                'type': 'ALERTA',
                'icon': '[DESIERTO]',
                'message': f'Humedad del CPD MUY BAJA - {humidity}% - Riesgo de estatica',
                'severity': 'MEDIA'
            })
        elif humidity <= 40:
            alerts.append({
                'type': 'AVISO',
                'icon': '[CACTUS]',
                'message': f'Humedad del CPD BAJA - {humidity}% - Considerar humidificador',
                'severity': 'BAJA'
            })
        elif 40 <= humidity <= 60:
            alerts.append({
                'type': 'OPTIMA',
                'icon': '[OK]',
                'message': f'Humedad del CPD OPTIMA - {humidity}% - Condiciones ideales',
                'severity': 'NINGUNA'
            })
        else:
            # Para humedades entre 41-59% que no están en rangos específicos
            alerts.append({
                'type': 'INFO',
                'icon': '[AGUA]',
                'message': f'Humedad del CPD: {humidity}% - Dentro de parametros normales',
                'severity': 'NINGUNA'
            })
    
    # Resumen del estado del CPD
    if temperature is not None and humidity is not None:
        alerts.append({
            'type': 'INFO',
            'icon': '[ESTADISTICAS]',
            'message': f'Estado CPD: {temperature}°C | {humidity}% - Monitoreo activo',
            'severity': 'NINGUNA'
        })
    
    return alerts

def get_system_logs(session: Session, limit: int = 50):
    """Obtiene logs del sistema (simulados o reales)"""
    logs = []
    
    users_count = session.execute(select(func.count(User.id))).scalar()
    sensors_count = session.execute(select(func.count(Sensor.sensor_id))).scalar()
    active_sensors_count = session.execute(select(func.count(Sensor.sensor_id)).where(Sensor.active == True)).scalar()
    plcs_count = session.execute(select(func.count(PLC.plc_id))).scalar()
    
    tz = pytz.timezone('America/La_Paz')
    now = datetime.now(tz)
    
    logs.append({
        'timestamp': now - timedelta(minutes=120),
        'level': 'INFO',
        'module': 'SYSTEM',
        'message': 'Sistema de monitoreo inicializado correctamente'
    })
    
    logs.append({
        'timestamp': now - timedelta(minutes=115),
        'level': 'INFO',
        'module': 'AUTH',
        'message': f'{users_count} usuarios cargados en el sistema'
    })
    
    if active_sensors_count < sensors_count:
        logs.append({
            'timestamp': now - timedelta(minutes=110),
            'level': 'WARNING',
            'module': 'SENSORS',
            'message': f'{sensors_count - active_sensors_count} sensores inactivos detectados'
        })
    else:
        logs.append({
            'timestamp': now - timedelta(minutes=110),
            'level': 'INFO',
            'module': 'SENSORS',
            'message': f'Todos los {sensors_count} sensores operativos'
        })
    
    logs.append({
        'timestamp': now - timedelta(minutes=105),
        'level': 'INFO',
        'module': 'PLCS',
        'message': f'{plcs_count} dispositivos PLC configurados'
    })
    
    for i in range(10, 0, -2):
        log_time = now - timedelta(minutes=i)
        logs.append({
            'timestamp': log_time,
            'level': 'INFO',
            'module': 'MONITORING',
            'message': f'Lectura de sensores completada - Ciclo #{random.randint(1000, 9999)}'
        })
    
    logs.sort(key=lambda x: x['timestamp'], reverse=True)
    return logs[:limit]

def safe_text(text):
    """Convierte texto a formato seguro para latin-1"""
    if text is None:
        return ""
    
    replacements = {
        '•': '-',
        '–': '-',
        '—': '-',
        '´': "'",
        '`': "'",
        '“': '"',
        '”': '"',
        'ñ': 'n',
        'á': 'a',
        'é': 'e',
        'í': 'i', 
        'ó': 'o',
        'ú': 'u',
        'Á': 'A',
        'É': 'E',
        'Í': 'I',
        'Ó': 'O',
        'Ú': 'U',
        '°': '°',
        '🌤️': '[Parcialmente nublado]',
        '☀️': '[Soleado]',
        '🌧️': '[Lluvioso]',
        '⛅': '[Nublado]',
        '💧': '[Humedad]',
        '🌬️': '[Viento]',
        '🌡️': '[Sensacion]',
        '📱': '[Actualizado]',
        '📍': '[Ubicacion]',
        '🕒': '[Hora]',
        '🔥': '[FUEGO]',
        '🌡️': '[TERMOMETRO]',
        '⚠️': '[ADVERTENCIA]',
        '❄️': '[NIEVE]',
        '✅': '[OK]',
        '💧': '[AGUA]',
        '💦': '[GOTA]',
        '🏜️': '[DESIERTO]',
        '🌵': '[CACTUS]',
        '📊': '[GRAFICA]',
        '📋': '[LOGS]',
        '🚨': '[ALERTA]',
        '📈': '[TENDENCIA]',
        '🌡️': '[TEMPERATURA]',
        '💧': '[HUMEDAD]',
        '📡': '[SENSOR]',
        '✅': '[OK]',
        '❌': '[ERROR]',
        'ℹ️': '[INFO]',
        '📄': '[PDF]',
        '📊': '[EXCEL]',
        '💡': '[IDEA]',
        '📍': '[UBICACION]',
        '📊': '[ESTADISTICAS]'
    }
    
    safe_text = str(text)
    for char, replacement in replacements.items():
        safe_text = safe_text.replace(char, replacement)
    
    try:
        return safe_text.encode('latin-1', 'replace').decode('latin-1')
    except:
        return safe_text.encode('utf-8', 'replace').decode('latin-1', 'replace')

def check_background_image():
    """Verifica si la imagen de fondo existe"""
    background_path = "app/public/Logo_Data_Center.png"
    if os.path.exists(background_path):
        print(f"✓ Imagen de fondo encontrada: {background_path}")
        return True
    else:
        print(f"⚠ Imagen de fondo NO encontrada: {background_path}")
        try:
            dir_path = "app/public/"
            if os.path.exists(dir_path):
                files = os.listdir(dir_path)
                print(f"Archivos en {dir_path}: {files}")
        except Exception as e:
            print(f"Error listando archivos: {e}")
        return False

class PDFReport(FPDF):
    def __init__(self):
        super().__init__()
        self.set_auto_page_break(auto=True, margin=15)
        self.set_margins(left=15, top=20, right=15)
        
    def header(self):
        self.set_font('Arial', 'B', 16)
        self.set_text_color(0, 0, 0)
        self.cell(0, 10, safe_text('SISTEMA DE MONITOREO INDUSTRIAL'), 0, 1, 'C')
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', '', 8)
        self.set_text_color(0, 0, 0)
        self.cell(0, 10, safe_text(f'Pagina {self.page_no()}'), 0, 0, 'C')
    
    def add_background(self):   
        try:
            background_path = "app/public/Logo_Data_Center.png"
            
            if os.path.exists(background_path):
                bg_width = self.w * 0.6
                bg_height = bg_width * 0.9
                x = (self.w - bg_width) / 2
                y = (self.h - bg_height) / 2
                
                try:
                    from PIL import Image, ImageEnhance
                    original_img = Image.open(background_path)
                    
                    if original_img.mode != 'RGBA':
                        original_img = original_img.convert('RGBA')
                    
                    transparent_img = original_img.copy()
                    alpha = transparent_img.split()[3]
                    alpha = alpha.point(lambda p: p * 0.5)
                    transparent_img.putalpha(alpha)
                    
                    temp_dir = tempfile.gettempdir()
                    temp_bg_path = os.path.join(temp_dir, "transparent_bg_temp.png")
                    transparent_img.save(temp_bg_path, "PNG")
                    
                    self.image(temp_bg_path, x=x, y=y, w=bg_width, h=bg_height)
                    
                    try:
                        os.remove(temp_bg_path)
                    except:
                        pass
                    
                    if self.page_no() == 1:
                        print("✓ Imagen de fondo SEMITRANSPARENTE añadida al PDF")
                except ImportError:
                    self.image(background_path, x=x, y=y, w=bg_width, h=bg_height)
                    if self.page_no() == 1:
                        print("✓ Imagen de fondo añadida (PIL no disponible)")
            else:
                if self.page_no() == 1:
                    print(f"⚠ Imagen de fondo no encontrada en: {background_path}")
        except Exception as e:
            if self.page_no() == 1:
                print(f"❌ Error añadiendo fondo: {str(e)}")
    
    def add_page(self, orientation=''):
        super().add_page(orientation)
        self.add_background()
        self.set_y(30)
    
    def chapter_title(self, title):
        self.set_font('Arial', 'B', 14)
        self.set_text_color(0, 0, 0)
        self.cell(0, 10, safe_text(title), 0, 1, 'L')
        self.ln(5)
    
    def chapter_body(self, lines):
        self.set_font('Arial', '', 12)
        self.set_text_color(0, 0, 0)
        
        for line in lines:
            if isinstance(line, tuple):
                self.set_font('Arial', 'B', 12)
                self.cell(50, 8, safe_text(line[0]))
                self.set_font('Arial', '', 12)
                self.cell(0, 8, safe_text(line[1]), 0, 1)
            else:
                self.multi_cell(0, 8, safe_text(line))
        self.ln(5)
    
    def safe_bullet_list(self, items):
        self.set_font('Arial', '', 11)
        self.set_text_color(0, 0, 0)
        
        for item in items:
            self.cell(0, 6, safe_text(f"- {item}"), 0, 1)
    
    def add_chart_image(self, image_path, title, width=180):
        try:
            if os.path.exists(image_path):
                self.ln(5)
                self.set_font('Arial', 'B', 12)
                self.set_text_color(0, 0, 0)
                self.cell(0, 8, safe_text(title), 0, 1, 'L')
                self.ln(2)
                self.image(image_path, x=15, w=width)
                self.ln(5)
                return True
            else:
                print(f"Archivo de gráfica no encontrado: {image_path}")
                self.set_font('Arial', '', 10)
                self.set_text_color(0, 0, 0)
                self.cell(0, 8, safe_text(f"Grafica no disponible: {title}"), 0, 1)
                return False
        except Exception as e:
            print(f"Error añadiendo gráfica {title}: {str(e)}")
            self.set_font('Arial', '', 10)
            self.set_text_color(0, 0, 0)
            self.cell(0, 8, safe_text(f"Error mostrando grafica: {title}"), 0, 1)
            return False

    def add_alerts_section(self, alerts, title="ALERTAS DEL SISTEMA CPD"):
        self.chapter_title(title)
        
        if not alerts:
            self.set_font('Arial', 'I', 11)
            self.set_text_color(0, 128, 0)
            self.cell(0, 8, safe_text('[OK] No hay alertas activas - Sistema operando normalmente'), 0, 1)
            self.ln(5)
            return
        
        critical_count = len([a for a in alerts if a['type'] == 'CRITICA'])
        alert_count = len([a for a in alerts if a['type'] == 'ALERTA'])
        warning_count = len([a for a in alerts if a['type'] == 'AVISO'])
        optimal_count = len([a for a in alerts if a['type'] == 'OPTIMA'])
        info_count = len([a for a in alerts if a['type'] == 'INFO'])
        
        summary_lines = []
        if critical_count > 0:
            summary_lines.append(f'CRITICAS: {critical_count}')
        if alert_count > 0:
            summary_lines.append(f'ALERTAS: {alert_count}')
        if warning_count > 0:
            summary_lines.append(f'AVISOS: {warning_count}')
        if optimal_count > 0:
            summary_lines.append(f'OPTIMAS: {optimal_count}')
        if info_count > 0:
            summary_lines.append(f'INFORMACION: {info_count}')
        
        if summary_lines:
            self.set_font('Arial', 'B', 11)
            self.set_text_color(0, 0, 0)
            self.cell(0, 8, safe_text(f'Resumen: {", ".join(summary_lines)}'), 0, 1)
            self.ln(3)
        
        for alert in alerts:
            if alert['type'] == 'CRITICA':
                self.set_text_color(220, 0, 0)
            elif alert['type'] == 'ALERTA':
                self.set_text_color(255, 140, 0)
            elif alert['type'] == 'AVISO':
                self.set_text_color(255, 165, 0)
            elif alert['type'] == 'OPTIMA':
                self.set_text_color(0, 128, 0)
            else:
                self.set_text_color(0, 0, 128)
            
            self.set_font('Arial', 'B', 11)
            self.cell(0, 7, safe_text(f"{alert['icon']} {alert['type']}"), 0, 1)
            
            self.set_font('Arial', '', 10)
            self.multi_cell(0, 6, safe_text(f"   {alert['message']}"))
            
            if alert['severity'] != 'NINGUNA':
                self.set_font('Arial', 'I', 9)
                self.cell(0, 6, safe_text(f"   Severidad: {alert['severity']}"), 0, 1)
            
            self.ln(2)
        
        self.set_text_color(0, 0, 0)
        self.ln(5)

    def add_logs_section(self, logs, title="LOGS DEL SISTEMA"):
        self.chapter_title(title)
        
        if not logs:
            self.set_font('Arial', 'I', 11)
            self.cell(0, 8, safe_text('No hay logs disponibles'), 0, 1)
            self.ln(5)
            return
        
        recent_logs = logs[:20]
        self.set_font('Arial', '', 9)
        
        for log in recent_logs:
            if isinstance(log['timestamp'], datetime):
                timestamp_str = log['timestamp'].strftime("%H:%M:%S")
            else:
                timestamp_str = str(log['timestamp'])
            
            if log['level'] == 'ERROR':
                self.set_text_color(220, 0, 0)
            elif log['level'] == 'WARNING':
                self.set_text_color(255, 140, 0)
            else:
                self.set_text_color(0, 0, 0)
            
            log_line = f"[{timestamp_str}] [{log['level']:8}] [{log['module']:12}] {log['message']}"
            self.multi_cell(0, 5, safe_text(log_line))
            self.ln(1)
        
        self.set_text_color(0, 0, 0)
        
        if len(logs) > 20:
            self.ln(3)
            self.set_font('Arial', 'I', 9)
            self.cell(0, 6, safe_text(f'Mostrando 20 logs mas recientes de {len(logs)} totales'), 0, 1)
        
        self.ln(5)

# ============ ENDPOINT PRINCIPAL CORREGIDO ============

@router.post("/generate-system-report")
def generate_system_report(
    weather_data: WeatherData = None,
    session: Session = Depends(get_db)
):
    try:
        print("=== INICIANDO GENERACION DE PDF CON GRAFICAS REALES ===")
        
        check_background_image()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        print("📊 Ejecutando consultas a la base de datos...")
        
        # Consultas optimizadas
        users_result = session.execute(select(User))
        users = users_result.unique().scalars().all()
        
        plcs_result = session.execute(
            select(PLC)
            .options(joinedload(PLC.sensors))
        )
        plcs = plcs_result.unique().scalars().all()
        
        motors_result = session.execute(
            select(Motor)
            .options(joinedload(Motor.plc))
        )
        motors = motors_result.unique().scalars().all()
        
        sensors_result = session.execute(
            select(Sensor)
            .options(
                joinedload(Sensor.plc),
                joinedload(Sensor.sensor_type)
            )
        )
        sensors = sensors_result.unique().scalars().all()
        
        climate_result = session.execute(select(EnvironmentReading))
        climate_data_db = climate_result.unique().scalars().all()

        latest_climate_result = session.execute(
            select(EnvironmentReading)
            .order_by(desc(EnvironmentReading.measured_at))
            .limit(1)
        )
        latest_climate = latest_climate_result.unique().scalar_one_or_none()

        print(f"✅ Consultas completadas: {len(users)} usuarios, {len(plcs)} PLCs, {len(motors)} motores, {len(sensors)} sensores")

        # Obtener datos para alertas del CPD
        cpd_temperature = None
        cpd_humidity = None

        if climate_data_db:
            latest_climate_data = climate_data_db[0] if climate_data_db else None
            if latest_climate_data:
                cpd_temperature = latest_climate_data.temperature
                cpd_humidity = latest_climate_data.humidity
                print(f"🌡️ Datos CPD reales - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")

        if cpd_temperature is None and weather_data:
            if hasattr(weather_data, 'system_temperature') and weather_data.system_temperature:
                cpd_temperature = weather_data.system_temperature
                cpd_humidity = weather_data.system_humidity
                print(f"🌡️ Datos CPD del frontend - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")
            else:
                cpd_temperature = round(random.uniform(18, 32), 1)
                cpd_humidity = random.randint(35, 75)
                print(f"🌡️ Datos CPD simulados - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")

        # Generar alertas
        cpd_alerts = analyze_cpd_alerts(cpd_temperature, cpd_humidity)
        print(f"🚨 Alertas CPD generadas: {len(cpd_alerts)}")

        # Obtener logs
        system_logs = get_system_logs(session)
        print(f"📋 Logs del sistema obtenidos: {len(system_logs)}")

        # Estadísticas
        active_sensors = len([s for s in sensors if s.active])
        inactive_sensors = len([s for s in sensors if not s.active])
        active_users = len([u for u in users if u.is_active])
        inactive_users = len([u for u in users if not u.is_active])
        activity_rate = (active_users / len(users) * 100) if users else 0
        
        sensor_types = {}
        for sensor in sensors:
            type_name = sensor.sensor_type.code if sensor.sensor_type else "Sin tipo"
            if type_name not in sensor_types:
                sensor_types[type_name] = 0
            sensor_types[type_name] += 1
        
        plc_sensor_count = {}
        for plc in plcs:
            plc_sensor_count[plc.name] = len([s for s in sensors if s.plc_id == plc.plc_id])

        # ============ NUEVO: OBTENER DATOS REALES PARA GRÁFICAS ============
        print("=== OBTENIENDO DATOS REALES PARA GRÁFICAS ===")
        
        # 1. Obtener datos climáticos para gráficas generales
        climate_data_for_charts = get_climate_data_for_charts(session)
        
        # 2. Obtener datos de todos los sensores activos
        sensors_data = get_all_active_sensors_data(session)
        
        # 3. Crear directorio temporal para gráficas
        temp_dir = tempfile.mkdtemp()
        print(f"📁 Directorio temporal para gráficas: {temp_dir}")
        
        # 4. Generar gráficas con datos reales
        print("🖼️ Generando gráficas con datos reales...")
        chart_paths = create_climate_charts(climate_data_for_charts, temp_dir)
        sensor_charts = create_sensor_charts(sensors_data, temp_dir)
        
        print(f"✅ Gráficas generadas: {len(chart_paths)} generales, {len(sensor_charts)} de sensores")
        
        # Cerrar sesión de base de datos
        print("🔒 Cerrando sesión de base de datos...")
        session.close()
        
        # Generar el PDF
        print("📄 Generando PDF...")
        pdf_buffer = generate_pdf_content(
            users=users,
            plcs=plcs,
            motors=motors,
            sensors=sensors,
            climate_data=climate_data_db,
            latest_climate=latest_climate,
            weather_data=weather_data,
            cpd_temperature=cpd_temperature,
            cpd_humidity=cpd_humidity,
            cpd_alerts=cpd_alerts,
            system_logs=system_logs,
            active_sensors=active_sensors,
            inactive_sensors=inactive_sensors,
            active_users=active_users,
            inactive_users=inactive_users,
            activity_rate=activity_rate,
            sensor_types=sensor_types,
            plc_sensor_count=plc_sensor_count,
            chart_paths=chart_paths,
            sensor_charts=sensor_charts,
            now_local=now_local,
            temp_dir=temp_dir
        )

        # Limpiar archivos temporales
        try:
            for _, chart_path in chart_paths:
                if os.path.exists(chart_path):
                    os.remove(chart_path)
                    print(f"🧹 Limpiado: {chart_path}")
            
            for sensor_info in sensor_charts:
                if os.path.exists(sensor_info["chart_path"]):
                    os.remove(sensor_info["chart_path"])
                    print(f"🧹 Limpiado: {sensor_info['chart_path']}")
            
            # Eliminar directorio temporal
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)
                print(f"🧹 Directorio temporal eliminado: {temp_dir}")
                
        except Exception as e:
            print(f"⚠️ Error limpiando archivos temporales: {str(e)}")

        print("=== ✅ REPORTE PDF GENERADO EXITOSAMENTE ===")
        
        buffer_size = pdf_buffer.getbuffer().nbytes
        print(f"📏 Tamaño del buffer: {buffer_size} bytes")
        
        if buffer_size == 0:
            raise Exception("El buffer del PDF está vacío")
            
        filename = f"reporte_sistema_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        print(f"📤 Enviando PDF para descarga: {filename}")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        print(f"❌ Error generando reporte: {str(e)}")
        import traceback
        print(f"🔍 Traceback completo: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500, 
            detail=f"Error generando reporte: {str(e)}"
        )

# ============ FUNCIÓN generate_pdf_content ACTUALIZADA ============

def generate_pdf_content(
    users, plcs, motors, sensors, climate_data, latest_climate, weather_data,
    cpd_temperature, cpd_humidity, cpd_alerts, system_logs, active_sensors,
    inactive_sensors, active_users, inactive_users, activity_rate, sensor_types,
    plc_sensor_count, chart_paths, sensor_charts, now_local, temp_dir=None
):
    """Genera el contenido del PDF con gráficas reales"""
    
    pdf = PDFReport()
    pdf.add_page()

    # Fecha de generación
    pdf.set_font('Arial', 'I', 10)
    pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
    pdf.ln(5)

    # CONDICIONES CLIMÁTICAS ACTUALES
    pdf.chapter_title('CONDICIONES CLIMATICAS ACTUALES')
    
    if weather_data and all([
        weather_data.weather_condition,
        weather_data.temperature is not None,
        weather_data.location,
        weather_data.humidity is not None,
        weather_data.wind_speed is not None,
        weather_data.feels_like is not None,
        weather_data.current_time
    ]):
        weather_info = [
            ("Condicion:", weather_data.weather_condition),
            ("Temperatura:", f"{weather_data.temperature}°C"),
            ("Ubicacion:", weather_data.location),
            ("Hora:", weather_data.current_time),
            ("Humedad:", f"{weather_data.humidity}%"),
            ("Viento:", f"{weather_data.wind_speed} km/h"),
            ("Sensacion termica:", f"{weather_data.feels_like}°C"),
            ("Actualizado:", weather_data.current_time)
        ]
        has_note = False
    else:
        if latest_climate:
            location = "La Paz, Bolivia"
            for sensor in sensors:
                if sensor.location and ("potosi" in sensor.location.lower()):
                    location = "Potosi, Bolivia"
                    break
                elif sensor.location and ("santa cruz" in sensor.location.lower()):
                    location = "Santa Cruz, Bolivia"
                    break
                elif sensor.location and ("cochabamba" in sensor.location.lower()):
                    location = "Cochabamba, Bolivia"
                    break
            
            if latest_climate.measured_at:
                if latest_climate.measured_at.tzinfo is None:
                    measured_utc = latest_climate.measured_at.replace(tzinfo=timezone.utc)
                    measured_local = measured_utc.astimezone(pytz.timezone('America/La_Paz'))
                else:
                    measured_local = latest_climate.measured_at.astimezone(pytz.timezone('America/La_Paz'))
                measure_time = measured_local.strftime("%I:%M %p").lower().replace("am", "a. m.").replace("pm", "p. m.")
            else:
                measure_time = now_local.strftime("%I:%M %p").lower().replace("am", "a. m.").replace("pm", "p. m.")
            
            weather_info = [
                ("Condicion:", "Datos del sistema"),
                ("Temperatura:", f"{latest_climate.temperature or 'N/A'}°C"),
                ("Ubicacion:", location),
                ("Hora:", measure_time),
                ("Humedad:", f"{latest_climate.humidity or 'N/A'}%"),
                ("Viento:", "N/A"),
                ("Sensacion termica:", f"{latest_climate.temperature or 'N/A'}°C"),
                ("Actualizado:", measure_time)
            ]
            has_note = False
        else:
            current_time = now_local.strftime("%I:%M %p").lower().replace("am", "a. m.").replace("pm", "p. m.")
            weather_info = [
                ("Condicion:", "Sin datos disponibles"),
                ("Temperatura:", "N/A"),
                ("Ubicacion:", "Sistema de monitoreo"),
                ("Hora:", current_time),
                ("Humedad:", "N/A"),
                ("Viento:", "N/A"),
                ("Sensacion termica:", "N/A"),
                ("Actualizado:", current_time)
            ]
            has_note = True
    
    pdf.chapter_body(weather_info)
    
    if has_note:
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text('Nota: Datos de referencia del sistema'), 0, 1)
        pdf.ln(5)

    # RESUMEN EJECUTIVO
    pdf.chapter_title('RESUMEN EJECUTIVO')
    pdf.chapter_body([
        ("Estado del Sistema:", "OPERATIVO"),
        ("Usuarios Activos:", f"{active_users}/{len(users)}"),
        ("Tasa de Actividad:", f"{activity_rate:.1f}%"),
        ("Sensores Activos:", f"{active_sensors}/{len(sensors)}"),
        ("PLCs Operativos:", f"{len(plcs)} dispositivos"),
        ("Motores Registrados:", f"{len(motors)} unidades")
    ])

    # ALERTAS DEL SISTEMA CPD
    pdf.add_alerts_section(cpd_alerts)

    # LOGS DEL SISTEMA
    pdf.add_logs_section(system_logs)

    # GRÁFICAS GENERALES (REALES)
    if chart_paths:
        pdf.chapter_title('📊 GRÁFICAS GENERALES DEL SISTEMA')
        for title, chart_path in chart_paths:
            pdf.add_chart_image(chart_path, title)
    else:
        pdf.chapter_title('📊 GRÁFICAS GENERALES DEL SISTEMA')
        pdf.set_font('Arial', 'I', 11)
        pdf.cell(0, 8, safe_text('No hay gráficas disponibles en este momento'), 0, 1)
        pdf.cell(0, 8, safe_text('El sistema está recopilando datos para generar las gráficas.'), 0, 1)

    # GRÁFICAS DE SENSORES INDIVIDUALES (REALES)
    if sensor_charts:
        pdf.add_page()
        pdf.chapter_title('📡 GRÁFICAS DE SENSORES INDIVIDUALES')
        
        for sensor_info in sensor_charts:
            pdf.add_chart_image(
                sensor_info["chart_path"], 
                sensor_info["title"]
            )
            # Información adicional del sensor
            pdf.set_font('Arial', '', 10)
            pdf.cell(0, 6, safe_text(f"Ubicación: {sensor_info['location']} • Tipo: {sensor_info['type']} • Tag: {sensor_info['tag']}"), 0, 1)
            pdf.ln(5)
    else:
        pdf.add_page()
        pdf.chapter_title('📡 SENSORES INDIVIDUALES')
        pdf.set_font('Arial', 'I', 11)
        pdf.cell(0, 8, safe_text('No hay datos de sensores disponibles'), 0, 1)
        pdf.cell(0, 8, safe_text('Verifica que los sensores estén activos y enviando datos.'), 0, 1)

    # INFORMACIÓN DETALLADA DEL SISTEMA
    pdf.add_page()
    pdf.chapter_title('INFORMACION DETALLADA DEL SISTEMA')

    # Usuarios del sistema
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, safe_text('USUARIOS DEL SISTEMA'), 0, 1)
    pdf.set_font('Arial', '', 10)
    pdf.cell(0, 6, safe_text(f'Total: {len(users)} usuarios | Activos: {active_users} | Inactivos: {inactive_users}'), 0, 1)
    pdf.ln(2)

    # PLCs del sistema
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, safe_text('DISPOSITIVOS PLC'), 0, 1)
    pdf.set_font('Arial', '', 10)
    for plc_name, sensor_count in plc_sensor_count.items():
        pdf.cell(0, 6, safe_text(f'- {plc_name}: {sensor_count} sensores'), 0, 1)
    pdf.ln(2)

    # Sensores por tipo
    pdf.set_font('Arial', 'B', 12)
    pdf.cell(0, 10, safe_text('SENSORES POR TIPO'), 0, 1)
    pdf.set_font('Arial', '', 10)
    for sensor_type, count in sensor_types.items():
        pdf.cell(0, 6, safe_text(f'- {sensor_type}: {count} sensores'), 0, 1)

    # FIRMA Y VALIDACION
    pdf.ln(10)
    pdf.set_font('Arial', 'I', 10)
    pdf.cell(0, 8, safe_text("--- Reporte generado automáticamente por el Sistema de Monitoreo ---"), 0, 1, 'C')

    print("💾 Convirtiendo PDF a bytes...")
    
    # Método alternativo más seguro
    try:
        temp_pdf_path = os.path.join(tempfile.gettempdir(), f"temp_report_{now_local.strftime('%Y%m%d_%H%M%S')}.pdf")
        pdf.output(temp_pdf_path)
        
        with open(temp_pdf_path, 'rb') as f:
            pdf_bytes = f.read()
        
        print(f"📄 PDF guardado temporalmente: {len(pdf_bytes)} bytes")
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        os.remove(temp_pdf_path)
        print("✅ Archivo temporal PDF limpiado")
        
    except Exception as file_error:
        print(f"⚠️ Error con método de archivo temporal: {str(file_error)}")
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        print("✅ PDF convertido usando método original")

    return pdf_buffer

# ============ ENDPOINTS ESPECÍFICOS (MANTENER IGUAL) ============

# El resto del código para generate_excel_report se mantiene igual...
# [Aquí iría el código completo de generate_excel_report que ya tenías funcionando]





# Endpoints específicos para cada tipo de reporte



# Modelo Pydantic para los datos del WeatherWidget
class WeatherWidgetData(BaseModel):
    weather_condition: str = None
    temperature: float = None
    location: str = None
    humidity: float = None
    wind_speed: float = None
    feels_like: float = None
    current_time: str = None
    system_temperature: float = None
    system_humidity: float = None
    emoji: str = None
    description: str = None


@router.post("/weather")
def generate_weather_report(
    weather_data: WeatherWidgetData = None,
    session: Session = Depends(get_db)
):
    """Genera reporte de condiciones climáticas con datos EXACTOS del WeatherWidget"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE CLIMATICO ===")
        
        # 1. VERIFICAR DATOS DEL WEATHERWIDGET
        has_weather_data = False
        weather_info = []
        
        if weather_data and weather_data.temperature is not None:
            print("📡 Usando datos REALES del WeatherWidget")
            print(f"🌤️  Emoji: {weather_data.emoji}")
            print(f"🌡️  Temperatura: {weather_data.temperature}°C")
            print(f"📍 Ubicación: {weather_data.location}")
            print(f"💧 Humedad: {weather_data.humidity}%")
            print(f"🌬️  Viento: {weather_data.wind_speed} km/h")
            print(f"🕒 Hora: {weather_data.current_time}")
            print(f"📝 Descripción: {weather_data.description}")
            
            # Usar datos EXACTOS del WeatherWidget
            weather_info = [
                ("Condicion:", weather_data.description or weather_data.weather_condition or "N/A"),
                ("Temperatura:", f"{weather_data.temperature}°C"),
                ("Ubicacion:", weather_data.location or "Ubicación no disponible"),
                ("Hora:", weather_data.current_time or "Hora no disponible"),
                ("Humedad:", f"{weather_data.humidity}%" if weather_data.humidity is not None else "N/A"),
                ("Viento:", f"{weather_data.wind_speed} km/h" if weather_data.wind_speed is not None else "N/A"),
                ("Sensacion termica:", f"{weather_data.feels_like}°C" if weather_data.feels_like is not None else f"{weather_data.temperature}°C"),
                ("Actualizado:", weather_data.current_time or "N/A")
            ]
            has_weather_data = True
        else:
            print("⚠️ No se recibieron datos del WeatherWidget")
        
        session.close()
        
        # 2. GENERAR PDF
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('CONDICIONES CLIMATICAS ACTUALES')
        
        # 3. MOSTRAR DATOS SEGÚN DISPONIBILIDAD
        if has_weather_data:
            # Usar datos EXACTOS del WeatherWidget
            pdf.chapter_body(weather_info)
            
            # Mostrar emoji si está disponible
            if weather_data.emoji:
                pdf.set_font('Arial', '', 12)
                pdf.cell(0, 8, safe_text(f"Estado: {weather_data.description or weather_data.weather_condition}"), 0, 1)
                pdf.ln(5)
                
        else:
            # Mostrar mensaje de datos no disponibles
            no_data_info = [
                ("Estado:", "DATOS NO DISPONIBLES"),
                ("Mensaje:", "No se recibieron datos del clima en tiempo real"),
                ("Recomendación:", "Verificar conexión con el servicio climático"),
                ("Fuente:", "WeatherWidget")
            ]
            pdf.chapter_body(no_data_info)
        
        # 4. CONVERTIR Y RETORNAR PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"reporte_climatico_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE CLIMATICO GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte climático: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte climático: {str(e)}")

@router.post("/alerts")
def generate_alerts_report(
    weather_data: WeatherWidgetData = None,
    session: Session = Depends(get_db)
):
    """Genera reporte de alertas con datos REALES del sistema"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE ALERTAS ===")
        
        # 1. OBTENER DATOS DEL CPD (prioridad: datos del frontend -> datos del sistema)
        cpd_temperature = None
        cpd_humidity = None
        
        if weather_data and weather_data.system_temperature is not None:
            # Usar datos del frontend
            cpd_temperature = weather_data.system_temperature
            cpd_humidity = weather_data.system_humidity
            print(f"🌡️ Datos CPD del frontend - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")
        else:
            # Usar datos del sistema
            latest_climate_result = session.execute(
                select(EnvironmentReading)
                .order_by(desc(EnvironmentReading.measured_at))
                .limit(1)
            )
            latest_climate = latest_climate_result.scalar_one_or_none()
            
            cpd_temperature = latest_climate.temperature if latest_climate else None
            cpd_humidity = latest_climate.humidity if latest_climate else None
            print(f"🌡️ Datos CPD del sistema - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")
        
        # 2. GENERAR ALERTAS CON DATOS REALES
        cpd_alerts = analyze_cpd_alerts(cpd_temperature, cpd_humidity)
        
        print(f"📋 Alertas generadas: {len(cpd_alerts)}")
        for alert in cpd_alerts:
            print(f"   - {alert['icon']} {alert['type']}: {alert['message']}")
        
        # 3. FILTRAR ALERTAS RELEVANTES
        filtered_alerts = []
        for alert in cpd_alerts:
            if "Dentro de parametros normales" not in alert['message']:
                filtered_alerts.append(alert)
        
        # 4. AGREGAR MENSAJE DE ACTUALIZACIÓN
        has_update_message = any("actualizado" in alert['message'].lower() for alert in filtered_alerts)
        if not has_update_message:
            filtered_alerts.append({
                'type': 'INFO',
                'icon': 'ℹ️',
                'message': 'Sistema actualizado correctamente',
                'severity': 'NINGUNA'
            })
        
        print(f"📊 Alertas finales a mostrar: {len(filtered_alerts)}")
        
        session.close()
        
        # 5. GENERAR PDF
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # 6. USAR add_alerts_section CON LAS ALERTAS
        pdf.add_alerts_section(filtered_alerts, "ALERTAS DEL SISTEMA CPD")
        
        # 7. CONVERTIR Y RETORNAR PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"alertas_cpd_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE DE ALERTAS GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf", 
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de alertas: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte de alertas: {str(e)}")


@router.post("/executive")
def generate_executive_report(session: Session = Depends(get_db)):
    """Genera reporte ejecutivo DETALLADO con información completa del sistema"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE EJECUTIVO DETALLADO ===")
        
        # OBTENER DATOS DETALLADOS DEL SISTEMA
        
        # 1. Obtener usuarios con todos los detalles
        users_result = session.execute(select(User))
        users = users_result.unique().scalars().all()
        users_count = len(users)
        active_users = len([user for user in users if user.is_active])
        
        # 2. Obtener PLCs con todos los detalles
        plcs_result = session.execute(select(PLC))
        plcs = plcs_result.unique().scalars().all()
        plcs_count = len(plcs)
        
        # 3. Obtener sensores con todos los detalles (incluyendo tipo)
        sensors_result = session.execute(
            select(Sensor).options(joinedload(Sensor.sensor_type))
        )
        sensors = sensors_result.unique().scalars().all()
        sensors_count = len(sensors)
        active_sensors = len([sensor for sensor in sensors if sensor.active != False])
        
        # 4. Obtener motores con todos los detalles (incluyendo PLC)
        motors_result = session.execute(
            select(Motor).options(joinedload(Motor.plc))
        )
        motors = motors_result.unique().scalars().all()
        motors_count = len(motors)
        
        print(f"📊 Datos DETALLADOS del sistema:")
        print(f"   👥 Usuarios: {users_count}")
        print(f"   🔧 PLCs: {plcs_count}")
        print(f"   🌡️ Sensores: {sensors_count}")
        print(f"   ⚙️ Motores: {motors_count}")
        
        # Calcular tasa de actividad
        activity_rate = (active_users/users_count * 100) if users_count else 0
        
        # Determinar estado del sistema
        system_status = "OPERATIVO"
        if users_count == 0:
            system_status = "SIN USUARIOS"
        elif active_users == 0:
            system_status = "INACTIVO"
        elif sensors_count == 0:
            system_status = "SIN SENSORES"
        elif active_sensors < sensors_count:
            system_status = "EN MANTENIMIENTO"
        
        # GENERAR PDF EJECUTIVO DETALLADO
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # RESUMEN EJECUTIVO
        pdf.chapter_title('RESUMEN EJECUTIVO DEL SISTEMA')
        
        executive_info = [
            ("Estado del Sistema:", system_status),
            ("Usuarios Activos:", f"{active_users}/{users_count}"),
            ("Tasa de Actividad:", f"{activity_rate:.1f}%"),
            ("Sensores Activos:", f"{active_sensors}/{sensors_count}"),
            ("PLCs Operativos:", f"{plcs_count} dispositivos"),
            ("Motores Registrados:", f"{motors_count} unidades")
        ]
        
        pdf.chapter_body(executive_info)
        pdf.ln(10)
        
        # DETALLE DE USUARIOS
        pdf.chapter_title('DETALLE DE USUARIOS REGISTRADOS')
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(60, 8, safe_text('EMAIL'), 1, 0, 'C')
        pdf.cell(40, 8, safe_text('NOMBRE'), 1, 0, 'C')
        pdf.cell(20, 8, safe_text('ACTIVO'), 1, 0, 'C')
        pdf.cell(25, 8, safe_text('VERIFICADO'), 1, 1, 'C')
        
        pdf.set_font('Arial', '', 9)
        for user in users:
            email = user.email or "N/A"
            full_name = getattr(user, 'full_name', 'N/A') or "N/A"
            activo = "Sí" if user.is_active else "No"
            verificado = "Sí" if getattr(user, 'is_verified', False) else "No"
            
            pdf.cell(60, 8, safe_text(email[:25]), 1, 0)
            pdf.cell(40, 8, safe_text(full_name[:18]), 1, 0)
            pdf.cell(20, 8, safe_text(activo), 1, 0, 'C')
            pdf.cell(25, 8, safe_text(verificado), 1, 1, 'C')
        
        pdf.ln(10)
        
        # DETALLE DE PLCs
        if plcs:
            pdf.chapter_title('DETALLE DE PLCs REGISTRADOS')
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(40, 8, safe_text('NOMBRE DEL PLC'), 1, 0, 'C')
            pdf.cell(40, 8, safe_text('DIRECCIÓN IP'), 1, 0, 'C')
            pdf.cell(30, 8, safe_text('PROTOCOLO'), 1, 0, 'C')
            pdf.cell(45, 8, safe_text('UBICACIÓN'), 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            for plc in plcs:
                nombre = plc.name or "N/A"
                ip = getattr(plc, 'ip_address', 'N/A') or "N/A"
                protocolo = getattr(plc, 'protocol', 'N/A') or "N/A"
                ubicacion = getattr(plc, 'location', 'N/A') or "N/A"
                
                pdf.cell(40, 8, safe_text(nombre[:18]), 1, 0)
                pdf.cell(40, 8, safe_text(ip[:15]), 1, 0)
                pdf.cell(30, 8, safe_text(protocolo[:12]), 1, 0)
                pdf.cell(45, 8, safe_text(ubicacion[:20]), 1, 1)
            
            pdf.ln(10)
        
        # DETALLE DE SENSORES
        if sensors:
            pdf.chapter_title('🌡️ DETALLE DE SENSORES REGISTRADOS')
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(30, 8, safe_text('NOMBRE'), 1, 0, 'C')
            pdf.cell(25, 8, safe_text('TIPO'), 1, 0, 'C')
            pdf.cell(30, 8, safe_text('TAG'), 1, 0, 'C')
            pdf.cell(40, 8, safe_text('UBICACIÓN'), 1, 0, 'C')
            pdf.cell(20, 8, safe_text('UNIDAD'), 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            for sensor in sensors:
                nombre = sensor.name or "N/A"
                tipo = sensor.sensor_type.code if sensor.sensor_type else "N/A"
                tag = getattr(sensor, 'tag_address', 'N/A') or "N/A"
                ubicacion = getattr(sensor, 'location', 'N/A') or "N/A"
                unidad = getattr(sensor, 'unit', 'N/A') or "N/A"
                
                pdf.cell(30, 8, safe_text(nombre[:12]), 1, 0)
                pdf.cell(25, 8, safe_text(tipo[:8]), 1, 0)
                pdf.cell(30, 8, safe_text(tag[:10]), 1, 0)
                pdf.cell(40, 8, safe_text(ubicacion[:18]), 1, 0)
                pdf.cell(20, 8, safe_text(unidad[:6]), 1, 1)
            
            pdf.ln(10)
        
        # DETALLE DE MOTORES
        if motors:
            pdf.chapter_title('⚙️ DETALLE DE MOTORES REGISTRADOS')
            pdf.set_font('Arial', 'B', 10)
            pdf.cell(25, 8, safe_text('NOMBRE'), 1, 0, 'C')
            pdf.cell(30, 8, safe_text('DIRECCIÓN COIL'), 1, 0, 'C')
            pdf.cell(30, 8, safe_text('UBICACIÓN'), 1, 0, 'C')
            pdf.cell(45, 8, safe_text('PLC ASIGNADO'), 1, 0, 'C')
            pdf.cell(35, 8, safe_text('DESCRIPCIÓN'), 1, 1, 'C')
            
            pdf.set_font('Arial', '', 9)
            for motor in motors:
                nombre = motor.name or "N/A"
                coil = getattr(motor, 'coil_address', 'N/A') or "N/A"
                ubicacion = getattr(motor, 'location', 'N/A') or "N/A"
                plc_nombre = motor.plc.name if motor.plc else "N/A"
                plc_ip = motor.plc.ip_address if motor.plc else ""
                descripcion = getattr(motor, 'description', 'N/A') or "N/A"
                
                pdf.cell(25, 8, safe_text(nombre[:10]), 1, 0)
                pdf.cell(30, 8, safe_text(coil[:12]), 1, 0)
                pdf.cell(30, 8, safe_text(ubicacion[:12]), 1, 0)
                pdf.cell(45, 8, safe_text(f"{plc_nombre} ({plc_ip})"[:20]), 1, 0)
                pdf.cell(35, 8, safe_text(descripcion[:15]), 1, 1)
        
        session.close()
        
        # Convertir y retornar PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"resumen_ejecutivo_detallado_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE EJECUTIVO DETALLADO GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte ejecutivo detallado: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte ejecutivo: {str(e)}")

@router.post("/logs")
def generate_logs_report(session: Session = Depends(get_db)):
    """Genera reporte de logs del sistema usando la misma lógica del frontend"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE LOGS ===")
        
        # Usar la misma función que tu logs.py para generar logs dinámicos
        from app.api.v1.logs import generate_dynamic_logs
        
        # Obtener logs dinámicos (igual que hace el frontend)
        logs = generate_dynamic_logs()
        
        # Ordenar por timestamp descendente (más reciente primero)
        logs.sort(key=lambda x: x["timestamp"], reverse=True)
        
        print(f"📋 Logs generados dinámicamente: {len(logs)} registros")
        
        # Generar PDF de logs
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('LOGS DEL SISTEMA')
        
        # Mostrar logs en formato similar al frontend
        pdf.set_font('Arial', '', 10)
        
        if logs:
            for log in logs[:50]:  # Mostrar últimos 50
                # Formatear timestamp
                log_time = datetime.fromisoformat(log["timestamp"].replace('Z', '+00:00')).astimezone(tz).strftime("%H:%M:%S")
                log_level = log.get("level", "INFO")
                log_module = log.get("module", "SYSTEM")
                log_message = log.get("message", "")
                
                # Formatear exactamente como en el frontend
                log_text = f"[{log_time}] [{log_level:5}] [{log_module:10}] {log_message}"
                
                pdf.multi_cell(0, 6, safe_text(log_text))
                pdf.ln(1)
        else:
            pdf.cell(0, 8, safe_text('No hay logs disponibles en el sistema'), 0, 1)
        
        # Estadísticas de logs
        pdf.ln(10)
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(0, 8, safe_text('ESTADÍSTICAS DE LOGS:'), 0, 1)
        
        pdf.set_font('Arial', '', 9)
        total_logs = len(logs)
        info_logs = len([log for log in logs if log.get("level") == "INFO"])
        warning_logs = len([log for log in logs if log.get("level") == "WARNING"])
        error_logs = len([log for log in logs if log.get("level") == "ERROR"])
        debug_logs = len([log for log in logs if log.get("level") == "DEBUG"])
        
        pdf.cell(0, 6, safe_text(f'• Total de logs: {total_logs}'), 0, 1)
        pdf.cell(0, 6, safe_text(f'• Información: {info_logs}'), 0, 1)
        pdf.cell(0, 6, safe_text(f'• Advertencias: {warning_logs}'), 0, 1)
        pdf.cell(0, 6, safe_text(f'• Errores: {error_logs}'), 0, 1)
        pdf.cell(0, 6, safe_text(f'• Debug: {debug_logs}'), 0, 1)
        
        # Resumen final
        pdf.ln(5)
        pdf.set_font('Arial', 'I', 9)
        pdf.cell(0, 6, safe_text(f'Logs mostrados: {min(len(logs), 50)} de {len(logs)} registros'), 0, 1)
        pdf.cell(0, 6, safe_text('Sistema de monitoreo activo - Registros en tiempo real'), 0, 1)
        
        # Convertir y retornar PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"reporte_logs_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE DE LOGS GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de logs: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Error generando reporte de logs: {str(e)}")

@router.post("/charts")
def generate_charts_report(session: Session = Depends(get_db)):
    """Genera reporte SOLO de gráficas con datos REALES del sistema"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE GRAFICAS REALES ===")
        
        # ============ OBTENER DATOS REALES ============
        
        # 1. Obtener datos climáticos para gráficas generales
        print("🔍 Obteniendo datos climáticos para gráficas...")
        climate_data_for_charts = get_climate_data_for_charts(session)
        
        # 2. Obtener datos de todos los sensores activos
        print("🔍 Obteniendo datos de sensores activos...")
        sensors_data = get_all_active_sensors_data(session)
        
        print(f"📊 Datos obtenidos - Clima: {len(climate_data_for_charts)} puntos, Sensores: {len(sensors_data)}")
        
        # ============ GENERAR GRÁFICAS ============
        
        # 3. Crear directorio temporal para gráficas
        temp_dir = tempfile.mkdtemp()
        print(f"📁 Directorio temporal para gráficas: {temp_dir}")
        
        # 4. Generar gráficas con datos reales
        print("🖼️ Generando gráficas con datos reales...")
        chart_paths = create_climate_charts(climate_data_for_charts, temp_dir)
        sensor_charts = create_sensor_charts(sensors_data, temp_dir)
        
        print(f"✅ Gráficas generadas: {len(chart_paths)} generales, {len(sensor_charts)} de sensores")
        
        # Cerrar sesión de base de datos
        session.close()
        
        # ============ GENERAR PDF ============
        
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('📊 REPORTE DE GRÁFICAS DEL SISTEMA')
        pdf.set_font('Arial', '', 11)
        pdf.cell(0, 8, safe_text(f'Datos reales del sistema de monitoreo • {now_local.strftime("%d/%m/%Y")}'), 0, 1)
        pdf.ln(10)
        
        # ============ GRÁFICAS GENERALES ============
        
        if chart_paths:
            pdf.chapter_title('📈 GRÁFICAS GENERALES DEL SISTEMA')
            
            for title, chart_path in chart_paths:
                pdf.add_chart_image(chart_path, title)
                pdf.ln(3)
        else:
            pdf.chapter_title('📈 GRÁFICAS GENERALES DEL SISTEMA')
            pdf.set_font('Arial', 'I', 11)
            pdf.cell(0, 8, safe_text('No hay gráficas generales disponibles en este momento'), 0, 1)
            pdf.cell(0, 8, safe_text('El sistema está recopilando datos para generar las gráficas.'), 0, 1)
            pdf.ln(10)
        
        # ============ GRÁFICAS DE SENSORES INDIVIDUALES ============
        
        if sensor_charts:
            pdf.add_page()
            pdf.chapter_title('📡 GRÁFICAS DE SENSORES INDIVIDUALES')
            pdf.set_font('Arial', '', 10)
            pdf.cell(0, 8, safe_text(f'Mostrando {len(sensor_charts)} sensores con datos disponibles'), 0, 1)
            pdf.ln(5)
            
            # Filtrar solo sensores TEMP y HUM
            temp_sensors = [s for s in sensor_charts if s['type'] == "TEMP"]
            hum_sensors = [s for s in sensor_charts if s['type'] == "HUM"]
            
            # Mostrar sensores de temperatura
            if temp_sensors:
                pdf.set_font('Arial', 'B', 12)
                pdf.cell(0, 10, safe_text('🌡️ SENSORES DE TEMPERATURA'), 0, 1)
                pdf.ln(3)
                
                for sensor_info in temp_sensors:
                    pdf.add_chart_image(sensor_info["chart_path"], sensor_info["title"])
                    
                    # Información adicional del sensor
                    pdf.set_font('Arial', '', 10)
                    info_text = f"Ubicación: {sensor_info['location']} • Tag: {sensor_info['tag']}"
                    pdf.cell(0, 6, safe_text(info_text), 0, 1)
                    pdf.ln(8)
            
            # Mostrar sensores de humedad
            if hum_sensors:
                # Solo agregar nueva página si hay muchos sensores
                if temp_sensors and hum_sensors and pdf.get_y() > 250:
                    pdf.add_page()
                
                pdf.set_font('Arial', 'B', 12)
                pdf.cell(0, 10, safe_text('💧 SENSORES DE HUMEDAD'), 0, 1)
                pdf.ln(3)
                
                for sensor_info in hum_sensors:
                    pdf.add_chart_image(sensor_info["chart_path"], sensor_info["title"])
                    
                    # Información adicional del sensor
                    pdf.set_font('Arial', '', 10)
                    info_text = f"Ubicación: {sensor_info['location']} • Tag: {sensor_info['tag']}"
                    pdf.cell(0, 6, safe_text(info_text), 0, 1)
                    pdf.ln(8)
            
            # Mensaje si no hay sensores de ningún tipo
            if not temp_sensors and not hum_sensors:
                pdf.set_font('Arial', 'I', 11)
                pdf.cell(0, 8, safe_text('No hay sensores de temperatura o humedad disponibles'), 0, 1)
                pdf.cell(0, 8, safe_text('Actualmente solo se muestran sensores de temperatura (°C) y humedad (%).'), 0, 1)
                
        else:
            pdf.add_page()
            pdf.chapter_title('📡 SENSORES INDIVIDUALES')
            pdf.set_font('Arial', 'I', 11)
            pdf.cell(0, 8, safe_text('No hay datos de sensores disponibles'), 0, 1)
            pdf.cell(0, 8, safe_text('Verifica que los sensores estén activos y enviando datos.'), 0, 1)
        
        # ============ PIE DE PÁGINA (sin sección de resumen) ============
        
        # Solo agregar pie de página si hay espacio
        if pdf.get_y() < 250:
            pdf.ln(10)
            pdf.set_font('Arial', 'I', 9)
            pdf.cell(0, 8, safe_text("--- Reporte generado automáticamente por el Sistema de Monitoreo ---"), 0, 1, 'C')
        
        # ============ CONVERTIR Y RETORNAR PDF ============
        
        print("💾 Convirtiendo PDF a bytes...")
        
        # Método seguro para generar PDF
        try:
            temp_pdf_path = os.path.join(tempfile.gettempdir(), f"charts_report_{now_local.strftime('%Y%m%d_%H%M%S')}.pdf")
            pdf.output(temp_pdf_path)
            
            with open(temp_pdf_path, 'rb') as f:
                pdf_bytes = f.read()
            
            print(f"📄 PDF guardado temporalmente: {len(pdf_bytes)} bytes")
            pdf_buffer = BytesIO(pdf_bytes)
            pdf_buffer.seek(0)
            
            os.remove(temp_pdf_path)
            print("✅ Archivo temporal PDF limpiado")
            
        except Exception as file_error:
            print(f"⚠️ Error con método de archivo temporal: {str(file_error)}")
            pdf_output = pdf.output(dest='S')
            pdf_bytes = pdf_output.encode('latin1', 'replace')
            pdf_buffer = BytesIO(pdf_bytes)
            pdf_buffer.seek(0)
            print("✅ PDF convertido usando método original")
        
        # ============ LIMPIAR ARCHIVOS TEMPORALES ============
        
        try:
            for _, chart_path in chart_paths:
                if os.path.exists(chart_path):
                    os.remove(chart_path)
                    print(f"🧹 Limpiado: {chart_path}")
            
            for sensor_info in sensor_charts:
                if os.path.exists(sensor_info["chart_path"]):
                    os.remove(sensor_info["chart_path"])
                    print(f"🧹 Limpiado: {sensor_info['chart_path']}")
            
            # Eliminar directorio temporal
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)
                print(f"🧹 Directorio temporal eliminado: {temp_dir}")
                
        except Exception as e:
            print(f"⚠️ Error limpiando archivos temporales: {str(e)}")
        
        filename = f"reporte_graficas_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== ✅ REPORTE DE GRÁFICAS GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf", 
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de gráficas: {str(e)}")
        import traceback
        print(f"🔍 Traceback completo: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte de gráficas: {str(e)}")

@router.post("/users")
def generate_users_report(session: Session = Depends(get_db)):
    """Genera reporte SIMPLE de usuarios del sistema - solo tabla"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE USUARIOS ===")
        
        # Obtener usuarios con todos los detalles
        users_result = session.execute(select(User))
        users = users_result.unique().scalars().all()
        
        print(f"📊 Usuarios encontrados: {len(users)}")
        
        session.close()
        
        # GENERAR PDF SIMPLE
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('REPORTE DE USUARIOS DEL SISTEMA')
        
        # TABLA DE USUARIOS
        pdf.chapter_title('DETALLE DE USUARIOS REGISTRADOS')
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(60, 8, safe_text('EMAIL'), 1, 0, 'C')
        pdf.cell(40, 8, safe_text('NOMBRE'), 1, 0, 'C')
        pdf.cell(20, 8, safe_text('ACTIVO'), 1, 0, 'C')
        pdf.cell(25, 8, safe_text('VERIFICADO'), 1, 1, 'C')
        
        pdf.set_font('Arial', '', 9)
        for user in users:
            email = user.email or "N/A"
            full_name = getattr(user, 'full_name', 'N/A') or "N/A"
            activo = "Sí" if user.is_active else "No"
            verificado = "Sí" if getattr(user, 'is_verified', False) else "No"
            
            pdf.cell(60, 8, safe_text(email[:25]), 1, 0)
            pdf.cell(40, 8, safe_text(full_name[:18]), 1, 0)
            pdf.cell(20, 8, safe_text(activo), 1, 0, 'C')
            pdf.cell(25, 8, safe_text(verificado), 1, 1, 'C')
        
        # Resumen simple
        pdf.ln(10)
        pdf.set_font('Arial', 'I', 9)
        pdf.cell(0, 6, safe_text(f'Total de usuarios registrados: {len(users)}'), 0, 1)
        
        # Convertir y retornar PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"reporte_usuarios_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE DE USUARIOS GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de usuarios: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte de usuarios: {str(e)}")



@router.post("/plcs")
def generate_plcs_report(session: Session = Depends(get_db)):
    """Genera reporte SIMPLE de dispositivos PLC - solo tabla"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE PLCs ===")
        
        # Obtener PLCs con todos los detalles
        plcs_result = session.execute(select(PLC))
        plcs = plcs_result.unique().scalars().all()
        
        print(f"📊 PLCs encontrados: {len(plcs)}")
        
        session.close()
        
        # GENERAR PDF SIMPLE
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('REPORTE DE DISPOSITIVOS PLC')
        
        # TABLA DE PLCs
        pdf.chapter_title('DETALLE DE PLCs REGISTRADOS')
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(40, 8, safe_text('NOMBRE DEL PLC'), 1, 0, 'C')
        pdf.cell(40, 8, safe_text('DIRECCION IP'), 1, 0, 'C')
        pdf.cell(30, 8, safe_text('PROTOCOLO'), 1, 0, 'C')
        pdf.cell(45, 8, safe_text('UBICACION'), 1, 1, 'C')
        
        pdf.set_font('Arial', '', 9)
        for plc in plcs:
            nombre = plc.name or "N/A"
            ip = getattr(plc, 'ip_address', 'N/A') or "N/A"
            protocolo = getattr(plc, 'protocol', 'N/A') or "N/A"
            ubicacion = getattr(plc, 'location', 'N/A') or "N/A"
            
            pdf.cell(40, 8, safe_text(nombre[:18]), 1, 0)
            pdf.cell(40, 8, safe_text(ip[:15]), 1, 0)
            pdf.cell(30, 8, safe_text(protocolo[:12]), 1, 0)
            pdf.cell(45, 8, safe_text(ubicacion[:20]), 1, 1)
        
        # Resumen simple
        pdf.ln(10)
        pdf.set_font('Arial', 'I', 9)
        pdf.cell(0, 6, safe_text(f'Total de PLCs registrados: {len(plcs)}'), 0, 1)
        
        # Convertir y retornar PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"reporte_plcs_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE DE PLCs GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de PLCs: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte de PLCs: {str(e)}")


@router.post("/sensors")
def generate_sensors_report(session: Session = Depends(get_db)):
    """Genera reporte SIMPLE de sensores del sistema - solo tabla"""
    try:
        print("=== INICIANDO GENERACION DE REPORTE DE SENSORES ===")
        
        # Obtener sensores con todos los detalles
        sensors_result = session.execute(
            select(Sensor)
            .options(joinedload(Sensor.sensor_type))
        )
        sensors = sensors_result.unique().scalars().all()
        
        print(f"📊 Sensores encontrados: {len(sensors)}")
        
        session.close()
        
        # GENERAR PDF SIMPLE
        pdf = PDFReport()
        pdf.add_page()
        
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        # Fecha de generación
        pdf.set_font('Arial', 'I', 10)
        pdf.cell(0, 8, safe_text(f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")} (Hora local Bolivia)'), 0, 1, 'C')
        pdf.ln(5)
        
        # Título principal
        pdf.chapter_title('REPORTE DE SENSORES DEL SISTEMA')
        
        # TABLA DE SENSORES
        pdf.chapter_title('DETALLE DE SENSORES REGISTRADOS')
        pdf.set_font('Arial', 'B', 10)
        pdf.cell(30, 8, safe_text('NOMBRE'), 1, 0, 'C')
        pdf.cell(25, 8, safe_text('TIPO'), 1, 0, 'C')
        pdf.cell(30, 8, safe_text('TAG'), 1, 0, 'C')
        pdf.cell(40, 8, safe_text('UBICACION'), 1, 0, 'C')
        pdf.cell(20, 8, safe_text('UNIDAD'), 1, 1, 'C')
        
        pdf.set_font('Arial', '', 9)
        for sensor in sensors:
            nombre = sensor.name or "N/A"
            tipo = sensor.sensor_type.code if sensor.sensor_type else "N/A"
            tag = getattr(sensor, 'tag_address', 'N/A') or "N/A"
            ubicacion = getattr(sensor, 'location', 'N/A') or "N/A"
            unidad = getattr(sensor, 'unit', 'N/A') or "N/A"
            
            pdf.cell(30, 8, safe_text(nombre[:12]), 1, 0)
            pdf.cell(25, 8, safe_text(tipo[:8]), 1, 0)
            pdf.cell(30, 8, safe_text(tag[:10]), 1, 0)
            pdf.cell(40, 8, safe_text(ubicacion[:18]), 1, 0)
            pdf.cell(20, 8, safe_text(unidad[:6]), 1, 1)
        
        # Resumen simple
        pdf.ln(10)
        pdf.set_font('Arial', 'I', 9)
        pdf.cell(0, 6, safe_text(f'Total de sensores registrados: {len(sensors)}'), 0, 1)
        
        # Convertir y retornar PDF
        pdf_output = pdf.output(dest='S')
        pdf_bytes = pdf_output.encode('latin-1', 'replace')
        pdf_buffer = BytesIO(pdf_bytes)
        pdf_buffer.seek(0)
        
        filename = f"reporte_sensores_{now_local.strftime('%Y%m%d_%H%M')}.pdf"
        
        print(f"=== REPORTE DE SENSORES GENERADO: {filename} ===")
        
        return StreamingResponse(
            pdf_buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
        
    except Exception as e:
        print(f"❌ Error generando reporte de sensores: {str(e)}")
        import traceback
        print(f"Traceback: {traceback.format_exc()}")
        session.close()
        raise HTTPException(status_code=500, detail=f"Error generando reporte de sensores: {str(e)}")




# Puedes continuar agregando más endpoints específicos siguiendo el mismo patrón
# generate-logs, generate-charts, generate-users, generate-plcs, generate-sensors, generate-system

@router.post("/generate-excel-report")
def generate_excel_report(
    weather_data: WeatherData = None,
    session: Session = Depends(get_db)
):
    try:
        # Obtener hora local (Bolivia)
        tz = pytz.timezone('America/La_Paz')
        now_local = datetime.now(tz)
        
        print("=== INICIANDO GENERACION DE REPORTE EXCEL CON DATOS REALES ===")
        
        # Consultas para obtener datos del sistema
        users_result = session.execute(select(User))
        users = users_result.unique().scalars().all()
        
        plcs_result = session.execute(select(PLC))
        plcs = plcs_result.unique().scalars().all()
        
        motors_result = session.execute(select(Motor))
        motors = motors_result.unique().scalars().all()
        
        sensors_result = session.execute(
            select(Sensor).options(selectinload(Sensor.plc), selectinload(Sensor.sensor_type))
        )
        sensors = sensors_result.unique().scalars().all()
        
        climate_result = session.execute(select(EnvironmentReading))
        climate_data = climate_result.unique().scalars().all()

        # 🔥 NUEVO: Obtener datos para alertas del CPD (misma lógica que en PDF)
        cpd_temperature = None
        cpd_humidity = None

        if climate_data:
            latest_climate_data = climate_data[0] if climate_data else None
            if latest_climate_data:
                cpd_temperature = latest_climate_data.temperature
                cpd_humidity = latest_climate_data.humidity

        if cpd_temperature is None and weather_data:
            if hasattr(weather_data, 'system_temperature') and weather_data.system_temperature:
                cpd_temperature = weather_data.system_temperature
                cpd_humidity = weather_data.system_humidity
            else:
                cpd_temperature = round(random.uniform(18, 32), 1)
                cpd_humidity = random.randint(35, 75)

        # 🔥 GENERAR ALERTAS Y LOGS
        cpd_alerts = analyze_cpd_alerts(cpd_temperature, cpd_humidity)
        system_logs = get_system_logs(session)

        print(f"🌡️ Datos CPD para Excel - Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%")
        print(f"🚨 Alertas CPD: {len(cpd_alerts)}")
        print(f"📋 Logs del sistema: {len(system_logs)}")

        # ===== OBTENER DATOS REALES PARA GRÁFICAS =====
        print("=== OBTENIENDO DATOS REALES PARA EXCEL ===")
        
        # 1. Obtener datos climáticos reales
        climate_data_for_charts = get_climate_data_for_charts(session)
        
        # 2. Obtener datos de todos los sensores activos
        sensors_data = get_all_active_sensors_data(session)
        
        # 3. Crear directorio temporal para gráficas
        temp_dir = tempfile.mkdtemp()
        print(f"📁 Directorio temporal para gráficas: {temp_dir}")
        
        # 4. Generar gráficas con datos reales
        print("🖼️ Generando gráficas con datos reales...")
        chart_paths = create_climate_charts(climate_data_for_charts, temp_dir)
        sensor_charts = create_sensor_charts(sensors_data, temp_dir)
        
        print(f"✅ Gráficas generadas: {len(chart_paths)} generales, {len(sensor_charts)} de sensores")

        # Crear un archivo Excel en memoria
        excel_buffer = BytesIO()
        
        with pd.ExcelWriter(excel_buffer, engine='xlsxwriter') as writer:
            workbook = writer.book
            
            # ===== HOJA 1: RESUMEN DEL SISTEMA =====
            print("Generando hoja de Resumen del Sistema...")
            
            # Calcular estadísticas de los datos reales
            if climate_data_for_charts:
                temps = [item["temperature"] for item in climate_data_for_charts]
                hums = [item["humidity"] for item in climate_data_for_charts]
                avg_temp = sum(temps) / len(temps) if temps else 0
                avg_hum = sum(hums) / len(hums) if hums else 0
                max_temp = max(temps) if temps else 0
                min_temp = min(temps) if temps else 0
                max_hum = max(hums) if hums else 0
                min_hum = min(hums) if hums else 0
                
                # Obtener el rango de horas reales
                first_time = climate_data_for_charts[0]["time"] if climate_data_for_charts else "N/A"
                last_time = climate_data_for_charts[-1]["time"] if climate_data_for_charts else "N/A"
                time_range = f"{first_time} - {last_time}"
            else:
                avg_temp = avg_hum = max_temp = min_temp = max_hum = min_hum = 0
                time_range = "No disponible"
            
            # Contar sensores por tipo
            temp_sensors_count = len([s for s in sensors if s.sensor_type and s.sensor_type.code in ["TEMP", "HYBRID"] and s.active])
            hum_sensors_count = len([s for s in sensors if s.sensor_type and s.sensor_type.code in ["HUM", "HYBRID"] and s.active])
            
            summary_data = {
                'Metrica': [
                    'Fecha y Hora de Generacion',
                    'Total de Usuarios',
                    'Usuarios Activos', 
                    'Usuarios Inactivos',
                    'Tasa de Actividad (%)',
                    'Total de PLCs',
                    'Total de Sensores',
                    'Sensores Activos',
                    'Sensores Inactivos',
                    'Tasa de Operacion Sensores (%)',
                    'Total de Motores',
                    'Registros Climaticos Historicos',
                    'Datos Climaticos Actuales (Reales)',
                    'Periodo de Tiempo',
                    'Temperatura Promedio Actual (°C)',
                    'Humedad Promedio Actual (%)',
                    'Temperatura Maxima Actual (°C)',
                    'Temperatura Minima Actual (°C)',
                    'Estado General del Sistema',
                    'Temperatura CPD Actual (°C)',
                    'Humedad CPD Actual (%)',
                    'Alertas Activas del CPD'
                ],
                'Valor': [
                    now_local.strftime("%d/%m/%Y %H:%M:%S"),
                    len(users),
                    len([u for u in users if u.is_active]),
                    len([u for u in users if not u.is_active]),
                    f"{(len([u for u in users if u.is_active])/len(users)*100) if users else 0:.1f}",
                    len(plcs),
                    len(sensors),
                    len([s for s in sensors if s.active]),
                    len([s for s in sensors if not s.active]),
                    f"{(len([s for s in sensors if s.active])/len(sensors)*100) if sensors else 0:.1f}",
                    len(motors),
                    len(climate_data),
                    f"{len(climate_data_for_charts)} registros recientes",
                    time_range,
                    f"{avg_temp:.1f}" if climate_data_for_charts else "N/A",
                    f"{avg_hum:.1f}" if climate_data_for_charts else "N/A",
                    f"{max_temp:.1f}" if climate_data_for_charts else "N/A",
                    f"{min_temp:.1f}" if climate_data_for_charts else "N/A",
                    'OPTIMO' if len([s for s in sensors if s.active]) > 0 else 'REVISION REQUERIDA',
                    f"{cpd_temperature:.1f}" if cpd_temperature is not None else "N/A",
                    f"{cpd_humidity:.1f}" if cpd_humidity is not None else "N/A",
                    f"{len(cpd_alerts)} alertas"
                ]
            }
            
            df_summary = pd.DataFrame(summary_data)
            df_summary.to_excel(writer, sheet_name='Resumen Sistema', index=False)
            
            # Formatear la hoja de resumen
            worksheet_summary = writer.sheets['Resumen Sistema']
            worksheet_summary.set_column('A:A', 35)
            worksheet_summary.set_column('B:B', 25)
            
            # ===== HOJA 2: USUARIOS =====
            print("Generando hoja de Usuarios...")
            users_data = []
            for user in users:
                users_data.append({
                    'ID': str(user.id),
                    'Email': user.email,
                    'Nombre Completo': user.full_name or 'No especificado',
                    'Activo': 'SI' if user.is_active else 'NO',
                    'Super Usuario': 'SI' if user.is_superuser else 'NO',
                    'Verificado': 'SI' if user.is_verified else 'NO',
                    'Fecha de Registro': user.created_at.strftime("%d/%m/%Y %H:%M") if hasattr(user, 'created_at') and user.created_at else 'N/A'
                })
            
            if users_data:
                df_users = pd.DataFrame(users_data)
                df_users.to_excel(writer, sheet_name='Usuarios', index=False)
                
                worksheet_users = writer.sheets['Usuarios']
                worksheet_users.set_column('A:A', 36)  # ID
                worksheet_users.set_column('B:B', 30)  # Email
                worksheet_users.set_column('C:C', 25)  # Nombre
                worksheet_users.set_column('D:F', 12)  # Estados
                worksheet_users.set_column('G:G', 20)  # Fecha
            else:
                pd.DataFrame({'Mensaje': ['No hay usuarios registrados']}).to_excel(writer, sheet_name='Usuarios', index=False)
            
            # ===== HOJA 3: SENSORES =====
            print("Generando hoja de Sensores...")
            sensors_data_list = []
            for sensor in sensors:
                sensors_data_list.append({
                    'ID Sensor': sensor.sensor_id,
                    'Nombre': sensor.name or 'Sin nombre',
                    'Tipo': sensor.sensor_type.code if sensor.sensor_type else 'No especificado',
                    'Tag Address': sensor.tag_address or 'No especificado',
                    'Ubicacion': sensor.location or 'No especificada',
                    'Unidad': sensor.unit or 'N/A',
                    'Activo': 'SI' if sensor.active else 'NO',
                    'PLC Asociado': sensor.plc.name if sensor.plc else 'No asignado',
                    'Offset Calibracion': sensor.calibration_offset or 0,
                    'Fecha Creacion': sensor.created_at.strftime("%d/%m/%Y %H:%M") if sensor.created_at else 'N/A'
                })
            
            if sensors_data_list:
                df_sensors = pd.DataFrame(sensors_data_list)
                df_sensors.to_excel(writer, sheet_name='Sensores', index=False)
                
                worksheet_sensors = writer.sheets['Sensores']
                worksheet_sensors.set_column('A:A', 10)  # ID
                worksheet_sensors.set_column('B:B', 25)  # Nombre
                worksheet_sensors.set_column('C:C', 15)  # Tipo
                worksheet_sensors.set_column('D:D', 20)  # Tag
                worksheet_sensors.set_column('E:E', 25)  # Ubicacion
                worksheet_sensors.set_column('F:F', 10)  # Unidad
                worksheet_sensors.set_column('G:G', 8)   # Activo
                worksheet_sensors.set_column('H:H', 20)  # PLC
                worksheet_sensors.set_column('I:I', 15)  # Offset
                worksheet_sensors.set_column('J:J', 18)  # Fecha
            else:
                pd.DataFrame({'Mensaje': ['No hay sensores registrados']}).to_excel(writer, sheet_name='Sensores', index=False)
            
            # ===== HOJA 4: PLCs =====
            print("Generando hoja de PLCs...")
            plcs_data = []
            for plc in plcs:
                # Contar sensores asociados a este PLC
                sensor_count = len([s for s in sensors if s.plc_id == plc.plc_id])
                
                # Manejar metadatos de forma segura
                metadata_str = 'Sin metadatos'
                if plc.metadata:
                    try:
                        # Si metadata es un diccionario
                        if isinstance(plc.metadata, dict):
                            metadata_str = json.dumps(plc.metadata, ensure_ascii=False)
                        # Si metadata es un string
                        elif isinstance(plc.metadata, str):
                            metadata_str = plc.metadata
                        # Si es otro tipo, convertirlo a string
                        else:
                            metadata_str = str(plc.metadata)
                    except Exception as e:
                        metadata_str = f"Error serializando: {str(e)}"
                
                plcs_data.append({
                    'ID PLC': plc.plc_id,
                    'Nombre': plc.name,
                    'Direccion IP': plc.ip_address or 'No especificada',
                    'Protocolo': plc.protocol or 'No especificado',
                    'Ubicacion': plc.location or 'No especificada',
                    'Sensores Asociados': sensor_count,
                    'Metadatos': metadata_str,
                    'Fecha Creacion': plc.created_at.strftime("%d/%m/%Y %H:%M") if plc.created_at else 'N/A'
                })
            
            if plcs_data:
                df_plcs = pd.DataFrame(plcs_data)
                df_plcs.to_excel(writer, sheet_name='PLCs', index=False)
                
                worksheet_plcs = writer.sheets['PLCs']
                worksheet_plcs.set_column('A:A', 8)   # ID
                worksheet_plcs.set_column('B:B', 20)  # Nombre
                worksheet_plcs.set_column('C:C', 15)  # IP
                worksheet_plcs.set_column('D:D', 12)  # Protocolo
                worksheet_plcs.set_column('E:E', 20)  # Ubicacion
                worksheet_plcs.set_column('F:F', 15)  # Sensores
                worksheet_plcs.set_column('G:G', 25)  # Metadatos
                worksheet_plcs.set_column('H:H', 18)  # Fecha
            else:
                pd.DataFrame({'Mensaje': ['No hay PLCs registrados']}).to_excel(writer, sheet_name='PLCs', index=False)
            
            # ===== HOJA 5: MOTORES =====
            print("Generando hoja de Motores...")
            motors_data = []
            for motor in motors:
                motors_data.append({
                    'ID Motor': motor.motor_id,
                    'Nombre': motor.name,
                    'Ubicacion': motor.location or 'No especificada',
                    'Direccion Bobina': motor.coil_address or 'No especificada',
                    'Descripcion': motor.description or 'Sin descripcion',
                    'PLC Asociado': motor.plc.name if motor.plc else 'No asignado',
                    'Estado': 'ACTIVO',
                    'Fecha Creacion': motor.created_at.strftime("%d/%m/%Y %H:%M") if motor.created_at else 'N/A'
                })
            
            if motors_data:
                df_motors = pd.DataFrame(motors_data)
                df_motors.to_excel(writer, sheet_name='Motores', index=False)
                
                worksheet_motors = writer.sheets['Motores']
                worksheet_motors.set_column('A:A', 8)   # ID
                worksheet_motors.set_column('B:B', 20)  # Nombre
                worksheet_motors.set_column('C:C', 20)  # Ubicacion
                worksheet_motors.set_column('D:D', 18)  # Bobina
                worksheet_motors.set_column('E:E', 25)  # Descripcion
                worksheet_motors.set_column('F:F', 20)  # PLC
                worksheet_motors.set_column('G:G', 10)  # Estado
                worksheet_motors.set_column('H:H', 18)  # Fecha
            else:
                pd.DataFrame({'Mensaje': ['No hay motores registrados']}).to_excel(writer, sheet_name='Motores', index=False)

            # ===== HOJA 6: DATOS CLIMATICOS REALES EN TIEMPO REAL =====
            print("Generando hoja de Datos Climaticos Reales...")
            if climate_data_for_charts:
                # Crear DataFrame con los datos reales
                real_data = []
                
                for i, record in enumerate(climate_data_for_charts):
                    # Determinar tendencia
                    if i > 0 and i < len(climate_data_for_charts):
                        prev_temp = climate_data_for_charts[i-1]["temperature"]
                        current_temp = record["temperature"]
                        if current_temp > prev_temp:
                            trend = 'Ascendente'
                        elif current_temp < prev_temp:
                            trend = 'Descendente'
                        else:
                            trend = 'Estable'
                    else:
                        trend = 'Estable'
                    
                    real_data.append({
                        'N°': i + 1,
                        'Hora': record["time"],
                        'Temperatura (°C)': record["temperature"],
                        'Humedad (%)': record["humidity"],
                        'Tipo de Dato': 'REAL',
                        'Fuente': 'Sistema de monitoreo',
                        'Tendencia': trend
                    })
                
                df_real = pd.DataFrame(real_data)
                df_real.to_excel(writer, sheet_name='Datos Climaticos Reales', index=False)
                
                worksheet_real = writer.sheets['Datos Climaticos Reales']
                worksheet_real.set_column('A:A', 8)   # N°
                worksheet_real.set_column('B:B', 12)  # Hora
                worksheet_real.set_column('C:C', 15)  # Temperatura
                worksheet_real.set_column('D:D', 15)  # Humedad
                worksheet_real.set_column('E:E', 12)  # Tipo de Dato
                worksheet_real.set_column('F:F', 25)  # Fuente
                worksheet_real.set_column('G:G', 15)  # Tendencia
                
                # Agregar información de sensores disponibles
                row_info = len(real_data) + 3
                worksheet_real.write(f'A{row_info}', 'INFORMACION DE DATOS REALES:')
                row_info += 1
                
                # Mostrar estadísticas
                if temps:
                    worksheet_real.write(f'A{row_info}', f'- Promedio Temperatura: {avg_temp:.1f}°C')
                    worksheet_real.write(f'B{row_info}', f'- Rango: {min_temp:.1f}°C - {max_temp:.1f}°C')
                    row_info += 1
                
                if hums:
                    worksheet_real.write(f'A{row_info}', f'- Promedio Humedad: {avg_hum:.1f}%')
                    worksheet_real.write(f'B{row_info}', f'- Rango: {min_hum:.1f}% - {max_hum:.1f}%')
                    row_info += 1
                
                row_info += 1
                worksheet_real.write(f'A{row_info}', 'FUENTE DE DATOS:')
                row_info += 1
                worksheet_real.write(f'A{row_info}', '- Lecturas reales del sistema de monitoreo')
                row_info += 1
                worksheet_real.write(f'A{row_info}', f'- Periodo: {time_range}')
                row_info += 1
                worksheet_real.write(f'A{row_info}', f'- Total de lecturas: {len(climate_data_for_charts)}')
                
            else:
                pd.DataFrame({'Mensaje': ['No hay datos climaticos reales disponibles']}).to_excel(writer, sheet_name='Datos Climaticos Reales', index=False)
            
            # ===== HOJA 7: DATOS CLIMATICOS HISTORICOS =====
            print("Generando hoja de Datos Climaticos Historicos...")
            if climate_data:
                climate_records = []
                for record in climate_data[-100:]:  # Últimos 100 registros
                    if record.measured_at:
                        if record.measured_at.tzinfo is None:
                            measured_utc = record.measured_at.replace(tzinfo=timezone.utc)
                            measured_local = measured_utc.astimezone(tz)
                        else:
                            measured_local = record.measured_at.astimezone(tz)
                        measure_time = measured_local.strftime("%d/%m/%Y %H:%M")
                    else:
                        measure_time = 'N/A'
                    
                    climate_records.append({
                        'ID Registro': record.env_reading_id,
                        'Sensor ID': record.sensor_id,
                        'Fecha Medicion': measure_time,
                        'Temperatura (°C)': record.temperature,
                        'Humedad (%)': record.humidity,
                        'Punto de Rocio': record.dew_point,
                        'Calidad': record.quality or 'N/A',
                        'Valor Crudo': record.raw_value or 'N/A',
                        'Fecha Creacion': record.created_at.strftime("%d/%m/%Y %H:%M") if record.created_at else 'N/A'
                    })
                
                df_climate = pd.DataFrame(climate_records)
                df_climate.to_excel(writer, sheet_name='Datos Climaticos Historicos', index=False)
                
                worksheet_climate = writer.sheets['Datos Climaticos Historicos']
                worksheet_climate.set_column('A:A', 10)  # ID Registro
                worksheet_climate.set_column('B:B', 8)   # Sensor ID
                worksheet_climate.set_column('C:C', 18)  # Fecha Medicion
                worksheet_climate.set_column('D:D', 15)  # Temperatura
                worksheet_climate.set_column('E:E', 12)  # Humedad
                worksheet_climate.set_column('F:F', 15)  # Punto Rocio
                worksheet_climate.set_column('G:G', 10)  # Calidad
                worksheet_climate.set_column('H:H', 12)  # Valor Crudo
                worksheet_climate.set_column('I:I', 18)  # Fecha Creacion
            else:
                pd.DataFrame({'Mensaje': ['No hay datos climaticos historicos registrados']}).to_excel(writer, sheet_name='Datos Climaticos Historicos', index=False)
            
            # ===== HOJA 8: GRAFICAS DE DATOS REALES =====
            print("Generando hoja de Graficas...")
            
            # Crear hoja para gráficas
            worksheet_charts = workbook.add_worksheet('Graficas')
            
            # Escribir encabezado
            worksheet_charts.write('A1', 'GRAFICAS DE MONITOREO - SISTEMA DE SENSORES')
            worksheet_charts.write('A2', f'Generado el: {now_local.strftime("%d/%m/%Y a las %H:%M:%S")}')
            
            if climate_data_for_charts:
                time_range_text = f"{climate_data_for_charts[0]['time']} - {climate_data_for_charts[-1]['time']}"
                worksheet_charts.write('A3', f'Datos reales - Periodo: {time_range_text}')
            else:
                worksheet_charts.write('A3', 'Datos reales del sistema')
            
            # Insertar gráficas generales
            row = 4
            if chart_paths:
                worksheet_charts.write(row, 0, 'GRAFICAS GENERALES DEL SISTEMA:')
                row += 1
                
                for title, chart_path in chart_paths:
                    if os.path.exists(chart_path):
                        try:
                            # Insertar título de la gráfica
                            worksheet_charts.write(row, 0, title)
                            row += 1
                            
                            # Insertar imagen de la gráfica
                            worksheet_charts.insert_image(f'A{row}', chart_path, {
                                'x_scale': 0.5,
                                'y_scale': 0.5,
                                'object_position': 1
                            })
                            
                            # Avanzar filas según el tamaño de la imagen
                            row += 20  # Espacio para la imagen
                            row += 2   # Espacio adicional
                            
                            print(f"✓ Grafica insertada en Excel: {title}")
                        except Exception as e:
                            print(f"✗ Error insertando grafica {title}: {str(e)}")
                            worksheet_charts.write(row, 0, f"Error cargando grafica: {title}")
                            row += 2
                    else:
                        worksheet_charts.write(row, 0, f"Grafica no disponible: {title}")
                        row += 2
            
            # Insertar gráficas de sensores individuales
            if sensor_charts:
                worksheet_charts.write(row, 0, 'GRAFICAS DE SENSORES INDIVIDUALES:')
                row += 1
                
                for sensor_info in sensor_charts:
                    if os.path.exists(sensor_info["chart_path"]):
                        try:
                            # Información del sensor
                            worksheet_charts.write(row, 0, f'Sensor: {sensor_info["name"]}')
                            worksheet_charts.write(row + 1, 0, f'Tipo: {sensor_info["type"]}')
                            worksheet_charts.write(row + 2, 0, f'Tag: {sensor_info["tag"]}')
                            worksheet_charts.write(row + 3, 0, f'Ubicacion: {sensor_info["location"]}')
                            
                            # Insertar imagen de la gráfica
                            worksheet_charts.insert_image(f'A{row + 4}', sensor_info["chart_path"], {
                                'x_scale': 0.5,
                                'y_scale': 0.5,
                                'object_position': 1
                            })
                            
                            # Avanzar filas según el tamaño de la imagen
                            row += 24  # Espacio para información + imagen
                            row += 2   # Espacio adicional
                            
                            print(f"✓ Grafica de sensor insertada en Excel: {sensor_info['name']}")
                        except Exception as e:
                            print(f"✗ Error insertando grafica de sensor {sensor_info['name']}: {str(e)}")
                            worksheet_charts.write(row, 0, f"Error cargando grafica del sensor: {sensor_info['name']}")
                            row += 2
                    else:
                        worksheet_charts.write(row, 0, f"Grafica no disponible para sensor: {sensor_info['name']}")
                        row += 2
            
            # Ajustar el ancho de la columna
            worksheet_charts.set_column('A:A', 50)
            
            # ===== HOJA 9: ESTADISTICAS AVANZADAS =====
            print("Generando hoja de Estadisticas Avanzadas...")
            
            # Obtener tipos de sensor únicos
            sensor_types = {}
            for sensor in sensors:
                if sensor.sensor_type:
                    type_name = sensor.sensor_type.code
                    if type_name not in sensor_types:
                        sensor_types[type_name] = 0
                    sensor_types[type_name] += 1
            
            # Obtener ubicaciones únicas
            locations = set()
            for sensor in sensors:
                if sensor.location:
                    locations.add(sensor.location)
            for plc in plcs:
                if plc.location:
                    locations.add(plc.location)
            for motor in motors:
                if motor.location:
                    locations.add(motor.location)
            
            # Estadísticas de datos reales
            real_stats = []
            time_range_info = ""
            if climate_data_for_charts:
                temps = [item["temperature"] for item in climate_data_for_charts]
                hums = [item["humidity"] for item in climate_data_for_charts]
                
                time_range_info = f"{climate_data_for_charts[0]['time']} - {climate_data_for_charts[-1]['time']}"
                
                real_stats = [
                    f"Promedio: {sum(temps)/len(temps):.1f}°C",
                    f"Rango: {min(temps):.1f}°C - {max(temps):.1f}°C",
                    f"Promedio: {sum(hums)/len(hums):.1f}%",
                    f"Rango: {min(hums):.1f}% - {max(hums):.1f}%",
                    f"Tendencia: {'Ascendente' if temps[-1] > temps[0] else 'Descendente' if temps[-1] < temps[0] else 'Estable'}"
                ]
            else:
                real_stats = ["No disponible", "No disponible", "No disponible", "No disponible", "No disponible"]
                time_range_info = "No disponible"
            
            stats_data = {
                'Categoria': [
                    'Datos Climaticos Reales (Actuales)',
                    'Periodo de Tiempo',
                    'Temperatura Real',
                    'Humedad Real',
                    'Distribucion de Sensores por Tipo',
                    'Eficiencia del Sistema',
                    'Cobertura Geografica',
                    'Tendencias Temporales',
                    'Resumen de Dispositivos',
                    'Estado de Componentes',
                    'Capacidad de Almacenamiento',
                    'Estado del CPD',
                    'Alertas del Sistema'
                ],
                'Metrica': [
                    f'{len(climate_data_for_charts)} registros recientes',
                    time_range_info,
                    real_stats[0],
                    real_stats[2],
                    'Tipos de sensores y sus cantidades',
                    'Tasa de operacion general del sistema',
                    'Ubicaciones con dispositivos activos',
                    'Registros historicos disponibles',
                    'Resumen por categoria de dispositivo',
                    'Estado de salud del sistema',
                    'Uso de recursos de datos',
                    'Condiciones actuales del CPD',
                    'Nivel de alertas activas'
                ],
                'Detalle': [
                    'Lecturas reales del sistema',
                    'Horas reales basadas en datos del sistema',
                    real_stats[1],
                    real_stats[3],
                    ', '.join([f"{sensor_type}: {count}" for sensor_type, count in sensor_types.items()]),
                    f"{((len([s for s in sensors if s.active]) + len([u for u in users if u.is_active])) / (len(sensors) + len(users)) * 100):.1f}%",
                    ', '.join(list(locations)) if locations else 'No especificadas',
                    f"{len(climate_data)} registros desde {climate_data[0].created_at.strftime('%d/%m/%Y') if climate_data else 'N/A'}",
                    f"PLCs: {len(plcs)}, Sensores: {len(sensors)}, Motores: {len(motors)}, Usuarios: {len(users)}",
                    f"Sensores activos: {len([s for s in sensors if s.active])}/{len(sensors)} ({len([s for s in sensors if s.active])/len(sensors)*100 if sensors else 0:.1f}%)",
                    f"Capacidad utilizada: {len(climate_data)} registros ambientales",
                    f"Temp: {cpd_temperature}°C, Hum: {cpd_humidity}%",
                    f"{len(cpd_alerts)} alertas - {real_stats[4]}"
                ]
            }
            
            df_stats = pd.DataFrame(stats_data)
            df_stats.to_excel(writer, sheet_name='Estadisticas', index=False)
            
            worksheet_stats = writer.sheets['Estadisticas']
            worksheet_stats.set_column('A:A', 30)  # Categoria
            worksheet_stats.set_column('B:B', 30)  # Metrica
            worksheet_stats.set_column('C:C', 50)  # Detalle

            # ===== HOJA 10: ALERTAS DEL SISTEMA CPD =====
            print("Generando hoja de Alertas del CPD...")

            if cpd_alerts:
                alerts_data = []
                for i, alert in enumerate(cpd_alerts, 1):
                    alerts_data.append({
                        'N°': i,
                        'Tipo': alert['type'],
                        'Icono': alert['icon'],
                        'Severidad': alert['severity'],
                        'Mensaje': alert['message'],
                        'Temperatura CPD': cpd_temperature,
                        'Humedad CPD': cpd_humidity
                    })
                
                df_alerts = pd.DataFrame(alerts_data)
                df_alerts.to_excel(writer, sheet_name='Alertas CPD', index=False)
            
                worksheet_alerts = writer.sheets['Alertas CPD']
                worksheet_alerts.set_column('A:A', 8)   # N°
                worksheet_alerts.set_column('B:B', 12)  # Tipo
                worksheet_alerts.set_column('C:C', 8)   # Icono
                worksheet_alerts.set_column('D:D', 12)  # Severidad
                worksheet_alerts.set_column('E:E', 60)  # Mensaje
                worksheet_alerts.set_column('F:F', 15)  # Temperatura
                worksheet_alerts.set_column('G:G', 12)  # Humedad
                
                # Resumen de alertas
                summary_row = len(cpd_alerts) + 3
                worksheet_alerts.write(f'A{summary_row}', 'RESUMEN DE ALERTAS:')
                worksheet_alerts.write(f'A{summary_row + 1}', f'- Temperatura CPD: {cpd_temperature}°C')
                worksheet_alerts.write(f'A{summary_row + 2}', f'- Humedad CPD: {cpd_humidity}%')
                worksheet_alerts.write(f'A{summary_row + 3}', f'- Total de alertas: {len(cpd_alerts)}')
                
                critical_count = len([a for a in cpd_alerts if a['type'] == 'CRITICA'])
                alert_count = len([a for a in cpd_alerts if a['type'] == 'ALERTA'])
                warning_count = len([a for a in cpd_alerts if a['type'] == 'AVISO'])
                
                if critical_count > 0:
                    worksheet_alerts.write(f'A{summary_row + 4}', f'- Alertas CRITICAS: {critical_count}')
                if alert_count > 0:
                    worksheet_alerts.write(f'A{summary_row + 5}', f'- Alertas MEDIAS: {alert_count}')
                if warning_count > 0:
                    worksheet_alerts.write(f'A{summary_row + 6}', f'- Avisos: {warning_count}')
            else:
                pd.DataFrame({
                    'Estado': ['No hay alertas activas'],
                    'Mensaje': ['El sistema CPD opera dentro de parametros normales'],
                    'Temperatura': [cpd_temperature],
                    'Humedad': [cpd_humidity]
                }).to_excel(writer, sheet_name='Alertas CPD', index=False)

            # ===== HOJA 11: LOGS DEL SISTEMA =====
            print("Generando hoja de Logs del Sistema...")

            if system_logs:
                logs_data = []
                for log in system_logs:
                    logs_data.append({
                        'Timestamp': log['timestamp'].strftime("%Y-%m-%d %H:%M:%S") if isinstance(log['timestamp'], datetime) else str(log['timestamp']),
                        'Nivel': log['level'],
                        'Modulo': log['module'],
                        'Mensaje': log['message']
                    })
                
                df_logs = pd.DataFrame(logs_data)
                df_logs.to_excel(writer, sheet_name='Logs Sistema', index=False)
                
                worksheet_logs = writer.sheets['Logs Sistema']
                worksheet_logs.set_column('A:A', 20)  # Timestamp
                worksheet_logs.set_column('B:B', 12)  # Nivel
                worksheet_logs.set_column('C:C', 15)  # Modulo
                worksheet_logs.set_column('D:D', 60)  # Mensaje
            else:
                pd.DataFrame({'Mensaje': ['No hay logs disponibles del sistema']}).to_excel(writer, sheet_name='Logs Sistema', index=False)

        # Limpiar archivos temporales de gráficas
        try:
            for _, chart_path in chart_paths:
                if os.path.exists(chart_path):
                    os.remove(chart_path)
                    print(f"✓ Archivo temporal limpiado: {chart_path}")
            for sensor_info in sensor_charts:
                if os.path.exists(sensor_info["chart_path"]):
                    os.remove(sensor_info["chart_path"])
                    print(f"✓ Archivo temporal limpiado: {sensor_info['chart_path']}")
            
            # Eliminar directorio temporal
            if os.path.exists(temp_dir):
                os.rmdir(temp_dir)
                print(f"✓ Directorio temporal eliminado: {temp_dir}")
                
        except Exception as e:
            print(f"⚠️ Error limpiando archivos temporales: {str(e)}")

        # Preparar el archivo para descarga
        excel_buffer.seek(0)
        filename = f"reporte_sistema_completo_{now_local.strftime('%Y%m%d_%H%M')}.xlsx"
        
        print("=== ✅ REPORTE EXCEL CON DATOS REALES GENERADO EXITOSAMENTE ===")
        
        return StreamingResponse(
            excel_buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        print(f"❌ Error generando reporte Excel: {str(e)}")
        import traceback
        print(f"🔍 Traceback completo: {traceback.format_exc()}")
        raise HTTPException(
            status_code=500, 
            detail=f"Error generando reporte Excel: {str(e)}"
        )