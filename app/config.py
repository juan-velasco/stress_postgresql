from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Configuración de la aplicación"""
    
    # Base de datos
    database_url: str = "postgresql+asyncpg://stress_user:stress_password@localhost:5432/stress_db"
    database_url_sync: str = "postgresql://stress_user:stress_password@localhost:5432/stress_db"
    
    # Configuración de estrés
    stress_auto_start: bool = True
    stress_workers: int = 4
    stress_batch_size: int = 1000
    stress_cleanup_threshold: int = 100000  # Límite de registros antes de limpiar
    stress_cleanup_keep: int = 10000  # Registros a mantener tras limpieza
    stress_delay_ms: int = 10  # Delay entre operaciones (ms)
    
    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
