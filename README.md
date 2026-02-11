# PostgreSQL SSD Stress Tester

Herramienta para realizar pruebas de estrés de disco SSD mediante operaciones intensivas de I/O en PostgreSQL usando Docker, Python y FastAPI.

## 🚀 Inicio Rápido

```bash
# Clonar y entrar al directorio
cd stress_postgresql

# Iniciar los servicios
docker-compose up --build

# La API estará disponible en http://localhost:8000
# El test de estrés se inicia automáticamente
```

## 📋 Características

- **Escrituras continuas**: INSERT, UPDATE, DELETE en paralelo
- **Limpieza automática**: Evita llenar el disco manteniendo un límite de registros
- **Múltiples workers**: Paralelización configurable
- **Métricas en tiempo real**: Operaciones por segundo, conteo de registros, I/O stats
- **API REST**: Control completo mediante endpoints HTTP
- **PostgreSQL optimizado**: Configuración para maximizar I/O de disco

## 🔧 Configuración

### Variables de entorno

| Variable | Descripción | Default |
|----------|-------------|---------|
| `STRESS_AUTO_START` | Iniciar test al arrancar | `true` |
| `STRESS_WORKERS` | Número de workers paralelos | `4` |
| `STRESS_BATCH_SIZE` | Registros por batch de INSERT | `1000` |
| `STRESS_CLEANUP_THRESHOLD` | Máximo de registros antes de limpiar | `100000` |
| `STRESS_CLEANUP_KEEP` | Registros a mantener tras limpieza | `10000` |
| `STRESS_DELAY_MS` | Delay entre operaciones (ms) | `10` |

### Ajustar carga de I/O

Para **aumentar** la carga:
```bash
# Más workers, más lotes, menos delay
STRESS_WORKERS=8
STRESS_BATCH_SIZE=2000
STRESS_DELAY_MS=0
```

Para **reducir** la carga:
```bash
# Menos workers, lotes pequeños, más delay
STRESS_WORKERS=2
STRESS_BATCH_SIZE=100
STRESS_DELAY_MS=100
```

## 🌐 API Endpoints

### Info y Health

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/` | Información del servicio |
| `GET` | `/health` | Estado de salud |

### Control del Test

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/stats` | Estadísticas actuales |
| `POST` | `/stress/start` | Iniciar test |
| `POST` | `/stress/stop` | Detener test |
| `PUT` | `/stress/config` | Actualizar configuración |

### Base de Datos

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/db/stats` | Estadísticas de la tabla |
| `GET` | `/db/io` | Estadísticas de I/O |
| `DELETE` | `/db/truncate` | Vaciar tabla |

## 📊 Ejemplo de Uso

### Ver estadísticas en tiempo real
```bash
# Stats del test
curl http://localhost:8000/stats

# Stats de I/O de PostgreSQL
curl http://localhost:8000/db/io
```

### Controlar el test
```bash
# Detener
curl -X POST http://localhost:8000/stress/stop

# Cambiar configuración
curl -X PUT http://localhost:8000/stress/config \
  -H "Content-Type: application/json" \
  -d '{"workers": 8, "batch_size": 2000}'

# Reiniciar
curl -X POST http://localhost:8000/stress/start
```

### Monitorear con watch
```bash
# Ver stats cada 2 segundos
watch -n 2 'curl -s http://localhost:8000/stats | jq'
```

## 🖥️ Monitoreo del Sistema

Para ver el impacto en el disco SSD:

```bash
# macOS - Ver I/O de disco
iostat -d 2

# Linux - Ver I/O de disco
iostat -xd 2

# Ver uso de disco del volumen Docker
docker system df -v
```

## 📁 Estructura del Proyecto

```
stress_postgresql/
├── docker-compose.yml      # Orquestación de servicios
├── Dockerfile              # Imagen de la API
├── requirements.txt        # Dependencias Python
├── .env.example           # Variables de ejemplo
└── app/
    ├── __init__.py
    ├── config.py          # Configuración
    ├── database.py        # Conexión a BD
    ├── models.py          # Modelos SQLAlchemy
    ├── main.py            # FastAPI app
    └── stress_tester.py   # Motor de estrés
```

## ⚙️ PostgreSQL Tuning

El docker-compose incluye configuración para maximizar I/O:

- `fsync=on` - Fuerza escritura a disco
- `synchronous_commit=on` - Espera confirmación de escritura
- `full_page_writes=on` - Escribe páginas completas
- `checkpoint_timeout=30s` - Checkpoints frecuentes
- `max_wal_size=256MB` - Límite de WAL antes de checkpoint

## 🛑 Detener todo

```bash
# Detener y eliminar contenedores
docker-compose down

# Eliminar también los datos
docker-compose down -v
```

## ⚠️ Advertencias

- **Este proyecto está diseñado para estresar el disco SSD**. Úsalo con precaución.
- No ejecutes en sistemas de producción.
- Monitorea la temperatura del SSD si ejecutas por períodos prolongados.
- El desgaste del SSD es acumulativo, considera usar un disco secundario para tests.

## 📄 Licencia

MIT
