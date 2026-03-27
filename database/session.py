import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from config import DATABASE_URL


engine = sa.create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
