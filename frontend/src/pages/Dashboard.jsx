// src/pages/Dashboard.jsx
import React, { useState, useEffect, Suspense, lazy, useMemo } from "react";
import { useAuth } from "../contexts/AuthContext";
import { useNavigate } from "react-router-dom";
import apiV1 from "../utils/apiV1";
import WeatherWidget from "../components/WeatherWidget";
import UserSidebar from "../components/UserSidebar";
import "./ClimateMonitor.css";
import "./Dashboard.css";

// ⚡ Lazy load de Recharts (muy importante)
const LazyLineChart = lazy(() => import("../components/OptimizedLineChart"));

// Componente Tooltip personalizado que mantiene el estilo original
const CustomTooltip = ({ active, payload, label }) => {
  if (active && payload && payload.length) {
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

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [climateData, setClimateData] = useState([]);
  const [sensorsData, setSensorsData] = useState({});
  const [currentTime, setCurrentTime] = useState(new Date());
  const [hiddenLines, setHiddenLines] = useState({});
  const [currentTheme, setCurrentTheme] = useState("dark");

  // ================================
  // ⚡ OPTIMIZACIÓN 1 - Tema
  // ================================
  useEffect(() => {
    const savedTheme = localStorage.getItem("theme") || "dark";
    setCurrentTheme(savedTheme);
    document.documentElement.setAttribute("data-theme", savedTheme);
  }, []);

  const toggleTheme = () => {
    const newTheme = currentTheme === "dark" ? "light" : "dark";
    setCurrentTheme(newTheme);
    document.documentElement.setAttribute("data-theme", newTheme);
    localStorage.setItem("theme", newTheme);
  };

  // ================================
  // ⚡ OPTIMIZACIÓN 2 - Fetch ligero con datos PLC
  // ================================
  const fetchSensorsDataFromPLC = async () => {
    try {
      // Obtener lista de TODOS los sensores activos
      const sensorsRes = await apiV1.get("/sensors/");
      const activeSensors = sensorsRes.data.filter(s => s.active);
      
      if (activeSensors.length === 0) {
        setSensorsData({});
        return;
      }

      // Para CADA sensor, obtener datos REALES del PLC
      const sensorsDataPromises = activeSensors.map(async (sensor) => {
        const sensorTag = sensor.tag_address || sensor.tag;
        
        try {
          // Intentar obtener datos REALES del PLC para este sensor
          const plcRes = await apiV1.get(`/plc-simple/sensor/${sensorTag}`);

          if (plcRes.data && plcRes.data.readings && plcRes.data.readings.length > 0) {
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
                itemTime = new Date();
                // Crear timestamps únicos para cada punto (diferencia de 1 minuto)
                itemTime.setMinutes(itemTime.getMinutes() - (9 - index));
              }
              
              // Determinar el tipo de valor basado en el sensor
              let value = item.value || item.temperature || 0;
              
              // Para temperatura/humedad híbrida
              const isTemperature = sensor.sensor_type?.code === "TEMP";
              const isHumidity = sensor.sensor_type?.code === "HUM";
              
              return {
                time: itemTime.toLocaleTimeString('es-BO', { 
                  hour: '2-digit', 
                  minute: '2-digit',
                  hour12: true 
                }).replace('a. m.', 'AM').replace('p. m.', 'PM'),
                value: value,
                temperature: isTemperature || sensor.sensor_type?.code === "HYBRID" ? value : undefined,
                humidity: isHumidity || sensor.sensor_type?.code === "HYBRID" ? value : undefined,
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
          }
          return null;
        } catch (plcErr) {
          console.log(`Error obteniendo datos PLC para ${sensor.name}:`, plcErr.message);
          return null;
        }
      });
      
      const sensorsDataResults = await Promise.all(sensorsDataPromises);
      
      const transformedSensorsData = {};
      sensorsDataResults.forEach(result => {
        if (result && Object.keys(result).length > 0) {
          Object.assign(transformedSensorsData, result);
        }
      });
      
      setSensorsData(transformedSensorsData);
      
    } catch (err) {
      console.error("Error al obtener datos de sensores:", err);
    }
  };

  useEffect(() => {
    const fetchData = () => {
      // Fetch clima general
      apiV1.get("/climate/data").then((res) => {
        const transformed = res.data.data.map((item, index) => {
          const t = new Date();
          t.setMinutes(t.getMinutes() - (9 - index));
          return {
            ...item,
            time: t.toLocaleTimeString("es-BO", {
              hour: "2-digit",
              minute: "2-digit",
              hour12: true,
            })
              .replace("a. m.", "AM")
              .replace("p. m.", "PM"),
          };
        });
        setClimateData(transformed);
      });

      // Fetch sensores con datos PLC
      fetchSensorsDataFromPLC();
    };

    fetchData();
    const interval = setInterval(() => {
      setCurrentTime(new Date());
      fetchData();
    }, 60000);
    return () => clearInterval(interval);
  }, []);

  const formatCurrentTime = () =>
    currentTime
      .toLocaleTimeString("es-BO", {
        hour: "2-digit",
        minute: "2-digit",
        hour12: true,
      })
      .replace("a. m.", "AM")
      .replace("p. m.", "PM");

  // ================================
  // ⚡ OPTIMIZACIÓN 3 - Memoización
  // ================================
  const memoClimateData = useMemo(() => climateData, [climateData]);

  const memoSensorsData = useMemo(() => sensorsData, [sensorsData]);

  // ================================
  // ⚡ OPTIMIZACIÓN 4 - Toggle
  // ================================
  const toggleLineVisibility = (sensorName, lineType) => {
    setHiddenLines((prev) => ({
      ...prev,
      [`${sensorName}-${lineType}`]: !prev[`${sensorName}-${lineType}`],
    }));
  };

  // ================================
  // 🔥 INTERFACE
  // ================================
  return (
    <div className="dashboard-layout">
      <UserSidebar />

      {/* contenedor */}
      <div className="main-content-wrapper with-sidebar">
        <header className="dashboard-header">
          <div className="header-content">
            <div className="header-left">
              <h1 className="header-title">Climate Control Dashboard</h1>
            </div>
            
            <div className="header-actions">
              <span className="user-welcome">Usuario: {user?.email}</span>
              <span className="update-time">
                Última actualización: {formatCurrentTime()}
              </span>
            </div>
          </div>
        </header>

        <main className="dashboard-main-content">
          <div className="climate-container">
            <div className="status-section">
              <h2 className="section-title">Estado del Sistema</h2>

              {/* tarjetas */}
              <div className="status-cards">
                <div className="status-card">
                  <h3>Temperatura</h3>
                  <span className="status-badge normal">Normal</span>
                  <span className="reading-value">
                    {memoClimateData[memoClimateData.length - 1]?.temperature ||
                      "--"}
                    °C
                  </span>
                </div>

                <div className="status-card">
                  <h3>Humedad</h3>
                  <span className="status-badge normal">Normal</span>
                  <span className="reading-value">
                    {memoClimateData[memoClimateData.length - 1]?.humidity ||
                      "--"}
                    %
                  </span>
                </div>

                <div className="status-card">
                  <h3>Sensores Activos</h3>
                  <span className="reading-value">
                    {Object.values(memoSensorsData).filter(
                      (s) => s.sensor_info?.active
                    ).length}
                  </span>
                </div>
              </div>

              {/* climate widget */}
              <div className="weather-widget-container">
                <WeatherWidget />
              </div>

              {/* ================================ */}
              {/* 🔥 Lazy load de las gráficas principales */}
              {/* ================================ */}
              <div className="charts-wrapper">
                <Suspense fallback={<div className="loading">Cargando gráficas...</div>}>
                  <LazyLineChart
                    title="🌡️ Temperatura General - Últimos 10 minutos"
                    data={memoClimateData}
                    dataKey="temperature"
                    unit="°C"
                    color="#ff7300"
                    name="Temperatura"
                    customTooltip={<CustomTooltip />}
                    dotProps={{ fill: '#ff7300', strokeWidth: 2, r: 6 }}
                    activeDotProps={{ r: 8, fill: '#ff3300' }}
                  />

                  <LazyLineChart
                    title="💧 Humedad General - Últimos 10 minutos"
                    data={memoClimateData}
                    dataKey="humidity"
                    unit="%"
                    color="#007bff"
                    name="Humedad"
                    customTooltip={<CustomTooltip />}
                    dotProps={{ fill: '#007bff', strokeWidth: 2, r: 6 }}
                    activeDotProps={{ r: 8, fill: '#0056b3' }}
                    domain={[0, 100]}
                  />
                </Suspense>
              </div>

              {/* sensores individuales */}
              <div className="sensors-section">
                <div className="section-header">
                  <h2 className="sensors-title">📡 Monitoreo Individual</h2>
                  <p className="sensors-subtitle">
                    Datos en tiempo real de cada sensor registrado • Última actualización: {formatCurrentTime()}
                    {Object.keys(memoSensorsData).length > 0 && (
                      <span className="real-data-indicator"> 📊 Mostrando {Object.keys(memoSensorsData).length} sensores con datos reales</span>
                    )}
                  </p>
                </div>

                <div className="sensors-charts-wrapper">
                  {Object.keys(memoSensorsData).length === 0 ? (
                    <div className="no-sensors-message">
                      <h3>📡 No hay datos disponibles de sensores</h3>
                      <p>
                        No se encontraron datos del PLC para ningún sensor activo.
                      </p>
                      <p className="hint-text">
                        💡 Asegúrate de que el PLC esté enviando datos y que los sensores estén configurados correctamente.
                      </p>
                    </div>
                  ) : (
                    Object.keys(memoSensorsData).map((sensorName) => {
                      const sensor = memoSensorsData[sensorName];
                      if (!sensor.sensor_info?.active) return null;
                      if (!sensor.hasRealData) return null;

                      const sensorInfo = sensor.sensor_info;
                      const readings = sensor.readings;
                      const isTemperature = sensorInfo.type === "TEMP";
                      const isHumidity = sensorInfo.type === "HUM";
                      const isHybrid = sensorInfo.type === "HYBRID";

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
                      } else if (isHybrid) {
                        title = `🌡️💧 ${sensorInfo.name} - Temperatura y Humedad`;
                      }

                      if (isHybrid) {
                        const isTempHidden = hiddenLines[`${sensorName}-temperature`];
                        const isHumHidden = hiddenLines[`${sensorName}-humidity`];

                        return (
                          <div key={`${sensorName}-hybrid`} className="chart-card">
                            <h3>{title}</h3>
                            <p className="sensor-info">
                              Tipo: {sensorInfo.type} • Tag: {sensorInfo.tag} • Ubicación: {sensorInfo.location}
                              <span className="real-data-badge"> 📊 Datos Reales</span>
                            </p>
                            <Suspense fallback={<div className="loading">Cargando gráfica...</div>}>
                              <LazyLineChart
                                data={readings}
                                isHybrid={true}
                                dataKey1="temperature"
                                dataKey2="humidity"
                                name1="Temperatura"
                                name2="Humedad"
                                color1="#ff7300"
                                color2="#007bff"
                                unit1="°C"
                                unit2="%"
                                hideLine1={isTempHidden}
                                hideLine2={isHumHidden}
                                customTooltip={<CustomTooltip />}
                                showLegend={true}
                                dot1Props={{ fill: '#ff7300', strokeWidth: 2, r: 6 }}
                                activeDot1Props={{ r: 8, fill: '#ff3300' }}
                                dot2Props={{ fill: '#007bff', strokeWidth: 2, r: 6 }}
                                activeDot2Props={{ r: 8, fill: '#0056b3' }}
                              />
                            </Suspense>
                            
                            <div className="hybrid-controls">
                              <button 
                                className={`control-btn ${isTempHidden ? 'btn-hidden' : 'btn-visible'}`}
                                onClick={() => toggleLineVisibility(sensorName, 'temperature')}
                              >
                                {isTempHidden ? 'Mostrar Temperatura' : 'Ocultar Temperatura'}
                              </button>
                              <button 
                                className={`control-btn ${isHumHidden ? 'btn-hidden' : 'btn-visible'}`}
                                onClick={() => toggleLineVisibility(sensorName, 'humidity')}
                              >
                                {isHumHidden ? 'Mostrar Humedad' : 'Ocultar Humedad'}
                              </button>
                            </div>
                          </div>
                        );
                      } else {
                        // Configurar activeDot color según el tipo de sensor
                        const activeDotColor = isTemperature ? '#ff3300' : '#0056b3';
                        const domainY = isHumidity ? [0, 100] : undefined;
                        
                        return (
                          <div key={`${sensorName}`} className="chart-card">
                            <h3>{title}</h3>
                            <p className="sensor-info">
                              Tipo: {sensorInfo.type} • Tag: {sensorInfo.tag} • Ubicación: {sensorInfo.location}
                              <span className="real-data-badge"> 📊 Datos Reales del PLC</span>
                            </p>
                            <Suspense fallback={<div className="loading">Cargando gráfica...</div>}>
                              <LazyLineChart
                                data={readings}
                                dataKey={dataKey}
                                unit={unit}
                                color={strokeColor}
                                name={isTemperature ? "Temperatura" : "Humedad"}
                                customTooltip={<CustomTooltip />}
                                domain={domainY}
                                dotProps={{ 
                                  fill: strokeColor, 
                                  strokeWidth: 2, 
                                  r: 6,
                                  stroke: '#ffffff'
                                }}
                                activeDotProps={{ 
                                  r: 8, 
                                  fill: activeDotColor,
                                  stroke: '#ffffff',
                                  strokeWidth: 2
                                }}
                              />
                            </Suspense>
                          </div>
                        );
                      }
                    })
                  )}
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>

      {/* botón theme */}
      <button className="theme-toggle" onClick={toggleTheme}>
        {currentTheme === "dark" ? "☀️" : "🌙"}
      </button>
    </div>
  );
}