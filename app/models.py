from sqlalchemy import Column, Integer, String, Text, DateTime, Float, Index
from sqlalchemy.sql import func
from app.database import Base
import uuid


class StressData(Base):
    """Modelo para datos de prueba de estrés"""
    
    __tablename__ = "stress_data"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    uuid = Column(String(36), default=lambda: str(uuid.uuid4()), index=True)
    worker_id = Column(Integer, nullable=False)
    operation_type = Column(String(20), nullable=False)  # INSERT, UPDATE, DELETE
    payload = Column(Text, nullable=False)  # Datos aleatorios para generar I/O
    extra_data = Column(Text, nullable=True)  # Más datos para más I/O
    numeric_value = Column(Float, default=0.0)
    counter = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    __table_args__ = (
        Index("idx_stress_worker_created", "worker_id", "created_at"),
        Index("idx_stress_operation", "operation_type"),
    )


class StressMetrics(Base):
    """Métricas de rendimiento del test de estrés"""
    
    __tablename__ = "stress_metrics"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    total_inserts = Column(Integer, default=0)
    total_updates = Column(Integer, default=0)
    total_deletes = Column(Integer, default=0)
    operations_per_second = Column(Float, default=0.0)
    current_row_count = Column(Integer, default=0)
    worker_count = Column(Integer, default=0)
