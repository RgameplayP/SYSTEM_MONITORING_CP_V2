import React, { useState, useEffect, useCallback } from "react";
import {
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import apiV1 from "../utils/apiV1";
import WeatherWidget from "../components/WeatherWidget";
import "./ClimateMonitor.css";

// Componente Tooltip personalizado que mantiene el estilo original
const CustomTooltip = ({ active, payload, label }) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    const value = payload[0].value;
    const name = payload[0].name;
    const unit = name === 'Temperatura' ? '°C' : name === 'Humedad' ? '%' : '';
    
    return (
      <div className="recharts-default-tooltip" style={{
        backgroundColor: 'var(--card-bg)',
        border: '1px solid var(--border-color)',
        borderRadius: '8px',
        padding: '10px',
        boxShadow: 'var(--shadow)'
      }}>
        <p className="recharts-tooltip-label" style={{ 
          margin: 0, 
          color: 'var(--text-color)',
          fontWeight: 'bold',
          marginBottom: '5px'
        }}>
          Hora: {label}
        </p>
        {payload.map((entry, index) => (
          <p key={index} className="recharts-tooltip-item" style={{ 
            margin: 0, 
            color: 'var(--text-color)',
            display: 'flex',
            alignItems: 'center',
            gap: '5px'
          }}>
            <span style={{ 
              display: 'inline-block',
              width: '10px',
              height: '10px',
              backgroundColor: entry.color,
              borderRadius: '2px'
            }}></span>
            <span>{entry.name}: </span>
            <strong style={{ color: entry.color }}>
              {entry.value}{unit}
            </strong>
          </p>
        ))}
      </div>
    );
  }
  return null;
};

export default function ClimateMonitor() {
  const [generalTemperatureData, setGeneralTemperatureData] = useState([]);
  const [generalHumidityData, setGeneralHumidityData] = useState([]);
  const [sensorsData, setSensorsData] = useState({});
  const [currentTime, setCurrentTime] = useState(new Date());
  const [hiddenLines, setHiddenLines] = useState({});
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [initialLoad, setInitialLoad] = useState(true);
  const [loadingSensors, setLoadingSensors] = useState(true);
  
  // Contadores de sensores por tipo
  const [tempSensorsCount, setTempSensorsCount] = useState(0);
  const [humSensorsCount, setHumSensorsCount] = useState(0);

  // Función para generar datos por defecto para humedad (0%)
  const generateDefaultHumidityData = useCallback((timestamps = 10) => {
    const now = new Date();
    const defaultData = [];
    
    for (let i = 0; i < timestamps; i++) {
      const itemTime = new Date(now);
      itemTime.setMinutes(itemTime.getMinutes() - (9 - i));
      
      defaultData.push({
        time: itemTime.toLocaleTimeString('es-BO', { 
          hour: '2-digit', 
          minute: '2-digit',
          hour12: true 
        }).replace('a. m.', 'AM').replace('p. m.', 'PM'),
        humidity: 0,
        sensorCount: 0,
        isDefault: true
      });
    }
    
    return defaultData;
  }, []);

  // Función para calcular datos generales basados en sensores
  const calculateGeneralDataFromSensors = useCallback((sensorsData) => {
    console.log("📊 Calculando datos generales basados en sensores...");
    
    // Contar sensores por tipo
    const tempSensors = Object.values(sensorsData).filter(
      sensor => sensor.sensor_info.type === "TEMP"
    );
    const humSensors = Object.values(sensorsData).filter(
      sensor => sensor.sensor_info.type === "HUM"
    );
    
    setTempSensorsCount(tempSensors.length);
    setHumSensorsCount(humSensors.length);
    
    console.log(`🌡️ Sensores de temperatura: ${tempSensors.length}`);
    console.log(`💧 Sensores de humedad: ${humSensors.length}`);
    
    // ===== CALCULAR TEMPERATURA GENERAL =====
    let temperatureData = [];
    if (tempSensors.length > 0) {
      // Crear mapa para agrupar por timestamp
      const timeMap = new Map();
      
      tempSensors.forEach(sensor => {
        sensor.readings?.forEach((reading, index) => {
          const time = reading.time;
          if (!timeMap.has(time)) {
            timeMap.set(time, {
              time: time,
              values: [],
              count: 0
            });
          }
          
          if (reading.value !== undefined && reading.value !== null) {
            timeMap.get(time).values.push(reading.value);
            timeMap.get(time).count++;
          }
        });
      });
      
      // Calcular promedio para cada timestamp
      timeMap.forEach((data, time) => {
        if (data.values.length > 0) {
          const sum = data.values.reduce((acc, val) => acc + val, 0);
          const average = sum / data.values.length;
          
          temperatureData.push({
            time: time,
            temperature: Number(average.toFixed(1)),
            sensorCount: data.count
          });
        }
      });
      
      // Ordenar por tiempo
      temperatureData.sort((a, b) => {
        const timeA = a.time.toLowerCase();
        const timeB = b.time.toLowerCase();
        return timeA.localeCompare(timeB);
      });
      
      console.log(`📈 Datos de temperatura calculados: ${temperatureData.length} puntos`);
    }
    
    // ===== CALCULAR HUMEDAD GENERAL =====
    let humidityData = [];
    if (humSensors.length > 0) {
      // Crear mapa para agrupar por timestamp
      const timeMap = new Map();
      
      humSensors.forEach(sensor => {
        sensor.readings?.forEach((reading, index) => {
          const time = reading.time;
          if (!timeMap.has(time)) {
            timeMap.set(time, {
              time: time,
              values: [],
              count: 0
            });
          }
          
          if (reading.value !== undefined && reading.value !== null) {
            timeMap.get(time).values.push(reading.value);
            timeMap.get(time).count++;
          }
        });
      });
      
      // Calcular promedio para cada timestamp
      timeMap.forEach((data, time) => {
        if (data.values.length > 0) {
          const sum = data.values.reduce((acc, val) => acc + val, 0);
          const average = sum / data.values.length;
          
          humidityData.push({
            time: time,
            humidity: Number(average.toFixed(1)),
            sensorCount: data.count
          });
        }
      });
      
      // Ordenar por tiempo
      humidityData.sort((a, b) => {
        const timeA = a.time.toLowerCase();
        const timeB = b.time.toLowerCase();
        return timeA.localeCompare(timeB);
      });
      
      console.log(`📈 Datos de humedad calculados: ${humidityData.length} puntos`);
    } else {
      // Si no hay sensores de humedad, generar datos por defecto (0%)
      humidityData = generateDefaultHumidityData();
      console.log(`📈 Datos de humedad por defecto: ${humidityData.length} puntos (0%)`);
    }
    
    setGeneralTemperatureData(temperatureData);
    setGeneralHumidityData(humidityData);
    
  }, [generateDefaultHumidityData]);

  const fetchSensorsData = useCallback(async () => {
    setLoadingSensors(true);
    try {
      // 1. Obtener lista de TODOS los sensores activos
      const sensorsRes = await apiV1.get("/sensors/");
      const activeSensors = sensorsRes.data.filter(s => s.active);
      
      console.log(`🔍 Sensores activos encontrados: ${activeSensors.length}`);
      
      if (activeSensors.length === 0) {
        console.warn("⚠️ No hay sensores activos configurados");
        setSensorsData({});
        
        // Si no hay sensores, generar datos por defecto
        setGeneralTemperatureData([]);
        setGeneralHumidityData(generateDefaultHumidityData());
        setTempSensorsCount(0);
        setHumSensorsCount(0);
        setLoadingSensors(false);
        return;
      }

      // 2. Para CADA sensor, obtener datos REALES del PLC
      const sensorsDataPromises = activeSensors.map(async (sensor) => {
        const sensorTag = sensor.tag_address || sensor.tag;
        
        console.log(`🔄 Buscando datos REALES para sensor: ${sensor.name} (${sensorTag})`);
        
        try {
          // Intentar obtener datos REALES del PLC para este sensor
          const plcRes = await apiV1.get(`/plc-simple/sensor/${sensorTag}`);

          if (plcRes.data && plcRes.data.readings && plcRes.data.readings.length > 0) {
            console.log(`✅ Datos REALES encontrados para ${sensor.name}: ${plcRes.data.readings.length} lecturas`);
            
            // Obtener las últimas 10 lecturas (más recientes primero)
            const last10Readings = plcRes.data.readings
              .sort((a, b) => new Date(b.timestamp || b.measured_at) - new Date(a.timestamp || a.measured_at))
              .slice(0, 10);
            
            // Formatear los datos para la gráfica con timestamps únicos
            const formattedReadings = last10Readings.map((item, index) => {
              // Usar timestamp real del dato o crear uno único
              let itemTime;
              if (item.timestamp || item.measured_at) {
                itemTime = new Date(item.timestamp || item.measured_at);
              } else {
                itemTime = new Date(currentTime);
                // Crear timestamps únicos para cada punto (diferencia de 1 minuto)
                itemTime.setMinutes(itemTime.getMinutes() - (9 - index));
              }
              
              // Determinar el tipo de valor basado en el sensor
              let value = item.value || item.temperature || 0;
              
              return {
                time: itemTime.toLocaleTimeString('es-BO', { 
                  hour: '2-digit', 
                  minute: '2-digit',
                  hour12: true 
                }).replace('a. m.', 'AM').replace('p. m.', 'PM'),
                value: value,
                actualTimestamp: itemTime.getTime(),
                isRealData: true,
                originalData: item
              };
            });
            
            return {
              [sensorTag]: {
                sensor_info: {
                  name: sensor.name,
                  type: sensor.sensor_type?.code || "TEMP",
                  tag: sensorTag,
                  location: sensor.location,
                  active: sensor.active,
                  unit: sensor.unit
                },
                readings: formattedReadings,
                hasRealData: true,
                lastUpdated: new Date().toISOString()
              }
            };
          } else {
            console.log(`ℹ️ No hay datos PLC disponibles para ${sensor.name}`);
            return null;
          }
        } catch (plcErr) {
          console.log(`❌ Error obteniendo datos PLC para ${sensor.name}:`, plcErr.message);
          return null;
        }
      });
      
      // 3. Esperar todas las promesas
      const sensorsDataResults = await Promise.all(sensorsDataPromises);
      
      // 4. Combinar resultados, filtrando los nulos
      const transformedSensorsData = {};
      sensorsDataResults.forEach(result => {
        if (result && Object.keys(result).length > 0) {
          Object.assign(transformedSensorsData, result);
        }
      });
      
      console.log(`📊 Sensores con datos reales: ${Object.keys(transformedSensorsData).length}`);
      setSensorsData(transformedSensorsData);
      
      // 5. Calcular datos generales basados en sensores
      calculateGeneralDataFromSensors(transformedSensorsData);
      
    } catch (err) {
      console.error("Error al obtener datos de sensores:", err);
    } finally {
      setLoadingSensors(false);
    }
  }, [currentTime, calculateGeneralDataFromSensors, generateDefaultHumidityData]);

  const fetchAllData = useCallback(async () => {
    if (initialLoad) {
      setInitialLoad(false);
    }
    
    await fetchSensorsData();
    
    setIsRefreshing(false);
  }, [fetchSensorsData, initialLoad]);

  useEffect(() => {
    fetchAllData();
    
    const interval = setInterval(() => {
      setCurrentTime(new Date());
      fetchAllData();
    }, 60000); // Actualizar cada minuto

    return () => clearInterval(interval);
  }, [fetchAllData]);

  const formatCurrentTime = useCallback(() => {
    return currentTime.toLocaleTimeString('es-BO', { 
      hour: '2-digit', 
      minute: '2-digit',
      hour12: true 
    }).replace('a. m.', 'AM').replace('p. m.', 'PM');
  }, [currentTime]);

  // Función optimizada para actualizar datos
  const refreshData = useCallback(async () => {
    setIsRefreshing(true);
    setCurrentTime(new Date());
    
    // Pequeño delay para mostrar feedback visual
    setTimeout(() => {
      fetchAllData();
    }, 300);
  }, [fetchAllData]);

  // Memoizar el renderizado de gráficas de sensores
  const renderSensorCharts = useCallback(() => {
    // Mostrar loading mientras se cargan datos
    if (loadingSensors) {
      return (
        <div className="loading-sensors">
          <div className="spinner"></div>
          <p>Cargando datos de sensores...</p>
        </div>
      );
    }
    
    const sensorCharts = [];
    
    if (Object.keys(sensorsData).length === 0) {
      return (
        <div className="no-sensors-message">
          <h3>📡 No hay datos disponibles de sensores</h3>
          <p>
            No se encontraron datos del PLC para ningún sensor activo.
          </p>
          <p className="hint-text">
            💡 Asegúrate de que el PLC esté enviando datos y que los sensores estén configurados correctamente.
          </p>
        </div>
      );
    }
    
    Object.keys(sensorsData).forEach(sensorName => {
      const sensor = sensorsData[sensorName];
      const sensorInfo = sensor.sensor_info;
      const readings = sensor.readings;
      
      if (!sensorInfo.active) return;
      
      // Solo mostrar sensores con datos reales
      if (!sensor.hasRealData) return;
      
      // Determinar el tipo de gráfica basado en el sensor
      const isTemperature = sensorInfo.type === "TEMP";
      const isHumidity = sensorInfo.type === "HUM";
      
      let title = `📡 ${sensorInfo.name}`;
      let dataKey = "value";
      let strokeColor = "#ff7300";
      let unit = sensorInfo.unit || "°C";
      
      if (isTemperature) {
        title = `🌡️ ${sensorInfo.name} - Temperatura`;
        dataKey = "value";
        strokeColor = "#ff7300";
        unit = "°C";
      } else if (isHumidity) {
        title = `💧 ${sensorInfo.name} - Humedad`;
        dataKey = "value";
        strokeColor = "#007bff";
        unit = "%";
      }
      
      // Gráfica simple (TEMP o HUM)
      sensorCharts.push(
        <div key={`${sensorName}`} className="chart-card">
          <h3>{title}</h3>
          <p className="sensor-info">
            Tipo: {sensorInfo.type} • Tag: {sensorInfo.tag} • Ubicación: {sensorInfo.location}
            <span className="real-data-badge"> 📊 Datos Reales del PLC</span>
          </p>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={readings}>
              <Line 
                type="monotone" 
                dataKey={dataKey}
                stroke={strokeColor}
                strokeWidth={3}
                dot={{ fill: strokeColor, strokeWidth: 2, r: 6 }}
                activeDot={{ r: 8, fill: strokeColor === "#ff7300" ? '#ff3300' : '#0056b3' }}
                name={isTemperature ? "Temperatura" : "Humedad"}
                isAnimationActive={!isRefreshing}
                animationDuration={500}
              />
              <CartesianGrid stroke="#ccc" strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                tick={{ fontSize: 12 }}
                interval="preserveStartEnd"
              />
              <YAxis 
                label={{ value: unit, angle: -90, position: 'insideLeft' }}
                tick={{ fontSize: 12 }}
                domain={isHumidity ? [0, 100] : ['auto', 'auto']}
              />
              <Tooltip 
                content={<CustomTooltip />}
                cursor={{ stroke: '#ccc', strokeDasharray: '3 3' }}
              />
              <Legend />
            </LineChart>
          </ResponsiveContainer>
        </div>
      );
    });
    
    return sensorCharts;
  }, [sensorsData, isRefreshing, loadingSensors]);

  // Función para renderizar gráficas generales basadas en sensores
  const renderGeneralCharts = useCallback(() => {
    return (
      <div className="charts-wrapper">
        {/* Gráfica de temperatura general (solo si hay sensores TEMP) */}
        <div className="chart-card">
          <h4>
            🌡️ Temperatura General - Últimos 10 minutos
            <span className="sensor-count-badge">
              ({tempSensorsCount} sensor{tempSensorsCount !== 1 ? 'es' : ''})
            </span>
          </h4>
          <p className="chart-subtitle">
            {tempSensorsCount === 0 
              ? "Esperando sensores de temperatura" 
              : tempSensorsCount === 1 
                ? "Datos del único sensor de temperatura" 
                : `Promedio de ${tempSensorsCount} sensores de temperatura`}
          </p>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={generalTemperatureData}>
              <Line 
                type="monotone" 
                dataKey="temperature" 
                stroke="#ff7300" 
                strokeWidth={3}
                dot={{ fill: '#ff7300', strokeWidth: 2, r: 6 }}
                activeDot={{ r: 8, fill: '#ff3300' }}
                name="Temperatura"
                isAnimationActive={!isRefreshing}
                animationDuration={500}
              />
              <CartesianGrid stroke="#ccc" strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                tick={{ fontSize: 12 }}
                interval="preserveStartEnd"
              />
              <YAxis 
                label={{ value: '°C', angle: -90, position: 'insideLeft' }}
                tick={{ fontSize: 12 }}
              />
              <Tooltip 
                content={<CustomTooltip />}
                cursor={{ stroke: '#ccc', strokeDasharray: '3 3' }}
              />
              <Legend />
            </LineChart>
          </ResponsiveContainer>
          <p className="chart-footer">
            {tempSensorsCount === 0 
              ? "⏳ No hay sensores de temperatura activos" 
              : tempSensorsCount === 1 
                ? "📊 Datos del único sensor de temperatura activo" 
                : `📊 Datos calculados del promedio de ${tempSensorsCount} sensores de temperatura`}
          </p>
        </div>
        
        {/* Gráfica de humedad general (SIEMPRE visible) */}
        <div className="chart-card">
          <h4>
            💧 Humedad General - Últimos 10 minutos
            <span className="sensor-count-badge">
              ({humSensorsCount} sensor{humSensorsCount !== 1 ? 'es' : ''})
            </span>
          </h4>
          <p className="chart-subtitle">
            {humSensorsCount === 0 
              ? "Esperando sensores de humedad" 
              : humSensorsCount === 1 
                ? "Datos del único sensor de humedad" 
                : `Promedio de ${humSensorsCount} sensores de humedad`}
          </p>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={generalHumidityData}>
              <Line 
                type="monotone" 
                dataKey="humidity" 
                stroke="#007bff" 
                strokeWidth={3}
                dot={{ fill: '#007bff', strokeWidth: 2, r: 6 }}
                activeDot={{ r: 8, fill: '#0056b3' }}
                name="Humedad"
                isAnimationActive={!isRefreshing}
                animationDuration={500}
                strokeDasharray={humSensorsCount === 0 ? "5 5" : "0"} // Línea punteada si no hay sensores
              />
              <CartesianGrid stroke="#ccc" strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                tick={{ fontSize: 12 }}
                interval="preserveStartEnd"
              />
              <YAxis 
                label={{ value: '%', angle: -90, position: 'insideLeft' }}
                tick={{ fontSize: 12 }}
                domain={[0, 100]}
              />
              <Tooltip 
                content={<CustomTooltip />}
                cursor={{ stroke: '#ccc', strokeDasharray: '3 3' }}
              />
              <Legend />
            </LineChart>
          </ResponsiveContainer>
          <p className="chart-footer">
            {humSensorsCount === 0 
              ? "⏳ No hay sensores de humedad activos - Mostrando 0%" 
              : humSensorsCount === 1 
                ? "📊 Datos del único sensor de humedad activo" 
                : `📊 Datos calculados del promedio de ${humSensorsCount} sensores de humedad`}
          </p>
        </div>
      </div>
    );
  }, [generalTemperatureData, generalHumidityData, tempSensorsCount, humSensorsCount, isRefreshing]);

  return (
    <div className={`clima-admin-page ${isRefreshing ? 'refreshing' : ''}`}>
      <div className="climate-container">
        {/* 🔹 Header con estado de actualización */}
        <div className="climate-header">
          <div className="header-content">
            <h2 className="climate-title">🌤️ Monitoreo del Clima del CPD</h2>
            <p className="climate-subtitle">
              Gráficas en tiempo real — Temperatura y Humedad • Última actualización: {formatCurrentTime()}
              {isRefreshing && <span className="refreshing-indicator"> 🔄 Actualizando...</span>}
            </p>
          </div>
          <button 
            onClick={refreshData}
            className={`refresh-data-btn ${isRefreshing ? 'refreshing' : ''}`}
            disabled={isRefreshing}
            title="Actualizar datos ahora"
          >
            {isRefreshing ? '⏳ Actualizando...' : '🔄 Actualizar'}
          </button>
        </div>

        {/* 🔹 Widget de Clima */}
        <div className="weather-widget-wrapper">
          <WeatherWidget />
        </div>

        {/* 🔹 Gráficas Principales basadas en sensores */}
        <div className="charts-section">
          <h3 className="section-title">📊 Gráficas Generales del Sistema</h3>
          <p className="section-subtitle">
            {Object.keys(sensorsData).length > 0 
              ? `Basadas en datos reales de ${Object.keys(sensorsData).length} sensores activos`
              : 'Esperando datos de sensores...'}
          </p>
          {renderGeneralCharts()}
        </div>

        {/* 🔹 Sensores Individuales */}
        <div className="sensors-section">
          <div className="section-header">
            <h3 className="sensors-title">📡 Monitoreo de Sensores Individuales</h3>
            <p className="sensors-subtitle">
              Datos en tiempo real de cada sensor registrado • Última actualización: {formatCurrentTime()}
              {Object.keys(sensorsData).length > 0 && (
                <span className="real-data-indicator">
                  {' '}📊 Mostrando {Object.keys(sensorsData).length} sensores con datos reales
                  {tempSensorsCount > 0 && ` (${tempSensorsCount}🌡️`}
                  {tempSensorsCount > 0 && humSensorsCount > 0 && ', '}
                  {humSensorsCount > 0 && `${humSensorsCount}💧`}
                  {tempSensorsCount > 0 && ')'}
                </span>
              )}
            </p>
          </div>
          
          <div className="sensors-charts-wrapper">
            {renderSensorCharts()}
          </div>
        </div>
      </div>
    </div>
  );
}