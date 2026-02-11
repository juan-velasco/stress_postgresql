import asyncio
import random
import string
import time
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, field
from sqlalchemy import text, delete, update, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import AsyncSessionLocal
from app.models import StressData, StressMetrics
from app.config import get_settings
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class StressStats:
    """Estadísticas del test de estrés"""
    total_inserts: int = 0
    total_updates: int = 0
    total_deletes: int = 0
    start_time: Optional[datetime] = None
    is_running: bool = False
    workers_active: int = 0
    current_row_count: int = 0
    last_ops_per_second: float = 0.0
    errors: int = 0


class StressTester:
    """Motor de pruebas de estrés para PostgreSQL"""
    
    def __init__(self):
        self.settings = get_settings()
        self.stats = StressStats()
        self._tasks: list[asyncio.Task] = []
        self._stop_event = asyncio.Event()
        self._lock = asyncio.Lock()
        
    def generate_random_string(self, length: int = 1000) -> str:
        """Genera una cadena aleatoria para crear carga de I/O"""
        return ''.join(random.choices(string.ascii_letters + string.digits, k=length))
    
    def generate_payload(self) -> tuple[str, str]:
        """Genera payloads de diferentes tamaños para variar la carga"""
        # Payload principal: entre 500 y 2000 caracteres
        main_size = random.randint(500, 2000)
        main_payload = self.generate_random_string(main_size)
        
        # Payload extra: entre 0 y 5000 caracteres (a veces vacío)
        extra_size = random.randint(0, 5000) if random.random() > 0.3 else 0
        extra_payload = self.generate_random_string(extra_size) if extra_size > 0 else ""
        
        return main_payload, extra_payload
    
    async def insert_batch(self, session: AsyncSession, worker_id: int, batch_size: int) -> int:
        """Inserta un lote de registros"""
        records = []
        for _ in range(batch_size):
            payload, extra = self.generate_payload()
            records.append({
                "worker_id": worker_id,
                "operation_type": "INSERT",
                "payload": payload,
                "extra_data": extra,
                "numeric_value": random.uniform(0, 1000000),
                "counter": random.randint(0, 1000000),
            })
        
        await session.execute(
            StressData.__table__.insert(),
            records
        )
        await session.commit()
        return batch_size
    
    async def update_random_records(self, session: AsyncSession, worker_id: int, count: int) -> int:
        """Actualiza registros aleatorios"""
        # Obtener IDs aleatorios para actualizar
        result = await session.execute(
            select(StressData.id)
            .where(StressData.worker_id == worker_id)
            .order_by(func.random())
            .limit(count)
        )
        ids = [row[0] for row in result.fetchall()]
        
        if not ids:
            return 0
        
        # Actualizar con nuevos datos
        payload, extra = self.generate_payload()
        await session.execute(
            update(StressData)
            .where(StressData.id.in_(ids))
            .values(
                payload=payload,
                extra_data=extra,
                numeric_value=random.uniform(0, 1000000),
                counter=StressData.counter + 1,
                operation_type="UPDATE"
            )
        )
        await session.commit()
        return len(ids)
    
    async def delete_old_records(self, session: AsyncSession, keep_count: int) -> int:
        """Elimina registros antiguos manteniendo un número específico"""
        # Contar registros actuales
        result = await session.execute(
            select(func.count()).select_from(StressData)
        )
        total = result.scalar() or 0
        
        if total <= keep_count:
            return 0
        
        to_delete = total - keep_count
        
        # Eliminar los registros más antiguos
        subquery = (
            select(StressData.id)
            .order_by(StressData.created_at.asc())
            .limit(to_delete)
        )
        
        result = await session.execute(subquery)
        ids_to_delete = [row[0] for row in result.fetchall()]
        
        if ids_to_delete:
            await session.execute(
                delete(StressData).where(StressData.id.in_(ids_to_delete))
            )
            await session.commit()
            
        return len(ids_to_delete)
    
    async def cleanup_if_needed(self, session: AsyncSession) -> int:
        """Limpia registros si se supera el umbral"""
        result = await session.execute(
            select(func.count()).select_from(StressData)
        )
        count = result.scalar() or 0
        
        async with self._lock:
            self.stats.current_row_count = count
        
        if count > self.settings.stress_cleanup_threshold:
            logger.info(f"Limpiando registros: {count} > {self.settings.stress_cleanup_threshold}")
            deleted = await self.delete_old_records(session, self.settings.stress_cleanup_keep)
            logger.info(f"Eliminados {deleted} registros")
            return deleted
        
        return 0
    
    async def worker(self, worker_id: int):
        """Worker que ejecuta operaciones de estrés continuamente"""
        logger.info(f"Worker {worker_id} iniciado")
        
        async with self._lock:
            self.stats.workers_active += 1
        
        batch_size = max(1, self.settings.stress_batch_size // self.settings.stress_workers)
        ops_count = 0
        last_time = time.time()
        
        try:
            while not self._stop_event.is_set():
                try:
                    async with AsyncSessionLocal() as session:
                        # Decidir operación: 60% INSERT, 30% UPDATE, 10% DELETE/CLEANUP
                        op = random.random()
                        
                        if op < 0.60:
                            # INSERT
                            count = await self.insert_batch(session, worker_id, batch_size)
                            async with self._lock:
                                self.stats.total_inserts += count
                            ops_count += count
                            
                        elif op < 0.90:
                            # UPDATE
                            update_count = random.randint(10, 100)
                            count = await self.update_random_records(session, worker_id, update_count)
                            async with self._lock:
                                self.stats.total_updates += count
                            ops_count += count
                            
                        else:
                            # CLEANUP check
                            deleted = await self.cleanup_if_needed(session)
                            async with self._lock:
                                self.stats.total_deletes += deleted
                            ops_count += deleted
                        
                        # Calcular ops/s cada 5 segundos
                        current_time = time.time()
                        if current_time - last_time >= 5:
                            ops_per_sec = ops_count / (current_time - last_time)
                            async with self._lock:
                                self.stats.last_ops_per_second = ops_per_sec
                            ops_count = 0
                            last_time = current_time
                        
                except Exception as e:
                    logger.error(f"Worker {worker_id} error: {e}")
                    async with self._lock:
                        self.stats.errors += 1
                    await asyncio.sleep(1)
                
                # Pequeño delay para no saturar completamente
                if self.settings.stress_delay_ms > 0:
                    await asyncio.sleep(self.settings.stress_delay_ms / 1000)
                    
        finally:
            async with self._lock:
                self.stats.workers_active -= 1
            logger.info(f"Worker {worker_id} detenido")
    
    async def start(self):
        """Inicia el test de estrés"""
        if self.stats.is_running:
            logger.warning("El test de estrés ya está en ejecución")
            return
        
        logger.info(f"Iniciando test de estrés con {self.settings.stress_workers} workers")
        
        self._stop_event.clear()
        self.stats.is_running = True
        self.stats.start_time = datetime.now()
        self.stats.total_inserts = 0
        self.stats.total_updates = 0
        self.stats.total_deletes = 0
        self.stats.errors = 0
        
        # Crear workers
        for i in range(self.settings.stress_workers):
            task = asyncio.create_task(self.worker(i))
            self._tasks.append(task)
    
    async def stop(self):
        """Detiene el test de estrés"""
        if not self.stats.is_running:
            logger.warning("El test de estrés no está en ejecución")
            return
        
        logger.info("Deteniendo test de estrés...")
        self._stop_event.set()
        
        # Esperar a que todos los workers terminen
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
            self._tasks.clear()
        
        self.stats.is_running = False
        logger.info("Test de estrés detenido")
    
    def get_stats(self) -> dict:
        """Obtiene las estadísticas actuales"""
        runtime = 0
        if self.stats.start_time:
            runtime = (datetime.now() - self.stats.start_time).total_seconds()
        
        total_ops = self.stats.total_inserts + self.stats.total_updates + self.stats.total_deletes
        avg_ops_per_sec = total_ops / runtime if runtime > 0 else 0
        
        return {
            "is_running": self.stats.is_running,
            "workers_active": self.stats.workers_active,
            "total_inserts": self.stats.total_inserts,
            "total_updates": self.stats.total_updates,
            "total_deletes": self.stats.total_deletes,
            "total_operations": total_ops,
            "current_row_count": self.stats.current_row_count,
            "runtime_seconds": round(runtime, 2),
            "avg_ops_per_second": round(avg_ops_per_sec, 2),
            "last_ops_per_second": round(self.stats.last_ops_per_second, 2),
            "errors": self.stats.errors,
            "config": {
                "workers": self.settings.stress_workers,
                "batch_size": self.settings.stress_batch_size,
                "cleanup_threshold": self.settings.stress_cleanup_threshold,
                "cleanup_keep": self.settings.stress_cleanup_keep,
            }
        }


# Instancia global del stress tester
stress_tester = StressTester()
