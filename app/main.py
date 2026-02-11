from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text
from app.database import init_db, get_db, async_engine
from app.models import StressData, StressMetrics
from app.stress_tester import stress_tester
from app.config import get_settings
from pydantic import BaseModel
from typing import Optional
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Maneja el ciclo de vida de la aplicación"""
    # Startup
    logger.info("Inicializando base de datos...")
    await init_db()
    logger.info("Base de datos inicializada")
    
    # Auto-start si está configurado
    if settings.stress_auto_start:
        logger.info("Auto-iniciando test de estrés...")
        await stress_tester.start()
    
    yield
    
    # Shutdown
    logger.info("Cerrando aplicación...")
    if stress_tester.stats.is_running:
        await stress_tester.stop()
    await async_engine.dispose()


app = FastAPI(
    title="PostgreSQL Stress Tester",
    description="API para pruebas de estrés de disco SSD mediante operaciones intensivas en PostgreSQL",
    version="1.0.0",
    lifespan=lifespan
)


# Schemas
class StressConfig(BaseModel):
    workers: Optional[int] = None
    batch_size: Optional[int] = None
    cleanup_threshold: Optional[int] = None
    cleanup_keep: Optional[int] = None
    delay_ms: Optional[int] = None


class StatsResponse(BaseModel):
    is_running: bool
    workers_active: int
    total_inserts: int
    total_updates: int
    total_deletes: int
    total_operations: int
    current_row_count: int
    runtime_seconds: float
    avg_ops_per_second: float
    last_ops_per_second: float
    errors: int
    config: dict


class MessageResponse(BaseModel):
    message: str
    status: str


# Endpoints

@app.get("/", tags=["Info"])
async def root():
    """Información básica del servicio"""
    return {
        "service": "PostgreSQL Stress Tester",
        "version": "1.0.0",
        "status": "running" if stress_tester.stats.is_running else "stopped",
        "endpoints": {
            "stats": "/stats",
            "start": "/stress/start",
            "stop": "/stress/stop",
            "health": "/health",
            "db_stats": "/db/stats"
        }
    }


@app.get("/health", tags=["Health"])
async def health_check(db: AsyncSession = Depends(get_db)):
    """Verificación de salud del servicio y conexión a BD"""
    try:
        await db.execute(text("SELECT 1"))
        db_status = "healthy"
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
    
    return {
        "status": "healthy",
        "database": db_status,
        "stress_test": "running" if stress_tester.stats.is_running else "stopped"
    }


@app.get("/stats", response_model=StatsResponse, tags=["Stats"])
async def get_stats():
    """Obtiene estadísticas actuales del test de estrés"""
    return stress_tester.get_stats()


@app.post("/stress/start", response_model=MessageResponse, tags=["Stress Control"])
async def start_stress():
    """Inicia el test de estrés"""
    if stress_tester.stats.is_running:
        raise HTTPException(status_code=400, detail="El test de estrés ya está en ejecución")
    
    await stress_tester.start()
    return {"message": "Test de estrés iniciado", "status": "started"}


@app.post("/stress/stop", response_model=MessageResponse, tags=["Stress Control"])
async def stop_stress():
    """Detiene el test de estrés"""
    if not stress_tester.stats.is_running:
        raise HTTPException(status_code=400, detail="El test de estrés no está en ejecución")
    
    await stress_tester.stop()
    return {"message": "Test de estrés detenido", "status": "stopped"}


@app.put("/stress/config", tags=["Stress Control"])
async def update_config(config: StressConfig):
    """
    Actualiza la configuración del test de estrés.
    Los cambios se aplicarán tras reiniciar el test.
    """
    updated = {}
    
    if config.workers is not None:
        stress_tester.settings.stress_workers = config.workers
        updated["workers"] = config.workers
        
    if config.batch_size is not None:
        stress_tester.settings.stress_batch_size = config.batch_size
        updated["batch_size"] = config.batch_size
        
    if config.cleanup_threshold is not None:
        stress_tester.settings.stress_cleanup_threshold = config.cleanup_threshold
        updated["cleanup_threshold"] = config.cleanup_threshold
        
    if config.cleanup_keep is not None:
        stress_tester.settings.stress_cleanup_keep = config.cleanup_keep
        updated["cleanup_keep"] = config.cleanup_keep
        
    if config.delay_ms is not None:
        stress_tester.settings.stress_delay_ms = config.delay_ms
        updated["delay_ms"] = config.delay_ms
    
    return {
        "message": "Configuración actualizada",
        "updated": updated,
        "note": "Reinicie el test de estrés para aplicar los cambios"
    }


@app.get("/db/stats", tags=["Database"])
async def get_db_stats(db: AsyncSession = Depends(get_db)):
    """Obtiene estadísticas de la base de datos"""
    # Contar registros
    count_result = await db.execute(
        select(func.count()).select_from(StressData)
    )
    row_count = count_result.scalar() or 0
    
    # Tamaño de la tabla
    size_result = await db.execute(
        text("""
            SELECT 
                pg_size_pretty(pg_total_relation_size('stress_data')) as total_size,
                pg_size_pretty(pg_table_size('stress_data')) as table_size,
                pg_size_pretty(pg_indexes_size('stress_data')) as index_size
        """)
    )
    sizes = size_result.fetchone()
    
    # Estadísticas de operaciones por tipo
    ops_result = await db.execute(
        select(
            StressData.operation_type,
            func.count(StressData.id)
        )
        .group_by(StressData.operation_type)
    )
    ops_by_type = {row[0]: row[1] for row in ops_result.fetchall()}
    
    # Estadísticas por worker
    worker_result = await db.execute(
        select(
            StressData.worker_id,
            func.count(StressData.id)
        )
        .group_by(StressData.worker_id)
    )
    rows_by_worker = {f"worker_{row[0]}": row[1] for row in worker_result.fetchall()}
    
    return {
        "row_count": row_count,
        "total_size": sizes[0] if sizes else "N/A",
        "table_size": sizes[1] if sizes else "N/A",
        "index_size": sizes[2] if sizes else "N/A",
        "operations_by_type": ops_by_type,
        "rows_by_worker": rows_by_worker
    }


@app.delete("/db/truncate", tags=["Database"])
async def truncate_table(db: AsyncSession = Depends(get_db)):
    """Vacía la tabla de datos de estrés (PELIGROSO)"""
    if stress_tester.stats.is_running:
        raise HTTPException(
            status_code=400, 
            detail="Detenga el test de estrés antes de truncar la tabla"
        )
    
    await db.execute(text("TRUNCATE TABLE stress_data RESTART IDENTITY"))
    await db.commit()
    
    return {"message": "Tabla truncada exitosamente", "status": "truncated"}


@app.get("/db/io", tags=["Database"])
async def get_io_stats(db: AsyncSession = Depends(get_db)):
    """Obtiene estadísticas de I/O de PostgreSQL"""
    result = await db.execute(
        text("""
            SELECT 
                sum(heap_blks_read) as heap_read,
                sum(heap_blks_hit) as heap_hit,
                sum(idx_blks_read) as idx_read,
                sum(idx_blks_hit) as idx_hit
            FROM pg_statio_user_tables
            WHERE relname = 'stress_data'
        """)
    )
    io = result.fetchone()
    
    # Estadísticas de WAL
    wal_result = await db.execute(
        text("SELECT * FROM pg_stat_wal")
    )
    wal_row = wal_result.fetchone()
    wal_columns = wal_result.keys()
    wal_stats = dict(zip(wal_columns, wal_row)) if wal_row else {}
    
    # Actividad general
    activity_result = await db.execute(
        text("""
            SELECT 
                count(*) as total_connections,
                count(*) FILTER (WHERE state = 'active') as active,
                count(*) FILTER (WHERE state = 'idle') as idle
            FROM pg_stat_activity
            WHERE datname = current_database()
        """)
    )
    activity = activity_result.fetchone()
    
    return {
        "table_io": {
            "heap_blocks_read": io[0] if io else 0,
            "heap_blocks_hit": io[1] if io else 0,
            "index_blocks_read": io[2] if io else 0,
            "index_blocks_hit": io[3] if io else 0,
            "cache_hit_ratio": round(
                (float(io[1]) / (float(io[0]) + float(io[1])) * 100) 
                if io and (io[0] or io[1]) else 0, 2
            )
        },
        "wal_stats": {
            "wal_records": wal_stats.get("wal_records", 0),
            "wal_bytes": wal_stats.get("wal_bytes", 0),
            "wal_buffers_full": wal_stats.get("wal_buffers_full", 0),
            "wal_write": wal_stats.get("wal_write", 0),
            "wal_sync": wal_stats.get("wal_sync", 0),
        },
        "connections": {
            "total": activity[0] if activity else 0,
            "active": activity[1] if activity else 0,
            "idle": activity[2] if activity else 0,
        }
    }
