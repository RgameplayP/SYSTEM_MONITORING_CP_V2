// src/components/OptimizedLineChart.jsx
import React from "react";
import {
  LineChart,
  Line,
  ResponsiveContainer,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend
} from "recharts";

export default function OptimizedLineChart({
  title,
  data,
  dataKey,
  dataKey1,
  dataKey2,
  unit,
  unit1,
  unit2,
  color,
  color1,
  color2,
  name,
  name1 = "Línea 1",
  name2 = "Línea 2",
  isHybrid = false,
  hideLine1 = false,
  hideLine2 = false,
  customTooltip,
  showLegend = true,
  domain,
  dotProps = { r: 6, strokeWidth: 2 },
  activeDotProps = { r: 8 },
  dot1Props = { r: 6, strokeWidth: 2 },
  activeDot1Props = { r: 8 },
  dot2Props = { r: 6, strokeWidth: 2 },
  activeDot2Props = { r: 8 }
}) {
  // Configuración de tooltip
  const renderTooltip = (props) => {
    if (customTooltip) {
      return React.cloneElement(customTooltip, props);
    }
    
    return (
      <div className="recharts-default-tooltip" style={{
        backgroundColor: 'var(--card-bg)',
        border: '1px solid var(--border-color)',
        borderRadius: '8px',
        padding: '10px'
      }}>
        {props.payload && props.payload.length > 0 && (
          <>
            <p className="recharts-tooltip-label" style={{ 
              margin: 0, 
              color: 'var(--text-color)',
              fontWeight: 'bold',
              marginBottom: '5px'
            }}>
              Hora: {props.label}
            </p>
            {props.payload.map((entry, index) => {
              const unitToUse = isHybrid 
                ? (entry.dataKey === dataKey1 ? unit1 : unit2)
                : unit;
              return (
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
                    {entry.value}{unitToUse}
                  </strong>
                </p>
              );
            })}
          </>
        )}
      </div>
    );
  };

  // Configuración de cursor
  const cursorConfig = { stroke: '#ccc', strokeDasharray: '3 3', strokeWidth: 1 };

  return (
    <div className="chart-card">
      {title && <h3>{title}</h3>}

      <ResponsiveContainer width="100%" height={300}>
        <LineChart 
          data={data}
          margin={{ top: 5, right: 30, left: 20, bottom: 5 }}
        >
          {/* Gráfica simple */}
          {!isHybrid && (
            <Line
              type="monotone"
              dataKey={dataKey}
              stroke={color}
              strokeWidth={3}
              dot={{
                fill: color,
                stroke: '#ffffff',
                ...dotProps
              }}
              activeDot={{
                fill: color === "#ff7300" ? '#ff3300' : '#0056b3',
                stroke: '#ffffff',
                strokeWidth: 2,
                ...activeDotProps
              }}
              name={name}
              isAnimationActive={true}
              animationDuration={500}
            />
          )}

          {/* Gráfica híbrida - Línea 1 */}
          {isHybrid && !hideLine1 && (
            <Line
              type="monotone"
              dataKey={dataKey1}
              stroke={color1}
              strokeWidth={3}
              dot={{
                fill: color1,
                stroke: '#ffffff',
                ...dot1Props
              }}
              activeDot={{
                fill: color1 === "#ff7300" ? '#ff3300' : '#0056b3',
                stroke: '#ffffff',
                strokeWidth: 2,
                ...activeDot1Props
              }}
              name={name1}
              isAnimationActive={true}
              animationDuration={500}
            />
          )}

          {/* Gráfica híbrida - Línea 2 */}
          {isHybrid && !hideLine2 && (
            <Line
              type="monotone"
              dataKey={dataKey2}
              stroke={color2}
              strokeWidth={3}
              dot={{
                fill: color2,
                stroke: '#ffffff',
                ...dot2Props
              }}
              activeDot={{
                fill: color2 === "#ff7300" ? '#ff3300' : '#0056b3',
                stroke: '#ffffff',
                strokeWidth: 2,
                ...activeDot2Props
              }}
              name={name2}
              isAnimationActive={true}
              animationDuration={500}
            />
          )}

          <CartesianGrid stroke="#ccc" strokeDasharray="3 3" />
          
          <XAxis 
            dataKey="time" 
            tick={{ fontSize: 12 }}
            interval="preserveStartEnd"
          />
          
          <YAxis 
            tick={{ fontSize: 12 }}
            label={!isHybrid ? { 
              value: unit, 
              angle: -90, 
              position: 'insideLeft' 
            } : null}
            domain={domain || ['auto', 'auto']}
          />
          
          <Tooltip 
            content={renderTooltip}
            cursor={cursorConfig}
          />
          
          {showLegend && <Legend />}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}